"""Tahmin defteri: kayıt, başlamış maça yazmama, 'veya' (iki bahis) sonuçlandırma."""
import os
import tempfile
import unittest

import yayin


class Sahte:
    def mac(self, f):
        return {"fixture": {"status": {"short": "FT"}}, "teams": {"home": {"id": 1}, "away": {"id": 2}},
                "score": {"halftime": {"home": 0, "away": 0}, "fulltime": {"home": 0, "away": 3}},
                "goals": {"home": 0, "away": 3}, "events": []}


class Defter(unittest.TestCase):
    def setUp(self):
        self.eski = yayin.DOSYA
        yayin.DOSYA = tempfile.mktemp(suffix=".json")

    def tearDown(self):
        if os.path.exists(yayin.DOSYA):
            os.remove(yayin.DOSYA)
        yayin.DOSYA = self.eski

    def test_akis(self):
        k22 = {"pazar": "İY/MS", "secim": "2/2", "cizgi": None}
        kx2 = {"pazar": "İY/MS", "secim": "X/2", "cizgi": None}
        gelecek = "2099-01-01T20:00:00+03:00"
        self.assertTrue(yayin.kaydet(1, "A - B", gelecek, "yorumcu_iyms", "İY/MS 2/2", k22, 2.5, 0.32))
        self.assertTrue(yayin.kaydet(1, "A - B", gelecek, "yorumcu_cift", "İY/MS 2/2 + 0/2",
                                     {"tip": "veya", "kurallar": [k22, kx2]}, 1.63, 0.5))
        self.assertFalse(yayin.kaydet(2, "C - D", "2000-01-01T20:00:00+03:00", "yorumcu_iyms", "x", k22, 2, .3))
        d = yayin._oku()
        for k in d["kayitlar"]:
            k["saat"] = "2000-01-01T20:00:00+03:00"
        yayin._yaz(d)
        self.assertEqual(yayin.coz(Sahte()), 2)
        o = yayin.ozet()["kaynaklar"]
        self.assertEqual(o["yorumcu_iyms"]["kazandi"], 0)        # İY 0-0 → 2/2 kaybeder
        self.assertEqual(o["yorumcu_cift"]["kazandi"], 1)        # X/2 tutar
        self.assertAlmostEqual(o["yorumcu_cift"]["kar"], 0.63)
        # sonuçlanmış kayıt bir daha değişmez
        self.assertFalse(yayin.kaydet(1, "A - B", gelecek, "yorumcu_iyms", "İY/MS 1/1", k22, 4, .2))


if __name__ == "__main__":
    unittest.main()
