import json
import tempfile
import unittest
from pathlib import Path

import model as M
import yari_sinama as Y


def _mac(i, lig, ev, dep, h, n):
    return {"fid": i, "ts": i, "lig": lig, "lig_ad": "L", "ev": ev, "dep": dep, "h": h, "n": n}


class TestYariSinama(unittest.TestCase):
    def setUp(self):
        self._eski, self._carpan = Y.VERI, M.IY_CARPAN
        Y.VERI = Path(tempfile.mkdtemp(prefix="yari_test_"))

    def tearDown(self):
        Y.VERI, M.IY_CARPAN = self._eski, self._carpan

    def test_temel_pay(self):
        self.assertAlmostEqual(Y.sabit_pay(), 0.409, places=3)

    def test_ilk_yari_agirlikli_veride_genel_pay_kanitlanir(self):
        # her maçta 3 golün 2'si ilk yarıda: gerçek pay ≈ %67, temel %41 → iyileşme kanıtlanmalı
        maclar = [_mac(i, 1, i % 20, (i + 7) % 20, 2, 3) for i in range(400)]
        s = Y.sina(maclar)
        self.assertEqual(s["genel_pay"]["karar"], "iyileşme kanıtlandı")
        d = Y.ayar_kaydet(s)
        self.assertTrue(d["kanitlandi"])
        self.assertEqual(M.IY_CARPAN, 1.3)                     # üst sınırda kesilir
        self.assertTrue((Y.VERI / "yari_ayar.json").exists())

    def test_rastgele_veride_degisiklik_yok(self):
        import random
        r = random.Random(1)
        maclar = []
        for i in range(300):
            n = r.randint(0, 5)
            h = sum(r.random() < 0.409 for _ in range(n))
            maclar.append(_mac(i, i % 3, i % 30, (i + 11) % 30, h, n))
        d = Y.ayar_kaydet(Y.sina(maclar))
        self.assertFalse(d["kanitlandi"])
        self.assertEqual(M.IY_CARPAN, 1.0)
        self.assertEqual(d["uygulanan_iy_payi"], d["model_iy_payi"])

    def test_carpan_paylari_dogru_ayarlar(self):
        M.IY_CARPAN = (0.45 * 1.15 * 48) / (0.55 * 0.85 * 45)
        pay = sum(M._dk_agirlik(t) for t in range(45)) / sum(M._dk_agirlik(t) for t in range(93))
        self.assertAlmostEqual(pay, 0.45, places=4)

    def test_dosya_okuma(self):
        k = Path(tempfile.mkdtemp(prefix="md_"))
        fx = {"fixture": {"id": 5, "timestamp": 1, "status": {"short": "FT"}}, "league": {"id": 9, "name": "L"},
              "teams": {"home": {"id": 1}, "away": {"id": 2}},
              "score": {"halftime": {"home": 1, "away": 0}, "fulltime": {"home": 2, "away": 1}}}
        (k / "5.json").write_text(json.dumps(fx), encoding="utf-8")
        (k / "6.json").write_text("bozuk", encoding="utf-8")
        m = Y.maclari_oku(k)
        self.assertEqual(len(m), 1)
        self.assertEqual((m[0]["h"], m[0]["n"]), (1, 3))
