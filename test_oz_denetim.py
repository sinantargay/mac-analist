import copy
import io
import time
import unittest
from contextlib import redirect_stdout

import analyzer
import oz_denetim as D
from test_offline import SahteAPI


def _analiz():
    s = SahteAPI()
    s.takim_oyunculari = lambda *a, **k: []
    with redirect_stdout(io.StringIO()):
        return analyzer.mac_analizi(s, 999)


class AnalizTutarliligi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = _analiz()

    def test_saglam_analizde_hata_yok(self):
        hatalar = [b for b in D.analiz_tutarliligi(self.a) if b["seviye"] == "hata"]
        self.assertEqual(hatalar, [], hatalar)

    def test_ters_etiketi_yakalar(self):
        a = copy.deepcopy(self.a)
        ev, dep = a["mac"].split(" - ", 1)
        a["zamanlama"]["sonraki_15"].update(ev=0.10, dep=0.30)
        s = next(x for x in a["sinyaller"] if x["anahtar"] == "gol_15")
        s["bilgi"] = f"Atarsa daha olası: {ev} (%75)"
        self.assertTrue(any(b["alan"] == "Etiket" for b in D.analiz_tutarliligi(a)))

    def test_esitlikte_taraf_secmeyi_yakalar(self):
        a = copy.deepcopy(self.a)
        ev, _ = a["mac"].split(" - ", 1)
        a["zamanlama"]["sonraki_15"].update(ev=0.30, dep=0.30)
        s = next(x for x in a["sinyaller"] if x["anahtar"] == "gol_15")
        s["bilgi"] = f"Atarsa daha olası: {ev} (%50)"
        self.assertGreaterEqual(sum(b["alan"] == "Etiket" for b in D.analiz_tutarliligi(a)), 2)

    def test_toplam_ve_monotonluk(self):
        a = copy.deepcopy(self.a)
        a["olasiliklar"]["1X2"]["1"] += 0.2
        a["olasiliklar"]["ust"]["2.5"] = 0.9
        alanlar = {b["alan"] for b in D.analiz_tutarliligi(a)}
        self.assertIn("1X2", alanlar)
        self.assertIn("Alt/Üst", alanlar)

    def test_renk_esigi(self):
        a = copy.deepcopy(self.a)
        s = a["sinyaller"][0]
        s["seviye"] = "yesil"; s["olasilik"] = 0.01
        self.assertTrue(any(b["alan"] == "Sinyal" for b in D.analiz_tutarliligi(a)))

    def test_canli_ters_model_uyarisi(self):
        a = copy.deepcopy(self.a)
        a["canli"].update(dakika=61, xg={"ev": 0.2, "dep": 1.97}, kalan_beklenen_gol={"ev": 0.59, "dep": 0.30})
        self.assertTrue(any(b["alan"] == "Canlı" for b in D.analiz_tutarliligi(a)))


class Diger(unittest.TestCase):
    def test_en_saglam(self):
        r = {"secimler": [{"mac": "A-B", "lig_id": 1, "olasilik": 0.80, "oran": 1.2},
                          {"mac": "C-D", "lig_id": 1, "olasilik": 0.70, "oran": 1.05}],
             "ozet": {"p_hepsi": 0.9}}
        m = " ".join(b["mesaj"] for b in D.en_saglam_tutarliligi(r))
        self.assertIn("aynı ligden", m)
        self.assertIn("< %75", m)
        self.assertIn("< 1.10", m)
        self.assertIn("çarpımı", m)

    def test_defter(self):
        simdi = time.time()
        eski = "2026-01-01T10:00:00+00:00"
        ks = [{"anahtar": "x", "kaynak": "k", "mac": "A-B", "baslik": "1", "durum": "bekliyor", "saat": eski},
              {"anahtar": "x", "kaynak": "k", "mac": "A-B", "baslik": "1", "durum": "bekliyor", "saat": eski}]
        ks += [{"anahtar": f"y{i}", "kaynak": "z", "p": 0.8, "durum": "kaybetti" if i < 15 else "kazandi"} for i in range(25)]
        alanlar = [b["alan"] for b in D.defter_kontrolu(ks, simdi)]
        self.assertIn("Defter", alanlar)
        self.assertIn("Kalibrasyon", alanlar)


if __name__ == "__main__":
    unittest.main()
