"""Araştırma ajanı: benzer site ve uygulamalarda olup Maç Analist'te olmayan özellikleri tespit eder.

- RAKIPLER / OZELLIKLER: 14.12.2026'da yapılan araştırmanın sonucu (kaynaklar: App Store sayfaları, site özellik
  sayfaları). Yönetim panelinde tablo olarak görünür.
- tara(): Claude'a internet araması yaptırıp yeni özellikleri bulur (Claude anahtarı gerekir, yönetici başlatır).
Ajan KODU KENDİSİ DEĞİŞTİRMEZ: bulduklarını yöneticinin onayına rapor eder. Model, olasılık ya da eşik değiştiren
öneriler önce sınanır (bkz. CALISMA_DISIPLINI.md).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

KLASOR = Path(__file__).parent / "veri" / "rakip"

RAKIPLER = [
    {"ad": "iTahmin", "tur": "TR uygulama", "one_cikan": "canlı istatistik, yapay zeka gol uyarıları (bildirim), ilk yarı verileri"},
    {"ad": "Tahminoloji", "tur": "TR site/uygulama", "one_cikan": "canlı 'Alarmlar' ve reaksiyon analizi (R), günün öne çıkan maçları"},
    {"ad": "TaktikAI / Socai", "tur": "TR uygulama", "one_cikan": "AI maç analizi, favori takım/lig kişisel akış, canlı takip"},
    {"ad": "BetMines", "tur": "uygulama", "one_cikan": "canlı ve maç öncesi tarayıcı, value bet botu, 24 aya kadar geriye dönük test, Telegram grubu"},
    {"ad": "ScoreLab / Skoryum / FootyIQ", "tur": "uygulama", "one_cikan": "momentum grafiği, xG akışı, şut haritası, anlık bildirim, liderlik tablosu"},
    {"ad": "Forebet / FootyStats", "tur": "site", "one_cikan": "matematiksel tahmin, trendler, takım karşılaştırma, maç arama filtresi"},
    {"ad": "Betegy / Oddspedia", "tur": "site", "one_cikan": "oran karşılaştırma, düşen oran uyarısı, kapanış oranına göre kalibrasyon"},
]

# bizde: True = var, "kısmen", False = yok
OZELLIKLER = [
    {"ozellik": "Canlı istatistik, xG ve sonraki gol olasılığı", "rakipler": "iTahmin, Socai", "bizde": True},
    {"ozellik": "Karşı senaryo / reaksiyon analizi (baskın taraf kontradan gol yerse)", "rakipler": "Tahminoloji (R)", "bizde": True,
     "not": "2026.12.14 ile eklendi"},
    {"ozellik": "Değer bahis (beklenen değer) ve kasa yüzdesi", "rakipler": "Betegy, BetPredict", "bizde": True},
    {"ozellik": "Herkese açık karne (isabet takibi)", "rakipler": "Tips.gg, PredictZ", "bizde": True},
    {"ozellik": "Kadro, H2H, puan durumu, eksik oyuncular", "rakipler": "hepsi", "bizde": True},
    {"ozellik": "Yapay zeka sohbet asistanı", "rakipler": "Skoryum", "bizde": True},
    {"ozellik": "Favori takım ile kişisel akış (Takımım)", "rakipler": "Socai, Top Football Predictions", "bizde": True,
     "not": "2026.12.14 ile eklendi (Hesabım → favori takım)"},
    {"ozellik": "Gol/sinyal bildirimi (sayfa açıkken)", "rakipler": "iTahmin", "bizde": True},
    {"ozellik": "Site kapalıyken telefona bildirim (web push)", "rakipler": "iTahmin, ScoreLab, Tahminoloji", "bizde": False,
     "oncelik": "yüksek", "not": "Sunucuda VAPID anahtarı ve servis çalışanı gerekir; model değişikliği yok."},
    {"ozellik": "Momentum / baskı grafiği (dakika dakika)", "rakipler": "ScoreLab, Skoryum, FootyIQ", "bizde": "kısmen",
     "oncelik": "yüksek", "not": "Son 10 dk gidişatı var; grafik yok."},
    {"ozellik": "Filtreli maç tarayıcı (canlı ve maç öncesi)", "rakipler": "BetMines, FootyStats", "bizde": "kısmen",
     "oncelik": "orta", "not": "Radar ve günlük liste var; kullanıcı filtresi yok."},
    {"ozellik": "Düşen oran uyarısı", "rakipler": "Oddspedia, Betegy", "bizde": False, "oncelik": "orta"},
    {"ozellik": "Üyenin kendi kupon geçmişi ve isabeti", "rakipler": "FootyIQ", "bizde": False, "oncelik": "orta"},
    {"ozellik": "Üyelere açık geriye dönük test", "rakipler": "BetMines", "bizde": False, "oncelik": "orta",
     "not": "İç sınama (sinama.py) var; üyeye açık değil."},
    {"ozellik": "Telegram kanalı / bot", "rakipler": "BetMines", "bizde": False, "oncelik": "düşük",
     "not": "Bot hesabını yönetici açmalı."},
    {"ozellik": "Çoklu model uzlaşısı", "rakipler": "Kickalpha", "bizde": False, "oncelik": "düşük",
     "not": "Model değişikliğidir: önce sınama ve onay gerekir."},
    {"ozellik": "Şut haritası", "rakipler": "ScoreLab", "bizde": False, "oncelik": "yok",
     "not": "Veri kaynağımız (API-Football) şut konumu vermiyor."},
]


def rapor() -> dict:
    eksik = [o for o in OZELLIKLER if o["bizde"] is not True]
    son = None
    try:
        dosyalar = sorted(KLASOR.glob("tarama_*.json"))
        if dosyalar:
            son = json.loads(dosyalar[-1].read_text(encoding="utf-8"))
    except Exception:
        son = None
    return {"rakipler": RAKIPLER, "ozellikler": OZELLIKLER,
            "eksik_sayisi": len(eksik), "var_sayisi": len(OZELLIKLER) - len(eksik),
            "son_tarama": son}


ISTEM = """Türkiye'de ve dünyada futbol maç analizi / tahmin hizmeti veren site ve uygulamaları internetten araştır
(ör. iTahmin, Tahminoloji, Forebet, FootyStats, BetMines, Sofascore, yeni çıkan yapay zeka uygulamaları).
Bizim uygulamada şunlar zaten var: {var}.
Bizde OLMAYAN ve kullanıcıların değer verdiği özellikleri bul. Her biri için tek satır yaz:
özellik — hangi rakipte — neden işe yarar. En fazla 10 madde. Kazanç vaadi içeren pazarlama iddialarını özellik sayma.
Sonunda kullandığın kaynak bağlantılarını listele."""


def tara(anahtar: str | None, model: str) -> dict:
    """Claude'un internet arama aracıyla rakip taraması yapar; sonucu veri/rakip/ altına kaydeder."""
    if not anahtar:
        return {"ok": False, "mesaj": "Claude anahtarı yok; tarama için ⚙ Ayarlar'dan ekleyin."}
    import anthropic
    var = ", ".join(o["ozellik"] for o in OZELLIKLER if o["bizde"] is True)
    try:
        c = anthropic.Anthropic(api_key=anahtar)
        r = c.messages.create(model=model, max_tokens=2500,
                              tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": 6}],
                              messages=[{"role": "user", "content": ISTEM.format(var=var)}])
        metin = "\n".join(b.text for b in r.content if getattr(b, "type", "") == "text").strip()
    except Exception as e:
        return {"ok": False, "mesaj": f"Tarama yapılamadı: {str(e)[:200]}"}
    sonuc = {"ok": True, "zaman": time.strftime("%d.%m.%Y %H:%M"), "metin": metin}
    KLASOR.mkdir(parents=True, exist_ok=True)
    (KLASOR / f"tarama_{time.strftime('%Y%m%d_%H%M')}.json").write_text(
        json.dumps(sonuc, ensure_ascii=False, indent=1), encoding="utf-8")
    return sonuc
