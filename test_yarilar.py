"""yarilar.py birim testleri.  python3 -m unittest test_yarilar -v"""
import unittest

import model as M
import yarilar as Y


def _ms(m: dict) -> dict:
    """Skor matrisinden MS 1/X/2 olasılıkları."""
    r = {"1": 0.0, "X": 0.0, "2": 0.0}
    for (h, a), p in m.items():
        r[Y._isaret(h, a)] += p
    return r


class MacOnuTest(unittest.TestCase):
    def setUp(self):
        self.lh, self.la = 1.6, 1.1
        self.mat = Y.yari_matrisleri(self.lh, self.la, "NS", None, (0, 0), None)

    def test_a_toplamlar_ve_lam(self):
        self.assertAlmostEqual(sum(self.mat["m_iy"].values()), 1.0, places=9)
        self.assertAlmostEqual(sum(self.mat["m_2y"].values()), 1.0, places=9)
        self.assertFalse(self.mat["ht_bilinen"])
        lam = self.mat["lam"]
        self.assertAlmostEqual(lam["iy"][0] + lam["2y"][0], self.lh, places=9)
        self.assertAlmostEqual(lam["iy"][1] + lam["2y"][1], self.la, places=9)

    def test_a_ms_marjinali(self):
        # İY × 2Y bağımsız birleşiminden MS dağılımı
        birlesik = {}
        for (i, j), (k, l), p in Y._ortak(self.mat["m_iy"], self.mat["m_2y"]):
            birlesik[(i + k, j + l)] = birlesik.get((i + k, j + l), 0) + p
        a, b = _ms(birlesik), _ms(M.skor_matrisi(self.lh, self.la, dixon_coles=False))
        for k in "1X2":
            self.assertAlmostEqual(a[k], b[k], delta=0.02)
        # İY/MS marjinali de aynı
        t = Y.yari_tablosu(self.mat)
        for ft in "1X2":
            ms = sum(t[("İY/MS", f"{x}/{ft}", None)] for x in "1X2")
            self.assertAlmostEqual(ms, b[ft], delta=0.02)

    def test_b_ilk_yari_payi(self):
        lam = self.mat["lam"]
        pay = (lam["iy"][0] + lam["iy"][1]) / (self.lh + self.la)
        self.assertTrue(0.40 <= pay <= 0.45, pay)
        # İY 0.5 Üst ≈ 1 - exp(-lam_iy) (Dixon-Coles küçük sapma)
        import math
        ust = Y.yari_olasiligi(self.mat, {"pazar": "İY Alt/Üst", "secim": "Üst", "cizgi": 0.5})
        alt = Y.yari_olasiligi(self.mat, {"pazar": "İY Alt/Üst", "secim": "Alt", "cizgi": 0.5})
        self.assertAlmostEqual(ust + alt, 1.0, places=9)
        self.assertAlmostEqual(ust, 1 - math.exp(-(lam["iy"][0] + lam["iy"][1])), delta=0.03)

    def test_b_toplamlar(self):
        t = Y.yari_tablosu(self.mat)
        self.assertAlmostEqual(sum(v for (p, s, c), v in t.items() if p == "İY/MS"), 1.0, places=6)
        self.assertEqual(len([1 for (p, s, c) in t if p == "İY/MS"]), 9)
        self.assertAlmostEqual(sum(v for (p, s, c), v in t.items() if p == "Golcü Yarı"), 1.0, places=6)
        for on in ("İY", "2Y"):
            self.assertAlmostEqual(sum(t[(f"{on} 1X2", s, None)] for s in "1X2"), 1.0, places=6)
            self.assertAlmostEqual(t[(f"{on} KG", "Var", None)] + t[(f"{on} KG", "Yok", None)], 1.0)
            for c in (0.5, 1.5, 2.5):
                self.assertAlmostEqual(t[(f"{on} Alt/Üst", "Alt", c)] + t[(f"{on} Alt/Üst", "Üst", c)], 1.0)
        self.assertAlmostEqual(t[("İki Yarıda Gol", "Var", None)] + t[("İki Yarıda Gol", "Yok", None)], 1.0)
        # 2. yarı daha golcü olmalı
        self.assertGreater(t[("Golcü Yarı", "2Y", None)], t[("Golcü Yarı", "1Y", None)])

    def test_tam_cizgi_iade(self):
        ust = Y.yari_olasiligi(self.mat, {"pazar": "2Y Alt/Üst", "secim": "Üst", "cizgi": 1.0})
        alt = Y.yari_olasiligi(self.mat, {"pazar": "2Y Alt/Üst", "secim": "Alt", "cizgi": 1.0})
        self.assertAlmostEqual(ust + alt, 1.0)
        self.assertIsNone(Y.yari_olasiligi(self.mat, {"pazar": "Bilinmeyen", "secim": "1"}))


class CanliTest(unittest.TestCase):
    def test_c_1h_30dk(self):
        mat = Y.yari_matrisleri(1.2, 0.9, "1H", 30, (1, 0), None)
        self.assertEqual(mat["m_iy"].get((0, 0), 0.0), 0.0)
        self.assertAlmostEqual(sum(mat["m_iy"].values()), 1.0, places=9)
        self.assertTrue(all(h >= 1 for (h, a) in mat["m_iy"]))
        # 30. dakikada ilk yarıya düşen pay küçük
        self.assertLess(mat["lam"]["iy"][0], 0.3 * 1.2)

    def test_c_2h_60dk(self):
        mat = Y.yari_matrisleri(0.7, 0.6, "2H", 60, (1, 1), (1, 0))
        self.assertTrue(mat["ht_bilinen"])
        self.assertEqual(Y.yari_olasiligi(mat, {"pazar": "İY 1X2", "secim": "1"}), 1.0)
        self.assertGreater(Y.yari_olasiligi(mat, {"pazar": "2Y 1X2", "secim": "2"}), 0.5)
        self.assertEqual(Y.yari_olasiligi(mat, {"pazar": "2Y Alt/Üst", "secim": "Üst", "cizgi": 0.5}), 1.0)
        self.assertEqual(Y.yari_olasiligi(mat, {"pazar": "İki Yarıda Gol", "secim": "Var"}), 1.0)

    def test_ht_ve_bitmis(self):
        mat = Y.yari_matrisleri(1.0, 0.8, "HT", 45, (0, 2), (0, 2))
        self.assertEqual(mat["m_iy"], {(0, 2): 1.0})
        self.assertEqual(Y.yari_olasiligi(mat, {"pazar": "İY KG", "secim": "Yok"}), 1.0)
        self.assertIsNone(Y.yari_matrisleri(0, 0, "FT", 90, (2, 1), (1, 0)))


class OranAyiklaTest(unittest.TestCase):
    def test_d_eslemeler(self):
        ornekler = [
            ("First Half Winner", "Home", None, ("İY 1X2", "1", None)),
            ("First Half Winner", "Draw", None, ("İY 1X2", "X", None)),
            ("Second Half Winner", "Away", None, ("2Y 1X2", "2", None)),
            ("1st Half - 1x2", "draw", None, ("İY 1X2", "X", None)),
            ("Half Time Result", "Home", None, ("İY 1X2", "1", None)),
            ("2nd Half Result", "Away", None, ("2Y 1X2", "2", None)),
            ("Goals Over/Under First Half", "Over 1.5", None, ("İY Alt/Üst", "Üst", 1.5)),
            ("Goals Over/Under - Second Half", "Under 2.5", None, ("2Y Alt/Üst", "Alt", 2.5)),
            ("Over/Under (1st Half)", "Over", "0.5", ("İY Alt/Üst", "Üst", 0.5)),
            ("2nd Half Total Goals", "Under", 1.5, ("2Y Alt/Üst", "Alt", 1.5)),
            ("Both Teams Score - First Half", "Yes", None, ("İY KG", "Var", None)),
            ("Both Teams To Score - Second Half", "No", None, ("2Y KG", "Yok", None)),
            ("Both Teams To Score (1st Half)", "YES", None, ("İY KG", "Var", None)),
            ("HT/FT Double", "Home/Away", None, ("İY/MS", "1/2", None)),
            ("HT/FT Double", "Draw/Draw", None, ("İY/MS", "X/X", None)),
            ("Half Time/Full Time", "Away/Home", None, ("İY/MS", "2/1", None)),
            ("Highest Scoring Half", "1st Half", None, ("Golcü Yarı", "1Y", None)),
            ("Highest Scoring Half", "2nd Half", None, ("Golcü Yarı", "2Y", None)),
            ("Highest Scoring Half", "Draw", None, ("Golcü Yarı", "Eşit", None)),
            ("To Score In Both Halves", "Yes", None, ("İki Yarıda Gol", "Var", None)),
            ("Goals In Both Halves", "No", None, ("İki Yarıda Gol", "Yok", None)),
        ]
        for ad, deger, hc, beklenen in ornekler:
            with self.subTest(ad=ad, deger=deger):
                r = Y.oran_ayikla(ad, deger, hc)
                self.assertIsNotNone(r)
                self.assertEqual((r["pazar"], r["secim"], r["cizgi"]), beklenen)

    def test_d_alakasizlar(self):
        alakasiz = [
            ("Match Winner", "Home", None),
            ("Goals Over/Under", "Over 2.5", None),
            ("Both Teams Score", "Yes", None),
            ("Corners Over Under", "Over 9.5", None),
            ("Cards Over/Under First Half", "Over 1.5", None),
            ("Asian Handicap First Half", "Home -0.5", None),
            ("Home Team Total Goals(1st Half)", "Over 0.5", None),
            ("Away Team Score a Goal (2nd Half)", "Yes", None),
            ("To Score In Both Halves By Teams", "Home", None),
            ("Both Teams To Score In Both Halves", "Yes", None),
            ("Double Chance - First Half", "Home/Draw", None),
            ("Exact Score First Half", "1:0", None),
            ("Goals Over/Under First Half", "Over 0.75", None),
            ("First Half Winner", "Banana", None),
            ("Corners 1x2 - Second Half", "Home", None),
        ]
        for ad, deger, hc in alakasiz:
            with self.subTest(ad=ad, deger=deger):
                self.assertIsNone(Y.oran_ayikla(ad, deger, hc))


class SonucTest(unittest.TestCase):
    def setUp(self):
        self.fx = {"fixture": {"status": {"short": "FT"}},
                   "goals": {"home": 1, "away": 2},
                   "score": {"halftime": {"home": 1, "away": 0}, "fulltime": {"home": 1, "away": 2}}}

    def test_e_kazananlar(self):
        kazananlar = [
            {"pazar": "İY 1X2", "secim": "1"},
            {"pazar": "2Y 1X2", "secim": "2"},
            {"pazar": "2Y Alt/Üst", "secim": "Üst", "cizgi": 1.5},
            {"pazar": "İY/MS", "secim": "1/2"},
            {"pazar": "Golcü Yarı", "secim": "2Y"},
            {"pazar": "İki Yarıda Gol", "secim": "Var"},
        ]
        for k in kazananlar:
            with self.subTest(k=k):
                self.assertEqual(Y.yari_sonuc(k, self.fx), "kazandi")

    def test_e_kaybedenler_ve_belirsiz(self):
        self.assertEqual(Y.yari_sonuc({"pazar": "İY KG", "secim": "Var"}, self.fx), "kaybetti")
        self.assertEqual(Y.yari_sonuc({"pazar": "2Y 1X2", "secim": "X"}, self.fx), "kaybetti")
        self.assertEqual(Y.yari_sonuc({"pazar": "İY Alt/Üst", "secim": "Üst", "cizgi": 1.0}, self.fx), "iade")   # denetim #3: tam çizgide iade
        fx = {**self.fx, "score": {"halftime": {"home": None, "away": None}, "fulltime": {"home": 1, "away": 2}}}
        self.assertEqual(Y.yari_sonuc({"pazar": "İY 1X2", "secim": "1"}, fx), "belirsiz")
        fx2 = {**self.fx, "score": {"halftime": None}}
        self.assertEqual(Y.yari_sonuc({"pazar": "2Y 1X2", "secim": "2"}, fx2), "belirsiz")

    def test_e_uzatma_sayilmaz(self):
        fx = {"fixture": {"status": {"short": "AET"}}, "goals": {"home": 2, "away": 1},
              "score": {"halftime": {"home": 0, "away": 0}, "fulltime": {"home": 1, "away": 1},
                        "extratime": {"home": 1, "away": 0}}}
        self.assertEqual(Y.yari_sonuc({"pazar": "İY/MS", "secim": "X/X"}, fx), "kazandi")
        fx_eksik = {**fx, "score": {"halftime": {"home": 0, "away": 0}, "fulltime": None}}
        self.assertEqual(Y.yari_sonuc({"pazar": "2Y 1X2", "secim": "1"}, fx_eksik), "belirsiz")


if __name__ == "__main__":
    unittest.main()


class GercekBahisAdlari(unittest.TestCase):
    """API-Football /odds/bets ve /odds/live/bets uç noktalarından 9 Aralık 2026'da alınan gerçek adlar."""
    BEKLENEN = {
        ("Second Half Winner", "Home", None): ("2Y 1X2", "1", None),
        ("Goals Over/Under First Half", "Over 1.5", None): ("İY Alt/Üst", "Üst", 1.5),
        ("HT/FT Double", "Draw/Home", None): ("İY/MS", "X/1", None),
        ("Highest Scoring Half", "2nd Half", None): ("Golcü Yarı", "2Y", None),
        ("First Half Winner", "Away", None): ("İY 1X2", "2", None),
        ("Goals Over/Under - Second Half", "Under 0.5", None): ("2Y Alt/Üst", "Alt", 0.5),
        ("Both Teams Score - First Half", "Yes", None): ("İY KG", "Var", None),
        ("Both Teams To Score - Second Half", "No", None): ("2Y KG", "Yok", None),
        ("To Score in Both Halves", "Yes", None): ("İki Yarıda Gol", "Var", None),
        ("1x2 (1st Half)", "Draw", None): ("İY 1X2", "X", None),
        ("Over/Under Line (1st Half)", "Over", "1.5"): ("İY Alt/Üst", "Üst", 1.5),
        ("Over/Under (1st Half)", "Under", "0.5"): ("İY Alt/Üst", "Alt", 0.5),
        ("Both Teams To Score (1st Half)", "Yes", None): ("İY KG", "Var", None),
        ("To Win 2nd Half", "Home", None): ("2Y 1X2", "1", None),
        ("Both Teams To Score (2nd Half)", "No", None): ("2Y KG", "Yok", None),
        ("Over/Under (2nd Half)", "Over", "1.5"): ("2Y Alt/Üst", "Üst", 1.5),
        ("Half Time/Full Time", "Home/Away", None): ("İY/MS", "1/2", None),
    }
    TANINMAMALI = ["Goal Line (1st Half)", "Home Team  to Score in Both Halves", "Both Halves Over", "Home Team Total (2nd Half)",
                   "Total Corners (1st Half)", "Double Chance - First Half", "Correct Score - First Half", "Win Both Halves",
                   "To Score In Both Halves By Teams", "Home Team Total Goals(1st Half)", "Asian Handicap (1st Half)",
                   "European Handicap (1st Half)", "Both Teams To Score in Both Halves", "Halftime Result/Total Goals",
                   "Draw No Bet (1st Half)", "Odd/Even - First Half", "Yellow Over/Under (1st Half)", "Corners 1x2 (1st Half)",
                   "Handicap Result - First Half", "Total Goals By Ranges (1st Half)", "1x2 Extra Time (1st Half)",
                   "Over/Under Extra Time (1st Half)", "Total shots on goal (1st Half)", "Home team will win either half",
                   "Both Teams to Score 1st Half - 2nd Half"]

    def test_gercek_adlar(self):
        for (ad, d, h), e in self.BEKLENEN.items():
            r = Y.oran_ayikla(ad, d, h)
            self.assertIsNotNone(r, ad)
            self.assertEqual((r["pazar"], r["secim"], r.get("cizgi")), e, ad)

    def test_alakasiz_gercek_adlar(self):
        for ad in self.TANINMAMALI:
            for d, h in (("Yes", None), ("Home", None), ("Over 1.5", None), ("Over", "1.5")):
                self.assertIsNone(Y.oran_ayikla(ad, d, h), f"{ad} / {d}")
