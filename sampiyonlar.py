"""🏆 Şampiyonlar Ligi özel alanı: maç dosyaları ve ajan değerlendirmeleri.

Akış (her maç günü):
  1. dosya_hazirla(): API'den her ŞL maçı için veri dosyası — oranlar (İY/2Y pazarları dahil, marjı çıkarılmış),
     model olasılıkları, sakatlık/ceza listesi, API tahmini ve form karşılaştırması, puan durumu, son maçlar, ilk 11 (açıklandıysa).
  2. Ajanlar (haber/kadro araştırmacısı, nicel analist, denetçi) dosyayı ve haberleri değerlendirir.
  3. Yönetici (Claude) yalnız denetimden geçen, gerekçesi somut tahminleri veri/sl_tahmin_<tarih>.json'a yazar.
Kural: Gerekçesiz ya da yalnız "model öyle diyor" dayanaklı tahmin yayınlanmaz. Sürpriz tahminleri "yüksek risk" etiketlidir.
"""
from __future__ import annotations

import json
import threading
import time
import traceback
from pathlib import Path

LIG_ID = 2
VERI = Path(__file__).parent / "veri"
KILIT = threading.Lock()
HAZIRLANIYOR: set[str] = set()
YARI = {"İY 1X2", "İY Alt/Üst", "İY KG", "2Y 1X2", "2Y Alt/Üst", "2Y KG", "İY/MS", "Golcü Yarı", "İki Yarıda Gol"}


def _dosya_yolu(tarih: str) -> Path:
    return VERI / f"sl_dosya_{tarih}.json"


def _tahmin_yolu(tarih: str) -> Path:
    return VERI / f"sl_tahmin_{tarih}.json"


def _yaz(p: Path, d) -> None:
    VERI.mkdir(exist_ok=True)
    t = p.with_suffix(".tmp")
    t.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    t.replace(p)


def _oku(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _son_maclar(api, tid: int, n: int = 6) -> list:
    try:
        r = api.get("fixtures", ttl=3600, team=tid, last=n, timezone="Europe/Istanbul")
    except Exception:
        return []
    out = []
    for f in r or []:
        ht = (f.get("score") or {}).get("halftime") or {}
        ev = f["teams"]["home"]["id"] == tid
        out.append({"tarih": f["fixture"]["date"][:10], "lig": f["league"]["name"],
                    "rakip": f["teams"]["away" if ev else "home"]["name"], "yer": "iç" if ev else "dış",
                    "skor": f"{f['goals']['home']}-{f['goals']['away']}", "iy": f"{ht.get('home')}-{ht.get('away')}",
                    "sonuc": "G" if (f["teams"]["home" if ev else "away"].get("winner")) else
                             ("M" if f["teams"]["away" if ev else "home"].get("winner") else "B")})
    return out


def _puan_durumu(api, sezon: int) -> dict:
    try:
        r = api.get("standings", ttl=3600, league=LIG_ID, season=sezon)
    except Exception:
        return {}
    out = {}
    for lig in r or []:
        for grup in (lig.get("league") or {}).get("standings") or []:
            for t in grup:
                out[t["team"]["id"]] = {"sira": t["rank"], "puan": t["points"], "oynanan": t["all"]["played"],
                                        "averaj": t["goalsDiff"], "form": t.get("form"), "aciklama": t.get("description")}
    return out


def mac_dosyasi(api, f: dict, puan: dict) -> dict:
    import analyzer
    fid = f["fixture"]["id"]
    ev, dep = f["teams"]["home"], f["teams"]["away"]
    a = analyzer.mac_analizi(api, fid, oranlari_dahil_et=True, fx=f)
    pazarlar = []
    for g in a.get("oran_tablosu") or []:
        pazarlar.append({"pazar": g["pazar"], "baslik": g["baslik"],
                         "secenekler": [{"etiket": o["etiket"], "secim": o["kural"]["secim"], "cizgi": o["kural"].get("cizgi"),
                                         "model_harman": round(o["olasilik"], 3), "oran": o.get("piyasa")} for o in g["secenekler"]]})
    try:
        inj = api.get("injuries", ttl=1800, fixture=fid) or []
    except Exception:
        inj = []
    sakat = [{"takim": i["team"]["name"], "oyuncu": i["player"]["name"], "tur": i["player"].get("type"),
              "neden": i["player"].get("reason")} for i in inj]
    try:
        p = (api.get("predictions", ttl=3600, fixture=fid) or [{}])[0]
    except Exception:
        p = {}
    tahmin_api = None
    if p:
        tahmin_api = {"oneri": (p.get("predictions") or {}).get("advice"),
                      "yuzde": (p.get("predictions") or {}).get("percent"),
                      "karsilastirma": p.get("comparison"),
                      "h2h": [{"tarih": h["fixture"]["date"][:10], "ev": h["teams"]["home"]["name"], "dep": h["teams"]["away"]["name"],
                               "skor": f"{h['goals']['home']}-{h['goals']['away']}",
                               "iy": f"{(h.get('score') or {}).get('halftime', {}).get('home')}-{(h.get('score') or {}).get('halftime', {}).get('away')}"}
                              for h in (p.get("h2h") or [])[:6]]}
    try:
        kadro = api.get("fixtures/lineups", ttl=300, fixture=fid) or []
    except Exception:
        kadro = []
    ilk11 = {k["team"]["name"]: {"dizilis": k.get("formation"), "oyuncular": [x["player"]["name"] for x in k.get("startXI") or []]}
             for k in kadro}
    try:
        import on_kontrol as OK
        kontrol = OK.uret(api, f)
    except Exception:
        kontrol = None
    return {"kontrol_listesi": kontrol, 
        "fid": fid, "mac": f"{ev['name']} - {dep['name']}", "ev": ev["name"], "dep": dep["name"],
        "logo_ev": ev.get("logo"), "logo_dep": dep.get("logo"), "saat": f["fixture"]["date"],
        "hakem": f["fixture"].get("referee"), "stadyum": (f["fixture"].get("venue") or {}).get("name"),
        "puan": {"ev": puan.get(ev["id"]), "dep": puan.get(dep["id"])},
        "model": {"beklenen_gol": a.get("mac_oncesi_beklenen_gol"), "takim_ornek": a.get("takim_ornek"),
                  "ms": a["olasiliklar"]["1X2"], "ilk_yari": {k: v for k, v in (a.get("ilk_yari") or {}).items() if k != "golcu"},
                  "iy_ms_en_olasi": (a.get("yarilar") or {}).get("en_olasi")},
        "pazarlar": pazarlar, "sakat_cezali": sakat, "api_tahmini": tahmin_api, "ilk11": ilk11,
        "son_maclar": {"ev": _son_maclar(api, ev["id"]), "dep": _son_maclar(api, dep["id"])},
    }


def dosya_hazirla(api, tarih: str) -> dict:
    fxs = [f for f in api.gunun_maclari(tarih) if f["league"]["id"] == LIG_ID]
    sezon = fxs[0]["league"]["season"] if fxs else None
    puan = _puan_durumu(api, sezon) if sezon else {}
    maclar = []
    for f in fxs:
        try:
            maclar.append(mac_dosyasi(api, f, puan))
        except Exception as e:
            traceback.print_exc()
            maclar.append({"fid": f["fixture"]["id"], "mac": f"{f['teams']['home']['name']} - {f['teams']['away']['name']}",
                           "hata": str(e)[:200]})
    d = {"tarih": tarih, "zaman": time.time(), "maclar": maclar}
    _yaz(_dosya_yolu(tarih), d)
    return d


def arkaplan(api, tarih: str) -> bool:
    with KILIT:
        if tarih in HAZIRLANIYOR:
            return False
        HAZIRLANIYOR.add(tarih)

    def is_():
        try:
            dosya_hazirla(api, tarih)
        except Exception:
            traceback.print_exc()
        finally:
            with KILIT:
                HAZIRLANIYOR.discard(tarih)
    threading.Thread(target=is_, daemon=True).start()
    return True


def dosya(tarih: str):
    return _oku(_dosya_yolu(tarih))


def tahminler(tarih: str):
    t = _oku(_tahmin_yolu(tarih))
    if t:
        _deftere_yaz(t, tarih)
    return t


def _deftere_yaz(t: dict, tarih: str) -> None:
    """Masanın yayınladığı ve 'kural' taşıyan her seçim deftere yazılır (yayin.py)."""
    try:
        import yayin
        d = dosya(tarih) or {}
        bilgi = {m["fid"]: m for m in d.get("maclar") or []}
        for m in t.get("maclar") or []:
            b = bilgi.get(m.get("fid")) or {}
            for s in m.get("secimler") or []:
                if s.get("kural"):
                    yayin.kaydet(m["fid"], b.get("mac", ""), b.get("saat"), "sl_masa", s["baslik"], s["kural"],
                                 s.get("oran"), s.get("p_bizim"), m.get("karar", ""))
    except Exception:
        pass
