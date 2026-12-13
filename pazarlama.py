"""📣 Pazarlama ajanları: üye kazanma ve satış.

Dört ajan, hepsi yalnız GERÇEK veriyle çalışır (tahmin defteri, üye veritabanı); uydurma sonuç, yorum ya da
"garanti" vaadi üretmez. Her paylaşımda 18+ ve sorumlu oyun notu bulunur.

1. Vitrin ajanı   (vitrin)      tanıtım sayfası için defterden doğrulanabilir karne: kaynak başına isabet,
                                beklenen isabet ve örnek sayısı; son sonuçlanan tahminler kazanan-kaybeden hepsi.
2. İçerik ajanı   (paylasimlar) her gün X / Instagram / Telegram için kopyala-yapıştır paylaşım metinleri:
                                günün vitrini (1 ücretsiz seçim + davet), dünün karnesi (dürüst), nasıl çalışır.
3. Dönüşüm ajanı  (teklif)      üyenin durumuna göre uygulama içi teklif: deneme bitiyor / bitti / abonelik bitiyor.
4. Rapor ajanı    (rapor)       yöneticiye günlük satış hunisi: kayıt, deneme, aboneliğe geçiş, tahmini gelir,
                                API kullanımı ve kota.

Paylaşımları otomatik göndermez: sosyal medya hesapları sahibinindir, metinler Yönetim panelinde hazır bekler.
"""
from __future__ import annotations

import json
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import uyelik

KLASOR = Path(__file__).parent / "veri"
ALT_NOT = "18+ · Kazanç vaadi yoktur: her analiz bir olasılıktır. Sorumlu oynayın."
YASAK_KELIMELER = ("garanti", "banko kazanç", "kesin kazan", "%100", "risksiz")

# arayuz.py bağlar: herkese açık adres (tünel açıksa onun adresi) ve API sayaçları
ADRES = lambda: None  # noqa: E731
API_SAYAC = lambda: {}  # noqa: E731

KAYNAK_KISA = {"en_saglam": "Günün en sağlam seçimleri", "on_karar": "Maç öncesi karar", "ist_gol": "Gol istatistiği",
               "ist_korner": "Korner istatistiği", "ist_kart": "Kart istatistiği", "yorumcu_iyms": "İY/MS",
               "yorumcu_cift": "İY/MS (iki bahis)"}


def _defter() -> list[dict]:
    try:
        import yayin
        return json.loads(Path(yayin.DOSYA).read_text(encoding="utf-8")).get("kayitlar", [])
    except Exception:
        return []


def _yuzde(x: float | None) -> str:
    return "–" if x is None else f"%{round(x * 100)}"


# ------------------------------------------------------------------ 1. vitrin ajanı
def vitrin(en_az: int = 10) -> dict:
    """Tanıtım sayfası için doğrulanabilir karne (kazanan ve kaybedenler birlikte, seçmeden)."""
    kayit = _defter()
    kaynaklar: dict[str, dict] = {}
    for k in kayit:
        if k.get("durum") not in ("kazandi", "kaybetti"):
            continue
        o = kaynaklar.setdefault(k["kaynak"], {"ad": KAYNAK_KISA.get(k["kaynak"], k["kaynak"]), "n": 0, "kazandi": 0, "p": 0.0})
        o["n"] += 1
        o["kazandi"] += k["durum"] == "kazandi"
        o["p"] += k.get("p") or 0
    tablo = []
    for kod, o in kaynaklar.items():
        if o["n"] < en_az:
            continue
        tablo.append({"kaynak": kod, "ad": o["ad"], "sonuclanan": o["n"], "isabet": round(o["kazandi"] / o["n"], 3),
                      "beklenen": round(o["p"] / o["n"], 3)})
    tablo.sort(key=lambda x: -x["sonuclanan"])
    sonuclanan = sorted([k for k in kayit if k.get("durum") in ("kazandi", "kaybetti")],
                        key=lambda k: k.get("saat") or "", reverse=True)[:20]
    son = [{"mac": k["mac"], "secim": k["baslik"], "olasilik": k.get("p"), "sonuc": k["durum"], "skor": k.get("skor"),
            "tarih": (k.get("saat") or "")[:10]} for k in sonuclanan]
    toplam = sum(o["n"] for o in kaynaklar.values())
    return {"kaynaklar": tablo, "son": son, "toplam_sonuclanan": toplam,
            "not": "Bütün tahminler maç başlamadan deftere yazılır, maç bitince otomatik sonuçlanır. "
                   "Kaybedenler dahil hiçbir kayıt silinmez. Örnek sayısı küçük kaynaklarda sonuçlar henüz kesin değildir."}


# ------------------------------------------------------------------ 2. içerik ajanı
def _link(davet: str | None) -> str:
    a = ADRES() or ""
    if not a:
        return "(site adresi: Yönetim → 🌍 tünel açınca burada çıkar)"
    return f"{a.rstrip('/')}/tanitim" + (f"?davet={davet}" if davet else "")


def _temizle(metin: str) -> str:
    """Yasak vaatleri içeren metin üretilmesin (güvenlik ağı; şablonlar zaten içermez)."""
    kucuk = metin.lower()
    for y in YASAK_KELIMELER:
        if y in kucuk:
            raise ValueError(f"paylaşım metninde yasak ifade: {y}")
    return metin


def _x(metin: str, link: str) -> str:
    """X (Twitter) için 280 karakter sınırı: link + alt not sığacak şekilde kısaltır."""
    ek = f"\n{link}\n18+ · Kazanç vaadi yok"
    govde = metin
    if len(govde) + len(ek) > 280:
        govde = govde[: 280 - len(ek) - 1].rstrip() + "…"
    return govde + ek


def paylasimlar(tarih: str | None = None, davet: str | None = None) -> list[dict]:
    tarih = tarih or date.today().isoformat()
    dun = (date.fromisoformat(tarih) - timedelta(days=1)).isoformat()
    kayit = _defter()
    link = _link(davet)
    b = uyelik.bonus_ayar()
    fiyat_hafta = uyelik.tl(uyelik.plan_fiyati("haftalik"))
    out: list[dict] = []

    # a) günün vitrini: bugünkü en sağlam seçimlerden en olası olanı ücretsiz, gerisi üyelere
    bugun = [k for k in kayit if k.get("kaynak") == "en_saglam" and (k.get("saat") or "").startswith(tarih)
             and k.get("durum") == "bekliyor"]
    bugun.sort(key=lambda k: -(k.get("p") or 0))
    if bugun:
        h = bugun[0]
        saat = (h.get("saat") or "")[11:16]
        govde = (f"⚽ Günün ücretsiz analizi ({tarih[8:10]}.{tarih[5:7]})\n{h['mac']} {saat}\n"
                 f"Model: {h['baslik']} · olasılık {_yuzde(h.get('p'))}"
                 + (f" · oran {h['oran']:.2f}" if h.get("oran") else "") +
                 f"\n+{len(bugun) - 1} seçim daha Maç Analist'te. Yeni üyeye {b['analiz']} maç analizi ücretsiz.")
        uzun = (govde + "\n\nOlasılıklar istatistik modeli ve piyasa oranlarıyla hesaplanır; her seçim önceden "
                "deftere yazılır, sonucu herkese açık karnede görünür.")
        out += [{"kanal": "X", "tur": "Günün vitrini", "metin": _temizle(_x(govde, link))},
                {"kanal": "Instagram", "tur": "Günün vitrini",
                 "metin": _temizle(uzun + f"\n\n🔗 Profildeki bağlantı · Davet kodu: {davet or '-'}\n{ALT_NOT}\n"
                                          "#futbol #maçanalizi #istatistik #süperlig")},
                {"kanal": "Telegram", "tur": "Günün vitrini", "metin": _temizle(uzun + f"\n\n👉 {link}\n{ALT_NOT}")}]

    # b) dünün karnesi: dünün sonuçlanan bütün kayıtları, kazanan-kaybeden birlikte
    dunku = [k for k in kayit if (k.get("saat") or "").startswith(dun) and k.get("durum") in ("kazandi", "kaybetti")]
    if dunku:
        kaz = sum(k["durum"] == "kazandi" for k in dunku)
        bek = sum(k.get("p") or 0 for k in dunku) / len(dunku)
        # liste seçerek iyi görünmesin: tutan ve tutmayanlardan dengeli örnek (en fazla 4'er), tutmayanlar önce
        kaybeden = [k for k in dunku if k["durum"] == "kaybetti"][:4]
        kazanan = [k for k in dunku if k["durum"] == "kazandi"][:4]
        satirlar = [f"{'✅' if k['durum'] == 'kazandi' else '❌'} {k['mac']}: {k['baslik']}" for k in kaybeden + kazanan]
        govde = (f"📒 Dünün karnesi: {len(dunku)} tahminden {kaz} tuttu ({_yuzde(kaz / len(dunku))}). "
                 f"Modelin beklediği: {_yuzde(bek)}. Kaybedenler dahil hepsi açık karnede.")
        uzun = govde + "\n\n" + "\n".join(satirlar) + (f"\n… (tam liste karnede)" if len(dunku) > len(satirlar) else "")
        out += [{"kanal": "X", "tur": "Dünün karnesi", "metin": _temizle(_x(govde, link))},
                {"kanal": "Instagram", "tur": "Dünün karnesi",
                 "metin": _temizle(uzun + f"\n\n{ALT_NOT}\n#futbol #maçsonuçları #istatistik")},
                {"kanal": "Telegram", "tur": "Dünün karnesi", "metin": _temizle(uzun + f"\n\n👉 {link}\n{ALT_NOT}")}]

    # c) nasıl çalışır: her gün sırayla değişen tanıtım metni
    egitim = [
        f"Maç Analist bahis oynatmaz; maçları analiz eder. Her maç için olasılık hesaplar, piyasa oranıyla karşılaştırır, "
        f"değer yoksa 'pas' der. Yeni üyeye {b['gun']} gün içinde {b['analiz']} maç analizi ücretsiz.",
        "Canlı maçta xG, şut, korner ve kartlardan anlık olasılık: 'şu an ne mantıklı?' sorusuna sayılarla cevap. "
        f"Haftalık plan {fiyat_hafta}.",
        "Her tahmin maçtan önce deftere yazılır, maç bitince otomatik sonuçlanır. Kaybedenler silinmez: "
        "karne herkese açık. Bir analize güvenmeden önce geçmişine bakın.",
        "Kasa disiplini: önerilen tutar kasanın en fazla %2'si (çeyrek Kelly). Değeri olmayan bahis 'pas'tır.",
    ]
    e = egitim[date.fromisoformat(tarih).toordinal() % len(egitim)]
    out += [{"kanal": "X", "tur": "Nasıl çalışır", "metin": _temizle(_x("💡 " + e, link))},
            {"kanal": "Telegram", "tur": "Nasıl çalışır", "metin": _temizle(f"💡 {e}\n\n👉 {link}\n{ALT_NOT}")}]
    return out


# ------------------------------------------------------------------ 2b. reklam kartları (giriş ve tanıtım sayfası)
REKLAM_NOT = "18+ · Geçmiş sonuçlar gelecekteki kazancı göstermez."


def _sonuclanan(kayit: list[dict]) -> list[dict]:
    return [k for k in kayit if k.get("durum") in ("kazandi", "kaybetti")]


def reklam_kartlari(bugun: str | None = None) -> list[dict]:
    """Her açılışta sırası değişen, görselli/animasyonlu reklam kartlarının verisi.
    Gerçek rakamlar yalnız defterden gelir; anlatım amaçlı örnekler 'ornek': True ile işaretlenir ve kartta 'Örnek' yazar."""
    bugun = bugun or date.today().isoformat()
    kayit = _defter()
    sonuc = _sonuclanan(kayit)
    kartlar: list[dict] = []

    # 1) son tam günün karnesi (dün yoksa sonucu olan en yakın geçmiş gün)
    gunler = sorted({(k.get("saat") or "")[:10] for k in sonuc if (k.get("saat") or "")[:10] < bugun}, reverse=True)
    if gunler:
        g = gunler[0]
        gk = [k for k in sonuc if (k.get("saat") or "").startswith(g)]
        kaz = sum(k["durum"] == "kazandi" for k in gk)
        kartlar.append({"tur": "gun_karnesi", "baslik": "Bir günün karnesi, eksiksiz",
                        "tarih": f"{g[8:10]}.{g[5:7]}.{g[:4]}", "toplam": len(gk), "kazandi": kaz, "kaybetti": len(gk) - kaz,
                        "isabet": round(kaz / len(gk), 3), "beklenen": round(sum(k.get("p") or 0 for k in gk) / len(gk), 3),
                        "alt": "Tutmayanlar dahil hepsi. Model ne beklediyse ona yakın çıkması, olasılıkların dürüst olduğunu gösterir."})

    # 2) son 7 günde kaynak başına isabet ve modelin beklediği (kalibrasyon)
    sinir = (date.fromisoformat(bugun) - timedelta(days=7)).isoformat()
    hafta: dict[str, list] = {}
    for k in sonuc:
        if sinir <= (k.get("saat") or "")[:10] < bugun:
            hafta.setdefault(k["kaynak"], []).append(k)
    cubuk = []
    for kod, l in sorted(hafta.items(), key=lambda x: -len(x[1])):
        if len(l) >= 8:
            cubuk.append({"ad": KAYNAK_KISA.get(kod, kod), "n": len(l),
                          "isabet": round(sum(k["durum"] == "kazandi" for k in l) / len(l), 3),
                          "beklenen": round(sum(k.get("p") or 0 for k in l) / len(l), 3)})
    if cubuk:
        kartlar.append({"tur": "kalibrasyon", "baslik": "Söylediğimiz ve olan: son 7 gün", "cubuklar": cubuk[:4],
                        "alt": "Koyu çubuk gerçekleşen, açık çubuk modelin beklediği oran. Yakınlık güvenin ölçüsü."})

    # 3) günün ücretsiz analizi (bugünün en olası bekleyen seçimi)
    bekleyen = sorted([k for k in kayit if k.get("kaynak") == "en_saglam" and k.get("durum") == "bekliyor"
                       and (k.get("saat") or "").startswith(bugun)], key=lambda k: -(k.get("p") or 0))
    if bekleyen:
        h = bekleyen[0]
        kartlar.append({"tur": "gunun_analizi", "baslik": "Bugünün ücretsiz analizi", "mac": h["mac"],
                        "saat": (h.get("saat") or "")[11:16], "secim": h["baslik"], "olasilik": h.get("p"),
                        "oran": h.get("oran"), "daha": len(bekleyen) - 1,
                        "alt": f"+{len(bekleyen) - 1} seçim daha üyelere açık. Sonucu maç bitince karneye işlenir."})

    # 4) son sonuçlananlar (zaman sırasıyla, seçmeden)
    son = sorted(sonuc, key=lambda k: k.get("saat") or "", reverse=True)[:6]
    if son:
        kartlar.append({"tur": "son_sonuclar", "baslik": "Son sonuçlananlar",
                        "liste": [{"mac": k["mac"], "secim": k["baslik"], "olasilik": k.get("p"),
                                   "tuttu": k["durum"] == "kazandi"} for k in son],
                        "alt": "Zaman sırasıyla, ayıklamadan. Bütün geçmiş açık karnede."})

    # 5-6) nasıl çalışır: anlatım amaçlı ÖRNEK rakamlar
    kartlar.append({"tur": "deger", "ornek": True, "baslik": "Değer nedir?", "oran": 2.10, "ima": round(1 / 2.10, 3),
                    "model": 0.55, "alt": "Oran %48 diyor, model %55 buluyorsa değer var. Model daha düşük buluyorsa cevap: pas."})
    kartlar.append({"tur": "kasa", "ornek": True, "baslik": "Kasa disiplini", "kasa": 1000, "oran_sinir": 0.02,
                    "alt": "Tek seçime kasanın en fazla %2'si. Kazanç sözü değil; uzun vadede ayakta kalma kuralı."})

    # 7) deneme daveti
    b = uyelik.bonus_ayar()
    if b["analiz"]:
        kartlar.append({"tur": "deneme", "baslik": "Kendin dene", "gun": b["gun"], "analiz": b["analiz"],
                        "alt": "Kart bilgisi istenmez. Aynı maçı tekrar açmak hak harcamaz."})
    for k in kartlar:
        k["not"] = REKLAM_NOT
        _temizle(" ".join(str(v) for v in k.values() if isinstance(v, str)))
    return kartlar


# ------------------------------------------------------------------ 3. dönüşüm ajanı
def teklif(ben: dict) -> dict | None:
    """Üyeye uygulama içinde gösterilecek kişisel teklif (uye.js banda koyar)."""
    if not ben.get("giris") or ben.get("yonetici"):
        return None
    planlar = {p["kod"]: p for p in uyelik.plan_listesi()}
    ab, dn = ben.get("abonelik"), ben.get("deneme")
    if ab:
        kalan_gun = (ab["bitis"] - time.time()) / 86400
        if kalan_gun <= 2 and ab["plan"] in ("gunluk", "haftalik"):
            p = planlar["aylik"]
            return {"tur": "yenile", "baslik": "Aboneliğiniz yakında bitiyor",
                    "metin": f"Erken yenileyince gün kaybetmezsiniz; yeni dönem eskisinin bitişinden başlar. "
                             f"Aylık plan {p['fiyat']} (günü {p['gunluk_maliyet']}).", "plan": "aylik"}
        return None
    if dn and dn["aktif"]:
        if dn["kalan_analiz"] <= 2 or dn["kalan_saat"] <= 24:
            p = planlar["haftalik"]
            return {"tur": "deneme_bitiyor", "baslik": "Ücretsiz denemeniz bitiyor",
                    "metin": f"{dn['kalan_analiz']} analiz hakkınız, yaklaşık {dn['kalan_saat']} saatiniz kaldı. "
                             f"Haftalık plan {p['fiyat']}: günü {p['gunluk_maliyet']}.", "plan": "haftalik"}
        return {"tur": "deneme", "baslik": "Ücretsiz deneme",
                "metin": f"{dn['kalan_analiz']}/{dn['toplam_analiz']} maç analizi hakkınız var "
                         f"({dn['bitis_metin']}'e kadar). Aynı maçı tekrar açmak hak harcamaz.", "plan": None}
    p = planlar["aylik"]
    return {"tur": "abone_ol", "baslik": "Analizlere devam edin" if dn else "Abonelik gerekli",
            "metin": f"En çok tercih edilen: aylık {p['fiyat']} (günü {p['gunluk_maliyet']}). "
                     f"Kısa denemek için haftalık {planlar['haftalik']['fiyat']}.", "plan": "aylik"}


# ------------------------------------------------------------------ 4. rapor ajanı
def rapor(simdi: float | None = None) -> dict:
    simdi = time.time() if simdi is None else simdi
    bugun_bas = datetime.combine(date.fromtimestamp(simdi), datetime.min.time()).timestamp()
    c = uyelik.db()
    with uyelik._kilit:
        uye = c.execute("SELECT COUNT(*) FROM kullanici WHERE rol = 'uye'").fetchone()[0]
        yeni_bugun = c.execute("SELECT COUNT(*) FROM kullanici WHERE rol = 'uye' AND olusturma >= ?", (bugun_bas,)).fetchone()[0]
        yeni_7 = c.execute("SELECT COUNT(*) FROM kullanici WHERE rol = 'uye' AND olusturma >= ?", (simdi - 7 * 86400,)).fetchone()[0]
        deneme_aktif = c.execute("SELECT COUNT(*) FROM deneme WHERE bitis > ?", (simdi,)).fetchone()[0]
        deneme_kullanan = c.execute("SELECT COUNT(*) FROM deneme WHERE kullanilan > 0").fetchone()[0]
        denemeli = c.execute("SELECT COUNT(*) FROM deneme").fetchone()[0]
        satan = c.execute("SELECT COUNT(DISTINCT a.kullanici_id) FROM abonelik a JOIN deneme d ON d.kullanici_id = a.kullanici_id "
                          "WHERE a.kaynak != 'davet'").fetchone()[0]
        aktif = c.execute("SELECT a.plan, COUNT(DISTINCT a.kullanici_id) n FROM abonelik a JOIN kullanici k ON k.id = a.kullanici_id "
                          "WHERE k.rol = 'uye' AND a.baslangic <= ? AND a.bitis > ? AND a.kaynak != 'davet' GROUP BY a.plan",
                          (simdi, simdi)).fetchall()
        satis30 = c.execute("SELECT plan, COUNT(*) n FROM abonelik WHERE olusturma >= ? AND kaynak != 'davet' GROUP BY plan",
                            (simdi - 30 * 86400,)).fetchall()
        davetle = c.execute("SELECT COUNT(*) FROM kullanici WHERE davet_eden IS NOT NULL").fetchone()[0]
    aktif_d = {r["plan"]: r["n"] for r in aktif}
    aylik_esdeger = sum(n * uyelik.plan_fiyati(p) * 30 / uyelik.PLANLAR[p]["gun"]
                        for p, n in aktif_d.items() if p in uyelik.PLANLAR)
    satis = {r["plan"]: r["n"] for r in satis30}
    ciro30 = sum(n * uyelik.plan_fiyati(p) for p, n in satis.items() if p in uyelik.PLANLAR)
    api = {}
    try:
        api = API_SAYAC() or {}
    except Exception:
        pass
    return {"zaman": datetime.fromtimestamp(simdi).strftime("%d.%m.%Y %H:%M"),
            "uye": uye, "yeni_bugun": yeni_bugun, "yeni_7gun": yeni_7, "davetle_gelen": davetle,
            "deneme_aktif": deneme_aktif, "deneme_kullanan": deneme_kullanan,
            "denemeden_aboneye": f"{satan}/{denemeli}" + (f" ({_yuzde(satan / denemeli)})" if denemeli else ""),
            "aktif_abone": aktif_d, "aktif_abone_toplam": sum(aktif_d.values()),
            "aylik_gelir_tahmini": uyelik.tl(aylik_esdeger), "son30_satis": satis, "son30_ciro": uyelik.tl(ciro30),
            "api": api, "not": "Ciro, tanımlanan aboneliklerin liste fiyatından hesaplanır (elle verilenler dahil, ödüller hariç)."}


# ------------------------------------------------------------------ zamanlayıcı
def _dosya(tarih: str) -> Path:
    return KLASOR / "pazarlama" / f"{tarih}.json"


def uret(tarih: str | None = None, davet: str | None = None) -> dict:
    tarih = tarih or date.today().isoformat()
    d = {"tarih": tarih, "olusturma": datetime.now().strftime("%d.%m.%Y %H:%M"),
         "paylasimlar": paylasimlar(tarih, davet), "rapor": rapor()}
    _dosya(tarih).parent.mkdir(parents=True, exist_ok=True)
    _dosya(tarih).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return d


def yukle(tarih: str | None = None) -> dict | None:
    try:
        return json.loads(_dosya(tarih or date.today().isoformat()).read_text(encoding="utf-8"))
    except Exception:
        return None


def yonetici_davet_kodu() -> str | None:
    with uyelik._kilit:
        r = uyelik.db().execute("SELECT id FROM kullanici WHERE rol = 'yonetici' ORDER BY id LIMIT 1").fetchone()
    return uyelik.davet_kodu(r["id"]) if r else None


_calisiyor = threading.Event()


def dongu():
    """Saatte bir: bugünün paylaşımları ve raporu (gün boyu yeni sonuçlar geldikçe tazelenir)."""
    if _calisiyor.is_set():
        return
    _calisiyor.set()
    time.sleep(60)
    while True:
        try:
            uret(davet=yonetici_davet_kodu())
        except Exception as e:
            print("Pazarlama ajanı:", e)
        time.sleep(3600)
