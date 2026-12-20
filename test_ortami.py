"""Testler gerçek veriye (veri/ klasörü: sinyal karnesi, defter, kalibrasyon, sınama, önbellekler) dokunmasın diye
bütün modüllerin veri yollarını geçici, boş bir klasöre çevirir. kontrol.py testlerden önce çağırır.
Not: dosya adı test_ ile başlar ama içinde test yoktur (kontrol.py yalnızca TestCase sınıflarını çalıştırır)."""
from __future__ import annotations

import tempfile
from pathlib import Path


def kur() -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="macanalist_test_"))
    import kayit, kalibrasyon, hakem, gunluk, istatistik, on_kontrol, sinama, sampiyonlar, toto_program, yayin, oz_denetim, uyelik, tunel, pazarlama, kesif, yari_sinama, kombo
    kayit.KLASOR, kayit.DB, kayit._db = tmp, tmp / "sinyal_karnesi.db", None
    kalibrasyon.KLASOR, kalibrasyon.DOSYA, kalibrasyon.DB = tmp, tmp / "kalibrasyon.json", tmp / "sinyal_karnesi.db"
    hakem.KLASOR = tmp
    gunluk.VERI, gunluk.SISTEM_DOSYA = tmp, tmp / "sistem_kuponlar.json"
    istatistik.VERI = tmp
    on_kontrol.VERI = tmp
    sinama.VERI = tmp / "sinama.json"
    sampiyonlar.VERI = tmp
    toto_program.VERI = tmp / "toto.json"
    yayin.DOSYA = str(tmp / "yayinlanan.json")
    oz_denetim.DIZIN = str(tmp / "denetim")
    uyelik.KLASOR, uyelik.DB = tmp, tmp / "uyeler.db"
    tunel.KLASOR = tmp
    pazarlama.KLASOR = tmp
    kesif.KLASOR = tmp
    kombo.KLASOR = tmp
    yari_sinama.VERI = tmp
    import model
    model.IY_CARPAN = 1.0             # testler temel (ayarsız) modelle çalışır
    return tmp
