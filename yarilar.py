"""
Yarı pazarları: ilk yarı (İY) ve ikinci yarı (2Y) bahislerinin olasılıkları,
bahis şirketi (API-Football) oran adlarının tanınması ve maç sonunda sonuçlandırma.

Model varsayımı: İY golleri ile 2Y golleri birbirinden bağımsız Poisson süreçleri;
kalan beklenen gol, model._dk_agirlik dakika ağırlığına göre iki yarıya bölünür.
Yalnızca standart kütüphane + model.py kullanılır.
"""
from __future__ import annotations

import re

import model as M

# ---------------------------------------------------------------- sabitler
ONCE_DURUMLAR = {"NS", "TBD"}
BITMIS_DURUMLAR = {"FT", "AET", "PEN"}
UZATMA_DURUMLAR = {"ET", "BT", "P"}          # normal süre bitti, uzatma/penaltı sürüyor
IY_SONU = 45                                 # ilk yarı dakikaları: 0..44
MAC_SONU = 93                                # ikinci yarı dakikaları: 45..92 (uzatmalar dahil)
CIZGILER = (0.5, 1.5, 2.5)
ISARETLER = ("1", "X", "2")

PAZARLAR = ("İY 1X2", "İY Alt/Üst", "İY KG", "2Y 1X2", "2Y Alt/Üst", "2Y KG",
            "İY/MS", "Golcü Yarı", "İki Yarıda Gol")


def _w_toplam(a: int, b: int) -> float:
    """[a, b) dakikalarının toplam gol yoğunluğu ağırlığı."""
    return sum(M._dk_agirlik(t) for t in range(max(a, 0), max(b, 0)))


def _isaret(h: int, a: int) -> str:
    return "1" if h > a else "X" if h == a else "2"


def _nokta(skor: tuple[int, int]) -> dict:
    """Kesinleşmiş skor: tek noktada 1.0 olasılık."""
    return {(int(skor[0]), int(skor[1])): 1.0}


# ---------------------------------------------------------------- matrisler
def yari_matrisleri(lh: float, la: float, durum: str, dakika: int | None,
                    mevcut: tuple[int, int], ht_skor: tuple[int, int] | None) -> dict | None:
    """
    lh, la: maç önünde maç boyu, canlıda KALAN süre beklenen golleri.
    Dönüş: m_iy (ilk yarı SONU skor dağılımı), m_2y (yalnız 2. yarı golleri dağılımı),
    ht_bilinen, lam {"iy": (ev, dep), "2y": (ev, dep)}. Maç bittiyse None.
    """
    durum = (durum or "NS").upper()
    mevcut = (int(mevcut[0]), int(mevcut[1])) if mevcut else (0, 0)
    lh, la = max(float(lh or 0), 0.0), max(float(la or 0), 0.0)

    if durum in BITMIS_DURUMLAR:
        return None

    if durum in ("INT", "LIVE", "SUSP"):
        # Durdurulmuş / belirsiz canlı durum: devre skoru biliniyorsa 2. yarı, değilse dakikaya göre 1. yarı say
        if ht_skor is not None:
            durum = "2H"
        elif dakika is not None and int(dakika) > IY_SONU:
            return None                       # 2. yarıdayız ama İY skoru yok: ayrıştırılamaz
        else:
            durum = "1H"

    if durum == "1H":
        # İlk yarı sürüyor: kalan beklentinin ilk yarıya düşen payı
        dk = min(max(int(dakika or 0), 0), IY_SONU)
        kalan = _w_toplam(dk, MAC_SONU) or 1.0
        pay = _w_toplam(dk, IY_SONU) / kalan
        lam_iy = (lh * pay, la * pay)
        lam_2y = (lh * (1 - pay), la * (1 - pay))
        m_iy = M.skor_matrisi(*lam_iy, dixon_coles=True, mevcut=mevcut)
        m_2y = M.skor_matrisi(*lam_2y, dixon_coles=False)
        return {"m_iy": m_iy, "m_2y": m_2y, "ht_bilinen": False, "lam": {"iy": lam_iy, "2y": lam_2y}}

    if durum == "HT":
        # Devre arası: İY skoru kesin, kalan beklentinin tamamı 2. yarıya
        ht = tuple(ht_skor) if ht_skor else mevcut
        lam_2y = (lh, la)
        return {"m_iy": _nokta(ht), "m_2y": M.skor_matrisi(lh, la, dixon_coles=False),
                "ht_bilinen": True, "lam": {"iy": (0.0, 0.0), "2y": lam_2y}}

    if durum == "2H" or durum in UZATMA_DURUMLAR:
        if ht_skor is None:
            return None                       # ilk yarı skoru bilinmeden 2Y ayrıştırılamaz
        ht = (int(ht_skor[0]), int(ht_skor[1]))
        ikinci = (max(mevcut[0] - ht[0], 0), max(mevcut[1] - ht[1], 0))   # 2. yarıda atılanlar
        if durum in UZATMA_DURUMLAR:
            # Normal süre bitti: 2Y kesin (mevcut, normal süre skoru olarak verilmeli)
            return {"m_iy": _nokta(ht), "m_2y": _nokta(ikinci), "ht_bilinen": True,
                    "lam": {"iy": (0.0, 0.0), "2y": (0.0, 0.0)}}
        lam_2y = (lh, la)
        return {"m_iy": _nokta(ht), "m_2y": M.skor_matrisi(lh, la, dixon_coles=False, mevcut=ikinci),
                "ht_bilinen": True, "lam": {"iy": (0.0, 0.0), "2y": lam_2y}}

    # Maç önü (NS/TBD ve tanınmayan durumlar)
    pay = _w_toplam(0, IY_SONU) / _w_toplam(0, MAC_SONU)
    lam_iy = (lh * pay, la * pay)
    lam_2y = (lh * (1 - pay), la * (1 - pay))
    return {"m_iy": M.skor_matrisi(*lam_iy, dixon_coles=True),
            "m_2y": M.skor_matrisi(*lam_2y, dixon_coles=False),
            "ht_bilinen": False, "lam": {"iy": lam_iy, "2y": lam_2y}}


# ---------------------------------------------------------------- olasılıklar
def _alt_ust(m: dict, secim: str, cizgi) -> float | None:
    """Alt/Üst; tam çizgide (ör. 1.0) iade olan durum dışarıda bırakılır (analyzer gibi)."""
    if cizgi is None or secim not in ("Alt", "Üst"):
        return None
    c = float(cizgi)
    ust = sum(v for (h, a), v in m.items() if h + a > c)
    tam = sum(v for (h, a), v in m.items() if h + a == c)
    if tam:
        if tam >= 1 - 1e-12:
            return None                       # kesin iade
        ust = ust / (1 - tam)
    return ust if secim == "Üst" else 1 - ust


def _kg(m: dict, secim: str) -> float | None:
    if secim not in ("Var", "Yok"):
        return None
    var = sum(v for (h, a), v in m.items() if h > 0 and a > 0)
    return var if secim == "Var" else 1 - var


def _1x2(m: dict, secim: str) -> float | None:
    if secim not in ISARETLER:
        return None
    return sum(v for (h, a), v in m.items() if _isaret(h, a) == secim)


def _ortak(m_iy: dict, m_2y: dict):
    """İY sonu skoru × 2Y golleri (bağımsız): ((i, j), (k, l), p) üreteci."""
    for (i, j), p1 in m_iy.items():
        if p1 <= 0:
            continue
        for (k, l), p2 in m_2y.items():
            p = p1 * p2
            if p > 0:
                yield (i, j), (k, l), p


def yari_olasiligi(mat: dict, o: dict) -> float | None:
    """mat: yari_matrisleri çıktısı; o: {"pazar","secim","cizgi"} → model olasılığı ya da None."""
    if not mat or not o:
        return None
    m_iy, m_2y = mat.get("m_iy"), mat.get("m_2y")
    if not m_iy or not m_2y:
        return None
    p, s, c = o.get("pazar"), o.get("secim"), o.get("cizgi")
    if p == "İY 1X2":
        return _1x2(m_iy, s)
    if p == "İY Alt/Üst":
        return _alt_ust(m_iy, s, c)
    if p == "İY KG":
        return _kg(m_iy, s)
    if p == "2Y 1X2":
        return _1x2(m_2y, s)
    if p == "2Y Alt/Üst":
        return _alt_ust(m_2y, s, c)
    if p == "2Y KG":
        return _kg(m_2y, s)
    if p == "İY/MS":
        parca = str(s or "").split("/")
        if len(parca) != 2 or parca[0] not in ISARETLER or parca[1] not in ISARETLER:
            return None
        return sum(v for (i, j), (k, l), v in _ortak(m_iy, m_2y)
                   if _isaret(i, j) == parca[0] and _isaret(i + k, j + l) == parca[1])
    if p == "Golcü Yarı":
        if s not in ("1Y", "2Y", "Eşit"):
            return None
        hedef = 0.0
        for (i, j), (k, l), v in _ortak(m_iy, m_2y):
            g1, g2 = i + j, k + l
            if (s == "1Y" and g1 > g2) or (s == "2Y" and g2 > g1) or (s == "Eşit" and g1 == g2):
                hedef += v
        return hedef
    if p == "İki Yarıda Gol":
        if s not in ("Var", "Yok"):
            return None
        iy_gol = sum(v for (h, a), v in m_iy.items() if h + a > 0)
        y2_gol = sum(v for (h, a), v in m_2y.items() if h + a > 0)
        var = iy_gol * y2_gol                 # bağımsızlık: ortak olasılık = çarpım
        return var if s == "Var" else 1 - var
    return None


def yari_tablosu(mat: dict) -> dict:
    """Tüm yarı pazarları/seçenekleri: {(pazar, secim, cizgi): olasılık}."""
    tablo: dict = {}
    if not mat:
        return tablo
    secenekler: list[tuple[str, str, float | None]] = []
    for on in ("İY", "2Y"):
        secenekler += [(f"{on} 1X2", s, None) for s in ISARETLER]
        secenekler += [(f"{on} Alt/Üst", s, c) for c in CIZGILER for s in ("Alt", "Üst")]
        secenekler += [(f"{on} KG", s, None) for s in ("Var", "Yok")]
    secenekler += [("İY/MS", f"{a}/{b}", None) for a in ISARETLER for b in ISARETLER]
    secenekler += [("Golcü Yarı", s, None) for s in ("1Y", "2Y", "Eşit")]
    secenekler += [("İki Yarıda Gol", s, None) for s in ("Var", "Yok")]
    for pazar, secim, cizgi in secenekler:
        p = yari_olasiligi(mat, {"pazar": pazar, "secim": secim, "cizgi": cizgi})
        if p is not None:
            tablo[(pazar, secim, cizgi)] = p
    return tablo


# ---------------------------------------------------------------- oran adları
# Takım bazlı / handikap / korner / kart vb. yarı pazarları: tanınmaz (None)
_HARIC = ("ranges", "yellow", "red card", "booking", "shots", "points", "interval", "extra time", "either half", "win both", "corner", "card", "booking", "handicap", "asian", "home team", "away team", "by teams",
          "team total", "team goals", "- home", "- away", "(home)", "(away)", "total home", "total away",
          "exact", "correct score", "odd/even", "double chance", "win both", "win either", "to nil",
          "clean sheet", "first goal", "last goal", "minute", "interval", "margin", "race to",
          "offside", "foul", "throw", "penalt", "scorer", "draw no bet", "european", "3way handicap",
          "both halves over", "both halves under", "result/both", "result/total", "/both teams",
          "teams to score in both halves", "teams score in both halves")

_IY_IPUCU = ("first half", "1st half", "half time", "halftime", "half-time", "(1h)", "1h ")
_2Y_IPUCU = ("second half", "2nd half", "(2h)", "2h ")


def _cizgi_ayikla(deger: str, handicap) -> tuple[str, float] | None:
    m = re.match(r"^\s*(over|under)\s*([+-]?\d+(?:\.\d+)?)?\s*$", deger, re.I)
    if not m:
        return None
    ham = m.group(2)
    if ham is None and handicap not in (None, ""):
        ham = str(handicap).strip()
    try:
        cizgi = float(ham) if ham is not None else None
    except ValueError:
        return None
    if cizgi is None or cizgi < 0 or (cizgi * 2) % 1 != 0:     # çeyrek (asya) çizgileri atla
        return None
    return ("Üst" if m.group(1).lower() == "over" else "Alt"), cizgi


def _taraf_isareti(v: str) -> str | None:
    return {"home": "1", "1": "1", "draw": "X", "x": "X", "tie": "X", "away": "2", "2": "2"}.get(v)


def oran_ayikla(bet_adi: str, deger: str, handicap=None) -> dict | None:
    """API-Football /odds ve /odds/live bahis adı + değerini yarı pazarına çevirir."""
    ad = " ".join(str(bet_adi or "").lower().split())
    v = " ".join(str(deger or "").strip().split())
    vl = v.lower()
    if not ad or not v:
        return None
    ad_b = ad + " "

    # İY/MS (HT/FT Double, Half Time/Full Time)
    if any(x in ad for x in ("ht/ft", "half time/full time", "halftime/fulltime", "half-time/full-time",
                             "half time / full time", "halftime/full time")):
        if any(x in ad for x in ("corner", "card", "handicap", "exact", "correct")):
            return None
        parca = re.split(r"\s*/\s*", vl)
        if len(parca) != 2:
            return None
        a, b = _taraf_isareti(parca[0]), _taraf_isareti(parca[1])
        return {"pazar": "İY/MS", "secim": f"{a}/{b}", "cizgi": None} if a and b else None

    # Golcü Yarı (Highest Scoring Half)
    if "highest scoring half" in ad or "half with most goals" in ad or "highest-scoring half" in ad:
        if any(x in ad for x in ("home", "away", "team", "corner", "card")):
            return None
        sec = {"1st half": "1Y", "first half": "1Y", "1st": "1Y", "2nd half": "2Y", "second half": "2Y",
               "2nd": "2Y", "draw": "Eşit", "equal": "Eşit", "tie": "Eşit", "x": "Eşit"}.get(vl)
        return {"pazar": "Golcü Yarı", "secim": sec, "cizgi": None} if sec else None

    if any(x in ad for x in _HARIC):
        return None

    # İki Yarıda Gol (To Score In Both Halves / Goals In Both Halves)
    if any(x in ad for x in ("score in both halves", "goal in both halves", "goals in both halves",
                             "scored in both halves")):
        if "team" in ad:
            return None
        sec = {"yes": "Var", "no": "Yok"}.get(vl)
        return {"pazar": "İki Yarıda Gol", "secim": sec, "cizgi": None} if sec else None

    iy = any(x in ad_b for x in _IY_IPUCU)
    y2 = any(x in ad_b for x in _2Y_IPUCU)
    if iy == y2:                               # yarı belirtilmemiş ya da ikisi birden: tanınmaz
        return None
    on = "İY" if iy else "2Y"

    # Karşılıklı gol
    if "both teams" in ad or "btts" in ad:
        sec = {"yes": "Var", "no": "Yok"}.get(vl)
        return {"pazar": f"{on} KG", "secim": sec, "cizgi": None} if sec else None

    # Alt/Üst
    if any(x in ad for x in ("over/under", "over / under", "total", "goals", "o/u")):
        au = _cizgi_ayikla(v, handicap)
        return {"pazar": f"{on} Alt/Üst", "secim": au[0], "cizgi": au[1]} if au else None

    # Sonuç (1X2)
    if any(x in ad for x in ("winner", "result", "1x2", "3way", "3-way", "full time", "to win")) or \
            ad.strip() in ("first half", "1st half", "second half", "2nd half", "half time"):
        sec = _taraf_isareti(vl)
        return {"pazar": f"{on} 1X2", "secim": sec, "cizgi": None} if sec else None
    return None


# ---------------------------------------------------------------- sonuçlandırma
def _skor(d) -> tuple[int, int] | None:
    if not isinstance(d, dict) or d.get("home") is None or d.get("away") is None:
        return None
    try:
        return int(d["home"]), int(d["away"])
    except (TypeError, ValueError):
        return None


def yari_sonuc(kural: dict, fx: dict) -> str:
    """Bahsi sonuçlandırır: "kazandi" | "kaybetti" | "iade" | "belirsiz". Uzatma/penaltı golleri sayılmaz."""
    if not kural or not fx:
        return "belirsiz"
    skor = fx.get("score") or {}
    durum = (((fx.get("fixture") or {}).get("status") or {}).get("short") or "").upper()
    if durum in ("NS", "TBD", "1H", "PST", "CANC", "ABD", "AWD", "WO", "SUSP", "INT"):
        return "belirsiz"
    ht = _skor(skor.get("halftime"))
    if ht is None:
        return "belirsiz"
    ft = _skor(skor.get("fulltime"))
    if ft is None and (not durum or durum == "FT"):
        ft = _skor(fx.get("goals"))              # fulltime yoksa (normal süreyle bitmiş maçta) goals
    if ft is not None and (ft[0] < ht[0] or ft[1] < ht[1]):
        return "belirsiz"                        # tutarsız veri

    pazar = kural.get("pazar")
    yalniz_iy = pazar in ("İY 1X2", "İY Alt/Üst", "İY KG")
    if not yalniz_iy and ft is None:
        return "belirsiz"
    # Kesin skorlarla tek noktalı matrisler kurup olasılığı 0/1 olarak hesapla
    mat = {"m_iy": _nokta(ht), "m_2y": _nokta((ft[0] - ht[0], ft[1] - ht[1])) if ft else {(0, 0): 1.0}}
    if "Alt/Üst" in (pazar or "") and kural.get("cizgi") is not None and float(kural["cizgi"]) == int(float(kural["cizgi"])):
        gol = (ht[0] + ht[1]) if pazar.startswith("İY") else ((ft[0] - ht[0]) + (ft[1] - ht[1]))
        if gol == int(float(kural["cizgi"])):
            return "iade"                        # tam çizgide (ör. 1.0) gol sayısı çizgiye eşit: bahis iade
    p = yari_olasiligi(mat, kural)
    if p is None:
        return "belirsiz"                        # tanınmayan pazar
    if p > 0.5:
        return "kazandi"
    return "kaybetti"
