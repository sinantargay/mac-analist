"""Üyelik: kullanıcı hesapları, oturumlar, abonelikler ve kullanım sayacı.

Kapı iki durumda çalışır:
- COK_KULLANICI=1 (sunucuda): her istek giriş ve abonelik ister;
- İnternetten (🌍 tünel / vekil) gelen istekler: her zaman korunur. Bilgisayarın kendisinden açılan sayfa
  eskisi gibi girişsiz çalışır.
Bilgisayardan açılan ilk hesap (henüz yönetici yoksa) otomatik yönetici olur.

Güvenlik:
- Şifreler PBKDF2-SHA256 (600.000 tur, kullanıcıya özel tuz) ile saklanır, düz metin hiçbir yerde tutulmaz.
- Oturum çerezinin kendisi değil SHA-256 özeti veritabanına yazılır; veritabanı sızsa bile oturum çalınamaz.
- Art arda yanlış şifre denemesi e-posta ve IP başına sınırlanır.
- API anahtarları bu modülde yoktur; sunucunun .env / ortam değişkenlerinde kalır, kullanıcıya hiç gönderilmez.

Yönetim (sunucuda, komut satırından):
    python uyelik.py yonetici <eposta>              hesabı yönetici yapar (önce siteden kayıt olunmalı)
    python uyelik.py abonelik <eposta> <plan>       elle abonelik tanımlar (gunluk/haftalik/aylik/yillik)
    python uyelik.py liste                          üyeleri ve abonelik bitişlerini gösterir
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import config  # noqa: F401  (.env dosyasını ortam değişkenlerine yükler)

KLASOR = Path(__file__).parent / "veri"
DB = KLASOR / "uyeler.db"


def _bayrak(ad: str, vars: str = "0") -> bool:
    return os.getenv(ad, vars).strip().lower() in ("1", "evet", "true", "yes")


def cok_kullanici() -> bool:
    """Çok kullanıcılı mod açık mı (her istekte okunur; testler ortam değişkeniyle açıp kapatabilir)."""
    return _bayrak("COK_KULLANICI")


GUVENLI_CEREZ = _bayrak("GUVENLI_CEREZ")          # site HTTPS arkasındaysa 1 yapılmalı
CEREZ_ADI = "ma_oturum"
OTURUM_SURESI = 30 * 86400                          # 30 gün
SIFRE_TUR = 600_000
SIFRE_EN_AZ = 8
DENEME_SINIRI = 8                                   # 15 dakikada en fazla 8 hatalı giriş
DENEME_PENCERE = 15 * 60

# Planlar ve varsayılan fiyatlar (₺). Piyasa karşılaştırması (Aralık 2026, App Store / site fiyatları):
#   iTahmin: haftalık 249,99 · aylık 449,99 · yıllık 2.499,99 — BetterBet: haftalık 99,99 · aylık 229,99 — YZ Futbol Pro: aylık 299
#   Benzer analiz uygulamalarının ortalamasının biraz altı seçildi. Günlük için doğrudan piyasa fiyatı yok:
#   5 günlük ≈ 1 haftalık olacak şekilde ayarlandı (haftalığa yönlendirir). .env'de FIYAT_AYLIK=… ile değiştirilebilir.
PLANLAR = {
    "gunluk": {"ad": "Günlük", "gun": 1, "fiyat": 34.99},
    "haftalik": {"ad": "Haftalık", "gun": 7, "fiyat": 159.99},
    "aylik": {"ad": "Aylık", "gun": 30, "fiyat": 299.99, "one_cikan": True},
    "yillik": {"ad": "Yıllık", "gun": 365, "fiyat": 2299.99},
}
OZEL_DONEMLER = {"davet_odulu": "Davet ödülü"}       # satılmayan, ödül olarak verilen dönemler


def tl(x: float) -> str:
    """2299.99 -> '2.299,99 ₺'"""
    t = f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{t} ₺"


def plan_fiyati(kod: str) -> float:
    v = os.getenv(f"FIYAT_{kod.upper()}", "").strip().replace("₺", "").replace(" ", "")
    if v:
        try:
            return float(v.replace(".", "").replace(",", ".")) if "," in v else float(v)
        except ValueError:
            pass
    return float(PLANLAR[kod]["fiyat"])


def plan_listesi() -> list[dict]:
    out = []
    for k, p in PLANLAR.items():
        f = plan_fiyati(k)
        out.append({"kod": k, "ad": p["ad"], "gun": p["gun"], "fiyat_sayi": f, "fiyat": tl(f),
                    "gunluk_maliyet": tl(f / p["gun"]), "one_cikan": bool(p.get("one_cikan"))})
    return out


# Hoş geldin bonusu (yeni üyeye, API kotası düşünülerek sınırlı). Analiz hakkı = farklı maç sayısı:
# aynı maçı tekrar açmak (ya da sayfanın 30 sn'de bir yenilemesi) hak harcamaz.
def _sayi(ad: str, vars: int) -> int:
    try:
        return max(0, int(os.getenv(ad, str(vars))))
    except ValueError:
        return vars


def bonus_ayar() -> dict:
    return {"gun": _sayi("BONUS_GUN", 3), "analiz": _sayi("BONUS_ANALIZ", 10), "sohbet": _sayi("BONUS_SOHBET", 3),
            "davet_ek_analiz": _sayi("DAVET_EK_ANALIZ", 5), "davet_odul_gun": _sayi("DAVET_ODUL_GUN", 3),
            "api_yedek": _sayi("API_YEDEK", 40)}


# arayuz.py bağlar: API-Football'da bugün kalan istek hakkı (bilinmiyorsa None)
API_KALAN = lambda: None  # noqa: E731
ANALIZ_YOLLARI = {"/api/analiz", "/api/onyorum", "/api/istatistik"}     # bonus hakkı harcayan uçlar (maç başına)


def sohbet_gunluk_sinir() -> int:
    try:
        return max(0, int(os.getenv("SOHBET_GUNLUK_SINIR", "30")))
    except ValueError:
        return 30


class UyelikHatasi(ValueError):
    pass


# ------------------------------------------------------------------ veritabanı
_db: sqlite3.Connection | None = None
_db_yolu: Path | None = None
_kilit = threading.RLock()

SEMA = """
CREATE TABLE IF NOT EXISTS kullanici (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    eposta TEXT NOT NULL UNIQUE,
    sifre TEXT NOT NULL,
    rol TEXT NOT NULL DEFAULT 'uye',
    aktif INTEGER NOT NULL DEFAULT 1,
    olusturma REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS oturum (
    ozet TEXT PRIMARY KEY,
    kullanici_id INTEGER NOT NULL REFERENCES kullanici(id),
    olusturma REAL NOT NULL,
    bitis REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS abonelik (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kullanici_id INTEGER NOT NULL REFERENCES kullanici(id),
    plan TEXT NOT NULL,
    baslangic REAL NOT NULL,
    bitis REAL NOT NULL,
    kaynak TEXT NOT NULL,
    odeme_ref TEXT,
    olusturma REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS kullanim (
    kullanici_id INTEGER NOT NULL,
    gun TEXT NOT NULL,
    tur TEXT NOT NULL,
    sayi INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (kullanici_id, gun, tur)
);
CREATE TABLE IF NOT EXISTS deneme (
    kullanici_id INTEGER PRIMARY KEY,
    baslangic REAL NOT NULL,
    bitis REAL NOT NULL,
    kredi INTEGER NOT NULL,
    kullanilan INTEGER NOT NULL DEFAULT 0,
    ip_ozet TEXT
);
CREATE TABLE IF NOT EXISTS deneme_mac (
    kullanici_id INTEGER NOT NULL,
    fid INTEGER NOT NULL,
    zaman REAL NOT NULL,
    PRIMARY KEY (kullanici_id, fid)
);
CREATE TABLE IF NOT EXISTS profil (
    kullanici_id INTEGER PRIMARY KEY REFERENCES kullanici(id),
    ad_soyad TEXT,
    gorunen_ad TEXT,
    telefon TEXT,
    sehir TEXT,
    favori_takim TEXT,
    dogum_yili INTEGER,
    pazarlama_izni INTEGER NOT NULL DEFAULT 0,
    pazarlama_izni_zaman REAL,
    yas_onay_zaman REAL,
    guncelleme REAL
);
CREATE INDEX IF NOT EXISTS ix_abonelik_kullanici ON abonelik(kullanici_id, bitis);
CREATE INDEX IF NOT EXISTS ix_oturum_kullanici ON oturum(kullanici_id);
"""


def db() -> sqlite3.Connection:
    """Tek bağlantı, kilitle korunur (test_ortami DB yolunu değiştirirse yeniden açılır)."""
    global _db, _db_yolu
    with _kilit:
        if _db is None or _db_yolu != DB:
            if _db is not None:
                _db.close()
            Path(DB).parent.mkdir(parents=True, exist_ok=True)
            _db = sqlite3.connect(str(DB), check_same_thread=False, timeout=15)
            _db.row_factory = sqlite3.Row
            _db.execute("PRAGMA journal_mode=WAL")
            _db.execute("PRAGMA secure_delete=ON")         # silinen kişisel bilginin üzerine yazılır (diskte iz kalmaz)
            _db.executescript(SEMA)
            sutunlar = {r[1] for r in _db.execute("PRAGMA table_info(kullanici)")}
            if "davet_kodu" not in sutunlar:                 # eski veritabanı: davet sütunlarını ekle
                _db.execute("ALTER TABLE kullanici ADD COLUMN davet_kodu TEXT")
            if "davet_eden" not in sutunlar:
                _db.execute("ALTER TABLE kullanici ADD COLUMN davet_eden INTEGER")
            _db.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_davet_kodu ON kullanici(davet_kodu)")
            _db.commit()
            _db_yolu = DB
        return _db


# ------------------------------------------------------------------ şifre
def sifre_ozeti(sifre: str, tuz: bytes | None = None, tur: int | None = None) -> str:
    tur = tur or SIFRE_TUR
    tuz = tuz or secrets.token_bytes(16)
    o = hashlib.pbkdf2_hmac("sha256", sifre.encode("utf-8"), tuz, tur)
    return f"pbkdf2_sha256${tur}${tuz.hex()}${o.hex()}"


def sifre_dogru(sifre: str, kayitli: str) -> bool:
    try:
        alg, tur, tuz, ozet = kayitli.split("$")
        if alg != "pbkdf2_sha256":
            return False
        o = hashlib.pbkdf2_hmac("sha256", sifre.encode("utf-8"), bytes.fromhex(tuz), int(tur))
        return hmac.compare_digest(o.hex(), ozet)
    except (ValueError, TypeError):
        return False


_EPOSTA = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")


def eposta_duzelt(eposta: str) -> str:
    e = (eposta or "").strip().lower()
    if len(e) > 254 or not _EPOSTA.match(e):
        raise UyelikHatasi("Geçerli bir e-posta adresi girin.")
    return e


def _sifre_kontrol(sifre: str):
    if not isinstance(sifre, str) or len(sifre) < SIFRE_EN_AZ:
        raise UyelikHatasi(f"Şifre en az {SIFRE_EN_AZ} karakter olmalı.")
    if len(sifre) > 256:
        raise UyelikHatasi("Şifre çok uzun.")


# ------------------------------------------------------------------ hatalı giriş sınırı (bellekte)
_denemeler: dict[str, list[float]] = {}


def _deneme_engelli(anahtar: str) -> bool:
    simdi = time.time()
    with _kilit:
        l = [t for t in _denemeler.get(anahtar, []) if simdi - t < DENEME_PENCERE]
        _denemeler[anahtar] = l
        return len(l) >= DENEME_SINIRI


def _deneme_yaz(anahtar: str):
    with _kilit:
        _denemeler.setdefault(anahtar, []).append(time.time())


def _deneme_sifirla(anahtar: str):
    with _kilit:
        _denemeler.pop(anahtar, None)


# ------------------------------------------------------------------ hesap ve oturum
def _ip_ozeti(ip: str) -> str | None:
    """Aynı yerden tekrar tekrar bonus alınmasın diye IP'nin kendisi değil tuzlu özeti saklanır."""
    if not ip:
        return None
    return hashlib.sha256(("macanalist|" + ip).encode()).hexdigest()[:32]


def _yeni_davet_kodu() -> str:
    alfabe = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"            # karışan harfler (0/O, 1/I) yok
    return "".join(secrets.choice(alfabe) for _ in range(6))


def davet_kodu(kid: int) -> str:
    with _kilit:
        r = db().execute("SELECT davet_kodu FROM kullanici WHERE id = ?", (kid,)).fetchone()
        if r and r["davet_kodu"]:
            return r["davet_kodu"]
        for _ in range(20):
            kod = _yeni_davet_kodu()
            try:
                db().execute("UPDATE kullanici SET davet_kodu = ? WHERE id = ?", (kod, kid))
                db().commit()
                return kod
            except sqlite3.IntegrityError:
                continue
    raise UyelikHatasi("Davet kodu üretilemedi.")


def kayit_ol(eposta: str, sifre: str, ilk_yonetici: bool = False, ip: str = "", davet: str | None = None,
             simdi: float | None = None, yas_onay: bool | None = None, pazarlama_izni: bool = False) -> dict:
    """ilk_yonetici=True yalnız bilgisayarın kendisinden yapılan kayıtta verilir: henüz yönetici yoksa bu hesap yönetici olur.
    Yeni üyeye hoş geldin bonusu verilir (aynı yerden 30 gün içinde ikinci kez verilmez). Davet koduyla gelen ek analiz kazanır."""
    e = eposta_duzelt(eposta)
    _sifre_kontrol(sifre)
    if yas_onay is False:                   # siteden kayıtta zorunlu (None: komut satırı / testler)
        raise UyelikHatasi("Kayıt için 18 yaşından büyük olduğunuzu onaylamanız gerekir.")
    ozet = sifre_ozeti(sifre)               # yavaş işlem kilit dışında
    simdi = time.time() if simdi is None else simdi
    b = bonus_ayar()
    with _kilit:
        rol = "uye"
        if ilk_yonetici and not db().execute("SELECT 1 FROM kullanici WHERE rol = 'yonetici' LIMIT 1").fetchone():
            rol = "yonetici"
        davet_eden = None
        if davet:
            r = db().execute("SELECT id FROM kullanici WHERE davet_kodu = ?", (davet.strip().upper()[:12],)).fetchone()
            davet_eden = r["id"] if r else None
        try:
            c = db().execute("INSERT INTO kullanici (eposta, sifre, rol, olusturma, davet_eden) VALUES (?, ?, ?, ?, ?)",
                             (e, ozet, rol, simdi, davet_eden))
        except sqlite3.IntegrityError:
            raise UyelikHatasi("Bu e-posta ile zaten bir hesap var. Giriş yapın.") from None
        kid = c.lastrowid
        db().execute("INSERT INTO profil (kullanici_id, pazarlama_izni, pazarlama_izni_zaman, yas_onay_zaman, guncelleme) "
                     "VALUES (?, ?, ?, ?, ?)", (kid, int(bool(pazarlama_izni)), simdi if pazarlama_izni else None,
                                                simdi if yas_onay else None, simdi))
        if rol == "uye" and b["gun"] and b["analiz"]:
            ipo = _ip_ozeti(ip)
            tekrar = ipo and db().execute("SELECT 1 FROM deneme WHERE ip_ozet = ? AND baslangic > ? LIMIT 1",
                                          (ipo, simdi - 30 * 86400)).fetchone()
            if not tekrar:
                kredi = b["analiz"] + (b["davet_ek_analiz"] if davet_eden else 0)
                db().execute("INSERT INTO deneme (kullanici_id, baslangic, bitis, kredi, ip_ozet) VALUES (?, ?, ?, ?, ?)",
                             (kid, simdi, simdi + b["gun"] * 86400, kredi, ipo))
        db().commit()
    davet_kodu(kid)
    return kullanici(kid)


def _oturum_ac(kid: int) -> str:
    belirtec = secrets.token_urlsafe(32)
    simdi = time.time()
    with _kilit:
        db().execute("INSERT INTO oturum (ozet, kullanici_id, olusturma, bitis) VALUES (?, ?, ?, ?)",
                     (_belirtec_ozeti(belirtec), kid, simdi, simdi + OTURUM_SURESI))
        db().execute("DELETE FROM oturum WHERE bitis < ?", (simdi,))
        db().commit()
    return belirtec


def _belirtec_ozeti(belirtec: str) -> str:
    return hashlib.sha256(belirtec.encode("utf-8")).hexdigest()


def giris(eposta: str, sifre: str, ip: str = "") -> str:
    """Doğruysa yeni oturum belirteci döndürür (çereze yazılır)."""
    try:
        e = eposta_duzelt(eposta)
    except UyelikHatasi:
        raise UyelikHatasi("E-posta ya da şifre hatalı.") from None
    anahtarlar = [f"e:{e}", f"ip:{ip}"] if ip else [f"e:{e}"]
    if any(_deneme_engelli(a) for a in anahtarlar):
        raise UyelikHatasi("Çok fazla hatalı deneme. 15 dakika sonra tekrar deneyin.")
    with _kilit:
        r = db().execute("SELECT id, sifre, aktif FROM kullanici WHERE eposta = ?", (e,)).fetchone()
    # hesap yoksa da aynı süre harcansın (e-postanın kayıtlı olup olmadığı zamanlamadan anlaşılmasın)
    dogru = sifre_dogru(sifre or "", r["sifre"]) if r else (sifre_dogru(sifre or "", _SAHTE_OZET) and False)
    if not r or not dogru:
        for a in anahtarlar:
            _deneme_yaz(a)
        raise UyelikHatasi("E-posta ya da şifre hatalı.")
    if not r["aktif"]:
        raise UyelikHatasi("Bu hesap kapatılmış.")
    _deneme_sifirla(f"e:{e}")
    return _oturum_ac(r["id"])


_SAHTE_OZET = sifre_ozeti("sahte-hesap-yok", b"\0" * 16)


def oturum_kullanici(belirtec: str | None) -> dict | None:
    if not belirtec or len(belirtec) > 200:
        return None
    with _kilit:
        r = db().execute(
            "SELECT k.id FROM oturum o JOIN kullanici k ON k.id = o.kullanici_id "
            "WHERE o.ozet = ? AND o.bitis > ? AND k.aktif = 1", (_belirtec_ozeti(belirtec), time.time())).fetchone()
    return kullanici(r["id"]) if r else None


def cikis(belirtec: str | None):
    if not belirtec:
        return
    with _kilit:
        db().execute("DELETE FROM oturum WHERE ozet = ?", (_belirtec_ozeti(belirtec),))
        db().commit()


def kullanici(kid: int) -> dict | None:
    with _kilit:
        r = db().execute("SELECT id, eposta, rol, aktif, olusturma, davet_kodu, davet_eden FROM kullanici WHERE id = ?",
                         (kid,)).fetchone()
    return dict(r) if r else None


def kullanici_eposta(eposta: str) -> dict | None:
    with _kilit:
        r = db().execute("SELECT id FROM kullanici WHERE eposta = ?", (eposta_duzelt(eposta),)).fetchone()
    return kullanici(r["id"]) if r else None


def yonetici_yap(eposta: str) -> dict:
    k = kullanici_eposta(eposta)
    if not k:
        raise UyelikHatasi("Bu e-posta ile kayıtlı hesap yok; önce siteden kayıt olun.")
    with _kilit:
        db().execute("UPDATE kullanici SET rol = 'yonetici' WHERE id = ?", (k["id"],))
        db().commit()
    return kullanici(k["id"])


# ------------------------------------------------------------------ profil ve hesap
PROFIL_ALANLARI = ("ad_soyad", "gorunen_ad", "telefon", "sehir", "favori_takim", "dogum_yili", "pazarlama_izni")
_TELEFON = re.compile(r"^\+?[0-9 ()-]{10,20}$")


def profil(kid: int) -> dict:
    with _kilit:
        r = db().execute("SELECT * FROM profil WHERE kullanici_id = ?", (kid,)).fetchone()
    if not r:
        return {a: None for a in PROFIL_ALANLARI} | {"pazarlama_izni": False}
    d = dict(r)
    d.pop("kullanici_id", None)
    d["pazarlama_izni"] = bool(d["pazarlama_izni"])
    return d


def profil_guncelle(kid: int, alanlar: dict, simdi: float | None = None) -> dict:
    """Yalnız bilinen alanlar; her alan doğrulanır. Boş metin alanı siler."""
    simdi = time.time() if simdi is None else simdi
    temiz: dict = {}
    for ad in PROFIL_ALANLARI:
        if ad not in alanlar:
            continue
        v = alanlar[ad]
        if ad == "pazarlama_izni":
            temiz[ad] = int(bool(v))
            continue
        if ad == "dogum_yili":
            if v in (None, ""):
                temiz[ad] = None
                continue
            try:
                y = int(v)
            except (TypeError, ValueError):
                raise UyelikHatasi("Doğum yılı sayı olmalı.") from None
            if not 1900 <= y <= date.today().year:
                raise UyelikHatasi("Doğum yılı geçersiz.")
            if date.today().year - y < 18:
                raise UyelikHatasi("Maç Analist 18 yaşından büyükler içindir.")
            temiz[ad] = y
            continue
        v = ("" if v is None else str(v)).strip()
        if len(v) > 80:
            raise UyelikHatasi("Alan en fazla 80 karakter olabilir.")
        if ad == "telefon" and v and not _TELEFON.match(v):
            raise UyelikHatasi("Telefon numarası geçersiz (ör. 0532 123 45 67).")
        if ad == "gorunen_ad" and v and len(v) < 2:
            raise UyelikHatasi("Görünen ad en az 2 karakter olmalı.")
        temiz[ad] = v or None
    with _kilit:
        if not db().execute("SELECT 1 FROM profil WHERE kullanici_id = ?", (kid,)).fetchone():
            db().execute("INSERT INTO profil (kullanici_id, guncelleme) VALUES (?, ?)", (kid, simdi))
        if temiz:
            if "pazarlama_izni" in temiz:
                onceki = db().execute("SELECT pazarlama_izni FROM profil WHERE kullanici_id = ?", (kid,)).fetchone()[0]
                if temiz["pazarlama_izni"] != onceki:           # izin veriliş / geri alınış zamanı kayda geçer
                    temiz["pazarlama_izni_zaman"] = simdi
            temiz["guncelleme"] = simdi
            db().execute(f"UPDATE profil SET {', '.join(f'{a} = ?' for a in temiz)} WHERE kullanici_id = ?",
                         (*temiz.values(), kid))
        db().commit()
    return profil(kid)


def sifre_degistir(kid: int, eski: str, yeni: str) -> str:
    """Eski şifre doğruysa değiştirir, bütün oturumları kapatır ve bu cihaz için yeni oturum açar."""
    _sifre_kontrol(yeni)
    with _kilit:
        r = db().execute("SELECT sifre FROM kullanici WHERE id = ?", (kid,)).fetchone()
    if not r or not sifre_dogru(eski or "", r["sifre"]):
        raise UyelikHatasi("Mevcut şifre hatalı.")
    if eski == yeni:
        raise UyelikHatasi("Yeni şifre eskisiyle aynı olamaz.")
    ozet = sifre_ozeti(yeni)
    with _kilit:
        db().execute("UPDATE kullanici SET sifre = ? WHERE id = ?", (ozet, kid))
        db().execute("DELETE FROM oturum WHERE kullanici_id = ?", (kid,))
        db().commit()
    return _oturum_ac(kid)


def oturum_sayisi(kid: int) -> int:
    with _kilit:
        return db().execute("SELECT COUNT(*) FROM oturum WHERE kullanici_id = ? AND bitis > ?",
                            (kid, time.time())).fetchone()[0]


def diger_oturumlari_kapat(kid: int, bu_belirtec: str | None) -> int:
    with _kilit:
        c = db().execute("DELETE FROM oturum WHERE kullanici_id = ? AND ozet != ?",
                         (kid, _belirtec_ozeti(bu_belirtec or "")))
        db().commit()
        return c.rowcount


def hesap_kapat(kid: int, sifre: str) -> None:
    """Üyenin isteğiyle hesabı kapatır: kişisel bilgiler silinir, e-posta anonimleşir, oturumlar kapanır.
    Abonelik kayıtları (muhasebe) kişiyle bağı koparılmış olarak kalır."""
    with _kilit:
        r = db().execute("SELECT sifre, rol FROM kullanici WHERE id = ?", (kid,)).fetchone()
    if not r or not sifre_dogru(sifre or "", r["sifre"]):
        raise UyelikHatasi("Şifre hatalı.")
    if r["rol"] == "yonetici":
        raise UyelikHatasi("Yönetici hesabı buradan kapatılamaz.")
    with _kilit:
        db().execute("UPDATE kullanici SET eposta = ?, sifre = ?, aktif = 0, davet_kodu = NULL WHERE id = ?",
                     (f"silindi-{kid}@silindi.invalid", sifre_ozeti(secrets.token_urlsafe(24)), kid))
        db().execute("DELETE FROM profil WHERE kullanici_id = ?", (kid,))
        db().execute("DELETE FROM oturum WHERE kullanici_id = ?", (kid,))
        db().execute("UPDATE deneme SET ip_ozet = NULL WHERE kullanici_id = ?", (kid,))
        db().commit()
        db().execute("PRAGMA wal_checkpoint(TRUNCATE)")    # günlük dosyasındaki eski kopyalar da temizlensin


def abonelik_gecmisi(kid: int) -> list[dict]:
    with _kilit:
        rs = db().execute("SELECT plan, baslangic, bitis, kaynak, olusturma FROM abonelik WHERE kullanici_id = ? "
                          "ORDER BY baslangic DESC LIMIT 50", (kid,)).fetchall()
    f = lambda t: datetime.fromtimestamp(t).strftime("%d.%m.%Y")  # noqa: E731
    return [{"plan": PLANLAR.get(r["plan"], {}).get("ad") or OZEL_DONEMLER.get(r["plan"], r["plan"]),
             "baslangic": f(r["baslangic"]), "bitis": f(r["bitis"]),
             "kaynak": {"elle": "Ödeme (elle)", "odeme": "Ödeme", "davet": "Davet ödülü"}.get(r["kaynak"], r["kaynak"]),
             "fiyat": tl(plan_fiyati(r["plan"])) if r["plan"] in PLANLAR else "–"} for r in rs]


def hesap_ozeti(k: dict) -> dict:
    """Hesabım sayfası: hesap, profil, abonelik, deneme, davet ve güvenlik bilgileri."""
    kid = k["id"]
    with _kilit:
        davetli = db().execute("SELECT COUNT(*) FROM kullanici WHERE davet_eden = ?", (kid,)).fetchone()[0]
        odul = db().execute("SELECT COUNT(*) FROM abonelik WHERE kullanici_id = ? AND kaynak = 'davet'", (kid,)).fetchone()[0]
    return {"hesap": {"eposta": k["eposta"], "kayit": datetime.fromtimestamp(k["olusturma"]).strftime("%d.%m.%Y"),
                      "yonetici": k.get("rol") == "yonetici", "erisim": erisim_durumu(k)},
            "profil": profil(kid), "abonelik": aktif_abonelik(kid), "gecmis": abonelik_gecmisi(kid),
            "deneme": deneme(kid), "kullanim_bugun": kullanim(kid), "sohbet_sinir": sohbet_gunluk_sinir(),
            "davet": {"kod": davet_kodu(kid), "davet_edilen": davetli, "odul_sayisi": odul,
                      "ek_analiz": bonus_ayar()["davet_ek_analiz"], "odul_gun": bonus_ayar()["davet_odul_gun"]},
            "oturum_sayisi": oturum_sayisi(kid), "planlar": plan_listesi()}


# ------------------------------------------------------------------ abonelik
def abonelik_ekle(kid: int, plan: str, kaynak: str = "elle", odeme_ref: str | None = None,
                  simdi: float | None = None) -> dict:
    """Yeni dönem, varsa aktif aboneliğin bitişinden başlar (erken yenileyen gün kaybetmez)."""
    if plan not in PLANLAR:
        raise UyelikHatasi(f"Bilinmeyen plan: {plan}. Planlar: {', '.join(PLANLAR)}")
    simdi = time.time() if simdi is None else simdi
    with _kilit:
        ilk = not db().execute("SELECT 1 FROM abonelik WHERE kullanici_id = ? AND plan IN (%s) LIMIT 1"
                               % ",".join("?" * len(PLANLAR)), (kid, *PLANLAR)).fetchone()
        a = _donem_ekle(kid, plan, PLANLAR[plan]["gun"], kaynak, odeme_ref, simdi)
        if ilk and not a.get("_zaten"):                       # ilk aboneliğinde davet edene ödül
            r = db().execute("SELECT davet_eden FROM kullanici WHERE id = ?", (kid,)).fetchone()
            g = bonus_ayar()["davet_odul_gun"]
            if r and r["davet_eden"] and g:
                _donem_ekle(r["davet_eden"], "davet_odulu", g, "davet", f"davet:{kid}", simdi)
        a.pop("_zaten", None)
        return a


def _donem_ekle(kid: int, plan: str, gun: int, kaynak: str, odeme_ref: str | None, simdi: float) -> dict:
    with _kilit:
        if odeme_ref:
            var = db().execute("SELECT id FROM abonelik WHERE odeme_ref = ?", (odeme_ref,)).fetchone()
            if var:                                   # aynı ödeme iki kez işlenmesin
                return {**dict(db().execute("SELECT * FROM abonelik WHERE id = ?", (var["id"],)).fetchone()), "_zaten": True}
        son = db().execute("SELECT MAX(bitis) m FROM abonelik WHERE kullanici_id = ?", (kid,)).fetchone()["m"]
        bas = max(simdi, son or 0)
        bit = bas + gun * 86400
        c = db().execute("INSERT INTO abonelik (kullanici_id, plan, baslangic, bitis, kaynak, odeme_ref, olusturma) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?)", (kid, plan, bas, bit, kaynak, odeme_ref, simdi))
        db().commit()
        return dict(db().execute("SELECT * FROM abonelik WHERE id = ?", (c.lastrowid,)).fetchone())


def aktif_abonelik(kid: int, simdi: float | None = None) -> dict | None:
    """Şu an geçerli abonelik; zincirlenmiş dönemlerde bitiş en son dönemin bitişidir."""
    simdi = time.time() if simdi is None else simdi
    with _kilit:
        r = db().execute("SELECT plan, baslangic, bitis FROM abonelik WHERE kullanici_id = ? AND baslangic <= ? "
                         "AND bitis > ? ORDER BY bitis DESC LIMIT 1", (kid, simdi, simdi)).fetchone()
        if not r:
            return None
        son = db().execute("SELECT MAX(bitis) m FROM abonelik WHERE kullanici_id = ?", (kid,)).fetchone()["m"]
    return {"plan": r["plan"], "plan_ad": PLANLAR.get(r["plan"], {}).get("ad") or OZEL_DONEMLER.get(r["plan"], r["plan"]),
            "bitis": max(r["bitis"], son or 0),
            "bitis_metin": datetime.fromtimestamp(max(r["bitis"], son or 0)).strftime("%d.%m.%Y %H:%M")}


def deneme(kid: int, simdi: float | None = None) -> dict | None:
    """Hoş geldin bonusu (varsa): kalan gün/analiz; süresi bittiyse aktif=False."""
    simdi = time.time() if simdi is None else simdi
    with _kilit:
        r = db().execute("SELECT * FROM deneme WHERE kullanici_id = ?", (kid,)).fetchone()
    if not r:
        return None
    kalan = max(0, r["kredi"] - r["kullanilan"])
    return {"aktif": r["bitis"] > simdi, "kalan_analiz": kalan, "toplam_analiz": r["kredi"],
            "bitis": r["bitis"], "bitis_metin": datetime.fromtimestamp(r["bitis"]).strftime("%d.%m.%Y %H:%M"),
            "kalan_saat": max(0, round((r["bitis"] - simdi) / 3600))}


def erisim_durumu(k: dict | None, simdi: float | None = None) -> str | None:
    """'yonetici' | 'abone' | 'deneme' | None"""
    if not k:
        return None
    if k.get("rol") == "yonetici":
        return "yonetici"
    if aktif_abonelik(k["id"], simdi):
        return "abone"
    d = deneme(k["id"], simdi)
    if d and d["aktif"]:
        return "deneme"
    return None


def erisim_var(k: dict | None) -> bool:
    return erisim_durumu(k) is not None


def deneme_harca(kid: int, fid: int, simdi: float | None = None) -> bool:
    """Bonus üyesi bir maçın analizini açıyor: daha önce açtığı maçsa ücretsiz, değilse 1 hak düşer."""
    simdi = time.time() if simdi is None else simdi
    with _kilit:
        if db().execute("SELECT 1 FROM deneme_mac WHERE kullanici_id = ? AND fid = ?", (kid, fid)).fetchone():
            return True
        r = db().execute("SELECT kredi, kullanilan, bitis FROM deneme WHERE kullanici_id = ?", (kid,)).fetchone()
        if not r or r["bitis"] <= simdi or r["kullanilan"] >= r["kredi"]:
            return False
        db().execute("INSERT INTO deneme_mac (kullanici_id, fid, zaman) VALUES (?, ?, ?)", (kid, fid, simdi))
        db().execute("UPDATE deneme SET kullanilan = kullanilan + 1 WHERE kullanici_id = ?", (kid,))
        db().commit()
        return True


def api_kotasi_dar() -> bool:
    """API-Football'da bugün kalan istek, yönetici ve abonelere ayrılan yedeğin altına indi mi?"""
    try:
        k = API_KALAN()
        return k is not None and int(k) < bonus_ayar()["api_yedek"]
    except (TypeError, ValueError):
        return False


def deneme_karari(yol: str, sorgu: dict, k: dict | None) -> tuple[int, str] | None:
    """erisim_karari geçtikten sonra arayuz.py çağırır: bonus üyesinin analiz hakkını düşer (yan etkili)."""
    if not k or erisim_durumu(k) != "deneme":
        return None
    if api_kotasi_dar():
        return 402, ("Ücretsiz deneme kotası bugünlük doldu (veri sağlayıcımızın günlük sınırı). "
                     "Abonelikle hemen devam edebilir ya da yarın tekrar deneyebilirsiniz.")
    if yol in ANALIZ_YOLLARI:
        try:
            fid = int(sorgu.get("id") or 0)
        except ValueError:
            fid = 0
        if fid and not deneme_harca(k["id"], fid):
            return 402, "Ücretsiz analiz hakkınız bitti. Abonelikle bütün maçların analizine sınırsız erişin."
    return None


# ------------------------------------------------------------------ kullanım sayacı
def kullanim_yaz(kid: int, tur: str, gun: str | None = None) -> int:
    gun = gun or date.today().isoformat()
    with _kilit:
        db().execute("INSERT INTO kullanim (kullanici_id, gun, tur, sayi) VALUES (?, ?, ?, 1) "
                     "ON CONFLICT(kullanici_id, gun, tur) DO UPDATE SET sayi = sayi + 1", (kid, gun, tur))
        db().commit()
        return db().execute("SELECT sayi FROM kullanim WHERE kullanici_id = ? AND gun = ? AND tur = ?",
                            (kid, gun, tur)).fetchone()["sayi"]


def kullanim(kid: int, gun: str | None = None) -> dict:
    gun = gun or date.today().isoformat()
    with _kilit:
        rs = db().execute("SELECT tur, sayi FROM kullanim WHERE kullanici_id = ? AND gun = ?", (kid, gun)).fetchall()
    return {r["tur"]: r["sayi"] for r in rs}


def sohbet_hakki_var(k: dict, tur: str = "sohbet") -> bool:
    if k.get("rol") == "yonetici":
        return True
    sinir = sohbet_gunluk_sinir() if aktif_abonelik(k["id"]) else bonus_ayar()["sohbet"]
    return kullanim(k["id"]).get(tur, 0) < sinir


# ------------------------------------------------------------------ erişim kararı (arayuz.py kullanır)
ACIK_YOLLAR = {"/giris", "/uye.js", "/tanitim", "/api/tanitim", "/reklam.js", "/api/reklam", "/api/tunel/nabiz", "/icon.png", "/icon-192.png", "/manifest.json",
               "/api/uye/kayit", "/api/uye/giris", "/api/uye/cikis", "/api/uye/ben", "/api/uye/planlar"}
# Yalnız yönetici: anahtar değişikliği ve ortak dosyalara yazan işlemler (kullanıcıya özel kayıt sonraki adımda)
YONETICI_POST = {"/api/ayarlar", "/api/tunel/ac", "/api/tunel/kapat", "/api/toto/program", "/api/toto/resmi", "/api/toto/mac", "/api/toto/oyna",
                 "/api/toto/guncelle", "/api/sistem/kaydet", "/api/kupon/kaydet"}
# Giriş ister ama abonelik istemez: üyenin kendi hesabı
UYE_YOLLARI = {"/hesabim", "/api/uye/profil", "/api/uye/sifre", "/api/uye/oturumlar", "/api/uye/hesap_kapat"}
# Kişisel kayıtlar (sahibinin kuponları): kullanıcıya özel kayıt gelene kadar yalnız yönetici
YONETICI_GET = {"/api/kupon/liste", "/api/sistem/liste", "/api/tunel"}
# Claude API'sini harcayan uçlar ve sayaçtaki adları; hepsine aynı günlük sınır uygulanır
CLAUDE_YOLLARI = {"/api/sohbet": "sohbet", "/api/iddaa_oku": "goruntu"}
# API kotası harcayan elle tetiklemeler: yalnız yönetici (abonelerin istekleri önbellekten karşılanır)
PAHALI_PARAMETRE = {"zorla": "1", "calistir": "1", "baslat": "1", "hazirla": "1"}


def erisim_karari(yontem: str, yol: str, sorgu: dict, k: dict | None,
                  korumali: bool | None = None) -> tuple[int, str] | None:
    """None = geçebilir. Aksi halde (HTTP kodu, mesaj).
    401 giriş gerekli · 402 abonelik gerekli · 403 yetki yok · 429 günlük sınır.
    korumali: bu istek kapıdan geçmeli mi (çok kullanıcılı mod ya da internetten gelen istek)."""
    if korumali is None:
        korumali = cok_kullanici()
    if not korumali or yol in ACIK_YOLLAR:
        return None
    if k is None:
        return 401, "Devam etmek için giriş yapın."
    yonetici = k.get("rol") == "yonetici"
    if yol in UYE_YOLLARI:
        return None
    if yontem == "POST" and yol in YONETICI_POST and not yonetici:
        return 403, "Bu işlem şimdilik yalnızca yönetici hesabına açık."
    if (yol == "/yonetim" or yol.startswith("/yonetim/") or yol.startswith("/api/yonetim")) and not yonetici:
        return 403, "Yönetim paneli yalnızca yönetici hesabına açık."
    if yontem == "GET" and yol in YONETICI_GET and not yonetici:
        return 403, "Bu liste şimdilik yalnızca yönetici hesabına açık."
    if yontem == "GET" and not yonetici and any(sorgu.get(p) == v for p, v in PAHALI_PARAMETRE.items()):
        return 403, "Yeniden hesaplatma yalnızca yöneticiye açık; veriler birkaç dakikada bir kendiliğinden yenilenir."
    if not yol.startswith("/api/") or yol == "/api/durum":
        return None                               # sayfaların kendisi: giriş yeter, abonelik mesajı sayfada çıkar
    if not erisim_var(k):
        d = deneme(k["id"])
        if d:
            return 402, "Ücretsiz deneme süreniz doldu. Kaldığınız yerden devam etmek için bir plan seçin."
        return 402, "Analizleri görmek için aktif bir abonelik gerekli."
    tur = CLAUDE_YOLLARI.get(yol)
    if tur and not sohbet_hakki_var(k, tur):
        ne = "sohbet" if tur == "sohbet" else "görüntü okuma"
        if not aktif_abonelik(k["id"]):
            return 402, f"Ücretsiz denemede günde {bonus_ayar()['sohbet']} {ne} hakkı var, bugünkü doldu. Abonelikle günde {sohbet_gunluk_sinir()}."
        return 429, f"Bugünkü {ne} hakkınız doldu (günde {sohbet_gunluk_sinir()}). Yarın yenilenir."
    return None


def ben(k: dict | None, korumali: bool | None = None) -> dict:
    if korumali is None:
        korumali = cok_kullanici()
    if not korumali:
        out = {"cok_kullanici": False, "giris": bool(k)}
        if k:
            out.update(eposta=k["eposta"], yonetici=k.get("rol") == "yonetici")
        return out
    if not k:
        return {"cok_kullanici": True, "giris": False}
    ab = aktif_abonelik(k["id"])
    out = {"cok_kullanici": True, "giris": True, "eposta": k["eposta"], "yonetici": k.get("rol") == "yonetici",
           "abonelik": ab, "deneme": deneme(k["id"]), "erisim": erisim_durumu(k), "kullanim": kullanim(k["id"]),
           "sohbet_sinir": sohbet_gunluk_sinir(), "davet_kodu": davet_kodu(k["id"])}
    try:
        import pazarlama                                  # dönüşüm ajanı: kişiye uygun teklif metni
        out["teklif"] = pazarlama.teklif(out)
    except Exception:
        out["teklif"] = None
    return out


# ------------------------------------------------------------------ komut satırı
def _komut(arg: list[str]) -> int:
    if len(arg) >= 2 and arg[0] == "yonetici":
        k = yonetici_yap(arg[1])
        print(f"✓ {k['eposta']} artık yönetici.")
    elif len(arg) >= 3 and arg[0] == "abonelik":
        k = kullanici_eposta(arg[1])
        if not k:
            print("Bu e-posta ile kayıtlı hesap yok.")
            return 1
        a = abonelik_ekle(k["id"], arg[2], kaynak="elle")
        print(f"✓ {k['eposta']}: {PLANLAR[arg[2]]['ad']} abonelik, bitiş "
              f"{datetime.fromtimestamp(a['bitis']).strftime('%d.%m.%Y %H:%M')}")
    elif arg[:1] == ["liste"]:
        with _kilit:
            rs = db().execute("SELECT id, eposta, rol, aktif FROM kullanici ORDER BY id").fetchall()
        for r in rs:
            ab = aktif_abonelik(r["id"])
            print(f"{r['id']:>4}  {r['eposta']:<40} {r['rol']:<9} "
                  f"{('abone → ' + ab['bitis_metin']) if ab else 'abonelik yok'}{'' if r['aktif'] else '  (kapalı)'}")
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(_komut(sys.argv[1:]))
    except UyelikHatasi as e:
        print("✗", e)
        sys.exit(1)
