"""📈 İstatistikçi ajanı: form, son maçlar, gol, korner ve kart istatistiklerini analiz eder, tahmin üretir
ve her tahmini deftere (yayin.py) yazarak kendi isabetini takip eder.

Veri (maç başına ~3-4 API isteği):
  * Her takımın son 10 bitmiş maçı (tüm turnuvalar) → tek toplu istekte istatistik+olaylar (fixtures?ids=)
  * Bitmiş maç detayları değişmez: veri/mac_detay/ altında diske yazılır, bir daha istenmez.
  * Hakem kart ortalaması (hakem.py), oranlar (korner / kart / gol Alt-Üst çizgileri).

Model:
  * Ağırlıklı ortalama (en yeni maç en ağır, her eski maç ×0.88). İç/dış saha: o sahadaki ortalama %60 + genel %40
    (o sahada en az 4 maç varsa).
  * Beklenen = (takımın ürettiği + rakibin yediği) / 2. Az veride lig ortalamasına doğru büzülür.
  * Korner ve kart dağılımı aşırı yayılımlı (negatif binom, varyans/ortalama 1.3 / 1.4); gol Poisson.
  * Kart: takım ortalamaları %60 + hakemin maç başı ortalaması %40 (hakem en az 5 maç yönettiyse).
  * Piyasa oranı varsa son olasılık = piyasa %60 + istatistik %40 (bu model henüz sınanmadı; piyasa demir atar).
Takip: her maç için gol, korner ve kart başına EN GÜÇLÜ tek tahmin deftere yazılır (ist_gol / ist_korner / ist_kart),
maç bitince sonuçlanır; Karne'de isabet ↔ söylenen olasılık karşılaştırılır.
"""
from __future__ import annotations

import json
import math
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

VERI = Path(__file__).with_name("veri")
DETAY = VERI / "mac_detay"
SON_N = 10
AZALMA = 0.88
LIG_ORT = {"gol": 1.35, "korner": 4.9, "kart": 2.1}       # takım başı maç ortalaması (geniş Avrupa ortalaması)
YAYILIM = {"korner": 1.3, "kart": 1.4}
PIYASA_AGIRLIK = 0.6
CIZGI = {"korner": (7.5, 8.5, 9.5, 10.5, 11.5, 12.5), "kart": (2.5, 3.5, 4.5, 5.5, 6.5), "gol": (1.5, 2.5, 3.5)}
TAKIM_CIZGI = {"korner": (2.5, 3.5, 4.5, 5.5, 6.5)}
SECIM_ARALIK = (0.58, 0.82)
_ONB: dict[int, tuple[float, dict]] = {}
_KILIT = threading.Lock()


# ------------------------------------------------------------------ veri
def _detaylar(api, fidler: list[int]) -> dict[int, dict]:
    DETAY.mkdir(parents=True, exist_ok=True)
    out, eksik = {}, []
    for f in fidler:
        p = DETAY / f"{f}.json"
        if p.exists():
            try:
                out[f] = json.loads(p.read_text(encoding="utf-8"))
                continue
            except ValueError:
                pass
        eksik.append(f)
    if eksik:
        for f, d in api.maclar_detay(eksik).items():
            out[f] = d
            if (d.get("fixture") or {}).get("status", {}).get("short") in ("FT", "AET", "PEN"):
                (DETAY / f"{f}.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return out


def _stat(f: dict, takim_id: int, ad: str):
    for b in f.get("statistics") or []:
        if (b.get("team") or {}).get("id") == takim_id:
            for s in b.get("statistics") or []:
                if s.get("type") == ad:
                    v = s.get("value")
                    if v is None:
                        return 0
                    try:
                        return int(str(v).rstrip("%"))
                    except ValueError:
                        return None
            return None
    return None


def _kart(f: dict, takim_id: int):
    s, k = _stat(f, takim_id, "Yellow Cards"), _stat(f, takim_id, "Red Cards")
    if s is None and k is None:
        ol = [e for e in f.get("events") or [] if e.get("type") == "Card" and (e.get("team") or {}).get("id") == takim_id]
        return len(ol) if f.get("events") else None
    return (s or 0) + (k or 0)


def takim_gecmisi(api, tid: int, n: int = SON_N) -> list[dict]:
    try:
        son = api.get("fixtures", ttl=6 * 3600, team=tid, last=n, timezone="Europe/Istanbul") or []
    except Exception:
        return []
    son = [f for f in son if f["fixture"]["status"]["short"] in ("FT", "AET", "PEN")]
    det = _detaylar(api, [f["fixture"]["id"] for f in son])
    out = []
    for f in sorted(son, key=lambda x: x["fixture"].get("timestamp") or 0, reverse=True):
        d = det.get(f["fixture"]["id"]) or f
        ev = f["teams"]["home"]["id"] == tid
        rid = f["teams"]["away" if ev else "home"]["id"]
        g, ht = f["goals"], (f.get("score") or {}).get("halftime") or {}
        ft = (f.get("score") or {}).get("fulltime") or g
        at, ye = (ft["home"], ft["away"]) if ev else (ft["away"], ft["home"])
        out.append({"fid": f["fixture"]["id"], "tarih": f["fixture"]["date"][:10], "yer": "iç" if ev else "dış",
                    "rakip": f["teams"]["away" if ev else "home"]["name"], "lig": f["league"]["name"],
                    "at": at, "ye": ye,
                    "iy_at": ht.get("home" if ev else "away"), "iy_ye": ht.get("away" if ev else "home"),
                    "kor_at": _stat(d, tid, "Corner Kicks"), "kor_ye": _stat(d, rid, "Corner Kicks"),
                    "kart": _kart(d, tid), "kart_rakip": _kart(d, rid),
                    "sut": _stat(d, tid, "Total Shots"), "isabet": _stat(d, tid, "Shots on Goal")})
    return out


# ------------------------------------------------------------------ istatistik
def _ort(ms: list[dict], alan: str, yer: str | None = None) -> tuple[float | None, int]:
    l = [(i, m[alan]) for i, m in enumerate(ms) if m.get(alan) is not None and (yer is None or m["yer"] == yer)]
    if not l:
        return None, 0
    w = [AZALMA ** k for k, _ in enumerate(l)]
    return sum(wi * v for wi, (_, v) in zip(w, l)) / sum(w), len(l)


def _saha_ort(ms, alan, yer, varsayilan):
    genel, n = _ort(ms, alan)
    if genel is None:
        return varsayilan, 0
    saha, ns = _ort(ms, alan, yer)
    deger = 0.6 * saha + 0.4 * genel if saha is not None and ns >= 4 else genel
    k = min(n, 10) / 10                                   # az veride lig ortalamasına büzülme
    return k * deger + (1 - k) * varsayilan, n


def takim_ozeti(ms: list[dict]) -> dict:
    if not ms:
        return {"n": 0}
    n = len(ms)
    seri = "".join("G" if m["at"] > m["ye"] else "B" if m["at"] == m["ye"] else "M" for m in ms)
    puan = sum(3 if c == "G" else 1 if c == "B" else 0 for c in seri)
    sayi = lambda kosul: sum(1 for m in ms if kosul(m))
    kor = [m for m in ms if m["kor_at"] is not None]
    kart = [m for m in ms if m["kart"] is not None]
    r = lambda x: None if x is None else round(x, 2)
    return {"n": n, "seri": seri, "puan_mac": round(puan / n, 2),
            "gol_at": r(_ort(ms, "at")[0]), "gol_ye": r(_ort(ms, "ye")[0]),
            "ust25": sayi(lambda m: m["at"] + m["ye"] >= 3), "kg": sayi(lambda m: m["at"] > 0 and m["ye"] > 0),
            "gol_yemedi": sayi(lambda m: m["ye"] == 0), "gol_atamadi": sayi(lambda m: m["at"] == 0),
            "iy_gol": r(_ort([m for m in ms if m["iy_at"] is not None],
                             "iy_at")[0] + (_ort([m for m in ms if m["iy_ye"] is not None], "iy_ye")[0] or 0))
            if any(m["iy_at"] is not None for m in ms) else None,
            "kor_at": r(_ort(ms, "kor_at")[0]), "kor_ye": r(_ort(ms, "kor_ye")[0]), "kor_n": len(kor),
            "kart": r(_ort(ms, "kart")[0]), "kart_rakip": r(_ort(ms, "kart_rakip")[0]), "kart_n": len(kart),
            "sut": r(_ort(ms, "sut")[0]), "isabet": r(_ort(ms, "isabet")[0])}


# ------------------------------------------------------------------ dağılımlar
def _poisson_ust(lam: float, cizgi: float) -> float:
    k = math.floor(cizgi)
    return 1 - sum(math.exp(-lam) * lam ** i / math.factorial(i) for i in range(k + 1))


def _nb_ust(mu: float, cizgi: float, faktor: float) -> float:
    if faktor <= 1.0001:
        return _poisson_ust(mu, cizgi)
    r = mu / (faktor - 1)
    p = r / (r + mu)
    k = math.floor(cizgi)
    top, pk = 0.0, p ** r                                  # P(X=0)
    for i in range(k + 1):
        top += pk
        pk *= (i + r) / (i + 1) * (1 - p)
    return max(0.0, 1 - top)


# ------------------------------------------------------------------ piyasa
def _piyasa(api, fid: int) -> dict:
    """{(olcu, taraf, cizgi): {"Üst": oran, "Alt": oran}} – bahisçiler arası medyan."""
    try:
        r = api.oranlar(fid) or []
    except Exception:
        return {}
    ham: dict[tuple, dict[str, list]] = {}
    for b in (r[0].get("bookmakers") if r else []) or []:
        for bet in b.get("bets") or []:
            ad = (bet.get("name") or "").lower()
            if any(x in ad for x in ("1st", "2nd", "half", "asian", "race", "1x2", "exact", "odd/even", "handicap", "first", "second")):
                continue
            if "corner" in ad and ("over" in ad or "under" in ad):
                olcu = "korner"
                taraf = "ev" if "home" in ad else "dep" if "away" in ad else "toplam"
            elif ("card" in ad and "over" in ad) and "red" not in ad and "player" not in ad:
                olcu, taraf = "kart", "ev" if "home" in ad else "dep" if "away" in ad else "toplam"
            elif ad == "goals over/under":
                olcu, taraf = "gol", "toplam"
            else:
                continue
            for v in bet.get("values") or []:
                s = str(v.get("value") or "").split()
                if len(s) != 2 or s[0] not in ("Over", "Under"):
                    continue
                try:
                    cz, oran = float(s[1]), float(v["odd"])
                except (ValueError, KeyError):
                    continue
                if cz % 1 != 0.5:
                    continue
                ham.setdefault((olcu, taraf, cz), {}).setdefault("Üst" if s[0] == "Over" else "Alt", []).append(oran)
    med = lambda l: sorted(l)[len(l) // 2]
    return {k: {s: med(l) for s, l in v.items()} for k, v in ham.items() if len(v) == 2}


# ------------------------------------------------------------------ ana analiz
def analiz(api, fx: dict, zorla: bool = False) -> dict:
    fid = fx["fixture"]["id"]
    with _KILIT:
        o = _ONB.get(fid)
    if o and not zorla and time.time() - o[0] < 1800:
        return o[1]
    ev_t, dep_t = fx["teams"]["home"], fx["teams"]["away"]
    me, md = takim_gecmisi(api, ev_t["id"]), takim_gecmisi(api, dep_t["id"])
    oe, od = takim_ozeti(me), takim_ozeti(md)

    # beklenenler
    b = {}
    for olcu, at_alan, ye_alan in (("gol", "at", "ye"), ("korner", "kor_at", "kor_ye")):
        v = LIG_ORT[olcu]
        e_at, ne = _saha_ort(me, at_alan, "iç", v)
        d_ye, _ = _saha_ort(md, ye_alan, "dış", v)
        d_at, nd = _saha_ort(md, at_alan, "dış", v)
        e_ye, _ = _saha_ort(me, ye_alan, "iç", v)
        b[olcu] = {"ev": round((e_at + d_ye) / 2, 2), "dep": round((d_at + e_ye) / 2, 2), "n": min(ne, nd)}
    v = LIG_ORT["kart"]
    e_k, ne = _saha_ort(me, "kart", "iç", v); d_kr, _ = _saha_ort(md, "kart_rakip", "dış", v)
    d_k, nd = _saha_ort(md, "kart", "dış", v); e_kr, _ = _saha_ort(me, "kart_rakip", "iç", v)
    b["kart"] = {"ev": round((e_k + d_kr) / 2, 2), "dep": round((d_k + e_kr) / 2, 2), "n": min(ne, nd)}
    hakem = None
    try:
        import hakem as HK
        hv = HK.yonetici(api).lig_ve_hakem(fx["league"]["id"], fx["league"]["season"], fx["fixture"].get("referee"))
        h = hv.get("hakem")
        if h and h.get("mac", 0) >= 5:
            hakem = {"ad": h["ad"], "mac": h["mac"], "kart_mac": round(h["sari_mac"] + h["kirmizi_mac"], 2)}
    except Exception:
        pass
    kart_takim = b["kart"]["ev"] + b["kart"]["dep"]
    b["kart"]["toplam"] = round(0.6 * kart_takim + 0.4 * hakem["kart_mac"], 2) if hakem else round(kart_takim, 2)
    for olcu in ("gol", "korner"):
        b[olcu]["toplam"] = round(b[olcu]["ev"] + b[olcu]["dep"], 2)

    piyasa = _piyasa(api, fid)
    tablo = {}
    for olcu in ("gol", "korner", "kart"):
        mu = b[olcu]["toplam"]
        satir = []
        for cz in CIZGI[olcu]:
            p_ust = _poisson_ust(mu, cz) if olcu == "gol" else _nb_ust(mu, cz, YAYILIM[olcu])
            satir.append(_satir(olcu, "toplam", cz, p_ust, piyasa.get((olcu, "toplam", cz))))
        if olcu == "korner":
            for taraf in ("ev", "dep"):
                for cz in TAKIM_CIZGI["korner"]:
                    satir.append(_satir(olcu, taraf, cz, _nb_ust(b[olcu][taraf], cz, YAYILIM[olcu]),
                                        piyasa.get((olcu, taraf, cz))))
        tablo[olcu] = satir

    secimler = {olcu: _en_guclu(tablo[olcu], b[olcu]["n"]) for olcu in tablo}
    # ✅ kontrol listesi kapısı: hava, iç/dış saha gol ve hakem bilgisiyle çelişen seçim deftere yazılmaz
    elenen = []
    if fx["fixture"]["status"]["short"] in ("NS", "TBD"):
        try:
            import on_kontrol as OK
            kontrol = OK.uret(api, fx)
            for olcu, sc in list(secimler.items()):
                if not sc:
                    continue
                kural = ({"pazar": "Alt/Üst", "secim": sc["secim"], "cizgi": sc["cizgi"]} if olcu == "gol"
                         else {"tip": "istat", "olcu": olcu, "secim": sc["secim"], "cizgi": sc["cizgi"]})
                gecer, neden = OK.kapi({"baslik": f"{olcu} {sc['cizgi']} {sc['secim']}",
                                        "pazar": "Alt/Üst" if olcu == "gol" else None, "kural": kural}, kontrol)
                if not gecer:
                    elenen.append(f"{ADLAR[olcu]} {sc['cizgi']} {sc['secim']}: {neden}")
                    secimler[olcu] = None
        except Exception:
            pass
    out = {"fid": fid, "mac": f"{ev_t['name']} - {dep_t['name']}", "zaman": time.time(),
           "takim": {"ev": {"ad": ev_t["name"], **oe, "son": me[:10]}, "dep": {"ad": dep_t["name"], **od, "son": md[:10]}},
           "beklenen": b, "hakem": hakem, "tablo": tablo, "secimler": secimler,
           "yorum": _yorum(ev_t["name"], dep_t["name"], oe, od, b, hakem, secimler),
           "piyasa_var": bool(piyasa), "elenen": elenen}
    _deftere(out, fx)
    with _KILIT:
        _ONB[fid] = (time.time(), out)
    return out


def _satir(olcu, taraf, cz, p_ust, oranlar):
    s = {"olcu": olcu, "taraf": taraf, "cizgi": cz, "p_ist": round(p_ust, 3)}
    if oranlar:
        t = 1 / oranlar["Üst"] + 1 / oranlar["Alt"]
        pp = (1 / oranlar["Üst"]) / t
        s.update({"oran_ust": oranlar["Üst"], "oran_alt": oranlar["Alt"], "p_piyasa": round(pp, 3),
                  "p": round(PIYASA_AGIRLIK * pp + (1 - PIYASA_AGIRLIK) * p_ust, 3)})
    else:
        s["p"] = s["p_ist"]
    return s


def _en_guclu(satirlar, n) -> dict | None:
    """Yalnız toplam çizgilerden: olasılığı SECIM_ARALIK içinde en uçta olan yön. Veri azsa seçim yok."""
    if n < 6:
        return None
    aday = []
    for s in satirlar:
        if s["taraf"] != "toplam":
            continue
        for yon, p, oran in (("Üst", s["p"], s.get("oran_ust")), ("Alt", 1 - s["p"], s.get("oran_alt"))):
            if SECIM_ARALIK[0] <= p <= SECIM_ARALIK[1]:
                aday.append({"olcu": s["olcu"], "cizgi": s["cizgi"], "secim": yon, "p": round(p, 3), "oran": oran,
                             "deger": round(p * oran - 1, 3) if oran else None,
                             "piyasa_destekli": "p_piyasa" in s})
    if not aday:
        return None
    # en "güvenli": olasılığı en yüksek; eşitlikte oranlı olan
    aday.sort(key=lambda a: (-a["p"], a["oran"] is None))
    return aday[0]


ADLAR = {"gol": "Gol", "korner": "Korner", "kart": "Kart"}


def _yorum(ev, dep, oe, od, b, hakem, sec) -> list[str]:
    l = []
    if oe.get("n") and od.get("n"):
        l.append(f"Form: {ev} son {oe['n']} maçta {oe['seri']} (maç başı {oe['puan_mac']} puan), "
                 f"{dep} {od['seri']} ({od['puan_mac']} puan).")
        l.append(f"Gol: {ev} maç başı {oe['gol_at']} atıp {oe['gol_ye']} yiyor; {dep} {od['gol_at']} atıp {od['gol_ye']} yiyor. "
                 f"2.5 Üst {oe['ust25']}/{oe['n']} ve {od['ust25']}/{od['n']}, KG {oe['kg']}/{oe['n']} ve {od['kg']}/{od['n']}.")
        if oe.get("kor_at") is not None and od.get("kor_at") is not None:
            l.append(f"Korner: {ev} {oe['kor_at']} kullanıp {oe['kor_ye']} veriyor, {dep} {od['kor_at']} kullanıp {od['kor_ye']} veriyor "
                     f"→ beklenen toplam ~{b['korner']['toplam']} ({ev} {b['korner']['ev']}, {dep} {b['korner']['dep']}).")
        if oe.get("kart") is not None and od.get("kart") is not None:
            l.append(f"Kart: {ev} maç başı {oe['kart']}, {dep} {od['kart']} kart görüyor"
                     + (f"; hakem {hakem['ad']} {hakem['mac']} maçta ortalama {hakem['kart_mac']} kart" if hakem else "")
                     + f" → beklenen toplam ~{b['kart']['toplam']}.")
    for olcu in ("gol", "korner", "kart"):
        s = sec.get(olcu)
        if s:
            l.append(f"📌 {ADLAR[olcu]}: {s['cizgi']} {s['secim']} · olasılık %{round(s['p'] * 100)}"
                     + (f" · oran {s['oran']}" + (f" (değer {s['deger']:+.0%})" if s.get('deger') is not None else "") if s.get("oran") else " · oran yok")
                     + ("" if s["piyasa_destekli"] else " · yalnız istatistik"))
    if not any(sec.values()):
        l.append("Veri az ya da olasılıklar kararsız: istatistikçinin net bir seçimi yok.")
    return l


def _deftere(a: dict, fx: dict) -> None:
    if fx["fixture"]["status"]["short"] not in ("NS", "TBD"):
        return
    try:
        import yayin
        for olcu, s in (a.get("secimler") or {}).items():
            if not s:
                continue
            if olcu == "gol":
                kural = {"pazar": "Alt/Üst", "secim": s["secim"], "cizgi": s["cizgi"]}
            else:
                kural = {"tip": "istat", "olcu": olcu, "taraf": "toplam", "cizgi": s["cizgi"], "secim": s["secim"]}
            yayin.kaydet(a["fid"], a["mac"], fx["fixture"]["date"], f"ist_{olcu}", f"{ADLAR[olcu]} {s['cizgi']} {s['secim']}",
                         kural, s.get("oran"), s["p"], "piyasa+istatistik" if s["piyasa_destekli"] else "yalnız istatistik")
    except Exception:
        pass


def sonuc(kural: dict, fx: dict) -> str:
    """Korner/kart toplam kuralını bitmiş maç detayıyla sonuçlandırır."""
    ev, dep = fx["teams"]["home"]["id"], fx["teams"]["away"]["id"]
    if kural["olcu"] == "korner":
        a, b_ = _stat(fx, ev, "Corner Kicks"), _stat(fx, dep, "Corner Kicks")
        if a is None or b_ is None:
            return "belirsiz"
        t = {"toplam": a + b_, "ev": a, "dep": b_}[kural.get("taraf", "toplam")]
    else:
        a, b_ = _kart(fx, ev), _kart(fx, dep)
        if a is None or b_ is None:
            return "belirsiz"
        t = a + b_
    ust = t > kural["cizgi"]
    return "kazandi" if ust == (kural["secim"] == "Üst") else "kaybetti"


# ------------------------------------------------------------------ arka plan takibi
def gunluk_tarama(api, en_fazla: int = 30) -> int:
    """Önemli liglerde önümüzdeki 14 saatte başlayacak maçları analiz eder (deftere yazar). Kota korunur."""
    try:
        import gunluk as GN
        kalan = int(api.kalan_istek or 99999)
        if kalan < 2500:
            return 0
        simdi = datetime.now()
        maclar = []
        for t in {simdi.strftime("%Y-%m-%d"), (simdi + timedelta(hours=14)).strftime("%Y-%m-%d")}:
            maclar += api.gunun_maclari(t) or []
        yapilan = 0
        maclar = [f for f in maclar if f["fixture"]["status"]["short"] == "NS" and f["league"]["id"] in GN.ONEMLI
                  and 0 < (f["fixture"]["timestamp"] - time.time()) < 14 * 3600]
        maclar.sort(key=lambda f: -GN.ONEMLI.get(f["league"]["id"], 0))
        for f in maclar:
            if yapilan >= en_fazla:
                break
            with _KILIT:
                if f["fixture"]["id"] in _ONB:
                    continue
            analiz(api, f)
            yapilan += 1
        return yapilan
    except Exception:
        return 0


def dongu(api_fn):
    """Sunucuyla başlar: 3 saatte bir tarama (09:00-23:00)."""
    time.sleep(120)
    while True:
        try:
            if 9 <= datetime.now().hour <= 23:
                gunluk_tarama(api_fn())
        except Exception:
            pass
        time.sleep(3 * 3600)
