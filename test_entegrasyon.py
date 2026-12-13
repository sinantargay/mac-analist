"""Bağımsız denetimde bulunan hataların kalıcı testleri (geri gelmesinler)."""
import json
import tempfile
import unittest
from pathlib import Path

import analyzer as A
import gunluk as G
import model as M
import yarilar as Y


class DenetimBulgulari(unittest.TestCase):
    def test_1_int_durumu_canli_sayilir(self):
        mat = Y.yari_matrisleri(0.6, 0.5, "INT", 60, (2, 0), (1, 0))
        self.assertEqual(Y.yari_olasiligi(mat, {"pazar": "İY 1X2", "secim": "1", "cizgi": None}), 1.0)
        self.assertIsNone(Y.yari_matrisleri(0.6, 0.5, "INT", 60, (2, 0), None))
        mat2 = Y.yari_matrisleri(1.0, 0.8, "LIVE", 20, (1, 0), None)
        self.assertEqual(Y.yari_olasiligi(mat2, {"pazar": "İY Alt/Üst", "secim": "Üst", "cizgi": 0.5}), 1.0)

    def test_2_yari_kart_korner_gol_sayilmaz(self):
        def bet(ad, deger="Over 1.5"):
            return [{"bookmakers": [{"name": "T", "bets": [{"name": ad, "values": [{"value": deger, "odd": "1.90"}]}]}]}]
        for ad in ("Yellow Over/Under (1st Half)", "Over/Under Extra Time (1st Half)", "Total Corners (1st Half)",
                   "Home Team Total Goals(1st Half)"):
            self.assertEqual(A.oranlari_topla(bet(ad), False), [], ad)
        self.assertEqual(A.oranlari_topla(bet("Home Team  to Score in Both Halves", "Yes"), False), [])
        r = A.oranlari_topla(bet("Goals Over/Under First Half"), False)
        self.assertEqual((r[0]["pazar"], r[0]["secim"], r[0]["cizgi"]), ("İY Alt/Üst", "Üst", 1.5))

    def test_3_tam_cizgide_iade(self):
        fx = {"fixture": {"status": {"short": "FT"}}, "score": {"halftime": {"home": 0, "away": 0}, "fulltime": {"home": 1, "away": 0}}}
        self.assertEqual(Y.yari_sonuc({"pazar": "2Y Alt/Üst", "secim": "Üst", "cizgi": 1.0}, fx), "iade")

    def test_4_kesinlesmis_yari_pazari_tabloda_yok(self):
        m = M.skor_matrisi(0.4, 0.3, dixon_coles=False, mevcut=(1, 1))
        mat = Y.yari_matrisleri(0.4, 0.3, "2H", 70, (1, 1), (0, 0))
        t = A.oran_tablosu(m, {}, (1, 1), True, None, None, None, yari=mat, durum="2H", ht=(0, 0))
        pz = {g["pazar"] for g in t}
        self.assertNotIn("2Y KG", pz)              # 2. yarıda iki takım da attı: kesin
        self.assertNotIn("İki Yarıda Gol", pz)     # İY 0-0: kesin Yok
        self.assertIn("2Y 1X2", pz)

    def test_5_engel_grup_bazinda(self):
        eng = {"izinli": {("İY Alt/Üst", 0.5)}}
        self.assertFalse(G._engelli({"kural": {"pazar": "İY Alt/Üst", "secim": "Alt", "cizgi": 0.5}}, eng))
        self.assertTrue(G._engelli({"kural": {"pazar": "İY KG", "secim": "Yok", "cizgi": None}}, eng))
        self.assertTrue(G._engelli({"kural": {"pazar": "İY/MS", "secim": "1/1", "cizgi": None}}, eng))
        self.assertFalse(G._engelli({"kural": {"pazar": "1X2", "secim": "1", "cizgi": None}}, eng))
        self.assertEqual(G._grup_anahtari_metin("İY Alt/Üst 0.5 Üst"), ("İY Alt/Üst", 0.5))
        self.assertEqual(G._grup_anahtari_metin("2Y 1X2 1"), ("2Y 1X2", None))
        # 1X2 tipi: seçim bazında (denetim tekrar kontrolü)
        eng2 = {"izinli": {("İY 1X2", None, "1")}}
        self.assertFalse(G._engelli({"kural": {"pazar": "İY 1X2", "secim": "1", "cizgi": None}}, eng2))
        self.assertTrue(G._engelli({"kural": {"pazar": "İY 1X2", "secim": "X", "cizgi": None}}, eng2))

    def test_8_ayni_mac_farkli_tip(self):
        r = G._tekil_mac([{"fid": 5, "x": 1}, {"fid": "5", "x": 2}, {"fid": None, "fixture_id": 5, "x": 3}])
        self.assertEqual(len(r), 1)

    def test_9_gecersiz_ayak(self):
        with self.assertRaises(ValueError):
            G.sistem_hesapla([{"oran": 1.5}, {"olasilik": 0.5, "oran": 1.8}], 1)
        sis = G.sistem_hesapla([{"olasilik": .9, "oran": 1.5}] * 3, 2)
        self.assertGreaterEqual(G.yatirim_onerisi(sis, -500)["tutar"], 0)

    def test_iade_odemesi(self):
        with tempfile.TemporaryDirectory() as d:
            eski = G.SISTEM_DOSYA, G.VERI
            G.VERI, G.SISTEM_DOSYA = Path(d), Path(d) / "s.json"
            try:
                ay = [{"fid": i, "baslik": f"b{i}", "olasilik": .6, "oran": 2.0, "kural": {}} for i in (1, 2, 3)]
                G.sistem_kaydet(ay, 2, 10)
                tum = json.loads(G.SISTEM_DOSYA.read_text(encoding="utf-8"))
                for a, dr in zip(tum[0]["ayaklar"], ("kazandi", "iade", "kaybetti")):
                    a["durum"] = dr
                G.SISTEM_DOSYA.write_text(json.dumps(tum), encoding="utf-8")
                x = G.sistemleri_coz(None)[0]
                self.assertEqual(x["ozet"]["odeme"], 20.0)      # 2.0 × 1.0 × 10 TL
            finally:
                G.SISTEM_DOSYA, G.VERI = eski


class SizintiKurali(unittest.TestCase):
    def test_sizintili_sinama_kanit_sayilmaz(self):
        import sinama
        eski = sinama.yukle
        try:
            sinama.yukle = lambda: {"surpriz": {"kanitlandi": True, "karar": "kanıtlandı"}, "pazarlar": [{"pazar": "İY Alt/Üst 0.5 Üst", "n": 80, "karar": "güvenilir"}]}
            self.assertFalse(G.surpriz_kaniti()["kanitlandi"])
            self.assertIsNone(G.sinama_engeli())
            sinama.yukle = lambda: {"sizintisiz": True, "surpriz": {"kanitlandi": True, "karar": "kanıtlandı"}, "pazarlar": [{"pazar": "İY Alt/Üst 0.5 Üst", "n": 80, "karar": "güvenilir"}]}
            self.assertTrue(G.surpriz_kaniti()["kanitlandi"])
            self.assertEqual(G.sinama_engeli()["izinli"], {("İY Alt/Üst", 0.5)})
        finally:
            sinama.yukle = eski


if __name__ == "__main__":
    unittest.main()
