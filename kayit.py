"""Sinyal karnesi: her canlı sinyali çıktığı an kaydeder, maç bitince sonucunu otomatik yazar.

Şeffaflık kuralları:
- Bir sinyal ilk göründüğü anki haliyle (dakika, skor, olasılık, oran) kaydedilir; sonradan değiştirilmez.
- Aynı sinyal (maç + sinyal + seviye + başlık) yalnızca bir kez kaydedilir.
- Kayıt silme/düzenleme fonksiyonu YOKTUR; rapor tutan ve tutmayanların hepsini gösterir.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from pathlib import Path

KLASOR = Path(__file__).with_name("veri")
DB = KLASOR / "sinyal_karnesi.db"
_kilit = threading.Lock()
_son_cozum = 0.0
MODEL_SURUM = "v2"      # v1: ilk model · v2: kalibrasyon + piyasa harmanlaması + zayıf veri filtresi

BITTI = {"FT", "AET", "PEN"}
IPTAL = {"PST", "CANC", "ABD", "AWD", "WO"}
ERTELEME_SN = 48 * 3600


def ertelendi_mi(fx: dict, ilk_saat) -> bool:
    """Yeni tarih verilen maç: API durumu "PST" değil yeniden "NS"/"TBD" olur, bu yüzden IPTAL yakalamaz.
    Yeni başlama kayıttaki ilk saatten 48 saatten fazla sonraysa bahisçi kuralındaki gibi iptal sayılır
    (yoksa kayıt aylarca bekler ve sonuçlandırma sırasını tıkar). ilk_saat: ISO metin ya da Unix zamanı."""
    if not fx or (fx.get("fixture", {}).get("status", {}).get("short") or "") not in ("NS", "TBD"):
        return False
    try:
        if isinstance(ilk_saat, (int, float)):
            ilk = float(ilk_saat)
        else:
            from datetime import datetime
            ilk = datetime.fromisoformat(str(ilk_saat)).timestamp()
    except (TypeError, ValueError):
        return False
    yeni = fx["fixture"].get("timestamp") or 0
    return bool(ilk and yeni) and yeni - ilk > ERTELEME_SN


def _baglanti():
    KLASOR.mkdir(exist_ok=True)
    c = sqlite3.connect(DB, check_same_thread=False, timeout=10)
    c.execute("""CREATE TABLE IF NOT EXISTS sinyal(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        anahtar_benzersiz TEXT UNIQUE,
        zaman REAL, fixture_id INTEGER, mac TEXT, lig TEXT, dakika INTEGER, skor TEXT,
        anahtar TEXT, kategori TEXT, seviye TEXT, baslik TEXT,
        olasilik REAL, oran REAL, adil_oran REAL, gecerlilik_dk INTEGER,
        kural TEXT, sonuc TEXT, deger_sonuc REAL, cozum_zamani REAL)""")
    c.execute("CREATE INDEX IF NOT EXISTS ix_sonuc ON sinyal(sonuc)")
    mevcut = {r[1] for r in c.execute("PRAGMA table_info(sinyal)")}
    for kol, tur in (("olasilik_ham", "REAL"), ("surum", "TEXT"), ("piyasa_olasilik", "REAL")):
        if kol not in mevcut:
            c.execute(f"ALTER TABLE sinyal ADD COLUMN {kol} {tur}")
    c.execute("UPDATE sinyal SET surum='v1' WHERE surum IS NULL")
    # 12.12.2026: öz-denetimin ilk çalışmasında testlerin sahte maçı (998/999, "Ev FK - Deplasman SK") gerçek karneye
    # yazılmıştı. Testler artık geçici klasörde çalışıyor; kalan sahte satırlar burada temizlenir (yalnız bu ikisi).
    c.execute("DELETE FROM sinyal WHERE fixture_id IN (998, 999) AND mac = 'Ev FK - Deplasman SK'")
    c.commit()
    c.execute("""CREATE TABLE IF NOT EXISTS kupon(
        id INTEGER PRIMARY KEY AUTOINCREMENT, benzersiz TEXT UNIQUE, zaman REAL, tur TEXT, aciklama TEXT,
        olasilik REAL, oran REAL, oran_tam INTEGER, sonuc TEXT, deger_sonuc REAL, cozum_zamani REAL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS kupon_ayak(kupon_id INTEGER, sinyal_id INTEGER, sira INTEGER)""")
    for tablo, kol, tur in (("kupon_ayak", "kullanici_oran", "REAL"), ("kupon", "yatirim", "REAL")):
        if kol not in {r[1] for r in c.execute(f"PRAGMA table_info({tablo})")}:
            c.execute(f"ALTER TABLE {tablo} ADD COLUMN {kol} {tur}")
    return c


_db = None


def db():
    global _db
    if _db is None:
        _db = _baglanti()
    return _db


def kategori(anahtar: str) -> str:
    if anahtar.startswith("kor_"):
        return "Korner"
    if anahtar.startswith(("kart_", "kirmizi")):
        return "Kart"
    if anahtar.startswith("golcu_"):
        return "Golcü"
    if anahtar.startswith("deger_"):
        return "Değerli oran"
    return "Gol"


# ---------------------------------------------------------------- kayıt
def sinyal_anahtari(fid: int, x: dict) -> str:
    """Oran değişse de aynı bahis aynı anahtara düşsün (eski hata: oran başlıkta olduğu için tekrar kaydediliyordu)."""
    baslik = re.sub(r"\s*@\s*[\d.]+", "", x["baslik"])
    return f"{fid}|{x['anahtar'].split(' @')[0]}|{x['seviye']}|{baslik}"
def kaydet(a: dict):
    """Canlı maç analizindeki sinyalleri kaydeder (ilk görünüş anı)."""
    c = a.get("canli")
    if not c:
        return
    satirlar = []
    for x in a.get("sinyaller") or []:
        if x["seviye"] == "bilgi" or not x.get("kural") or x.get("olasilik") is None:
            continue
        benz = sinyal_anahtari(a["fixture_id"], x)
        satirlar.append((benz, time.time(), a["fixture_id"], a["mac"], a["lig"], c["dakika"], c["skor"],
                         x["anahtar"], kategori(x["anahtar"]), x["seviye"], x["baslik"], x["olasilik"],
                         x.get("oran"), x.get("adil_oran"), x.get("gecerlilik_dk"),
                         json.dumps(x["kural"], ensure_ascii=False),
                         x.get("olasilik_ham", x["olasilik"]), MODEL_SURUM, x.get("piyasa_olasilik")))
    if not satirlar:
        return
    with _kilit:
        db().executemany("""INSERT OR IGNORE INTO sinyal(anahtar_benzersiz, zaman, fixture_id, mac, lig, dakika, skor,
            anahtar, kategori, seviye, baslik, olasilik, oran, adil_oran, gecerlilik_dk, kural,
            olasilik_ham, surum, piyasa_olasilik)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", satirlar)
        db().commit()


# ---------------------------------------------------------------- sistem kuponları
KUPON_MIN_GECERLILIK = 3      # dk: oynamaya yetişilebilecek sinyaller
KUPON_MIN_AYAK = 0.70         # düzeltilmiş (kalibre) olasılık
KUPON_MIN_TOPLAM = 0.50       # kuponun birlikte tutma olasılığı
KUPON_MIN_ADIL = 1.12         # çok düşük oranlı (neredeyse kesin) ayakları alma: anlamsız oran


def _aile(anahtar: str) -> str:
    """Aynı pazarın farklı çizgileri aynı aile: kor_ev ve kor_ev_2 birlikte kupona girmez."""
    return anahtar[:-2] if anahtar.endswith("_2") else anahtar


def kupon_adaylari(sinyaller: list[dict]) -> list[dict]:
    uygun = [x for x in sinyaller if x["seviye"] == "yesil" and x.get("kural") and x["olasilik"] >= KUPON_MIN_AYAK
             and not (x.get("oran") and x["olasilik"] * x["oran"] < 0.98)        # piyasa oranı varsa değeri negatif olmasın
             and (x.get("gecerlilik_dk") is None or x["gecerlilik_dk"] >= KUPON_MIN_GECERLILIK)
             and (x.get("adil_oran") or 0) >= KUPON_MIN_ADIL and not x["anahtar"].startswith("kirmizi")]
    uygun.sort(key=lambda x: -x["olasilik"])
    secilen, aileler = [], set()
    for x in uygun:
        f = _aile(x["anahtar"])
        if f in aileler:
            continue
        aileler.add(f); secilen.append(x)
        if len(secilen) == 3:
            break
    return secilen


def _kupon_yaz(benz: str, tur: str, aciklama: str, ayaklar: list[tuple[str, dict]]) -> dict | None:
    """ayaklar: [(sinyal_benzersiz_anahtarı, sinyal)]"""
    with _kilit:
        var = db().execute("SELECT id FROM kupon WHERE benzersiz=?", (benz,)).fetchone()
        if var:
            return None
        ids = []
        for bk, _ in ayaklar:
            r = db().execute("SELECT id FROM sinyal WHERE anahtar_benzersiz=?", (bk,)).fetchone()
            if not r:
                return None
            ids.append(r[0])
        p, oran, tam = 1.0, 1.0, 1
        for _, x in ayaklar:
            p *= x["olasilik"]
            if x.get("oran"):
                oran *= x["oran"]
            else:
                tam = 0
                oran *= x.get("adil_oran") or 1
        cur = db().execute("INSERT INTO kupon(benzersiz, zaman, tur, aciklama, olasilik, oran, oran_tam) VALUES (?,?,?,?,?,?,?)",
                           (benz, time.time(), tur, aciklama, round(p, 4), round(oran, 2), tam))
        kid = cur.lastrowid
        db().executemany("INSERT INTO kupon_ayak(kupon_id, sinyal_id, sira) VALUES (?,?,?)",
                         [(kid, sid, i) for i, sid in enumerate(ids)])
        db().commit()
    return {"id": kid}


def _toplam_sinirla(ayaklar: list[dict]) -> list[dict]:
    """Birlikte tutma olasılığı eşiğin altındaysa en zayıf ayağı çıkar."""
    ayaklar = list(ayaklar)
    while len(ayaklar) >= 2:
        p = 1.0
        for x in ayaklar:
            p *= x["olasilik"]
        if p >= KUPON_MIN_TOPLAM:
            break
        ayaklar.pop()      # liste olasılığa göre azalan sırada
    return ayaklar


def mac_kuponu(a: dict) -> dict | None:
    """Maç başına her devre için en fazla bir sistem kuponu (2–3 yeşil ayak). Var olanı döndürür."""
    c = a.get("canli")
    if not c:
        return None
    yari = "1Y" if c["dakika"] < 46 and a.get("durum") in ("1H",) else "2Y"
    benz = f"mac|{a['fixture_id']}|{yari}"
    secilen = _toplam_sinirla(kupon_adaylari(a.get("sinyaller") or []))
    if len(secilen) >= 2 and not a.get("veri_zayif"):
        _kupon_yaz(benz, "Maç kuponu", f"{a['mac']} · {c['dakika']}' · {c['skor']}",
                   [(sinyal_anahtari(a["fixture_id"], x), x) for x in secilen])
    return kupon_getir(benz)


def karma_kupon(radar_maclar: list[dict]) -> dict | None:
    """Farklı maçlardan en güçlü 3 yeşil sinyal; en fazla 30 dakikada bir."""
    aday = []
    for m in radar_maclar:
        if m.get("veri_zayif"):
            continue
        sec = kupon_adaylari(m.get("yesil") or [])
        if sec:
            aday.append((m, sec[0]))
    aday.sort(key=lambda t: -t[1]["olasilik"])
    aday = aday[:3]
    p = 1.0
    for _, x in aday:
        p *= x["olasilik"]
    if len(aday) < 3 or p < KUPON_MIN_TOPLAM:
        return None
    benz = f"karma|{int(time.time() // 1800)}"
    return _kupon_yaz(benz, "Karma kupon", " + ".join(m["mac"] for m, _ in aday),
                      [(sinyal_anahtari(m["fixture_id"], x), x) for m, x in aday])


def _sinyal_id(ayak: dict) -> int | None:
    """Ayağın sinyal kaydını bulur; yoksa (ör. sarı/eski sinyal) kuralıyla birlikte yeni kayıt açar."""
    x = {"anahtar": ayak["anahtar"], "seviye": ayak.get("seviye") or "yesil", "baslik": ayak["baslik"]}
    bk = sinyal_anahtari(int(ayak["fixture_id"]), x)
    r = db().execute("SELECT id FROM sinyal WHERE anahtar_benzersiz=?", (bk,)).fetchone()
    if r:
        return r[0]
    if not ayak.get("kural"):
        return None
    cur = db().execute("""INSERT INTO sinyal(anahtar_benzersiz, zaman, fixture_id, mac, lig, dakika, skor, anahtar, kategori,
        seviye, baslik, olasilik, oran, adil_oran, gecerlilik_dk, kural, olasilik_ham, surum)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (bk, time.time(), int(ayak["fixture_id"]), ayak.get("mac"), ayak.get("lig"), ayak.get("dakika"), ayak.get("skor"),
         ayak["anahtar"], kategori(ayak["anahtar"]), x["seviye"], ayak["baslik"], ayak["olasilik"], ayak.get("oran"),
         ayak.get("adil_oran"), ayak.get("gecerlilik_dk"), json.dumps(ayak["kural"], ensure_ascii=False),
         ayak["olasilik"], MODEL_SURUM))
    return cur.lastrowid


def kupon_kaydet(benz: str, tur: str, aciklama: str, ayaklar: list[dict], olasilik: float,
                 yatirim: float | None = None) -> dict | None:
    with _kilit:
        if db().execute("SELECT id FROM kupon WHERE benzersiz=?", (benz,)).fetchone():
            return None
        ids = [_sinyal_id(a) for a in ayaklar]
        if None in ids:
            return None
        if tur == "Kullanıcı kuponu":       # aynı kupon 15 dk içinde ikinci kez kaydedilmesin
            imza = ",".join(map(str, sorted(ids)))
            for (kid0,) in db().execute("SELECT id FROM kupon WHERE tur=? AND zaman>=?", (tur, time.time() - 900)).fetchall():
                eski = ",".join(str(r[0]) for r in db().execute(
                    "SELECT sinyal_id FROM kupon_ayak WHERE kupon_id=? ORDER BY sinyal_id", (kid0,)).fetchall())
                if eski == imza:
                    return {"zaten": True}
        oran, tam = 1.0, 1
        for a in ayaklar:
            o = _oran_sayi(a.get("iddaa_oran")) or a.get("oran")
            if o:
                oran *= o
            else:
                tam = 0
                oran *= a.get("adil_oran") or 1
        cur = db().execute("""INSERT INTO kupon(benzersiz, zaman, tur, aciklama, olasilik, oran, oran_tam, yatirim)
                              VALUES (?,?,?,?,?,?,?,?)""", (benz, time.time(), tur, aciklama, round(olasilik, 4),
                                                            round(oran, 2), tam, yatirim))
        kid = cur.lastrowid
        db().executemany("INSERT INTO kupon_ayak(kupon_id, sinyal_id, sira, kullanici_oran) VALUES (?,?,?,?)",
                         [(kid, sid, i, _oran_sayi(a.get("iddaa_oran"))) for i, (sid, a) in enumerate(zip(ids, ayaklar))])
        db().commit()
    return kupon_getir(benz)


def _oran_sayi(v):
    try:
        f = float(str(v).replace(",", "."))
        return f if f > 1 else None
    except (TypeError, ValueError):
        return None


def kupon_getir(benz: str) -> dict | None:
    with _kilit:
        k = db().execute("SELECT id, zaman, tur, aciklama, olasilik, oran, oran_tam, sonuc FROM kupon WHERE benzersiz=?",
                         (benz,)).fetchone()
        if not k:
            return None
        ayak = db().execute("""SELECT s.mac, s.baslik, s.olasilik, COALESCE(a.kullanici_oran, s.oran), s.adil_oran, s.sonuc, s.dakika
                               FROM kupon_ayak a JOIN sinyal s ON s.id=a.sinyal_id WHERE a.kupon_id=? ORDER BY a.sira""", (k[0],)).fetchall()
    return {"id": k[0], "zaman": k[1], "tur": k[2], "aciklama": k[3], "olasilik": k[4], "oran": k[5],
            "oran_tam": bool(k[6]), "sonuc": k[7],
            "ayaklar": [{"mac": r[0], "baslik": r[1], "olasilik": r[2], "oran": r[3], "adil_oran": r[4],
                         "sonuc": r[5], "dakika": r[6]} for r in ayak]}


def kullanici_kuponlari(n: int = 10) -> list[dict]:
    with _kilit:
        rows = db().execute("SELECT benzersiz FROM kupon WHERE tur='Kullanıcı kuponu' ORDER BY zaman DESC LIMIT ?", (n * 4,)).fetchall()
    out, gorulen = [], set()
    for (b,) in rows:
        k = kupon_getir(b)
        imza = tuple(y["baslik"] + y["mac"] for y in k["ayaklar"])
        if imza in gorulen:          # eski çift kayıtları listede tekrar gösterme
            continue
        gorulen.add(imza); out.append(k)
        if len(out) >= n:
            break
    return out


def kuponlari_coz():
    with _kilit:
        bekleyen = db().execute("SELECT id, oran, oran_tam FROM kupon WHERE sonuc IS NULL").fetchall()
        guncel = []
        for kid, oran, tam in bekleyen:
            ayak = db().execute("""SELECT s.sonuc, COALESCE(a.kullanici_oran, s.oran), s.adil_oran FROM kupon_ayak a
                                   JOIN sinyal s ON s.id=a.sinyal_id WHERE a.kupon_id=?""", (kid,)).fetchall()
            sonuclar = [r[0] for r in ayak]
            if "kaybetti" in sonuclar:
                s = "kaybetti"
            elif any(x is None for x in sonuclar):
                continue
            elif "belirsiz" in sonuclar:
                s = "belirsiz"
            elif "kazandi" in sonuclar:
                s = "kazandi"
            else:
                s = "iade"
            kazanc = None
            if s in ("kazandi", "kaybetti", "iade"):
                gercek_oran = 1.0
                for sn, o, adil in ayak:
                    if sn == "kazandi":
                        gercek_oran *= (o or adil or 1)
                kazanc = round(gercek_oran - 1, 3) if s == "kazandi" else -1.0 if s == "kaybetti" else 0.0
            guncel.append((s, kazanc, time.time(), kid))
        if guncel:
            db().executemany("UPDATE kupon SET sonuc=?, deger_sonuc=?, cozum_zamani=? WHERE id=?", guncel)
            db().commit()


def kupon_raporu(gun: int | None = None) -> dict:
    sorgu, p = "SELECT benzersiz, tur, olasilik, oran, oran_tam, sonuc, deger_sonuc, id FROM kupon WHERE 1=1", []
    if gun:
        sorgu += " AND zaman >= ?"; p.append(time.time() - gun * 86400)
    with _kilit:
        ham = db().execute(sorgu + " ORDER BY zaman", p).fetchall()
        imzalar = {kid: ",".join(str(r[0]) for r in db().execute(
            "SELECT sinyal_id FROM kupon_ayak WHERE kupon_id=? ORDER BY sinyal_id", (kid,)).fetchall()) for *_, kid in ham}
    rows, gorulen = [], set()
    for r in ham:                     # aynı ayaklardan oluşan çift kayıtları tek kupon say
        k = (r[1], imzalar[r[7]])
        if k in gorulen:
            continue
        gorulen.add(k); rows.append(r)
    rows.reverse()
    def ozet(rs):
        biten = [r for r in rs if r[5] in ("kazandi", "kaybetti")]
        n, k = len(biten), sum(r[5] == "kazandi" for r in biten)
        degerli = [r for r in rs if r[6] is not None]
        return {"toplam": len(rs), "sonuclanan": n, "kazanan": k, "isabet": round(k / n, 3) if n else None,
                "ort_tahmin": round(sum(r[2] for r in biten) / n, 3) if n else None,
                "net_birim": round(sum(r[6] for r in degerli), 2) if degerli else None,
                "roi": round(sum(r[6] for r in degerli) / len(degerli), 3) if degerli else None}
    turler = sorted({r[1] for r in rows})
    return {"genel": ozet(rows), "turler": {t: ozet([r for r in rows if r[1] == t]) for t in turler},
            "son": [kupon_getir(r[0]) for r in rows[:40]]}


# ---------------------------------------------------------------- sonuçlandırma
def _istatistik(fx: dict, tur: str) -> tuple[int | None, int | None]:
    ev_id = fx["teams"]["home"]["id"]
    ev = dep = None
    for b in fx.get("statistics") or []:
        for s in b.get("statistics", []):
            if s.get("type") == tur:
                v = int(s.get("value") or 0)
                if b["team"]["id"] == ev_id:
                    ev = v
                else:
                    dep = v
    if (ev is None) != (dep is None):      # bir takımın satırı yoksa 0 say
        ev, dep = ev or 0, dep or 0
    return ev, dep


def _olay_dk(e: dict) -> int:
    t = e.get("time") or {}
    return int(t.get("elapsed") or 0) + int(t.get("extra") or 0)


def _karsilastir(deger, secim: str, cizgi: float) -> str:
    if deger is None:
        return "belirsiz"
    if deger == cizgi:
        return "iade"
    ust = deger > cizgi
    return "kazandi" if (ust if secim == "Üst" else not ust) else "kaybetti"



def _skora_yansiyan(fx: dict, olaylar: list) -> list:
    """Skora yansımayan gol olaylarını çıkarır (analyzer.skorla_uzlastir ile aynı kural): API bazen iptal
    edilen golü VAR kaydı olmadan bırakır; bu gol sinyali yanlışlıkla 'kazandı' yapmamalı."""
    try:
        import analyzer
        suphe = {(o["dk"], o["ek"], o["taraf"], o["oyuncu"]) for o in analyzer.olay_listesi(fx) if o["tip"] == "suphe"}
    except Exception:
        return olaylar
    if not suphe:
        return olaylar
    ev_id = fx["teams"]["home"]["id"]

    def anahtar(e):
        t = e.get("time") or {}
        return (int(t.get("elapsed") or 0), int(t.get("extra") or 0),
                "ev" if (e.get("team") or {}).get("id") == ev_id else "dep", (e.get("player") or {}).get("name"))
    return [e for e in olaylar if not (e.get("type") == "Goal" and anahtar(e) in suphe)]

def sonuc_hesapla(kural: dict, fx: dict) -> str:
    skor = (fx.get("score") or {}).get("fulltime") or fx.get("goals") or {}
    ge, gd = skor.get("home"), skor.get("away")
    if ge is None or gd is None:
        return "belirsiz"
    ev_id = fx["teams"]["home"]["id"]
    olaylar = fx.get("events") or []
    tip = kural.get("tip")
    if tip in ("gol_aralik", "golcu"):
        olaylar = _skora_yansiyan(fx, olaylar)

    if tip == "iy_gol":
        iy = (fx.get("score") or {}).get("halftime") or {}
        if iy.get("home") is None:
            return "belirsiz"
        return "kazandi" if iy["home"] + iy["away"] > kural["skor_toplam"] else "kaybetti"
    if tip == "gol_aralik":
        var = any(e.get("type") == "Goal" and "Missed" not in (e.get("detail") or "")
                  and kural["bas"] < _olay_dk(e) <= kural["bit"] for e in olaylar)
        return "kazandi" if var else "kaybetti"
    if tip == "golcu":
        var = any(e.get("type") == "Goal" and (e.get("detail") or "") not in ("Own Goal", "Missed Penalty")
                  and (e.get("player") or {}).get("id") == kural["oyuncu_id"]
                  and _olay_dk(e) >= kural["dakika"] for e in olaylar)
        return "kazandi" if var else "kaybetti"
    if tip == "kirmizi":
        var = any(e.get("type") == "Card" and "Red" in (e.get("detail") or "") and _olay_dk(e) >= kural["dakika"]
                  for e in olaylar)
        return "kazandi" if var else "kaybetti"

    pazar, secim, cizgi = kural.get("pazar"), kural.get("secim"), kural.get("cizgi")
    if pazar in ("İY KG", "2Y 1X2", "2Y Alt/Üst", "2Y KG", "İY/MS", "Golcü Yarı", "İki Yarıda Gol"):
        import yarilar
        return yarilar.yari_sonuc(kural, fx)
    if pazar in ("İY 1X2", "İY Alt/Üst"):
        iy = (fx.get("score") or {}).get("halftime") or {}
        ih, ia = iy.get("home"), iy.get("away")
        if ih is None or ia is None:
            return "belirsiz"
        if pazar == "İY 1X2":
            return "kazandi" if ("1" if ih > ia else "X" if ih == ia else "2") == secim else "kaybetti"
        return _karsilastir(ih + ia, secim, cizgi)
    if pazar == "1X2":
        gercek = "1" if ge > gd else "X" if ge == gd else "2"
        return "kazandi" if gercek == secim else "kaybetti"
    if pazar == "ÇŞ":
        gercek = "1" if ge > gd else "X" if ge == gd else "2"
        return "kazandi" if gercek in (secim or "") else "kaybetti"
    if pazar == "Handikap" and cizgi is not None:
        h = ge + cizgi
        gercek = "1" if h > gd else "X" if h == gd else "2"
        return "kazandi" if gercek == secim else "kaybetti"
    if pazar == "KG":
        var = ge > 0 and gd > 0
        return "kazandi" if var == (secim == "Var") else "kaybetti"
    if pazar == "Alt/Üst":
        return _karsilastir(ge + gd, secim, cizgi)
    if pazar in ("Gol Ev", "Gol Dep"):
        return _karsilastir(ge if pazar == "Gol Ev" else gd, secim, cizgi)
    if pazar and pazar.startswith("Korner"):
        ke, kd = _istatistik(fx, "Corner Kicks")
        d = None if ke is None else (ke if pazar == "Korner Ev" else kd if pazar == "Korner Dep" else ke + kd)
        return _karsilastir(d, secim, cizgi)
    if pazar and pazar.startswith("Kart"):
        se, sd = _istatistik(fx, "Yellow Cards")
        re_, rd = _istatistik(fx, "Red Cards")
        if se is None:
            se = sum(1 for e in olaylar if e.get("type") == "Card" and e["team"]["id"] == ev_id)
            sd = sum(1 for e in olaylar if e.get("type") == "Card" and e["team"]["id"] != ev_id)
            re_ = rd = 0
        ke, kd = se + (re_ or 0), sd + (rd or 0)
        d = ke if pazar == "Kart Ev" else kd if pazar == "Kart Dep" else ke + kd
        return _karsilastir(d, secim, cizgi)
    return "belirsiz"


def coz(api, zorla: bool = False) -> int:
    """Sonucu bekleyen sinyallerin maçlarını kontrol eder; bitenleri sonuçlandırır."""
    global _son_cozum
    if not zorla and time.time() - _son_cozum < 120:
        return 0
    _son_cozum = time.time()
    with _kilit:
        bekleyen = db().execute("SELECT id, fixture_id, kural, oran FROM sinyal WHERE sonuc IS NULL").fetchall()
    if not bekleyen:
        kuponlari_coz()
        return 0
    ids = sorted({b[1] for b in bekleyen})
    maclar = api.maclar_detay(ids)
    guncel = []
    for sid, fid, kural, oran in bekleyen:
        fx = maclar.get(fid)
        if not fx:
            continue
        durum = fx["fixture"]["status"]["short"]
        if durum in IPTAL:
            guncel.append(("iptal", None, time.time(), sid)); continue
        if durum not in BITTI:
            continue
        try:
            s = sonuc_hesapla(json.loads(kural), fx)
        except Exception:
            s = "belirsiz"
        kazanc = None
        if oran:
            kazanc = round(oran - 1, 3) if s == "kazandi" else -1.0 if s == "kaybetti" else 0.0 if s == "iade" else None
        guncel.append((s, kazanc, time.time(), sid))
    if guncel:
        with _kilit:
            db().executemany("UPDATE sinyal SET sonuc=?, deger_sonuc=?, cozum_zamani=? WHERE id=?", guncel)
            db().commit()
    kuponlari_coz()
    return len(guncel)


# ---------------------------------------------------------------- rapor
def _ozet(satirlar: list) -> dict:
    biten = [r for r in satirlar if r["sonuc"] in ("kazandi", "kaybetti")]
    n, k = len(biten), sum(1 for r in biten if r["sonuc"] == "kazandi")
    oranli = [r for r in satirlar if r["deger_sonuc"] is not None and r["sonuc"] in ("kazandi", "kaybetti", "iade")]
    return {
        "toplam": len(satirlar), "sonuclanan": n, "kazanan": k,
        "isabet": round(k / n, 3) if n else None,
        "ort_tahmin": round(sum(r["olasilik"] for r in biten) / n, 3) if n else None,
        "oranli_bahis": len(oranli),
        "net_birim": round(sum(r["deger_sonuc"] for r in oranli), 2) if oranli else None,
        "roi": round(sum(r["deger_sonuc"] for r in oranli) / len(oranli), 3) if oranli else None,
    }


def _tekillestir(rows: list[dict]) -> list[dict]:
    """Aynı maçta aynı bahsin tekrarlarını tek kayda indirir (ilk kayıt kalır)."""
    gorulen, out = set(), []
    for r in sorted(rows, key=lambda r: r["zaman"]):
        k = (r["fixture_id"], r["anahtar"].split(" @")[0], r["seviye"], re.sub(r"\s*@\s*[\d.]+", "", r["baslik"]))
        if k in gorulen:
            continue
        gorulen.add(k); out.append(r)
    return sorted(out, key=lambda r: -r["zaman"])


def rapor(gun: int | None = None, seviye: str | None = None, surum: str | None = None) -> dict:
    sorgu, p = "SELECT * FROM sinyal WHERE 1=1", []
    if gun:
        sorgu += " AND zaman >= ?"; p.append(time.time() - gun * 86400)
    if surum:
        sorgu += " AND surum = ?"; p.append(surum)
    with _kilit:
        db().row_factory = sqlite3.Row
        ham = [dict(r) for r in db().execute(sorgu + " ORDER BY zaman DESC", p).fetchall()]
        db().row_factory = None
    tum = _tekillestir(ham)
    secili = [r for r in tum if r["seviye"] == seviye] if seviye else tum

    def grupla(anahtar):
        g = {}
        for r in secili:
            g.setdefault(r[anahtar], []).append(r)
        return {k: _ozet(v) for k, v in sorted(g.items())}

    # kalibrasyon: tahmin aralığına göre gerçekleşen
    kova = []
    for alt in (0.0, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9):
        ust = {0.0: 0.3}.get(alt, round(alt + 0.1, 1))
        rs = [r for r in secili if r["sonuc"] in ("kazandi", "kaybetti") and alt <= r["olasilik"] < (ust if ust < 1 else 1.01)]
        if rs:
            kova.append({"aralik": f"%{int(alt*100)}–{int(ust*100)}", "n": len(rs),
                         "tahmin": round(sum(r["olasilik"] for r in rs) / len(rs), 3),
                         "gercek": round(sum(r["sonuc"] == "kazandi" for r in rs) / len(rs), 3)})
    gunluk = {}
    for r in secili:
        gunluk.setdefault(time.strftime("%Y-%m-%d", time.localtime(r["zaman"])), []).append(r)
    return {
        "olusturma": time.strftime("%d.%m.%Y %H:%M"),
        "ilk_kayit": time.strftime("%d.%m.%Y", time.localtime(min(r["zaman"] for r in tum))) if tum else None,
        "genel": _ozet(secili),
        "seviyeler": {s: _ozet([r for r in tum if r["seviye"] == s]) for s in ("yesil", "sari", "kirmizi")},
        "kategoriler": grupla("kategori"),
        "zamanlama": zamanlama_ozeti(secili),
        "kalibrasyon": kova,
        "gunluk": {k: _ozet(v) for k, v in sorted(gunluk.items(), reverse=True)[:14]},
        "son": [{k: r[k] for k in ("zaman", "mac", "lig", "dakika", "skor", "seviye", "kategori", "baslik",
                                   "olasilik", "oran", "adil_oran", "sonuc")} for r in secili[:150]],
        "kuponlar": kupon_raporu(gun),
        "ham_kayit": len(ham), "tekil_kayit": len(tum),
        "surumler": {sv: _ozet([r for r in tum if r.get("surum") == sv and (not seviye or r["seviye"] == seviye)])
                     for sv in ("v1", "v2")},
        "kalibrasyon_modeli": _kal_ozet(),
    }


def zamanlama_ozeti(satirlar: list[dict]) -> dict:
    """Maç öncesi / canlı ayrımı (yalnız görünüm; kayıtlar değişmez).
    Canlı oranlar veri sağlayıcısından gecikmeli gelebilir: gol olmuş ama oran henüz güncellenmemişse
    kâr gerçekte alınamayacak bir orandan hesaplanmış olur. Bu yüzden canlı, özellikle yüksek oranlı
    sinyallerin getirisi ayrı ve temkinle okunmalıdır."""
    on = [r for r in satirlar if (r.get("dakika") or 0) <= 1]
    canli = [r for r in satirlar if (r.get("dakika") or 0) > 1]
    yuksek = [r for r in canli if (r.get("oran") or 0) >= 2.5]
    return {"Maç öncesi": _ozet(on), "Canlı": _ozet(canli),
            "Canlı, oran ≥ 2.5 (gecikmeli oran riski yüksek)": _ozet(yuksek)}


def _kal_ozet():
    try:
        import kalibrasyon
        return kalibrasyon.ozet().get("katsayi")
    except Exception:
        return None


def csv_metni(gun: int | None = None) -> str:
    import csv, io
    sorgu, p = "SELECT * FROM sinyal", []
    if gun:
        sorgu += " WHERE zaman >= ?"; p.append(time.time() - gun * 86400)
    with _kilit:
        cur = db().execute(sorgu + " ORDER BY zaman", p)
        basliklar = [d[0] for d in cur.description]
        satirlar = cur.fetchall()
    f = io.StringIO()
    w = csv.writer(f, delimiter=";")
    w.writerow(basliklar)
    for s in satirlar:
        s = list(s)
        s[2] = time.strftime("%d.%m.%Y %H:%M:%S", time.localtime(s[2]))
        w.writerow(s)
    return "﻿" + f.getvalue()
