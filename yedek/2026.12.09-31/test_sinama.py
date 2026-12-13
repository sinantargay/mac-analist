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
