import unittest

import etiket as ET


class Etiket(unittest.TestCase):
    def test_esitlikte_taraf_secilmez(self):
        # Paderborn hatası: 0.59 – 0.59 iken ev sahibi "daha olası" yazılıyordu
        self.assertIsNone(ET.onde_olan("Paderborn", "Elversberg", 0.59, 0.59)[0])
        m = ET.atarsa_metni("Paderborn", "Elversberg", 0.59, 0.59)
        self.assertIn("iki taraf yakın", m)
        self.assertIn("Paderborn %50", m)
        self.assertIn("Elversberg %50", m)

    def test_yakin_degerde_taraf_secilmez(self):
        self.assertIsNone(ET.onde_olan("A", "B", 0.52, 0.48)[0])

    def test_belirgin_farkta_dogru_taraf(self):
        self.assertEqual(ET.onde_olan("A", "B", 0.41, 0.71)[0], "B")
        self.assertEqual(ET.onde_olan("A", "B", 0.71, 0.41)[0], "A")
        self.assertIn("B (%63)", ET.atarsa_metni("A", "B", 0.41, 0.71))

    def test_sifirda_cokmez(self):
        self.assertIsNone(ET.onde_olan("A", "B", 0, 0)[0])

    def test_en_olasi_yakin(self):
        t = ET.en_olasi({"1": 0.36, "X": 0.35, "2": 0.29}, {"1": "A", "X": "beraberlik", "2": "B"})
        self.assertIn("neredeyse eşit", t)
        t = ET.en_olasi({"1": 0.55, "X": 0.25, "2": 0.20}, {"1": "A", "X": "beraberlik", "2": "B"})
        self.assertEqual(t, "A (%55)")


if __name__ == "__main__":
    unittest.main()
