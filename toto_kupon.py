"""Spor Toto parçalı kupon motoru.

Eski yöntem bütün parayı tek bir sisteme koyup 15 maçın 15'ini tutturma ihtimalini büyütüyordu. İkramiye ise
12 doğrudan başlar. Burada aynı bütçe birkaç küçük kupona bölünür; her kupon ötekilerin kaçırdığı senaryoları
kapsar ve "en az bir kupon 12+ doğru" ihtimali doğrudan büyütülür.

Hesap: maçların olasılığından N rastgele hafta üretilir. Her maç/sonuç için "bu sonuç hangi haftalarda geldi"
bilgisi N bitlik bir tam sayıda tutulur; bir kuponun hangi haftalarda ≥12 yaptığı bit işlemleriyle bulunur.
Raporlanan olasılık, kuponu seçerken KULLANILMAYAN ayrı haftalarla ölçülür (iyimserlik olmasın diye).
Yalnız standart kütüphane.
"""
from __future__ import annotations

import math
import random
import threading

SONUC = "102"


def orneklem(olasiliklar: list[dict], n: int, tohum: int) -> list[dict]:
    """Her maç için {sonuç: N bitlik maske}. Aynı tohum her zaman aynı haftaları üretir."""
    r = random.Random(tohum)
    out = []
    for p in olasiliklar:
        t = sum(max(0.0, p[k]) for k in SONUC)
        if t <= 0:
            raise ValueError("Maç olasılıklarının toplamı sıfır olamaz.")
        a, b = p["1"] / t, (p["1"] + p["0"]) / t
        bitler = {k: bytearray(n) for k in SONUC}
        for i in range(n):
            x = r.random()
            bitler["1" if x < a else "0" if x < b else "2"][i] = 1
        out.append({k: int(bytes(48 + v for v in bitler[k]), 2) for k in SONUC})
    return out


def yatan_en_fazla(maskeler, tam: int, izin: int) -> int:
    """Yatan maç sayısı ≤ izin olan haftaların maskesi. maskeler: her maçta 'tuttu' maskesi."""
    # k[j] = şimdiye kadar tam j maçı yatan haftalar
    k = [tam] + [0] * izin
    for m in maskeler:
        y = tam & ~m
        for j in range(izin, 0, -1):
            k[j] = (k[j] & m) | (k[j - 1] & y)
        k[0] &= m
    s = 0
    for x in k:
        s |= x
    return s


def _basari(maskeler, tam: int, hedef: list[int]) -> int:
    """hedef[j]: tam j maç yatarsa başarı sayılan haftalar. Kuponun başarılı olduğu haftaların maskesi."""
    izin = len(hedef) - 1
    k = [tam] + [0] * izin
    for m in maskeler:
        y = tam & ~m
        for j in range(izin, 0, -1):
            k[j] = (k[j] & m) | (k[j - 1] & y)
        k[0] &= m
    s = 0
    for x, h in zip(k, hedef):
        s |= x & h
    return s


# ---------------------------------------------------------------- ikramiye modeli
# 2026/27 sezonunun ilk 23 haftasındaki gerçek ödemelerle uyduruldu (12 bilen 23 TL ile 7.532 TL arasında değişti).
# Kademe payları: 15 → %45, 14 → %18, 13 → %17, 12 → %20 (22. haftanın ödemeleriyle birebir doğrulandı).
PAY = {0: 0.45, 1: 0.18, 2: 0.17, 3: 0.20}
ODEME_ORANI = 0.50                 # satışın ikramiyeye ayrılan kısmı (yaklaşık; ödemelerden %50-55 çıktı)
HALK_US, HALK_BER = 1.6, 1.2       # halk favoriye olasılığından fazla yığılıyor
HAVUZ = 110e6                      # tipik haftalık havuz: tek kazananlı kademede üst sınır
VERGI_SINIR, VERGI = 66935.0, 0.20


def halk_payi(p: dict) -> dict:
    """Oynanan kolonların 1/0/2 dağılımı tahmini (gerçek oynanma yüzdesi değildir)."""
    z = {k: max(p[k], 1e-6) ** HALK_US * (HALK_BER if k == "0" else 1.0) for k in SONUC}
    t = sum(z.values())
    return {k: v / t for k, v in z.items()}


def ikramiyeler(halk: list[dict], sonuc, fiyat: float = 10.0) -> list[float]:
    """Verilen sonuç dizisinde kolon başına tahmini net ikramiye: [15 bilen, 14, 13, 12]."""
    k = [1.0, 0.0, 0.0, 0.0]
    for q, s in zip(halk, sonuc):
        a = q[s]
        b = 1 - a
        k = [k[0] * a, k[1] * a + k[0] * b, k[2] * a + k[1] * b, k[3] * a + k[2] * b]
    out = []
    for j in range(4):
        t = min(fiyat * ODEME_ORANI * PAY[j] / max(k[j], 1e-15), HAVUZ * PAY[j])
        out.append(t - VERGI * max(0.0, t - VERGI_SINIR))
    return out


def kademe_sayilari(secim: list[str], sonuc) -> list[int]:
    """Kupondaki kolonlardan kaçı 15, 14, 13, 12 doğru yaptı (tam sayım)."""
    k = [1, 0, 0, 0]
    for s, g in zip(secim, sonuc):
        h = 1 if g in s else 0
        m = len(s) - h
        k = [k[0] * h, k[1] * h + k[0] * m, k[2] * h + k[1] * m, k[3] * h + k[2] * m]
    return k


def hedef_maskeleri(olasiliklar, ornek, n: int, esik: float, fiyat: float = 10.0) -> list[int]:
    """Kademe j'deki TEK kolonun ikramiyesi eşiği (kuponun bedelini) karşılıyorsa o hafta başarı sayılır."""
    halk = [halk_payi(p) for p in olasiliklar]
    yazi = [{k: format(o[k], f"0{n}b") for k in SONUC} for o in ornek]
    bit = [bytearray(n) for _ in range(4)]
    for i in range(n):
        s = [next(k for k in SONUC if y[k][i] == "1") for y in yazi]
        for j, t in enumerate(ikramiyeler(halk, s, fiyat)):
            if t >= esik:
                bit[j][i] = 1
    return [int(bytes(48 + v for v in b), 2) for b in bit]


def _tuttu(ornek, secim):
    out = []
    for o, s in zip(ornek, secim):
        m = 0
        for k in s:
            m |= o[k]
        out.append(m)
    return out


def _sekiller(kolon: int, serbest: int = 15) -> list[tuple[int, int]]:
    """2^çift · 3^üçlü ≤ kolon olan, bütçeyi en iyi dolduran şekiller (en çok `serbest` maç açılabilir)."""
    s = [(a, b) for a in range(13) for b in range(9) if 2 ** a * 3 ** b <= kolon and a + b <= serbest]
    en = max(2 ** a * 3 ** b for a, b in s)
    return [(a, b) for a, b in s if 2 ** a * 3 ** b >= 0.85 * en]


def _komsular(secim, serbest):
    """Kolon sayısını değiştirmeyen küçük değişiklikler."""
    for i in serbest:
        s = secim[i]
        if len(s) == 1:
            for k in SONUC:
                if k != s:
                    yield {i: k}
        elif len(s) == 2:
            for c in ("10", "12", "02"):
                if c != s:
                    yield {i: c}
    for x, i in enumerate(serbest):
        for j in serbest[x + 1:]:
            a, b = secim[i], secim[j]
            if len(a) == len(b):
                continue
            # i ve j maçlarının genişliği yer değiştirir
            for yi in _genislik(len(b)):
                for yj in _genislik(len(a)):
                    yield {i: yi, j: yj}


def _genislik(n):
    return {1: ("1", "0", "2"), 2: ("10", "12", "02"), 3: ("102",)}[n]


def _iyilestir(ornek, tam, acik, secim, serbest, hedef, sinir=12):
    """Yerel arama: henüz kapsanmayan (açık) haftalardan en çoğunu kapsayan kupon."""
    n = len(ornek)
    birlesik = [{s: _tuttu([o], [s])[0] for s in ("1", "0", "2", "10", "12", "02", "102")} for o in ornek]
    tut = [birlesik[i][secim[i]] for i in range(n)]
    puan = (_basari(tut, tam, hedef) & acik).bit_count()
    for _ in range(sinir):
        en, en_d = puan, None
        for d in _komsular(secim, serbest):
            t = list(tut)
            for i, s in d.items():
                t[i] = birlesik[i][s]
            v = (_basari(t, tam, hedef) & acik).bit_count()
            if v > en:
                en, en_d = v, d
        if en_d is None:
            break
        for i, s in en_d.items():
            secim[i], tut[i] = s, birlesik[i][s]
        puan = en
    return secim, puan


def _baslangic(ps, a, b, zorunlu):
    n = len(ps)
    sirali = [sorted(SONUC, key=lambda k: -p[k]) for p in ps]
    serbest = [i for i in range(n) if i not in zorunlu]
    zor = sorted(serbest, key=lambda i: ps[i][sirali[i][0]])
    secim = ["".join(k for k in SONUC if k == sirali[i][0]) for i in range(n)]
    for i, s in zorunlu.items():
        secim[i] = "".join(k for k in SONUC if k in s)
    for i in zor[:b]:
        secim[i] = "102"
    for i in zor[b:b + a]:
        secim[i] = "".join(k for k in SONUC if k in sirali[i][:2])
    return secim, serbest


def olc(kuponlar: list[list[str]], olasiliklar: list[dict], n: int = 40000, tohum: int = 9173) -> dict:
    """Kuponların en iyisinin kaç doğru yaptığının dağılımı: {15: p, 14: p, ...} (en az k doğru)."""
    ornek, tam, m = orneklem(olasiliklar, n, tohum), (1 << n) - 1, len(olasiliklar)
    out = {}
    tut = [_tuttu(ornek, s) for s in kuponlar]
    for izin in range(0, 4):
        if izin > m:
            break
        top = 0
        for t in tut:
            top |= yatan_en_fazla(t, tam, izin)
        out[m - izin] = top.bit_count() / n
    return out


def kolon(secim: list[str]) -> int:
    return math.prod(len(s) for s in secim)


def uret(olasiliklar: list[dict], max_kolon: int, parca: int, zorunlu: dict[int, str] | None = None,
         n: int = 6000, tohum: int = 41, izin: int = 3, esik: float | None = None,
         fiyat: float = 10.0) -> list[list[str]]:
    """Bütçeyi `parca` küçük kupona böler. zorunlu: {maç sırası (0'dan): "1" / "10" ...} bütün kuponlarda sabit."""
    if max_kolon < 1 or parca < 1:
        raise ValueError("Kolon ve kupon sayısı en az 1 olmalı.")
    zorunlu = zorunlu or {}
    sabit = math.prod(len(s) for s in zorunlu.values()) if zorunlu else 1
    if sabit > max_kolon:
        raise ValueError(f"Sabitlenen seçimler tek başına {sabit} kolon tutuyor; bütçe yetmiyor.")
    parca = min(parca, max_kolon // sabit)
    ornek, tam = orneklem(olasiliklar, n, tohum), (1 << n) - 1
    serbest_n = len(olasiliklar) - len(zorunlu)
    if esik is None:                                     # yalnız doğru sayısı önemli
        hedef = [tam] * (min(izin, len(olasiliklar)) + 1)
    else:                                                # ikramiyesi eşiği karşılayan haftalar önemli
        hedef = hedef_maskeleri(olasiliklar, ornek, n, esik, fiyat)
    kuponlar, kalan_kolon = [], max_kolon

    def en_iyi(acik, butce):
        en = None
        for a, b in _sekiller(max(1, butce // sabit), serbest_n):
            s, serbest = _baslangic(olasiliklar, a, b, zorunlu)
            s, v = _iyilestir(ornek, tam, acik, s, serbest, hedef)
            if en is None or v > en[1]:
                en = (s, v)
        return en[0] if en else None

    for i in range(parca):
        acik = tam
        for k in kuponlar:
            acik &= ~_basari(_tuttu(ornek, k), tam, hedef)
        s = en_iyi(acik, kalan_kolon // (parca - i))
        if s is None:                                    # serbest maç kalmadı: tek kupon yeter
            s = _baslangic(olasiliklar, 0, 0, zorunlu)[0]
        if s in kuponlar:
            break
        kuponlar.append(s)
        kalan_kolon -= kolon(s)
    # ikinci tur: her kupon, ötekiler sabitken yeniden iyileştirilir
    serbest = [i for i in range(len(olasiliklar)) if i not in zorunlu]
    for i in range(len(kuponlar)):
        acik = tam
        for j, k in enumerate(kuponlar):
            if j != i:
                acik &= ~_basari(_tuttu(ornek, k), tam, hedef)
        yeni, _ = _iyilestir(ornek, tam, acik, list(kuponlar[i]), serbest, hedef)
        if yeni not in kuponlar:
            kuponlar[i] = yeni
    return kuponlar


def ikramiye_olc(paketler: dict, olasiliklar: list[dict], fiyat: float = 10.0, n: int = 3000, tohum: int = 5077) -> dict:
    """Her paket (kupon listesi) için: 12+ ihtimali ve kuponun bedelini çıkarma ihtimali. Aynı haftalar kullanılır."""
    r = random.Random(tohum)
    halk = [halk_payi(p) for p in olasiliklar]
    agir = [[p["1"], p["0"], p["2"]] for p in olasiliklar]
    bedel = {ad: sum(kolon(k) for k in ks) * fiyat for ad, ks in paketler.items()}
    say = {ad: [0, 0] for ad in paketler}
    for _ in range(n):
        s = [r.choices(SONUC, a)[0] for a in agir]
        ik = ikramiyeler(halk, s, fiyat)
        for ad, ks in paketler.items():
            t = [0, 0, 0, 0]
            for k in ks:
                t = [x + y for x, y in zip(t, kademe_sayilari(k, s))]
            if any(t):
                say[ad][0] += 1
                say[ad][1] += sum(x * y for x, y in zip(t, ik)) >= bedel[ad]
    return {ad: {"bedel": bedel[ad], "p_12": v[0] / n, "p_bedel": v[1] / n} for ad, v in say.items()}


_ONBELLEK: dict = {}
_HESAP_KILIDI = threading.Lock()                          # aynı anda açılan sayfalar aynı hesabı tekrarlamasın


def olc_onbellekli(kuponlar: list[list[str]], olasiliklar: list[dict]) -> dict:
    a = ("olc", tuple(map(tuple, kuponlar)), tuple(tuple(round(p[k], 4) for k in SONUC) for p in olasiliklar))
    with _HESAP_KILIDI:
        if a not in _ONBELLEK:
            _ONBELLEK[a] = olc(kuponlar, olasiliklar)
        return _ONBELLEK[a]


def paketler(*a, **k) -> dict:
    with _HESAP_KILIDI:
        return _paketler(*a, **k)


def _paketler(olasiliklar: list[dict], max_kolon: int, fiyat: float, tek: list[str], zorunlu: dict[int, str] | None = None) -> dict:
    """Ekrandaki üç seçenek: tek sistem, 4 parçalı kupon ve isteğe bağlı küçük sürpriz kuponu."""
    anahtar = (tuple(tuple(round(p[k], 4) for k in SONUC) for p in olasiliklar), max_kolon, fiyat, tuple(tek),
               tuple(sorted((zorunlu or {}).items())))
    if anahtar in _ONBELLEK:
        return _ONBELLEK[anahtar]
    kup = {"tek": [tek]}
    if max_kolon >= 8:
        # tek sistemle AYNI kolon sayısı: karşılaştırma eşit parayla yapılır
        kup["parcali"] = uret(olasiliklar, kolon(tek), 4, zorunlu)
    sk = max(1, max_kolon // 4)                           # sürpriz kuponu ana bütçenin dörtte biriyle sınırlı
    try:
        kup["surpriz"] = uret(olasiliklar, sk, 1, zorunlu, esik=max(1000.0, sk * fiyat), fiyat=fiyat)
    except ValueError:                                    # sabitlenen seçimler küçük bütçeye sığmıyor
        pass
    olcum = ikramiye_olc(kup, olasiliklar, fiyat)
    favori = [max(SONUC, key=lambda k: p[k]) for p in olasiliklar]
    out = {}
    for ad, ks in kup.items():
        d = olc(ks, olasiliklar)
        out[ad] = {"kuponlar": ks, "kolon": sum(kolon(k) for k in ks), "tutar": olcum[ad]["bedel"],
                   "p_en_az": {str(k): round(v, 5) for k, v in d.items()}, "p_bedel": round(olcum[ad]["p_bedel"], 4),
                   "favoriye_karsi": sorted({i + 1 for k in ks for i, s in enumerate(k) if favori[i] not in s})}
    en = str(max(1, len(olasiliklar) - 3))
    oneri = "parcali" if "parcali" in out and out["parcali"]["p_en_az"][en] > out["tek"]["p_en_az"][en] else "tek"
    for ad in out:
        out[ad]["onerilen"] = ad == oneri
    if len(_ONBELLEK) > 40:
        _ONBELLEK.clear()
    _ONBELLEK[anahtar] = out
    return out


def en_iyi_kupon(kuponlar: list[list[str]], gercek: dict[int, str]) -> tuple[int, int]:
    """Bilinen sonuçlara göre en çok tutan kuponun (sırası, doğru sayısı). gercek: {maç sırası (1'den): sonuç}"""
    t = [sum(gercek.get(i + 1) in s for i, s in enumerate(k) if gercek.get(i + 1)) for k in kuponlar]
    i = max(range(len(t)), key=lambda j: t[j])
    return i, t[i]
