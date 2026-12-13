"""Günün maç taraması: sürpriz adayları, en iyi seçimler ve sistem kuponları (N'nin k'sı).

Maç önü olasılıklar: model + piyasa oranı harmanı (analyzer). Sürpriz = piyasanın favoriye
modelin hesapladığından belirgin şekilde daha çok güvendiği maç. Sistem kuponu = seçilen N
ayağın k'lı bütün kombinasyonları (iddaa "sistem" oyunu).
"""
from __future__ import annotations

import itertools
import json
import math
import threading
import time
import traceback
from datetime import date, datetime, timedelta
from pathlib import Path

VERI = Path(__file__).parent / "veri"
KILIT = threading.Lock()
TARANIYOR: set[str] = set()

# API-Football lig kimlikleri → öncelik (yüksek = önce taranır)
ONEMLI = {2: 100, 203: 98, 3: 92, 39: 91, 140: 89, 135: 88, 78: 87, 61: 85, 848: 82, 206: 80, 204: 70,
          88: 72, 94: 74, 144: 66, 40: 64, 45: 70, 48: 60, 143: 70, 137: 70, 81: 70, 66: 66, 79: 58,
          136: 57, 141: 55, 62: 54, 197: 56, 179: 56, 207: 52, 218: 52, 119: 50, 113: 48, 103: 48,
          106: 48, 345: 48, 283: 46, 210: 46, 333: 44, 5: 75, 1: 99, 4: 95, 9: 90, 10: 60, 29: 70, 32: 80}
BASLAMAMIS = {"NS", "TBD"}
PIYASA_AGIRLIK = 0.8
IY_PAZARLAR = {"İY 1X2", "İY Alt/Üst", "İY KG"}
SECIM_BAZLI = {"İY 1X2", "2Y 1X2", "Golcü Yarı", "İY/MS"}
YARI_TUM = {"İY 1X2", "İY Alt/Üst", "İY KG", "2Y 1X2", "2Y Alt/Üst", "2Y KG", "İY/MS", "Golcü Yarı", "İki Yarıda Gol"}
IKINCI_YARI_PAZARLAR = {"2Y 1X2", "2Y Alt/Üst", "2Y KG"}
YARI_EK_PAZARLAR = {"Golcü Yarı", "İki Yarıda Gol"}
PAZARLAR = {"1X2", "ÇŞ", "Alt/Üst", "KG", "İY/MS"} | IY_PAZARLAR | IKINCI_YARI_PAZARLAR | YARI_EK_PAZARLAR
# Tam grupta beklenen seçenek sayısı (listede olmayan pazarlar 2 seçeneklidir)
GRUP_BOYU = {"1X2": 3, "ÇŞ": 3, "İY 1X2": 3, "2Y 1X2": 3, "Golcü Yarı": 3, "İY/MS": 9}


def _dosya(tarih: str) -> Path:
    return VERI / f"gunluk_{tarih}.json"


def yukle(tarih: str) -> dict | None:
    try:
        return json.loads(_dosya(tarih).read_text(encoding="utf-8"))
    except Exception:
        return None


def _kaydet(tarih: str, d: dict) -> None:
    VERI.mkdir(exist_ok=True)
    t = _dosya(tarih).with_suffix(".tmp")
    t.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    t.replace(_dosya(tarih))


def _devig(oranlar: dict) -> dict | None:
    try:
        ters = {k: 1 / float(v) for k, v in oranlar.items()}
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    t = sum(ters.values())
    return {k: v / t for k, v in ters.items()} if t else None


# ---------------------------------------------------------------- tek maç özeti
def mac_ozeti(a: dict, fx: dict) -> dict:
    ev, dep = fx["teams"]["home"]["name"], fx["teams"]["away"]["name"]
    secimler = []
    p1x2 = None
    for g in a.get("oran_tablosu") or []:
        if g["pazar"] not in PAZARLAR:
            continue
        if g["pazar"] == "1X2":
            p1x2 = {o["etiket"]: {"p": o["olasilik"], "oran": o.get("piyasa")} for o in g["secenekler"]}
        # Maç önü: piyasa (marjı çıkarılmış) %80 + model harmanı %20 — modelin piyasadan sapması
        # (özellikle kupa maçlarında) abartılı "değer" üretmesin.
        beklenen_n = GRUP_BOYU.get(g["pazar"], 2)
        tum_oran = all(o.get("piyasa") for o in g["secenekler"]) and len(g["secenekler"]) == beklenen_n
        hedef_toplam = 2.0 if g["pazar"] == "ÇŞ" else 1.0
        ters_top = sum(1 / o["piyasa"] for o in g["secenekler"]) if tum_oran else None
        for o in g["secenekler"]:
            if not o.get("piyasa") or not o.get("olasilik"):
                continue
            p = o["olasilik"]
            if ters_top:
                p_piyasa = (1 / o["piyasa"]) / ters_top * hedef_toplam
                p = PIYASA_AGIRLIK * p_piyasa + (1 - PIYASA_AGIRLIK) * p
            else:
                p = 0.5 * p + 0.5 * min(0.97, 1 / (o["piyasa"] * 1.06))   # tek taraflı oran: marjı kabaca düş
            secimler.append({"baslik": f'{g["baslik"]}: {o["etiket"]}', "pazar": g["pazar"], "kural": o["kural"],
                             "olasilik": round(p, 3), "model_harman": round(o["olasilik"], 3),
                             "oran": round(o["piyasa"], 2), "deger": round(p * o["piyasa"] - 1, 3)})
    ham = a["olasiliklar"]["1X2"]
    model = {"1": ham["1"], "0": ham["X"], "2": ham["2"]}
    piyasa = _devig({k: v["oran"] for k, v in p1x2.items()}) if p1x2 and all(v["oran"] for v in p1x2.values()) else None
    iy = a.get("ilk_yari") or {}
    ya = a.get("yarilar") or {}
    return {"fid": fx["fixture"]["id"], "mac": f"{ev} - {dep}", "ev": ev, "dep": dep,
            "lig": fx["league"].get("name"), "ulke": fx["league"].get("country"), "lig_id": fx["league"]["id"],
            "saat": fx["fixture"].get("date"), "logo_ev": fx["teams"]["home"].get("logo"),
            "logo_dep": fx["teams"]["away"].get("logo"), "veri_zayif": bool(a.get("veri_zayif")),
            "veri_kalitesi": a.get("veri_kalitesi"), "model": {k: round(v, 3) for k, v in model.items()},
            "piyasa": {k: round(v, 3) for k, v in piyasa.items()} if piyasa else None,
            "oranlar_1x2": {k: v["oran"] for k, v in p1x2.items()} if p1x2 else None,
            "harman": ({k: round(PIYASA_AGIRLIK * piyasa[k] + (1 - PIYASA_AGIRLIK) * v["p"], 3) for k, v in p1x2.items()}
                       if p1x2 and piyasa else ({k: round(v["p"], 3) for k, v in p1x2.items()} if p1x2 else None)),
            "iy_gol": iy.get("p_gol"), "iy_ms_en_olasi": ya.get("en_olasi"), "ikinci_yari": ya.get("ikinci_yari"),
            "kg": a["olasiliklar"].get("KG_var"), "ust25": (a["olasiliklar"].get("ust") or {}).get("2.5"),
            "en_olasi_skor": (a["olasiliklar"].get("en_olasi_skorlar") or [None])[0],
            "takim_ornek": a.get("takim_ornek"),
            "secimler": secimler}


SURPRIZ_MIN_MAC = 10      # model bu turnuvada her iki takımın da en az 10 maçını görmüş olmalı


def surpriz_kaniti() -> dict:
    """Sürpriz yönteminin geriye dönük sınama sonucu (sinama.py). Yoksa kanıtlanmamış sayılır."""
    try:
        import sinama
        tum = sinama.yukle() or {}
        d = tum.get("surpriz")
        if d and not tum.get("sizintisiz"):
            d = {**d, "kanitlandi": False, "karar": "kanıtlanmadı: eski sınama geleceğe bakma yanlılığı içeriyor, yeniden sınanmalı"}
    except Exception:
        d = None
    return d or {"karar": "sınanmadı", "kanitlandi": False}


def surpriz_degerlendir(m: dict) -> dict | None:
    """Piyasanın favorisi modelde belirgin daha zayıfsa sürpriz adayı.
    Dayanak: model (takımların bu turnuvadaki gol ortalamaları) ile piyasa (marjı çıkarılmış oranlar) arasındaki fark.
    Model az maç gördüğünde tahmini ortalamaya çeker ve güçlü favorileri olduğundan zayıf gösterir; bu sahte bir
    "sürpriz" üretir. Bu yüzden her iki takımın en az SURPRIZ_MIN_MAC maçı yoksa aday yapılmaz."""
    if not m.get("piyasa") or m["veri_zayif"] or "zayıf" in (m.get("veri_kalitesi") or ""):
        return None
    ornek = m.get("takim_ornek") or {}
    if min(ornek.get("ev") or 0, ornek.get("dep") or 0) < SURPRIZ_MIN_MAC:
        return None
    pz, md = m["piyasa"], m["model"]
    fav = "1" if pz["1"] >= pz["2"] else "2"
    if pz[fav] < 0.50:
        return None
    fark = pz[fav] - md[fav]
    model_fav = max(md, key=md.get)
    ters = model_fav != fav and md[model_fav] - md[fav] > 0.03
    if fark < 0.07 and not ters:
        return None
    rakip = "2" if fav == "1" else "1"
    cs_secim = "X2" if fav == "1" else "1X"
    cs = next((s for s in m["secimler"] if s["pazar"] == "ÇŞ" and s["kural"]["secim"] == cs_secim), None)
    alt = next((s for s in m["secimler"] if s["pazar"] == "1X2" and s["kural"]["secim"] == rakip), None)
    beraber = next((s for s in m["secimler"] if s["pazar"] == "1X2" and s["kural"]["secim"] == "X"), None)
    puan = fark + (0.05 if ters else 0)
    seviye = "yüksek" if puan >= 0.15 else "orta" if puan >= 0.10 else "düşük"
    fav_ad = m["ev"] if fav == "1" else m["dep"]
    rak_ad = m["dep"] if fav == "1" else m["ev"]
    kanit = surpriz_kaniti()
    return {"kanit": kanit, "ornek": ornek, "dayanak": [
                f"Piyasa (bahis şirketlerinin marjı çıkarılmış oranları): {fav_ad} kazanır %{round(pz[fav]*100)}.",
                f"Model (yalnız iki takımın bu turnuvadaki maç başı gol ortalamaları; {ornek.get('ev')} ve {ornek.get('dep')} maç): %{round(md[fav]*100)}.",
                "Model kadro kalitesini, sakatlıkları, rotasyonu ve iç lig formunu görmez; piyasa görür. Fark çoğu zaman modelin eksik bilgisidir."],
            "fid": m["fid"], "mac": m["mac"], "lig": m["lig"], "saat": m["saat"], "logo_ev": m["logo_ev"],
            "logo_dep": m["logo_dep"], "favori": fav_ad, "favori_kod": fav, "rakip": rak_ad,
            "piyasa_favori": pz[fav], "model_favori": md[fav], "fark": round(fark, 3), "ters": ters,
            "seviye": seviye, "puan": round(puan, 3),
            "oneri_cs": cs, "oneri_rakip": alt, "oneri_x": beraber,
            "aciklama": (f"Piyasa {fav_ad} için %{round(pz[fav]*100)} veriyor, model %{round(md[fav]*100)} görüyor"
                         + (f"; model favoriyi {rak_ad if model_fav == rakip else 'beraberlik'} olarak görüyor" if ters else "")
                         + ".")}


# ---------------------------------------------------------------- tarama
def hedef_tarih(simdi: datetime | None = None) -> str:
    simdi = simdi or datetime.now()
    return (simdi.date() + timedelta(days=1 if simdi.hour >= 21 else 0)).isoformat()


def tara(api, tarih: str, en_fazla: int = 45) -> dict:
    import analyzer
    fxs = api.gunun_maclari(tarih)
    simdi = time.time()
    aday = [f for f in fxs if f["league"]["id"] in ONEMLI and f["fixture"]["status"]["short"] in BASLAMAMIS
            and (f["fixture"].get("timestamp") or 0) > simdi - 600]
    aday.sort(key=lambda f: (-ONEMLI[f["league"]["id"]], f["fixture"].get("timestamp") or 0))
    maclar, hatalar = [], 0
    for f in aday[:en_fazla]:
        try:
            a = analyzer.mac_analizi(api, f["fixture"]["id"], oranlari_dahil_et=True, fx=f)
            ozet = mac_ozeti(a, f)
            if ozet["secimler"]:
                maclar.append(ozet)
        except Exception:
            hatalar += 1
            traceback.print_exc()
    surprizler = [s for s in (surpriz_degerlendir(m) for m in maclar) if s]
    surprizler.sort(key=lambda s: -s["puan"])
    d = {"tarih": tarih, "zaman": time.time(), "mac_sayisi": len(maclar), "taranan": len(aday[:en_fazla]),
         "hata": hatalar, "maclar": maclar, "surprizler": surprizler}
    d["oneriler"] = sistem_onerileri(d)
    return d


def arkaplan_tara(api, tarih: str, zorla: bool = False, tazelik_sn: int = 3600) -> bool:
    """Tarama yoksa ya da eskiyse arka planda başlatır. Başlattıysa True."""
    d = yukle(tarih)
    if not zorla and d and time.time() - d.get("zaman", 0) < tazelik_sn:
        return False
    with KILIT:
        if tarih in TARANIYOR:
            return False
        TARANIYOR.add(tarih)

    def is_():
        try:
            _kaydet(tarih, tara(api, tarih))
        except Exception:
            traceback.print_exc()
        finally:
            with KILIT:
                TARANIYOR.discard(tarih)
    threading.Thread(target=is_, daemon=True).start()
    return True


# ---------------------------------------------------------------- sistem kuponu
def _esit_simetrik(oranlar: list[float], k: int) -> float:
    """Elemanter simetrik polinom e_k: kazanan ayakların k'lı kombinasyonlarının oran çarpımları toplamı."""
    e = [1.0] + [0.0] * k
    for o in oranlar:
        for j in range(k, 0, -1):
            e[j] += e[j - 1] * o
    return e[k]


def sistem_hesapla(ayaklar: list[dict], k: int, kolon_bedeli: float = 10.0) -> dict:
    """N ayaktan k'lı sistem: kolon sayısı, maliyet, kazanma/kâr olasılığı, beklenen getiri.

    ayaklar: [{"olasilik": p, "oran": o, ...}] (ayaklar bağımsız kabul edilir; her maçtan tek ayak).
    """
    n = len(ayaklar)
    if not 1 <= k <= n or n > 14:
        raise ValueError("Sistem için 1 ≤ k ≤ N ≤ 14 olmalı.")
    try:
        ps = [max(min(float(a["olasilik"]), 0.999), 0.001) for a in ayaklar]
        os_ = [float(a["oran"]) for a in ayaklar]
    except (KeyError, TypeError, ValueError):
        raise ValueError("Her ayakta geçerli 'olasilik' ve 'oran' olmalı.")
    if any(o <= 1 for o in os_):
        raise ValueError("Oranlar 1'den büyük olmalı.")
    kolon = math.comb(n, k)
    maliyet = kolon * kolon_bedeli
    p_kazanc = p_kar = beklenen = 0.0
    dagilim = [0.0] * (n + 1)
    for maske in range(1 << n):
        p, kazanan = 1.0, []
        for i in range(n):
            if maske >> i & 1:
                p *= ps[i]
                kazanan.append(os_[i])
            else:
                p *= 1 - ps[i]
        dagilim[len(kazanan)] += p
        if len(kazanan) >= k:
            odeme = _esit_simetrik(kazanan, k) * kolon_bedeli
            beklenen += p * odeme
            p_kazanc += p
            if odeme > maliyet:
                p_kar += p
    sirali = sorted(os_)
    min_odeme = math.prod(sirali[:k]) * kolon_bedeli
    max_odeme = _esit_simetrik(os_, k) * kolon_bedeli
    return {"n": n, "k": k, "ad": f"{n}'{_ek(n)} {k}'{_ek2(k)}" if k < n else f"{n} maçlık kombine",
            "kolon": kolon, "kolon_bedeli": kolon_bedeli, "maliyet": round(maliyet, 2),
            "p_kazanc": round(p_kazanc, 4), "p_kar": round(p_kar, 4),
            "beklenen_odeme": round(beklenen, 2), "beklenen_kar": round(beklenen - maliyet, 2),
            "getiri_orani": round(beklenen / maliyet - 1, 4) if maliyet else None,
            "min_odeme": round(min_odeme, 2), "max_odeme": round(max_odeme, 2),
            "tutan_dagilimi": [round(x, 4) for x in dagilim]}


def _ek(n: int) -> str:     # "5'in", "4'ün", "6'nın" ...
    return {1: "in", 2: "nin", 3: "ün", 4: "ün", 5: "in", 6: "nın", 7: "nin", 8: "in", 9: "un", 10: "un",
            11: "in", 12: "nin", 13: "ün", 14: "ün"}.get(n, "in")


def _ek2(k: int) -> str:    # "3'ü", "2'si" ...
    return {1: "i", 2: "si", 3: "ü", 4: "ü", 5: "i", 6: "sı", 7: "si", 8: "i", 9: "u", 10: "u",
            11: "i", 12: "si", 13: "ü"}.get(k, "i")


def sistem_tablosu(ayaklar: list[dict], kolon_bedeli: float = 10.0) -> list[dict]:
    n = len(ayaklar)
    return [sistem_hesapla(ayaklar, k, kolon_bedeli) for k in range(max(1, n - 3), n + 1)]


_YARI_KURAL = {"p_min": 0.62, "oran_min": 1.30, "oran_max": 2.60, "deger_min": -0.03, "sirala": "ev", "min_ayak": 3}

PROFILLER = {
    "guvenli": {"ad": "🛡 Güvenli sistem", "aciklama": "Tutma olasılığı yüksek ayaklar; düşük oran, sık kazanç.",
                "p_min": 0.68, "oran_min": 1.25, "oran_max": 1.75, "deger_min": -0.04, "n": 5, "sirala": "olasilik"},
    "dengeli": {"ad": "⚖ Dengeli sistem", "aciklama": "Olasılık ve oranın dengesi; piyasaya göre değerli ayaklar öncelikli.",
                "p_min": 0.50, "oran_min": 1.50, "oran_max": 2.40, "deger_min": -0.02, "n": 6, "sirala": "ev"},
    "surpriz": {"ad": "💥 Sürpriz sistemi", "aciklama": "Sürpriz adaylarında favoriye karşı çifte şans/rakip; az tutar ama oranı yüksek.",
                "n": 4, "sirala": "ev"},
    "iy": {"ad": "⏱ İlk yarı kuponu", "aciklama": "Yalnız ilk yarı pazarları (İY 1X2, İY Alt/Üst, İY KG); her maçtan tek ayak.",
           "pazarlar": IY_PAZARLAR, "n": 4, **_YARI_KURAL},
    "2y": {"ad": "🔁 İkinci yarı kuponu", "aciklama": "Yalnız ikinci yarı pazarları ile Golcü Yarı / İki Yarıda Gol; her maçtan tek ayak.",
           "pazarlar": IKINCI_YARI_PAZARLAR | YARI_EK_PAZARLAR, "n": 4, **_YARI_KURAL},
    "yari_karma": {"ad": "🔀 Yarı karma", "aciklama": "İlk ve ikinci yarı pazarlarından karışık; aynı maçtan tek ayak.",
                   "pazarlar": IY_PAZARLAR | IKINCI_YARI_PAZARLAR | YARI_EK_PAZARLAR, "n": 5, "karma": True, **_YARI_KURAL},
}


def _ayak_fid(a: dict):
    f = a.get("fid")
    if f is None:
        f = a.get("fixture_id")
    try:
        return int(f) if f is not None else None
    except (TypeError, ValueError):
        return str(f)


def _tekil_mac(ayaklar: list[dict]) -> list[dict]:
    """Aynı maçtan (fid / fixture_id) ikinci ayağı atar; sıra korunur."""
    gorulen, out = set(), []
    for a in ayaklar:
        f = _ayak_fid(a)
        if f is not None and f in gorulen:
            continue
        if f is not None:
            gorulen.add(f)
        out.append(a)
    return out


def _aday_secimler(d: dict, pr: dict) -> list[dict]:
    havuz = []
    izinli = pr.get("pazarlar")
    for m in d.get("maclar", []):
        if m["veri_zayif"]:
            continue
        en = None
        for s in m["secimler"]:
            if izinli is not None and s.get("pazar") not in izinli:
                continue
            if not (s["olasilik"] >= pr["p_min"] and pr["oran_min"] <= s["oran"] <= pr["oran_max"]
                    and s["deger"] >= pr["deger_min"]):
                continue
            puan = s["olasilik"] if pr["sirala"] == "olasilik" else s["deger"] + 0.25 * s["olasilik"]
            if en is None or puan > en[0]:
                en = (puan, s)
        if en:
            havuz.append((en[0], {**en[1], "fid": m["fid"], "mac": m["mac"], "saat": m["saat"]}))
    havuz.sort(key=lambda x: -x[0])
    return _tekil_mac([s for _, s in havuz])


def _yari_turu(pazar: str) -> str:
    return "iy" if pazar in IY_PAZARLAR else "2y"


def _karma_sec(d: dict, pr: dict) -> list[dict]:
    """İlk n'i alır; hepsi aynı yarıdansa diğer yarının (kalan maçlardan ya da son ayağın maçından) en iyi
    adayını son ayağın yerine koyar. Aynı maçtan tek ayak kuralı korunur."""
    n = pr["n"]
    secim = _aday_secimler(d, pr)[:n]
    turler = {_yari_turu(a["pazar"]) for a in secim}
    if len(turler) == 1 and len(secim) >= 2:
        diger_pazar = (IKINCI_YARI_PAZARLAR | YARI_EK_PAZARLAR) if turler == {"iy"} else IY_PAZARLAR
        kullanilan = {_ayak_fid(a) for a in secim[:-1]}
        diger = next((a for a in _aday_secimler(d, {**pr, "pazarlar": diger_pazar})
                      if _ayak_fid(a) not in kullanilan), None)
        if diger:
            secim = secim[:-1] + [diger]
    return secim


def en_iyi_sistem(tablo: list[dict]) -> dict:
    """Önerilen sistem: k < N ve kâr olasılığı ≥ %30 olanlardan getiri oranı en yüksek; yoksa kâr olasılığı
    en yüksek. Eşitlikte daha az kolonlu sistem."""
    if not tablo:
        raise ValueError("Sistem tablosu boş.")
    uygun = [t for t in tablo if t["k"] < t["n"] and t["p_kar"] >= 0.30]
    if uygun:
        return max(uygun, key=lambda t: (t["getiri_orani"] if t["getiri_orani"] is not None else -9, -t["kolon"]))
    return max(tablo, key=lambda t: (t["p_kar"], -t["kolon"]))


def yatirim_onerisi(sistem: dict, kasa: float = 1000.0) -> dict:
    """Çeyrek-Kelly yaklaşımı ile sisteme yatırılacak toplam tutar ve kolon başı tutar (kasanın en fazla %2'si)."""
    kasa = max(float(kasa or 0), 0.0)
    maliyet, kolon = sistem["maliyet"], sistem["kolon"]
    g = sistem.get("getiri_orani")
    b = (sistem["max_odeme"] / maliyet - 1) if maliyet else 0
    if g is None or g <= 0 or sistem.get("beklenen_kar", 0) <= 0:
        return {"tutar": 0, "kolon_basi": 0, "kasa_orani": 0.0, "carpan": 0.0, "kasa": kasa,
                "mesaj": "Beklenen getiri negatif: oynamayın ya da en küçük tutarla oynayın"}
    if b <= 0:
        return {"tutar": 0, "kolon_basi": 0, "kasa_orani": 0.0, "carpan": 0.0, "kasa": kasa,
                "mesaj": "En yüksek ödeme maliyeti aşmıyor: oynamayın"}
    oran = min(0.02, 0.25 * g / b)
    tutar = round(kasa * oran)
    kolon_basi = round(tutar / kolon, 2) if kolon else 0
    return {"tutar": tutar, "kolon_basi": kolon_basi, "kasa_orani": round(oran, 4),
            "carpan": round(kolon_basi / sistem["kolon_bedeli"], 2) if sistem.get("kolon_bedeli") else None,
            "kasa": kasa,
            "mesaj": f"Kasanın %{oran * 100:.2f}'i: toplam {tutar} TL, kolon başı {kolon_basi} TL ({kolon} kolon)"}


def sinama_engeli() -> dict | None:
    """Disiplin kuralı: sınama yapıldıysa yarı pazarlarında YALNIZ "güvenilir" çıkan gruplar (pazar + çizgi) önerilere girer.
    Bir grubun bir tarafı (ör. Üst) sınanır; tamamlayıcı tarafı (Alt) aynı Brier'e sahip olduğundan karar grubun tamamına uygulanır.
    Sınanmamış yarı grupları (ör. İY/MS, 2.5 çizgisi, canlı çizgiler) sınama varken önerilmez. Sınama yoksa engel yok (None)."""
    try:
        import sinama
        d = sinama.yukle() or {}
    except Exception:
        return None
    if not d.get("sizintisiz"):
        return None                           # eski (sızıntılı) sınama: karar verilemez
    if not d.get("pazarlar") or not any(p.get("n", 0) >= 25 for p in d["pazarlar"]):
        return None                           # anlamlı örneklem yok: sınama yapılmamış say
    izinli = set()
    for p in d["pazarlar"]:
        if p.get("karar") == "güvenilir":
            pz, c = _grup_anahtari_metin(p["pazar"])
            if pz in SECIM_BAZLI:             # 1X2 tipi: taraflar birbirini tamamlamaz, karar seçime özgü
                izinli.add((pz, None, p["pazar"].rsplit(" ", 1)[-1]))
            else:
                izinli.add((pz, c))
    return {"izinli": izinli}


def _grup_anahtari_metin(ad: str) -> tuple:
    """sinama._anahtar biçimini ("İY Alt/Üst 0.5 Üst", "2Y 1X2 1") (pazar, çizgi) grubuna çevirir."""
    import re
    for pz in sorted(YARI_TUM, key=len, reverse=True):
        if ad.startswith(pz):
            m = re.match(r"\s*([\d.]+)\s", ad[len(pz):]) if "Alt/Üst" in pz else None
            return (pz, float(m.group(1)) if m else None)
    return (ad, None)


def _engelli(s: dict, engel) -> bool:
    if not engel:
        return False
    k = s.get("kural") or {}
    pazar = k.get("pazar") or s.get("pazar")
    if pazar not in YARI_TUM:
        return False
    if pazar in SECIM_BAZLI:
        return (pazar, None, k.get("secim")) not in engel["izinli"]
    c = k.get("cizgi")
    return (pazar, float(c) if c is not None else None) not in engel["izinli"]


def _engelsiz(d: dict, engel: set[str]) -> dict:
    if not engel:
        return d
    return {**d, "maclar": [{**m, "secimler": [x for x in m.get("secimler", []) if not _engelli(x, engel)]}
                            for m in d.get("maclar", [])]}


def sistem_onerileri(d: dict, kolon_bedeli: float = 10.0, kasa: float = 1000.0) -> list[dict]:
    out = []
    engel = sinama_engeli()
    d = _engelsiz(d, engel)
    for kod, pr in PROFILLER.items():
        if kod == "surpriz" and not surpriz_kaniti().get("kanitlandi"):
            out.append({"kod": kod, "ad": pr["ad"], "aciklama": pr["aciklama"], "yok": True,
                        "mesaj": "Sürpriz yöntemi geriye dönük sınamada kanıtlanmadığı için kupon kurulmuyor (disiplin kuralı)."})
            continue
        if kod == "surpriz":
            ayaklar = []
            for s in d.get("surprizler", []):
                sec = s.get("oneri_cs") or s.get("oneri_rakip")
                if sec:
                    ayaklar.append({**sec, "fid": s["fid"], "mac": s["mac"], "saat": s["saat"]})
            ayaklar = _tekil_mac(ayaklar)[:pr["n"]]
        elif pr.get("karma"):
            ayaklar = _karma_sec(d, pr)
        else:
            ayaklar = _aday_secimler(d, pr)[:pr["n"]]
        min_ayak = pr.get("min_ayak", 3)
        if len(ayaklar) < min_ayak:
            out.append({"kod": kod, "ad": pr["ad"], "aciklama": pr["aciklama"], "yok": True,
                        "mesaj": f"Bugünün maçlarında bu profile uyan yeterli seçim (en az {min_ayak}) yok."})
            continue
        tablo = sistem_tablosu(ayaklar, kolon_bedeli)
        oner = en_iyi_sistem(tablo)
        out.append({"kod": kod, "ad": pr["ad"], "aciklama": pr["aciklama"], "ayaklar": ayaklar,
                    "tablo": tablo, "onerilen_k": oner["k"], "yatirim": yatirim_onerisi(oner, kasa)})
    return out


# ---------------------------------------------------------------- canlı yarı kuponu
def _canli_uygun(m: dict, yari: str) -> bool:
    durum = (m.get("durum") or "").upper()
    dk = m.get("dakika")
    if yari == "iy":
        return durum == "1H" and dk is not None and dk <= 35
    return durum == "HT" or (durum == "2H" and dk is not None and dk <= 55)


def canli_yari_kuponu(maclar: list[dict], yari: str, kolon_bedeli: float = 10.0) -> dict:
    """Oynanmakta olan maçlardan ilk yarı ("iy") ya da ikinci yarı ("2y") kuponu: her maçtan en iyi tek ayak
    (p ≥ 0.65, değer ≥ -0.03; puan = değer + 0.25·p), en fazla 4 ayak."""
    if yari not in ("iy", "2y"):
        raise ValueError('yari "iy" ya da "2y" olmalı.')
    izinli = IY_PAZARLAR if yari == "iy" else IKINCI_YARI_PAZARLAR
    ad = "İlk yarı" if yari == "iy" else "İkinci yarı"
    engel = sinama_engeli()
    en_iyi: dict = {}
    for m in maclar or []:
        if not _canli_uygun(m, yari):
            continue
        fid = m.get("fixture_id")
        for s in m.get("secimler") or []:
            if s.get("pazar") not in izinli or not s.get("oran") or s["oran"] <= 1 or _engelli(s, engel):
                continue
            if not (s["olasilik"] >= 0.65 and s["deger"] >= -0.03):
                continue
            puan = s["deger"] + 0.25 * s["olasilik"]
            if fid not in en_iyi or puan > en_iyi[fid][0]:
                en_iyi[fid] = (puan, {**s, "fixture_id": fid, "fid": fid, "mac": m.get("mac"),
                                      "dakika": m.get("dakika"), "durum": m.get("durum")})
    ayaklar = _tekil_mac([a for _, a in sorted(en_iyi.values(), key=lambda x: -x[0])])[:4]
    if len(ayaklar) < 2:
        return {"yok": True, "yari": yari,
                "mesaj": f"{ad} için şu an uygun canlı ayak yok (en az 2 maçtan p ≥ %65 ve değer ≥ -%3 gerekli)."}
    tablo = sistem_tablosu(ayaklar, kolon_bedeli)
    oner = en_iyi_sistem(tablo)
    return {"yari": yari, "ayaklar": ayaklar, "tablo": tablo, "onerilen_k": oner["k"],
            "mesaj": f"{ad} canlı kuponu: {len(ayaklar)} maç; önerilen {oner['ad']}."}


# ---------------------------------------------------------------- oynanan sistem kuponları (karne)
SISTEM_DOSYA = VERI / "sistem_kuponlar.json"


def _sistemler() -> list:
    try:
        return json.loads(SISTEM_DOSYA.read_text(encoding="utf-8"))
    except Exception:
        return []


def sistem_kaydet(ayaklar: list[dict], k: int, kolon_bedeli: float, ad: str | None = None) -> dict:
    h = sistem_hesapla(ayaklar, k, kolon_bedeli)
    with KILIT:
        tum = _sistemler()
        imza = (sorted((str(_ayak_fid(a)), str(a.get("baslik"))) for a in ayaklar), k)
        for x in tum[-20:]:
            if (sorted((str(_ayak_fid(a)), str(a.get("baslik"))) for a in x["ayaklar"]), x["k"]) == imza and time.time() - x["zaman"] < 900:
                return {**x, "zaten": True}
        kayit = {"id": int(time.time() * 1000), "zaman": time.time(), "ad": ad or h["ad"], "k": k,
                 "kolon_bedeli": kolon_bedeli, "ayaklar": [{**a, "durum": "bekliyor"} for a in ayaklar], "hesap": h}
        tum.append(kayit)
        VERI.mkdir(exist_ok=True)
        _sistem_yaz(tum)
    return kayit


def _sistem_yaz(tum: list) -> None:
    VERI.mkdir(exist_ok=True)
    gecici = SISTEM_DOSYA.with_suffix(".tmp")
    gecici.write_text(json.dumps(tum[-200:], ensure_ascii=False), encoding="utf-8")
    gecici.replace(SISTEM_DOSYA)


def sistemleri_coz(api) -> list:
    import kayit as K
    tum = _sistemler()
    bekleyen = {_ayak_fid(a) for x in tum for a in x["ayaklar"] if a.get("durum") == "bekliyor" and _ayak_fid(a)}
    if bekleyen and api is not None:
        try:
            detay = api.maclar_detay(list(bekleyen)[:40])
        except Exception:
            detay = {}
        sonuclar = {}
        for fid, fx in detay.items():
            if fx and fx["fixture"]["status"]["short"] in ("FT", "AET", "PEN"):
                sonuclar[int(fid)] = fx
        if sonuclar:
            with KILIT:                      # oku-değiştir-yaz tamamı kilit altında (eşzamanlı kayıt kaybolmasın)
                tum = _sistemler()
                for x in tum:
                    for a in x["ayaklar"]:
                        fx = sonuclar.get(_ayak_fid(a))
                        if a.get("durum") == "bekliyor" and fx:
                            r = K.sonuc_hesapla(a.get("kural") or {}, fx)
                            if r in ("kazandi", "kaybetti", "iade"):
                                a["durum"] = r
                _sistem_yaz(tum)
    for x in tum:
        # iade olan ayak 1.00 oranla tutmuş sayılır (iddaa kuralı)
        tutan = [({**a, "oran": 1.0} if a["durum"] == "iade" else a) for a in x["ayaklar"] if a["durum"] in ("kazandi", "iade")]
        biten = all(a["durum"] != "bekliyor" for a in x["ayaklar"])
        odeme = _esit_simetrik([a["oran"] for a in tutan], x["k"]) * x["kolon_bedeli"] if len(tutan) >= x["k"] else 0.0
        x["ozet"] = {"tutan": len(tutan), "n": len(x["ayaklar"]), "bitti": biten, "odeme": round(odeme, 2),
                     "maliyet": x["hesap"]["maliyet"], "kar": round(odeme - x["hesap"]["maliyet"], 2) if biten else None}
    return list(reversed(tum))


# ---------------------------------------------------------------------------
# 🛡 Günün en sağlam seçimleri: farklı liglerden, kontrol listesinden geçmiş, en yüksek olasılıklı seçimler
# ---------------------------------------------------------------------------
SAGLAM_PAZAR = ("1X2", "ÇŞ", "Alt/Üst", "KG")
SAGLAM_MIN_P = 0.75
SAGLAM_MIN_ORAN = 1.10
_SAGLAM_ONB: dict[str, tuple[float, dict]] = {}


def _poisson_binom(ps: list[float]) -> list[float]:
    d = [1.0]
    for q in ps:
        n = [0.0] * (len(d) + 1)
        for i, v in enumerate(d):
            n[i] += v * (1 - q)
            n[i + 1] += v * q
        d = n
    return d


def en_saglam(api, tarih: str, n: int = 10, zorla: bool = False) -> dict:
    """Her ligden en fazla bir maç; oranı ≥1.10, piyasaya demirli olasılığı ≥%75 seçimler; kontrol listesiyle çelişen elenir.
    Not: 'sağlam' = yüksek olasılık; değer (oranın olasılığın üstünde olması) değildir. Kombine edilince olasılık çarpılır."""
    import math
    on = _SAGLAM_ONB.get(tarih)
    if on and not zorla and time.time() - on[0] < 1200:
        return on[1]
    d = yukle(tarih) or {}
    simdi = time.time()
    adaylar = []
    for m in d.get("maclar") or []:
        try:
            bas = datetime.fromisoformat(m["saat"]).timestamp()
        except (ValueError, KeyError, TypeError):
            continue
        if bas < simdi + 15 * 60 or m.get("veri_zayif"):
            continue
        for s in m.get("secimler") or []:
            if s.get("pazar") in SAGLAM_PAZAR and s.get("oran") and s["oran"] >= SAGLAM_MIN_ORAN and s["olasilik"] >= SAGLAM_MIN_P:
                adaylar.append((m, s))
    adaylar.sort(key=lambda x: -x[1]["olasilik"])
    secilen, elenen, ligler = [], [], set()
    import on_kontrol as OK
    for m, s in adaylar:
        if len(secilen) >= n:
            break
        lig = m.get("lig_id") or m.get("lig")
        if lig in ligler:
            continue
        kontrol = None
        try:
            kontrol = OK.uret(api, api.mac(int(m["fid"])))
        except Exception:
            pass
        gecer, neden = OK.kapi(s, kontrol)
        if not gecer:
            elenen.append({"mac": m["mac"], "baslik": s["baslik"], "neden": neden})
            continue
        ligler.add(lig)
        secilen.append({"fixture_id": int(m["fid"]), "mac": m["mac"], "lig": m.get("lig"), "lig_id": lig, "saat": m["saat"],
                        "baslik": s["baslik"], "pazar": s["pazar"], "kural": s.get("kural"), "oran": s["oran"],
                        "olasilik": round(s["olasilik"], 3), "deger": round(s.get("deger") or 0, 3),
                        "kontrol": (kontrol or {}).get("bayraklar"), "kontrol_tamam": (kontrol or {}).get("tamamlanma")})
    secilen.sort(key=lambda x: x["saat"])
    ps = [x["olasilik"] for x in secilen]
    dag = _poisson_binom(ps)
    k = len(secilen)
    ozet = {"adet": k, "toplam_oran": round(math.prod(x["oran"] for x in secilen), 2) if secilen else None,
            "p_hepsi": round(math.prod(ps), 3) if ps else None,
            "p_bir_eksik": round(sum(dag[k - 1:]), 3) if k else None,
            "beklenen_getiri": round(math.prod(x["olasilik"] * x["oran"] for x in secilen) - 1, 3) if secilen else None}
    if k >= 6:
        yarim = [secilen[:k // 2], secilen[k // 2:]]
        ozet["iki_kupon"] = [{"oran": round(math.prod(x["oran"] for x in y), 2), "p": round(math.prod(x["olasilik"] for x in y), 3)}
                             for y in yarim]
    out = {"tarih": tarih, "zaman": time.time(), "secimler": secilen, "elenen": elenen, "ozet": ozet}
    try:
        import yayin
        for x in secilen:
            if x.get("kural"):
                yayin.kaydet(x["fixture_id"], x["mac"], x["saat"], "en_saglam", x["baslik"], x["kural"], x["oran"], x["olasilik"])
    except Exception:
        pass
    _SAGLAM_ONB[tarih] = (time.time(), out)
    return out
