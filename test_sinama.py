import random
import unittest

import sinama as S


class Sinama(unittest.TestCase):
    def test_gerceklesti(self):
        self.assertTrue(S._gerceklesti("İY Alt/Üst", "Üst", 0.5, (1, 0), (1, 2)))
        self.assertTrue(S._gerceklesti("2Y 1X2", "2", None, (1, 0), (1, 2)))
        self.assertFalse(S._gerceklesti("İY KG", "Var", None, (1, 0), (1, 2)))

    def test_karar_kalibre_model_guvenilir(self):
        r = random.Random(3)
        kayit = []
        for _ in range(400):
            p = r.uniform(0.2, 0.8)
            kayit.append({"pazar": "İY Alt/Üst 0.5 Üst", "p": p, "g": 1 if r.random() < p else 0, "piyasa": None})
        o = S.ozetle(kayit, 400)["pazarlar"][0]
        self.assertEqual(o["karar"], "güvenilir")
        self.assertGreater(o["beceri"], 0)

    def test_karar_sapmali(self):
        kayit = [{"pazar": "X", "p": 0.8, "g": 1 if i % 2 else 0, "piyasa": None} for i in range(60)]
        self.assertTrue(S.ozetle(kayit, 60)["pazarlar"][0]["karar"].startswith("sapmalı"))

    def test_az_ornek(self):
        kayit = [{"pazar": "X", "p": 0.5, "g": 1, "piyasa": None}] * 10
        self.assertEqual(S.ozetle(kayit, 10)["pazarlar"][0]["karar"], "yetersiz örnek")


if __name__ == "__main__":
    unittest.main()


class SurprizSinama(unittest.TestCase):
    def _k(self, fav_kazandi, aday=True, cs=2.5):
        return {"fav": "1", "p_piyasa": 0.62, "p_model": 0.48, "fav_kazandi": fav_kazandi, "az_veri": False,
                "aday": aday, "aday_az_veri": False, "cs_oran": cs}

    def test_az_ornek_kanitlanmaz(self):
        d = S.surpriz_ozet([self._k(False)] * 10)
        self.assertFalse(d["kanitlandi"])

    def test_favori_beklendigi_kadar_kazanirsa_kanitlanmaz(self):
        d = S.surpriz_ozet([self._k(i % 100 < 62) for i in range(100)])
        self.assertFalse(d["kanitlandi"])

    def test_favori_belirgin_az_kazanirsa_kanitlanir(self):
        kontrol = [{**self._k(i % 100 < 60, aday=False), "p_piyasa": 0.60} for i in range(100)]   # kontrol: beklendiği gibi
        d = S.surpriz_ozet([self._k(i % 10 < 4) for i in range(150)] + kontrol)    # adaylar %40 kazandı, piyasa %62 bekliyordu
        self.assertTrue(d["kanitlandi"], d["karar"])
        self.assertGreater(d["aday"]["cs_roi"], 0)

    def test_kontrol_grubu_da_kotuyse_kanitlanmaz(self):
        kontrol = [{**self._k(i % 10 < 4, aday=False), "p_piyasa": 0.62} for i in range(150)]   # tüm favoriler kötü gitti
        d = S.surpriz_ozet([self._k(i % 10 < 4) for i in range(150)] + kontrol)
        self.assertFalse(d["kanitlandi"])

    def test_bu_haftanin_gercek_tablosu_kanitlanmaz(self):
        # 9 Aralık 2026 sızıntısız sınama: 46 aday, favori %54 (piyasa %64); kontrol 22 maç %41 (piyasa %57)
        aday = [{**self._k(i < 25), "p_piyasa": 0.644} for i in range(46)]
        kontrol = [{**self._k(i < 9, aday=False), "p_piyasa": 0.571} for i in range(22)]
        self.assertFalse(S.surpriz_ozet(aday + kontrol)["kanitlandi"])

    def test_kayit_kurali_az_veri(self):
        ist = lambda n: {"fixtures": {"played": {"total": n}}}
        r = S._surpriz_kaydi(1.1, 1.0, {"1": 1.55, "X": 4.0, "2": 6.0, "X2": 2.4}, (0, 1), ist(5), ist(20))
        self.assertTrue(r["az_veri"]); self.assertFalse(r["aday"])
