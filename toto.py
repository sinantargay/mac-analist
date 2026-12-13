"""Spor Toto kolon optimizasyon motoru.

Her maç için 1/0/2 olasılıkları verildiğinde, bütçeye (en fazla kolon sayısına)
göre hangi maçın TEK, ÇİFT ya da ÜÇLÜ oynanacağını kesin en iyi şekilde seçer.
Yalnızca Python standart kütüphanesi kullanılır.
"""

import heapq
import itertools
import math

SONUCLAR = ("1", "0", "2")
TUR_ADI = {1: "tek", 2: "çift", 3: "üçlü"}
EPS = 1e-12


# ---------------------------------------------------------------------------
# Yardımcılar
# ---------------------------------------------------------------------------

def _normalize(p):
    """Olasılıkları toplam 1 olacak şekilde normalize eder."""
    degerler = {s: max(0.0, float(p.get(s, 0.0))) for s in SONUCLAR}
    toplam = sum(degerler.values())
    if toplam <= 0:
        raise ValueError("Maç olasılıklarının toplamı sıfır olamaz.")
    return {s: v / toplam for s, v in degerler.items()}


def _hazirla(maclar):
    """Maçları normalize edip, sonuçları olasılığa göre azalan sırada döndürür."""
    hazir = []
    for m in maclar:
        p = _normalize(m["p"])
        # Eşitlikte sabit sıra (1, 0, 2) korunur
        sirali = sorted(SONUCLAR, key=lambda s: (-p[s], SONUCLAR.index(s)))
        hazir.append({"id": m["id"], "ev": m.get("ev", ""), "dep": m.get("dep", ""),
                      "p": p, "sirali": sirali})
    return hazir


def _log(x):
    return math.log(x) if x > 0 else float("-inf")


def _poisson_binom(ps):
    """Bağımsız Bernoulli denemelerinde tam k başarı olasılıkları (DP)."""
    dag = [1.0]
    for p in ps:
        yeni = [0.0] * (len(dag) + 1)
        for k, v in enumerate(dag):
            yeni[k] += v * (1 - p)
            yeni[k + 1] += v * p
        dag = yeni
    return dag


def _entropi(p):
    return -sum(v * math.log2(v) for v in p.values() if v > 0)


# ---------------------------------------------------------------------------
# 1. optimize
# ---------------------------------------------------------------------------

def optimize(maclar, max_kolon: int, zorunlu: dict | None = None) -> dict:
    """Kolon sayısı ≤ max_kolon olacak şekilde P(tüm maçlar tutar)'ı en büyükleyen seçimi bulur.

    Yöntem: her maç için 1/2/3 sonuçlu seçenekler (en olası sonuçlar), ardından
    (çift sayısı, üçlü sayısı) durumları üzerinde log-uzayında dinamik programlama.
    Karmaşıklık O(N · A · B); A = log2(max_kolon), B = log3(max_kolon).
    """
    if max_kolon < 1:
        raise ValueError("max_kolon en az 1 olmalı.")
    zorunlu = zorunlu or {}
    hazir = _hazirla(maclar)
    idler = {m["id"] for m in hazir}
    for mid, secim in zorunlu.items():
        if mid not in idler:
            raise ValueError(f"Zorunlu seçimde bilinmeyen maç id'si: {mid}")
        if not secim or any(s not in SONUCLAR for s in secim) or len(set(secim)) != len(secim):
            raise ValueError(f"Geçersiz zorunlu seçim ({mid}): {secim}")

    # Zorunlu maçların kolon çarpanı ve kalan bütçe
    sabit_carpan = 1
    for mid, secim in zorunlu.items():
        sabit_carpan *= len(secim)
    if sabit_carpan > max_kolon:
        raise ValueError(f"Zorunlu seçimler tek başına {sabit_carpan} kolon tutuyor; "
                         f"bütçe ({max_kolon}) yetmiyor.")
    kalan = max_kolon // sabit_carpan

    # Kalan bütçeyle mümkün en fazla çift (A) ve üçlü (B) sayısı
    serbest = [i for i, m in enumerate(hazir) if m["id"] not in zorunlu]
    A = 0
    while 2 ** (A + 1) <= kalan:
        A += 1
    B = 0
    while 3 ** (B + 1) <= kalan:
        B += 1
    A = min(A, len(serbest))
    B = min(B, len(serbest))

    NEG = float("-inf")
    # dp[a][b] = ilk i serbest maçta a çift, b üçlü ile en iyi log-kapsama
    dp = [[NEG] * (B + 1) for _ in range(A + 1)]
    dp[0][0] = 0.0
    geri = []  # her adım için seçim tablosu (geri izleme)
    for i in serbest:
        m = hazir[i]
        s = m["sirali"]
        l1 = _log(m["p"][s[0]])
        l2 = _log(m["p"][s[0]] + m["p"][s[1]])
        l3 = 0.0  # üçlü her zaman tutar
        yeni = [[NEG] * (B + 1) for _ in range(A + 1)]
        secim = [[0] * (B + 1) for _ in range(A + 1)]
        for a in range(A + 1):
            for b in range(B + 1):
                aday = [(dp[a][b] + l1, 1)]
                if a > 0:
                    aday.append((dp[a - 1][b] + l2, 2))
                if b > 0:
                    aday.append((dp[a][b - 1] + l3, 3))
                # En iyi değer; eşitlikte daha az sonuç (daha ucuz) tercih edilir
                en_iyi = max(aday, key=lambda t: (t[0], -t[1]))
                yeni[a][b], secim[a][b] = en_iyi
        dp = yeni
        geri.append(secim)

    # Bütçeye uyan en iyi (a, b): önce olasılık, eşitlikte daha az kolon
    # (0, 0) her zaman uygundur (tüm serbest maçlar tek)
    en_iyi_ab, en_iyi_deger = (0, 0), dp[0][0]
    for a in range(A + 1):
        for b in range(B + 1):
            maliyet = 2 ** a * 3 ** b
            if maliyet > kalan or dp[a][b] == NEG:
                continue
            d = dp[a][b]
            eski = 2 ** en_iyi_ab[0] * 3 ** en_iyi_ab[1]
            if en_iyi_deger == NEG or d > en_iyi_deger + EPS or \
                    (abs(d - en_iyi_deger) <= EPS and maliyet < eski):
                en_iyi_ab, en_iyi_deger = (a, b), d

    # Geri izleme
    adet = {}
    a, b = en_iyi_ab
    for j in range(len(serbest) - 1, -1, -1):
        c = geri[j][a][b]
        adet[hazir[serbest[j]]["id"]] = c
        if c == 2:
            a -= 1
        elif c == 3:
            b -= 1

    secimler = []
    for m in hazir:
        if m["id"] in zorunlu:
            sonuclar = list(zorunlu[m["id"]])
        else:
            sonuclar = m["sirali"][:adet[m["id"]]]
        kapsama = sum(m["p"][s] for s in sonuclar)
        secimler.append({"id": m["id"], "ev": m["ev"], "dep": m["dep"],
                         "sonuclar": sonuclar, "tur": TUR_ADI[len(sonuclar)],
                         "kapsama": kapsama})
    return _ozet(secimler)


def _ozet(secimler):
    """Seçimlerden kolon sayısı, tam isabet olasılığı ve doğru sayısı dağılımını üretir."""
    kapsamalar = [s["kapsama"] for s in secimler]
    n = len(kapsamalar)
    dag = _poisson_binom(kapsamalar)
    dagilim = {k: dag[k] for k in range(n + 1)}
    p_en_az = {}
    birikim = 0.0
    for k in range(n, -1, -1):
        birikim += dag[k]
        p_en_az[k] = min(1.0, birikim)
    p_en_az = dict(sorted(p_en_az.items()))
    return {
        "secimler": secimler,
        "kolon": math.prod(len(s["sonuclar"]) for s in secimler),
        "p_tam": math.prod(kapsamalar),
        "dagilim": dagilim,
        "p_en_az": p_en_az,
        "beklenen_dogru": sum(kapsamalar),
    }


# ---------------------------------------------------------------------------
# 2. butce_tablosu
# ---------------------------------------------------------------------------

def butce_tablosu(maclar, kolon_secenekleri=(1, 2, 4, 8, 16, 32, 64, 128, 256, 512,
                                              1024, 2048, 4096)) -> list[dict]:
    """Her bütçe için optimize sonucunun özetini verir (bütçe–olasılık ilişkisi)."""
    n = len(maclar)
    tablo = []
    for butce in kolon_secenekleri:
        s = optimize(maclar, butce)
        turler = [x["tur"] for x in s["secimler"]]
        tablo.append({
            "butce": butce,
            "kolon": s["kolon"],
            "p_tam": s["p_tam"],
            "p_en_az_n_1": s["p_en_az"][max(0, n - 1)],
            "p_en_az_n_2": s["p_en_az"][max(0, n - 2)],
            "cift": turler.count("çift"),
            "uclu": turler.count("üçlü"),
            "beklenen_dogru": s["beklenen_dogru"],
        })
    return tablo


# ---------------------------------------------------------------------------
# 3. en_olasi_senaryolar
# ---------------------------------------------------------------------------

def en_olasi_senaryolar(maclar, k=20) -> list[dict]:
    """Tüm maçların birlikte en olası k sonuç dizisini en iyi-önce (heap) aramayla bulur.

    Her maçta sonuçlar olasılığa göre azalan sıralanır; bir durum, her maçta
    kaçıncı sonucun seçildiğini tutan indeks vektörüdür. Tekrarsız üretim için
    yalnızca son artırılan konumdan itibaren artırma yapılır (kanonik yol).
    """
    hazir = _hazirla(maclar)
    n = len(hazir)
    if n == 0 or k <= 0:
        return []
    olas = [[m["p"][s] for s in m["sirali"]] for m in hazir]

    baslangic = (0,) * n
    p0 = math.prod(o[0] for o in olas)
    heap = [(-p0, baslangic, 0)]
    sonuc = []
    while heap and len(sonuc) < k:
        negp, vek, son = heapq.heappop(heap)
        dizi = [hazir[i]["sirali"][vek[i]] for i in range(n)]
        sonuc.append({"sira": len(sonuc) + 1, "dizi": " ".join(dizi),
                      "sonuclar": dict(zip((m["id"] for m in hazir), dizi)),
                      "olasilik": -negp})
        for j in range(son, n):
            if vek[j] < 2:
                onceki = olas[j][vek[j]]
                sonraki = olas[j][vek[j] + 1]
                if onceki > 0:
                    yp = -negp / onceki * sonraki
                else:  # sıfıra bölmeyi önlemek için doğrudan hesapla
                    yp = math.prod(olas[i][(vek[i] + 1) if i == j else vek[i]] for i in range(n))
                yeni = vek[:j] + (vek[j] + 1,) + vek[j + 1:]
                heapq.heappush(heap, (-yp, yeni, j))
    return sonuc


# ---------------------------------------------------------------------------
# 4. banko_ve_riskli
# ---------------------------------------------------------------------------

def banko_ve_riskli(maclar, banko_esik=0.60, riskli_esik=0.45) -> dict:
    """Banko adaylarını (en olası ≥ 0.60), riskli/üçlü adaylarını (en olası < 0.45)
    ve entropiye göre (en belirsizden en kesine) sıralamayı döndürür."""
    hazir = _hazirla(maclar)
    kayitlar = []
    for m in hazir:
        en = m["sirali"][0]
        kayitlar.append({"id": m["id"], "ev": m["ev"], "dep": m["dep"],
                         "en_olasi": en, "p_en_olasi": m["p"][en],
                         "entropi": _entropi(m["p"])})
    banko = sorted([r for r in kayitlar if r["p_en_olasi"] >= banko_esik],
                   key=lambda r: -r["p_en_olasi"])
    riskli = sorted([r for r in kayitlar if r["p_en_olasi"] < riskli_esik],
                    key=lambda r: r["p_en_olasi"])
    return {"banko": banko, "riskli": riskli,
            "entropi_sirasi": sorted(kayitlar, key=lambda r: -r["entropi"])}


# ---------------------------------------------------------------------------
# 5. kolon_listesi
# ---------------------------------------------------------------------------

def kolon_sayisi(secimler) -> int:
    """Seçimlerin toplam kolon sayısı."""
    return math.prod(len(s["sonuclar"]) for s in secimler)


def kolon_listesi(secimler, limit=5000) -> list[str]:
    """Seçimlerden kolonları üretir ("1 0 2 ..."). En fazla `limit` kolon döner;
    toplam sayı için kolon_sayisi(secimler) kullanılabilir."""
    if isinstance(secimler, dict):  # optimize çıktısı doğrudan verilirse
        secimler = secimler["secimler"]
    uretec = itertools.product(*(s["sonuclar"] for s in secimler))
    return [" ".join(k) for k in itertools.islice(uretec, limit)]


# ---------------------------------------------------------------------------
# 6. degerlendir
# ---------------------------------------------------------------------------

def degerlendir(secimler, gercek: dict) -> dict:
    """Hafta sonu değerlendirmesi: tutan maçlar, en iyi kolonun doğru sayısı, yatan maçlar.

    Gerçek sonucu verilmeyen (ertelenen/iptal) maçlar 'sonucsuz' listesine alınır.
    """
    if isinstance(secimler, dict):
        secimler = secimler["secimler"]
    tutan, yatan, sonucsuz, en_iyi_kolon = [], [], [], []
    for s in secimler:
        g = gercek.get(s["id"])
        if g is None:
            sonucsuz.append(s["id"])
            en_iyi_kolon.append(s["sonuclar"][0])
        elif g in s["sonuclar"]:
            tutan.append(s["id"])
            en_iyi_kolon.append(g)
        else:
            yatan.append({"id": s["id"], "ev": s["ev"], "dep": s["dep"],
                          "oynanan": s["sonuclar"], "gercek": g})
            en_iyi_kolon.append(s["sonuclar"][0])
    return {
        "tutan_mac": len(tutan),
        "toplam_mac": len(secimler),
        "en_iyi_kolon_dogru": len(tutan),
        "en_iyi_kolon": " ".join(en_iyi_kolon),
        "yatan_maclar": yatan,
        "sonucsuz": sonucsuz,
        "mesaj": f"{len(secimler)} maçın {len(tutan)} tanesi tuttu; "
                 f"en iyi kolonunuz {len(tutan)} doğru.",
    }
