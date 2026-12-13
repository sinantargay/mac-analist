"""Canlı maç takibi: belirli aralıklarla analizi yeniler, değerli bahis çıkınca uyarır.

Kullanım:  python watch.py <fixture_id> [dakika_araligi]
Her yenileme ~2 istek harcar (maç + canlı oran). Ücretsiz planda (günde ~100 istek)
aralığı 3-5 dakika tutun.
"""
import sys
import time

import analyzer
from api_football import APIFootball


def yaz(a: dict):
    c = a.get("canli", {})
    o = a["olasiliklar"]
    print(f"\n[{time.strftime('%H:%M')}] {a['mac']}  {c.get('skor', '')}  {c.get('dakika', '')}'  "
          f"(kalan istek: {a.get('kalan_istek_hakki')})")
    print(f"  1/X/2: %{o['1X2']['1']*100:.0f} / %{o['1X2']['X']*100:.0f} / %{o['1X2']['2']*100:.0f}"
          f"   2.5 Üst: %{o['ust']['2.5']*100:.0f}   KG: %{o['KG_var']*100:.0f}")
    if "sonraki_gol" in a:
        s = a["sonraki_gol"]
        print(f"  Sonraki gol  ev %{s['ev']*100:.0f} | dep %{s['dep']*100:.0f} | gol yok %{s['yok']*100:.0f}")
    print("  En olası skorlar:", ", ".join(f"{s} (%{p*100:.0f})" for s, p in o["en_olasi_skorlar"][:4]))
    if a.get("degerli_bahisler"):
        print("  🔔 DEĞER:")
        for d in a["degerli_bahisler"]:
            print(f"     {d['bahis']} @ {d['oran']}  model %{d['model_olasiligi']*100:.0f} vs oran %"
                  f"{d['oranin_ima_ettigi']*100:.0f}  BD {d['beklenen_deger']:+.0%}  kasa %{d['onerilen_kasa_yuzdesi']}")
    else:
        print("  Değerli bahis yok.")


def main():
    if len(sys.argv) < 2:
        print(__doc__); return
    fid = int(sys.argv[1])
    aralik = float(sys.argv[2]) if len(sys.argv) > 2 else 4
    api = APIFootball()
    while True:
        a = analyzer.mac_analizi(api, fid)
        yaz(a)
        if a["durum"] in ("FT", "AET", "PEN"):
            print("Maç bitti."); break
        time.sleep(aralik * 60)


if __name__ == "__main__":
    main()
