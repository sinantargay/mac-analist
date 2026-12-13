"""Taraf/sonuç etiketleri için ortak kural.

İki (veya daha çok) olasılıktan birini "daha olası" diye adlandırmadan önce farkın anlamlı olup
olmadığına bakılır. Eşitlikte ya da çok yakın değerlerde hiçbir taraf (özellikle ev sahibi)
kendiliğinden seçilmez; iki pay birlikte gösterilir. Bütün modüller bu fonksiyonları kullanır.
"""

YAKIN_PAY = 0.10      # iki tarafın payı arasındaki fark bundan küçükse "yakın"
YAKIN_SONUC = 0.03    # 1/X/2 gibi seçeneklerde ilk iki arasındaki fark bundan küçükse "yakın"


def _yuzde(x: float) -> str:
    return f"%{round(x * 100)}"


def taraf_payi(pe: float, pd: float) -> tuple[float, float]:
    top = (pe or 0) + (pd or 0)
    if top <= 0:
        return 0.5, 0.5
    return pe / top, pd / top


def onde_olan(ev: str, dep: str, pe: float, pd: float, esik: float = YAKIN_PAY):
    """(ad, pay) döner; fark eşikten küçükse ad None olur."""
    a, b = taraf_payi(pe, pd)
    if abs(a - b) < esik:
        return None, max(a, b)
    return (ev, a) if a > b else (dep, b)


def atarsa_metni(ev: str, dep: str, pe: float, pd: float, esik: float = YAKIN_PAY) -> str:
    a, b = taraf_payi(pe, pd)
    ad, pay = onde_olan(ev, dep, pe, pd, esik)
    if ad is None:
        return f"Atarsa: iki taraf yakın ({ev} {_yuzde(a)} · {dep} {_yuzde(b)})"
    return f"Atarsa daha olası: {ad} ({_yuzde(pay)})"


def en_olasi(secenekler: dict, adlar: dict, esik: float = YAKIN_SONUC) -> str:
    """{'1':p,'X':p,'2':p} gibi bir sözlükte en olası seçeneği dürüstçe adlandırır."""
    sira = sorted(secenekler.items(), key=lambda kv: -kv[1])
    (k1, p1), (k2, p2) = sira[0], sira[1]
    if p1 - p2 < esik:
        return f"{adlar.get(k1, k1)} ile {adlar.get(k2, k2)} neredeyse eşit ({_yuzde(p1)} – {_yuzde(p2)})"
    return f"{adlar.get(k1, k1)} ({_yuzde(p1)})"
