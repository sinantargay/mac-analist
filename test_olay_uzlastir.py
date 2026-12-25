"""Canlı maç yorumunun sayılarla çelişmemesi (2026-12-24 günlük denetiminde bulundu):
- Skora yansımayan gol olayı (API iptal edilen golü VAR kaydı olmadan bırakıyor) 'gol' gösterilmemeli
  ve '15 dakikada gol' sinyalini yanlışlıkla 'kazandı' yapmamalı.
- 2-0 öndeki takım için karşı senaryo 'maç dengeli' dememeli; istatistik yoksa bunu söylemeli.
- İlk yarıda gol olmuşken sinyal başlığı 'İlk yarıda gol olur' değil 'yeni gol' olmalı."""
import unittest

import analyzer
import gidisat
import kayit
import model as M
import senaryo as S

EV, DEP = 1, 2


def _olay(dk, takim, oyuncu, detay="Normal Goal", tip="Goal", yorum=None):
    return {"time": {"elapsed": dk, "extra": None}, "team": {"id": takim}, "player": {"name": oyuncu, "id": None},
            "type": tip, "detail": detay, "comments": yorum}


def _fx(skor, olaylar, iy=None):
    return {"teams": {"home": {"id": EV, "name": "Ev FK"}, "away": {"id": DEP, "name": "Deplasman SK"}},
            "goals": {"home": skor[0], "away": skor[1]}, "events": olaylar,
            "score": {"halftime": {"home": iy[0] if iy else None, "away": iy[1] if iy else None}}}


class TestSkorlaUzlastir(unittest.TestCase):
    def test_skora_yansimayan_gol_suphe(self):
        fx = _fx((0, 0), [_olay(9, DEP, None)])
        o = analyzer.olay_listesi(fx)
        self.assertEqual([x["tip"] for x in o], ["suphe"])
        self.assertTrue(o[0]["k"].startswith("s|"), "anahtar değişmeli; skor gelince gol olarak ayrıca uyarılır")

    def test_gercek_goller_degismez(self):
        fx = _fx((2, 0), [_olay(7, EV, "A"), _olay(9, EV, "B", "Own Goal")])
        self.assertEqual([x["tip"] for x in analyzer.olay_listesi(fx)], ["gol", "gol"])

    def test_fazla_olan_oyuncusuz_ve_son_gol(self):
        fx = _fx((1, 0), [_olay(10, EV, "A"), _olay(30, EV, None)])
        self.assertEqual([x["tip"] for x in analyzer.olay_listesi(fx)], ["gol", "suphe"])
        fx = _fx((1, 0), [_olay(10, EV, "A"), _olay(30, EV, "B")])
        self.assertEqual([x["tip"] for x in analyzer.olay_listesi(fx)], ["gol", "suphe"])

    def test_seri_penaltilar_sayilmaz(self):
        fx = _fx((1, 1), [_olay(20, EV, "A"), _olay(70, DEP, "B"),
                          _olay(120, EV, "C", "Penalty", yorum="Penalty Shootout")])
        self.assertEqual([x["tip"] for x in analyzer.olay_listesi(fx)], ["gol", "gol"])

    def test_son_olaylar_gol_yazmaz(self):
        fx = _fx((0, 0), [_olay(9, DEP, None)])
        satir = gidisat.son_olaylar(fx, 20, olay_listesi=analyzer.olay_listesi(fx))
        self.assertFalse(any("⚽ GOL" in s for s in satir), satir)
        self.assertTrue(any("skora yansımadı" in s for s in satir), satir)

    def test_gol_aralik_sinyali_hayalet_golle_kazanmaz(self):
        fx = _fx((0, 0), [_olay(40, DEP, None)])
        self.assertEqual(kayit.sonuc_hesapla({"tip": "gol_aralik", "bas": 34, "bit": 49}, fx), "kaybetti")
        fx = _fx((0, 1), [_olay(40, DEP, "X")])
        self.assertEqual(kayit.sonuc_hesapla({"tip": "gol_aralik", "bas": 34, "bit": 49}, fx), "kazandi")


def _canli(skor, dk=33, istatistik=False):
    sg = M.sonraki_gol(1.07, 0.79)
    c = {"dakika": dk, "skor": skor, "kalan_beklenen_gol": {"ev": 1.07, "dep": 0.79},
         "topa_sahip_olma_ev": None, "toplam_sut": {"ev": None, "dep": None},
         "isabetli_sut": {"ev": None, "dep": None}, "xg": {"ev": None, "dep": None}}
    if istatistik:
        c.update({"topa_sahip_olma_ev": 50, "toplam_sut": {"ev": 5, "dep": 5}, "isabetli_sut": {"ev": 2, "dep": 2},
                  "xg": {"ev": 0.5, "dep": 0.5}})
    return {"mac": "Ev FK - Deplasman SK", "canli": c, "sonraki_gol": sg}


class TestKarsiSenaryoMetni(unittest.TestCase):
    def test_istatistik_yoksa_dengeli_demez(self):
        metin = " ".join(S.karsi_senaryo(_canli("0-0"))["metin"])
        self.assertNotIn("dengeli", metin)
        self.assertIn("ölçülemiyor", metin)

    def test_onde_olan_takim_soylenir(self):
        r = S.karsi_senaryo(_canli("2-0"))
        metin = " ".join(r["metin"])
        self.assertIn("Skorda Ev FK önde (2-0)", metin)
        self.assertNotIn("maç dengeli", metin)
        self.assertGreater(r["simdi"]["1"], 0.8)

    def test_istatistik_dengeli_ve_skor_esit(self):
        metin = " ".join(S.karsi_senaryo(_canli("1-1", istatistik=True))["metin"])
        self.assertIn("dengeli", metin)
        self.assertNotIn("Skorda", metin)


class TestIlkYariSinyalBasligi(unittest.TestCase):
    """Sahte maçla (fixture 998, test_offline) tam analiz: ilk yarı 2-0 iken başlık 'yeni gol' olmalı."""

    def _analiz(self, skor, olaylar):
        from test_offline import SahteAPI

        class IlkYari(SahteAPI):
            def mac(self, fid):
                m = super().mac(fid)
                m["fixture"]["status"] = {"short": "1H", "elapsed": 30}
                m["goals"] = {"home": skor[0], "away": skor[1]}
                m["events"] = olaylar
                return m
        return analyzer.mac_analizi(IlkYari(), 998)

    def _iy(self, a):
        return next(s for s in a["sinyaller"] if s["anahtar"] == "iy_gol")

    def test_gol_olduysa_yeni_gol(self):
        a = self._analiz((2, 0), [_olay(7, 1, "A"), _olay(9, 1, "B")])
        s = self._iy(a)
        self.assertIn("yeni gol", s["baslik"])
        self.assertIn("İY 2.5 Üst", s["bilgi"])

    def test_golsuzse_eski_baslik(self):
        a = self._analiz((0, 0), [])
        self.assertTrue(self._iy(a)["baslik"].startswith("İlk yarıda gol olur"))


if __name__ == "__main__":
    unittest.main()
