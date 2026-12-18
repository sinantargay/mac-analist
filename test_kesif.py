import os
import tempfile
import unittest
from pathlib import Path

import kesif


def _ozet(ornek=(15, 14), secimler=None, fid=1):
    return {"fid": fid, "mac": "A - B", "lig": "Liga 2", "ulke": "X", "saat": "2026-12-20T15:00:00+00:00",
            "veri_zayif": False, "veri_kalitesi": "iyi", "takim_ornek": {"ev": ornek[0], "dep": ornek[1]},
            "secimler": secimler if secimler is not None else [
                {"baslik": "MS: 2", "pazar": "1X2", "kural": {"tip": "1x2", "secim": "2"}, "olasilik": 0.34,
                 "model_harman": 0.45, "oran": 3.2, "deger": 0.088},                   # aday (model değeri 0.44)
                {"baslik": "MS: 1", "pazar": "1X2", "kural": {"tip": "1x2", "secim": "1"}, "olasilik": 0.55,
                 "model_harman": 0.60, "oran": 1.9, "deger": 0.045},                   # düşük oran: hayır
                {"baslik": "Ü2.5", "pazar": "AU", "kural": {"tip": "au", "secim": "ust"}, "olasilik": 0.30,
                 "model_harman": 0.31, "oran": 3.0, "deger": -0.1},                    # değer yok: hayır
                {"baslik": "KG", "pazar": "KG", "kural": {"tip": "kg"}, "olasilik": 0.2,
                 "model_harman": 0.3, "oran": 12.0, "deger": 1.4}]}                   # oran çok yüksek: hayır


class TestKesif(unittest.TestCase):
    def setUp(self):
        self._eski = kesif.KLASOR
        kesif.KLASOR = Path(tempfile.mkdtemp(prefix="kesif_test_"))

    def tearDown(self):
        kesif.KLASOR = self._eski

    def test_aday_secimi_esikleri(self):
        a = kesif.adaylar(_ozet())
        self.assertEqual([s["baslik"] for s in a], ["MS: 2"])

    def test_az_veri_aday_yapmaz(self):
        self.assertEqual(kesif.adaylar(_ozet(ornek=(15, 6))), [])

    def test_kayit_tekrarlanmaz_ve_karne(self):
        oz = _ozet()
        self.assertEqual(kesif.kaydet(oz, kesif.adaylar(oz)), 1)
        self.assertEqual(kesif.kaydet(oz, kesif.adaylar(oz)), 0)
        d = kesif.defter()
        self.assertEqual(len(d), 1)
        k = kesif.karne()
        self.assertEqual(k["genel"]["n"], 0)
        self.assertEqual(k["bekleyen"], 1)
        self.assertFalse(k["kanitlandi"])

    def test_karne_hesabi(self):
        kayit = [{"oran": 3.0, "olasilik": 0.36, "pazar": "1X2", "sonuc": "kazandi", "zaman": i} for i in range(4)] + \
                [{"oran": 3.0, "olasilik": 0.36, "pazar": "1X2", "sonuc": "kaybetti", "zaman": i} for i in range(6)]
        k = kesif.karne(kayit)
        self.assertEqual(k["genel"]["n"], 10)
        self.assertAlmostEqual(k["genel"]["roi"], 0.2, places=3)      # 4×2 − 6 = +2 / 10
        self.assertFalse(k["kanitlandi"])                             # 300'ün altında kanıt sayılmaz
        self.assertIn("Deneme sürüyor", k["karar"])

    def test_bilgisayarda_varsayilan_kapali(self):
        eski = {a: os.environ.pop(a, None) for a in ("KESIF", "COK_KULLANICI")}
        try:
            self.assertFalse(kesif.acik_mi())
            os.environ["COK_KULLANICI"] = "1"
            self.assertTrue(kesif.acik_mi())
            os.environ["KESIF"] = "0"
            self.assertFalse(kesif.acik_mi())
        finally:
            for a, v in eski.items():
                os.environ.pop(a, None)
                if v is not None:
                    os.environ[a] = v

    def test_yasakli_soz_yok(self):
        metin = Path(kesif.__file__).read_text(encoding="utf-8").lower()
        self.assertNotIn("garanti", metin)
