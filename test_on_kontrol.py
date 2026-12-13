"""Kontrol listesi: beş madde üretilir, ağ yokken çökmez; bahis kapısı çelişen seçimleri eler."""
import unittest
from unittest import mock

import on_kontrol as OK


class Kapi(unittest.TestCase):
    def test_ust_yagis_ile_elenir(self):
        k = {"bayraklar": ["yogun_yagis"]}
        ok, neden = OK.kapi({"baslik": "Alt/Üst 2.5: Üst", "pazar": "Alt/Üst", "kural": {"pazar": "Alt/Üst", "secim": "Üst", "cizgi": 2.5}}, k)
        self.assertFalse(ok); self.assertIn("yogun_yagis", neden)
        ok, _ = OK.kapi({"baslik": "Alt/Üst 2.5: Alt", "pazar": "Alt/Üst", "kural": {"pazar": "Alt/Üst", "secim": "Alt", "cizgi": 2.5}}, k)
        self.assertTrue(ok)

    def test_kart_hakem(self):
        s = {"baslik": "kart 4.5 Üst", "kural": {"tip": "istat", "olcu": "kart", "secim": "Üst", "cizgi": 4.5}}
        self.assertFalse(OK.kapi(s, {"bayraklar": ["az_kart"]})[0])
        self.assertTrue(OK.kapi(s, {"bayraklar": ["cok_kart"]})[0])

    def test_1x2_etkilenmez(self):
        s = {"baslik": "Maç Sonucu: 1", "pazar": "1X2", "kural": {"pazar": "1X2", "secim": "1"}}
        self.assertTrue(OK.kapi(s, {"bayraklar": ["yogun_yagis", "az_gol", "cok_kart"]})[0])


class Sahte:
    kalan_istek = "9999"

    def get(self, yol, ttl=60, **p):
        if yol == "injuries":
            return [{"team": {"id": 1}, "player": {"name": "A Oyuncu", "type": "Missing Fixture", "reason": "Suspended"}}]
        if yol == "venues":
            return [{"surface": "artificial turf"}]
        return []

    def takim_istatistik(self, lig, sezon, tid):
        return {"fixtures": {"played": {"home": 7, "away": 7}},
                "goals": {"for": {"average": {"home": "0.9", "away": "0.8"}}, "against": {"average": {"home": "0.7", "away": "1.0"}}},
                "clean_sheet": {"home": 3, "away": 2}, "failed_to_score": {"home": 2, "away": 3}}

    def maclar_detay(self, ids):
        return {}


class Uret(unittest.TestCase):
    def test_bes_madde(self):
        fx = {"fixture": {"id": 5, "date": "2099-01-01T20:00:00+03:00", "referee": None,
                          "venue": {"id": 9, "name": "Stat", "city": "Bursa"}, "status": {"short": "NS"}},
              "league": {"id": 203, "season": 2026, "country": "Turkey"},
              "teams": {"home": {"id": 1, "name": "Ev"}, "away": {"id": 2, "name": "Dep"}}}
        with mock.patch.object(OK, "_getjson", side_effect=OSError("ağ yok")), \
             mock.patch("istatistik.takim_gecmisi", return_value=[]):
            r = OK.uret(Sahte(), fx, zorla=True)
        self.assertEqual([m["no"] for m in r["maddeler"]], [1, 2, 3, 4, 5])
        self.assertIn("suni_cim", r["bayraklar"])
        self.assertIn("az_gol", r["bayraklar"])          # (0.9+1.0)/2+(0.8+0.7)/2 = 1.7
        self.assertIn("kadro_yok", r["bayraklar"])
        self.assertIn("cezalı: A Oyuncu", " ".join(r["maddeler"][1]["satirlar"]))
        self.assertEqual(r["maddeler"][2]["durum"], "eksik")   # hava alınamadı


if __name__ == "__main__":
    unittest.main()
