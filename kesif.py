"""🧪 Sürpriz Avcısı (keşif / deneme modu)

Eleştiri: "Düşük oranlı, herkesin bildiği tahminler satılmaz; az bilinen maçlarda yüksek oranlı değer bulmak gerek."
Geçmiş kayıtlarımız (14.12.2026 incelemesi) bunu destekler gibi görünse de kârın çoğu CANLI oranlarda; canlı
oran akışı gecikmeli geldiğinde (gol sonrası eski oran) sahte değer oluşur. MAÇ ÖNCESİ yüksek oranlı seçimlerde
henüz kanıtlanmış bir avantajımız yok (az bilinen lig + oran ≥2.5, maç öncesi: n=158, ROI -%6 ±25).

Bu yüzden bu ajan önce DENEME modunda çalışır:
  - Az bilinen liglerde (ONEMLI dışında), yeterli verisi olan (iki takım da ≥10 maç), maç öncesi oranı olan
    maçları tarar; oranı 2.4–8 arasında, modelin piyasadan belirgin yüksek gördüğü seçimleri AYRI bir deftere yazar.
  - Maç bitince sonucu yazar; karnesini (isabet, ROI, güven aralığı) çıkarır.
  - Kanıt eşiği (≥300 seçim ve ROI'nin %95 güven alt sınırı > 0) geçilmeden ÖNERİ olarak gösterilmez; yalnız
    yönetim panelinde görünür. Model ve mevcut sinyal eşikleri DEĞİŞMEZ.
"""
from __future__ import annotations

import json
import math
import os
import threading
import time
import traceback
from datetime import date, datetime, timedelta
from pathlib import Path

KLASOR = Path(__file__).parent / "veri"
KILIT = threading.Lock()


def _sayi(ad: str, varsayilan: float) -> float:
    try:
        return float(os.getenv(ad, varsayilan))
    except ValueError:
        return varsayilan


MIN_ORAN = _sayi("KESIF_MIN_ORAN", 2.4)
MAX_ORAN = _sayi("KESIF_MAX_ORAN", 8.0)
MIN_DEGER_HARMAN = _sayi("KESIF_MIN_DEGER", 0.03)      # piyasa %80 + model %20 harmanıyla beklenen değer
MIN_DEGER_MODEL = _sayi("KESIF_MIN_MODEL_DEGER", 0.20)  # yalnız modelle beklenen değer
MIN_MAC = 10
MAC_BASINA = 2
KANIT_N = 300


def acik_mi() -> bool:
    """Sunucuda (çok kullanıcılı) varsayılan açık; bilgisayarda kapalı (API kotası iki yerden harcanmasın)."""
    v = os.getenv("KESIF")
    if v is not None:
        return v == "1"
    return os.getenv("COK_KULLANICI") == "1"


def _defter_yolu() -> Path:
    return KLASOR / "kesif_defter.json"


def defter() -> list[dict]:
    try:
        return json.loads(_defter_yolu().read_text(encoding="utf-8"))
    except Exception:
        return []


def _yaz(kayitlar: list[dict]) -> None:
    KLASOR.mkdir(parents=True, exist_ok=True)
    gecici = _defter_yolu().with_suffix(".tmp")
    gecici.write_text(json.dumps(kayitlar, ensure_ascii=False, indent=0), encoding="utf-8")
    gecici.replace(_defter_yolu())


def adaylar(ozet: dict) -> list[dict]:
    """Bir maçın günlük özetinden (gunluk.mac_ozeti) keşif adaylarını seçer."""
    ornek = ozet.get("takim_ornek") or {}
    if ozet.get("veri_zayif") or "zayıf" in (ozet.get("veri_kalitesi") or ""):
        return []
    if min(ornek.get("ev") or 0, ornek.get("dep") or 0) < MIN_MAC:
        return []
    sec = []
    for s in ozet.get("secimler") or []:
        oran = s.get("oran") or 0
        if not (MIN_ORAN <= oran <= MAX_ORAN):
            continue
        model_deger = (s.get("model_harman") or 0) * oran - 1
        if s.get("deger", -1) >= MIN_DEGER_HARMAN and model_deger >= MIN_DEGER_MODEL:
            sec.append({**s, "model_deger": round(model_deger, 3)})
    sec.sort(key=lambda s: -s["model_deger"])
    return sec[:MAC_BASINA]


def kaydet(ozet: dict, secimler: list[dict]) -> int:
    if not secimler:
        return 0
    with KILIT:
        tum = defter()
        var = {(k["fid"], json.dumps(k["kural"], sort_keys=True)) for k in tum}
        eklenen = 0
        for s in secimler:
            anahtar = (ozet["fid"], json.dumps(s["kural"], sort_keys=True))
            if anahtar in var:
                continue
            tum.append({"fid": ozet["fid"], "mac": ozet["mac"], "lig": f'{ozet.get("lig")} ({ozet.get("ulke")})',
                        "saat": ozet.get("saat"), "baslik": s["baslik"], "pazar": s["pazar"], "kural": s["kural"],
                        "oran": s["oran"], "olasilik": s["olasilik"], "model": s.get("model_harman"),
                        "deger": s["deger"], "model_deger": s["model_deger"], "zaman": time.time(), "sonuc": None})
            eklenen += 1
        if eklenen:
            _yaz(tum)
    return eklenen


def tara(api, tarih: str, en_fazla: int | None = None) -> dict:
    """Az bilinen liglerde başlamamış maçları tarar, adayları deftere yazar."""
    import analyzer
    import gunluk as GN
    en_fazla = int(en_fazla or _sayi("KESIF_MAC", 30))
    yedek = int(_sayi("API_YEDEK", 40)) * 3
    fxs = api.gunun_maclari(tarih)
    simdi = time.time()
    aday_mac = [f for f in fxs if f["league"]["id"] not in GN.ONEMLI
                and f["fixture"]["status"]["short"] in GN.BASLAMAMIS
                and (f["fixture"].get("timestamp") or 0) > simdi + 1800
                and not analyzer.zayif_veri_mi(f)]
    aday_mac.sort(key=lambda f: f["fixture"].get("timestamp") or 0)
    taranan = eklenen = hata = 0
    for f in aday_mac[:en_fazla]:
        try:
            kalan = int(api.kalan_istek) if str(api.kalan_istek or "").isdigit() else None
        except Exception:
            kalan = None
        if kalan is not None and kalan < yedek:
            break                                     # API kotası azaldı: üyelerin analizlerine pay bırak
        try:
            a = analyzer.mac_analizi(api, f["fixture"]["id"], oranlari_dahil_et=True, fx=f)
            oz = GN.mac_ozeti(a, f)
            eklenen += kaydet(oz, adaylar(oz))
            taranan += 1
        except Exception:
            hata += 1
            traceback.print_exc()
    return {"tarih": tarih, "taranan": taranan, "eklenen": eklenen, "hata": hata}


def coz(api) -> int:
    """Bitmiş maçların sonucunu deftere yazar (yalnız sonuç alanı; kayıtlar silinmez)."""
    import kayit as K
    bekleyen = [k for k in defter() if k["sonuc"] is None]
    fids = list({k["fid"] for k in bekleyen})[:60]
    if not fids:
        return 0
    try:
        detay = api.maclar_detay(fids)
    except Exception:
        return 0
    bitti = {int(fid): fx for fid, fx in detay.items() if fx and fx["fixture"]["status"]["short"] in ("FT", "AET", "PEN")}
    iptal = {int(fid) for fid, fx in detay.items() if fx and fx["fixture"]["status"]["short"] in ("PST", "CANC", "ABD", "AWD", "WO")}
    iptal |= {k["fid"] for k in bekleyen                     # 48 saatten uzun ertelenen maç
              if K.ertelendi_mi(detay.get(k["fid"]) or detay.get(str(k["fid"])), k.get("saat"))}
    if not bitti and not iptal:
        return 0
    n = 0
    with KILIT:
        tum = defter()
        for k in tum:
            if k["sonuc"] is not None:
                continue
            if k["fid"] in iptal:
                k["sonuc"], n = "iptal", n + 1
            elif k["fid"] in bitti:
                r = K.sonuc_hesapla(k["kural"], bitti[k["fid"]])
                if r in ("kazandi", "kaybetti", "iade"):
                    k["sonuc"], k["cozum"] = r, time.time()
                    n += 1
        _yaz(tum)
    return n


def karne(kayitlar: list[dict] | None = None) -> dict:
    kayitlar = defter() if kayitlar is None else kayitlar
    biten = [k for k in kayitlar if k["sonuc"] in ("kazandi", "kaybetti")]
    bekleyen = [k for k in kayitlar if k["sonuc"] is None]

    def ozet(L):
        n = len(L)
        if not n:
            return {"n": 0}
        kz = sum(1 for k in L if k["sonuc"] == "kazandi")
        kar = [(k["oran"] - 1) if k["sonuc"] == "kazandi" else -1.0 for k in L]
        roi = sum(kar) / n
        sd = math.sqrt(sum((x - roi) ** 2 for x in kar) / (n - 1)) if n > 1 else 0
        return {"n": n, "isabet": round(kz / n, 3), "beklenen_isabet": round(sum(k["olasilik"] for k in L) / n, 3),
                "ort_oran": round(sum(k["oran"] for k in L) / n, 2), "roi": round(roi, 3),
                "roi_alt": round(roi - 1.96 * sd / math.sqrt(n), 3) if n > 1 else None,
                "roi_ust": round(roi + 1.96 * sd / math.sqrt(n), 3) if n > 1 else None}

    genel = ozet(biten)
    pazarlar = {}
    for k in biten:
        pazarlar.setdefault(k["pazar"], []).append(k)
    kanit = genel.get("n", 0) >= KANIT_N and (genel.get("roi_alt") or -1) > 0
    if genel.get("n", 0) < KANIT_N:
        karar = f"Deneme sürüyor: {genel.get('n', 0)}/{KANIT_N} sonuçlanmış seçim. Kanıtlanmadan öneri olarak gösterilmez."
    elif kanit:
        karar = "Kanıt eşiği geçildi: ROI'nin %95 güven alt sınırı sıfırın üstünde. Üyelere açmak için yönetici onayı gerekir."
    else:
        karar = "Yeterli örnek var ama kazanç kanıtlanamadı; yöntem gözden geçirilmeli."
    return {"genel": genel, "pazar": {p: ozet(L) for p, L in pazarlar.items()}, "bekleyen": len(bekleyen),
            "kanitlandi": kanit, "karar": karar, "esikler": {"min_oran": MIN_ORAN, "max_oran": MAX_ORAN,
            "min_deger_harman": MIN_DEGER_HARMAN, "min_deger_model": MIN_DEGER_MODEL, "kanit_n": KANIT_N},
            "son": sorted(kayitlar, key=lambda k: -k["zaman"])[:40]}


def dongu(api_al, aralik_sn: int = 3 * 3600) -> None:
    """Arka plan: bugün ve yarın için bir kez tarar, bekleyenleri çözer. Yalnız acik_mi() ise çalışır."""
    taranan: set[str] = set()
    time.sleep(120)
    while True:
        try:
            if acik_mi():
                api = api_al()
                if api is not None:
                    coz(api)
                    bugun = date.today()
                    for t in (bugun.isoformat(), (bugun + timedelta(days=1)).isoformat()):
                        if t not in taranan and (t != bugun.isoformat() or datetime.now().hour < 20):
                            print("🧪 Sürpriz avcısı taraması:", tara(api, t))
                            taranan.add(t)
        except Exception:
            traceback.print_exc()
        time.sleep(aralik_sn)
