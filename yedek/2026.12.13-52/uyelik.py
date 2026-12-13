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

# Planlar: süre (gün). Fiyatlar sahibinin kararıdır; .env'de FIYAT_GUNLUK=… gibi girilir, girilmezse gösterilmez.
PLANLAR = {
    "gunluk": {"ad": "Günlük", "gun": 1},
    "haftalik": {"ad": "Haftalık", "gun": 7},
    "aylik": {"ad": "Aylık", "gun": 30},
    "yillik": {"ad": "Yıllık", "gun": 365},
}


def plan_listesi() -> list[dict]:
    out = []
    for k, p in PLANLAR.items():
        fiyat = os.getenv(f"FIYAT_{k.upper()}", "").strip()
        out.append({"kod": k, "ad": p["ad"], "gun": p["gun"], "fiyat": fiyat or None})
    return out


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
            _db.executescript(SEMA)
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
def kayit_ol(eposta: str, sifre: str, ilk_yonetici: bool = False) -> dict:
    """ilk_yonetici=True yalnız bilgisayarın kendisinden yapılan kayıtta verilir: henüz yönetici yoksa bu hesap yönetici olur."""
    e = eposta_duzelt(eposta)
    _sifre_kontrol(sifre)
    ozet = sifre_ozeti(sifre)               # yavaş işlem kilit dışında
    with _kilit:
        rol = "uye"
        if ilk_yonetici and not db().execute("SELECT 1 FROM kullanici WHERE rol = 'yonetici' LIMIT 1").fetchone():
            rol = "yonetici"
        try:
            c = db().execute("INSERT INTO kullanici (eposta, sifre, rol, olusturma) VALUES (?, ?, ?, ?)",
                             (e, ozet, rol, time.time()))
            db().commit()
        except sqlite3.IntegrityError:
            raise UyelikHatasi("Bu e-posta ile zaten bir hesap var. Giriş yapın.") from None
    return kullanici(c.lastrowid)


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
        r = db().execute("SELECT id, eposta, rol, aktif, olusturma FROM kullanici WHERE id = ?", (kid,)).fetchone()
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


# ------------------------------------------------------------------ abonelik
def abonelik_ekle(kid: int, plan: str, kaynak: str = "elle", odeme_ref: str | None = None,
                  simdi: float | None = None) -> dict:
    """Yeni dönem, varsa aktif aboneliğin bitişinden başlar (erken yenileyen gün kaybetmez)."""
    if plan not in PLANLAR:
        raise UyelikHatasi(f"Bilinmeyen plan: {plan}. Planlar: {', '.join(PLANLAR)}")
    simdi = time.time() if simdi is None else simdi
    with _kilit:
        if odeme_ref:
            var = db().execute("SELECT id FROM abonelik WHERE odeme_ref = ?", (odeme_ref,)).fetchone()
            if var:                                   # aynı ödeme iki kez işlenmesin
                return dict(db().execute("SELECT * FROM abonelik WHERE id = ?", (var["id"],)).fetchone())
        son = db().execute("SELECT MAX(bitis) m FROM abonelik WHERE kullanici_id = ?", (kid,)).fetchone()["m"]
        bas = max(simdi, son or 0)
        bit = bas + PLANLAR[plan]["gun"] * 86400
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
    return {"plan": r["plan"], "plan_ad": PLANLAR.get(r["plan"], {}).get("ad", r["plan"]),
            "bitis": max(r["bitis"], son or 0),
            "bitis_metin": datetime.fromtimestamp(max(r["bitis"], son or 0)).strftime("%d.%m.%Y %H:%M")}


def erisim_var(k: dict | None) -> bool:
    return bool(k) and (k.get("rol") == "yonetici" or aktif_abonelik(k["id"]) is not None)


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
    return kullanim(k["id"]).get(tur, 0) < sohbet_gunluk_sinir()


# ------------------------------------------------------------------ erişim kararı (arayuz.py kullanır)
ACIK_YOLLAR = {"/giris", "/uye.js", "/icon.png", "/icon-192.png", "/manifest.json",
               "/api/uye/kayit", "/api/uye/giris", "/api/uye/cikis", "/api/uye/ben", "/api/uye/planlar"}
# Yalnız yönetici: anahtar değişikliği ve ortak dosyalara yazan işlemler (kullanıcıya özel kayıt sonraki adımda)
YONETICI_POST = {"/api/ayarlar", "/api/tunel/ac", "/api/tunel/kapat", "/api/toto/program", "/api/toto/resmi", "/api/toto/mac", "/api/toto/oyna",
                 "/api/toto/guncelle", "/api/sistem/kaydet", "/api/kupon/kaydet"}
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
    if yontem == "POST" and yol in YONETICI_POST and not yonetici:
        return 403, "Bu işlem şimdilik yalnızca yönetici hesabına açık."
    if yontem == "GET" and yol in YONETICI_GET and not yonetici:
        return 403, "Bu liste şimdilik yalnızca yönetici hesabına açık."
    if yontem == "GET" and not yonetici and any(sorgu.get(p) == v for p, v in PAHALI_PARAMETRE.items()):
        return 403, "Yeniden hesaplatma yalnızca yöneticiye açık; veriler birkaç dakikada bir kendiliğinden yenilenir."
    if not yol.startswith("/api/") or yol == "/api/durum":
        return None                               # sayfaların kendisi: giriş yeter, abonelik mesajı sayfada çıkar
    if not erisim_var(k):
        return 402, "Analizleri görmek için aktif bir abonelik gerekli."
    tur = CLAUDE_YOLLARI.get(yol)
    if tur and not sohbet_hakki_var(k, tur):
        ne = "sohbet" if tur == "sohbet" else "görüntü okuma"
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
    return {"cok_kullanici": True, "giris": True, "eposta": k["eposta"], "yonetici": k.get("rol") == "yonetici",
            "abonelik": ab, "kullanim": kullanim(k["id"]), "sohbet_sinir": sohbet_gunluk_sinir()}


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
