"""Anahtarsız yerel sohbet analisti.

Claude API'si olmadan çalışır: mesajdaki niyeti (gol, korner, sonuç, kupon, canlı maçlar…)
anahtar kelimelerle anlar, maç verisini analiz eder ve Türkçe yorum yazar.
"""
from __future__ import annotations

import etiket as ET
import datetime as dt

import analyzer

ONEMLI_LIGLER = {203, 204, 39, 140, 135, 78, 61, 2, 3, 848, 88, 94}
LIG_ADLARI = {
    "super lig": 203, "1. lig": 204, "premier": 39, "ingiltere": 39, "la liga": 140, "ispanya": 140,
    "serie a": 135, "italya": 135, "bundesliga": 78, "almanya": 78, "ligue 1": 61, "fransa": 61,
    "sampiyonlar": 2, "avrupa ligi": 3, "konferans": 848, "hollanda": 88, "portekiz": 94,
}
DURAK = set("""golcu golcusu futbolcu futbolcular oyuncu oyuncular atacak atar kart kartlar karti sari kirmizi hakem hakemi cikar cikarmi kac maci macin macta maca macini maclar yorumla yorumlar yorumlarmisin yorumlamisin misin musun olur
olurmu nasil gidiyor kazanir kazanirmi korner kornerler bana sana bunu simdi gore hakkinda analiz analizi
yapar yapabilir misin lutfen tahmin tahminin skor skoru sonuc sonucu kadar daha fazla olacak olacakmi
atar atarmi kimin hangi takim takimi canli bugun yarin dakika ikinci birinci yari devre gelir gelirmi""".split())
KUPON_MAX_MAC = 6         # kupon için en fazla analiz edilecek maç (API kotası için)


# ---------------------------------------------------------------- yardımcılar
def norm(s: str) -> str:
    s = (s or "").replace("İ", "i").replace("I", "ı").lower()
    return s.translate(str.maketrans("çğıöşüâî", "cgiosuai"))


def yz(p) -> str:
    return "–" if p is None else f"%{round(p * 100)}"


def seviye(p: float) -> str:
    if p >= 0.80: return "çok yüksek"
    if p >= 0.65: return "yüksek"
    if p >= 0.50: return "makul"
    if p >= 0.35: return "yazı-tura civarı"
    if p >= 0.20: return "düşük"
    return "çok düşük"


def var(msg: str, *kelimeler) -> bool:
    return any(k in msg for k in kelimeler)


# ---------------------------------------------------------------- yorum üreticiler
def baslik(a: dict) -> str:
    c = a.get("canli")
    if c:
        return f"⚽ {a['mac']}  {c['skor']}  ({c['dakika']}') · {a['lig']}"
    return f"⚽ {a['mac']} · {a['lig']} · maç öncesi"


def oyun_yorumu(a: dict) -> list[str]:
    c = a.get("canli")
    ev, dep = a["mac"].split(" - ", 1)
    out = []
    if not c:
        b = a["mac_oncesi_beklenen_gol"]
        fark = b["ev"] - b["dep"]
        if abs(fark) < 0.25:
            out.append(f"Kâğıt üstünde dengeli bir maç (beklenen gol {b['ev']} – {b['dep']}).")
        else:
            out.append(f"{ev if fark > 0 else dep} kâğıt üstünde daha güçlü (beklenen gol {b['ev']} – {b['dep']}).")
        return out

    xh, xa = c["xg"]["ev"], c["xg"]["dep"]
    sh, sa = c["isabetli_sut"]["ev"], c["isabetli_sut"]["dep"]
    if xh is not None and xa is not None:
        fark = xh - xa
        if abs(fark) < 0.3:
            out.append(f"Oyun dengeli: xG {xh} – {xa}, isabetli şut {sh} – {sa}.")
        else:
            ust = ev if fark > 0 else dep
            out.append(f"{ust} daha tehlikeli: xG {xh} – {xa}, isabetli şut {sh} – {sa}.")
        gol = sum(map(int, c["skor"].split("-")))
        if gol - (xh + xa) >= 0.8:
            out.append("Goller pozisyonlara göre fazla verimli geldi; oyunun temposu skorun gösterdiği kadar yüksek değil.")
        elif (xh + xa) - gol >= 0.8:
            out.append("Pozisyon üretiliyor ama gol az; skor oyunun gerisinde kalmış durumda.")
    elif sh is not None:
        out.append(f"İsabetli şut {sh} – {sa} (bu maçta xG verisi yok).")
    pos = c.get("topa_sahip_olma_ev")
    if pos is not None and abs(pos - 50) >= 12:
        out.append(f"Topa sahip olma {ev if pos > 50 else dep} lehine belirgin (%{pos:.0f} – %{100-pos:.0f}).")
    k = c["kirmizi"]
    if k["ev"] or k["dep"]:
        out.append(f"🟥 Kırmızı kart: {ev} {k['ev']} – {k['dep']} {dep}. Model eksik oyuncuyu hesaba katıyor.")
    return out


def gol_yorumu(a: dict) -> list[str]:
    o, c = a["olasiliklar"], a.get("canli")
    out = []
    if c:
        mevcut = sum(map(int, c["skor"].split("-")))
        cizgi = mevcut + 0.5
        p = o["ust"].get(str(cizgi))
        sg = a.get("sonraki_gol", {})
        if p is not None:
            out.append(f"Maçta en az bir gol daha: {yz(p)} ({seviye(p)}). Yani {cizgi} Üst.")
        ev, dep = a["mac"].split(" - ", 1)
        if sg:
            fav = ET.onde_olan(ev, dep, sg["ev"], sg["dep"])[0]
            if fav is None or abs(sg["ev"] - sg["dep"]) < 0.06:
                out.append(f"Sonraki golü kim atar: neredeyse eşit ({ev} {yz(sg['ev'])}, {dep} {yz(sg['dep'])}).")
            else:
                out.append(f"Sonraki golde favori {fav}: {ev} {yz(sg['ev'])} · {dep} {yz(sg['dep'])} · gol yok {yz(sg['yok'])}.")
        kalan = c["kalan_beklenen_gol"]
        out.append(f"Kalan süre için beklenen gol: {round(kalan['ev'] + kalan['dep'], 2)}.")
        ks = a.get("karsi_senaryo")
        if ks:
            out += ks["metin"]
    else:
        out.append(f"2.5 Üst {yz(o['ust']['2.5'])} · 1.5 Üst {yz(o['ust']['1.5'])} · 3.5 Üst {yz(o['ust']['3.5'])}.")
    out.append(f"Karşılıklı gol (KG Var): {yz(o['KG_var'])}.")
    z = a.get("zamanlama")
    if z:
        ev, dep = a["mac"].split(" - ", 1)
        out.append(f"Gol atma olasılığı{' (kalan sürede)' if c else ''}: {ev} {yz(z['ev_gol_atar'])} · {dep} {yz(z['dep_gol_atar'])}.")
        if z.get("ilk_yari_gol"):
            iy_ne = "Devreye kadar yeni gol" if c and sum(map(int, str(c.get("skor", "0-0")).split("-"))) > 0 else "İlk yarıda gol"
            out.append(f"{iy_ne}: {yz(z['ilk_yari_gol']['gol'])} ({seviye(z['ilk_yari_gol']['gol'])}).")
        if c:
            out.append(f"Önümüzdeki 10 dk'da gol: {yz(z['sonraki_10']['gol'])} · 15 dk'da: {yz(z['sonraki_15']['gol'])}.")
        if z.get("en_olasi_aralik"):
            out.append(f"En olası gol aralığı: {z['en_olasi_aralik']}.")
    return out


def sonuc_yorumu(a: dict) -> list[str]:
    x = a["olasiliklar"]["1X2"]
    ev, dep = a["mac"].split(" - ", 1)
    ad = ET.en_olasi(x, {"1": ev, "X": "beraberlik", "2": dep})
    out = [f"Maç sonucu: 1 {yz(x['1'])} · X {yz(x['X'])} · 2 {yz(x['2'])}. En olası: {ad}."]
    sk = a["olasiliklar"]["en_olasi_skorlar"][:3]
    out.append("En olası skorlar: " + ", ".join(f"{s} ({yz(p)})" for s, p in sk) +
               ". (Tek bir skor nadiren %20'yi geçer.)")
    return out


def korner_yorumu(a: dict) -> list[str]:
    k = a.get("korner")
    if not k or k.get("veri_yok"):
        return ["Bu maç için API korner verisi göndermiyor; korner tahmini yapamıyorum (genelde alt liglerde olur)."]
    out = []
    if a.get("canli") and k["ev"] is not None:
        ev, dep = a["mac"].split(" - ", 1)
        out.append(f"Şu ana kadar korner: {ev} {k['ev']} – {k['dep']} {dep} (toplam {k['mevcut']}).")
    elif a.get("canli"):
        out.append("Bu maçta canlı korner verisi gelmiyor; lig ortalamasına göre hesaplıyorum.")
    out.append(f"Maç sonu beklenen toplam korner: ~{k['beklenen_toplam']}.")
    ev, dep = a["mac"].split(" - ", 1)
    for taraf, ad in (("ev", ev), ("dep", dep)):
        t = (k.get("takim") or {}).get(taraf)
        if t:
            cizg = [(x, p) for x, p in t["ust"].items() if 0.03 < p < 0.985][:3]
            out.append(f"{ad}: şu an {t['mevcut']}, beklenen ~{t['beklenen_toplam']} · " +
                       " · ".join(f"{x} Üst {yz(p)}" for x, p in cizg))
    secili = [c for c in ("8.5", "9.5", "10.5", "11.5") if 0.05 < k["ust"][c] < 0.97]
    if secili:
        out.append("Korner Üst: " + " · ".join(f"{c} {yz(k['ust'][c])}" for c in secili) + ".")
    out.append("Not: Korner modeli basittir (ortalama + canlı tempo). Gol modeli kadar güvenilir değil.")
    return out


def kart_yorumu(a: dict) -> list[str]:
    kt = a.get("kart")
    if not kt:
        return ["Bu maç için kart tahmini yapılamadı."]
    ev, dep = a["mac"].split(" - ", 1)
    out = []
    hk = kt.get("hakem") or {}
    if hk.get("ad"):
        if hk.get("mac"):
            out.append(f"👨‍⚖️ Hakem {hk['ad']}: bu ligde maç başı {hk['sari_mac']} sarı, {hk['kirmizi_mac']} kırmızı "
                       f"({hk['mac']} maç){' · ' + hk['tarz'] if hk.get('tarz') else ''}. Lig ortalaması {kt['lig_sari_mac']}.")
        else:
            out.append(f"👨‍⚖️ Hakem {hk['ad']}: istatistik henüz yok, lig ortalamasını kullanıyorum.")
    t = kt["takim"]
    out.append(f"Şu an kart: {ev} {t['ev']['mevcut']} – {t['dep']['mevcut']} {dep}. Maç sonu beklenen toplam: ~{kt['beklenen_toplam']}.")
    for taraf, ad in (("ev", ev), ("dep", dep)):
        cz = [(x, p) for x, p in t[taraf]["ust"].items() if 0.03 < p < 0.985][:3]
        out.append(f"{ad}: beklenen ~{t[taraf]['beklenen_toplam']} · " + " · ".join(f"{x} Üst {yz(p)}" for x, p in cz))
    cz = [(x, p) for x, p in kt["toplam_ust"].items() if 0.03 < p < 0.985][:4]
    out.append("Toplam kart: " + " · ".join(f"{x} Üst {yz(p)}" for x, p in cz))
    out.append(f"Kırmızı kart çıkma olasılığı: {yz(kt['kirmizi']['kalan_olasilik'])}.")
    return out


def golcu_yorumu(a: dict) -> list[str]:
    g = a.get("golcu")
    if not g:
        return ["Bu maç için oyuncu verisi alınamadı."]
    ev, dep = a["mac"].split(" - ", 1)
    out = ["⚽ Kim gol atar" + (" (kalan sürede):" if a.get("canli") else ":")]
    for taraf, ad in (("ev", ev), ("dep", dep)):
        gt = g.get(taraf)
        if not gt:
            continue
        out.append(f"{ad}:" + ("" if gt["kadro_aciklandi"] else " (kadro açıklanmadı, tahmini 11)"))
        for o in gt["oyuncular"][:4]:
            out.append(f"  • {o['ad']} {yz(o['olasilik'])} · sezonda {o['sezon_gol']} gol"
                       + (f" · bu maçta {o['mac_isabet']} isabetli şut" if o.get("mac_isabet") else "")
                       + (f" · oran {o['oran']:.2f}" if o.get("oran") else "")
                       + (f" · adil {1 / o['olasilik']:.2f}" if o["olasilik"] > 0.01 else ""))
    return out


def deger_yorumu(a: dict) -> list[str]:
    d = a.get("degerli_bahisler") or []
    if a.get("oran_hatasi") or a.get("oran_sayisi") == 0:
        return ["Bu maç için oran verisi gelmedi, değer hesabı yapamıyorum."]
    if not d:
        return ["Oranlarla modelim arasında belirgin bir fark yok. Bu maçta şu an değerli bahis görmüyorum."]
    out = ["💡 Değerli görünen bahisler:"]
    for b in d[:3]:
        u = " ⚠ (fark şüpheli derecede büyük)" if b.get("uyari") else ""
        out.append(f"  • {b['bahis']} @ {b['oran']}: model {yz(b['model_olasiligi'])}, oran {yz(b['oranin_ima_ettigi'])} "
                   f"ima ediyor → beklenen değer +%{round(b['beklenen_deger']*100)}, kasanın en fazla %{b['onerilen_kasa_yuzdesi']}'si{u}")
    return out


def benim_yorumum(a: dict) -> str:
    c, o = a.get("canli"), a["olasiliklar"]
    d = [b for b in (a.get("degerli_bahisler") or []) if not b.get("uyari")]
    if d:
        b = d[0]
        return (f"🧠 Benim yorumum: Bu maçta oynanacak bir şey varsa {b['bahis']} @ {b['oran']}. "
                f"Model bunu oranın ima ettiğinden daha olası buluyor. Yine de tek bahis, küçük miktar.")
    if c:
        dk = c["dakika"]
        p_gol = 1 - (a.get("sonraki_gol", {}).get("yok") or 0)
        if dk >= 75 and p_gol < 0.35:
            return "🧠 Benim yorumum: Maç bitime yaklaşıyor ve gol ihtimali düşük; oyun kapanıyor. Burada risk almaya gerek yok."
        if p_gol >= 0.7 and dk < 70:
            return ("🧠 Benim yorumum: Gol ihtimali yüksek ama oranlar da bunu zaten fiyatlıyor. "
                    "Oran yükselirse (birkaç dakika golsüz geçerse) Üst daha cazip hale gelir; takipte kalın.")
        return "🧠 Benim yorumum: Şu an net bir avantaj yok. Beklemek de bir karardır. Birkaç dakika sonra tekrar bakalım."
    fav = max(o["1X2"], key=o["1X2"].get)
    if o["1X2"][fav] >= 0.6:
        return "🧠 Benim yorumum: Favori belli ama oranı muhtemelen düşük. Tek başına oynamak yerine canlıda ilk 15 dakikayı izlemek daha akıllıca."
    return "🧠 Benim yorumum: Dengeli bir maç; maç öncesi yerine canlıda oyunun nasıl başladığını görmek daha fazla bilgi verir."


def tam_yorum(a: dict, odak: str | None = None) -> str:
    satirlar = [baslik(a), ""]
    if odak == "korner":
        satirlar += korner_yorumu(a)
    elif odak == "kart":
        satirlar += kart_yorumu(a)
    elif odak == "golcu":
        satirlar += golcu_yorumu(a)
    elif odak == "gol":
        satirlar += oyun_yorumu(a) + [""] + gol_yorumu(a)
    elif odak == "sonuc":
        satirlar += oyun_yorumu(a) + [""] + sonuc_yorumu(a)
    else:
        satirlar += (oyun_yorumu(a) + [""] + gol_yorumu(a) + [""] + sonuc_yorumu(a) + [""] + korner_yorumu(a)
                     + [""] + kart_yorumu(a))
    sg = [x for x in (a.get("sinyaller") or []) if x["seviye"] != "bilgi"]
    if sg:
        emo = {"yesil": "🟢", "sari": "🟡", "kirmizi": "🔴"}
        satirlar += ["", "🚦 Sinyaller:"] + [
            f"  {emo[x['seviye']]} {x['baslik']} {yz(x['olasilik'])} → {x['oneri']}"
            + (f" · piyasa oranı {x['oran']:.2f}" if x.get("oran") else "")
            + (f" · adil oran {x['adil_oran']}" if x.get("adil_oran") else "") for x in sg[:8]]
    satirlar += ["", *deger_yorumu(a), "", benim_yorumum(a)]
    if a.get("veri_kalitesi", "").startswith("zayıf"):
        satirlar.append("ℹ Bu maç için takım istatistiği bulunamadı; tahminler lig ortalamasına dayanıyor.")
    return "\n".join(satirlar)


# ---------------------------------------------------------------- ana sınıf
class YerelAnalist:
    def __init__(self, api):
        self.api = api
        self.son_mac: int | None = None
        self.onceki: dict[int, dict] = {}

    def _mac_listesi(self) -> list[dict]:
        canli = self.api.canli_maclar()
        try:
            bugun = self.api.gunun_maclari(dt.date.today().isoformat())
        except Exception:
            bugun = []
        gorulen, tum = set(), []
        for f in canli + bugun:
            if f["fixture"]["id"] not in gorulen:
                gorulen.add(f["fixture"]["id"]); tum.append(f)
        return tum

    def _mesajdaki_mac(self, msg: str) -> int | None:
        kelimeler = [w.strip(".!'\"") for w in msg.replace("?", " ").replace(",", " ").split()]
        kelimeler = [w.split("'")[0] for w in kelimeler]
        kelimeler = [w for w in kelimeler if len(w) >= 4 and w not in DURAK]
        if not kelimeler:
            return None
        en_iyi, puan = None, 0
        for f in self._mac_listesi():
            adlar = norm(f["teams"]["home"]["name"] + " " + f["teams"]["away"]["name"])
            p = sum(1 for w in kelimeler if w in adlar)
            canli = f["fixture"]["status"]["short"] in analyzer.CANLI_DURUMLAR
            if p and (p > puan or (p == puan and canli)):
                en_iyi, puan = f["fixture"]["id"], p
        return en_iyi

    def _lig(self, msg: str) -> int | None:
        for ad, lid in LIG_ADLARI.items():
            if ad in msg:
                return lid
        return None

    # ------------------------------------------------------------ niyetler
    def canli_liste(self, msg: str) -> str:
        lig = self._lig(msg)
        r = self.api.canli_maclar(lig)
        if not r:
            return "Şu an " + ("bu ligde " if lig else "") + "canlı maç yok. Tarih seçerek günün maçlarına bakabilirsiniz."
        r.sort(key=lambda f: (f["league"]["id"] not in ONEMLI_LIGLER, f["league"]["name"]))
        satir = [f"🔴 Şu an {len(r)} canlı maç var" + (" (ilk 25)" if len(r) > 25 else "") + ":"]
        for f in r[:25]:
            s = analyzer.mac_ozeti(f)
            satir.append(f"  • {s['mac']}  {s['skor']}  ({s['dakika']}') · {s['lig']}")
        satir.append("\nBir maçı yorumlamamı isterseniz soldan tıklayın ya da takım adını yazın.")
        return "\n".join(satir)

    def kupon(self, msg: str) -> str:
        lig = self._lig(msg)
        adaylar = self.api.canli_maclar(lig)
        tur = "canlı"
        if len(adaylar) < 2:
            bugun = self.api.gunun_maclari(dt.date.today().isoformat())
            adaylar = [f for f in bugun if f["fixture"]["status"]["short"] == "NS"
                       and (f["league"]["id"] == lig if lig else f["league"]["id"] in ONEMLI_LIGLER)]
            tur = "bugünkü"
        if not adaylar:
            return "Kupon için uygun maç bulamadım (canlı ya da bugün oynanacak büyük lig maçı yok)."
        adaylar.sort(key=lambda f: f["league"]["id"] not in ONEMLI_LIGLER)
        adaylar = adaylar[:KUPON_MAX_MAC]

        guvenli, degerli = [], []
        for f in adaylar:
            try:
                a = analyzer.mac_analizi(self.api, f["fixture"]["id"])
            except Exception:
                continue
            sec = [s for s in a.get("oranli_secimler", []) if s["oran"] >= 1.20]
            if sec:
                s = max(sec, key=lambda s: s["model_olasiligi"])
                guvenli.append((a["mac"], s))
            for b in a.get("degerli_bahisler", []):
                if not b.get("uyari") and b["model_olasiligi"] >= 0.40:
                    degerli.append((a["mac"], b)); break

        satir = [f"🎫 {len(adaylar)} {tur} maçı inceledim.", ""]
        if not guvenli and not degerli:
            return "\n".join(satir + ["Bu maçlarda oran verisi gelmedi, kupon öneremiyorum."])

        def yaz(baslik_, liste):
            liste = liste[:3]
            toplam_oran, toplam_p = 1.0, 1.0
            satir.append(baslik_)
            for mac, s in liste:
                toplam_oran *= s["oran"]; toplam_p *= s["model_olasiligi"]
                satir.append(f"  • {mac}: {s['bahis']} @ {s['oran']} (tutma olasılığı {yz(s['model_olasiligi'])})")
            satir.append(f"  → Toplam oran {toplam_oran:.2f} · kuponun TAMAMININ tutma olasılığı {yz(toplam_p)} "
                         f"· beklenen değer {'+' if toplam_p*toplam_oran >= 1 else ''}{round((toplam_p*toplam_oran-1)*100)}%")
            satir.append("")

        if guvenli:
            guvenli.sort(key=lambda t: t[1]["model_olasiligi"], reverse=True)
            yaz("1) En yüksek olasılıklı seçimler (düşük risk, düşük oran):", guvenli)
        if degerli:
            degerli.sort(key=lambda t: t[1]["beklenen_deger"], reverse=True)
            yaz("2) Değer kuponu (oranı modelime göre yüksek kalmış seçimler):", degerli)

        satir.append("🧠 Benim yorumum: Garanti kupon diye bir şey yok; her eklenen maç tutma ihtimalini düşürür. "
                     "2–3 maçı geçmeyin. Değer kuponunu tercih edin, kasanızın küçük bir kısmıyla oynayın.")
        if self.api.kalan_istek:
            satir.append(f"(Kalan API isteği: {self.api.kalan_istek})")
        return "\n".join(satir)

    def yardim(self) -> str:
        return ("Merhaba! Bana şunları sorabilirsiniz:\n"
                "  • \"Şu an hangi maçlar var?\" / \"Süper Lig'de canlı maçlar\"\n"
                "  • \"Bu maçı yorumla\" (soldan maç seçiliyken) ya da \"Fenerbahçe maçı nasıl gidiyor?\"\n"
                "  • \"Gol olur mu?\", \"Korner kaç olur?\", \"Kim kazanır?\"\n"
                "  • \"Bana kupon yap\" / \"Premier Lig'den kupon\"\n"
                "Her cevapta olasılıkları, değerli bahisleri ve kendi yorumumu veririm.")

    # ------------------------------------------------------------ giriş noktası
    def sor(self, mesaj: str, secili: int | None = None) -> str:
        msg = norm(mesaj)
        try:
            if var(msg, "kupon", "kombine", "garanti", "banko") and not (secili or self._mesajdaki_mac(msg)):
                return self.kupon(msg)
            if var(msg, "hangi mac", "canli mac", "su an mac", "maclar var", "listele", "kac mac"):
                return self.canli_liste(msg)

            hedef = self._mesajdaki_mac(msg) or secili or self.son_mac
            odaklar = [o for o, kel in (("golcu", ("golcu", "kim gol", "futbolcu", "oyuncu", "gol atar", "golu kim")),
                                         ("korner", ("korner", "corner", "kose")),
                                         ("kart", ("kart", "sari", "kirmizi", "hakem")),
                                         ("gol", ("gol", "ust", "alt ", "kg", "karsilikli")),
                                         ("sonuc", ("kazan", "sonuc", "galip", "beraber", "kim ", "skor")))
                       if var(msg, *kel)]
            odak = "golcu" if "golcu" in odaklar else (odaklar[0] if len(odaklar) == 1 else None)
            if hedef:
                self.son_mac = hedef
                a = analyzer.mac_analizi(self.api, hedef, oyuncular=True)
                if not a.get("canli") and a.get("durum") in ("NS", "TBD"):
                    try:
                        import onyorum
                        a["_on_yorum"] = onyorum.uret(self.api, a)
                    except Exception:
                        pass
                cevap, durum = akilli_cevap(a, mesaj, self.onceki.get(hedef))
                self.onceki[hedef] = durum
                return cevap
            if var(msg, "selam", "merhaba", "yardim", "ne yap", "nasil"):
                return self.yardim()
            return ("Hangi maçtan bahsettiğinizi bulamadım. Soldan bir maça tıklayın ya da takım adını yazın "
                    "(örn. \"Galatasaray maçı\"). \"Şu an hangi maçlar var?\" diye de sorabilirsiniz.")
        except Exception as e:
            return f"Veri alınırken hata oluştu: {e}"


# ================================================================ akıllı (bağlama duyarlı) cevap
import hashlib


def _sec(secenekler: list[str], tohum: str) -> str:
    """Aynı durumda aynı, farklı durumda farklı ifade: kalıp tekrarını kırar."""
    i = int(hashlib.md5(tohum.encode()).hexdigest(), 16) % len(secenekler)
    return secenekler[i]


def _kelime(p: float, yesil=0.70, sari=0.45) -> str:
    return "güçlü" if p >= yesil else "olabilir" if p >= sari else "zayıf"


def gidisat_metni(a: dict) -> list[str]:
    g, ev_dep = a.get("gidisat"), a["mac"].split(" - ", 1)
    ev, dep = ev_dep
    out = []
    if g:
        def ad(t):
            return ev if t == "ev" else dep
        parca = []
        for t in ("ev", "dep"):
            bits = []
            if g["sut"][t]:
                bits.append(f"{int(g['sut'][t])} şut" + (f" ({int(g['isabet'][t])} isabetli)" if g["isabet"][t] else ""))
            if g["korner"][t]:
                bits.append(f"{int(g['korner'][t])} korner")
            if g["kart"][t]:
                bits.append(f"{int(g['kart'][t])} kart")
            parca.append(f"{ad(t)} " + (", ".join(bits) if bits else "kayda değer bir şey üretmedi"))
        b = g["baski"]["taraf"]
        bas = (f"Son {g['aralik_dk']} dakikada ({g['bas_dk']}'–{g['bit_dk']}') "
               + (_sec([f"{ad(b)} baskıyı ele aldı", f"oyun {ad(b)} yarı sahasında oynanıyor", f"{ad(b)} ağırlık koydu"], a["mac"] + str(g["bit_dk"]))
                  if b != "dengeli" else _sec(["oyun dengeli gidiyor", "iki takım da birbirini tartıyor", "belirgin bir üstünlük yok"], a["mac"] + str(g["bit_dk"]))))
        out.append(bas + ": " + "; ".join(parca) + ".")
        for p, takim in (("p_ev_gol", ev), ("p_dep_gol", dep)):
            if p in g:
                once, simdi = g[p]["once"], g[p]["simdi"]
                if once is not None and simdi is not None and abs(simdi - once) >= 0.06:
                    yon = "yükseldi" if simdi > once else "düştü"
                    out.append(f"{takim} için gol olasılığı {yz(once)} → {yz(simdi)} {yon}.")
    olaylar = a.get("son_olaylar") or []
    if olaylar:
        out.append("Son olaylar: " + " · ".join(olaylar[-4:]))
    if not out:
        out.append("Gidişatı ölçmek için en az birkaç dakikalık veri gerekiyor; birazdan tekrar sorun.")
    return out


def eylem_metni(a: dict) -> list[str]:
    import kayit
    sg = a.get("sinyaller") or []
    aday = kayit.kupon_adaylari(sg)
    out = []
    if aday:
        x = aday[0]
        satir = f"🎯 Şu an en mantıklısı: **{x['baslik']}** (%{round(x['olasilik']*100)}, adil oran {x['adil_oran']})"
        if x.get("oran"):
            d = x["olasilik"] * x["oran"] - 1
            satir += f" · piyasa {x['oran']:.2f} → " + ("değerli" if d >= 0.03 else "oran düşük, değer yok")
        if x.get("gecerlilik_dk") is not None:
            satir += f" · olay olmazsa ~{x['gecerlilik_dk']} dk geçerli"
        out.append(satir + ".")
        out.append("İddaa'daki oran adil orandan yüksekse oynanabilir; değilse geçin.")
        if len(aday) > 1:
            out.append("Alternatif: " + " · ".join(f"{y['baslik']} (%{round(y['olasilik']*100)})" for y in aday[1:]) + ".")
    else:
        dar = [x for x in sg if x["seviye"] == "yesil" and (x.get("gecerlilik_dk") or 99) < 3]
        out.append(_sec(["⏸ Şu an oynanacak net bir fırsat yok; beklemek de bir karar.",
                         "⏸ Şimdilik pas geçmek en doğrusu, net bir avantaj görmüyorum.",
                         "⏸ Şu an girilecek bir pozisyon yok."], a["mac"] + str((a.get("canli") or {}).get("dakika"))))
        if dar:
            out.append(f"({dar[0]['baslik']} yeşil ama süresi dar, yetişemeyebilirsiniz.)")
    yakin = [x for x in sg if x.get("yakin")][:2]
    if yakin:
        out.append("👀 Takipte: " + " · ".join(f"{x['baslik']} (%{round(x['olasilik']*100)})" for x in yakin)
                   + ". Bir şut ya da korner bunları yeşile çevirebilir.")
    return out


def odak_metni(a: dict, odak: str) -> list[str]:
    ev, dep = a["mac"].split(" - ", 1)
    c, z, o = a.get("canli"), a.get("zamanlama") or {}, a["olasiliklar"]
    if odak == "gol":
        out = []
        if c:
            mevcut = sum(map(int, c["skor"].split("-")))
            p = o["ust"].get(str(mevcut + 0.5))
            out.append(f"Maçın kalanında en az bir gol: {yz(p)} ({_kelime(p or 0)}). "
                       f"{ev} atar {yz(z.get('ev_gol_atar'))}, {dep} atar {yz(z.get('dep_gol_atar'))}.")
            if z.get("sonraki_10"):
                out.append(f"Önümüzdeki 10 dakikada gol {yz(z['sonraki_10']['gol'])}; en olası aralık {z.get('en_olasi_aralik')}.")
            if z.get("ilk_yari_gol"):
                out.append(f"Devre bitmeden gol: {yz(z['ilk_yari_gol']['gol'])}.")
        else:
            out.append(f"2.5 Üst {yz(o['ust']['2.5'])}, KG Var {yz(o['KG_var'])}; {ev} gol atar {yz(z.get('ev_gol_atar'))}, {dep} {yz(z.get('dep_gol_atar'))}.")
        g = a.get("golcu") or {}
        en = [(t, (g.get(t) or {}).get("oyuncular", [None])[0]) for t in ("ev", "dep")]
        en = [(t, x) for t, x in en if x]
        if en:
            out.append("Atarsa en olası: " + ", ".join(f"{x['ad']} {yz(x['olasilik'])}" for _, x in en) + ".")
        return out
    if odak == "korner":
        k = a.get("korner") or {}
        if k.get("veri_yok") or not k.get("takim"):
            return ["Bu maç için korner verisi gelmiyor, korner yorumu yapamıyorum."]
        out = [f"Korner şu an {ev} {k['takim']['ev']['mevcut']} – {k['takim']['dep']['mevcut']} {dep}; maç sonu toplam beklenti ~{k.get('beklenen_toplam')}."]
        for t, ad in (("ev", ev), ("dep", dep)):
            tt = k["takim"][t]
            cz = [(float(x), p) for x, p in tt["ust"].items() if 0.05 < p < 0.985]
            gc = [q for q in cz if q[1] >= 0.70]
            if gc:
                x, p = gc[-1]
                out.append(f"{ad}: {x} Üst {yz(p)} (güçlü) · sonraki 10 dk korner {yz(tt['sonraki_10dk'])}.")
            elif cz:
                x, p = cz[0]
                out.append(f"{ad}: {x} Üst bile {yz(p)} ({_kelime(p)}), korner üretimi düşük.")
        return out
    if odak == "kart":
        kt = a.get("kart")
        if not kt:
            return ["Kart verisi yok."]
        hk = kt.get("hakem") or {}
        out = [f"Kart şu an {ev} {kt['takim']['ev']['mevcut']} – {kt['takim']['dep']['mevcut']} {dep}; toplam beklenti ~{kt['beklenen_toplam']}."]
        if hk.get("mac"):
            out.append(f"Hakem {hk['ad']} bu ligde maç başı {hk['sari_mac']} sarı gösteriyor" + (f" ({hk['tarz']})" if hk.get("tarz") else "") + ".")
        cz = [(float(x), p) for x, p in kt["toplam_ust"].items() if 0.05 < p < 0.985]
        gc = [q for q in cz if q[1] >= 0.70]
        if gc:
            out.append(f"Toplam kart {gc[-1][0]} Üst {yz(gc[-1][1])} güçlü görünüyor.")
        out.append(f"Kırmızı kart ihtimali {yz(kt['kirmizi']['kalan_olasilik'])}.")
        return out
    if odak == "sonuc":
        x = o["1X2"]
        ad = ET.en_olasi(x, {"1": ev, "X": "beraberlik", "2": dep})
        sk = o["en_olasi_skorlar"][:3]
        return [f"Maç sonucu: {ev} {yz(x['1'])}, beraberlik {yz(x['X'])}, {dep} {yz(x['2'])}; en olası {ad}.",
                "Skor olarak: " + ", ".join(f"{s} {yz(p)}" for s, p in sk) + " (tek bir skor nadiren %20'yi geçer)."]
    if odak == "golcu":
        return golcu_yorumu(a)[1:]
    if odak == "iyms":
        y = a.get("yarilar") or {}
        if y.get("durum") in (None, "yok"):
            return ["İY/MS hesabı için yeterli veri yok."]
        en = ", ".join(f"{k} {yz(p)}" for k, p in y["en_olasi"])
        iy2 = y["ikinci_yari"]
        dg = y["daha_golcu_yari"]
        return [f"🔀 İY/MS en olası: {en}" + (f" (ilk yarı {y['iy_skor']} bitti)." if y.get("iy_skor") else "."),
                f"2. yarı sonucu: 1 {yz(iy2['1'])} · 0 {yz(iy2['0'])} · 2 {yz(iy2['2'])}; geri dönüş (1/2 ya da 2/1) {yz(y['donus'])}.",
                f"Daha golcü yarı: 2. yarı {yz(dg['2y'])}, 1. yarı {yz(dg['iy'])}, eşit {yz(dg['esit'])}."]
    if odak == "ilkyari":
        iy = a.get("ilk_yari") or {}
        if iy.get("durum") == "bitti":
            kim = [ad for ad, x in ((ev, iy.get("ev_atti")), (dep, iy.get("dep_atti"))) if x]
            return [f"⏱ İlk yarı {iy['skor']} bitti: " + (f"gol oldu ({', '.join(kim)} attı)." if iy["gol_oldu"] else "ilk yarıda gol olmadı.")]
        if iy.get("durum") not in ("once", "canli"):
            return ["İlk yarı hesabı için yeterli veri yok."]
        p = iy["p_ek_gol"] if iy["gol_oldu"] else iy["p_gol"]
        ne = "Devreye kadar yeni gol" if iy["gol_oldu"] else "İlk yarıda gol"
        karar = "🟢 olur (güçlü)" if p >= .70 else "🟡 olabilir" if p >= .55 else "🔴 zayıf, İY 0.5 Alt tarafı"
        ig = iy["ilk_gol"]
        kim_ad, _ = ET.onde_olan(ev, dep, ig["ev"], ig["dep"])
        out = [f"⏱ {ne}: {yz(p)} → {karar}" + (f"; gol olursa ortalama ~{iy['ilk_gol_dk']}. dakikada." if iy.get("ilk_gol_dk") else "."),
               f"{ev} ilk yarıda atar {yz(iy['p_ev_atar'])} · {dep} atar {yz(iy['p_dep_atar'])} · iki takım da atar {yz(iy['p_iki_taraf'])}.",
               f"{'Sıradaki' if iy['gol_oldu'] else 'İlk'} golü atan: {ev} {yz(ig['ev'])}, {dep} {yz(ig['dep'])} (gol yok {yz(ig['yok'])}) → " + (f"gol olursa büyük ihtimalle {kim_ad}." if kim_ad else "gol olursa iki taraf da yakın, belirgin favori yok."),
               f"İY sonucu 1 {yz(iy['sonuc']['1'])} · 0 {yz(iy['sonuc']['0'])} · 2 {yz(iy['sonuc']['2'])}; İY 1.5 Üst {yz(iy['ust_15'])}."]
        oy = [(t, (iy.get("golcu") or {}).get(t) or []) for t in ("ev", "dep")]
        en = [x[0] for _, x in oy if x]
        if en:
            en.sort(key=lambda o: -o["olasilik"])
            out.append("İlk yarıda gol atma olasılığı en yüksek: " + ", ".join(f"{o['ad']} {yz(o['olasilik'])}" for o in en[:3]) + ".")
        return out
    if odak == "kupon":
        k = a.get("kupon")
        if k:
            return [f"🎫 Sistem kuponu ({k['tur']}): " + " + ".join(f"{y['baslik']} (%{round(y['olasilik']*100)})" for y in k["ayaklar"])
                    + f" → birlikte tutma olasılığı {yz(k['olasilik'])}, toplam oran ~{k['oran']}."]
        return ["Bu maçta kupona girecek kadar yeşil sinyal yok (en az 2 yeşil, oynamaya yetecek süre gerekir)."]
    return []


def _niyetler(msg: str) -> list[str]:
    tablo = [("detay", ("detay", "tum analiz", "full", "her sey")),
             ("iyms", ("iy/ms", "iy ms", "iyms", "ilk yari mac sonucu", "ilk yari / mac", "ikinci yari", "2. yari", "geri donus")),
             ("ilkyari", ("ilk yari", "ilkyari", "iy ", "iy gol", "devre", "ilk 45")),
             ("kupon", ("kupon", "kombine")),
             ("golcu", ("golcu", "kim gol", "futbolcu", "oyuncu", "golu kim")),
             ("korner", ("korner", "corner", "kose")),
             ("kart", ("kart", "sari", "kirmizi", "hakem")),
             ("gol", ("gol", "ust", "alt ", "kg", "karsilikli")),
             ("sonuc", ("kazan", "sonuc", "galip", "beraber", "skor")),
             ("gidisat", ("gidisat", "nasil gidiyor", "baski", "durum", "ne oluyor", "son dakika")),
             ("oneri", ("ne oyna", "oynayayim", "ne yap", "oneri", "tavsiye", "mantikli", "simdi", "girilir", "yorumla"))]
    n = [ad for ad, kel in tablo if any(k in msg for k in kel)]
    if "golcu" in n and "gol" in n:
        n.remove("gol")
    if "iyms" in n:
        n = ["iyms"] + [x for x in n if x not in ("iyms", "ilkyari", "sonuc")]
    elif "ilkyari" in n:
        n = ["ilkyari"] + [x for x in n if x not in ("gol", "golcu", "ilkyari")]
    return n


def akilli_cevap(a: dict, mesaj: str, onceki: dict | None) -> tuple[str, dict]:
    msg = norm(mesaj)
    niyet = _niyetler(msg)
    if "detay" in niyet:
        return tam_yorum(a), _durum(a)
    ev, dep = a["mac"].split(" - ", 1)
    c = a.get("canli")
    bas = f"⚽ {ev} {c['skor'].replace('-', ' – ')} {dep} · {c['dakika']}'" if c else f"⚽ {a['mac']} · maç öncesi"
    satir = [bas]

    # Son sorudan bu yana değişenler
    if onceki and c and onceki.get("dk") is not None and c["dakika"] - onceki["dk"] >= 2:
        degisim = [f"Son sorunuzdan bu yana {c['dakika'] - onceki['dk']} dk geçti"]
        if onceki["skor"] != c["skor"]:
            degisim.append(f"skor {onceki['skor']} → {c['skor']}")
        yeni = [b for b in _durum(a)["yesil"] if b not in onceki["yesil"]]
        dusen = [b for b in onceki["yesil"] if b not in _durum(a)["yesil"]]
        if yeni:
            degisim.append("yeni yeşil: " + ", ".join(yeni[:2]))
        if dusen:
            degisim.append("yeşilden düşen: " + ", ".join(dusen[:2]))
        satir.append("🔁 " + "; ".join(degisim) + ".")

    odaklar = [n for n in niyet if n not in ("oneri", "gidisat")]
    for od in odaklar[:2]:
        satir += [""] + odak_metni(a, od)
    if c and (not odaklar or "gidisat" in niyet):
        satir += ["", "📈 " + gidisat_metni(a)[0]] + gidisat_metni(a)[1:]
    durum = _durum(a)
    if c:
        eylem = eylem_metni(a)
        durum["eylem"] = eylem[0]
        ayni = onceki and onceki.get("eylem") == eylem[0] and c["dakika"] - (onceki.get("dk") or 0) < 3
        if ayni and "oneri" not in niyet:
            baslik = eylem[0].split("**")[1] if "**" in eylem[0] else None
            satir += ["", f"🎯 Önerim değişmedi: {baslik}." if baslik
                      else "⏸ Önerim değişmedi: şu an girilecek net bir fırsat yok."]
        else:
            satir += [""] + eylem
    elif a.get("_on_yorum") and (not odaklar or "oneri" in niyet):
        import onyorum
        satir += onyorum.metin(a["_on_yorum"])
    elif not odaklar:
        satir += [""] + odak_metni(a, "sonuc") + odak_metni(a, "gol")
    return "\n".join(satir).replace("**", ""), durum


def _durum(a: dict) -> dict:
    c = a.get("canli") or {}
    return {"dk": c.get("dakika"), "skor": c.get("skor"),
            "yesil": [x["baslik"] for x in (a.get("sinyaller") or []) if x["seviye"] == "yesil"]}


def baglam_ozeti(a: dict) -> dict:
    """Claude'a gönderilecek kısa, öz maç bağlamı."""
    c = a.get("canli") or {}
    sg = [{k: x.get(k) for k in ("baslik", "seviye", "olasilik", "oran", "adil_oran", "gecerlilik_dk", "yakin")}
          for x in (a.get("sinyaller") or []) if x["seviye"] != "bilgi"][:14]
    g = a.get("golcu") or {}
    return {
        "mac": a["mac"], "lig": a["lig"], "dakika": c.get("dakika"), "skor": c.get("skor"), "durum": a.get("durum"),
        "istatistik": {k: c.get(k) for k in ("xg", "isabetli_sut", "toplam_sut", "kirmizi", "sari", "topa_sahip_olma_ev")},
        "korner": {k: (a.get("korner") or {}).get(k) for k in ("ev", "dep", "beklenen_toplam")},
        "gidisat_son_10dk": a.get("gidisat"), "son_olaylar": a.get("son_olaylar"),
        "olasiliklar": a["olasiliklar"], "zamanlama": {k: (a.get("zamanlama") or {}).get(k) for k in
                                                       ("ev_gol_atar", "dep_gol_atar", "sonraki_10", "en_olasi_aralik", "ilk_yari_gol")},
        "sinyaller": sg,
        "golculer": {t: [(o["ad"], o["olasilik"]) for o in (g.get(t) or {}).get("oyuncular", [])[:3]] for t in ("ev", "dep")},
        "hakem": (a.get("kart") or {}).get("hakem"), "sistem_kuponu": a.get("kupon"),
        "iy_ms_ve_2_yari": {k: (a.get("yarilar") or {}).get(k) for k in ("iy_skor", "iy_ms", "ikinci_yari", "daha_golcu_yari", "donus")},
        "ilk_yari": {k: v for k, v in (a.get("ilk_yari") or {}).items() if k != "golcu"} | (
            {"ilk_yari_golculer": {t: [(o["ad"], o["olasilik"]) for o in ((a.get("ilk_yari") or {}).get("golcu") or {}).get(t, [])[:3]]
                                   for t in ("ev", "dep")}} if (a.get("ilk_yari") or {}).get("golcu") else {}),
    }
