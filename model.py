"""
Olasılık modeli: maç öncesi Poisson / Dixon-Coles + canlı (maç içi) güncelleme.

Hiçbir model skoru "kesin" bilemez. Bu modül her skor için bir OLASILIK verir;
bahis önerileri bu olasılıkların oranlarla karşılaştırılmasından çıkar.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

MAX_GOL = 10          # skor matrisinde takım başına üst sınır
LIG_ORT_EV = 1.45     # veri yoksa kullanılacak varsayılan lig ortalamaları
LIG_ORT_DEP = 1.15
DC_RHO = -0.08        # Dixon-Coles düşük skor düzeltmesi


def poisson_pmf(k: int, lam: float) -> float:
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(-lam) * lam ** k / math.factorial(k)


def _dc_tau(i: int, j: int, lh: float, la: float, rho: float) -> float:
    if i == 0 and j == 0:
        return 1 - lh * la * rho
    if i == 0 and j == 1:
        return 1 + lh * rho
    if i == 1 and j == 0:
        return 1 + la * rho
    if i == 1 and j == 1:
        return 1 - rho
    return 1.0


def skor_matrisi(lh: float, la: float, dixon_coles: bool = True,
                 mevcut: tuple[int, int] = (0, 0)) -> dict[tuple[int, int], float]:
    """Kalan süre için beklenen goller (lh, la) -> final skor olasılıkları."""
    m: dict[tuple[int, int], float] = {}
    for i in range(MAX_GOL + 1):
        for j in range(MAX_GOL + 1):
            p = poisson_pmf(i, lh) * poisson_pmf(j, la)
            if dixon_coles:
                p *= max(_dc_tau(i, j, lh, la, DC_RHO), 0.0)
            m[(mevcut[0] + i, mevcut[1] + j)] = p
    toplam = sum(m.values())
    return {k: v / toplam for k, v in m.items()}


# ---------------------------------------------------------------- maç öncesi
@dataclass
class TakimProfili:
    ad: str
    ic_saha_attigi: float | None = None    # maç başı ortalama
    ic_saha_yedigi: float | None = None
    dep_attigi: float | None = None
    dep_yedigi: float | None = None
    oynanan: int = 0


def mac_oncesi_beklenen(ev: TakimProfili, dep: TakimProfili) -> tuple[float, float]:
    """Ev sahibi ve deplasman için 90 dakikalık beklenen gol (lambda)."""
    def ort(a, b, varsayilan):
        degerler = [x for x in (a, b) if x is not None]
        return sum(degerler) / len(degerler) if degerler else varsayilan

    lh = ort(ev.ic_saha_attigi, dep.dep_yedigi, LIG_ORT_EV)
    la = ort(dep.dep_attigi, ev.ic_saha_yedigi, LIG_ORT_DEP)

    # Az maç oynanmışsa lig ortalamasına doğru büz (küçük örneklem gürültüsü)
    n = min(ev.oynanan, dep.oynanan)
    w = n / (n + 6) if n else 0.0
    lh = w * lh + (1 - w) * LIG_ORT_EV
    la = w * la + (1 - w) * LIG_ORT_DEP
    return max(lh, 0.15), max(la, 0.15)


# ---------------------------------------------------------------- canlı
@dataclass
class CanliDurum:
    dakika: int
    skor_ev: int = 0
    skor_dep: int = 0
    kirmizi_ev: int = 0
    kirmizi_dep: int = 0
    xg_ev: float | None = None
    xg_dep: float | None = None
    isabetli_sut_ev: int | None = None
    isabetli_sut_dep: int | None = None
    toplam_sut_ev: int | None = None
    toplam_sut_dep: int | None = None
    sari_ev: int | None = None
    sari_dep: int | None = None
    korner_ev: int | None = None
    korner_dep: int | None = None
    topa_sahip_ev: float | None = None
    notlar: list[str] = field(default_factory=list)


def _tahmini_xg(isabetli: int | None, toplam: int | None) -> float | None:
    if isabetli is None and toplam is None:
        return None
    isabetli = isabetli or 0
    isabetsiz = max((toplam or isabetli) - isabetli, 0)
    return 0.30 * isabetli + 0.05 * isabetsiz


def canli_beklenen(lh90: float, la90: float, d: CanliDurum) -> tuple[float, float]:
    """Maçın kalanı için beklenen goller."""
    dk = max(min(d.dakika, 95), 0)
    kalan = max(93 - dk, 0.5)           # ~3 dk uzatma varsayımı
    oran = kalan / 90

    rh, ra = lh90, la90                  # 90 dk'lık tempo
    xh = d.xg_ev if d.xg_ev is not None else _tahmini_xg(d.isabetli_sut_ev, d.toplam_sut_ev)
    xa = d.xg_dep if d.xg_dep is not None else _tahmini_xg(d.isabetli_sut_dep, d.toplam_sut_dep)
    if dk >= 10 and xh is not None and xa is not None:
        # Canlı tempo ile maç öncesi beklentiyi karıştır; maç ilerledikçe canlıya güven artar.
        # v48: ağırlık dk/(dk+40) (30'→%43, 60'→%60, 90'→%69); eskiden 60'ta yalnız %37 idi ve maç öncesi
        # favori, sahada açıkça ezilse bile "daha olası atan" çıkabiliyordu (Paderborn 0-4, xG 0.2–1.97 örneği).
        w = min(dk / (dk + 40), 0.70)
        rh = (1 - w) * lh90 + w * (xh / dk * 90)
        ra = (1 - w) * la90 + w * (xa / dk * 90)
        d.notlar.append(f"canlı tempo ağırlığı %{w*100:.0f}")

    # Kırmızı kart etkisi
    for _ in range(d.kirmizi_ev):
        rh *= 0.68; ra *= 1.22
    for _ in range(d.kirmizi_dep):
        ra *= 0.68; rh *= 1.22

    # Skor durumu: geride kalan baskı yapar, öndeki kapanır (özellikle 60'tan sonra)
    fark = d.skor_ev - d.skor_dep
    if fark != 0 and dk >= 55:
        geride_x, onde_x = 1.12, 0.92
        if fark > 0:
            ra *= geride_x; rh *= onde_x
        else:
            rh *= geride_x; ra *= onde_x

    return max(rh * oran, 0.0), max(ra * oran, 0.0)


# ---------------------------------------------------------------- pazarlar
def pazarlar(m: dict[tuple[int, int], float], mevcut: tuple[int, int] = (0, 0)) -> dict:
    p1 = sum(p for (h, a), p in m.items() if h > a)
    px = sum(p for (h, a), p in m.items() if h == a)
    p2 = sum(p for (h, a), p in m.items() if h < a)
    kg = sum(p for (h, a), p in m.items() if h > 0 and a > 0)
    alt_ust = {}
    for cizgi in (0.5, 1.5, 2.5, 3.5, 4.5):
        ust = sum(p for (h, a), p in m.items() if h + a > cizgi)
        alt_ust[cizgi] = {"ust": ust, "alt": 1 - ust}
    # Sonraki gol: kalan beklenen gollerden yaklaşık
    skorlar = sorted(m.items(), key=lambda kv: kv[1], reverse=True)
    return {
        "1X2": {"1": p1, "X": px, "2": p2},
        "KG": {"var": kg, "yok": 1 - kg},
        "alt_ust": alt_ust,
        "skorlar": [(f"{h}-{a}", p) for (h, a), p in skorlar[:8]],
        "gol_olmama_kalan": m.get(mevcut, 0.0),
    }


def sonraki_gol(lh_kalan: float, la_kalan: float) -> dict:
    t = lh_kalan + la_kalan
    p_yok = math.exp(-t)
    if t <= 0:
        return {"ev": 0.0, "dep": 0.0, "yok": 1.0}
    return {"ev": (1 - p_yok) * lh_kalan / t, "dep": (1 - p_yok) * la_kalan / t, "yok": p_yok}


# ---------------------------------------------------------------- gol zamanlaması
IY_AGIRLIK, IIY_AGIRLIK = 0.85, 1.15      # temel dakika ağırlıkları (ilk yarı / ikinci yarı)


def _iy_carpani() -> float:
    """İlk yarı ağırlığı düzeltmesi. Yalnız yari_sinama.py ileriye dönük sınamada iyileşmeyi KANITLADIYSA
    (veri/yari_ayar.json, "kanitlandi": true) uygulanır; yoksa 1.0 (temel model). Sınır: 0.8–1.3."""
    try:
        import json
        from pathlib import Path
        d = json.loads((Path(__file__).with_name("veri") / "yari_ayar.json").read_text(encoding="utf-8"))
        return min(max(float(d["iy_carpani"]), 0.8), 1.3) if d.get("kanitlandi") else 1.0
    except Exception:
        return 1.0


IY_CARPAN = _iy_carpani()


def _dk_agirlik(m: int) -> float:
    """İkinci yarı dakikaları daha 'yoğun'. İlk yarı ağırlığı, kanıtlanmış gerçek orana göre düzeltilebilir."""
    return IY_AGIRLIK * IY_CARPAN if m < 45 else IIY_AGIRLIK


def gol_zamanlamasi(lh_kalan: float, la_kalan: float, dakika: int) -> dict:
    """Kalan beklenen golleri dakikalara dağıtır; pencere bazında gol olasılıkları."""
    dk = max(min(dakika, 92), 0)
    dakikalar = list(range(dk, 93))
    W = sum(_dk_agirlik(m) for m in dakikalar) or 1.0

    def pencere(a: int, b: int) -> dict | None:
        ms = [m for m in dakikalar if a <= m < b]
        if not ms:
            return None
        w = sum(_dk_agirlik(m) for m in ms) / W
        lh, la = lh_kalan * w, la_kalan * w
        return {"gol": 1 - math.exp(-(lh + la)), "ev": 1 - math.exp(-lh), "dep": 1 - math.exp(-la),
                "dakika_sayisi": len(ms)}

    araliklar = [(0, 15, "0-15'"), (15, 30, "15-30'"), (30, 45, "30-45+'"),
                 (45, 60, "46-60'"), (60, 75, "60-75'"), (75, 93, "75-90+'")]
    pencereler = []
    for a, b, ad in araliklar:
        p = pencere(a, b)
        if p and p["dakika_sayisi"] >= 5:
            pencereler.append({"aralik": ad, **{k: round(v, 3) for k, v in p.items() if k != "dakika_sayisi"}})
    en_olasi = max(pencereler, key=lambda x: x["gol"]) if pencereler else None
    iy = pencere(dk, 45) if dk < 45 else None
    return {
        "ilk_yari_gol": None if iy is None else {k: round(v, 3) for k, v in iy.items() if k != "dakika_sayisi"},
        "sonraki_10": {k: round(v, 3) for k, v in (pencere(dk, dk + 10) or {"gol": 0, "ev": 0, "dep": 0}).items() if k != "dakika_sayisi"},
        "sonraki_15": {k: round(v, 3) for k, v in (pencere(dk, dk + 15) or {"gol": 0, "ev": 0, "dep": 0}).items() if k != "dakika_sayisi"},
        "pencereler": pencereler,
        "en_olasi_aralik": en_olasi["aralik"] if en_olasi else None,
        "ev_gol_atar": round(1 - math.exp(-lh_kalan), 3),
        "dep_gol_atar": round(1 - math.exp(-la_kalan), 3),
    }


# ---------------------------------------------------------------- korner
KORNER_ORT = 10.0   # maç başı ortalama toplam korner (büyük liglerde ~9.5–10.5)
KORNER_EV, KORNER_DEP = 5.4, 4.6


def _ust_olasilik(mevcut: int, cizgi: float, kalan_lam: float) -> float:
    gereken = math.floor(cizgi) + 1 - mevcut
    if gereken <= 0:
        return 1.0
    return 1 - sum(poisson_pmf(k, kalan_lam) for k in range(gereken))


def takim_korner(dakika: int, korner: int | None, onsel: float, skor_farki: int = 0) -> dict:
    """Tek takımın korner beklentisi. skor_farki: bu takım açısından (öndeyse +, gerideyse −)."""
    dk = max(min(dakika, 95), 0)
    mevcut = korner or 0
    tempo = onsel
    if dk >= 10 and korner is not None:
        w = min(dk / 90, 1.0) * 0.6
        tempo = (1 - w) * onsel + w * (mevcut / dk * 90)
    if dk >= 55 and skor_farki:
        tempo *= 1.18 if skor_farki < 0 else 0.88      # geride kalan baskı yapar, korner kazanır
    kalan = tempo * max(93 - dk, 0.5) / 90
    cizgiler = {}
    for c in (0.5, 1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 8.5):
        if c > mevcut - 0.5:      # sadece henüz geçilmemiş çizgiler
            cizgiler[str(c)] = round(_ust_olasilik(mevcut, c, kalan), 3)
    return {"mevcut": mevcut, "kalan_beklenen": round(kalan, 2), "beklenen_toplam": round(mevcut + kalan, 1),
            "ust": cizgiler, "sonraki_10dk": round(1 - math.exp(-tempo * 10 / 90), 3), "tempo90": round(tempo, 1)}


def korner_tahmini(dakika: int, korner_ev: int | None, korner_dep: int | None, skor_farki_ev: int = 0) -> dict:
    if dakika > 0 and korner_ev is None:      # canlı maçta korner verisi yoksa tahmin YAPMA (0 sanıp yanıltmasın)
        return {"veri_yok": True, "takim": None}
    sonuc = _toplam_korner(dakika, korner_ev, korner_dep)
    sonuc["takim"] = {
        "ev": takim_korner(dakika, korner_ev, KORNER_EV, skor_farki_ev),
        "dep": takim_korner(dakika, korner_dep, KORNER_DEP, -skor_farki_ev),
    }
    return sonuc


def _toplam_korner(dakika: int, korner_ev: int | None, korner_dep: int | None) -> dict:
    """Toplam korner için basit model: lig ortalaması + canlı tempo, kalan kısım Poisson."""
    dk = max(min(dakika, 95), 0)
    mevcut = (korner_ev or 0) + (korner_dep or 0)
    tempo = KORNER_ORT
    if dk >= 10 and korner_ev is not None:
        w = min(dk / 90, 1.0) * 0.6
        tempo = (1 - w) * KORNER_ORT + w * (mevcut / dk * 90)
    kalan_lam = tempo * max(93 - dk, 0.5) / 90
    cizgiler = {}
    for c in (7.5, 8.5, 9.5, 10.5, 11.5, 12.5):
        gereken = math.floor(c) + 1 - mevcut          # üst için daha kaç korner lazım
        if gereken <= 0:
            cizgiler[str(c)] = 1.0
        else:
            cizgiler[str(c)] = 1 - sum(poisson_pmf(k, kalan_lam) for k in range(gereken))
    pay_ev = None
    if korner_ev is not None and mevcut:
        pay_ev = korner_ev / mevcut
    return {"mevcut": mevcut, "ev": korner_ev, "dep": korner_dep,
            "beklenen_toplam": round(mevcut + kalan_lam, 1), "ust": cizgiler, "ev_payi": pay_ev}


# ---------------------------------------------------------------- değer tespiti
def marjsiz_olasilik(oranlar: dict[str, float]) -> dict[str, float]:
    """Bir pazardaki oranlardan bahis şirketi marjını çıkarılmış olasılıklar."""
    ham = {k: 1 / v for k, v in oranlar.items() if v and v > 1}
    s = sum(ham.values())
    return {k: v / s for k, v in ham.items()} if s else {}


def deger_analizi(model_p: float, oran: float, kasa_orani_ust: float = 0.02) -> dict:
    """Beklenen değer ve çeyrek-Kelly önerisi (kasanın en fazla %2'si)."""
    ev = model_p * oran - 1
    b = oran - 1
    kelly = (model_p * b - (1 - model_p)) / b if b > 0 else 0.0
    stake = max(0.0, min(kelly * 0.25, kasa_orani_ust))
    return {"beklenen_deger": ev, "kelly_ceyrek": stake}


# ---------------------------------------------------------------- kartlar
def _kart_agirlik(m: int) -> float:
    """Kartların ~%60'ı ikinci yarıda çıkar."""
    return 0.75 if m < 45 else 1.25


def _kart_kalan_pay(dk: int) -> float:
    toplam = sum(_kart_agirlik(m) for m in range(0, 93))
    return sum(_kart_agirlik(m) for m in range(dk, 93)) / toplam


def kart_tahmini(dakika: int, sari_ev: int | None, sari_dep: int | None, kir_ev: int, kir_dep: int,
                 onsel_ev: float, onsel_dep: float, hakem_carpani: float, kirmizi_onsel: float,
                 skor_farki_ev: int = 0, canli: bool = False) -> dict:
    """Takım başına sarı kart beklentisi (Poisson) + kırmızı kart olasılığı.
    onsel_*: takımın maç başı sarı kart ortalaması (lig ortalamasına büzülmüş)."""
    dk = max(min(dakika, 95), 0)
    pay = _kart_kalan_pay(dk)

    def takim(mevcut, onsel, fark):
        tempo = onsel * hakem_carpani
        if canli and dk >= 15 and mevcut is not None:
            beklenen_simdiye = onsel * hakem_carpani * (1 - pay)
            if beklenen_simdiye > 0:
                w = min(dk / 90, 1.0) * 0.5
                tempo = tempo * ((1 - w) + w * (mevcut / beklenen_simdiye))
        if dk >= 55 and fark:
            tempo *= 1.15 if fark < 0 else 0.95       # geride kalan daha sert oynar
        kalan = tempo * pay
        m = mevcut or 0
        cizg = {}
        for c in (0.5, 1.5, 2.5, 3.5, 4.5):
            if c > m - 0.5:
                cizg[str(c)] = round(_ust_olasilik(m, c, kalan), 3)
        return {"mevcut": m, "kalan_beklenen": round(kalan, 2), "beklenen_toplam": round(m + kalan, 1),
                "ust": cizg, "sonraki_10dk": round(1 - math.exp(-tempo * 10 / 90 * (1.25 if dk >= 45 else 0.75)), 3)}

    ev = takim(sari_ev, onsel_ev, skor_farki_ev)
    dep = takim(sari_dep, onsel_dep, -skor_farki_ev)
    mevcut = ev["mevcut"] + dep["mevcut"] + kir_ev + kir_dep
    kalan = ev["kalan_beklenen"] + dep["kalan_beklenen"]
    toplam_ust = {}
    for c in (1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5):
        if c > mevcut - 0.5:
            toplam_ust[str(c)] = round(_ust_olasilik(mevcut, c, kalan), 3)
    kirmizi_kalan = kirmizi_onsel * min(hakem_carpani, 1.6) * pay
    return {
        "mevcut_toplam": mevcut, "beklenen_toplam": round(mevcut + kalan, 1), "toplam_ust": toplam_ust,
        "takim": {"ev": ev, "dep": dep},
        "kirmizi": {"ev": kir_ev, "dep": kir_dep, "kalan_olasilik": round(1 - math.exp(-kirmizi_kalan), 3)},
        "hakem_carpani": round(hakem_carpani, 2),
    }
