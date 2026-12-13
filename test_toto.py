"""toto.py için birim testleri."""

import itertools
import math
import random
import time
import unittest

import toto


def rastgele_maclar(n, rnd):
    maclar = []
    for i in range(n):
        a, b, c = rnd.random(), rnd.random() * 0.6, rnd.random()
        maclar.append({"id": i + 1, "ev": f"Ev{i+1}", "dep": f"Dep{i+1}",
                       "p": {"1": a, "0": b, "2": c}})
    return maclar


def kaba_kuvvet(maclar, max_kolon, tum_altkumeler=False):
    """Her maç için tüm seçenekleri deneyip en iyi p_tam'ı bulur."""
    secenekler = []
    for m in maclar:
        p = toto._normalize(m["p"])
        if tum_altkumeler:
            alt = [c for r in (1, 2, 3) for c in itertools.combinations(toto.SONUCLAR, r)]
        else:
            s = sorted(toto.SONUCLAR, key=lambda x: -p[x])
            alt = [s[:1], s[:2], s[:3]]
        secenekler.append([(len(c), sum(p[x] for x in c)) for c in alt])
    en_iyi = 0.0
    for kombinasyon in itertools.product(*secenekler):
        if math.prod(c for c, _ in kombinasyon) <= max_kolon:
            en_iyi = max(en_iyi, math.prod(k for _, k in kombinasyon))
    return en_iyi


class TestToto(unittest.TestCase):

    def test_kaba_kuvvet_karsilastirma(self):
        rnd = random.Random(42)
        for _ in range(150):
            maclar = rastgele_maclar(6, rnd)
            for butce in (1, 2, 3, 4, 6, 8, 9, 12, 16, 18, 24, 27, 36, 48, 81, 100, 729):
                s = toto.optimize(maclar, butce)
                self.assertLessEqual(s["kolon"], butce)
                self.assertAlmostEqual(s["p_tam"], kaba_kuvvet(maclar, butce), places=12)

    def test_tum_altkumelerle_karsilastirma(self):
        # En olası sonuçları seçmenin gerçekten en iyi olduğunu da doğrular
        rnd = random.Random(7)
        for _ in range(30):
            maclar = rastgele_maclar(4, rnd)
            for butce in (1, 2, 3, 5, 8, 12, 27, 81):
                s = toto.optimize(maclar, butce)
                self.assertAlmostEqual(s["p_tam"], kaba_kuvvet(maclar, butce, True), places=12)

    def test_dagilim_toplami(self):
        rnd = random.Random(1)
        for n in (6, 13, 15):
            s = toto.optimize(rastgele_maclar(n, rnd), 96)
            self.assertAlmostEqual(sum(s["dagilim"].values()), 1.0, places=12)
            self.assertEqual(set(s["dagilim"]), set(range(n + 1)))
            self.assertAlmostEqual(s["p_en_az"][0], 1.0, places=12)
            self.assertAlmostEqual(s["p_en_az"][n], s["p_tam"], places=12)
            self.assertAlmostEqual(s["dagilim"][n], s["p_tam"], places=12)
            beklenen = sum(k * v for k, v in s["dagilim"].items())
            self.assertAlmostEqual(beklenen, s["beklenen_dogru"], places=9)

    def test_zorunlu(self):
        rnd = random.Random(3)
        maclar = rastgele_maclar(6, rnd)
        zorunlu = {1: ["2"], 3: ["1", "0"]}
        s = toto.optimize(maclar, 24, zorunlu)
        sec = {x["id"]: x["sonuclar"] for x in s["secimler"]}
        self.assertEqual(sec[1], ["2"])
        self.assertEqual(sec[3], ["1", "0"])
        self.assertLessEqual(s["kolon"], 24)
        # Kalan maçlar için kaba kuvvetle karşılaştır (kalan bütçe 24 // 2 = 12)
        kalan = [m for m in maclar if m["id"] not in zorunlu]
        sabit = math.prod(sum(toto._normalize(m["p"])[x] for x in zorunlu[m["id"]])
                          for m in maclar if m["id"] in zorunlu)
        self.assertAlmostEqual(s["p_tam"], sabit * kaba_kuvvet(kalan, 12), places=12)
        with self.assertRaises(ValueError):
            toto.optimize(maclar, 4, {1: ["1", "0", "2"], 2: ["1", "0"]})

    def test_hiz_n15(self):
        maclar = rastgele_maclar(15, random.Random(5))
        t = time.perf_counter()
        s = toto.optimize(maclar, 4096)
        sure = time.perf_counter() - t
        self.assertLess(sure, 1.0)
        self.assertLessEqual(s["kolon"], 4096)

    def test_en_olasi_senaryolar(self):
        rnd = random.Random(9)
        maclar = rastgele_maclar(13, rnd)
        sen = toto.en_olasi_senaryolar(maclar, k=50)
        self.assertEqual(len(sen), 50)
        ilk = [max(toto.SONUCLAR, key=lambda s: toto._normalize(m["p"])[s]) for m in maclar]
        self.assertEqual(sen[0]["dizi"], " ".join(ilk))
        olas = [x["olasilik"] for x in sen]
        self.assertEqual(olas, sorted(olas, reverse=True))
        self.assertEqual(len({x["dizi"] for x in sen}), 50)
        # Küçük N'de tam liste ile karşılaştır
        kucuk = rastgele_maclar(5, rnd)
        ps = [toto._normalize(m["p"]) for m in kucuk]
        hepsi = sorted((math.prod(ps[i][d[i]] for i in range(5))
                        for d in itertools.product(toto.SONUCLAR, repeat=5)), reverse=True)
        sen = toto.en_olasi_senaryolar(kucuk, k=243)
        for a, b in zip(hepsi, [x["olasilik"] for x in sen]):
            self.assertAlmostEqual(a, b, places=14)

    def test_kolon_listesi_ve_degerlendir(self):
        maclar = rastgele_maclar(6, random.Random(11))
        s = toto.optimize(maclar, 36)
        kolonlar = toto.kolon_listesi(s["secimler"])
        self.assertEqual(len(kolonlar), s["kolon"])
        self.assertEqual(len(set(kolonlar)), s["kolon"])
        self.assertEqual(len(toto.kolon_listesi(s["secimler"], limit=3)), min(3, s["kolon"]))
        gercek = {x["id"]: x["sonuclar"][0] for x in s["secimler"]}
        yanlis = next(r for r in toto.SONUCLAR if r not in s["secimler"][0]["sonuclar"]) \
            if len(s["secimler"][0]["sonuclar"]) < 3 else None
        if yanlis:
            gercek[s["secimler"][0]["id"]] = yanlis
        d = toto.degerlendir(s["secimler"], gercek)
        self.assertEqual(d["tutan_mac"], 6 - (1 if yanlis else 0))
        self.assertIn(d["en_iyi_kolon"], kolonlar)

    def test_banko_ve_tablo(self):
        maclar = [{"id": 1, "ev": "A", "dep": "B", "p": {"1": .7, "0": .2, "2": .1}},
                  {"id": 2, "ev": "C", "dep": "D", "p": {"1": .35, "0": .33, "2": .32}},
                  {"id": 3, "ev": "E", "dep": "F", "p": {"1": .5, "0": .3, "2": .2}}]
        r = toto.banko_ve_riskli(maclar)
        self.assertEqual([x["id"] for x in r["banko"]], [1])
        self.assertEqual([x["id"] for x in r["riskli"]], [2])
        self.assertEqual(r["entropi_sirasi"][0]["id"], 2)
        tablo = toto.butce_tablosu(maclar, (1, 2, 4, 27))
        p = [t["p_tam"] for t in tablo]
        self.assertEqual(p, sorted(p))
        self.assertAlmostEqual(tablo[-1]["p_tam"], 1.0)


if __name__ == "__main__":
    unittest.main()


class HaftaDenetimi(unittest.TestCase):
    def test_dondur_ve_denetim(self):
        import time as _t
        import toto_program as TP
        maclar = []
        for i, son in enumerate(["0", "0", "1", "2"], 1):
            maclar.append({"sira": i, "ev": f"E{i}", "dep": f"D{i}", "sonuc": son, "skor": "1-1",
                           "tarihce": [{"zaman": "01.12 10:00", "p": {"1": .5, "0": .25, "2": .25}},
                                       {"zaman": "03.12 21:00", "p": {"1": .1, "0": .1, "2": .8}}]})   # kapanıştan sonra: sayılmaz
        d = {"kapanis": "2020-12-02 20:00", "maclar": maclar, "ayar": {"kolon_fiyat": 10, "butce": 40},
             "oynanan": {"secimler": [{"id": i, "sonuclar": ["1"], "kapsama": .5} for i in range(1, 5)]}}
        self.assertTrue(TP.kapanis_dondur(d))
        self.assertFalse(TP.kapanis_dondur(d))                 # bir kez dondurulur
        self.assertEqual(maclar[0]["kapanis_p"]["1"], .5)
        dn = TP.hafta_denetimi(d)
        self.assertEqual(dn["biten"], 4)
        self.assertEqual(dn["oyn_tutan"], 1)
        self.assertAlmostEqual(dn["oyn_bek"], 2.0)
        self.assertEqual(dn["ber"], 2)
        self.assertAlmostEqual(dn["ber_bek"], 1.0)
        self.assertTrue(d["kapanis_oneri"]["kolon"] >= 1)


class ArsivTamamla(unittest.TestCase):
    def test_bekleyen_mac_sonradan_islenir(self):
        import toto_program as TP

        class A:
            def mac(self, fid):
                return {"fixture": {"status": {"short": "FT"}}, "score": {"fulltime": {"home": 2, "away": 0}}, "goals": {}}
        m = [{"sira": 1, "ev": "A", "dep": "B", "fid": 7, "tarihce": [{"zaman": "01.12 10:00", "p": {"1": .6, "0": .2, "2": .2}}]}]
        d = {"kapanis": "2020-12-02 20:00", "maclar": m, "ayar": {"kolon_fiyat": 10, "butce": 10},
             "oynanan": {"secimler": [{"id": 1, "sonuclar": ["1"], "kapsama": .6}], "kolon": 1}}
        g = TP._arsiv(d)
        self.assertIsNone(g["detay"][0]["sonuc"])
        d2 = {"gecmis": [g]}
        self.assertEqual(TP.arsiv_tamamla(A(), d2), 1)
        self.assertEqual(g["detay"][0]["sonuc"], "1")
        self.assertEqual(g["sonuc"]["tutan_mac"], 1)
        self.assertEqual(g["denetim"]["oyn_tutan"], 1)
