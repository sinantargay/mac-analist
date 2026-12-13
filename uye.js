// Maç Analist · üyelik şeridi (yalnız çok kullanıcılı modda sunucu tarafından sayfalara eklenir)
// - Sağ üstte: e-posta, abonelik bitişi, Çıkış
// - Oturum düşerse giriş sayfasına yollar; abonelik yoksa planları gösteren bant çıkarır
(function(){
  if (window.__uyeKurulu) return; window.__uyeKurulu = true;
  const asilFetch = window.fetch.bind(window);
  let bantGosterildi = false;

  window.fetch = async function(...args){
    const r = await asilFetch(...args);
    if (r.status === 401) { location.href = "/giris"; }
    else if (r.status === 402) { aboneBandi(); }
    return r;
  };

  function el(etiket, stil, metin){
    const e = document.createElement(etiket);
    if (stil) e.style.cssText = stil;
    if (metin != null) e.textContent = metin;
    return e;
  }

  async function aboneBandi(teklif){
    if (bantGosterildi) return; bantGosterildi = true;
    let planlar = [], iletisim = null;
    try{ const j = await (await asilFetch("/api/uye/planlar")).json(); planlar = j.planlar || []; iletisim = j.iletisim; }catch(e){}
    const b = el("div", "position:fixed;left:50%;top:64px;transform:translateX(-50%);z-index:99999;max-width:560px;width:calc(100% - 24px);" +
      "background:#fff;color:#0d1b33;border:1px solid #d6e0ee;border-left:5px solid #b7791f;border-radius:12px;" +
      "box-shadow:0 10px 30px #0b3a8233;padding:16px 18px;font:14px/1.5 system-ui,sans-serif");
    b.setAttribute("role", "alert");
    b.appendChild(el("div", "font-weight:700;font-size:16px;margin-bottom:6px", (teklif && teklif.baslik) || "Analizler için abonelik gerekli"));
    b.appendChild(el("div", "color:#5a6b85;margin-bottom:10px",
      (teklif && teklif.metin) || "Hesabınız açık, ancak aktif bir aboneliğiniz yok. Planlar:"));
    const liste = el("div", "display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px");
    for (const p of planlar){
      const one = p.one_cikan || (teklif && teklif.plan === p.kod);
      const k = el("div", "border:" + (one ? "2px solid #0f4fa8" : "1px solid #d6e0ee") + ";border-radius:9px;padding:8px 12px;min-width:110px");
      k.appendChild(el("div", "font-weight:700", p.ad + (one ? " ⭐" : "")));
      k.appendChild(el("div", "font-size:15px;font-weight:700", p.fiyat));
      k.appendChild(el("div", "color:#5a6b85;font-size:12px", `${p.gun} gün · günü ${p.gunluk_maliyet}`));
      liste.appendChild(k);
    }
    b.appendChild(liste);
    b.appendChild(el("div", "color:#5a6b85;font-size:13px",
      "Çevrim içi ödeme yakında. Şimdilik ödeme sonrası abonelik yönetici tarafından tanımlanıyor" +
      (iletisim ? ": " + iletisim : ".")));
    const kapat = el("button", "position:absolute;top:8px;right:10px;border:0;background:none;font-size:18px;cursor:pointer;color:#5a6b85", "✕");
    kapat.setAttribute("aria-label", "Kapat");
    kapat.onclick = () => { b.remove(); bantGosterildi = false; };
    b.appendChild(kapat);
    document.body.appendChild(b);
  }

  async function serit(){
    let ben;
    try{ ben = await (await asilFetch("/api/uye/ben")).json(); }catch(e){ return; }
    if (!ben.cok_kullanici) return;
    if (!ben.giris) { location.href = "/giris"; return; }
    const s = el("div", "position:fixed;right:10px;bottom:10px;z-index:99998;background:#0b3a82;color:#fff;border-radius:999px;" +
      "padding:6px 8px 6px 14px;font:12.5px/1.4 system-ui,sans-serif;display:flex;align-items:center;gap:10px;box-shadow:0 4px 14px #0b3a8244");
    const dn = ben.deneme;
    const ab = ben.abonelik ? `${ben.abonelik.plan_ad} · ${ben.abonelik.bitis_metin}'e kadar`
             : ben.yonetici ? "yönetici"
             : (dn && dn.aktif) ? `Ücretsiz deneme · ${dn.kalan_analiz}/${dn.toplam_analiz} analiz`
             : "abonelik yok";
    const hesap = el("a", "color:#fff;text-decoration:none;opacity:.95", `👤 ${ben.eposta} · ${ab}`);
    hesap.href = "/hesabim"; hesap.title = "Hesabım: profil, abonelik, şifre";
    s.appendChild(hesap);
    const c = el("button", "border:0;border-radius:999px;background:#fff;color:#0b3a82;font:inherit;font-weight:700;padding:4px 10px;cursor:pointer", "Çıkış");
    c.onclick = async () => { await asilFetch("/api/uye/cikis", {method: "POST", body: "{}"}); location.href = "/giris"; };
    s.appendChild(c);
    document.body.appendChild(s);
    if (ben.davet_kodu && !ben.yonetici){
      const d = el("button", "border:0;border-radius:999px;background:#ffffff22;color:#fff;font:inherit;padding:4px 10px;cursor:pointer", "Davet et");
      d.title = "Arkadaşınız ek ücretsiz analiz kazanır; ilk aboneliğinde size ödül gün eklenir.";
      d.onclick = async () => {
        const link = location.origin + "/tanitim?davet=" + ben.davet_kodu;
        try{ await navigator.clipboard.writeText(link); d.textContent = "Bağlantı kopyalandı ✓"; }catch(e){ d.textContent = link; }
        setTimeout(() => d.textContent = "Davet et", 2500);
      };
      s.insertBefore(d, c);
    }
    const t = ben.teklif;
    if (!ben.yonetici && (!ben.erisim || (t && ["deneme_bitiyor", "yenile"].includes(t.tur)))) aboneBandi(t);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", serit); else serit();
})();
