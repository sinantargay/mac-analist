"""İstatistikçi ajanı: dağılımlar, takım özeti, oran ayrıştırma, analiz akışı ve korner/kart sonuçlandırma."""
import math
import shutil
import tempfile
import unittest
from pathlib import Path

import istatistik as IS


def _fx(fid, ev, dep, ge, gd, ke, kd, ye, yd, ts):
    st = lambda tid, k, y: {"team": {"id": tid}, "statistics": [
        {"type": "Corner Kicks", "value": k}, {"type": "Yellow Cards", "value": y}, {"type": "Red Cards", "value": None},
        {"type": "Total Shots", "value": 12}, {"type": "Shots on Goal", "value": 4}]}
    return {"fixture": {"id": fid, "date": "2026-11-01T20:00:00+03:00", "timestamp": ts, "status": {"short": "FT"},
                        "referee": None},
            "league": {"id": 39, "name": "L", "season": 2026},
            "teams": {"home": {"id": ev, "name": f"T{ev}"}, "away": {"id": dep, "name": f"T{dep}"}},
            "goals": {"home": ge, "away": gd},
            "score": {"halftime": {"home": None if ge is None else min(ge, 1), "away": 0}, "fulltime": {"home": ge, "away": gd}},
            "statistics": [st(ev, ke, ye), st(dep, kd, yd)], "events": []}


class SahteAPI:
    kalan_istek = "9000"

    def __init__(self):
        self.maclar = {}
        for t in (1, 2):
            for i in range(10):
                fid = t * 100 + i
                self.maclar[fid] = _fx(fid, t, 50 + i, 2, 1, 7, 4, 2, 2, 1_700_000_000 - i * 86400) if i % 2 == 0 \
                    else _fx(fid, 50 + i, t, 1, 1, 5, 5, 1, 3, 1_700_000_000 - i * 86400)

    def get(self, yol, ttl=60, **p):
        if yol == "fixtures" and "team" in p:
            return [f for f in self.maclar.values() if p["team"] in (f["teams"]["home"]["id"], f["teams"]["away"]["id"])]
        return []

    def maclar_detay(self, ids):
        return {i: self.maclar[i] for i in ids}

    def oranlar(self, fid):
        return [{"bookmakers": [{"bets": [
            {"name": "Corners Over Under", "values": [{"value": "Over 9.5", "odd": "1.90"}, {"value": "Under 9.5", "odd": "1.90"}]},
            {"name": "Cards Over/Under", "values": [{"value": "Over 4.5", "odd": "2.10"}, {"value": "Under 4.5", "odd": "1.70"}]},
            {"name": "Goals Over/Under", "values": [{"value": "Over 2.5", "odd": "1.80"}, {"value": "Under 2.5", "odd": "2.00"}]},
            {"name": "Corners Over Under First Half", "values": [{"value": "Over 4.5", "odd": "2"}, {"value": "Under 4.5", "odd": "1.8"}]}]}]}]


class Testler(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.eski = IS.DETAY
        IS.DETAY = Path(self.d)
        import yayin
        self.yd = yayin.DOSYA
        yayin.DOSYA = str(Path(self.d) / "y.json")
        IS._ONB.clear()

    def tearDown(self):
        import yayin
        IS.DETAY = self.eski
        yayin.DOSYA = self.yd
        shutil.rmtree(self.d, ignore_errors=True)

    def test_dagilim(self):
        # negatif binom: ortalama korunur, Poisson'dan daha yayvan (uçlar daha olası)
        self.assertAlmostEqual(IS._nb_ust(10, 9.5, 1.0001), IS._poisson_ust(10, 9.5), places=3)
        self.assertGreater(IS._nb_ust(10, 14.5, 1.3), IS._poisson_ust(10, 14.5))
        self.assertLess(IS._nb_ust(10, 4.5, 1.3), IS._poisson_ust(10, 4.5) + 1e-9)
        self.assertTrue(0 <= IS._nb_ust(3, 0.5, 1.4) <= 1)

    def test_piyasa(self):
        p = IS._piyasa(SahteAPI(), 1)
        self.assertIn(("korner", "toplam", 9.5), p)
        self.assertIn(("kart", "toplam", 4.5), p)
        self.assertIn(("gol", "toplam", 2.5), p)
        self.assertNotIn(("korner", "toplam", 4.5), p)          # ilk yarı korneri karışmaz

    def test_analiz_ve_defter(self):
        api = SahteAPI()
        fx = _fx(999, 1, 2, None, None, None, None, None, None, 1_800_000_000)
        fx["fixture"].update({"status": {"short": "NS"}, "date": "2099-01-01T20:00:00+03:00"})
        r = IS.analiz(api, fx)
        self.assertEqual(r["takim"]["ev"]["n"], 10)
        self.assertGreater(r["beklenen"]["korner"]["toplam"], 8)
        self.assertTrue(any(s.get("oran_ust") for s in r["tablo"]["korner"]))
        for olcu, s in r["secimler"].items():
            if s:
                self.assertTrue(IS.SECIM_ARALIK[0] <= s["p"] <= IS.SECIM_ARALIK[1], olcu)
        import yayin
        kaynaklar = {k["kaynak"] for k in yayin._oku()["kayitlar"]}
        self.assertTrue(kaynaklar <= {"ist_gol", "ist_korner", "ist_kart"})
        self.assertTrue(list(Path(self.d).glob("*.json")))        # bitmiş maç detayı diske yazıldı

    def test_sonuc(self):
        fx = _fx(1, 1, 2, 1, 0, 6, 5, 2, 3, 0)
        self.assertEqual(IS.sonuc({"olcu": "korner", "cizgi": 9.5, "secim": "Üst"}, fx), "kazandi")
        self.assertEqual(IS.sonuc({"olcu": "korner", "cizgi": 11.5, "secim": "Üst"}, fx), "kaybetti")
        self.assertEqual(IS.sonuc({"olcu": "kart", "cizgi": 4.5, "secim": "Alt"}, fx), "kaybetti")
        fx["statistics"] = []
        self.assertEqual(IS.sonuc({"olcu": "korner", "cizgi": 9.5, "secim": "Üst"}, fx), "belirsiz")


if __name__ == "__main__":
    unittest.main()
