"""🩺 Günlük öz-denetim: sistem her gün kendini baştan sona kontrol eder, kullanıcının uyarmasını beklemez.

Ne kontrol edilir:
  1. Kod: kontrol.py ayrı bir süreçte çalıştırılır (derleme, tüm birim testleri, duman testi, arayüz sürümü).
  2. Bugünün maçları: canlı ve yaklaşan maçlardan bir örnek gerçek veriyle analiz edilir; her analizde
     - olasılıklar 0–1 arasında mı, 1X2 / Alt-Üst / KG / İY / İY-MS grupları toplamı 1 mi,
     - Üst olasılıkları çizgi büyüdükçe azalıyor mu, İY 1.5 Üst ≤ İY gol mü,
     - yazılan metin sayıyla uyumlu mu ("daha olası: X" gerçekten büyük payın sahibi mi, eşitlikte taraf seçilmiş mi),
     - sinyal rengi eşiğe uygun mu, değerli bahiste beklenen değer = olasılık × oran − 1 mi,
     - canlıda model sahadaki oyuna ters mi (xG farkı büyükken kalan gol beklentisi diğer tarafı gösteriyor mu).
  3. Günün en sağlam seçimleri: kurallara uyuyor mu (≥%75, oran ≥1.10, ligde tek maç, kombine olasılık çarpımı).
  4. Tahmin defteri: çözülmeden kalan kayıt, çift kayıt, kaynak bazında beklenenden anlamlı sapma.

Sonuç veri/denetim/<tarih>.json ve veri/denetim/son.json dosyalarına yazılır, Karne sayfasında gösterilir.
Hata bulunursa ana sayfada kırmızı bant çıkar. Program kodu kendini değiştirmez: bulunan hata raporlanır,
düzeltme kontrol.py geçtikten sonra yeni sürümle yapılır.
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta

KLASOR = os.path.dirname(os.path.abspath(__file__))
DIZIN = os.path.join(KLASOR, "veri", "denetim")
SAAT = 9                      # her gün yerel saatle 09:00'dan sonra bir kez
ORNEK_MAC = 12
_KILIT = threading.Lock()
_CALISIYOR = {"durum": False, "basladi": None}

TOPLAMI_1 = {"1X2", "Handikap", "Alt/Üst", "KG", "İY 1X2", "2Y 1X2", "İY Alt/Üst", "2Y Alt/Üst", "İY/MS"}
CANLI = ("1H", "HT", "2H", "ET", "BT", "P", "LIVE")


def _b(seviye, alan, mesaj, mac=None):
    return {"seviye": seviye, "alan": alan, "mesaj": mesaj, **({"mac": mac} if mac else {})}


def _olasilik_mi(x) -> bool:
    return isinstance(x, (int, float)) and not math.isnan(x) and -1e-9 <= x <= 1 + 1e-9


# ───────────────────────── 2. analiz tutarlılığı (saf fonksiyon, testli) ─────────────────────────
def analiz_tutarliligi(a: dict) -> list[dict]:
    out: list[dict] = []
    mac = a.get("mac", "?")
    ev, dep = (mac.split(" - ", 1) + ["?"])[:2]
    H = lambda alan, m: out.append(_b("hata", alan, m, mac))
    U = lambda alan, m: out.append(_b("uyari", alan, m, mac))
    o = a.get("olasiliklar") or {}

    x = o.get("1X2") or {}
    if x:
        if not all(_olasilik_mi(v) for v in x.values()):
            H("1X2", f"0–1 dışında olasılık: {x}")
        elif abs(sum(x.values()) - 1) > 0.02:
            H("1X2", f"toplam {sum(x.values()):.3f} (1 olmalı)")
    ust = o.get("ust") or {}
    cizgiler = sorted(ust, key=float)
    for c1, c2 in zip(cizgiler, cizgiler[1:]):
        if ust[c2] > ust[c1] + 1e-6:
            H("Alt/Üst", f"{c2} Üst (%{ust[c2]*100:.0f}) > {c1} Üst (%{ust[c1]*100:.0f}); büyük çizgi daha az olası olmalı")
    if "KG_var" in o and not _olasilik_mi(o["KG_var"]):
        H("KG", f"KG Var olasılığı geçersiz: {o['KG_var']}")
    sk = o.get("en_olasi_skorlar") or []
    if sum(p for _, p in sk) > 1 + 0.0005 * len(sk) + 1e-9:     # her skor 3 basamağa yuvarlı: yuvarlama payı
        H("Skor", "skor olasılıkları toplamı 1'i aşıyor")

    for g in a.get("oran_tablosu") or []:
        ps = [s.get("olasilik") for s in g.get("secenekler") or []]
        if any(p is not None and not _olasilik_mi(p) for p in ps):
            H(g.get("pazar", "?"), f"0–1 dışında olasılık: {ps}")
        elif g.get("pazar") in TOPLAMI_1 and ps and None not in ps and len(ps) >= 2 and abs(sum(ps) - 1) > 0.02:
            H(g["pazar"], f"seçenek olasılıkları toplamı {sum(ps):.3f} (1 olmalı)")

    sg = a.get("sonraki_gol")
    if sg and abs(sum(sg.values()) - 1) > 0.02:
        H("Sonraki gol", f"ev+dep+yok toplamı {sum(sg.values()):.3f}")

    iy = a.get("ilk_yari") or {}
    if iy.get("durum") in ("once", "canli"):
        for k in ("p_gol", "p_ek_gol", "ust_15", "p_ev_atar", "p_dep_atar"):
            if k in iy and not _olasilik_mi(iy[k]):
                H("İlk yarı", f"{k} geçersiz: {iy[k]}")
        if not iy.get("gol_oldu") and iy.get("ust_15", 0) > iy.get("p_gol", 1) + 1e-6:
            H("İlk yarı", "İY 1.5 Üst, İY gol olasılığından büyük olamaz")
        if iy.get("sonuc") and abs(sum(iy["sonuc"].values()) - 1) > 0.02:
            H("İlk yarı", f"İY 1/0/2 toplamı {sum(iy['sonuc'].values()):.3f}")
        ig = iy.get("ilk_gol")
        if ig and abs(sum(ig.values()) - 1) > 0.02:
            H("İlk yarı", f"ilk gol ev+dep+yok toplamı {sum(ig.values()):.3f}")

    # Metin–sayı uyumu: "daha olası: X (%N)" doğru tarafı mı gösteriyor, eşitlikte taraf seçilmiş mi
    z = a.get("zamanlama") or {}
    kaynak = {"gol_15": z.get("sonraki_15"), "iy_gol": z.get("ilk_yari_gol")}
    for s in a.get("sinyaller") or []:
        p = s.get("olasilik")
        if s.get("seviye") == "bilgi" and p is None:          # yalnızca bilgi satırı (ör. en olası gol aralığı)
            continue
        if not _olasilik_mi(p):
            H("Sinyal", f"{s.get('baslik')}: olasılık geçersiz ({p})")
            continue
        es = s.get("esik")
        if es and s.get("seviye") != "bilgi":
            beklenen = "yesil" if p >= es[0] else "sari" if p >= es[1] else "kirmizi"
            if beklenen == "yesil" and a.get("veri_zayif"):
                beklenen = "sari"
            if s.get("seviye") != beklenen:
                H("Sinyal", f"{s.get('baslik')}: renk {s.get('seviye')} ama %{p*100:.0f} için {beklenen} olmalı")
        m = re.search(r"daha olası: (.+?) \(%(\d+)\)", s.get("bilgi") or "")
        if m:
            ad, yz = m.group(1), int(m.group(2))
            if ad not in (ev, dep):
                H("Etiket", f"{s.get('baslik')}: '{ad}' maçtaki takımlardan biri değil")
            if yz < 55:
                H("Etiket", f"{s.get('baslik')}: %{yz} payla '{ad} daha olası' yazılmış; fark anlamsız, iki pay gösterilmeli")
            k = kaynak.get(s.get("anahtar"))
            if k and k.get("ev") is not None and k.get("dep") is not None:
                buyuk = ev if k["ev"] > k["dep"] else dep if k["dep"] > k["ev"] else None
                if buyuk != ad:
                    H("Etiket", f"{s.get('baslik')}: metin '{ad}' diyor, sayılar "
                                f"{ev} {k['ev']} – {dep} {k['dep']} ({buyuk or 'eşit'})")

    for b in a.get("degerli_bahisler") or []:
        p, oran, d = b.get("model_olasiligi"), b.get("oran"), b.get("beklenen_deger")
        if p is not None and oran and d is not None and abs(p * oran - 1 - d) > 0.015:
            H("Değerli bahis", f"{b.get('bahis')}: beklenen değer {d} ama {p}×{oran}−1 = {p*oran-1:.3f}")
        if (b.get("onerilen_kasa_yuzdesi") or 0) > 2.0 + 1e-9:
            H("Değerli bahis", f"{b.get('bahis')}: kasa önerisi %{b['onerilen_kasa_yuzdesi']} (%2 sınırı aşıldı)")

    c = a.get("canli") or {}
    if c:
        kb = c.get("kalan_beklenen_gol") or {}
        if any((v or 0) < 0 for v in kb.values()):
            H("Canlı", f"kalan beklenen gol negatif: {kb}")
        xg = c.get("xg") or {}
        if (c.get("dakika") or 0) >= 30 and xg.get("ev") is not None and xg.get("dep") is not None and kb:
            fark = xg["ev"] - xg["dep"]
            kfark = (kb.get("ev") or 0) - (kb.get("dep") or 0)
            if abs(fark) >= 1.0 and fark * kfark < 0 and abs(kfark) >= 0.15:
                ust = ev if fark > 0 else dep
                U("Canlı", f"sahada {ust} belirgin üstün (xG {xg['ev']}–{xg['dep']}) ama model kalan sürede "
                           f"diğer takıma daha çok gol veriyor ({kb.get('ev')}–{kb.get('dep')}); kontrol edilmeli")
    for k in a:
        if k.endswith("_hatasi"):
            H("Analiz", f"iç hata: {k} = {str(a[k])[:120]}")
    return out


# ───────────────────────── 3. günün en sağlam seçimleri ─────────────────────────
def en_saglam_tutarliligi(r: dict) -> list[dict]:
    out = []
    sec = r.get("secimler") or []
    ligler = [s.get("lig_id") or s.get("lig") for s in sec if s.get("lig_id") or s.get("lig")]
    if len(ligler) != len(set(ligler)):
        out.append(_b("hata", "En sağlam", "aynı ligden birden fazla maç seçilmiş"))
    for s in sec:
        p = s.get("olasilik") or 0
        if p < 0.75 - 1e-9:
            out.append(_b("hata", "En sağlam", f"{s.get('mac')}: olasılık %{p*100:.0f} < %75", s.get("mac")))
        if s.get("oran") is not None and s["oran"] < 1.10 - 1e-9:
            out.append(_b("hata", "En sağlam", f"{s.get('mac')}: oran {s['oran']} < 1.10", s.get("mac")))
    oz = r.get("ozet") or {}
    if sec and oz.get("p_hepsi") is not None:
        carpim = math.prod(s.get("olasilik") or 0 for s in sec)
        if abs(carpim - oz["p_hepsi"]) > 0.01:
            out.append(_b("hata", "En sağlam", f"kombine olasılık {oz['p_hepsi']} ama seçimlerin çarpımı {carpim:.3f}"))
    return out


def kombo_tutarliligi(son: dict | None) -> list[dict]:
    """🧪 KG Var + 2.5 Üst kombo kuponu: denetçiden geçmiş kupondaki sayılar kendi içinde tutarlı mı?"""
    out = []
    k = (son or {}).get("kupon") or {}
    if not k.get("ayaklar"):
        return out
    import kombo
    for c in k["ayaklar"]:
        if c["p_model"] > min(c["p_kg"], c["p_ust25"]) + 1e-6:
            out.append(_b("hata", "Kombo", f"{c['mac']}: kombo olasılığı KG/2.5 Üst olasılığından büyük", c["mac"]))
        if abs(c["olasilik"] * c["oran"] - 1 - c["deger"]) > 0.006:
            out.append(_b("hata", "Kombo", f"{c['mac']}: beklenen getiri hesabı tutmuyor", c["mac"]))
    for m in kombo.kupon_denetle(k):
        out.append(_b("hata", "Kombo", m))
    return out


# ───────────────────────── 4. tahmin defteri ─────────────────────────
def toto_tutarliligi(d: dict) -> list[dict]:
    """🎯 Spor Toto: olasılıklar, sınıflar ve kuponlar kendi içinde tutarlı mı?"""
    if not d.get("maclar"):
        return []
    import toto_kupon as TK
    import toto_program as TP
    out = []
    h = TP.hesapla(d)
    for m in d["maclar"]:
        ad = f"{m['ev']} - {m['dep']}"
        if abs(sum((m.get("p") or {}).values()) - 1) > 0.01:
            out.append(_b("hata", "Spor Toto", f"{ad}: olasılıklar 1'e tamamlanmıyor", ad))
        if not m.get("sonuc") and "varsayılan" in (m.get("kaynak") or ""):
            out.append(_b("uyari", "Spor Toto", f"{ad}: oran yok, ortalama değer kullanılıyor", ad))
    for a in h["analiz"]["maclar"].values():
        if a["sinif"] == "banko" and (a["p_fav"] < 0.6 or any(k["temiz"] is not True for k in a["kontroller"])):
            out.append(_b("hata", "Spor Toto", f"{a['sira']}. maç banko şartlarını sağlamadan banko sayılmış"))
    for ad, x in (h.get("paketler") or {}).items():
        if sum(TK.kolon(k) for k in x["kuponlar"]) != x["kolon"] or (not h["donuk"] and x["kolon"] > h["max_kolon"]):
            out.append(_b("hata", "Spor Toto", f"{ad} kuponunun kolon sayısı bütçeyle uyuşmuyor"))
        q = [x["p_en_az"][k] for k in sorted(x["p_en_az"], key=int)]
        if q != sorted(q, reverse=True):
            out.append(_b("hata", "Spor Toto", f"{ad} kuponunun ihtimal tablosu tutarsız"))
    return out


def defter_kontrolu(kayitlar: list[dict], simdi: float | None = None) -> list[dict]:
    simdi = simdi or time.time()
    out = []
    goruldu = {}
    for k in kayitlar:
        a = (k.get("anahtar"), k.get("kaynak"))
        if k.get("anahtar") and a in goruldu:
            out.append(_b("hata", "Defter", f"çift kayıt: {k.get('mac')} · {k.get('baslik')}", k.get("mac")))
        goruldu[a] = 1
    gecikmis = []
    for k in kayitlar:
        if k.get("durum") == "bekliyor" and k.get("saat"):
            try:
                t = datetime.fromisoformat(k["saat"]).timestamp()
            except ValueError:
                continue
            if simdi - t > 8 * 3600:
                gecikmis.append(k)
    if gecikmis:
        out.append(_b("uyari", "Defter", f"{len(gecikmis)} kayıt maçtan 8 saat sonra hâlâ sonuçlanmadı "
                                          f"(ör. {gecikmis[0].get('mac')})"))
    # kaynak bazında beklenenden anlamlı sapma (z ≤ −2, en az 20 sonuçlanmış kayıt)
    gr: dict[str, list] = {}
    for k in kayitlar:
        if k.get("durum") in ("kazandi", "kaybetti") and k.get("p"):
            gr.setdefault(k["kaynak"], []).append(k)
    for kaynak, ks in gr.items():
        if len(ks) < 20:
            continue
        bek = sum(k["p"] for k in ks)
        var = sum(k["p"] * (1 - k["p"]) for k in ks)
        ger = sum(k["durum"] == "kazandi" for k in ks)
        zp = (ger - bek) / math.sqrt(var) if var > 0 else 0
        if zp <= -2:
            out.append(_b("uyari", "Kalibrasyon", f"{kaynak}: {len(ks)} tahminde {ger} tuttu, beklenen {bek:.1f} "
                                                   f"(z={zp:.1f}); bu kaynağın olasılıkları fazla iyimser"))
    return out


# ───────────────────────── 1. kod ─────────────────────────
def kod_kontrolu() -> tuple[list[dict], str]:
    try:
        ortam = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")   # Windows konsolu emoji/Türkçe'de çökmesin
        r = subprocess.run([sys.executable, "kontrol.py"], cwd=KLASOR, capture_output=True, text=True,
                           timeout=600, encoding="utf-8", errors="replace", env=ortam)
        cikti = r.stdout + r.stderr
    except Exception as e:
        return [_b("hata", "Kod", f"kontrol.py çalıştırılamadı: {e}")], ""
    out = [_b("hata", "Kod", ln.strip()[2:]) for ln in cikti.splitlines() if ln.strip().startswith("✗")]
    if r.returncode != 0 and not out:
        son_satir = [ln.strip() for ln in cikti.splitlines() if ln.strip()][-3:]
        out.append(_b("hata", "Kod", f"kontrol.py başarısız (çıkış {r.returncode}): " + " | ".join(son_satir)[:300]))
    ozet = " · ".join(ln.strip()[2:] for ln in cikti.splitlines() if ln.strip().startswith("✓"))
    return out, ozet


# ───────────────────────── çalıştırma ─────────────────────────
def _ornek_maclar(api, n: int) -> list[int]:
    bugun = datetime.now().strftime("%Y-%m-%d")
    try:
        maclar = api.gunun_maclari(bugun) or []
    except Exception:
        return []
    simdi = time.time()
    canli = [m for m in maclar if m["fixture"]["status"]["short"] in CANLI]
    yakin = [m for m in maclar if m["fixture"]["status"]["short"] == "NS"
             and 0 <= (m["fixture"].get("timestamp") or 0) - simdi <= 8 * 3600]
    yakin.sort(key=lambda m: m["fixture"].get("timestamp") or 0)
    secilen = canli[: n // 2] + yakin[: n - min(len(canli), n // 2)]
    return [m["fixture"]["id"] for m in secilen][:n]


def calistir(api, neden: str = "gunluk") -> dict:
    with _KILIT:
        if _CALISIYOR["durum"]:
            return {"calisiyor": True}
        _CALISIYOR.update(durum=True, basladi=time.time())
    t0 = time.time()
    bulgular: list[dict] = []
    adimlar = []
    try:
        b, ozet = kod_kontrolu()
        bulgular += b
        adimlar.append({"ad": "Kod ve testler", "sonuc": ozet or "–", "sorun": len(b)})

        n_mac = 0
        if api is not None:
            import analyzer
            for fid in _ornek_maclar(api, ORNEK_MAC):
                try:
                    a = analyzer.mac_analizi(api, fid)
                    bulgular += analiz_tutarliligi(a)
                    n_mac += 1
                except Exception as e:
                    bulgular.append(_b("hata", "Analiz", f"maç {fid} analiz edilemedi: {str(e)[:150]}"))
            adimlar.append({"ad": "Bugünün maçları", "sonuc": f"{n_mac} maç gerçek veriyle analiz edildi",
                            "sorun": sum(1 for x in bulgular if x["alan"] not in ("Kod",))})
            try:
                import gunluk
                r = gunluk.en_saglam(api, datetime.now().strftime("%Y-%m-%d"))
                b = en_saglam_tutarliligi(r)
                bulgular += b
                adimlar.append({"ad": "Günün en sağlam seçimleri", "sonuc": f"{len(r.get('secimler') or [])} seçim", "sorun": len(b)})
            except Exception as e:
                bulgular.append(_b("uyari", "En sağlam", f"kontrol edilemedi: {str(e)[:150]}"))
        try:
            import kombo
            ks = kombo.son()
            if ks and ks.get("tarih") == datetime.now().strftime("%Y-%m-%d"):
                b = kombo_tutarliligi(ks)
                bulgular += b
                n_ayak = len((ks.get("kupon") or {}).get("ayaklar") or [])
                adimlar.append({"ad": "Kombo kuponu (deneme)", "sonuc": f"{n_ayak} ayak denetlendi" if n_ayak else "bugün kupon yok",
                                "sorun": len(b)})
        except Exception as e:
            bulgular.append(_b("uyari", "Kombo", f"kontrol edilemedi: {str(e)[:150]}"))
        try:
            import copy
            import toto_program as TP
            td = copy.deepcopy(TP.yukle())
            b = toto_tutarliligi(td)
            bulgular += b
            adimlar.append({"ad": "Spor Toto", "sonuc": f"{len(td.get('maclar') or [])} maç ve kuponlar denetlendi", "sorun": len(b)})
        except Exception as e:
            bulgular.append(_b("uyari", "Spor Toto", f"kontrol edilemedi: {str(e)[:150]}"))
        try:
            import yayin
            ks = yayin._oku()["kayitlar"]
            b = defter_kontrolu(ks)
            bulgular += b
            adimlar.append({"ad": "Tahmin defteri", "sonuc": f"{len(ks)} kayıt", "sorun": len(b)})
        except Exception as e:
            bulgular.append(_b("uyari", "Defter", f"okunamadı: {str(e)[:150]}"))

        try:
            from arayuz import SURUM
        except Exception:
            SURUM = None
        rapor = {"tarih": datetime.now().strftime("%Y-%m-%d"), "zaman": datetime.now().isoformat(timespec="seconds"),
                 "neden": neden, "surum": SURUM, "sure_sn": round(time.time() - t0),
                 "hata": sum(x["seviye"] == "hata" for x in bulgular),
                 "uyari": sum(x["seviye"] == "uyari" for x in bulgular),
                 "adimlar": adimlar, "bulgular": bulgular[:200]}
        os.makedirs(DIZIN, exist_ok=True)
        for ad in (rapor["tarih"] + ".json", "son.json"):
            with open(os.path.join(DIZIN, ad), "w", encoding="utf-8") as f:
                json.dump(rapor, f, ensure_ascii=False, indent=1)
        return rapor
    finally:
        _CALISIYOR["durum"] = False


def son() -> dict:
    try:
        with open(os.path.join(DIZIN, "son.json"), encoding="utf-8") as f:
            r = json.load(f)
    except Exception:
        r = {"yok": True}
    r["calisiyor"] = _CALISIYOR["durum"]
    if r.get("zaman"):
        r["eski"] = datetime.now() - datetime.fromisoformat(r["zaman"]) > timedelta(hours=36)
    return r


def arkaplanda(api_fn, neden="elle") -> bool:
    if _CALISIYOR["durum"]:
        return False
    threading.Thread(target=lambda: calistir(_guvenli(api_fn), neden), daemon=True).start()
    return True


def _guvenli(api_fn):
    try:
        return api_fn()
    except Exception:
        return None


def dongu(api_fn):
    """Sunucu açıkken: her gün SAAT'ten sonra bir kez (o gün yapılmadıysa) denetim çalışır."""
    time.sleep(120)
    while True:
        try:
            r = son()
            bugun = datetime.now().strftime("%Y-%m-%d")
            if datetime.now().hour >= SAAT and r.get("tarih") != bugun:
                calistir(_guvenli(api_fn), "gunluk")
        except Exception:
            pass
        time.sleep(1800)
