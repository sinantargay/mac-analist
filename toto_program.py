"""Spor Toto haftalık robotu: program okuma, maç eşleştirme, olasılık, optimizasyon, sonuç takibi.

Güncel kurallar (sportoto.gov.tr, Aralık 2026 araştırması):
- Programda 15 maç var; 1 = ev, 0 = beraberlik, 2 = deplasman (yalnız normal süre).
- İkramiye kademeleri 15/14/13/12 doğru (havuz %45/%18/%17/%20).
- Kuponlar programdaki ilk maç başlayana kadar kabul edilir.
- Ertelenen maçın sonucu noter huzurunda çekilişle belirlenir.
Kolon fiyatı resmi kaynaktan doğrulanamadığı için kullanıcı ayarlıyor.
"""
from __future__ import annotations

import base64
import difflib
import json
import re
import threading
import time
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

import config
import toto
import toto_analiz as TA
import toto_kupon as TK

VERI = Path(__file__).parent / "veri" / "toto.json"
KILIT = threading.Lock()
KADEMELER = [15, 14, 13, 12]
PIYASA_AGIRLIK_TOTO = 0.9      # sınama: model piyasadan isabetli değil → piyasa ağırlığı artırıldı (v41)
VARSAYILAN_P = {"1": 0.45, "0": 0.27, "2": 0.28}   # Avrupa liglerinde kabaca ev/beraberlik/deplasman payı
BITTI = {"FT", "AET", "PEN"}
CANLI = {"1H", "HT", "2H", "ET", "BT", "P", "LIVE", "INT"}
ERTELENDI = {"PST", "CANC", "ABD", "AWD", "WO"}


# ---------------------------------------------------------------- kalıcı durum
def yukle() -> dict:
    try:
        return json.loads(VERI.read_text(encoding="utf-8"))
    except Exception:
        return {"maclar": [], "gecmis": [], "ayar": {"kolon_fiyat": 10.0, "butce": 960.0}}


def kaydet(d: dict) -> None:
    VERI.parent.mkdir(exist_ok=True)
    tmp = VERI.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(VERI)


# ---------------------------------------------------------------- program okuma
_SATIR = re.compile(r"^\s*(\d{1,2})?[\s.)\-:]*([^\n]+?)\s*(?:-|–|—|\bvs\.?\b| x )\s*([^\n]+?)\s*$", re.I)
_TARIH = re.compile(r"(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?")


def metinden_oku(metin: str) -> list[dict]:
    """'1 Galatasaray - Fenerbahçe 07.12 20:00' tarzı satırları ayrıştırır (API anahtarı gerekmez)."""
    out = []
    for satir in metin.splitlines():
        satir = satir.strip()
        if not satir or len(satir) < 5:
            continue
        tarih = None
        mt = _TARIH.search(satir)
        if mt:
            g, a, y = int(mt.group(1)), int(mt.group(2)), mt.group(3)
            yil = int(y) + (2000 if y and len(y) == 2 else 0) if y else date.today().year
            try:
                tarih = date(yil, a, g).isoformat()
            except ValueError:
                tarih = None
            satir = (satir[:mt.start()] + satir[mt.end():]).strip()
        satir = re.sub(r"\b\d{1,2}:\d{2}\b", "", satir).strip()
        m = _SATIR.match(satir)
        if not m:
            continue
        ev, dep = m.group(2).strip(" .,-"), m.group(3).strip(" .,-")
        if not ev or not dep or ev.isdigit() or dep.isdigit():
            continue
        out.append({"sira": int(m.group(1)) if m.group(1) else len(out) + 1, "ev": ev, "dep": dep, "tarih": tarih})
    return out


ISTEM = """Bu bir Spor Toto haftalık programının (bülten) ekran görüntüsü veya metni.
SADECE şu JSON'u döndür: {"hafta": "hafta adı/numarası ya da null", "kapanis": "YYYY-MM-DD HH:MM ya da null",
"maclar": [{"sira": 1, "ev": "ev sahibi", "dep": "deplasman", "tarih": "YYYY-MM-DD ya da null", "saat": "HH:MM ya da null",
"lig": "lig adı ya da null"}]}
Takım adlarını görüldüğü gibi yaz. Sıra numarasını programdaki sırayla ver. Emin olmadığın alanı null bırak."""


def claude_ile_oku(resim_b64: str | None = None, metin: str | None = None) -> dict:
    if not config.ANTHROPIC_API_KEY:
        raise RuntimeError("Görüntüden okumak için ⚙ Ayarlar'dan Claude API anahtarı gerekli (ya da maçları metin olarak yapıştırın).")
    import anthropic
    icerik = []
    if resim_b64:
        tur = "image/jpeg"
        if "," in resim_b64[:100]:
            bas, resim_b64 = resim_b64.split(",", 1)
            m = re.match(r"data:(image/[a-z]+);", bas)
            tur = m.group(1) if m else tur
        base64.b64decode(resim_b64[:200] + "=" * (-len(resim_b64[:200]) % 4))
        icerik.append({"type": "image", "source": {"type": "base64", "media_type": tur, "data": resim_b64}})
    if metin:
        icerik.append({"type": "text", "text": "Program metni:\n" + metin[:8000]})
    icerik.append({"type": "text", "text": ISTEM})
    y = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY).messages.create(
        model=config.CLAUDE_MODEL, max_tokens=3000, messages=[{"role": "user", "content": icerik}])
    t = "".join(b.text for b in y.content if b.type == "text")
    m = re.search(r"\{.*\}", t, re.S)
    if not m:
        raise RuntimeError("Programda maç bulunamadı.")
    v = json.loads(m.group(0))
    v["maclar"] = [{"sira": int(x.get("sira") or i + 1), "ev": str(x["ev"]).strip(), "dep": str(x["dep"]).strip(),
                    "tarih": x.get("tarih"), "saat": x.get("saat"), "lig": x.get("lig")}
                   for i, x in enumerate(v.get("maclar") or []) if x.get("ev") and x.get("dep")]
    return v


# ---------------------------------------------------------------- eşleştirme
_TR = str.maketrans("çğıöşüÇĞİÖŞÜâîû", "cgiosuCGIOSUaiu")
_EK = {"fk", "sk", "jk", "fc", "afc", "cf", "ac", "as", "spor", "kulubu", "club", "a.s", "sc", "if", "bk", "calcio",
       "1907", "1903", "1905", "1965", "bsk", "kv", "sv", "vfb", "vfl", "tsg", "rc", "ud", "cd",
       "caykur", "tumosan", "corendon", "rams", "ikas", "zecorner", "bitexen", "sipay", "fraport", "tav", "atakas",
       "mke", "net", "global", "hesap", "com", "arca", "sportif", "faaliyetler", "fk.", "kf", "sk."}
_TAKMA = {"gs": "galatasaray", "fb": "fenerbahce", "bjk": "besiktas", "ts": "trabzonspor", "ibfk": "basaksehir",
          "man utd": "manchester united", "man united": "manchester united", "man city": "manchester city",
          "inter": "inter milan", "psg": "paris saint germain", "atl madrid": "atletico madrid",
          "m.united": "manchester united", "m.city": "manchester city", "b.munih": "bayern munich",
          "bayern munih": "bayern munich", "munih": "munich", "napoli": "napoli", "roma": "roma",
          "rams basaksehir": "basaksehir", "istanbul basaksehir": "basaksehir", "marsilya": "marseille",
          "sporting lizbon": "sporting cp", "benfica lizbon": "benfica", "b dortmund": "borussia dortmund",
          "b. dortmund": "borussia dortmund", "b leverkusen": "bayer leverkusen", "b. leverkusen": "bayer leverkusen",
          "m gladbach": "borussia monchengladbach", "bayern munih": "bayern munich", "kopenhag": "copenhagen",
          "prag": "prague", "lizbon": "lisbon", "brugge": "club brugge", "bodo glimt": "bodo glimt",
          "zenit": "zenit", "kizilyildiz": "crvena zvezda", "kizil yildiz": "crvena zvezda", "atl madrid": "atletico madrid",
          "paris saint germain": "paris saint germain", "amed": "amed", "corum": "corum"}


def _norm(ad: str) -> str:
    s = unicodedata.normalize("NFKD", (ad or "").translate(_TR)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9 .]", " ", s).strip()
    s = _TAKMA.get(s, s)
    kel = [k for k in re.split(r"[\s.]+", s) if k and k not in _EK]
    s = " ".join(kel) or s
    return _TAKMA.get(s, s)


def _benzerlik(a: str, b: str) -> float:
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.9
    ka, kb = set(a.split()), set(b.split())
    ortak = len(ka & kb) / max(1, min(len(ka), len(kb)))
    return max(difflib.SequenceMatcher(None, a, b).ratio(), 0.85 * ortak)


def eslestir(api, maclar: list[dict], gun: int = 9) -> list[dict]:
    """Her programdaki maçı API-Football fikstürüyle eşleştirir (takım adı + tarih)."""
    bugun = date.today()
    gunler = {(bugun + timedelta(days=i)).isoformat() for i in range(-2, gun)}
    for m in maclar:
        if m.get("tarih"):
            try:
                t = date.fromisoformat(m["tarih"])
                gunler |= {(t + timedelta(days=i)).isoformat() for i in (-1, 0, 1)}
            except ValueError:
                pass
    havuz = []
    for g in sorted(gunler):
        try:
            havuz += api.gunun_maclari(g)
        except Exception:
            continue
    for m in maclar:
        if m.get("fid") and m.get("elle_eslesti"):
            continue
        en, en_puan = None, 0.0
        for fx in havuz:
            ev, dep = fx["teams"]["home"]["name"], fx["teams"]["away"]["name"]
            puan = min(_benzerlik(m["ev"], ev), _benzerlik(m["dep"], dep)) * 0.6 + \
                (_benzerlik(m["ev"], ev) + _benzerlik(m["dep"], dep)) / 2 * 0.4
            if m.get("tarih") and (fx["fixture"].get("date") or "")[:10] == m["tarih"]:
                puan += 0.05
            if puan > en_puan:
                en, en_puan = fx, puan
        if en is not None and en_puan >= 0.62:
            m.update({"fid": en["fixture"]["id"], "api_ev": en["teams"]["home"]["name"],
                      "api_dep": en["teams"]["away"]["name"], "baslama": en["fixture"].get("date"),
                      "lig": m.get("lig") or en["league"].get("name"), "logo_ev": en["teams"]["home"].get("logo"),
                      "logo_dep": en["teams"]["away"].get("logo"), "eslesme_puan": round(en_puan, 2)})
        else:
            m.update({"fid": None, "eslesme_puan": round(en_puan, 2)})
    return maclar


# ---------------------------------------------------------------- olasılıklar
def _oranlardan(oranlar: dict) -> dict | None:
    try:
        ters = {k: 1 / float(oranlar[k]) for k in ("1", "0", "2")}
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None
    t = sum(ters.values())
    return {k: v / t for k, v in ters.items()}


def mac_olasiligi(api, m: dict) -> None:
    """Maçın 1/0/2 olasılığını günceller. Biten maç kesinleşir, canlı maç canlı modelle hesaplanır."""
    m.pop("uyari", None)
    model_p, kaynak, durum, skor, hata = None, None, None, None, False
    if m.get("fid") and api is not None:
        try:
            fx = api.mac(m["fid"])
            durum = fx["fixture"]["status"]["short"]
            m["durum"], m["dakika"] = durum, fx["fixture"]["status"].get("elapsed")
            ft = (fx.get("score") or {}).get("fulltime") or {}
            g_ev, g_dep = ft.get("home"), ft.get("away")
            if g_ev is None:
                g_ev, g_dep = fx["goals"].get("home"), fx["goals"].get("away")
            skor = f"{g_ev}-{g_dep}" if g_ev is not None else None
            m["skor"] = skor
            if durum in BITTI and g_ev is not None:
                sonuc = "1" if g_ev > g_dep else "0" if g_ev == g_dep else "2"
                m.update({"sonuc": sonuc, "p": {k: 1.0 if k == sonuc else 0.0 for k in "102"}, "kaynak": "bitti"})
                return
            if durum in ERTELENDI:
                m["uyari"] = "Ertelendi/iptal: sonuç noter huzurunda çekilişle belirlenir."
            import analyzer
            a = analyzer.mac_analizi(api, m["fid"], oranlari_dahil_et=True, fx=fx)
            x = a["olasiliklar"]["1X2"]
            ham = {"1": x["1"], "0": x["X"], "2": x["2"]}          # yalnız model
            piyasa = None
            for satir in a.get("oran_tablosu") or []:
                if satir.get("pazar") == "1X2":
                    o = {s_["etiket"]: s_.get("piyasa") for s_ in satir["secenekler"]}
                    piyasa = _oranlardan(o)
            m.pop("burolar", None)
            if durum not in CANLI:                          # tek büro yerine bütün büroların ortak görüşü
                try:
                    kon = TA.konsensus(api.get("odds", ttl=900, fixture=m["fid"]))
                except Exception:
                    kon = None
                if kon:
                    piyasa, m["burolar"] = kon["p"], {"zaman": time.time(), "n": kon["n"], "aralik": kon["aralik"]}
                if time.time() - (m.get("veri") or {}).get("zaman", 0) > 3 * 3600:
                    m["veri"] = TA.veri_topla(api, fx)
            if piyasa and durum not in CANLI:
                # Maç önü: piyasa (bahis şirketlerinin oranı) en isabetli kaynak; model %10 katkı yapar.
                w = PIYASA_AGIRLIK_TOTO + (0.1 if a.get("veri_zayif") else 0)
                model_p = {k: w * piyasa[k] + (1 - w) * ham[k] for k in "102"}
                kaynak = f"piyasa %{round(w * 100)} + model %{round((1 - w) * 100)}"
            elif piyasa:
                model_p = {k: 0.5 * piyasa[k] + 0.5 * ham[k] for k in "102"}
                kaynak = "canlı model + canlı oran"
            else:
                model_p = ham
                kaynak = "canlı model" if durum in CANLI else "yalnız model (oran yok)"
            m["model_p"] = {k: round(v, 3) for k, v in ham.items()}
            if piyasa:
                # maç başladıktan sonra gelen canlı oran maç önü piyasa bilgisinin üstüne yazılmaz
                m["canli_piyasa_p" if durum in CANLI else "piyasa_p"] = {k: round(v, 3) for k, v in piyasa.items()}
            elif durum not in CANLI:
                m.pop("piyasa_p", None)                     # oran kalktıysa eskisi güncelmiş gibi durmasın
        except Exception as e:
            hata = True
            m["uyari"] = f"Veri alınamadı: {e}"[:160]
    elle = _oranlardan(m.get("oranlar") or {})
    if hata and not model_p and not elle and m.get("tarihce") and m.get("p") and not m.get("sonuc"):
        return                                              # geçici arıza: son iyi olasılık korunur, uydurma değer yazılmaz
    if model_p and elle and durum not in CANLI:
        p = {k: 0.5 * model_p[k] + 0.5 * elle[k] for k in "102"}
        kaynak = (kaynak or "model") + " + girilen oran"
    elif model_p:
        p = model_p
    elif elle:
        p, kaynak = elle, "girilen oran"
    else:
        p, kaynak = dict(VARSAYILAN_P), "varsayılan (veri yok)"
        m.setdefault("uyari", "Maç eşleşmedi; oran girin ya da fikstürü seçin.")
    t = sum(p.values()) or 1
    m["p"] = {k: round(max(p[k], 0.001) / t, 4) for k in "102"}
    m["kaynak"] = kaynak
    m.pop("sonuc", None)
    tarihce = m.setdefault("tarihce", [])
    an = datetime.now().strftime("%d.%m %H:%M")
    if not tarihce or tarihce[-1]["p"] != m["p"]:
        tarihce.append({"zaman": an, "ts": time.time(), "p": m["p"], **({"canli": True} if durum in CANLI else {}), **({"oranli": True} if "piyasa" in (kaynak or "") else {})})
        del tarihce[:-30]


def _kapanis_ts(d: dict) -> float | None:
    k = d.get("kapanis")
    if not k:
        return None
    for f in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
        try:
            return datetime.strptime(k[:19] if "T" in k else k[:16], f).timestamp()
        except ValueError:
            continue
    return None


def _kapanis_p(d: dict, m: dict) -> dict | None:
    """Kapanış anındaki (ya da öncesindeki son) olasılık: tarihçeden."""
    if m.get("kapanis_p"):
        return m["kapanis_p"]
    kt = _kapanis_ts(d)
    yil = datetime.fromtimestamp(kt).year if kt else datetime.now().year
    son = None
    for t in m.get("tarihce") or []:
        z = t.get("ts")
        if not z:                                           # eski kayıtlarda yıl yok: kapanışa en yakın yıl
            adaylar = []
            for y in (yil - 1, yil, yil + 1):
                try:
                    adaylar.append(datetime.strptime(f"{y}.{t['zaman']}", "%Y.%d.%m %H:%M").timestamp())
                except ValueError:
                    pass
            if not adaylar:
                continue
            z = min(adaylar, key=lambda x: abs(x - (kt or time.time())))
        if kt is None and t.get("canli"):
            continue
        if kt is None or z <= kt:
            son = t["p"]
    return son or ((m.get("tarihce") or [{}])[0].get("p"))


def kapanis_dondur(d: dict) -> bool:
    """Kapanış saati geçince olasılıkları ve robotun önerisini dondurur (hafta denetimi buna göre yapılır)."""
    kt = _kapanis_ts(d)
    if d.get("kapanis_donduruldu") or not d.get("maclar"):
        return False
    # kapanış saati bilinmiyorsa ilk sonuç geldiğinde donar: sonuç öneriye sızmasın
    if time.time() < kt if kt else not any(m.get("sonuc") for m in d["maclar"]):
        return False
    for m in d["maclar"]:
        m["kapanis_p"] = _kapanis_p(d, m) or dict(VARSAYILAN_P)
    ayar = d.get("ayar") or {"kolon_fiyat": 10.0, "butce": 960.0}
    maclar = [{"id": m["sira"], "ev": m["ev"], "dep": m["dep"], "p": m["kapanis_p"]} for m in d["maclar"]]
    mk = max(1, int(ayar["butce"] // max(ayar["kolon_fiyat"], 0.01)))
    zorunlu = _zorunlu(d, mk)                               # ekranda ne önerildiyse o donar
    opt = toto.optimize(maclar, mk, zorunlu or None)
    # gerekçeler kapanıştan önceki son hesaptan; canlı maç verisi geriye dönük karışmaz
    an = d.get("son_analiz") or TA.hafta_analizi(d, kt)
    for s in opt["secimler"]:
        a = an["maclar"].get(s["id"]) or an["maclar"].get(str(s["id"]))
        s["neden"] = TA.secim_nedeni(a, s["sonuclar"], s["kapsama"], s["id"] in zorunlu)
    d["kapanis_oneri"] = {"secimler": opt["secimler"], "kolon": opt["kolon"], "beklenen_dogru": opt["beklenen_dogru"], "analiz": an}
    if len(maclar) == 15:                                   # üç yöntem de donar: haftalar geçtikçe karşılaştırılır
        try:
            d["kapanis_oneri"]["paketler"] = TK.paketler([m["p"] for m in maclar], mk, ayar["kolon_fiyat"],
                                                         _tek_dizi(opt["secimler"]), _sifirdan(zorunlu))
        except ValueError:
            pass
    d["kapanis_donduruldu"] = time.time()
    return True


def _zorunlu(d: dict, max_kolon: int) -> dict:
    """Kullanıcının sabitledikleri. Bütçeye sığmıyorsa çok sonuçlu sabitlemeler bırakılır."""
    z = {m["sira"]: m["zorunlu"] for m in d["maclar"] if m.get("zorunlu")}
    k = 1
    for v in z.values():
        k *= len(v)
    return z if k <= max_kolon else {i: v for i, v in z.items() if len(v) == 1}


def _sifirdan(zorunlu: dict) -> dict | None:
    return {k - 1: "".join(x for x in "102" if x in v) for k, v in zorunlu.items()} or None


def yukle_dondur() -> dict:
    """Programı okur; kapanış geçtiyse donmuş öneriyi hemen diske yazar (sonraki bütçe değişikliği etkilemez)."""
    d = yukle()
    if not d.get("kapanis_donduruldu") and kapanis_dondur(d) and KILIT.acquire(timeout=2):
        try:
            x = yukle()
            if kapanis_dondur(x):
                kaydet(x)
            d = x
        finally:
            KILIT.release()
    return d


def _tek_dizi(secimler: list[dict]) -> list[str]:
    return ["".join(k for k in "102" if k in s["sonuclar"]) for s in secimler]


def _oynanan_secim(oyn: dict | None, gercek: dict) -> list[dict]:
    """Oynanan kuponun seçimleri. Birden çok kupon oynandıysa şu ana kadar en çok tutan kupon."""
    if not oyn:
        return []
    if not oyn.get("kuponlar"):
        return oyn.get("secimler") or []
    i, _ = TK.en_iyi_kupon(oyn["kuponlar"], {int(k): v for k, v in gercek.items()})
    return [{"id": j, "ev": "", "dep": "", "sonuclar": list(s)} for j, s in enumerate(oyn["kuponlar"][i], 1)]


def hafta_denetimi(d: dict) -> dict | None:
    """Kapanıştaki olasılıklarla: tek tahmin (favori), robot önerisi ve oynanan kupon sonuçlarla karşılaştırılır."""
    if not d.get("maclar"):
        return None
    satir, biten = [], 0
    gercek = {m["sira"]: m["sonuc"] for m in d["maclar"] if m.get("sonuc")}
    cok = bool((d.get("oynanan") or {}).get("kuponlar"))
    oyn = {s["id"]: s["sonuclar"] for s in _oynanan_secim(d.get("oynanan"), gercek)}
    onr = {s["id"]: s["sonuclar"] for s in (d.get("kapanis_oneri") or {}).get("secimler") or []}
    top = {"fav_tutan": 0, "fav_bek": 0.0, "oyn_tutan": 0, "oyn_bek": 0.0, "oyn_var": 0.0, "onr_tutan": 0, "onr_bek": 0.0,
           "ber": 0, "ber_bek": 0.0, "surpriz": 0}
    for m in d["maclar"]:
        p = _kapanis_p(d, m) or VARSAYILAN_P
        fav = max("102", key=lambda k: p[k])
        r = {"sira": m["sira"], "mac": f"{m['ev']} - {m['dep']}", "p": {k: round(p[k], 3) for k in "102"}, "fav": fav,
             "oynanan": oyn.get(m["sira"]), "oneri": onr.get(m["sira"]), "sonuc": m.get("sonuc"), "skor": m.get("skor")}
        if m.get("sonuc"):
            biten += 1
            g = m["sonuc"]
            top["fav_bek"] += p[fav]; top["fav_tutan"] += fav == g
            top["ber_bek"] += p["0"]; top["ber"] += g == "0"
            if p[g] < 0.25:
                top["surpriz"] += 1; r["surpriz"] = True
            if r["oynanan"]:
                q = sum(p[k] for k in r["oynanan"]); top["oyn_bek"] += q; top["oyn_var"] += q * (1 - q)
                top["oyn_tutan"] += g in r["oynanan"]; r["oyn_tuttu"] = g in r["oynanan"]
            if r["oneri"]:
                top["onr_bek"] += sum(p[k] for k in r["oneri"]); top["onr_tutan"] += g in r["oneri"]
        satir.append(r)
    out = {"biten": biten, "n": len(d["maclar"]), "satirlar": satir, **{k: round(v, 2) if isinstance(v, float) else v for k, v in top.items()}}
    pk = (d.get("kapanis_oneri") or {}).get("paketler") or {}
    if pk and gercek:
        out["paketler"] = {ad: TK.en_iyi_kupon(x["kuponlar"], gercek)[1] for ad, x in pk.items()}
    if top["oyn_var"] > 0 and not cok:                      # en iyi kupon sonradan seçildiği için z anlamsız olur
        out["oyn_z"] = round((top["oyn_tutan"] - top["oyn_bek"]) / top["oyn_var"] ** 0.5, 2)
    kalan = len(d["maclar"]) - biten
    if d.get("oynanan"):                                   # çok kuponda her kuponun kalan maçları aynıdır
        out["oyn_en_fazla"] = top["oyn_tutan"] + kalan
    yorum = []
    if biten:
        if top["ber"] - top["ber_bek"] >= 2:
            yorum.append(f"{biten} maçın {top['ber']}'i beraberlik bitti; kapanıştaki olasılıklara göre beklenen ~{top['ber_bek']:.1f} idi. "
                         "Haftanın sapmasının ana kaynağı beraberlikler.")
        z = out.get("oyn_z")
        if z is not None:
            import math
            kuyruk = 0.5 * (1 + math.erf(z / 2 ** 0.5))
            if z <= -1.5:
                yorum.append(f"Oynanan kupon beklenenin belirgin altında: ~{top['oyn_bek']:.1f} doğru beklenirken {top['oyn_tutan']} "
                             f"(bu kadar kötü bir hafta yaklaşık {max(2, round(1 / max(kuyruk, 1e-6)))} haftada bir görülür).")
            else:
                yorum.append(f"Oynanan kupon: {top['oyn_tutan']} doğru, beklenen ~{top['oyn_bek']:.1f}: normal dalgalanma içinde.")
        if d.get("oynanan") and out["oyn_en_fazla"] < min(12, len(d["maclar"]) - 3):
            yorum.append(f"Kalan maçlar tutsa bile en fazla {out['oyn_en_fazla']} doğruya çıkılabilir: ikramiye kademesine (12+) ulaşılamaz.")
    out["yorum"] = yorum
    return out


def kupon_tazelik(d: dict) -> dict | None:
    """Oynanan kupon kaydedildikten sonra olasılıklar belirgin değiştiyse (kapanıştan önce) uyarır."""
    o = d.get("oynanan")
    if not o or d.get("kapanis_donduruldu"):
        return None
    deg = []
    # çok kuponda her maç için kuponların ortalama kapsaması izlenir
    if o.get("kuponlar"):
        kay = [{"id": i, "kapsama": k, "hepsi": [c[i - 1] for c in o["kuponlar"]]} for i, k in enumerate(o.get("kapsama") or [], 1)]
    else:
        kay = [{**s, "hepsi": [s["sonuclar"]]} for s in o.get("secimler") or []]
    for s in kay:
        m = next((x for x in d["maclar"] if x["sira"] == s["id"]), None)
        if not m or not m.get("p") or m.get("sonuc"):
            continue
        simdi = sum(m["p"][k] for c in s["hepsi"] for k in c) / len(s["hepsi"])
        if s.get("kapsama") is not None and simdi - s["kapsama"] <= -0.08:
            deg.append({"sira": s["id"], "mac": f"{m['ev']} - {m['dep']}", "once": round(s["kapsama"], 3), "simdi": round(simdi, 3)})
    return {"maclar": deg, "zaman": o.get("zaman")} if deg else None


def olasiliklari_guncelle(api, d: dict) -> None:
    kapanis_dondur(d)
    for m in d["maclar"]:
        if m.get("kaynak") in ("bitti", "resmi sonuç") and m.get("sonuc"):
            continue
        mac_olasiligi(api, m)
    d["guncelleme"] = time.time()
    if not d.get("kapanis_donduruldu"):
        d["son_analiz"] = TA.hafta_analizi(d)


# ---------------------------------------------------------------- hesap
def _toto_maclari(d: dict) -> list[dict]:
    return [{"id": m["sira"], "ev": m["ev"], "dep": m["dep"], "p": m.get("p") or VARSAYILAN_P} for m in d["maclar"]]


def hesapla(d: dict, butce: float | None = None, kolon_fiyat: float | None = None) -> dict:
    if not d["maclar"]:
        return {"bos": True}
    ayar = d.setdefault("ayar", {"kolon_fiyat": 10.0, "butce": 960.0})
    if butce:
        ayar["butce"] = float(butce)
    if kolon_fiyat:
        ayar["kolon_fiyat"] = float(kolon_fiyat)
    n = len(d["maclar"])
    maclar = _toto_maclari(d)
    max_kolon = max(1, int(ayar["butce"] // max(ayar["kolon_fiyat"], 0.01)))
    zorunlu = _zorunlu(d, max_kolon)
    kapanis_dondur(d)
    donuk = (d.get("kapanis_oneri") or {}).get("secimler") if d.get("kapanis_donduruldu") else None
    if donuk:       # kapanıştan sonra öneri değişmez; biten maçın sonucu öneriye geriye dönük yazılmaz
        pm = {m["id"]: toto._normalize(m["p"]) for m in maclar}
        opt = toto._ozet([{**s, "kapsama": sum(pm[s["id"]][k] for k in s["sonuclar"])} for s in donuk])
        paketler = d["kapanis_oneri"].get("paketler") or {}
    else:
        opt = toto.optimize(maclar, max_kolon, zorunlu or None)
        try:
            paketler = TK.paketler([m["p"] for m in maclar], max_kolon, ayar["kolon_fiyat"], _tek_dizi(opt["secimler"]),
                                   _sifirdan(zorunlu)) if n == 15 else {}
        except ValueError:
            paketler = {}
    analiz = (d["kapanis_oneri"].get("analiz") if donuk else None) or TA.hafta_analizi(d, _kapanis_ts(d) if donuk else None)
    if donuk:                                               # bütçe tablosu ve senaryolar da kapanış anına göre
        tablo_mac = [{**m, "p": x.get("kapanis_p") or m["p"]} for m, x in zip(maclar, d["maclar"])]
    else:
        tablo_mac = maclar
        for s in opt["secimler"]:
            s["neden"] = TA.secim_nedeni(analiz["maclar"].get(s["id"]), s["sonuclar"], s["kapsama"], s["id"] in zorunlu)
    kademe = {str(k): opt["p_en_az"].get(k, opt["p_en_az"].get(str(k), 0)) for k in range(max(0, n - 3), n + 1)}
    tablo = toto.butce_tablosu(tablo_mac, tuple(sorted({1, 2, 4, 8, 16, 32, 48, 64, 96, 128, 192, 256, 384, 512, 768,
                                                      1024, 1536, 2048, 3072, 4096, 6144, 8192, max_kolon})))
    for s in tablo:
        s["tutar"] = round(s["kolon"] * ayar["kolon_fiyat"], 2)
    kolonlar = toto.kolon_listesi(opt["secimler"], limit=3000)
    biten = [m for m in d["maclar"] if m.get("sonuc")]
    oynanan = d.get("oynanan")
    canli_takip = None
    if oynanan and biten:
        gercek = {m["sira"]: m["sonuc"] for m in biten}
        secimler = _oynanan_secim(oynanan, gercek)
        dg = toto.degerlendir(secimler, gercek)
        kalan = [m for m in _toto_maclari(d) if m["id"] not in gercek]
        kalan_p = []
        sec = {s["id"]: s["sonuclar"] for s in secimler}
        for m in kalan:
            kalan_p.append(sum(m["p"][x] for x in sec.get(m["id"], [])))
        dag = toto._poisson_binom(kalan_p)
        tutan = dg.get("tutan_mac", 0)
        canli_takip = {"biten": len(biten), "tutan": tutan, "yatan": dg.get("yatan_maclar", []),
                       "p_kademe": {str(k): round(sum(dag[j] for j in range(len(dag)) if tutan + j >= k), 5)
                                    for k in KADEMELER if k <= n}}
        if oynanan.get("kuponlar"):                         # çok kupon: herhangi birinin kademeye girmesi yeter
            canli_takip["p_kademe"] = {str(k): v for k, v in TK.olc_onbellekli(oynanan["kuponlar"], [m["p"] for m in maclar]).items()}
    return {
        "n": n, "ayar": ayar, "max_kolon": max_kolon, "secimler": opt["secimler"], "kolon": opt["kolon"],
        "tutar": round(opt["kolon"] * ayar["kolon_fiyat"], 2), "p_tam": opt["p_tam"], "kademe": kademe,
        "beklenen_dogru": opt["beklenen_dogru"], "dagilim": opt["dagilim"], "butce_tablosu": tablo,
        "senaryolar": toto.en_olasi_senaryolar(tablo_mac, k=15), "banko_riskli": toto.banko_ve_riskli(tablo_mac),
        "kolonlar": kolonlar[:3000], "kolon_toplam": toto.kolon_sayisi(opt["secimler"]),
        "tek_kolon_p": _tek_kolon(maclar), "canli_takip": canli_takip,
        "denetim": hafta_denetimi(d), "kapanis_gecti": bool(d.get("kapanis_donduruldu")) or ((_kapanis_ts(d) or 9e18) < time.time()),
        "donuk": bool(donuk), "analiz": analiz, "paketler": paketler,
        "kapanis_oneri": d.get("kapanis_oneri"), "tazelik": kupon_tazelik(d),
    }


def _tek_kolon(maclar) -> float:
    p = 1.0
    for m in maclar:
        t = sum(m["p"].values()) or 1
        p *= max(m["p"].values()) / t
    return p


# ---------------------------------------------------------------- hafta yönetimi
def program_yukle(api, maclar: list[dict], hafta: str | None = None, kapanis: str | None = None,
                  resmi_id: int | None = None, hemen_hesapla: bool = True) -> dict:
    with KILIT:
        d = yukle()
        if d.get("maclar"):
            d.setdefault("gecmis", []).append(_arsiv(d))
            d["gecmis"] = d["gecmis"][-20:]
        maclar = sorted(maclar, key=lambda m: m["sira"])
        for i, m in enumerate(maclar, 1):
            m["sira"] = i
        d.update({"hafta": hafta or f"{date.today().isoformat()} haftası", "kapanis": kapanis, "maclar": maclar,
                  "oynanan": None, "yuklenme": time.time(), "resmi_id": resmi_id, "guncelleme": 0,
                  "kapanis_donduruldu": None, "kapanis_oneri": None, "son_analiz": None})
        if api is not None:
            try:
                eslestir(api, d["maclar"])
            except Exception as e:
                d["eslesme_hatasi"] = str(e)[:160]
        for m in d["maclar"]:
            if m.get("sonuc"):
                m.update({"p": {k: 1.0 if k == m["sonuc"] else 0.0 for k in "102"}, "kaynak": "resmi sonuç"})
            elif api is not None and hemen_hesapla:
                mac_olasiligi(api, m)
            else:
                mac_olasiligi(None, m)
        if api is not None and hemen_hesapla:
            d["guncelleme"] = time.time()
        if not d.get("kapanis"):
            bas = sorted(m["baslama"] for m in d["maclar"] if m.get("baslama"))
            d["kapanis"] = bas[0] if bas else None
        kaydet(d)
        return d


def _arsiv(d: dict) -> dict:
    kapanis_dondur(d)
    a = {"hafta": d.get("hafta"), "n": len(d["maclar"]), "kapanis": d.get("kapanis"), "resmi_id": d.get("resmi_id"),
         "detay": [{"sira": m["sira"], "ev": m["ev"], "dep": m["dep"], "fid": m.get("fid"), "kapanis_p": _kapanis_p(d, m),
                    "sonuc": m.get("sonuc"), "skor": m.get("skor")} for m in d["maclar"]],
         "oynanan_tam": d.get("oynanan"), "kapanis_oneri": d.get("kapanis_oneri"),
         "sonuclar": {m["sira"]: m.get("sonuc") for m in d["maclar"]},
         "maclar": [f'{m["ev"]} - {m["dep"]}' for m in d["maclar"]]}
    try:
        dn = hafta_denetimi(d)
        if dn:
            a["denetim"] = {k: v for k, v in dn.items() if k != "satirlar"}
    except Exception:
        pass
    if d.get("oynanan"):
        gercek = {m["sira"]: m["sonuc"] for m in d["maclar"] if m.get("sonuc")}
        a["oynanan"] = {"kolon": d["oynanan"].get("kolon"), "tutar": d["oynanan"].get("tutar")}
        if gercek:
            a["sonuc"] = toto.degerlendir(_oynanan_secim(d["oynanan"], gercek), gercek)
    return a


def mac_duzenle(api, sira: int, alanlar: dict) -> dict:
    with KILIT:
        d = yukle()
        m = next((x for x in d["maclar"] if x["sira"] == sira), None)
        if m is None:
            raise ValueError("Maç bulunamadı")
        if "zorunlu" in alanlar:
            z = [s for s in (alanlar["zorunlu"] or []) if s in ("1", "0", "2")]
            m["zorunlu"] = z or None
        if "oranlar" in alanlar:
            m["oranlar"] = {k: float(v) for k, v in (alanlar["oranlar"] or {}).items() if v not in (None, "")} or None
        if "fid" in alanlar:
            m["fid"] = int(alanlar["fid"]) if alanlar["fid"] else None
            m["elle_eslesti"] = bool(m["fid"])
        if "sonuc" in alanlar:                          # çekilişle belirlenen / elle girilen sonuç
            s = alanlar["sonuc"]
            if s in ("1", "0", "2"):
                m.update({"sonuc": s, "p": {k: 1.0 if k == s else 0.0 for k in "102"}, "kaynak": "bitti"})
            else:
                m.pop("sonuc", None)
                m["kaynak"] = None
                m["p"] = ((m.get("tarihce") or [{}])[-1]).get("p")   # elle sonuç silindi: 1.0 olasılık kalmasın
                mac_olasiligi(api, m)
        if "oranlar" in alanlar or "fid" in alanlar:
            mac_olasiligi(api, m)
        kaydet(d)
        return d


def oyna(secimler: list[dict], tutar: float | None, kolon: int, kuponlar: list[list[str]] | None = None) -> dict:
    with KILIT:
        d = yukle()
        if kuponlar:
            n = len(d["maclar"])
            if len(kuponlar) > 50 or any(len(k) != n or any(not s or set(s) - set("102") or len(set(s)) != len(s) for s in k) for k in kuponlar):
                raise ValueError("Kupon bu haftanın maçlarıyla uyuşmuyor.")
            kolon = sum(TK.kolon(k) for k in kuponlar)
        d["oynanan"] = {**({"kuponlar": kuponlar, "kapsama": [round(sum((m.get("p") or VARSAYILAN_P)[k] for c in kuponlar for k in c[i])
                                                                            / len(kuponlar), 4) for i, m in enumerate(d["maclar"])]}
                           if kuponlar else {}),
                        "secimler": secimler, "kolon": kolon, "tutar": tutar,
                        "zaman": datetime.now().strftime("%d.%m.%Y %H:%M")}
        kaydet(d)
        return d


def arsiv_tamamla(api, d: dict) -> int:
    """Arşivlenmiş (önceki) haftalarda sonucu henüz gelmemiş maçları tamamlar, değerlendirmeyi yeniler."""
    n = 0
    for g in (d.get("gecmis") or [])[-3:]:
        eksik = [x for x in g.get("detay") or [] if not x.get("sonuc") and x.get("fid")]
        if not eksik:
            continue
        for x in eksik:
            try:
                fx = api.mac(x["fid"])
            except Exception:
                continue
            if fx["fixture"]["status"]["short"] not in BITTI:
                continue
            ft = (fx.get("score") or {}).get("fulltime") or fx.get("goals") or {}
            h, a_ = ft.get("home"), ft.get("away")
            if h is None:
                continue
            x["sonuc"], x["skor"] = ("1" if h > a_ else "0" if h == a_ else "2"), f"{h}-{a_}"
            n += 1
        g["sonuclar"] = {x["sira"]: x.get("sonuc") for x in g["detay"]}
        sahte = {"kapanis": g.get("kapanis"), "oynanan": g.get("oynanan_tam"), "kapanis_oneri": g.get("kapanis_oneri"),
                 "kapanis_donduruldu": True,
                 "maclar": [{**x, "sira": x["sira"]} for x in g["detay"]]}
        try:
            dn = hafta_denetimi(sahte)
            g["denetim"] = {k: v for k, v in dn.items() if k != "satirlar"}
            if g.get("oynanan_tam"):
                gercek = {x["sira"]: x["sonuc"] for x in g["detay"] if x.get("sonuc")}
                g["sonuc"] = toto.degerlendir(_oynanan_secim(g["oynanan_tam"], gercek), gercek)
        except Exception:
            pass
    return n


def guncelle(api, zorla: bool = False, en_eski_sn: int = 900) -> dict:
    with KILIT:
        d = yukle()
        if d.get("maclar") and (zorla or time.time() - d.get("guncelleme", 0) > en_eski_sn):
            olasiliklari_guncelle(api, d)
            try:
                arsiv_tamamla(api, d)
            except Exception:
                pass
            kaydet(d)
        return d


def karne(d: dict) -> list[dict]:
    """Sonuçlanan bütün haftalar; kupon oynanmamış haftalarda da robotun önerisi görünür."""
    return [g for g in d.get("gecmis", []) if g.get("sonuc") or (g.get("denetim") or {}).get("biten")]


# ---------------------------------------------------------------- resmi Spor Toto verisi (sportoto.gov.tr)
RESMI = "https://webapi.sportoto.gov.tr/"
_SONUC_KOD = {1: "1", 0: "0", 2: "2", "1": "1", "0": "0", "2": "2"}


def _resmi_get(yol: str, zaman_asimi: int = 20):
    import urllib.request
    istek = urllib.request.Request(RESMI + yol, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36",
        "Accept": "application/json", "Origin": "https://www.sportoto.gov.tr", "Referer": "https://www.sportoto.gov.tr/"})
    with urllib.request.urlopen(istek, timeout=zaman_asimi) as r:
        return json.loads(r.read().decode("utf-8"))


def sezon_adi(bugun: date | None = None) -> str:
    b = bugun or date.today()
    return f"{b.year}/{b.year + 1}" if b.month >= 7 else f"{b.year - 1}/{b.year}"


def _no(ad: str) -> int:
    m = re.match(r"\s*(\d+)", ad or "")
    return int(m.group(1)) if m else -1


def resmi_ayristir(rid, ad, kapanis, nesneler: list) -> dict:
    """webapi.sportoto.gov.tr GetGameMatches çıktısını robotun maç listesine çevirir."""
    maclar = []
    for i, x in enumerate(nesneler or [], 1):
        m = x.get("match") or {}
        ev = ((m.get("homeTeam") or {}).get("name") or x.get("homeTeamName") or "").strip()
        dep = ((m.get("awayTeam") or {}).get("name") or x.get("awayTeamName") or "").strip()
        if not ev or not dep:
            continue
        tarih = (m.get("date") or x.get("date") or "")
        sk = m.get("score") or {}
        kod = m.get("fullTimeWin") if m.get("fullTimeWin") is not None else x.get("fullTimeWin")
        sonuc = _SONUC_KOD.get(kod)
        noter = m.get("noterWin") if m.get("noterWin") is not None else x.get("noterWin")
        mac = {"sira": i, "ev": ev, "dep": dep, "tarih": tarih[:10] if tarih[:4] != "0001" else None,
               "saat": tarih[11:16] if tarih[:4] != "0001" else None,
               "logo_ev": x.get("homeTeamLogoUrl") or None, "logo_dep": x.get("awayTeamLogoUrl") or None}
        if sonuc is not None:
            mac["resmi_sonuc"] = sonuc
            if sk.get("homeRegular") is not None:
                mac["resmi_skor"] = f'{sk.get("homeRegular")}-{sk.get("awayRegular")}'
            if noter not in (None, 0, "0"):
                mac["noter"] = True
        maclar.append(mac)
    return {"resmi_id": rid, "hafta": ad, "kapanis": kapanis, "maclar": maclar}


def resmi_program(getir=_resmi_get) -> dict:
    """Sitede yayımlanan en güncel Spor Toto oyun programını getirir."""
    sezon = sezon_adi()
    adlar = (getir(f"api/GameRound/GetGameRoundNamesByYear?year={sezon}") or {}).get("object") or []
    adlar = [a for a in adlar if a.get("isPublished", True)]
    if not adlar:
        raise RuntimeError("Spor Toto sitesinde bu sezon için yayımlanmış program bulunamadı.")
    son = max(adlar, key=lambda a: (_no(a.get("name")), a.get("id", 0)))
    rid = son["id"]
    nesneler = (getir(f"api/GameMatch/GetGameMatches/?gameRoundId={rid}") or {}).get("object") or []
    kapanis = None
    try:
        for r in (getir("api/GameRound") or {}).get("object") or []:
            if r.get("id") == rid:
                kapanis = (r.get("roundCloseDate") or "").replace("T", " ")[:16] or None
                break
    except Exception:
        pass
    return resmi_ayristir(rid, f'{sezon} {son.get("name")}', kapanis, nesneler)


def resmi_uygula(api, veri: dict, zorla: bool = False) -> dict:
    """Resmi programı yükler (yeni hafta ise) ya da mevcut haftaya resmi sonuçları işler."""
    if not veri.get("maclar"):
        raise RuntimeError("Resmi programda maç yok.")
    d = yukle()
    yeni = zorla or d.get("resmi_id") != veri["resmi_id"] or not d.get("maclar")
    if yeni:
        maclar = []
        for m in veri["maclar"]:
            x = {k: v for k, v in m.items() if k not in ("resmi_sonuc", "resmi_skor")}
            if m.get("resmi_sonuc"):
                x["sonuc"], x["skor"] = m["resmi_sonuc"], m.get("resmi_skor")
            maclar.append(x)
        program_yukle(api, maclar, veri.get("hafta"), veri.get("kapanis"), veri["resmi_id"], hemen_hesapla=False)
        return {"yeni": True, "mac_sayisi": len(maclar), "hafta": veri.get("hafta")}
    degisen = 0
    with KILIT:
        d = yukle()
        for rm in veri["maclar"]:
            m = next((x for x in d["maclar"] if x["sira"] == rm["sira"]), None)
            if m and rm.get("resmi_sonuc") and m.get("sonuc") != rm["resmi_sonuc"]:
                m.update({"sonuc": rm["resmi_sonuc"], "skor": rm.get("resmi_skor") or m.get("skor"),
                          "p": {k: 1.0 if k == rm["resmi_sonuc"] else 0.0 for k in "102"}, "kaynak": "resmi sonuç"})
                if rm.get("noter"):
                    m["uyari"] = "Sonuç noter çekilişiyle belirlendi."
                degisen += 1
        if veri.get("kapanis") and not d.get("kapanis_resmi"):
            d["kapanis"], d["kapanis_resmi"] = veri["kapanis"], True
        d["resmi_kontrol"] = time.time()
        kaydet(d)
    return {"yeni": False, "islenen_sonuc": degisen, "hafta": d.get("hafta")}
