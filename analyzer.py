"""API verisini modele bağlar: maç -> olasılıklar -> oranlarla karşılaştırma -> değer listesi."""
from __future__ import annotations

import math
import etiket as ET
import re

import model as M
import yarilar as Y
from config import MIN_BEKLENEN_DEGER, MIN_OLASILIK, MAX_KASA_ORANI

SON_MATRIS: dict[int, dict] = {}
SON_MATRIS_IY: dict[int, dict | None] = {}        # kupon motoru için: maç başına son skor matrisi

CANLI_DURUMLAR = {"1H", "HT", "2H", "ET", "BT", "P", "LIVE", "INT"}


def _f(x):
    try:
        return float(str(x).replace("%", ""))
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- ayrıştırma
def takim_profili(ad: str, ist: dict | None) -> M.TakimProfili:
    if not ist:
        return M.TakimProfili(ad=ad)
    g = ist.get("goals", {})
    return M.TakimProfili(
        ad=ad,
        ic_saha_attigi=_f(g.get("for", {}).get("average", {}).get("home")),
        ic_saha_yedigi=_f(g.get("against", {}).get("average", {}).get("home")),
        dep_attigi=_f(g.get("for", {}).get("average", {}).get("away")),
        dep_yedigi=_f(g.get("against", {}).get("average", {}).get("away")),
        oynanan=int(ist.get("fixtures", {}).get("played", {}).get("total") or 0),
    )


def takim_kart_ort(ist: dict | None) -> tuple[float | None, int]:
    """Takımın sezonluk maç başı sarı kart ortalaması (teams/statistics'ten)."""
    if not ist:
        return None, 0
    oynanan = int(ist.get("fixtures", {}).get("played", {}).get("total") or 0)
    sari = ist.get("cards", {}).get("yellow") or {}
    toplam = sum(int((v or {}).get("total") or 0) for v in sari.values())
    return (toplam / oynanan if oynanan else None), oynanan


def kart_analizi(api, fx: dict, ist_ev, ist_dep, d: M.CanliDurum | None) -> dict:
    import hakem as H
    lig = fx["league"]
    hv = H.yonetici(api).lig_ve_hakem(lig["id"], lig["season"], fx["fixture"].get("referee"))
    lig_sari = hv["lig"]["sari_mac"]
    takim_ort = lig_sari / 2

    def buz(ort, n):                        # az maçta lig ortalamasına çek
        if ort is None:
            return takim_ort
        w = n / (n + 6)
        return w * ort + (1 - w) * takim_ort
    oe, ne = takim_kart_ort(ist_ev)
    od, nd = takim_kart_ort(ist_dep)
    onsel_ev, onsel_dep = buz(oe, ne), buz(od, nd)

    h = hv["hakem"]
    carpan = 1.0
    if h and h["mac"] >= 2 and lig_sari:
        w = h["mac"] / (h["mac"] + 4)
        carpan = w * (h["sari_mac"] / lig_sari) + (1 - w)
    kir_onsel = hv["lig"]["kirmizi_mac"]
    if h and h["mac"] >= 3:
        w = h["mac"] / (h["mac"] + 6)
        kir_onsel = w * h["kirmizi_mac"] + (1 - w) * kir_onsel

    canli = d is not None
    sonuc = M.kart_tahmini(
        d.dakika if canli else 0,
        d.sari_ev if canli else 0, d.sari_dep if canli else 0,
        d.kirmizi_ev if canli else 0, d.kirmizi_dep if canli else 0,
        onsel_ev, onsel_dep, carpan, kir_onsel,
        (d.skor_ev - d.skor_dep) if canli else 0, canli)
    if canli and d.sari_ev is None:
        sonuc["veri_notu"] = "Bu maçta canlı kart verisi gelmiyor; şimdiye kadar kart çıkmamış varsayıldı."
    tarz = None
    if h and h["mac"] >= 3:
        tarz = "sert" if carpan >= 1.12 else "yumuşak" if carpan <= 0.88 else "normal"
    sonuc["hakem"] = {
        "ad": (hv["hakem_adi"] or "").split(",")[0].strip() or None,
        "mac": h["mac"] if h else 0,
        "sari_mac": h["sari_mac"] if h else None, "kirmizi_mac": h["kirmizi_mac"] if h else None,
        "tarz": tarz, "veri_hazir": hv["hazir"],
    }
    sonuc["lig_sari_mac"] = lig_sari
    sonuc["takim_ort"] = {"ev": round(onsel_ev, 2), "dep": round(onsel_dep, 2)}
    return sonuc


def canli_durum(fx: dict) -> M.CanliDurum:
    ev_id = fx["teams"]["home"]["id"]
    d = M.CanliDurum(
        dakika=int(fx["fixture"]["status"].get("elapsed") or 0),
        skor_ev=int(fx["goals"].get("home") or 0),
        skor_dep=int(fx["goals"].get("away") or 0),
    )
    for e in fx.get("events", []) or []:
        if e.get("type") == "Card" and "Red" in (e.get("detail") or ""):
            if e["team"]["id"] == ev_id:
                d.kirmizi_ev += 1
            else:
                d.kirmizi_dep += 1
    d.gelen_istatistikler = sorted({s.get("type") for b in (fx.get("statistics") or [])
                                    for s in b.get("statistics", []) if s.get("value") is not None})
    sari_olay = {"ev": 0, "dep": 0}
    for e in fx.get("events", []) or []:
        if e.get("type") == "Card" and "Yellow" in (e.get("detail") or ""):
            sari_olay["ev" if e["team"]["id"] == ev_id else "dep"] += 1
    d.sari_ev, d.sari_dep = (sari_olay["ev"], sari_olay["dep"]) if fx.get("events") else (None, None)
    for blok in fx.get("statistics", []) or []:
        ev_mi = blok["team"]["id"] == ev_id
        for s in blok.get("statistics", []):
            t, v = s.get("type"), s.get("value")
            if t == "expected_goals":
                setattr(d, "xg_ev" if ev_mi else "xg_dep", _f(v))
            elif t == "Shots on Goal":
                setattr(d, "isabetli_sut_ev" if ev_mi else "isabetli_sut_dep", int(v or 0))
            elif t == "Total Shots":
                setattr(d, "toplam_sut_ev" if ev_mi else "toplam_sut_dep", int(v or 0))
            elif t == "Yellow Cards":
                setattr(d, "sari_ev" if ev_mi else "sari_dep", int(v or 0))
            elif t == "Corner Kicks":
                setattr(d, "korner_ev" if ev_mi else "korner_dep", int(v or 0))
            elif t == "Ball Possession" and ev_mi:
                d.topa_sahip_ev = _f(v)
    return d


ZAYIF_IPUCU = re.compile(r"\b(U\d{2}|W|Women|Kadın|Youth|Reserve|II|B)\b|Friendl|Hazırlık|Club Friendlies", re.I)


def zayif_veri_mi(fx: dict) -> bool:
    """Genç, kadın, rezerv ve hazırlık maçları: istatistik ve oran verisi güvenilmez → yeşil verilmez."""
    metin = " ".join([fx["league"].get("name") or "", fx["teams"]["home"]["name"], fx["teams"]["away"]["name"]])
    return bool(ZAYIF_IPUCU.search(metin))


def piyasa_olasiligi(tablo: dict, pazar: str, secim: str, cizgi) -> float | None:
    """Marjı çıkarılmış piyasa olasılığı (karşı seçeneğin oranı varsa)."""
    o = tablo.get((pazar, secim, cizgi))
    if not o:
        return None
    grup = GRUP_SECENEK.get(pazar)
    if grup:
        tum = [tablo.get((pazar, k, cizgi)) for k in grup]
        if all(tum):
            return (1 / o) / sum(1 / u for u in tum)
    else:
        karsi = {"Üst": "Alt", "Alt": "Üst", "Var": "Yok", "Yok": "Var"}.get(secim)
        o2 = tablo.get((pazar, karsi, cizgi)) if karsi else None
        if o2:
            return (1 / o) / (1 / o + 1 / o2)
    return min((1 / o) * 0.95, 0.99)        # karşı oran yoksa ~%5 marj varsay


GRUP_SECENEK = {"1X2": ("1", "X", "2"), "İY 1X2": ("1", "X", "2"), "2Y 1X2": ("1", "X", "2"),
                "Golcü Yarı": ("1Y", "2Y", "Eşit"),
                "İY/MS": tuple(f"{a}/{b}" for a in "1X2" for b in "1X2")}
YARI_PAZARLARI = {"İY 1X2", "İY Alt/Üst", "İY KG", "2Y 1X2", "2Y Alt/Üst", "2Y KG", "İY/MS", "Golcü Yarı", "İki Yarıda Gol"}
PIYASA_AGIRLIK = 0.45      # model ile piyasa harmanlaması: p = 0.55·model + 0.45·piyasa


def _alt_ust(deger: str, v: dict):
    m = re.match(r"(Over|Under)\s*([\d.]+)?", deger)
    if not m:
        return None
    cizgi = _f(m.group(2)) if m.group(2) else _f(v.get("handicap"))
    if cizgi is None or (cizgi * 2) % 1 != 0:          # çeyrek (asya) çizgilerini atla
        return None
    return ("Üst" if m.group(1) == "Over" else "Alt"), cizgi


def _taraf(ad: str) -> str | None:
    if "home" in ad:
        return "Ev"
    if "away" in ad:
        return "Dep"
    return None


def oranlari_topla(odds_resp: list, canli: bool) -> list[dict]:
    """Farklı formatlardaki oranları ortak listeye çevirir: {pazar, secim, cizgi, oran, kaynak}."""
    cikti: list[dict] = []
    if not odds_resp:
        return cikti
    r = odds_resp[0]
    if canli:
        gruplar = [("canlı", r.get("odds", []))]
    else:
        gruplar = [(b.get("name", "?"), b.get("bets", [])) for b in r.get("bookmakers", [])]

    for kaynak, bahisler in gruplar:
        for bet in bahisler:
            ad = (bet.get("name") or "").lower()
            for v in bet.get("values", []):
                if v.get("suspended"):
                    continue
                oran = _f(v.get("odd"))
                deger = str(v.get("value", ""))
                if not oran or oran <= 1:
                    continue
                kayit = None
                yarim = any(x in ad for x in ("half", "1st", "2nd", "first", "second"))
                yk = Y.oran_ayikla(bet.get("name") or "", deger, v.get("handicap"))
                if yk:
                    kayit = yk
                elif yarim or any(x in ad for x in ("halves", "extra time", "interval")):
                    continue        # yarı / uzatma pazarı ama yarilar tanımadı: eski dallar yanlış eşleyebilir (ör. yarı kartları)
                iy_mi = any(x in ad for x in ("first half", "1st half")) and "second" not in ad and "2nd" not in ad
                if kayit:
                    pass
                elif iy_mi and ("winner" in ad or "result" in ad) and "handicap" not in ad and "double" not in ad:
                    sec = {"Home": "1", "Draw": "X", "Away": "2"}.get(deger)
                    if sec:
                        kayit = {"pazar": "İY 1X2", "secim": sec}
                elif iy_mi and ("over/under" in ad or "goals" in ad) and "corner" not in ad and "card" not in ad \
                        and "home" not in ad and "away" not in ad:
                    au = _alt_ust(deger, v)
                    if au:
                        kayit = {"pazar": "İY Alt/Üst", "secim": au[0], "cizgi": au[1]}
                elif "scorer" in ad and ("anytime" in ad or ad.strip() == "goalscorer"):
                    if deger and deger.lower() not in ("no goal", "no goalscorer"):
                        kayit = {"pazar": "Golcü", "secim": deger}
                elif "card" in ad and not yarim and "red" not in ad and "first" not in ad and "1x2" not in ad:
                    au = _alt_ust(deger, v)
                    if au:
                        kayit = {"pazar": f"Kart {_taraf(ad) or 'Toplam'}", "secim": au[0], "cizgi": au[1]}
                elif "corner" in ad and not yarim and "asian" not in ad and "1x2" not in ad and "race" not in ad:
                    au = _alt_ust(deger, v)
                    if au:
                        kayit = {"pazar": f"Korner {_taraf(ad) or 'Toplam'}", "secim": au[0], "cizgi": au[1]}
                elif _taraf(ad) and not yarim and "card" not in ad and "corner" not in ad and \
                        any(x in ad for x in ("total", "goals", "over/under")) and "exact" not in ad:
                    au = _alt_ust(deger, v)
                    if au:
                        kayit = {"pazar": f"Gol {_taraf(ad)}", "secim": au[0], "cizgi": au[1]}
                elif _taraf(ad) and ("score a goal" in ad or "to score" in ad) and not yarim:
                    if deger in ("Yes", "No"):
                        kayit = {"pazar": f"Gol {_taraf(ad)}", "secim": "Üst" if deger == "Yes" else "Alt", "cizgi": 0.5}
                elif ad == "double chance" and not yarim:
                    sec = {"Home/Draw": "1X", "Home/Away": "12", "Draw/Away": "X2", "1X": "1X", "12": "12", "X2": "X2"}.get(deger)
                    if sec:
                        kayit = {"pazar": "ÇŞ", "secim": sec}
                elif ad in ("handicap result", "european handicap", "3way handicap") and not yarim:
                    m = re.match(r"(Home|Draw|Away)\s*([+-]?\d+)", deger)
                    hc = int(m.group(2)) if m else None
                    if m is None and v.get("handicap") is not None:
                        m2 = re.match(r"(Home|Draw|Away)", deger); hc_s = _f(v.get("handicap"))
                        if m2 and hc_s is not None and hc_s == int(hc_s):
                            m, hc = m2, int(hc_s)
                    if m and hc in (-2, -1, 1, 2):
                        kayit = {"pazar": "Handikap", "secim": {"Home": "1", "Draw": "X", "Away": "2"}[m.group(1)], "cizgi": float(hc)}
                elif ad in ("match winner", "fulltime result", "1x2"):
                    sec = {"Home": "1", "Draw": "X", "Away": "2", "1": "1", "X": "X", "2": "2"}.get(deger)
                    if sec:
                        kayit = {"pazar": "1X2", "secim": sec}
                elif "over/under" in ad and "half" not in ad and "corner" not in ad and "card" not in ad \
                        and "home" not in ad and "away" not in ad:
                    m = re.match(r"(Over|Under)\s*([\d.]+)?", deger)
                    cizgi = _f(m.group(2)) if m and m.group(2) else _f(v.get("handicap"))
                    if m and cizgi is not None and (cizgi * 2) % 1 == 0:   # çeyrek çizgileri atla
                        kayit = {"pazar": "Alt/Üst", "secim": "Üst" if m.group(1) == "Over" else "Alt", "cizgi": cizgi}
                elif ad in ("both teams score", "both teams to score"):
                    if deger in ("Yes", "No"):
                        kayit = {"pazar": "KG", "secim": "Var" if deger == "Yes" else "Yok"}
                elif ad in ("exact score", "correct score", "final score"):
                    m = re.match(r"(\d+)[:\-](\d+)", deger)
                    if m:
                        kayit = {"pazar": "Skor", "secim": f"{m.group(1)}-{m.group(2)}"}
                if kayit:
                    kayit.update(oran=oran, kaynak=kaynak)
                    cikti.append(kayit)
    return cikti


def en_iyi_oranlar(liste: list[dict]) -> list[dict]:
    en_iyi: dict[tuple, dict] = {}
    for o in liste:
        k = (o["pazar"], o["secim"], o.get("cizgi"))
        if k not in en_iyi or o["oran"] > en_iyi[k]["oran"]:
            en_iyi[k] = o
    return list(en_iyi.values())


# ---------------------------------------------------------------- model olasılığı
def model_olasiligi(m: dict, o: dict) -> float | None:
    p, s = o["pazar"], o["secim"]
    if p == "1X2":
        return sum(v for (h, a), v in m.items() if (h > a, h == a, h < a)[("1", "X", "2").index(s)])
    if p == "ÇŞ":
        return sum(v for (h, a), v in m.items() if {"1X": h >= a, "12": h != a, "X2": h <= a}[s])
    if p == "Handikap":
        c = o["cizgi"]
        return sum(v for (h, a), v in m.items() if (h + c > a, h + c == a, h + c < a)[("1", "X", "2").index(s)])
    if p == "KG":
        var = sum(v for (h, a), v in m.items() if h > 0 and a > 0)
        return var if s == "Var" else 1 - var
    if p == "Alt/Üst":
        c = o["cizgi"]
        ust = sum(v for (h, a), v in m.items() if h + a > c)
        tam = sum(v for (h, a), v in m.items() if h + a == c)   # tam çizgide iade
        if tam:
            ust = ust / (1 - tam)
        return ust if s == "Üst" else 1 - ust
    if p == "Skor":
        h, a = map(int, s.split("-"))
        return m.get((h, a), 0.0)
    if p in ("Gol Ev", "Gol Dep"):
        c = o["cizgi"]
        ust = sum(v for (h, a), v in m.items() if (h if p == "Gol Ev" else a) > c)
        return ust if s == "Üst" else 1 - ust
    return None


def iy_olasiligi(m_iy: dict | None, o: dict) -> float | None:
    if not m_iy:
        return None
    esle = {"İY 1X2": "1X2", "İY Alt/Üst": "Alt/Üst"}.get(o["pazar"])
    return model_olasiligi(m_iy, {**o, "pazar": esle}) if esle else None


def oran_tablosu(m: dict, tablo: dict, mevcut: tuple, canli: bool, m_iy: dict | None = None,
                 korner: dict | None = None, takimlar: dict | None = None, yari: dict | None = None,
                 durum: str | None = None, ht: tuple | None = None) -> list[dict]:
    """İddaa ekranındaki ana pazarlar: her seçenek için model olasılığı, adil oran ve piyasa oranı."""
    import kalibrasyon as KAL
    gruplar = [("Maç Sonucu", "1X2", None, [("1", "1"), ("X", "0"), ("2", "2")]),
               ("Çifte Şans", "ÇŞ", None, [("1X", "1 ve 0"), ("12", "1 ve 2"), ("X2", "0 ve 2")]),
               ("Handikaplı MS (0:1)", "Handikap", -1.0, [("1", "1"), ("X", "0"), ("2", "2")]),
               ("Handikaplı MS (1:0)", "Handikap", 1.0, [("1", "1"), ("X", "0"), ("2", "2")])]
    toplam = sum(mevcut)
    cizgiler = sorted({toplam + 0.5, toplam + 1.5, 2.5} if canli else {1.5, 2.5, 3.5})
    for cz in cizgiler:
        gruplar.append((f"{cz} Alt/Üst", "Alt/Üst", cz, [("Alt", "Alt"), ("Üst", "Üst")]))
    # Karşılıklı gol, gol pazarlarının hemen ardından
    gruplar.insert(4 + len(cizgiler), ("Karşılıklı Gol", "KG", None, [("Var", "Var"), ("Yok", "Yok")]))
    # İlk yarı / ikinci yarı pazarları (yarilar modeli)
    AU, KG3 = [("Alt", "Alt"), ("Üst", "Üst")], [("Var", "Var"), ("Yok", "Yok")]
    if yari and not yari.get("ht_bilinen"):              # maç önü ya da 1. yarı sürerken
        iy_gol = sum(mevcut) if canli else 0
        gruplar.append(("İlk Yarı Sonucu", "İY 1X2", None, [("1", "1"), ("X", "0"), ("2", "2")]))
        for cz in sorted({iy_gol + 0.5, iy_gol + 1.5}):
            gruplar.append((f"İlk Yarı {cz} Alt/Üst", "İY Alt/Üst", cz, AU))
        if not (canli and mevcut[0] > 0 and mevcut[1] > 0):
            gruplar.append(("İlk Yarı Karşılıklı Gol", "İY KG", None, KG3))
    if yari and durum not in ("ET", "BT", "P", "FT", "AET", "PEN"):
        y2 = (mevcut[0] - ht[0] + mevcut[1] - ht[1]) if (ht and canli) else 0
        gruplar.append(("2. Yarı Sonucu", "2Y 1X2", None, [("1", "1"), ("X", "0"), ("2", "2")]))
        for cz in (y2 + 0.5, y2 + 1.5):
            gruplar.append((f"2. Yarı {cz} Alt/Üst", "2Y Alt/Üst", cz, AU))
        gruplar.append(("2. Yarı Karşılıklı Gol", "2Y KG", None, KG3))
        gruplar.append(("En Çok Gol Olacak Yarı", "Golcü Yarı", None, [("1Y", "1. yarı"), ("2Y", "2. yarı"), ("Eşit", "Eşit")]))
        gruplar.append(("İki Yarıda da Gol", "İki Yarıda Gol", None, KG3))
        if not yari.get("ht_bilinen"):
            gruplar.append(("İY / MS", "İY/MS", None, [(f"{a}/{b}", f"{a}/{b}".replace("X", "0")) for a in "1X2" for b in "1X2"]))
    # Korner: beklentinin çevresindeki çizgiler
    t = (korner or {}).get("takim")
    if t:
        top_m = t["ev"]["mevcut"] + t["dep"]["mevcut"]
        top_b = top_m + t["ev"]["kalan_beklenen"] + t["dep"]["kalan_beklenen"]
        merkez = max(int(top_b) + 0.5, top_m + 0.5)
        for cz in (merkez - 1, merkez, merkez + 1):
            if cz > top_m - 0.5:
                gruplar.append((f"Toplam Korner {cz} Alt/Üst", "Korner Toplam", cz, [("Alt", "Alt"), ("Üst", "Üst")]))
        adlar = {"ev": (takimlar or {}).get("home", {}).get("name", "Ev sahibi"),
                 "dep": (takimlar or {}).get("away", {}).get("name", "Deplasman")}
        for taraf, pz in (("ev", "Korner Ev"), ("dep", "Korner Dep")):
            cz = max(int(t[taraf]["beklenen_toplam"]) + 0.5, t[taraf]["mevcut"] + 0.5)
            gruplar.append((f"{adlar[taraf]} Korner {cz} Alt/Üst", pz, cz, [("Alt", "Alt"), ("Üst", "Üst")]))
    out = []
    for baslik, pazar, cz, secenekler in gruplar:
        satir = {"baslik": baslik, "pazar": pazar, "cizgi": cz, "secenekler": []}
        for secim, etiket in secenekler:
            o = {"pazar": pazar, "secim": secim, "cizgi": cz}
            if pazar in YARI_PAZARLARI:
                p, kat = (Y.yari_olasiligi(yari, o) if yari else None), "Gol"
                if p is not None and p >= 0.999:
                    satir["kesin"] = True            # bir seçenek kesinleşti = pazar sonuçlanmış: tabloda gösterme
            elif pazar.startswith("Korner"):
                p, kat = korner_olasiligi(korner, o), "Korner"
            else:
                p, kat = model_olasiligi(m, o), "Değerli oran"
            if p is None:
                continue
            p = KAL.duzelt(p, kat) if 0.01 < p < 0.99 else p
            piyasa = tablo.get((pazar, secim, cz))
            pm = piyasa_olasiligi(tablo, pazar, secim, cz) if piyasa else None
            if pm is not None:
                p = (1 - PIYASA_AGIRLIK) * p + PIYASA_AGIRLIK * pm
            satir["secenekler"].append({"secim": secim, "etiket": etiket, "olasilik": p, "piyasa": piyasa,
                                        "kural": {"pazar": pazar, "secim": secim, "cizgi": cz}})
        # Seçenekler birbirini tamamlar: toplam 1 olmalı (Çifte Şans'ta 2) — tek tarafın piyasayla harmanlanması bozmasın
        sec = satir["secenekler"]
        if satir.pop("kesin", False):
            continue
        if len(sec) == len(secenekler) and sec:
            hedef = 2.0 if pazar == "ÇŞ" else 1.0
            top = sum(o["olasilik"] for o in sec) or 1
            for o in sec:
                o["olasilik"] = min(o["olasilik"] * hedef / top, 0.999)
        for o in sec:
            o["olasilik"] = round(o["olasilik"], 3)
            o["adil_oran"] = round(1 / o["olasilik"], 2) if o["olasilik"] > 0.01 else None
        out.append(satir)
    return out


def kart_olasiligi(kart: dict | None, o: dict) -> float | None:
    if not kart:
        return None
    t = kart["takim"]
    if o["pazar"] == "Kart Ev":
        mevcut, kalan = t["ev"]["mevcut"] + kart["kirmizi"]["ev"], t["ev"]["kalan_beklenen"]
    elif o["pazar"] == "Kart Dep":
        mevcut, kalan = t["dep"]["mevcut"] + kart["kirmizi"]["dep"], t["dep"]["kalan_beklenen"]
    else:
        mevcut, kalan = kart["mevcut_toplam"], t["ev"]["kalan_beklenen"] + t["dep"]["kalan_beklenen"]
    c = o["cizgi"]
    if c == int(c):
        p_ust = M._ust_olasilik(mevcut, c, kalan)
        p_tam = M._ust_olasilik(mevcut, c - 0.5, kalan) - p_ust
        ust = p_ust / (1 - p_tam) if p_tam < 1 else 0.5
    else:
        ust = M._ust_olasilik(mevcut, c, kalan)
    return ust if o["secim"] == "Üst" else 1 - ust


def korner_olasiligi(korner: dict | None, o: dict) -> float | None:
    if not korner or not korner.get("takim"):
        return None
    t = korner["takim"]
    if o["pazar"] == "Korner Ev":
        mevcut, kalan = t["ev"]["mevcut"], t["ev"]["kalan_beklenen"]
    elif o["pazar"] == "Korner Dep":
        mevcut, kalan = t["dep"]["mevcut"], t["dep"]["kalan_beklenen"]
    else:
        mevcut = t["ev"]["mevcut"] + t["dep"]["mevcut"]
        kalan = t["ev"]["kalan_beklenen"] + t["dep"]["kalan_beklenen"]
    c = o["cizgi"]
    if c == int(c):          # tam çizgi: tam gelirse iade
        p_ust = M._ust_olasilik(mevcut, c, kalan)
        p_tam = M._ust_olasilik(mevcut, c - 0.5, kalan) - p_ust
        ust = p_ust / (1 - p_tam) if p_tam < 1 else 0.5
    else:
        ust = M._ust_olasilik(mevcut, c, kalan)
    return ust if o["secim"] == "Üst" else 1 - ust


# ---------------------------------------------------------------- ana fonksiyon
def mac_analizi(api, fixture_id: int, oranlari_dahil_et: bool = True,
                fx: dict | None = None, hazir_oranlar: list | None = None, oyuncular: bool = False) -> dict:
    fx = fx or api.mac(fixture_id)
    lig, takimlar = fx["league"], fx["teams"]
    ev_ad, dep_ad = takimlar["home"]["name"], takimlar["away"]["name"]
    durum = fx["fixture"]["status"]["short"]
    canli = durum in CANLI_DURUMLAR

    # Takım profilleri (bulunamazsa lig ortalamasına düşer)
    try:
        ist_ev = api.takim_istatistik(lig["id"], lig["season"], takimlar["home"]["id"])
        ist_dep = api.takim_istatistik(lig["id"], lig["season"], takimlar["away"]["id"])
    except Exception:
        ist_ev = ist_dep = None
    ev, dep = takim_profili(ev_ad, ist_ev), takim_profili(dep_ad, ist_dep)
    lh90, la90 = M.mac_oncesi_beklenen(ev, dep)
    takim_ornek = {"ev": ev.oynanan, "dep": dep.oynanan}

    sonuc: dict = {
        "mac": f"{ev_ad} - {dep_ad}",
        "lig": f"{lig.get('name')} ({lig.get('country')})",
        "durum": durum,
        "fixture_id": fixture_id,
        "mac_oncesi_beklenen_gol": {"ev": round(lh90, 2), "dep": round(la90, 2)},
        "veri_kalitesi": "iyi" if ist_ev and ist_dep else "zayıf (takım istatistiği yok, lig ortalaması kullanıldı)",
        "veri_zayif": zayif_veri_mi(fx),
        "takim_ornek": takim_ornek,
        "logo": {"ev": takimlar["home"].get("logo"), "dep": takimlar["away"].get("logo"), "lig": lig.get("logo")},
        "saat": {"dakika": fx["fixture"]["status"].get("elapsed"), "ek": fx["fixture"]["status"].get("extra"),
                 "durum": durum, "baslangic": fx["fixture"].get("timestamp")},
        "hakem_adi": (fx["fixture"].get("referee") or "").split(",")[0].strip() or None,
        "olay_listesi": olay_listesi(fx),
        "skor": f'{fx["goals"].get("home")}-{fx["goals"].get("away")}',
        "stadyum": (fx["fixture"].get("venue") or {}).get("name"),
    }

    if canli:
        d = canli_durum(fx)
        lh, la = M.canli_beklenen(lh90, la90, d)
        mevcut = (d.skor_ev, d.skor_dep)
        sonuc["canli"] = {
            "dakika": d.dakika, "skor": f"{d.skor_ev}-{d.skor_dep}",
            "kirmizi": {"ev": d.kirmizi_ev, "dep": d.kirmizi_dep},
            "xg": {"ev": d.xg_ev, "dep": d.xg_dep},
            "isabetli_sut": {"ev": d.isabetli_sut_ev, "dep": d.isabetli_sut_dep},
            "kalan_beklenen_gol": {"ev": round(lh, 2), "dep": round(la, 2)},
            "toplam_sut": {"ev": d.toplam_sut_ev, "dep": d.toplam_sut_dep},
            "sari": {"ev": d.sari_ev, "dep": d.sari_dep},
            "topa_sahip_olma_ev": d.topa_sahip_ev,
            "gelen_istatistikler": getattr(d, "gelen_istatistikler", []),
            "model_notlari": d.notlar,
        }
        sonuc["korner"] = M.korner_tahmini(d.dakika, d.korner_ev, d.korner_dep, d.skor_ev - d.skor_dep)
        sonuc["zamanlama"] = M.gol_zamanlamasi(lh, la, d.dakika)
        try:
            sonuc["kart"] = kart_analizi(api, fx, ist_ev, ist_dep, d)
        except Exception as e:
            sonuc["kart_hatasi"] = str(e)
        sonuc["sonraki_gol"] = {k: round(v, 3) for k, v in M.sonraki_gol(lh, la).items()}
    else:
        lh, la, mevcut = lh90, la90, (0, 0)
        sonuc["korner"] = M.korner_tahmini(0, None, None)
        sonuc["zamanlama"] = M.gol_zamanlamasi(lh90, la90, 0)
        try:
            sonuc["kart"] = kart_analizi(api, fx, ist_ev, ist_dep, None)
        except Exception as e:
            sonuc["kart_hatasi"] = str(e)

    m = M.skor_matrisi(lh, la, dixon_coles=not canli or mevcut == (0, 0), mevcut=mevcut)
    # İlk yarı: kalan beklentinin ilk yarıya düşen payı (dakika ağırlıklı). Devre arası/2. yarıda kapanmış sayılır.
    m_iy = None
    w = M._dk_agirlik
    if not canli:
        pay_iy = sum(w(t) for t in range(0, 45)) / sum(w(t) for t in range(0, 93))
        m_iy = M.skor_matrisi(lh90 * pay_iy, la90 * pay_iy, dixon_coles=True)
    elif durum == "1H":
        dk0 = sonuc["canli"]["dakika"]
        kalan_tum = sum(w(t) for t in range(dk0, 93)) or 1
        pay_iy = sum(w(t) for t in range(dk0, 45)) / kalan_tum
        m_iy = M.skor_matrisi(lh * pay_iy, la * pay_iy, dixon_coles=False, mevcut=mevcut)
    SON_MATRIS_IY[fixture_id] = m_iy
    _ht = (fx.get("score") or {}).get("halftime") or {}
    ht_skor = (_ht["home"], _ht["away"]) if _ht.get("home") is not None and durum not in ("NS", "TBD", "1H") else None
    try:
        yari_mat = Y.yari_matrisleri(lh, la, durum, (sonuc.get("canli") or {}).get("dakika"), mevcut, ht_skor)
    except Exception as e:
        yari_mat, sonuc["yari_hatasi"] = None, str(e)[:160]
    try:
        if not canli:
            m_2y = M.skor_matrisi(lh90 * (1 - pay_iy), la90 * (1 - pay_iy), dixon_coles=False)
        elif durum == "1H":
            m_2y = M.skor_matrisi(lh * (1 - pay_iy), la * (1 - pay_iy), dixon_coles=False)
        else:
            m_2y = None
        sonuc["yarilar"] = yari_analizi(fx, durum, canli, m, m_iy, m_2y, mevcut)
    except Exception as e:
        sonuc["yarilar_hatasi"] = str(e)[:160]
    import time as _t
    SON_MATRIS[fixture_id] = {"m": m, "zaman": _t.time()}
    pz = M.pazarlar(m, mevcut)
    if oyuncular:
        try:
            import golcu as G
            lam = (sonuc["canli"]["kalan_beklenen_gol"] if canli else {"ev": lh90, "dep": la90})
            sonuc["golcu"] = {}
            for taraf, t in (("ev", takimlar["home"]), ("dep", takimlar["away"])):
                oy = api.takim_oyunculari(t["id"], lig["season"])
                sonuc["golcu"][taraf] = {**G.golcu_tahmini(fx, t["id"], oy, lam[taraf], lig["id"], canli),
                                         "lam": lam[taraf]}
        except Exception as e:
            sonuc["golcu_hatasi"] = str(e)
    try:
        sonuc["ilk_yari"] = ilk_yari_ozeti(fx, durum, canli, m_iy, mevcut, sonuc)
    except Exception as e:
        sonuc["ilk_yari_hatasi"] = str(e)[:160]
    sonuc["olasiliklar"] = {
        "1X2": {k: round(v, 3) for k, v in pz["1X2"].items()},
        "KG_var": round(pz["KG"]["var"], 3),
        "ust": {str(c): round(v["ust"], 3) for c, v in pz["alt_ust"].items()},
        "en_olasi_skorlar": [(s, round(p, 3)) for s, p in pz["skorlar"]],
    }
    if canli:
        try:
            import senaryo as SEN          # 🔄 baskın takım kontradan gol yerse ne olur (olasılıkları değiştirmez)
            sonuc["karsi_senaryo"] = SEN.karsi_senaryo(sonuc)
        except Exception as e:
            sonuc["karsi_senaryo_hatasi"] = str(e)[:160]

    if oranlari_dahil_et:
        try:
            if hazir_oranlar is not None:
                ham = hazir_oranlar
            else:
                ham = api.canli_oranlar(fixture_id) if canli else api.oranlar(fixture_id)
            oranlar = en_iyi_oranlar(oranlari_topla(ham, canli))
        except Exception as e:
            oranlar, sonuc["oran_hatasi"] = [], str(e)
        degerli, secimler = [], []
        sonuc["_oranlar"] = oranlar
        import kalibrasyon as KAL
        tablo_o = {(o["pazar"], o["secim"], o.get("cizgi")): o["oran"] for o in oranlar}
        for o in oranlar:
            if o["pazar"] == "Golcü":
                continue          # golcü oranları aşağıda oyuncu kartlarına eklenir
            if o["pazar"] in YARI_PAZARLARI:
                p = Y.yari_olasiligi(yari_mat, o) if yari_mat else None
            elif o["pazar"].startswith("Korner"):
                p = korner_olasiligi(sonuc.get("korner"), o)
            elif o["pazar"].startswith("Kart"):
                p = kart_olasiligi(sonuc.get("kart"), o)
            else:
                p = model_olasiligi(m, o)
            if p is None or p > 0.985 or p < 0.015:   # zaten sonuçlanmış / bayat oranlı pazarları atla
                continue
            p = KAL.duzelt(p, "Değerli oran")
            pm = piyasa_olasiligi(tablo_o, o["pazar"], o["secim"], o.get("cizgi"))
            if pm is not None:
                p = (1 - PIYASA_AGIRLIK) * p + PIYASA_AGIRLIK * pm
            da = M.deger_analizi(p, o["oran"], MAX_KASA_ORANI)
            if o["pazar"] != "Skor":
                ad0 = f'{o["pazar"]} {o["secim"]}' + (f' {o["cizgi"]}' if o.get("cizgi") is not None else "")
                secimler.append({"bahis": ad0, "oran": o["oran"], "model_olasiligi": round(p, 3),
                                 "beklenen_deger": round(da["beklenen_deger"], 3)})
            if da["beklenen_deger"] >= MIN_BEKLENEN_DEGER and p >= MIN_OLASILIK:
                ad = f'{o["pazar"]} {o["secim"]}' + (f' {o["cizgi"]}' if o.get("cizgi") is not None else "")
                degerli.append({
                    "bahis": ad, "oran": o["oran"], "kaynak": o["kaynak"],
                    "model_olasiligi": round(p, 3), "oranin_ima_ettigi": round(1 / o["oran"], 3),
                    "beklenen_deger": round(da["beklenen_deger"], 3),
                    "onerilen_kasa_yuzdesi": round(da["kelly_ceyrek"] * 100, 2),
                    "pazar_k": [o["pazar"], o["secim"], o.get("cizgi")],
                })
                if da["beklenen_deger"] > 0.15:
                    degerli[-1]["uyari"] = ("Piyasa nadiren bu kadar yanılır; büyük fark çoğu zaman modelin "
                                            "bir şeyi (sakatlık, rotasyon, taktik değişikliği) bilmediğini gösterir.")
        degerli.sort(key=lambda x: x["beklenen_deger"], reverse=True)
        sonuc["oran_sayisi"] = len(oranlar)
        sonuc["degerli_bahisler"] = degerli[:6]
        sonuc["oran_tablosu"] = oran_tablosu(m, tablo_o, mevcut, canli, m_iy, sonuc.get("korner"), takimlar,
                                             yari=yari_mat, durum=durum, ht=ht_skor)
        # Oranı olan tüm seçimler, olasılığa göre sıralı (kupon asistanı kullanır)
        secimler = [s for s in secimler if s["oran"] >= 1.15]
        secimler.sort(key=lambda s: s["model_olasiligi"], reverse=True)
        sonuc["oranli_secimler"] = secimler[:12]

    if sonuc.get("golcu") and sonuc.get("_oranlar"):
        import golcu as G
        golcu_oranlari = [o for o in sonuc["_oranlar"] if o["pazar"] == "Golcü"]
        for taraf in ("ev", "dep"):
            for oy in sonuc["golcu"][taraf]["oyuncular"]:
                eslesen = next((o for o in golcu_oranlari if G.isim_eslesir(oy["ad"], o["secim"])), None)
                if eslesen:
                    oy["oran"] = eslesen["oran"]
    try:
        sonuc["sinyaller"] = sinyaller(sonuc, durum)
    except Exception as e:                    # sinyal hesabında hata olsa bile analizin geri kalanı açılsın
        import traceback
        traceback.print_exc()
        sonuc["sinyaller"] = []
        sonuc["sinyal_hatasi"] = str(e)
    sonuc.pop("_oranlar", None)
    if canli:
        try:
            import gidisat
            gidisat.kaydet(fixture_id, sonuc)
            sonuc["gidisat"] = gidisat.ozet(fixture_id)
            sonuc["son_olaylar"] = gidisat.son_olaylar(fx, sonuc["canli"]["dakika"], sonuc.get("olay_listesi"))
        except Exception:
            pass
        try:
            import kayit
            kayit.kaydet(sonuc)
        except Exception:
            pass
    sonuc["kalan_istek_hakki"] = api.kalan_istek
    return sonuc


def olay_listesi(fx: dict) -> list[dict]:
    """Canlı uyarılar için goller ve VAR gol iptalleri (benzersiz anahtarlı)."""
    ev_id = fx["teams"]["home"]["id"]
    out = []
    for e in fx.get("events") or []:
        if "shootout" in str(e.get("comments") or "").lower():
            continue                                        # seri penaltılar skora sayılmaz

        tip, det = e.get("type") or "", e.get("detail") or ""
        t = e.get("time") or {}
        dk = int(t.get("elapsed") or 0)
        ek = int(t.get("extra") or 0)
        taraf = "ev" if (e.get("team") or {}).get("id") == ev_id else "dep"
        oyuncu = (e.get("player") or {}).get("name")
        if tip == "Goal" and "Missed" not in det:
            out.append({"k": f"g|{dk}|{ek}|{taraf}|{oyuncu}", "tip": "gol", "taraf": taraf, "oyuncu": oyuncu,
                        "dk": dk, "ek": ek, "detay": "Penaltı" if "Penalty" in det else "Kendi kalesine" if "Own" in det else ""})
        elif tip == "Var" and ("cancel" in det.lower() or "disallow" in det.lower()):
            out.append({"k": f"v|{dk}|{ek}|{taraf}|{det}", "tip": "iptal", "taraf": taraf, "oyuncu": oyuncu,
                        "dk": dk, "ek": ek,
                        "detay": "Ofsayt" if "offside" in det.lower() else "Faul" if "foul" in det.lower() else
                                 "El ile oynama" if "hand" in det.lower() else "VAR incelemesi"})
    return skorla_uzlastir(out, fx.get("goals") or {})


def skorla_uzlastir(olaylar: list[dict], goller: dict) -> list[dict]:
    """Skora yansımayan gol olaylarını 'gol' göstermez. API bazen iptal edilen golü VAR kaydı olmadan
    olay listesinde bırakır (ör. 0-0 maçta 9. dk golü). Fazla kalan en son goller tip='suphe' olur;
    arayüz bunlar için gol/iptal uyarısı vermez. Olay skordan önce gelirse, skor güncellenince gol olur."""
    try:
        skor = {"ev": int(goller.get("home")), "dep": int(goller.get("away"))}
    except (TypeError, ValueError):
        return olaylar
    goller_ = [o for o in olaylar if o["tip"] == "gol"]
    kk = any(o["detay"] == "Kendi kalesine" for o in goller_)     # kendi kalesi: taraf belirsiz, toplamla bak
    gruplar = [goller_] if kk else [[o for o in goller_ if o["taraf"] == t] for t in ("ev", "dep")]
    hedefler = [skor["ev"] + skor["dep"]] if kk else [skor["ev"], skor["dep"]]
    for grup, hedef in zip(gruplar, hedefler):
        fazla = len(grup) - hedef
        if fazla <= 0:
            continue
        # önce oyuncusu belli olmayanlar, sonra en son atılanlar şüpheli sayılır
        aday = sorted(grup, key=lambda o: (o["oyuncu"] is not None, -(o["dk"] * 100 + o["ek"])))
        for o in aday[:fazla]:
            o["tip"] = "suphe"
            o["k"] = "s" + o["k"][1:]
            o["detay"] = "Skora yansımadı (iptal edilmiş olabilir)"
    return olaylar


def _isaret(a: int, b: int) -> str:
    return "1" if a > b else "0" if a == b else "2"


def yari_analizi(fx: dict, durum: str, canli: bool, m: dict, m_iy: dict | None, m_2y: dict | None,
                 mevcut: tuple) -> dict:
    """İY/MS (9 seçenek), 2. yarı sonucu, hangi yarıda daha çok gol."""
    ht = (fx.get("score") or {}).get("halftime") or {}
    iyms: dict[str, float] = {}
    ikinci: dict[str, float] = {"1": 0.0, "0": 0.0, "2": 0.0}
    yari_gol = {"iy": 0.0, "2y": 0.0, "esit": 0.0}
    if m_iy is not None and m_2y is not None:          # ilk yarı henüz bitmedi
        for (i, j), p1 in m_iy.items():
            if p1 < 1e-7:
                continue
            for (k, l), p2 in m_2y.items():
                p = p1 * p2
                if p < 1e-9:
                    continue
                anahtar = f"{_isaret(i, j)}/{_isaret(i + k, j + l)}"
                iyms[anahtar] = iyms.get(anahtar, 0) + p
                ikinci[_isaret(k, l)] += p
                g1, g2 = i + j, k + l
                yari_gol["iy" if g1 > g2 else "2y" if g2 > g1 else "esit"] += p
        iy_bilinen = None
    elif ht.get("home") is not None:                    # ilk yarı bitti: İY sabit, final matristen
        h, a = ht["home"], ht["away"]
        iy_bilinen = f"{h}-{a}"
        for (i, j), p in m.items():
            iyms_k = f"{_isaret(h, a)}/{_isaret(i, j)}"
            iyms[iyms_k] = iyms.get(iyms_k, 0) + p
            k, l = i - h, j - a
            if k < 0 or l < 0:
                continue
            ikinci[_isaret(k, l)] += p
            yari_gol["iy" if h + a > k + l else "2y" if k + l > h + a else "esit"] += p
    else:
        return {"durum": "yok"}
    t = sum(iyms.values()) or 1
    iyms = {k: v / t for k, v in iyms.items()}
    if not iy_bilinen:      # MS marjinali ana skor matrisiyle (Dixon-Coles) birebir tutsun
        hedef = {"1": 0.0, "0": 0.0, "2": 0.0}
        for (i, j), p in m.items():
            hedef[_isaret(i, j)] += p
        for ft in "102":
            mevcut_ms = sum(v for k, v in iyms.items() if k.endswith("/" + ft))
            if mevcut_ms > 0:
                for k in [k for k in iyms if k.endswith("/" + ft)]:
                    iyms[k] *= hedef[ft] / mevcut_ms
    iyms = {k: round(v, 4) for k, v in iyms.items()}
    for k1 in "102":
        for k2 in "102":
            iyms.setdefault(f"{k1}/{k2}", 0.0)
    t2 = sum(ikinci.values()) or 1
    t3 = sum(yari_gol.values()) or 1
    sirali = sorted(iyms.items(), key=lambda kv: -kv[1])
    # dönüş (comeback) ihtimalleri: 1/2 ve 2/1
    return {"durum": "iy_bitti" if iy_bilinen else ("canli" if canli else "once"), "iy_skor": iy_bilinen,
            "iy_ms": iyms, "en_olasi": sirali[:3],
            "ikinci_yari": {k: round(v / t2, 3) for k, v in ikinci.items()},
            "daha_golcu_yari": {k: round(v / t3, 3) for k, v in yari_gol.items()},
            "donus": round(iyms.get("1/2", 0) + iyms.get("2/1", 0), 4)}


def ilk_yari_ozeti(fx: dict, durum: str, canli: bool, m_iy: dict | None, mevcut: tuple, sonuc: dict) -> dict:
    """İlk yarı: gol olur mu, hangi takım atar, ilk golü kim atar, olası golcüler."""
    ht = (fx.get("score") or {}).get("halftime") or {}
    if durum in ("HT", "2H", "ET", "BT", "P", "FT", "AET", "PEN") and ht.get("home") is not None:
        h, a = ht["home"], ht["away"]
        return {"durum": "bitti", "skor": f"{h}-{a}", "gol_oldu": h + a > 0,
                "ev_atti": h > 0, "dep_atti": a > 0,
                "sonuc": "1" if h > a else "0" if h == a else "2"}
    if not m_iy:
        return {"durum": "yok"}
    m0, m1 = mevcut if canli else (0, 0)
    p_ek_gol = 1 - m_iy.get((m0, m1), 0.0)                       # ilk yarı bitene kadar en az 1 (yeni) gol
    p_ev = sum(v for (i, j), v in m_iy.items() if i > m0)       # ev ilk yarıda (yeniden) atar
    p_dep = sum(v for (i, j), v in m_iy.items() if j > m1)
    p1 = sum(v for (i, j), v in m_iy.items() if i > j)
    px = sum(v for (i, j), v in m_iy.items() if i == j)
    p2 = sum(v for (i, j), v in m_iy.items() if i < j)
    # beklenen ilk yarı golleri (matristen)
    lam_ev = sum((i - m0) * v for (i, j), v in m_iy.items())
    lam_dep = sum((j - m1) * v for (i, j), v in m_iy.items())
    top = (lam_ev + lam_dep) or 1e-9
    ilk_gol = {"ev": round(p_ek_gol * lam_ev / top, 3), "dep": round(p_ek_gol * lam_dep / top, 3),
               "yok": round(1 - p_ek_gol, 3)}
    skorlar = sorted(m_iy.items(), key=lambda kv: -kv[1])[:4]
    golcu = {}
    for taraf, lam in (("ev", lam_ev), ("dep", lam_dep)):
        g = (sonuc.get("golcu") or {}).get(taraf) or {}
        oy = []
        for o in (g.get("oyuncular") or [])[:5]:
            pay = o.get("pay") or 0
            oy.append({"ad": o["ad"], "foto": o.get("foto"), "pozisyon": o.get("pozisyon"),
                       "olasilik": round(1 - math.exp(-lam * pay), 3)})
        golcu[taraf] = oy
    gol_oldu = (m0 + m1) > 0
    p_gol = 1.0 if gol_oldu else p_ek_gol
    # ilk yarıdaki (yeni) ilk golün ortanca dakikası (gol olursa)
    dk0 = (fx["fixture"]["status"].get("elapsed") or 0) if canli else 0
    w = M._dk_agirlik
    agir = [w(t) for t in range(dk0, 46)]
    toplam_w = sum(agir) or 1
    hedef = -math.log(1 - p_ek_gol / 2) if 0 < p_ek_gol < 1 else 0
    kum, ort_dk = 0.0, None
    for k, x in enumerate(agir):
        kum += (lam_ev + lam_dep) * x / toplam_w
        if kum >= hedef:
            ort_dk = dk0 + k + 1
            break
    return {"durum": "canli" if canli else "once", "mevcut": f"{m0}-{m1}", "gol_oldu": gol_oldu,
            "p_gol": round(p_gol, 3), "p_ek_gol": round(p_ek_gol, 3),
            "p_ev_atar": round(p_ev, 3), "p_dep_atar": round(p_dep, 3),
            "p_iki_taraf": round(sum(v for (i, j), v in m_iy.items() if i > m0 and j > m1), 3),
            "sonuc": {"1": round(p1, 3), "0": round(px, 3), "2": round(p2, 3)},
            "ust_15": round(sum(v for (i, j), v in m_iy.items() if i + j >= 2), 3),
            "beklenen": {"ev": round(lam_ev, 2), "dep": round(lam_dep, 2)},
            "ilk_gol": ilk_gol, "skorlar": [(f"{i}-{j}", round(v, 3)) for (i, j), v in skorlar],
            "golcu": golcu, "ilk_gol_dk": ort_dk}


def mac_ozeti(fx: dict) -> dict:
    return {
        "fixture_id": fx["fixture"]["id"],
        "mac": f'{fx["teams"]["home"]["name"]} - {fx["teams"]["away"]["name"]}',
        "lig": f'{fx["league"]["name"]} ({fx["league"].get("country")})',
        "tarih": fx["fixture"].get("date"),
        "durum": fx["fixture"]["status"]["short"],
        "dakika": fx["fixture"]["status"].get("elapsed"),
        "skor": f'{fx["goals"].get("home")}-{fx["goals"].get("away")}',
        "ek": fx["fixture"]["status"].get("extra"),
        "logo_ev": fx["teams"]["home"].get("logo"), "logo_dep": fx["teams"]["away"].get("logo"),
        "lig_logo": fx["league"].get("logo"), "lig_id": fx["league"].get("id"),
    }


# ---------------------------------------------------------------- renkli sinyaller
def _seviye(p: float, yesil: float, sari: float) -> str:
    return "yesil" if p >= yesil else "sari" if p >= sari else "kirmizi"


ONERI = {"yesil": "GÜÇLÜ: oynanabilir", "sari": "OLABİLİR: oran iyiyse düşünülebilir", "kirmizi": "ZAYIF: oynama"}


def _kalan_pay(dk: int, t: int, bitis: int = 93) -> float:
    """t dakika sonra (olay olmazsa) kalan beklentinin bugünküne oranı (dakika ağırlıklı)."""
    w = M._dk_agirlik
    simdi = sum(w(m) for m in range(dk, bitis)) or 1e-9
    sonra = sum(w(m) for m in range(dk + t, bitis))
    return sonra / simdi


def gecerlilik(fn, esik: float, ufuk: int = 30) -> int:
    """Gol/korner olmazsa sinyalin kaç dakika daha yeşil kalacağı (ufuk = üst sınır)."""
    for t in range(1, ufuk + 1):
        if fn(t) < esik:
            return t - 1
    return ufuk


def sinyaller(a: dict, durum: str) -> list[dict]:
    """Yeşil = model olasılığı yüksek (kesin DEĞİL), sarı = olabilir, kırmızı = oynama."""
    if durum in ("FT", "AET", "PEN", "PST", "CANC", "ABD"):
        return []
    ev, dep = a["mac"].split(" - ", 1)
    z, k = a.get("zamanlama") or {}, a.get("korner") or {}
    c = a.get("canli")
    out: list[dict] = []

    dk = c["dakika"] if c else 0

    import kalibrasyon as KAL
    import kayit as _K

    def ekle(anahtar, baslik, p, yesil, sari, bilgi="", pazar=None, zaman_fn=None):
        p_ham = p
        p = KAL.duzelt(p, _K.kategori(anahtar))
        if zaman_fn:                        # geçerlilik süresi de düzeltilmiş ölçekte hesaplansın
            fn0 = zaman_fn
            zaman_fn = lambda t, f=fn0, k=_K.kategori(anahtar): KAL.duzelt(f(t), k)
        sv = _seviye(p, yesil, sari)
        x = {"anahtar": anahtar, "seviye": sv, "baslik": baslik, "olasilik": round(p, 3), "olasilik_ham": round(p_ham, 3),
             "oneri": ONERI[sv], "bilgi": bilgi, "_esik": (yesil, sari)}
        if pazar:
            x["pazar_anahtari"] = pazar
        if sv == "sari" and p >= yesil - 0.05:
            x["yakin"] = True
            x["oneri"] = "YEŞİLE YAKIN: hazırlanın, bir olay (şut/korner) yeşile çevirebilir"
        if c and sv == "yesil" and zaman_fn:
            x["gecerlilik_dk"] = gecerlilik(zaman_fn, yesil)
        out.append(x)

    # Takım golleri
    if z:
        ge, gd = (int(c["skor"].split("-")[0]), int(c["skor"].split("-")[1])) if c else (0, 0)
        lh_k = -math.log(max(1 - z["ev_gol_atar"], 1e-9))
        la_k = -math.log(max(1 - z["dep_gol_atar"], 1e-9))
        ekle("ev_gol", f"{ev} gol atar" + (" (kalan sürede)" if c else ""), z["ev_gol_atar"], 0.65, 0.40,
             f"İddaa karşılığı: {ev} {ge + 0.5} Üst", ("Gol Ev", "Üst", ge + 0.5),
             lambda t: 1 - math.exp(-lh_k * _kalan_pay(dk, t)))
        ekle("dep_gol", f"{dep} gol atar" + (" (kalan sürede)" if c else ""), z["dep_gol_atar"], 0.65, 0.40,
             f"İddaa karşılığı: {dep} {gd + 0.5} Üst", ("Gol Dep", "Üst", gd + 0.5),
             lambda t: 1 - math.exp(-la_k * _kalan_pay(dk, t)))
        if z.get("ilk_yari_gol"):
            iy = z["ilk_yari_gol"]
            fav_m = ET.atarsa_metni(ev, dep, iy["ev"], iy["dep"])
            l_iy = -math.log(max(1 - iy["gol"], 1e-9))
            iy_yeni = bool(c) and ge + gd > 0        # ilk yarıda gol zaten oldu: sinyal "bir gol daha" demektir
            ekle("iy_gol", ("İlk yarıda yeni gol (devre sonuna kadar)" if iy_yeni else
                            "İlk yarıda gol olur" + (" (devre sonuna kadar)" if c else "")), iy["gol"], 0.65, 0.40,
                 (f"İddaa karşılığı: İY {ge + gd + 0.5} Üst · " if iy_yeni else "") + fav_m, None, lambda t: 1 - math.exp(-l_iy * _kalan_pay(dk, t, bitis=45)))
            out[-1]["kural"] = {"tip": "iy_gol", "skor_toplam": ge + gd}
        if c:
            s15 = z["sonraki_15"]
            kim = ET.atarsa_metni(ev, dep, s15["ev"], s15["dep"])     # yakınsa iki payı birlikte gösterir
            ekle("gol_15", "Önümüzdeki 15 dakikada gol", s15["gol"], 0.42, 0.26, kim)
            out[-1]["kural"] = {"tip": "gol_aralik", "bas": dk, "bit": dk + 15}
        if z.get("en_olasi_aralik"):
            out.append({"anahtar": "aralik", "seviye": "bilgi", "baslik": f"En olası gol aralığı: {z['en_olasi_aralik']}",
                        "olasilik": None, "oneri": "", "bilgi": "İkinci yarı dakikalarında gol yoğunluğu daha yüksektir."})

    # Toplam gol bir sonraki çizgi
    o = a["olasiliklar"]["ust"]
    mevcut_gol = sum(map(int, c["skor"].split("-"))) if c else 0
    cizgi = str(mevcut_gol + 0.5) if c else "2.5"
    if cizgi in o:
        ekle("ust", f"Maçta {cizgi} Üst", o[cizgi], 0.70, 0.45, "", ("Alt/Üst", "Üst", float(cizgi)),
             (lambda t: 1 - math.exp(-(lh_k + la_k) * _kalan_pay(dk, t))) if (c and z) else None)

    # Takım kornerleri
    for taraf, ad in (("ev", ev), ("dep", dep)):
        t = (k.get("takim") or {}).get(taraf)
        if not t:
            continue
        cizgiler = sorted(((float(x), p) for x, p in t["ust"].items() if p < 0.985), key=lambda x: x[0])
        guclu = [(x, p) for x, p in cizgiler if p >= 0.70]
        bilgi = f"Şu an {t['mevcut']} korner · maç sonu beklenen ~{t['beklenen_toplam']}"
        if guclu:
            x, p = guclu[-1]
            pz = "Korner Ev" if taraf == "ev" else "Korner Dep"
            def kfn(t, x=x, t_=t):
                kalan_dk = max(93 - dk, 0.5)
                return M._ust_olasilik(t_["mevcut"], x, t_["kalan_beklenen"] * max(kalan_dk - t, 0) / kalan_dk)
            ekle(f"kor_{taraf}", f"{ad} korner {x} Üst", p, 0.70, 0.45, bilgi, (pz, "Üst", x), kfn)
            sonraki = [(x2, p2) for x2, p2 in cizgiler if x2 > x]
            if sonraki and sonraki[0][1] >= 0.45:
                ekle(f"kor_{taraf}_2", f"{ad} korner {sonraki[0][0]} Üst", sonraki[0][1], 0.70, 0.45, bilgi,
                     (pz, "Üst", sonraki[0][0]))
        elif cizgiler:
            x, p = cizgiler[0]
            ekle(f"kor_{taraf}", f"{ad} korner {x} Üst", p, 0.70, 0.45, bilgi,
                 ("Korner Ev" if taraf == "ev" else "Korner Dep", "Üst", x))

    # Golcüler (her takımdan en olası 2 oyuncu)
    for taraf in ("ev", "dep"):
        gt = (a.get("golcu") or {}).get(taraf)
        if not gt:
            continue
        for oy in gt["oyuncular"][:2]:
            lam_p = gt["lam"] * oy["pay"]
            bilgi = (f"{ev if taraf == 'ev' else dep} · sezonda {oy['sezon_gol']} gol"
                     + (f" · bu maçta {oy['mac_isabet']} isabetli şut" if oy.get("mac_isabet") else "")
                     + ("" if gt["kadro_aciklandi"] else " · kadro açıklanmadı, tahmini 11"))
            ekle(f"golcu_{oy['id']}", f"⚽ {oy['ad']} gol atar", oy["olasilik"], 0.40, 0.25, bilgi, None,
                 (lambda t, l=lam_p: 1 - math.exp(-l * _kalan_pay(dk, t))) if c else None)
            out[-1]["kural"] = {"tip": "golcu", "oyuncu_id": oy["id"], "dakika": dk}
            if oy.get("oran"):
                out[-1]["oran"] = oy["oran"]

    # Kartlar
    kt = a.get("kart")
    if kt:
        pay0 = M._kart_kalan_pay(dk)

        def kart_fn(mevcut, kalan, x):
            return lambda t: M._ust_olasilik(mevcut, x, kalan * (M._kart_kalan_pay(dk + t) / pay0 if pay0 else 0))

        def cizgi_sinyali(anahtar, ad, mevcut, kalan, ust, pazar, bilgi):
            cizg = sorted(((float(x), p) for x, p in ust.items() if p < 0.985), key=lambda q: q[0])
            guclu = [(x, p) for x, p in cizg if p >= 0.70]
            if guclu:
                x, p = guclu[-1]
                ekle(anahtar, f"{ad} {x} Üst", p, 0.70, 0.45, bilgi, (pazar, "Üst", x), kart_fn(mevcut, kalan, x))
                sonraki = [(x2, p2) for x2, p2 in cizg if x2 > x]
                if sonraki and sonraki[0][1] >= 0.45:
                    x2, p2 = sonraki[0]
                    ekle(anahtar + "_2", f"{ad} {x2} Üst", p2, 0.70, 0.45, bilgi, (pazar, "Üst", x2), kart_fn(mevcut, kalan, x2))
            elif cizg:
                x, p = cizg[0]
                ekle(anahtar, f"{ad} {x} Üst", p, 0.70, 0.45, bilgi, (pazar, "Üst", x), kart_fn(mevcut, kalan, x))

        tk = kt["takim"]
        kal_top = tk["ev"]["kalan_beklenen"] + tk["dep"]["kalan_beklenen"]
        cizgi_sinyali("kart_top", "Toplam kart", kt["mevcut_toplam"], kal_top, kt["toplam_ust"], "Kart Toplam",
                      f"Şu an {kt['mevcut_toplam']} kart · beklenen ~{kt['beklenen_toplam']}")
        for taraf, ad, pz in (("ev", ev, "Kart Ev"), ("dep", dep, "Kart Dep")):
            t = tk[taraf]
            cizgi_sinyali(f"kart_{taraf}", f"{ad} kart", t["mevcut"], t["kalan_beklenen"], t["ust"], pz,
                          f"Şu an {t['mevcut']} sarı · beklenen ~{t['beklenen_toplam']}")
        kr = kt["kirmizi"]["kalan_olasilik"]
        ekle("kirmizi", "Maçta" + (" (kalan sürede)" if c else "") + " kırmızı kart çıkar", kr, 0.65, 0.40,
             "Kırmızı kart nadir bir olaydır; yüksek oran bile çoğu zaman değmez.")
        out[-1]["kural"] = {"tip": "kirmizi", "dakika": dk}
        hk = kt.get("hakem") or {}
        if hk.get("ad"):
            if hk.get("mac"):
                metin = (f"Hakem {hk['ad']}: maç başı {hk['sari_mac']} sarı, {hk['kirmizi_mac']} kırmızı "
                         f"({hk['mac']} maç)" + (f" · {hk['tarz']}" if hk.get("tarz") else ""))
            else:
                metin = f"Hakem {hk['ad']}: " + ("bu ligde yeterli maçı yok" if hk.get("veri_hazir")
                                                  else "istatistikler hazırlanıyor")
            out.append({"anahtar": "hakem", "seviye": "bilgi", "baslik": metin, "olasilik": None, "oneri": "",
                        "bilgi": f"Lig ortalaması maç başı {kt['lig_sari_mac']} sarı kart."})

    # Değerli bahisler (oranla karşılaştırma) — yukarıdaki bir sinyalle aynı pazarsa tekrar ekleme
    mevcut_pazarlar = {tuple(x["pazar_anahtari"]) for x in out if "pazar_anahtari" in x}
    def guzel(ad: str) -> str:
        return (ad.replace("Korner Toplam", "Toplam korner").replace("Korner Ev", f"{ev} korner").replace("Korner Dep", f"{dep} korner")
                  .replace("Gol Ev", f"{ev} gol").replace("Gol Dep", f"{dep} gol")
                  .replace("Kart Toplam", "Toplam kart").replace("Kart Ev", f"{ev} kart").replace("Kart Dep", f"{dep} kart")
                  .replace("1X2 1", f"MS 1 ({ev})").replace("1X2 2", f"MS 2 ({dep})").replace("1X2 X", "MS X"))
    for b in [b for b in (a.get("degerli_bahisler") or [])
              if tuple(b.get("pazar_k") or ()) not in mevcut_pazarlar][:3]:
        pk = b.get("pazar_k") or [None, None, None]
        kural_d = {"pazar": pk[0], "secim": pk[1], "cizgi": pk[2]} if pk[0] and pk[0] not in ("Skor", "Golcü") else None
        b = {**b, "bahis": guzel(b["bahis"])}
        if b.get("uyari"):
            out.append({"anahtar": "deger_" + b["bahis"], "seviye": "sari", "baslik": f"{b['bahis']} @ {b['oran']}", "oran": b["oran"], "kural": kural_d,
                        "olasilik": b["model_olasiligi"], "oneri": "ŞÜPHELİ DEĞER: fark çok büyük, dikkat",
                        "bilgi": f"Beklenen değer +%{round(b['beklenen_deger']*100)}"})
        else:
            sv = "yesil" if b["model_olasiligi"] >= 0.6 and not a.get("veri_zayif") else "sari"
            out.append({"anahtar": "deger_" + b["bahis"], "seviye": sv, "baslik": f"Değerli oran: {b['bahis']} @ {b['oran']}", "oran": b["oran"], "kural": kural_d,
                        "olasilik": b["model_olasiligi"],
                        "oneri": ("GÜÇLÜ: " if sv == "yesil" else "OLABİLİR: ") + f"kasanın en fazla %{b['onerilen_kasa_yuzdesi']}'si",
                        "bilgi": f"Oran %{round(b['oranin_ima_ettigi']*100)} ima ediyor · beklenen değer +%{round(b['beklenen_deger']*100)}"})

    # Her sinyale piyasa oranı + adil oran
    tablo = {(o["pazar"], o["secim"], o.get("cizgi")): o["oran"] for o in (a.get("_oranlar") or [])}
    for x in out:
        p = x.get("olasilik")
        x["adil_oran"] = round(1 / p, 2) if p and p > 0.01 else None
        if "pazar_anahtari" in x:
            pk = x.pop("pazar_anahtari")
            x["oran"] = tablo.get(tuple(pk))
            x.setdefault("kural", {"pazar": pk[0], "secim": pk[1], "cizgi": pk[2]})
        if x.get("oran") and (x.get("kural") or {}).get("pazar") and "_esik" in x:
            pm = piyasa_olasiligi(tablo, x["kural"]["pazar"], x["kural"]["secim"], x["kural"]["cizgi"])
            if pm is not None:
                x["piyasa_olasilik"] = round(pm, 3)
                p = round((1 - PIYASA_AGIRLIK) * p + PIYASA_AGIRLIK * pm, 3)
                x["olasilik"] = p
                x["adil_oran"] = round(1 / p, 2) if p > 0.01 else None
        esik = x.pop("_esik", None)
        if esik:
            x["esik"] = list(esik)            # öz-denetim rengi bu eşiklere göre doğrular
        if esik and x["seviye"] != "bilgi":
            sv = _seviye(x["olasilik"], *esik)
            if a.get("veri_zayif") and sv == "yesil":
                sv = "sari"
                x["oneri"] = "VERİ ZAYIF: genç/kadın/hazırlık maçında yeşil verilmez"
            elif sv != x["seviye"] or not x.get("yakin"):
                x["oneri"] = ONERI[sv]
            x["seviye"] = sv
            x["yakin"] = bool(sv == "sari" and x["olasilik"] >= esik[0] - 0.05 and not a.get("veri_zayif"))
            if x["yakin"]:
                x["oneri"] = "YEŞİLE YAKIN: hazırlanın, bir olay (şut/korner) yeşile çevirebilir"
            if sv != "yesil":
                x.pop("gecerlilik_dk", None)
        if x.get("oran") and p:
            x["deger"] = round(x["olasilik"] * x["oran"] - 1, 3)

    sira = {"yesil": 0, "sari": 1, "kirmizi": 2, "bilgi": 3}
    out.sort(key=lambda s: (sira[s["seviye"]], -(s["olasilik"] or 0)))
    return out
