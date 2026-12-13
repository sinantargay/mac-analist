import itertools, math, random, unittest
import gunluk as G


def kaba(ayaklar, k, b):
    n = len(ayaklar); bek = pk = 0.0
    for sonuc in itertools.product([0, 1], repeat=n):
        p = math.prod(a["olasilik"] if s else 1 - a["olasilik"] for a, s in zip(ayaklar, sonuc))
        kaz = [a["oran"] for a, s in zip(ayaklar, sonuc) if s]
        od = sum(math.prod(c) for c in itertools.combinations(kaz, k)) * b
        bek += p * od
        pk += p if od > math.comb(n, k) * b else 0
    return bek, pk


class T(unittest.TestCase):
    def test_kaba_kuvvet(self):
        r = random.Random(1)
        for _ in range(40):
            n = r.randint(2, 7)
            ay = [{"olasilik": r.uniform(.3, .9), "oran": r.uniform(1.2, 3.5)} for _ in range(n)]
            k = r.randint(1, n)
            h = G.sistem_hesapla(ay, k, 10)
            bek, pk = kaba(ay, k, 10)
            self.assertAlmostEqual(h["beklenen_odeme"], round(bek, 2), places=1)
            self.assertAlmostEqual(h["p_kar"], round(pk, 4), places=3)
            self.assertEqual(h["kolon"], math.comb(n, k))

    def test_ad(self):
        ay = [{"olasilik": .7, "oran": 1.5}] * 5
        self.assertEqual(G.sistem_hesapla(ay, 3)["ad"], "5'in 3'ü")
        self.assertEqual(G.sistem_hesapla(ay[:4], 2)["ad"], "4'ün 2'si")

    def test_surpriz(self):
        m = {"fid": 1, "mac": "A - B", "ev": "A", "dep": "B", "lig": "L", "saat": None, "logo_ev": None, "logo_dep": None,
             "veri_zayif": False, "veri_kalitesi": "iyi", "piyasa": {"1": .65, "0": .2, "2": .15},
             "model": {"1": .45, "0": .27, "2": .28},
             "secimler": [{"pazar": "ÇŞ", "kural": {"secim": "X2"}, "olasilik": .5, "oran": 2.6, "deger": .3, "baslik": "ÇŞ: 0 ve 2"}]}
        s = G.surpriz_degerlendir(m)
        self.assertIsNotNone(s); self.assertEqual(s["seviye"], "yüksek"); self.assertEqual(s["oneri_cs"]["oran"], 2.6)
        m["model"] = {"1": .63, "0": .2, "2": .17}
        self.assertIsNone(G.surpriz_degerlendir(m))


if __name__ == "__main__":
    unittest.main()
