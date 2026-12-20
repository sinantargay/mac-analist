import math
import tempfile
import time
import unittest
from pathlib import Path

import kombo
import model as M


def _ham(oran_uv=2.10, digerleri=True, ad="Total Goals/Both Teams To Score"):
    vals = [{"value": "o/yes 2.5", "odd": str(oran_uv)}]
    if digerleri:
        vals += [{"value": "o/no 2.5", "odd": "4.50"}, {"value": "u/yes 2.5", "odd": "5.00"},
                 {"value": "u/no 2.5", "odd": "3.10"}]
    return [{"bookmakers": [{"name": "B1", "bets": [
        {"name": ad, "values": vals},
        {"name": "Results/Both Teams Score", "values": [{"value": "Home/Yes", "odd": "3.4"}]},
        {"name": "Both Teams Score - First Half", "values": [{"value": "Yes", "odd": "3.9"}]}]}]}]


def _aday(fid, p=0.5, oran=2.2, **ek):
    c = {"fid": fid, "mac": f"T{fid} - U{fid}", "ev": f"T{fid}", "dep": f"U{fid}", "lig": "Liga", "lig_id": fid,
         "az_bilinen": True, "saat": "2026-12-21T15:00:00+00:00", "baslangic": time.time() + 5 * 3600,
         "bahis": kombo.BAHIS_ADI, "oran": oran, "kaynak": "B1", "p_model": round(p, 3), "p_piyasa": round(p, 3),
         "olasilik": round(p, 3), "p_kg": 0.62, "p_ust25": 0.64, "beklenen_gol": {"ev": 1.6, "dep": 1.4},
         "deger": round(p * oran - 1, 3), "ornek": {"ev": 15, "dep": 14}, "veri_zayif": False,
         "guc": {"ev": {"n": 10, "kombo": 0.5, "guc": 2.0}, "dep": {"n": 10, "kombo": 0.4, "guc": 1.5}}}
    c.update(ek)
    return c


class TestKomboOlasilik(unittest.TestCase):
    def test_kombo_kg_ve_ustten_buyuk_olamaz(self):
        for lh, la in ((0.6, 0.5), (1.4, 1.1), (2.3, 1.9), (3.0, 0.4)):
            m = M.skor_matrisi(lh, la)
            p, kg, u = kombo.kombo_olasiligi(m), kombo.kg_olasiligi(m), kombo.ust25_olasiligi(m)
            self.assertLessEqual(p, min(kg, u) + 1e-12)
            self.assertGreaterEqual(p, kg + u - 1 - 1e-12)

    def test_kaba_kuvvet(self):
        m = M.skor_matrisi(1.5, 1.2)
        elle = sum(v for (h, a), v in m.items() if h >= 1 and a >= 1 and (h, a) not in ((1, 1),))
        self.assertAlmostEqual(kombo.kombo_olasiligi(m), elle, places=12)

    def test_tuttu_mu(self):
        self.assertTrue(kombo.tuttu_mu(2, 1))
        self.assertFalse(kombo.tuttu_mu(1, 1))
        self.assertFalse(kombo.tuttu_mu(3, 0))


class TestKomboOranlari(unittest.TestCase):
    def test_bahis_adi_ve_ayristirma(self):
        o = kombo.kombo_oranlari(_ham())
        self.assertEqual(o[("Üst", "Var")][0], 2.10)
        self.assertEqual(len(o), 4)               # yarı ve "Results/BTTS" pazarları alınmaz
        self.assertFalse(kombo.kombo_bahis_mi("Results/Both Teams Score"))
        self.assertFalse(kombo.kombo_bahis_mi("Both Teams Score - First Half"))
        self.assertTrue(kombo.kombo_bahis_mi("Goals Over/Under & Both Teams Score"))

    def test_farkli_deger_bicimleri(self):
        self.assertEqual(kombo._parca("Over 2.5 & Yes", None), ("Üst", "Var", 2.5))
        self.assertEqual(kombo._parca("Yes/Under", "3.5"), ("Alt", "Var", 3.5))
        self.assertIsNone(kombo._parca("Home/Yes", None))

    def test_piyasa_marjsiz(self):
        o = kombo.kombo_oranlari(_ham())
        p = kombo.piyasa_olasiligi(o)
        top = 1 / 2.1 + 1 / 4.5 + 1 / 5.0 + 1 / 3.1
        self.assertAlmostEqual(p, (1 / 2.1) / top, places=9)
        tek = kombo.piyasa_olasiligi(kombo.kombo_oranlari(_ham(digerleri=False)))
        self.assertLess(tek, 1 / 2.1)


class TestGuc(unittest.TestCase):
    def test_profil(self):
        g = kombo.guc_profili([{"at": 2, "ye": 1}, {"at": 0, "ye": 0}, {"at": 1, "ye": 3}])
        self.assertEqual(g["n"], 3)
        self.assertAlmostEqual(g["puan_mac"], round(4 / 3, 2))
        self.assertAlmostEqual(g["kombo"], round(2 / 3, 2))
        self.assertEqual(kombo.guc_profili([])["n"], 0)


class TestKuponVeDenetci(unittest.TestCase):
    def setUp(self):
        self._eski = kombo.KLASOR
        kombo.KLASOR = Path(tempfile.mkdtemp(prefix="kombo_test_"))

    def tearDown(self):
        kombo.KLASOR = self._eski

    def test_temiz_kupon(self):
        ad = [_aday(1, 0.52, 2.1), _aday(2, 0.48, 2.3), _aday(3, 0.47, 2.25), _aday(4, 0.41, 2.6)]
        k = kombo.denetle_ve_duzelt(ad)
        self.assertEqual(len(k["ayaklar"]), 3)
        self.assertEqual([c["fid"] for c in k["ayaklar"]], [1, 2, 3])
        self.assertGreaterEqual(k["toplam_oran"], 3.0)
        self.assertAlmostEqual(k["olasilik"], round(0.52 * 0.48 * 0.47, 4), places=4)
        self.assertLess(k["olasilik"], 0.85)              # 3.00+ oranda %85 mümkün değil
        self.assertTrue(k["denetim"]["temiz"])
        self.assertEqual(kombo.kupon_denetle(k), [])
        self.assertLessEqual(k["kasa_yuzde"], 2.0)

    def test_tutarsiz_ayak_elenir_ve_yerine_sonraki_gelir(self):
        bozuk = _aday(1, 0.70, 2.1, p_model=0.70, p_kg=0.55)                 # kombo > KG: imkânsız
        dusuk_gol = _aday(5, 0.55, 2.1, beklenen_gol={"ev": 1.0, "dep": 0.6})  # gollü kombo için çelişki
        ad = [bozuk, dusuk_gol, _aday(2, 0.48, 2.3), _aday(3, 0.47, 2.25), _aday(4, 0.45, 2.4)]
        k = kombo.denetle_ve_duzelt(ad)
        self.assertEqual(sorted(c["fid"] for c in k["ayaklar"]), [2, 3, 4])
        dz = " ".join(k["denetim"]["duzeltmeler"])
        self.assertIn("T1 - U1 çıkarıldı", dz)
        self.assertIn("T5 - U5 çıkarıldı", dz)

    def test_form_celiskisi(self):
        c = _aday(1, guc={"ev": {"n": 10, "kombo": 0.1}, "dep": {"n": 10, "kombo": 0.2}})
        self.assertTrue(any("form" in s for s in kombo.ayak_denetle(c)))

    def test_kontrol_listesi_kapisi(self):
        c = _aday(1)
        self.assertTrue(any("kontrol listesi" in s for s in kombo.ayak_denetle(c, {"bayraklar": ["az_gol"]})))

    def test_degersiz_ya_da_yetersiz_aday_kupon_yapmaz(self):
        ad = [_aday(1, 0.40, 2.3), _aday(2, 0.38, 2.6), _aday(3, 0.45, 2.0)]   # 2: <%40, 3: değer yok (−%10)
        k = kombo.denetle_ve_duzelt(ad)
        self.assertEqual(k["ayaklar"], [])
        self.assertIn("kupon yok", k["karar"])

    def test_kupon_denetle_yakalar(self):
        k = kombo.ozetle([_aday(1, 0.5, 2.1), _aday(2, 0.5, 2.1), _aday(3, 0.5, 2.1)])
        k["toplam_oran"] = 12.0
        self.assertTrue(any("ayakların çarpımı" in s for s in kombo.kupon_denetle(k)))
        k2 = kombo.ozetle([_aday(1), _aday(1), _aday(3)])
        self.assertTrue(any("aynı maç" in s for s in kombo.kupon_denetle(k2)))

    def test_defter_sonuc_ve_karne(self):
        k = kombo.denetle_ve_duzelt([_aday(1, 0.52, 2.1), _aday(2, 0.48, 2.3), _aday(3, 0.47, 2.25)])
        self.assertTrue(kombo.kaydet("2026-12-21", k))
        self.assertFalse(kombo.kaydet("2026-12-21", k))           # günde bir kupon
        fx = lambda h, a, st="FT": {"fixture": {"status": {"short": st}}, "goals": {"home": h, "away": a},
                                    "score": {"fulltime": {"home": h, "away": a}}}
        n = kombo.sonuclari_isle({1: fx(2, 1), 2: fx(1, 2), 3: fx(1, 1)})
        self.assertEqual(n, 3)
        d = kombo.defter()[0]
        self.assertEqual([a["sonuc"] for a in d["ayaklar"]], ["kazandi", "kazandi", "kaybetti"])
        self.assertEqual(d["sonuc"], "kaybetti")
        r = kombo.karne()
        self.assertEqual(r["kupon_n"], 1)
        self.assertEqual(r["roi"], -1.0)
        self.assertFalse(r["kanitlandi"])


if __name__ == "__main__":
    unittest.main()
