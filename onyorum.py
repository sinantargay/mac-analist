"""🗒 Maç öncesi yorum: canlı maçtaki "gidişat + şu an en mantıklısı" yorumunun maç öncesi karşılığı.

Her maç için (başlamamış) şu bölümleri kaynağıyla birlikte yazar:
  tablo/motivasyon · son 6 maç formu (İY eğilimiyle) · eksikler · ilk 11 · aralarındaki maçlar ·
  piyasa ne diyor · yarılar · 🎯 karar (oyna / izle / pas)

Disiplin kuralları (KUPON_KURALLARI.md ile aynı):
  * Olasılıklar piyasaya demirlidir (marjı çıkarılmış piyasa %80 + model %20; gunluk.mac_ozeti).
  * Sınamada güvenilir çıkmayan yarı pazarları önerilmez (gunluk.sinama_engeli).
  * Önceden duyurulmuş eksik ve 6 maçlık eğilimler "avantaj" sayılmaz; yalnız bağlam olarak yazılır.
  * Değer küçükse (+%3'ün altı) karar "pas"tır.
"""
from __future__ import annotations

import threading
import time

ONBELLEK: dict[int, tuple[float, dict]] = {}
_KILIT = threading.Lock()
TTL = 600                      # 10 dk: ilk 11 açıklanınca yorum tazelenir
DEGER_ESIK = 0.03
BASLAMADI = {"NS", "TBD", "PST"}


def _yz(p) -> str:
    return "–" if p is None else f"%{round(p * 100)}"


def _son_maclar(api, tid: int, n: int = 6) -> list[dict]:
    try:
        r = api.get("fixtures", ttl=3600, team=tid, last=n, timezone="Europe/Istanbul") or []
    except Exception:
        return []
    out = []
    for f in r:
        if f["goals"]["home"] is None:
            continue
        ev = f["teams"]["home"]["id"] == tid
        ht = (f.get("score") or {}).get("halftime") or {}
        at, ye = (f["goals"]["home"], f["goals"]["away"]) if ev else (f["goals"]["away"], f["goals"]["home"])
        hi, hy = (ht.get("home"), ht.get("away")) if ev else (ht.get("away"), ht.get("home"))
        out.append({"rakip": f["teams"]["away" if ev else "home"]["name"], "yer": "iç" if ev else "dış",
                    "at": at, "ye": ye, "iy_at": hi, "iy_ye": hy, "lig": f["league"]["name"]})
    return out


def _form_ozeti(ad: str, ms: list[dict]) -> tuple[str, dict]:
    if not ms:
        return f"{ad}: son maç verisi yok.", {}
    n = len(ms)
    g = sum(m["at"] > m["ye"] for m in ms); b = sum(m["at"] == m["ye"] for m in ms); m_ = n - g - b
    at = sum(m["at"] for m in ms); ye = sum(m["ye"] for m in ms)
    iy = [m for m in ms if m["iy_at"] is not None]
    onde = sum(m["iy_at"] > m["iy_ye"] for m in iy); geri = sum(m["iy_at"] < m["iy_ye"] for m in iy)
    iy_gol = sum(m["iy_at"] + m["iy_ye"] for m in iy)
    ust25 = sum(m["at"] + m["ye"] >= 3 for m in ms)
    kg = sum(m["at"] > 0 and m["ye"] > 0 for m in ms)
    seri = "".join("G" if m["at"] > m["ye"] else "B" if m["at"] == m["ye"] else "M" for m in ms)
    metin = (f"{ad}: son {n} maç {g}G {b}B {m_}M ({seri}), attığı {at} · yediği {ye}; "
             f"2.5 Üst {ust25}/{n}, KG {kg}/{n}"
             + (f"; ilk yarıyı {onde} kez önde, {geri} kez geride kapattı, İY'de maç başı {iy_gol / len(iy):.1f} gol" if iy else "")
             + ".")
    return metin, {"n": n, "ust25": ust25, "kg": kg, "onde": onde, "geri": geri, "iy_n": len(iy),
                   "iy_gol": iy_gol, "at": at, "ye": ye}


def _bolge(d: str) -> str:
    """API-Football sıralama açıklamasını Türkçe bölge adına çevirir."""
    k = d.lower()
    if "1/8" in k or "round of 16" in k:
        return "doğrudan son 16 bölgesinde (ilk 8)"
    if "play off" in k or "playoff" in k or "play-off" in k:
        return "play-off bölgesinde"
    if "relegation" in k:
        return "düşme hattında"
    if "eliminat" in k:
        return "elenme bölgesinde"
    if "champions league" in k:
        return "Şampiyonlar Ligi bölgesinde"
    if "europa league" in k:
        return "Avrupa Ligi bölgesinde"
    if "conference" in k:
        return "Konferans Ligi bölgesinde"
    if "promotion" in k:
        return "üst tur/yükselme bölgesinde"
    return f"\"{d}\" bölgesinde"


def _puan(api, fx) -> dict:
    lig = fx["league"]
    try:
        r = api.get("standings", ttl=3600, league=lig["id"], season=lig["season"]) or []
    except Exception:
        return {}
    out = {}
    for l in r:
        for grup in (l.get("league") or {}).get("standings") or []:
            for t in grup:
                out[t["team"]["id"]] = {"sira": t["rank"], "puan": t["points"], "oynanan": t["all"]["played"],
                                        "aciklama": t.get("description"), "grup": t.get("group"), "toplam": len(grup)}
    return out


def _eksikler(api, fid: int) -> dict:
    try:
        r = api.get("injuries", ttl=1800, fixture=fid) or []
    except Exception:
        return {}
    out: dict[str, list] = {}
    for i in r:
        tur = (i["player"].get("type") or "")
        out.setdefault(i["team"]["name"], []).append(
            (i["player"]["name"], "şüpheli" if "Question" in tur else "yok", i["player"].get("reason") or ""))
    return out


def _api_tahmini(api, fid: int) -> dict:
    try:
        p = (api.get("predictions", ttl=3600, fixture=fid) or [{}])[0]
    except Exception:
        return {}
    return {"oneri": (p.get("predictions") or {}).get("advice"),
            "h2h": [h for h in (p.get("h2h") or []) if h["goals"]["home"] is not None][:5]}


def _kadro(api, fid: int) -> dict:
    try:
        r = api.get("fixtures/lineups", ttl=300, fixture=fid) or []
    except Exception:
        return {}
    return {k["team"]["name"]: {"dizilis": k.get("formation"), "oyuncular": [x["player"]["name"] for x in k.get("startXI") or []]}
            for k in r}


def _tutar(s: dict) -> float:
    """Çeyrek Kelly, kasanın en fazla %2'si (para yönetimi: uzun vadede batmamak kazanmanın ön şartı)."""
    o, p = s["oran"], s["olasilik"]
    if o <= 1:
        return 0.0
    return round(max(0.0, min(0.02, 0.25 * (p * o - 1) / (o - 1))) * 100, 2)


def _karar(oz: dict, a: dict, form: dict, kontrol: dict | None = None) -> dict:
    """Piyasaya demirli seçimlerden en mantıklısı; kontrol listesiyle çelişen elenir; yoksa pas."""
    import gunluk as GN
    import on_kontrol as OK
    engel = GN.sinama_engeli()
    adaylar, elenen = [], []
    for s in oz.get("secimler") or []:
        if GN._engelli(s, engel):
            continue
        if not (0.40 <= s["olasilik"] <= 0.88) or s["deger"] < DEGER_ESIK:
            continue
        gecer, neden = OK.kapi(s, kontrol)
        if not gecer:
            elenen.append(f"{s['baslik']}: {neden}")
            continue
        adaylar.append(s)
    # Sıralama: önce değer, sonra olasılık (aynı değerde daha olası olan)
    adaylar.sort(key=lambda s: (-round(s["deger"], 2), -s["olasilik"]))
    if not adaylar:
        en_olasi = max((s for s in oz.get("secimler") or [] if s["pazar"] == "1X2"),
                       key=lambda s: s["olasilik"], default=None)
        return {"tur": "pas",
                "metin": "⏸ Maç öncesi oynanacak değerli bir seçenek yok: oranlar olasılığı adil fiyatlıyor. "
                         "Canlıda ilk 15 dakikanın nasıl başladığını görmek daha fazla bilgi verir.",
                "bilgi": (f"Bilgi için: en olası sonuç {en_olasi['baslik']} ({_yz(en_olasi['olasilik'])}, oran {en_olasi['oran']})."
                          if en_olasi else None),
                "secim": None, "alternatif": [], "elenen": elenen}
    s = adaylar[0]
    destek = _form_destegi(s, form)
    zayif_veri = a.get("veri_zayif") or min((a.get("takim_ornek") or {}).values() or [99]) < 10
    eksik = (kontrol or {}).get("eksik_maddeler") or []
    kadro_yok = "kadro_yok" in ((kontrol or {}).get("bayraklar") or [])
    tur = "oyna" if s["deger"] >= 0.06 and not zayif_veri and not kadro_yok and not ({2, 4} & set(eksik)) else "izle"
    metin = (f"🎯 Maç öncesi en mantıklısı: {s['baslik']} @ {s['oran']:.2f} · olasılık {_yz(s['olasilik'])} "
             f"(piyasaya demirli) · beklenen getiri +%{round(s['deger'] * 100)} · önerilen tutar kasanın %{_tutar(s)}'i.")
    if tur == "izle":
        neden = []
        if s["deger"] < 0.06:
            neden.append("değer küçük")
        if zayif_veri:
            neden.append("takım verisi az")
        if kadro_yok:
            neden.append("ilk 11 açıklanmadı")
        if {2, 4} & set(eksik):
            neden.append("kontrol listesi eksik (madde " + ", ".join(str(x) for x in sorted({2, 4} & set(eksik))) + ")")
        metin += " Şimdilik izle: " + ", ".join(neden) + "."
    return {"tur": tur, "metin": metin, "destek": destek, "secim": s, "tutar_yuzde": _tutar(s), "elenen": elenen,
            "alternatif": [f"{x['baslik']} @ {x['oran']:.2f} ({_yz(x['olasilik'])}, +%{round(x['deger'] * 100)})" for x in adaylar[1:3]]}


def _form_destegi(s: dict, form: dict) -> str | None:
    """Seçimi son maç formu destekliyor mu / çelişiyor mu (yalnız bağlam; 6 maç zayıf kanıttır)."""
    fe, fd = form.get("ev") or {}, form.get("dep") or {}
    if not fe or not fd:
        return None
    k = s.get("kural") or {}
    n = fe["n"] + fd["n"]
    if s["pazar"] == "Alt/Üst" and k.get("cizgi") == 2.5:
        oran = (fe["ust25"] + fd["ust25"]) / n
        ust = k.get("secim") == "Üst"
        uyum = (oran >= 0.5) == ust
        return (f"Son maçlarda 2.5 Üst {fe['ust25'] + fd['ust25']}/{n}: form bu seçimi "
                + ("destekliyor" if uyum else "desteklemiyor") + " (6 maçlık örnek, zayıf kanıt).")
    if s["pazar"] == "KG":
        oran = (fe["kg"] + fd["kg"]) / n
        var = k.get("secim") in ("Var", "Evet")
        return (f"Son maçlarda KG {fe['kg'] + fd['kg']}/{n}: form bu seçimi "
                + ("destekliyor" if (oran >= 0.5) == var else "desteklemiyor") + " (6 maçlık örnek, zayıf kanıt).")
    return None


def _guven(p: float) -> str:
    return "görece sağlam" if p >= 0.40 else "orta" if p >= 0.30 else "düşük"


def iyms_tahmini(oz: dict) -> dict | None:
    """🎙 Yorumcunun İY/MS bahsi: piyasaya demirli (9 seçenek, marjı çıkarılmış %80 + model %20) en olası sonuç.
    İY/MS 9 seçenekli bir pazardır: en olası sonuç bile çoğu maçta %20–40 arasıdır; "kesin" İY/MS yoktur."""
    l = sorted([s for s in oz.get("secimler") or [] if s["pazar"] == "İY/MS" and s.get("oran")],
               key=lambda s: -s["olasilik"])
    if not l:
        return None
    ad = lambda s: s["baslik"].split(": ", 1)[-1]
    b = l[0]
    ms = ad(b).split("/")[-1]                     # ikinci seçim aynı maç sonucundan: tutarlı bir senaryo olsun
    iki = next((s for s in l[1:] if ad(s).split("/")[-1] == ms), l[1] if len(l) > 1 else None)
    out = {"kural": b.get("kural"), "secim": ad(b), "oran": b["oran"], "olasilik": b["olasilik"], "deger": b["deger"], "guven": _guven(b["olasilik"]),
           "tutma": f"yaklaşık {max(1, round(1 / b['olasilik']))} maçta 1"}
    if iki:
        p2 = b["olasilik"] + iki["olasilik"]
        o2 = 1 / (1 / b["oran"] + 1 / iki["oran"])
        out["cift"] = {"kural": {"tip": "veya", "kurallar": [b.get("kural"), iki.get("kural")]} if b.get("kural") and iki.get("kural") else None,
                       "secim": f"{ad(b)} + {ad(iki)}", "olasilik": round(p2, 3), "oran": round(o2, 2),
                       "deger": round(p2 * o2 - 1, 3), "guven": _guven(p2),
                       "pay": [round((1 / b["oran"]) / (1 / b["oran"] + 1 / iki["oran"]), 2),
                               round((1 / iki["oran"]) / (1 / b["oran"] + 1 / iki["oran"]), 2)]}
    try:
        import gunluk as GN
        out["sinanmadi"] = GN._engelli(b, GN.sinama_engeli())
    except Exception:
        out["sinanmadi"] = True
    return out


def uret(api, a: dict, fx: dict | None = None, zorla: bool = False) -> dict:
    fid = int(a["fixture_id"])
    with _KILIT:
        on = ONBELLEK.get(fid)
    if on and not zorla and time.time() - on[0] < TTL:
        return on[1]
    import gunluk as GN
    fx = fx or api.mac(fid)
    ev_t, dep_t = fx["teams"]["home"], fx["teams"]["away"]
    ev, dep = ev_t["name"], dep_t["name"]
    bolum = []

    # 1) Tablo ve motivasyon
    pd = _puan(api, fx)
    pe, pdp = pd.get(ev_t["id"]), pd.get(dep_t["id"])
    if pe and pdp:
        s = [f"{ev} {pe['sira']}. ({pe['puan']} puan, {pe['oynanan']} maç), {dep} {pdp['sira']}. ({pdp['puan']} puan)."]
        fark = pe["puan"] - pdp["puan"]
        if fark:
            s.append(f"Aradaki fark {abs(fark)} puan, {ev if fark > 0 else dep} lehine.")
        for ad, t in ((ev, pe), (dep, pdp)):
            if t.get("aciklama"):
                s.append(f"{ad}: şu anki sırası {_bolge(t['aciklama'])}.")
            elif t["sira"] >= t["toplam"] - 2:
                s.append(f"{ad} alt sıralarda; puana çok ihtiyacı var.")
        bolum.append({"ikon": "🏟", "baslik": "Tablo ve motivasyon", "satirlar": s})

    # 2) Form
    se, sd = _son_maclar(api, ev_t["id"]), _son_maclar(api, dep_t["id"])
    me, fe = _form_ozeti(ev, se)
    md, fd = _form_ozeti(dep, sd)
    form = {"ev": fe, "dep": fd}
    fs = [me, md]
    if fe.get("iy_n") and fd.get("iy_n"):
        if fe["geri"] >= fe["iy_n"] - 1 and fe["iy_n"] >= 5:
            fs.append(f"Dikkat: {ev} son maçlarda ilk yarıları çoğunlukla geride kapatıyor.")
        if fd["geri"] >= fd["iy_n"] - 1 and fd["iy_n"] >= 5:
            fs.append(f"Dikkat: {dep} son maçlarda ilk yarıları çoğunlukla geride kapatıyor.")
    fs.append("Not: 6 maçlık eğilimler zayıf kanıttır; bahis kararını tek başına belirlemez.")
    bolum.append({"ikon": "📋", "baslik": "Form (son 6 maç, tüm kortlar)", "satirlar": fs})

    # ✅ Kontrol listesi (kullanıcının öncelik sırası) – her kararın ilk dayanağı
    kontrol = None
    try:
        import on_kontrol as OK
        kontrol = OK.uret(api, fx)
        ikon = {"tamam": "✅", "uyari": "⚠️", "eksik": "⛔"}
        for m in kontrol["maddeler"]:
            bolum.append({"ikon": ikon[m["durum"]], "baslik": f"{m['no']} · {m['baslik']}", "satirlar": m["satirlar"],
                          "kontrol": True})
    except Exception:
        pass

    # 3) Eksikler + 4) ilk 11 (kontrol listesi alınamazsa yedek)
    ek = _eksikler(api, fid)
    es = []
    for ad in (ev, dep):
        l = ek.get(ad) or []
        if l:
            yok = [o for o, t, _ in l if t == "yok"]; sup = [o for o, t, _ in l if t == "şüpheli"]
            es.append(f"{ad}: " + (f"yok: {', '.join(yok[:6])}" if yok else "")
                      + ("; " if yok and sup else "") + (f"şüpheli: {', '.join(sup[:4])}" if sup else "") + ".")
        else:
            es.append(f"{ad}: bildirilen eksik yok.")
    es.append("Önceden duyurulmuş eksikler genellikle orana zaten yansımıştır; avantaj sayılmaz.")
    kd = _kadro(api, fid)
    if kd:
        es.append("✅ İlk 11'ler açıklandı: " + " · ".join(f"{t} ({v['dizilis'] or '?'})" for t, v in kd.items()) + ".")
        for ad in (ev, dep):
            sup = [o for o, t, _ in (ek.get(ad) or []) if t == "şüpheli"]
            oy = set((kd.get(ad) or {}).get("oyuncular") or [])
            if sup and oy:
                oynuyor = [o for o in sup if o in oy]
                yok = [o for o in sup if o not in oy]
                if oynuyor:
                    es.append(f"{ad}: şüpheli {', '.join(oynuyor)} ilk 11'de.")
                if yok:
                    es.append(f"{ad}: şüpheli {', '.join(yok)} ilk 11'de yok.")
    else:
        es.append("İlk 11'ler henüz açıklanmadı (genelde maçtan ~60 dk önce); açıklanınca bu yorum kendini tazeler.")
    if not kontrol:
        bolum.append({"ikon": "🚑", "baslik": "Eksikler ve kadro", "satirlar": es})

    # 5) Aralarındaki maçlar
    at = _api_tahmini(api, fid)
    h2h = at.get("h2h") or []
    if h2h:
        gol = [h["goals"]["home"] + h["goals"]["away"] for h in h2h]
        kaz = {ev: 0, dep: 0, "B": 0}
        for h in h2h:
            gh, ga = h["goals"]["home"], h["goals"]["away"]
            if gh == ga:
                kaz["B"] += 1
            else:
                kazanan = h["teams"]["home" if gh > ga else "away"]["name"]
                if kazanan in kaz:
                    kaz[kazanan] += 1
        bolum.append({"ikon": "🔁", "baslik": "Aralarındaki maçlar", "satirlar": [
            f"Son {len(h2h)} maç: {ev} {kaz[ev]} galibiyet, {kaz['B']} beraberlik, {dep} {kaz[dep]} galibiyet; maç başı {sum(gol) / len(gol):.1f} gol.",
            "Skorlar: " + ", ".join(f"{h['teams']['home']['name']} {h['goals']['home']}-{h['goals']['away']} {h['teams']['away']['name']} ({h['fixture']['date'][:4]})" for h in h2h[:4]) + "."]})

    # 6) Piyasa ne diyor
    oz = GN.mac_ozeti(a, fx)
    ps = []
    pz = oz.get("piyasa")
    if pz:
        fav = max(pz, key=pz.get)
        ad = {"1": ev, "0": "beraberlik", "2": dep}[fav] if fav in ("1", "0", "2") else fav
        ikinci = sorted(pz.values())[-2] if len(pz) > 1 else 0
        ps.append(f"Oranlara göre (marj çıkarılmış): {ev} {_yz(pz.get('1'))} · beraberlik {_yz(pz.get('0'))} · {dep} {_yz(pz.get('2'))}; "
                  + (f"favori {ad}." if pz[fav] >= 0.45 and pz[fav] - ikinci >= 0.03 else "net favori yok, dengeli maç."))
        md_ = oz.get("model") or {}
        sap = max(abs((md_.get(k) or 0) - (pz.get(k) or 0)) for k in ("1", "0", "2"))
        if sap >= 0.08:
            ps.append(f"Modelimiz piyasadan belirgin ayrışıyor ({_yz(sap)} puana kadar). Sınamaya göre bu tür farklarda "
                      "piyasa daha isabetli; karar piyasaya demirli olasılıkla verildi.")
    else:
        ps.append("Bu maç için 1X2 oranı gelmedi; olasılıklar yalnız modele dayanıyor (daha güvensiz).")
    if oz.get("ust25") is not None:
        ps.append(f"Gol beklentisi: 2.5 Üst {_yz(oz['ust25'])}, KG Var {_yz(oz.get('kg'))}"
                  + (f", en olası skor {oz['en_olasi_skor'][0]}" if oz.get("en_olasi_skor") else "") + ".")
    if at.get("oneri"):
        ps.append(f"API-Football'un kendi tahmini: \"{at['oneri']}\" (bağımsız bir görüş, doğruluğu sınanmadı).")
    bolum.append({"ikon": "📊", "baslik": "Piyasa ne diyor", "satirlar": ps})

    # 7) Yarılar
    iy, ya = a.get("ilk_yari") or {}, a.get("yarilar") or {}
    ys = []
    if iy.get("p_gol") is not None:
        ys.append(f"İlk yarıda gol {_yz(iy['p_gol'])}; İY sonucu 1 {_yz(iy['sonuc']['1'])} · 0 {_yz(iy['sonuc']['0'])} · 2 {_yz(iy['sonuc']['2'])}.")
    if ya.get("daha_golcu_yari"):
        dg = ya["daha_golcu_yari"]
        ys.append(f"Daha golcü yarı: 2. yarı {_yz(dg['2y'])}, 1. yarı {_yz(dg['iy'])}, eşit {_yz(dg['esit'])}.")
    if ya.get("en_olasi"):
        ys.append("İY/MS en olası: " + ", ".join(f"{k} {_yz(p)}" for k, p in ya["en_olasi"][:3]) + ".")
    if ys:
        ys.append("Yarı pazarlarında modelimiz piyasadan isabetli değil (sınama); bu satırlar bilgi içindir.")
        bolum.append({"ikon": "⏱", "baslik": "İlk yarı / ikinci yarı", "satirlar": ys})

    karar = _karar(oz, a, form, kontrol)
    bolum = [b for b in bolum if b.get("kontrol")] + [b for b in bolum if not b.get("kontrol")]   # öncelik sırası en üstte
    out = {"fid": fid, "mac": f"{ev} - {dep}", "zaman": time.time(), "kadro_aciklandi": bool(kd),
           "bolumler": bolum, "karar": karar, "iyms": iyms_tahmini(oz),
           "kontrol": {k: kontrol[k] for k in ("tamamlanma", "eksik_maddeler", "bayraklar")} if kontrol else None}
    _deftere_yaz(out, fx)
    with _KILIT:
        ONBELLEK[fid] = (time.time(), out)
    return out


def _deftere_yaz(y: dict, fx: dict) -> None:
    """Gösterilen her tahmin maç başlamadan deftere yazılır (performans seçmeden ölçülsün)."""
    try:
        import yayin
        saat = fx["fixture"]["date"]
        iy = y.get("iyms")
        if iy and iy.get("kural"):
            yayin.kaydet(y["fid"], y["mac"], saat, "yorumcu_iyms", f"İY/MS {iy['secim']}", iy["kural"], iy["oran"], iy["olasilik"])
            c = iy.get("cift")
            if c and c.get("kural"):
                yayin.kaydet(y["fid"], y["mac"], saat, "yorumcu_cift", f"İY/MS {c['secim']}", c["kural"], c["oran"], c["olasilik"])
        k = y.get("karar") or {}
        s = k.get("secim")
        if k.get("tur") in ("oyna", "izle") and s and s.get("kural"):
            yayin.kaydet(y["fid"], y["mac"], saat, "on_karar", s["baslik"], s["kural"], s["oran"], s["olasilik"], k["tur"])
    except Exception:
        pass


def metin(y: dict) -> list[str]:
    """Sohbet için düz metin."""
    out = []
    for b in y["bolumler"]:
        out += ["", f"{b['ikon']} {b['baslik']}"] + [f"• {s}" for s in b["satirlar"]]
    k = y["karar"]
    out += ["", k["metin"]]
    iy = y.get("iyms")
    if iy:
        out.append(f"🎙 Yorumcunun İY/MS bahsi: {iy['secim']} @ {iy['oran']:.2f} · olasılık %{round(iy['olasilik'] * 100)} "
                   f"({iy['tutma']}) · güven {iy['guven']}" + (" · değerli oran" if iy["deger"] >= 0.03 else " · oran adil, değer yok") + ".")
        if iy.get("cift"):
            c = iy["cift"]
            out.append(f"   Daha sağlamı (iki ayrı bahis, tutarı %{round(c['pay'][0]*100)}/%{round(c['pay'][1]*100)} böl): "
                       f"{c['secim']} → olasılık %{round(c['olasilik'] * 100)}, birlikte oran ~{c['oran']}.")
    if k.get("destek"):
        out.append(k["destek"])
    if k.get("bilgi"):
        out.append(k["bilgi"])
    if k.get("alternatif"):
        out.append("Alternatif: " + " · ".join(k["alternatif"]))
    for e in k.get("elenen") or []:
        out.append("⛔ Kontrol listesi nedeniyle elendi: " + e)
    return out
