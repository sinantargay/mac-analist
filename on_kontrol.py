"""✅ Maç öncesi kontrol listesi: her analiz ve bahis kararı bu beş öncelikten geçer (kullanıcının belirlediği sırayla).

  1. Bir önceki maçın istatistikleri (her iki takım): skor, şut/isabet, xG, topa sahip olma, korner, kart.
  2. Sakat ve cezalı takibi: bu maçın eksikleri + önceki maça göre değişen (yeni eksik / dönen).
  3. Saha zemini ve hava durumu: stadın zemini (çim / suni çim), maç saatindeki sıcaklık, yağış, rüzgâr (Open-Meteo).
  4. İç saha / dış saha gol istatistikleri: ev sahibinin evinde, deplasmanın dışarıda attığı ve yediği; gol yemeden / gol atamadan.
  5. Hakem: maç başı kart, penaltı, ev sahibi kazanma / beraberlik / deplasman yüzdeleri.
     (TFF gözlemci raporları kamuya açık değil; elde edilirse elle eklenir.)

Her madde: durum "tamam" | "uyari" | "eksik", kısa metin ve bahis kararını etkileyen bayraklar ("az_gol", "cok_kart", ...).
Bayraklar onyorum._karar'daki "bahis kapısı"nda kullanılır: çelişen seçim oynanmaz, eksik veri "izle"ye düşürür.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

VERI = Path(__file__).with_name("veri")
_ONB: dict[int, tuple[float, dict]] = {}
_KILIT = threading.Lock()
TTL = 1800


# ------------------------------------------------------------------ 1. önceki maç
def _onceki_mac(api, tid: int, fid_bu: int) -> dict | None:
    import istatistik as IS
    ms = IS.takim_gecmisi(api, tid, n=3)
    ms = [m for m in ms if m["fid"] != fid_bu]
    if not ms:
        return None
    m = dict(ms[0])
    try:
        d = IS._detaylar(api, [m["fid"]]).get(m["fid"]) or {}
        m["xg"] = _float(_ham(d, tid, "expected_goals"))
        rakip_id = next((t["team"]["id"] for t in d.get("statistics") or [] if t["team"]["id"] != tid), None)
        m["xg_rakip"] = _float(_ham(d, rakip_id, "expected_goals")) if rakip_id else None
        m["topla"] = IS._stat(d, tid, "Ball Possession")
    except Exception:
        pass
    return m


def _ham(f: dict, tid, ad: str):
    for b in f.get("statistics") or []:
        if (b.get("team") or {}).get("id") == tid:
            for x in b.get("statistics") or []:
                if x.get("type") == ad:
                    return x.get("value")
    return None


def _float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _mac_metni(ad: str, m: dict | None) -> str:
    if not m:
        return f"{ad}: önceki maç verisi yok."
    s = f"{ad} son maç ({m['tarih'][5:]}, {m['yer']}, {m['rakip']}): {m['at']}-{m['ye']}"
    ek = []
    if m.get("sut") is not None:
        ek.append(f"şut {m['sut']} (isabet {m.get('isabet')})")
    if m.get("xg") is not None:
        ek.append(f"xG {m['xg']:.2f}" + (f"–{m['xg_rakip']:.2f}" if m.get("xg_rakip") is not None else ""))
    if m.get("topla") is not None:
        ek.append(f"topla oynama %{m['topla']}")
    if m.get("kor_at") is not None:
        ek.append(f"korner {m['kor_at']}-{m['kor_ye']}")
    if m.get("kart") is not None:
        ek.append(f"kart {m['kart']}")
    if ek:
        s += " · " + ", ".join(ek)
    # skoru yansıtmayan performans: ders çıkarılacak işaret
    if m.get("xg") is not None and m.get("xg_rakip") is not None:
        if m["at"] > m["ye"] and m["xg"] < m["xg_rakip"] - 0.5:
            s += " ⚠ skor oyunun üstünde (şanslı galibiyet)"
        elif m["at"] < m["ye"] and m["xg"] > m["xg_rakip"] + 0.5:
            s += " ↑ oyun skordan iyiydi (şanssız yenilgi)"
    return s + "."


# ------------------------------------------------------------------ 2. sakat / cezalı
def _eksik_listesi(api, fid: int) -> dict[int, list]:
    try:
        r = api.get("injuries", ttl=1800, fixture=fid) or []
    except Exception:
        return {}
    out: dict[int, list] = {}
    for i in r:
        out.setdefault(i["team"]["id"], []).append({"ad": i["player"]["name"],
                                                  "tur": "şüpheli" if "Question" in (i["player"].get("type") or "") else "yok",
                                                  "neden": i["player"].get("reason") or ""})
    return out


# ------------------------------------------------------------------ 3. saha ve hava
def _getjson(url: str, zaman_asimi: int = 8):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "MacAnalist/1.0"}), timeout=zaman_asimi) as r:
        return json.loads(r.read().decode())


def _konum(sehir: str, ulke: str | None) -> tuple[float, float] | None:
    dosya = VERI / "konum_onbellek.json"
    try:
        onb = json.loads(dosya.read_text(encoding="utf-8"))
    except Exception:
        onb = {}
    k = f"{sehir}|{ulke or ''}"
    if k in onb:
        return tuple(onb[k]) if onb[k] else None
    try:
        q = urllib.parse.urlencode({"name": sehir.split(",")[0].strip(), "count": 5, "language": "en"})
        r = _getjson(f"https://geocoding-api.open-meteo.com/v1/search?{q}").get("results") or []
        if ulke:
            r = [x for x in r if (x.get("country") or "").lower().startswith(ulke.lower()[:4])] or r
        v = (r[0]["latitude"], r[0]["longitude"]) if r else None
    except Exception:
        return None
    onb[k] = v
    try:
        VERI.mkdir(exist_ok=True)
        dosya.write_text(json.dumps(onb, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return v


def hava_durumu(sehir: str, ulke: str | None, baslama_iso: str) -> dict | None:
    konum = _konum(sehir, ulke) if sehir else None
    if not konum:
        return None
    t = datetime.fromisoformat(baslama_iso)
    t = t.astimezone(timezone.utc).replace(tzinfo=None) if t.tzinfo else t
    gun = t.strftime("%Y-%m-%d")
    q = urllib.parse.urlencode({"latitude": konum[0], "longitude": konum[1], "timezone": "UTC",
                                "hourly": "temperature_2m,precipitation,precipitation_probability,wind_speed_10m",
                                "start_date": gun, "end_date": gun})
    try:
        h = _getjson(f"https://api.open-meteo.com/v1/forecast?{q}")["hourly"]
    except Exception:
        return None
    # maç saati (UTC) ve sonraki saat
    saatler = [i for i, z in enumerate(h["time"]) if z[:13] >= t.strftime("%Y-%m-%dT%H")][:2] or [len(h["time"]) - 1]
    al = lambda a: [h[a][i] for i in saatler if h[a][i] is not None]
    yag, olas, ruz, sic = al("precipitation"), al("precipitation_probability"), al("wind_speed_10m"), al("temperature_2m")
    return {"sicaklik": round(sum(sic) / len(sic), 1) if sic else None, "yagis_mm": round(sum(yag), 1) if yag else 0,
            "yagis_olasilik": max(olas) if olas else None, "ruzgar_kmh": round(max(ruz)) if ruz else None}


def _zemin(api, venue_id: int | None) -> str | None:
    if not venue_id:
        return None
    try:
        v = (api.get("venues", ttl=30 * 86400, id=venue_id) or [{}])[0]
    except Exception:
        return None
    z = (v.get("surface") or "").lower()
    return "suni çim" if "artificial" in z else "doğal çim" if "grass" in z else (z or None)


# ------------------------------------------------------------------ 4. iç / dış saha gol
def _saha_gol(api, lig: int, sezon: int, tid: int, yer: str) -> dict | None:
    try:
        r = api.takim_istatistik(lig, sezon, tid)
    except Exception:
        return None
    if isinstance(r, list):
        r = r[0] if r else None
    if not r:
        return None
    k = "home" if yer == "ev" else "away"
    g = r.get("goals") or {}
    oyn = ((r.get("fixtures") or {}).get("played") or {}).get(k) or 0
    if not oyn:
        return None
    _f = lambda x: _float(x) or 0.0
    return {"mac": oyn, "at": _f(((g.get("for") or {}).get("average") or {}).get(k)),
            "ye": _f(((g.get("against") or {}).get("average") or {}).get(k)),
            "gol_yemedi": ((r.get("clean_sheet") or {}).get(k)) or 0,
            "atamadi": ((r.get("failed_to_score") or {}).get(k)) or 0}


# ------------------------------------------------------------------ ana
def uret(api, fx: dict, zorla: bool = False) -> dict:
    fid = fx["fixture"]["id"]
    with _KILIT:
        o = _ONB.get(fid)
    if o and not zorla and time.time() - o[0] < TTL:
        return o[1]
    ev_t, dep_t = fx["teams"]["home"], fx["teams"]["away"]
    ev, dep = ev_t["name"], dep_t["name"]
    lig, sezon = fx["league"]["id"], fx["league"]["season"]
    maddeler, bayrak = [], set()

    # 1
    me, md = _onceki_mac(api, ev_t["id"], fid), _onceki_mac(api, dep_t["id"], fid)
    maddeler.append({"no": 1, "baslik": "Bir önceki maçın istatistikleri", "durum": "tamam" if me and md else "eksik",
                     "satirlar": [_mac_metni(ev, me), _mac_metni(dep, md)]})

    # 2
    ek = _eksik_listesi(api, fid)
    s2, durum2 = [], "tamam"
    for t in (ev_t, dep_t):
        l = ek.get(t["id"]) or []
        yok = [x["ad"] for x in l if x["tur"] == "yok"]
        sup = [x["ad"] for x in l if x["tur"] == "şüpheli"]
        cez = [x["ad"] for x in l if "suspend" in x["neden"].lower() or "card" in x["neden"].lower()]
        s2.append(f"{t['name']}: " + (f"yok {len(yok)} ({', '.join(yok[:6])})" if yok else "bildirilen eksik yok")
                  + (f"; cezalı: {', '.join(cez)}" if cez else "") + (f"; şüpheli: {', '.join(sup[:4])}" if sup else "") + ".")
        if sup:
            durum2 = "uyari"
        if len(yok) >= 4:
            bayrak.add(f"cok_eksik_{'ev' if t is ev_t else 'dep'}")
    try:
        kd = api.get("fixtures/lineups", ttl=300, fixture=fid) or []
    except Exception:
        kd = []
    if kd:
        s2.append("✅ İlk 11'ler açıklandı: " + " · ".join(f"{k['team']['name']} ({k.get('formation') or '?'})" for k in kd) + ".")
    else:
        s2.append("İlk 11 henüz açıklanmadı (genelde maçtan ~60 dk önce): kesin karar ondan sonra.")
        bayrak.add("kadro_yok")
    maddeler.append({"no": 2, "baslik": "Sakat ve cezalı takibi", "durum": durum2, "satirlar": s2})

    # 3
    ven = fx["fixture"].get("venue") or {}
    zemin = _zemin(api, ven.get("id"))
    hava = hava_durumu(ven.get("city") or "", fx["league"].get("country"), fx["fixture"]["date"])
    s3, durum3 = [], "tamam"
    s3.append(f"Stat: {ven.get('name') or '?'} ({ven.get('city') or '?'}) · zemin: {zemin or 'bilinmiyor'}.")
    if zemin == "suni çim":
        s3.append("Suni çim: ev sahibi zemine alışkın; deplasman takımı için dezavantaj sayılır.")
        bayrak.add("suni_cim")
    if hava:
        s3.append(f"Maç saatinde hava: {hava['sicaklik']}°C, yağış {hava['yagis_mm']} mm"
                  + (f" (olasılık %{hava['yagis_olasilik']})" if hava.get("yagis_olasilik") is not None else "")
                  + f", rüzgâr {hava['ruzgar_kmh']} km/sa.")
        if hava["yagis_mm"] >= 3:
            s3.append("⚠ Yoğun yağış: ağır zemin, pas oyunu zorlaşır; Üst bahislerinde temkin (etkisi küçük ama yönü Alt).")
            bayrak.add("yogun_yagis"); durum3 = "uyari"
        if (hava.get("ruzgar_kmh") or 0) >= 35:
            s3.append("⚠ Sert rüzgâr: uzun top ve şut isabeti düşer; gol beklentisi biraz azalır.")
            bayrak.add("sert_ruzgar"); durum3 = "uyari"
        if hava.get("sicaklik") is not None and hava["sicaklik"] <= 0:
            s3.append("❄ Dondurucu soğuk: zemin sertleşebilir.")
            durum3 = "uyari"
    else:
        s3.append("Hava durumu alınamadı.")
        durum3 = "eksik"
    maddeler.append({"no": 3, "baslik": "Saha zemini ve hava durumu", "durum": durum3, "satirlar": s3, "hava": hava, "zemin": zemin})

    # 4
    ge, gd = _saha_gol(api, lig, sezon, ev_t["id"], "ev"), _saha_gol(api, lig, sezon, dep_t["id"], "dep")
    s4 = []
    if ge:
        s4.append(f"{ev} evinde ({ge['mac']} maç): maç başı {ge['at']:.2f} atıyor, {ge['ye']:.2f} yiyor; "
                  f"{ge['gol_yemedi']} maçta gol yemedi, {ge['atamadi']} maçta gol atamadı.")
    if gd:
        s4.append(f"{dep} deplasmanda ({gd['mac']} maç): maç başı {gd['at']:.2f} atıyor, {gd['ye']:.2f} yiyor; "
                  f"{gd['gol_yemedi']} maçta gol yemedi, {gd['atamadi']} maçta gol atamadı.")
    if ge and gd:
        beklenen = (ge["at"] + gd["ye"]) / 2 + (gd["at"] + ge["ye"]) / 2
        s4.append(f"Bu iki sahaya göre beklenen toplam gol ~{beklenen:.1f}.")
        if beklenen <= 2.1:
            bayrak.add("az_gol")
        elif beklenen >= 3.1:
            bayrak.add("cok_gol")
    maddeler.append({"no": 4, "baslik": "İç saha / dış saha gol istatistikleri", "durum": "tamam" if ge and gd else "eksik",
                     "satirlar": s4 or ["Lig istatistiği bulunamadı."]})

    # 5
    s5, durum5 = [], "eksik"
    hakem_adi = fx["fixture"].get("referee")
    try:
        import hakem as HK
        hv = HK.yonetici(api).lig_ve_hakem(lig, sezon, hakem_adi)
        h, lo = hv.get("hakem"), hv.get("lig") or {}
        if h and h.get("mac", 0) >= 3:
            durum5 = "tamam"
            kart = h["sari_mac"] + h["kirmizi_mac"]
            lig_kart = (lo.get("sari_mac") or 0) + (lo.get("kirmizi_mac") or 0)
            s5.append(f"Hakem {h['ad']} ({h['mac']} maç): maç başı {h['sari_mac']} sarı, {h['kirmizi_mac']} kırmızı "
                      f"(lig ortalaması {lo.get('sari_mac')} sarı)"
                      + (f", {h['penalti_mac']} penaltı" if h.get("penalti_mac") is not None else "") + ".")
            if h.get("ev_yuzde") is not None:
                s5.append(f"Yönettiği maçlarda ev sahibi %{round(h['ev_yuzde'] * 100)} kazandı, "
                          f"%{round(h['ber_yuzde'] * 100)} berabere, deplasman %{round(h['dep_yuzde'] * 100)}.")
            if lig_kart and kart >= lig_kart * 1.2:
                bayrak.add("cok_kart"); s5.append("Kartçı hakem: kart Üst yönünü destekler.")
            elif lig_kart and kart <= lig_kart * 0.8:
                bayrak.add("az_kart"); s5.append("Kart göstermeyen hakem: kart Alt yönünü destekler.")
        elif hakem_adi:
            s5.append(f"Hakem {hakem_adi}: bu ligde yeterli maçı yok ya da veri hazırlanıyor.")
        else:
            s5.append("Hakem henüz açıklanmadı.")
    except Exception:
        s5.append("Hakem verisi alınamadı.")
    s5.append("TFF gözlemci raporları kamuya açık değil; sistem bunları otomatik okuyamaz.")
    maddeler.append({"no": 5, "baslik": "Hakem", "durum": durum5, "satirlar": s5})

    eksik = [m["no"] for m in maddeler if m["durum"] == "eksik"]
    out = {"fid": fid, "zaman": time.time(), "maddeler": maddeler, "bayraklar": sorted(bayrak),
           "tamamlanma": f"{5 - len(eksik)}/5", "eksik_maddeler": eksik}
    with _KILIT:
        _ONB[fid] = (time.time(), out)
    return out


# ------------------------------------------------------------------ bahis kapısı
def kapi(secim: dict, kontrol: dict | None) -> tuple[bool, str | None]:
    """Seçim kontrol listesiyle çelişiyor mu? (geçer, neden)"""
    if not kontrol:
        return True, None
    b = set(kontrol.get("bayraklar") or [])
    baslik = (secim.get("baslik") or "").lower()
    k = secim.get("kural") or {}
    ust = k.get("secim") == "Üst" or "üst" in baslik.split(":")[-1]
    alt = k.get("secim") == "Alt" or "alt" in baslik.split(":")[-1]
    gol_pazari = secim.get("pazar") in ("Alt/Üst", "KG") or "gol" in baslik or k.get("pazar") == "Alt/Üst"
    if gol_pazari and ust and b & {"yogun_yagis", "sert_ruzgar", "az_gol"}:
        return False, "Üst seçimi kontrol listesiyle çelişiyor (" + ", ".join(sorted(b & {"yogun_yagis", "sert_ruzgar", "az_gol"})) + ")"
    if gol_pazari and alt and "cok_gol" in b:
        return False, "Alt seçimi iç/dış saha gol istatistiğiyle çelişiyor"
    if k.get("olcu") == "kart":
        if k.get("secim") == "Üst" and "az_kart" in b:
            return False, "Kart Üst, kart göstermeyen hakemle çelişiyor"
        if k.get("secim") == "Alt" and "cok_kart" in b:
            return False, "Kart Alt, kartçı hakemle çelişiyor"
    return True, None
