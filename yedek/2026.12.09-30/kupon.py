"""Kupon motoru: kullanıcı kuponu hesaplama + akıllı kupon önerisi.

- Aynı maçtaki gol pazarı ayakları (Alt/Üst, takım golü, KG, 1X2) birbirine bağlıdır: birlikte tutma
  olasılığı, maçın skor matrisinden hesaplanan bağımlılık katsayısıyla düzeltilir (basit çarpım değil).
- Korner ve kart ayakları birbirinden ve gollerden bağımsız kabul edilir.
- Değer = birlikte olasılık × toplam oran − 1. Yatırım önerisi: çeyrek Kelly, kasanın en fazla %2'si.
"""
from __future__ import annotations

import itertools
import math
import time

import analyzer

GOL_PAZARLARI = {"Alt/Üst", "Gol Ev", "Gol Dep", "KG", "1X2"}
IDDAA_MARJ = 0.93        # piyasa oranı yoksa İddaa'nın adil oranın ~%7 altında oran verdiği varsayımı
MAKS_KASA = 0.02

PROFILLER = {
    "guvenli": {"ad": "Güvenli", "min_ayak": 0.78, "boyut": (2,), "min_toplam": 0.60, "ayni_mac": False},
    "dengeli": {"ad": "Dengeli", "min_ayak": 0.70, "boyut": (2, 3), "min_toplam": 0.45, "ayni_mac": True,
                "oran_araligi": (1.6, 3.5)},
    "deger": {"ad": "Değer", "min_ayak": 0.55, "boyut": (2, 3), "min_toplam": 0.35, "ayni_mac": False,
              "sadece_oranli": True, "min_ayak_deger": 0.03},
}


# ---------------------------------------------------------------- bağımlılık (aynı maç)
def _kosul(kural: dict, h: int, a: int) -> bool:
    p, s, c = kural.get("pazar"), kural.get("secim"), kural.get("cizgi")
    if p == "Alt/Üst":
        return (h + a > c) if s == "Üst" else (h + a < c)
    if p == "Gol Ev":
        return (h > c) if s == "Üst" else (h < c)
    if p == "Gol Dep":
        return (a > c) if s == "Üst" else (a < c)
    if p == "KG":
        var = h > 0 and a > 0
        return var if s == "Var" else not var
    if p == "1X2":
        return {"1": h > a, "X": h == a, "2": h < a}[s]
    return True


def bagimlilik_katsayisi(fid: int, kurallar: list[dict]) -> float:
    """Ortak olasılık / bağımsız çarpım (skor matrisinden). 1 = bağımsız, >1 birlikte gelme eğilimi."""
    mt = analyzer.SON_MATRIS.get(fid)
    if not mt or len(kurallar) < 2:
        return 1.0
    m = mt["m"]
    ortak = sum(v for (h, a), v in m.items() if all(_kosul(k, h, a) for k in kurallar))
    ayri = 1.0
    for k in kurallar:
        ayri *= sum(v for (h, a), v in m.items() if _kosul(k, h, a))
    if ayri <= 1e-6:
        return 1.0
    return max(0.3, min(ortak / ayri, 2.5))


# ---------------------------------------------------------------- güncel sinyal durumu
_analiz_onbellek: dict[int, tuple[float, dict]] = {}


def _guncel_analiz(api, fid: int) -> dict | None:
    z, a = _analiz_onbellek.get(fid, (0, None))
    if time.time() - z < 20 and a:
        return a
    try:
        a = analyzer.mac_analizi(api, fid)
    except Exception:
        return a
    _analiz_onbellek[fid] = (time.time(), a)
    return a


def canli_tuttu_mu(a: dict, kural: dict) -> bool:
    """Üst seçimli ayak canlıda zaten tuttuysa True (çizgi geçildi)."""
    if not kural or kural.get("secim") not in ("Üst", "Var"):
        return False
    c = a.get("canli") or {}
    if not c:
        return False
    ge, gd = map(int, c["skor"].split("-"))
    p, cz = kural.get("pazar"), kural.get("cizgi")
    k = a.get("korner") or {}
    kt = a.get("kart") or {}
    deger = None
    if p == "Alt/Üst":
        deger = ge + gd
    elif p == "Gol Ev":
        deger = ge
    elif p == "Gol Dep":
        deger = gd
    elif p == "KG":
        return ge > 0 and gd > 0
    elif p and p.startswith("Korner") and k.get("takim"):
        t = k["takim"]
        deger = {"Korner Ev": t["ev"]["mevcut"], "Korner Dep": t["dep"]["mevcut"]}.get(p, t["ev"]["mevcut"] + t["dep"]["mevcut"])
    elif p and p.startswith("Kart") and kt.get("takim"):
        t, kr = kt["takim"], kt["kirmizi"]
        deger = {"Kart Ev": t["ev"]["mevcut"] + kr["ev"], "Kart Dep": t["dep"]["mevcut"] + kr["dep"]}.get(p, kt["mevcut_toplam"])
    return deger is not None and cz is not None and deger > cz


def _ayni_sinyal(x: dict, ayak: dict) -> bool:
    return x["anahtar"] == ayak["anahtar"] and x.get("kural") == ayak.get("kural")


# ---------------------------------------------------------------- hesaplama
def hesapla(api, ayaklar: list[dict], kasa: float | None = None, guncelle: bool = True) -> dict:
    uyarilar, notlar = [], []
    zengin = []
    for ay in ayaklar:
        y = dict(ay)
        if guncelle and api is not None:
            a = _guncel_analiz(api, int(y["fixture_id"]))
            if a:
                y["durum"] = a.get("durum")
                y["skor"] = (a.get("canli") or {}).get("skor")
                y["dakika"] = (a.get("canli") or {}).get("dakika")
                guncel = next((x for x in a.get("sinyaller") or [] if _ayni_sinyal(x, y)), None)
                if guncel:
                    y["olasilik"] = guncel["olasilik"]
                    y["adil_oran"] = guncel.get("adil_oran")
                    y["oran"] = guncel.get("oran") or y.get("oran")
                    y["gecerlilik_dk"] = guncel.get("gecerlilik_dk")
                    y["seviye"] = guncel["seviye"]
                    if guncel["seviye"] != "yesil":
                        uyarilar.append(f"“{y['baslik']}” artık yeşil değil (şu an %{round(guncel['olasilik']*100)}).")
                    elif (guncel.get("gecerlilik_dk") or 99) < 2:
                        uyarilar.append(f"“{y['baslik']}” sinyalinin süresi doluyor; İddaa'ya yetişmeyebilirsiniz.")
                elif canli_tuttu_mu(a, y.get("kural")):
                    y["olasilik"] = 1.0
                    y["tuttu"] = True
                    notlar.append(f"✅ “{y['baslik']}” zaten tuttu.")
                elif a.get("durum") in ("FT", "AET", "PEN"):
                    uyarilar.append(f"“{y['baslik']}”: maç bitti.")
                else:
                    uyarilar.append(f"“{y['baslik']}” sinyal listesinden düştü; olasılık son bilinen değerle hesaplandı.")
                if a.get("veri_zayif"):
                    uyarilar.append(f"{y['mac']}: veri zayıf bir maç (genç/kadın/hazırlık).")
        y["adil_oran"] = y.get("adil_oran") or (round(1 / y["olasilik"], 2) if y["olasilik"] > 0.01 else None)
        y["min_iddaa"] = round((y["adil_oran"] or 1) * 1.03, 2)
        io = _sayi(y.get("iddaa_oran"))
        y["kullanilan_oran"] = io or y.get("oran")
        y["oran_kaynagi"] = "İddaa" if io else ("piyasa" if y.get("oran") else None)
        if io and y["adil_oran"] and io < y["adil_oran"]:
            uyarilar.append(f"“{y['baslik']}”: İddaa oranı {io:.2f}, adil oran {y['adil_oran']:.2f}'nin altında. "
                            f"Bu ayak kuponun değerini düşürüyor.")
        zengin.append(y)

    # Birlikte olasılık: maç bazında grupla, gol ayaklarında bağımlılığı düzelt
    P = 1.0
    gruplar: dict[int, list[dict]] = {}
    for y in zengin:
        gruplar.setdefault(int(y["fixture_id"]), []).append(y)
    for fid, g in gruplar.items():
        pg = 1.0
        for y in g:
            pg *= y["olasilik"]
        gol = [y["kural"] for y in g if (y.get("kural") or {}).get("pazar") in GOL_PAZARLARI]
        if len(gol) >= 2:
            k = bagimlilik_katsayisi(fid, gol)
            pg = min(pg * k, min(y["olasilik"] for y in g))
            if abs(k - 1) >= 0.03:
                notlar.append(f"{g[0]['mac']}: aynı maçtaki gol ayakları birbirine bağlı; "
                              f"birlikte olasılık ×{k:.2f} düzeltildi.")
        if len(g) >= 2:
            uyarilar.append(f"{g[0]['mac']}: aynı maçtan {len(g)} ayak var. Tek bir sürpriz hepsini birden yatırabilir; "
                            f"ayrıca İddaa aynı maçtan birden fazla seçimi aynı kupona kabul etmeyebilir.")
        P *= pg
    P = max(min(P, 0.999), 0.0)

    oran = 1.0
    eksik = []
    for y in zengin:
        if y["kullanilan_oran"]:
            oran *= y["kullanilan_oran"]
        else:
            eksik.append(y["baslik"])
    oran = round(oran, 2) if not eksik else None
    adil = round(1 / P, 2) if P > 0.001 else None
    sonuc = {"ayaklar": zengin, "olasilik": round(P, 4), "adil_oran": adil, "oran": oran,
             "min_toplam_oran": round((adil or 0) * 1.03, 2) if adil else None,
             "eksik_oran": eksik, "notlar": notlar}
    if len(zengin) > 3:
        uyarilar.append("3'ten fazla ayak: her ayak tutma ihtimalini düşürür; profesyoneller 2–3 ayakla sınırlı kalır.")
    if P < 0.35 and zengin:
        uyarilar.append(f"Kuponun tutma ihtimali düşük (%{round(P*100)}). Yüksek risk.")
    sonuc["risk"] = "düşük" if P >= 0.6 else "orta" if P >= 0.4 else "yüksek"
    if oran:
        ev = P * oran - 1
        sonuc["deger"] = round(ev, 3)
        kelly = (P * oran - 1) / (oran - 1) if oran > 1 else 0
        sonuc["kasa_yuzdesi"] = round(max(0.0, min(kelly * 0.25, MAKS_KASA)) * 100, 2)
        if kasa:
            sonuc["onerilen_yatirim"] = round(kasa * sonuc["kasa_yuzdesi"] / 100, 2)
        sonuc["karar"] = ("OYNANABİLİR: kupon değerli" if ev >= 0.03 else
                          "BAŞA BAŞ: değer yok, oynamak şart değil" if ev >= -0.03 else
                          "OYNAMAYIN: oranlar olasılığa göre düşük")
    else:
        sonuc["karar"] = (f"Eksik oran var. Kupon ancak toplam oran en az {sonuc['min_toplam_oran']} ise değerli olur."
                          if adil else "")
    sonuc["uyarilar"] = list(dict.fromkeys(uyarilar))
    return sonuc


def _aile(anahtar: str) -> str:
    return anahtar[:-2] if anahtar.endswith("_2") else anahtar


def _sayi(v):
    try:
        f = float(str(v).replace(",", "."))
        return f if f > 1 else None
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- akıllı öneri
def aday_havuzu(radar_maclar: list[dict]) -> list[dict]:
    havuz = []
    for m in radar_maclar:
        if m.get("veri_zayif"):
            continue
        for x in m.get("yesil") or []:
            if not x.get("kural") or x["anahtar"].startswith("kirmizi"):
                continue
            if (x.get("gecerlilik_dk") is not None and x["gecerlilik_dk"] < 3) or (x.get("adil_oran") or 0) < 1.10:
                continue
            havuz.append({"fixture_id": m["fixture_id"], "mac": m["mac"], "lig": m.get("lig"), "dakika": m.get("dakika"),
                          "skor": m.get("skor"), "anahtar": x["anahtar"], "baslik": x["baslik"], "kural": x["kural"],
                          "olasilik": x["olasilik"], "oran": x.get("oran"), "adil_oran": x.get("adil_oran"),
                          "gecerlilik_dk": x.get("gecerlilik_dk"), "seviye": "yesil"})
    havuz.sort(key=lambda y: -y["olasilik"])
    return havuz


def oner(profil: str, radar_maclar: list[dict]) -> dict | None:
    pr = PROFILLER[profil]
    havuz = [y for y in aday_havuzu(radar_maclar) if y["olasilik"] >= pr["min_ayak"]]
    if pr.get("sadece_oranli"):
        havuz = [y for y in havuz if y.get("oran") and y["olasilik"] * y["oran"] - 1 >= pr["min_ayak_deger"]]
    havuz = havuz[:16]
    en_iyi, en_puan = None, -1e9
    for n in pr["boyut"]:
        for kombi in itertools.combinations(havuz, n):
            maclar = [y["fixture_id"] for y in kombi]
            if not pr["ayni_mac"] and len(set(maclar)) < n:
                continue
            if len({(y["fixture_id"], _aile(y["anahtar"])) for y in kombi}) < n:      # aynı pazar ailesi
                continue
            h = hesapla(None, list(kombi), guncelle=False)
            P = h["olasilik"]
            if P < pr["min_toplam"]:
                continue
            tahmini_oran = 1.0
            for y in kombi:
                tahmini_oran *= y["oran"] or (y["adil_oran"] or 1) * IDDAA_MARJ
            if "oran_araligi" in pr and not (pr["oran_araligi"][0] <= tahmini_oran <= pr["oran_araligi"][1]):
                continue
            if profil == "guvenli":
                puan = P
            else:
                puan = P * tahmini_oran - (0.03 if len(set(maclar)) < n else 0)    # aynı maç için küçük ceza
            if puan > en_puan:
                en_puan, en_iyi = puan, list(kombi)
    if not en_iyi:
        return None
    sonuc = hesapla(None, en_iyi, guncelle=False)
    sonuc["profil"] = profil
    sonuc["profil_ad"] = pr["ad"]
    return sonuc


def otomatik_kaydet(radar_maclar: list[dict]):
    """Her profilin önerisini 30 dakikada bir karneye kaydeder (sistemin kupon başarısını ölçmek için)."""
    import kayit
    for profil, pr in PROFILLER.items():
        o = oner(profil, radar_maclar)
        if not o:
            continue
        kayit.kupon_kaydet(f"akilli|{profil}|{int(time.time() // 1800)}", f"Akıllı · {pr['ad']}",
                           " + ".join(dict.fromkeys(y["mac"] for y in o["ayaklar"])), o["ayaklar"], o["olasilik"])
