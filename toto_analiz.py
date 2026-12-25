"""Spor Toto maç analizi: banko, şartlı favori, dengeli ve sürpriz adayı maçlar gerekçesiyle.

Kurallar sabittir ve ekranda yazılır; aynı veriye her zaman aynı sınıf verilir. Olasılık büroların ortak
görüşünden gelir. Form, eksik ve saha bilgisi olasılığı DEĞİŞTİRMEZ (oranlar bunları zaten içerir);
yalnız bankoyu "şartlı"ya düşürebilir ya da sürpriz gerekçesi olarak gösterilir.
"""
from __future__ import annotations

import math
import statistics
import time

import toto_kupon as TK

BANKO, GUCLU, DENGELI = 0.60, 0.70, 0.45
AD = {"1": "ev sahibi kazanır", "0": "beraberlik", "2": "deplasman kazanır"}
KURALLAR = {
    "banko": "Favorinin olasılığı en az %60 ve bütün güvenlik kontrolleri temiz. %70 ve üstü 'güçlü banko'.",
    "sartli": "Olasılık %60'ın üstünde ama en az bir güvenlik kontrolü takıldı ya da bilgisi eksik. Tek oynanabilir, körü körüne güvenilmez.",
    "surpriz": "Favori var (%45-60) ama maçların neredeyse yarısında kazanamıyor; kuponların en çok yattığı grup.",
    "dengeli": "Hiçbir sonuç %45'e ulaşmıyor. Favori yok; çift ya da üçlü oynanır.",
    "veri_yok": "Maç için oran bulunamadı; sınıf verilmez.",
}


# ---------------------------------------------------------------- piyasa: büroların ortak görüşü
def konsensus(odds: list) -> dict | None:
    """Her büronun maç sonucu oranından marj çıkarılır, medyan alınır. En az 3 büro gerekir."""
    satir = []
    for b in ((odds or [{}])[0] or {}).get("bookmakers") or []:
        for bet in b.get("bets") or []:
            if bet.get("name") != "Match Winner":
                continue
            o = {{"Home": "1", "Draw": "0", "Away": "2"}.get(v.get("value")): v.get("odd") for v in bet.get("values") or []}
            try:
                ters = {k: 1 / float(o[k]) for k in "102"}
            except (KeyError, TypeError, ValueError, ZeroDivisionError):
                break
            t = sum(ters.values())
            if 0.98 <= t <= 1.25:                         # bozuk/eksik oran satırı alınmaz
                satir.append({k: v / t for k, v in ters.items()})
            break
    if len(satir) < 3:
        return None
    med = {k: statistics.median(s[k] for s in satir) for k in "102"}
    t = sum(med.values())
    return {"p": {k: v / t for k, v in med.items()}, "n": len(satir),
            "aralik": {k: [round(min(s[k] for s in satir), 3), round(max(s[k] for s in satir), 3)] for k in "102"}}


# ---------------------------------------------------------------- maç verisi
def veri_topla(api, fx: dict) -> dict:
    """Form, son maç arası, saha performansı ve eksikler. Alınamayan alan boş kalır, uydurulmaz."""
    import istatistik as IS
    import on_kontrol as OK
    out = {"zaman": time.time()}
    bas = fx["fixture"].get("timestamp") or 0
    lig, sezon = fx["league"]["id"], fx["league"]["season"]
    try:                                                  # boş liste "eksik yok" değil "liste yok" demektir
        ham = api.get("injuries", ttl=1800, fixture=fx["fixture"]["id"])
        eksik = OK._eksik_listesi(api, fx["fixture"]["id"]) if ham else None
    except Exception:
        eksik = None
    for yer, k in (("ev", "home"), ("dep", "away")):
        t = fx["teams"][k]
        d = {"ad": t["name"]}
        try:
            ms = [m for m in IS.takim_gecmisi(api, t["id"], n=8) if m["fid"] != fx["fixture"]["id"] and "Friendl" not in m["lig"]][:5]
            if ms:
                d["seri"] = "".join("G" if m["at"] > m["ye"] else "B" if m["at"] == m["ye"] else "M" for m in ms)
                d["puan"] = sum({"G": 3, "B": 1, "M": 0}[c] for c in d["seri"])
                from datetime import date, datetime
                d["dinlenme"] = (datetime.fromtimestamp(bas).date() - date.fromisoformat(ms[0]["tarih"])).days if bas else None
        except Exception:
            pass
        try:
            s = OK._saha_gol(api, lig, sezon, t["id"], yer)
            if s:
                d["saha"] = {"mac": s["mac"], "at": s["at"], "ye": s["ye"]}
        except Exception:
            pass
        if eksik is not None:
            yok = [x["ad"] for x in eksik.get(t["id"]) or [] if x["tur"] == "yok"]
            d["eksik"], d["eksik_ad"] = len(yok), yok[:6]
        out[yer] = d
    return out


# ---------------------------------------------------------------- sınıflandırma
_y = lambda x: f"%{round(x * 100)}"


def _hareket(m: dict, fav: str) -> float | None:
    """Favorinin olasılığı ilk hesaptan bu yana ne kadar değişti (varsayılan değerler sayılmaz)."""
    t = [x["p"] for x in m.get("tarihce") or [] if x.get("oranli")]
    return t[-1][fav] - t[0][fav] if len(t) >= 2 else None


ORAN_OMRU, VERI_OMRU = 6 * 3600, 24 * 3600               # bundan eski bilgiyle banko denmez


def mac_analizi(m: dict, an: float | None = None) -> dict:
    """an: bilginin tazeliğinin ölçüldüğü an (varsayılan: şimdi)."""
    an = an or time.time()
    p = m.get("p") or {}
    fav = max("102", key=lambda k: p.get(k, 0)) if p else None
    if not p or "varsayılan" in (m.get("kaynak") or "") or not m.get("piyasa_p") and not m.get("oranlar"):
        return {"sira": m["sira"], "sinif": "veri_yok", "fav": None, "neden": [KURALLAR["veri_yok"]], "kontroller": [],
                "surpriz_sonuc": None}
    pf, v = p[fav], m.get("veri") or {}
    taraf, rakip = ("ev", "dep") if fav == "1" else ("dep", "ev")
    ad = {"1": m["ev"], "2": m["dep"], "0": "Beraberlik"}
    f, r = v.get(taraf) or {}, v.get(rakip) or {}
    kont = []                                             # (ad, temiz mi / None=veri yok, açıklama)
    if fav == "0":
        return {"sira": m["sira"], "sinif": "dengeli", "fav": fav, "p_fav": round(pf, 4), "kontroller": [],
                "neden": ["En olası sonuç beraberlik; tek oynanacak bir favori yok."], "surpriz_sonuc": None}
    b = m.get("burolar")
    if b and an - (b.get("zaman") or 0) > ORAN_OMRU:
        kont.append(("Büroların görüşü", None, "Büro oranları 6 saatten eski; tazelenmeden güvenilmez."))
    elif b:
        a = b["aralik"][fav]
        kont.append(("Büroların görüşü", a[1] - a[0] <= 0.08 and a[0] >= 0.5 * (pf >= BANKO),
                     f"{b['n']} büro {ad[fav]} için {_y(a[0])}-{_y(a[1])} veriyor."))
    else:
        kont.append(("Büroların görüşü", None, "Yeterli sayıda büro oranı yok; tek kaynağa dayanıyor."))
    mp = m.get("model_p")
    if mp:
        mf = max("102", key=lambda k: mp[k])
        kont.append(("Bağımsız model", mf == fav, f"Gol modelimiz {ad[mf]} diyor ({_y(mp[mf])})." if mf != fav else
                     f"Gol modelimiz de aynı tarafı görüyor ({_y(mp[fav])})."))
    else:
        kont.append(("Bağımsız model", None, "Gol modeli bu maç için hesaplanamadı."))
    if v and an - (v.get("zaman") or 0) > VERI_OMRU:
        v, f, r = {}, {}, {}
    h = _hareket(m, fav)
    if h is not None:
        kont.append(("Oran hareketi", h > -0.04, f"İlk hesaptan bu yana {ad[fav]} olasılığı {h * 100:+.0f} puan değişti."))
    if f.get("eksik") is not None:
        kont.append(("Favorinin eksikleri", f["eksik"] < 6, f"{ad[fav]}: {f['eksik']} eksik" +
                     (f" ({', '.join(f['eksik_ad'][:4])})." if f.get("eksik_ad") else ".")))
    else:
        kont.append(("Favorinin eksikleri", None, "Sakat/cezalı listesi alınamadı."))
    if f.get("seri") and r.get("seri"):
        kont.append(("Form", f["puan"] >= 5 and f["puan"] - r["puan"] > -5,
                     f"Son 5 maç (yeniden eskiye): {ad[fav]} {f['seri']} ({f['puan']} puan), {ad['2' if fav == '1' else '1']} {r['seri']} ({r['puan']} puan)."))
    else:
        kont.append(("Form", None, "Son maç bilgisi alınamadı."))
    s = f.get("saha")
    if s and s["mac"] >= 4:
        kont.append(("Saha performansı", s["at"] > s["ye"],
                     f"{ad[fav]} {'evinde' if fav == '1' else 'deplasmanda'} maç başı {s['at']:.1f} atıyor, {s['ye']:.1f} yiyor ({s['mac']} maç)."))
    else:
        kont.append(("Saha performansı", None, "Bu sezon iç/dış saha için yeterli maç yok."))
    if f.get("dinlenme") is not None and f["dinlenme"] <= 3:
        kont.append(("Dinlenme", False, f"{ad[fav]} {f['dinlenme']} gün önce maç oynadı."))
    if m.get("uyari"):
        kont.append(("Veri uyarısı", False, m["uyari"]))
    kotu = [k for k in kont if k[1] is False]
    eksik = [k for k in kont if k[1] is None]
    alt = max((k for k in "102" if k != fav), key=lambda k: p[k])
    neden = [f"{ad[fav]} {_y(pf)} favori. 10 kez oynansa yaklaşık {round((1 - pf) * 10)} kez favori kazanamaz."]
    if pf >= BANKO:
        sinif = "banko" if not kotu and not eksik else "sartli"
        neden += [k[2] for k in (kont if sinif == "banko" else kotu + eksik)]
    elif pf >= DENGELI:
        sinif = "surpriz"
        neden.append(f"Favori dışındaki en olası sonuç: {ad[alt] + ' kazanır' if alt != '0' else 'beraberlik'} ({_y(p[alt])}).")
        neden += [k[2] for k in kotu] or ["Kontrollerde favori aleyhine ayrı bir işaret yok; risk yalnız olasılıktan geliyor."]
    else:
        sinif = "dengeli"
        neden = [f"Hiçbir sonuç %45'e ulaşmıyor: 1 {_y(p['1'])}, 0 {_y(p['0'])}, 2 {_y(p['2'])}. Bir tarafı seçmek yazı turaya yakın."]
    halk = TK.halk_payi(p)
    return {"sira": m["sira"], "sinif": sinif, "guclu": sinif == "banko" and pf >= GUCLU, "fav": fav, "p_fav": round(pf, 4),
            "p_yatma": round(1 - pf, 4), "isaret": len(kotu), "neden": neden,
            "kontroller": [{"ad": a, "temiz": t, "metin": x} for a, t, x in kont],
            "surpriz_sonuc": alt if sinif == "surpriz" else None, "p_surpriz": round(p[alt], 4),
            "halk_fav": round(halk[fav], 3)}


def hafta_analizi(d: dict, an: float | None = None) -> dict:
    """Haftanın bütün maçları. Kapanıştan sonra dondurulmuş olasılıklar kullanılır; biten maç sonucu sızmaz."""
    ms = []
    for m in d.get("maclar") or []:
        x = {**m, "p": m.get("kapanis_p") or m.get("p")}
        if m.get("sonuc") and not m.get("kapanis_p"):
            continue                                      # kapanış olasılığı yoksa sonuçtan geriye analiz yapılmaz
        ms.append(mac_analizi(x, an))
    sec = lambda s: [a for a in ms if a["sinif"] == s]
    banko = sorted(sec("banko"), key=lambda a: -a["p_fav"])
    # sürpriz sırası: aleyhte işaret sayısı, sonra favorinin kazanamama ihtimali
    surpriz = sorted(sec("surpriz"), key=lambda a: (-a["isaret"], -a["p_yatma"]))
    favoriler = [a["p_fav"] for a in ms if a["fav"]]
    out = {"maclar": {a["sira"]: a for a in ms}, "banko": [a["sira"] for a in banko],
           "sartli": [a["sira"] for a in sorted(sec("sartli"), key=lambda a: -a["p_fav"])],
           "surpriz": [a["sira"] for a in surpriz], "dengeli": [a["sira"] for a in sec("dengeli")],
           "veri_yok": [a["sira"] for a in sec("veri_yok")], "kurallar": KURALLAR,
           "beklenen_surpriz": round(sum(1 - x for x in favoriler), 1)}
    if banko:
        out["bankolar_birlikte"] = round(math.prod(a["p_fav"] for a in banko), 3)
    return out


def secim_nedeni(a: dict | None, sonuclar: list[str], kapsama: float, zorunlu: bool = False) -> str:
    if zorunlu:
        return "Bu seçimi siz sabitlediniz."
    if not a or a["sinif"] == "veri_yok":
        return "Oran yok; seçim ortalama değerlere dayanıyor."
    n = len(sonuclar)
    if n == 3:
        return "Üç sonuç da açık: maç kuponu yatıramaz."
    if n == 2:
        return f"Tek sonuç riskli; bu ikisi maçı {_y(kapsama)} kapsıyor."
    if a["sinif"] in ("banko", "sartli"):
        return f"{'Güçlü banko' if a.get('guclu') else 'Banko' if a['sinif'] == 'banko' else 'Şartlı favori'}: tek oynandı ({_y(kapsama)}). Yine de {_y(1 - kapsama)} ihtimalle yatar."
    return f"Zorunlu tek: bütçe daha riskli maçlara ayrıldı. Bu seçim {_y(1 - kapsama)} ihtimalle yatar."
