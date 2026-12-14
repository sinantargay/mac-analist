import unittest

import senaryo as S


def _analiz(skor="0-0", dk=55, sahip=66, sut=(14, 3), isabet=(4, 2), xg=(1.10, 0.55), kalan=(0.9, 0.35)):
    import model as M
    lh, la = kalan
    sg = M.sonraki_gol(lh, la)
    return {"mac": "Gaziantep FK - Beşiktaş",
            "canli": {"dakika": dk, "skor": skor, "topa_sahip_olma_ev": 100 - sahip,
                      "toplam_sut": {"ev": sut[1], "dep": sut[0]}, "isabetli_sut": {"ev": isabet[1], "dep": isabet[0]},
                      "xg": {"ev": xg[1], "dep": xg[0]}, "kalan_beklenen_gol": {"ev": la, "dep": lh}},
            "sonraki_gol": {"ev": sg["dep"], "dep": sg["ev"], "yok": sg["yok"]}}


class TestKarsiSenaryo(unittest.TestCase):
    def test_baskili_deplasmanda_kontra_ihtimali_gosterilir(self):
        r = S.karsi_senaryo(_analiz())
        self.assertEqual(r["baskin"], "dep")
        self.assertEqual(r["baskin_ad"], "Beşiktaş")
        metin = " ".join(r["metin"])
        self.assertIn("Beşiktaş baskılı", metin)
        self.assertIn("Gaziantep FK tarafından atılma ihtimali", metin)
        self.assertIn("Gaziantep FK şimdi gol atarsa", metin)
        # ev golü senaryosunda Beşiktaş'ın kazanma ihtimali düşmeli
        self.assertLess(r["ev_golu_olursa"]["2"], r["simdi"]["2"])
        self.assertTrue(any("kontra tehlikesi" in u for u in r["uyarilar"]), r["uyarilar"])

    def test_tutarlilik_olasiliklar_toplami(self):
        r = S.karsi_senaryo(_analiz())
        for k in ("simdi", "ev_golu_olursa", "dep_golu_olursa"):
            self.assertAlmostEqual(r[k]["1"] + r[k]["X"] + r[k]["2"], 1.0, places=2)

    def test_dengeli_mac(self):
        r = S.karsi_senaryo(_analiz(sahip=50, sut=(5, 5), isabet=(2, 2), xg=(0.5, 0.5), kalan=(0.6, 0.6)))
        self.assertIsNone(r["baskin"])
        self.assertIn("dengeli", r["metin"][0])

    def test_canli_degilse_yok(self):
        self.assertIsNone(S.karsi_senaryo({"mac": "A - B"}))

    def test_garanti_kelimesi_yok(self):
        metin = " ".join(S.karsi_senaryo(_analiz())["metin"]).lower()
        for yasak in ("kesin", "banko", "%100"):
            self.assertNotIn(yasak, metin)
        self.assertIn("garantisi değildir", metin)       # yalnız "garanti değil" uyarısı olarak geçer


class TestRakip(unittest.TestCase):
    def test_rapor_ve_anahtarsiz_tarama(self):
        import rakip, tempfile
        from pathlib import Path
        eski = rakip.KLASOR
        rakip.KLASOR = Path(tempfile.mkdtemp())
        try:
            r = rakip.rapor()
            self.assertGreater(r["eksik_sayisi"], 0)
            self.assertTrue(any(o["ozellik"].startswith("Karşı senaryo") and o["bizde"] is True for o in r["ozellikler"]))
            self.assertFalse(rakip.tara(None, "x")["ok"])          # anahtar yoksa internete çıkmaz
        finally:
            rakip.KLASOR = eski


if __name__ == "__main__":
    unittest.main()
