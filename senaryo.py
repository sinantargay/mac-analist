"""Canlı maçta "karşı senaryo": baskın takım varken öbür tarafın gol atma ihtimali ve bunun maça etkisi.

Model olasılıklarını DEĞİŞTİRMEZ; aynı modelden "şu gol şimdi gelirse ne olur?" hesaplar ve gösterir.
Amaç: yorumlar tek yönlü olmasın; baskı yapan takımın kontradan gol yeme ihtimali ve bunun hangi
tahminleri boşa düşüreceği her zaman görünsün.
"""
from __future__ import annotations

import model as M


def _oran(a, b):
    a, b = a or 0, b or 0
    return a / (a + b) if (a + b) > 0 else None


def _yzd(p: float) -> str:
    return f"%{round(p * 100)}"


def _kacta(p: float) -> str:
    return f"yaklaşık {max(round(1 / p), 1)} maçta 1" if p > 0.01 else "çok düşük"


def baskin_taraf(c: dict) -> tuple[str | None, dict]:
    """Topa sahip olma, şut ve xG paylarından baskın tarafı bulur (yalnız gösterge; olasılığı etkilemez)."""
    sahip = c.get("topa_sahip_olma_ev")
    sahip = sahip / 100 if sahip is not None and sahip > 1 else sahip
    sut = _oran((c.get("toplam_sut") or {}).get("ev"), (c.get("toplam_sut") or {}).get("dep"))
    xg = _oran((c.get("xg") or {}).get("ev"), (c.get("xg") or {}).get("dep"))
    isabet = _oran((c.get("isabetli_sut") or {}).get("ev"), (c.get("isabetli_sut") or {}).get("dep"))
    parcalar = [(v, w) for v, w in ((sahip, 1.0), (sut, 1.5), (isabet, 1.0), (xg, 2.0)) if v is not None]
    if not parcalar:
        return None, {}
    puan = sum(v * w for v, w in parcalar) / sum(w for _, w in parcalar)   # 0.5 = dengeli, >0.5 ev baskın
    gosterge = {"sahip_ev": sahip, "sut_payi_ev": sut, "xg_payi_ev": xg, "isabet_payi_ev": isabet,
                "baski_puani_ev": round(puan, 3)}
    if puan >= 0.60:
        return "ev", gosterge
    if puan <= 0.40:
        return "dep", gosterge
    return None, gosterge


def _bir_x_iki(lh: float, la: float, skor: tuple[int, int]) -> dict:
    m = M.skor_matrisi(lh, la, dixon_coles=False, mevcut=skor)
    p = M.pazarlar(m, skor)
    return {"1": p["1X2"]["1"], "X": p["1X2"]["X"], "2": p["1X2"]["2"],
            "KG_var": p["KG"]["var"], "ust2.5": p["alt_ust"][2.5]["ust"]}


def karsi_senaryo(a: dict) -> dict | None:
    """Canlı maç analizinden (analyzer.mac_analizi sonucu) karşı senaryo üretir."""
    c = a.get("canli")
    sg = a.get("sonraki_gol")
    if not c or not sg:
        return None
    try:
        ev_ad, dep_ad = [s.strip() for s in a["mac"].split(" - ", 1)]
    except Exception:
        ev_ad, dep_ad = "Ev sahibi", "Deplasman"
    lh, la = (c.get("kalan_beklenen_gol") or {}).get("ev", 0.0), (c.get("kalan_beklenen_gol") or {}).get("dep", 0.0)
    try:
        h, d = [int(x) for x in str(c.get("skor", "0-0")).split("-")]
    except Exception:
        h, d = 0, 0
    baskin, g = baskin_taraf(c)
    simdi = _bir_x_iki(lh, la, (h, d))
    ev_gol = _bir_x_iki(lh, la, (h + 1, d))
    dep_gol = _bir_x_iki(lh, la, (h, d + 1))
    ad = {"ev": ev_ad, "dep": dep_ad}

    def kim_kazanir(x: dict, taraf: str) -> float:
        return x["1"] if taraf == "ev" else x["2"]

    satirlar, uyarilar = [], []
    if baskin:
        diger = "dep" if baskin == "ev" else "ev"
        b, o = ad[baskin], ad[diger]
        p_diger = sg.get(diger, 0.0)
        ayrinti = []
        if g.get("sahip_ev") is not None:
            sp = g["sahip_ev"] if baskin == "ev" else 1 - g["sahip_ev"]
            ayrinti.append(f"topa sahip olma %{round(sp * 100)}")
        ts = c.get("toplam_sut") or {}
        if ts.get("ev") is not None:
            ayrinti.append(f"şut {ts.get(baskin) or 0}-{ts.get(diger) or 0}")
        xg = c.get("xg") or {}
        if xg.get("ev") is not None:
            ayrinti.append(f"xG {xg.get(baskin) or 0:.2f}-{xg.get(diger) or 0:.2f}")
        satirlar.append(f"🔄 Karşı senaryo: {b} baskılı" + (f" ({', '.join(ayrinti)})." if ayrinti else "."))
        satirlar.append(f"Ama bir sonraki golün {o} tarafından atılma ihtimali {_yzd(p_diger)} ({_kacta(p_diger)}). "
                        f"Baskı, golün garantisi değildir; kontra atak her zaman ihtimal dahilinde.")
        kont = dep_gol if diger == "dep" else ev_gol
        once, sonra = kim_kazanir(simdi, baskin), kim_kazanir(kont, baskin)
        satirlar.append(f"{o} şimdi gol atarsa: {b} için kazanma ihtimali {_yzd(once)} → {_yzd(sonra)}; "
                        f"{o} için {_yzd(kim_kazanir(simdi, diger))} → {_yzd(kim_kazanir(kont, diger))}.")
        dusen = []
        if once - sonra >= 0.15:
            dusen.append(f"'{b} kazanır'")
        if simdi["KG_var"] < 0.5 <= kont["KG_var"]:
            dusen.append("'karşılıklı gol yok'")
        if simdi["ust2.5"] < 0.5 <= kont["ust2.5"]:
            dusen.append("'2.5 alt'")
        if dusen:
            satirlar.append("Bu senaryoda " + ", ".join(dusen) + " yönündeki tahminler boşa düşer; tek yönlü yoruma güvenmeyin.")
        # verimlilik / kontra tehlikesi göstergeleri
        ts_b, ts_o = (ts.get(baskin) or 0), (ts.get(diger) or 0)
        xg_b, xg_o = xg.get(baskin), xg.get(diger)
        if xg_b is not None and ts_b >= 6 and xg_b / ts_b <= 0.08:
            uyarilar.append(f"{b} çok şut çekiyor ama pozisyon kalitesi düşük (şut başına xG {xg_b / ts_b:.2f}); baskı verimsiz.")
        if xg_o is not None and ts_o >= 2 and xg_o / ts_o >= 0.15:
            uyarilar.append(f"{o} az şut çekiyor ama net pozisyon buluyor (şut başına xG {xg_o / ts_o:.2f}): kontra tehlikesi yüksek.")
        isb = c.get("isabetli_sut") or {}
        if (isb.get(diger) or 0) >= 2 and ts_o and (isb.get(diger) or 0) / ts_o >= 0.5:
            uyarilar.append(f"{o} tarafının şutlarının yarısından fazlası kaleyi buluyor; az ama etkili.")
        if h == d and c.get("dakika", 0) >= 60 and p_diger >= 0.2:
            uyarilar.append("Skor eşitken son dakikalara girilirken baskılı takım öne açılır; arkada boşluk artar.")
    else:
        if g:
            satirlar.append("🔄 Karşı senaryo: sahada belirgin baskın taraf yok (oyun dengeli).")
        else:       # istatistik gelmedi: "dengeli" demek yanlış olur, baskı ölçülemiyor
            satirlar.append("🔄 Karşı senaryo: saha istatistiği (şut, topa sahip olma, xG) gelmedi; baskı ölçülemiyor.")
        if h != d:  # skor üstünlüğü ayrıca söylenir; yoksa 2-0 öndeki takım için "dengeli" okunur
            onde = "ev" if h > d else "dep"
            geride = "dep" if onde == "ev" else "ev"
            kont = dep_gol if geride == "dep" else ev_gol
            satirlar.append(f"Skorda {ad[onde]} önde ({h}-{d}); kazanma ihtimali {_yzd(kim_kazanir(simdi, onde))}. "
                            f"{ad[geride]} şimdi gol atarsa {_yzd(kim_kazanir(simdi, onde))} → {_yzd(kim_kazanir(kont, onde))}.")
        satirlar.append(f"Sonraki gol: {ev_ad} {_yzd(sg.get('ev', 0))}, {dep_ad} {_yzd(sg.get('dep', 0))}, "
                        f"gol yok {_yzd(sg.get('yok', 0))}. Sonraki gol için iki yön de açık; tek taraflı bahis risklidir.")
    satirlar += uyarilar
    yuvarla = lambda x: {k: round(v, 3) for k, v in x.items()}
    return {
        "baskin": baskin,
        "baskin_ad": ad.get(baskin) if baskin else None,
        "gosterge": g,
        "simdi": yuvarla(simdi),
        "ev_golu_olursa": yuvarla(ev_gol),
        "dep_golu_olursa": yuvarla(dep_gol),
        "uyarilar": uyarilar,
        "metin": satirlar,
        "not": "Model olasılıkları değiştirilmedi; aynı modelden 'gol şimdi gelirse' senaryosu hesaplandı.",
    }
