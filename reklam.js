// Maç Analist · dönen reklam kartları (giriş ve tanıtım sayfası)
// Veriler /api/reklam'dan gelir; rakamlar tahmin defterindeki gerçek kayıtlardır. "Örnek" etiketli kartlar
// anlatım amaçlıdır. Her açılışta farklı karttan başlar, 7 saniyede bir döner; üstüne gelince durur;
// telefonda kaydırılabilir; "hareketi azalt" tercih edilmişse kendiliğinden dönmez ve animasyon oynamaz.
(function(){
  const kok = document.getElementById("reklam");
  if (!kok) return;
  const AZ = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const yuzde = x => x == null ? "–" : "%" + Math.round(x * 100);

  const stil = document.createElement("style");
  stil.textContent = `
  #reklam{position:relative;overflow:hidden;border-radius:16px;background:linear-gradient(145deg,#0b3a82,#1f6fd6);color:#fff;
    display:grid;box-shadow:0 10px 30px #0b3a8233;font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
  #reklam .rk-rk{grid-area:1/1;padding:22px 22px 44px;opacity:0;transform:translateX(24px);transition:opacity .5s,transform .5s;
    pointer-events:none;visibility:hidden;display:flex;flex-direction:column}
  #reklam .rk-rk.rk-acik{visibility:visible}
  #reklam .rk-rk.rk-acik{opacity:1;transform:none;pointer-events:auto}
  #reklam .rk-ust{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:12px}
  #reklam .rk-bas{font-size:19px;font-weight:800;line-height:1.2}
  #reklam .rk-etk{font-size:11px;font-weight:800;letter-spacing:.06em;background:#ffffff26;border:1px solid #ffffff55;border-radius:999px;padding:3px 9px;white-space:nowrap}
  #reklam .rk-etk.rk-ornek{background:#fde68a;color:#5b3d00;border-color:#fde68a}
  #reklam .rk-alt{font-size:13.5px;color:#dbe7fb;margin-top:12px;line-height:1.45}
  #reklam .rk-not{margin-top:auto;padding-top:12px;padding-right:120px;font-size:11px;color:#c9d8f0}
  #reklam .rk-noktalar{position:absolute;right:16px;bottom:12px;display:flex;gap:6px}
  #reklam .rk-noktalar button{width:8px;height:8px;border-radius:50%;border:0;background:#ffffff66;padding:0;cursor:pointer}
  #reklam .rk-noktalar button.rk-acik{background:#fff;width:20px;border-radius:999px}
  #reklam .rk-sira{display:flex;align-items:center;gap:18px;flex-wrap:wrap}
  #reklam .rk-buyuk{font-size:40px;font-weight:900;line-height:1}
  #reklam .rk-kucuk{font-size:13px;color:#dbe7fb}
  #reklam .rk-cubukkap{margin:9px 0}
  #reklam .rk-cubukad{font-size:13px;display:flex;justify-content:space-between;margin-bottom:4px}
  #reklam .rk-yol{height:9px;border-radius:9px;background:#ffffff22;overflow:hidden;margin-bottom:3px}
  #reklam .rk-dolu{height:100%;width:0;border-radius:9px;background:#fff;transition:width 1.2s cubic-bezier(.2,.8,.2,1)}
  #reklam .rk-dolu.rk-acikr{background:#ffffff77}
  #reklam .rk-dolu.rk-yesil{background:#4ade80}
  #reklam .rk-satir{display:flex;justify-content:space-between;gap:10px;font-size:13.5px;padding:6px 0;border-bottom:1px solid #ffffff22;
    opacity:0;transform:translateY(6px);transition:opacity .4s,transform .4s}
  #reklam .rk-satir.rk-gor{opacity:1;transform:none}
  #reklam .rk-cta{display:inline-block;margin-top:14px;background:#fff;color:#0b3a82;font-weight:800;padding:10px 18px;border-radius:10px;text-decoration:none}
  #reklam .rk-mac{font-size:22px;font-weight:900;margin:2px 0 6px}
  #reklam .rk-yonga{display:inline-block;background:#ffffff26;border-radius:8px;padding:4px 10px;font-size:13px;margin-right:6px}
  #reklam svg text{font-family:inherit}
  @media (max-width:560px){#reklam .rk-buyuk{font-size:34px}#reklam .rk-bas{font-size:17px}}`;
  document.head.appendChild(stil);

  // sınıf adları "rk-" önekli: sayfanın kendi stilleriyle (ör. giriş sayfasındaki .ust) çakışmasın
  const ON = s => s.split(" ").filter(Boolean).map(x => "rk-" + x).join(" ");
  function el(t, sinif, metin){ const e = document.createElement(t); if (sinif) e.className = ON(sinif); if (metin != null) e.textContent = metin; return e; }
  function say(e, hedef, bicim, sure){       // sayarak artan rakam
    if (AZ){ e.textContent = bicim(hedef); return; }
    const t0 = performance.now(); sure = sure || 1100;
    (function ad(t){ const k = Math.min(1, (t - t0) / sure); e.textContent = bicim(hedef * (1 - Math.pow(1 - k, 3)));
      if (k < 1) requestAnimationFrame(ad); })(t0);
  }
  function halka(oran, beklenen){            // yüzde halkası + modelin beklediği işaret çizgisi
    const NS = "http://www.w3.org/2000/svg", r = 46, c = 2 * Math.PI * r;
    const s = document.createElementNS(NS, "svg"); s.setAttribute("viewBox", "0 0 120 120"); s.setAttribute("width", "120"); s.setAttribute("height", "120");
    s.setAttribute("role", "img"); s.setAttribute("aria-label", `Gerçekleşen ${yuzde(oran)}, beklenen ${yuzde(beklenen)}`);
    const zemin = document.createElementNS(NS, "circle"); Object.entries({cx: 60, cy: 60, r, fill: "none", stroke: "#ffffff2e", "stroke-width": 12}).forEach(([a, v]) => zemin.setAttribute(a, v));
    const dol = document.createElementNS(NS, "circle"); Object.entries({cx: 60, cy: 60, r, fill: "none", stroke: "#4ade80", "stroke-width": 12, "stroke-linecap": "round",
      transform: "rotate(-90 60 60)", "stroke-dasharray": c, "stroke-dashoffset": c}).forEach(([a, v]) => dol.setAttribute(a, v));
    dol.style.transition = AZ ? "none" : "stroke-dashoffset 1.3s cubic-bezier(.2,.8,.2,1)";
    s.appendChild(zemin); s.appendChild(dol);
    if (beklenen != null){
      const a = (beklenen * 360 - 90) * Math.PI / 180, x1 = 60 + 37 * Math.cos(a), y1 = 60 + 37 * Math.sin(a), x2 = 60 + 56 * Math.cos(a), y2 = 60 + 56 * Math.sin(a);
      const l = document.createElementNS(NS, "line"); Object.entries({x1, y1, x2, y2, stroke: "#fde68a", "stroke-width": 3}).forEach(([k, v]) => l.setAttribute(k, v)); s.appendChild(l);
    }
    const t = document.createElementNS(NS, "text"); Object.entries({x: 60, y: 67, "text-anchor": "middle", fill: "#fff", "font-size": 24, "font-weight": 900}).forEach(([a, v]) => t.setAttribute(a, v));
    t.textContent = yuzde(oran); s.appendChild(t);
    s._oyna = () => { dol.setAttribute("stroke-dashoffset", c * (1 - oran)); };
    s._sifirla = () => { dol.setAttribute("stroke-dashoffset", c); };
    return s;
  }
  function cubuk(ad, sag, oran, sinif){
    const k = el("div", "cubukkap"); const b = el("div", "cubukad"); b.appendChild(el("span", null, ad)); b.appendChild(el("b", null, sag)); k.appendChild(b);
    const y = el("div", "yol"); const d = el("div", "dolu " + (sinif || "")); d.dataset.w = Math.round(oran * 100); y.appendChild(d); k.appendChild(y); return k;
  }

  const CIZ = {
    gun_karnesi(k, g){
      const sira = el("div", "sira"); const h = halka(k.isabet, k.beklenen); sira.appendChild(h);
      const sag = el("div"); const b = el("div", "buyuk"); sag.appendChild(b);
      sag.appendChild(el("div", "kucuk", `${k.tarih} · ${k.toplam} tahmin`));
      sag.appendChild(el("div", null, `✅ ${k.kazandi} tuttu · ❌ ${k.kaybetti} tutmadı`)).style.marginTop = "8px";
      sag.appendChild(el("div", "kucuk", `Gerçekleşen ${yuzde(k.isabet)} · modelin beklediği ${yuzde(k.beklenen)} (sarı çizgi)`));
      sira.appendChild(sag); g.appendChild(sira);
      return () => { h._sifirla(); requestAnimationFrame(() => h._oyna()); say(b, k.kazandi, v => Math.round(v) + "/" + k.toplam); };
    },
    kalibrasyon(k, g){
      k.cubuklar.forEach(c => { g.appendChild(cubuk(`${c.ad} (${c.n})`, `${yuzde(c.isabet)} / ${yuzde(c.beklenen)}`, c.isabet, "yesil"));
        const y = el("div", "yol"); const d = el("div", "dolu acikr"); d.dataset.w = Math.round(c.beklenen * 100); y.appendChild(d); g.lastChild.appendChild(y); });
    },
    gunun_analizi(k, g){
      g.appendChild(el("div", "kucuk", `Bugün ${k.saat}`)); g.appendChild(el("div", "mac", k.mac));
      const y = el("div"); y.appendChild(el("span", "yonga", k.secim)); if (k.oran) y.appendChild(el("span", "yonga", "oran " + Number(k.oran).toFixed(2))); g.appendChild(y);
      const b = el("div", "buyuk"); b.style.marginTop = "14px"; g.appendChild(b); g.appendChild(el("div", "kucuk", "modelin olasılığı"));
      g.appendChild(cubuk("", "", k.olasilik, "yesil"));
      return () => say(b, k.olasilik * 100, v => "%" + Math.round(v));
    },
    son_sonuclar(k, g){
      k.liste.forEach(x => { const s = el("div", "satir"); s.appendChild(el("span", null, `${x.tuttu ? "✅" : "❌"} ${x.mac}`));
        s.appendChild(el("span", "kucuk", `${x.secim} · ${yuzde(x.olasilik)}`)); g.appendChild(s); });
      return () => g.querySelectorAll(".rk-satir").forEach((s, i) => { s.classList.remove("rk-gor"); setTimeout(() => s.classList.add("rk-gor"), AZ ? 0 : 120 * i); });
    },
    deger(k, g){
      g.appendChild(el("div", "kucuk", `Oran ${k.oran.toFixed(2)} → 1 / ${k.oran.toFixed(2)} = ${yuzde(k.ima)}`));
      g.appendChild(cubuk("Oranın ima ettiği", yuzde(k.ima), k.ima, "acikr"));
      g.appendChild(cubuk("Modelin bulduğu", yuzde(k.model), k.model, "yesil"));
      const fark = (k.model * k.oran - 1); const b = el("div", "buyuk"); b.style.marginTop = "8px"; g.appendChild(b);
      g.appendChild(el("div", "kucuk", "beklenen değer (olasılık × oran − 1)"));
      return () => say(b, fark * 100, v => "+%" + v.toFixed(1));
    },
    kasa(k, g){
      const tl = x => x.toLocaleString("tr-TR") + " ₺";
      g.appendChild(cubuk("Kasa", tl(k.kasa), 1, "acikr"));
      g.appendChild(cubuk("Tek seçime en fazla", tl(k.kasa * k.oran_sinir), k.oran_sinir, "yesil"));      // gerçek oranında (abartısız)
      const b = el("div", "buyuk"); b.style.marginTop = "8px"; g.appendChild(b); g.appendChild(el("div", "kucuk", "kasanın en fazla bu kadarı tek seçime"));
      return () => say(b, k.oran_sinir * 100, v => "%" + v.toFixed(0));
    },
    deneme(k, g){
      const sira = el("div", "sira"); const b = el("div", "buyuk"); b.style.fontSize = "64px"; sira.appendChild(b);
      const s = el("div"); s.appendChild(el("div", null, "maç analizi ücretsiz")).style.fontWeight = "800"; s.appendChild(el("div", "kucuk", `${k.gun} gün içinde kullan`)); sira.appendChild(s);
      g.appendChild(sira);
      if (!/\/giris/.test(location.pathname)){ const a = el("a", "cta", "Ücretsiz dene"); a.href = "/giris?kayit=1" + (new URLSearchParams(location.search).get("davet") ? "&davet=" + encodeURIComponent(new URLSearchParams(location.search).get("davet")) : ""); g.appendChild(a); }
      return () => say(b, k.analiz, v => Math.round(v));
    }
  };

  let kartlar = [], sira = 0, zaman = null, durdu = false;
  function goster(i){
    if (!kartlar.length) return;
    sira = (i + kartlar.length) % kartlar.length;
    kok.querySelectorAll(".rk-rk").forEach((r, j) => r.classList.toggle("rk-acik", j === sira));
    kok.querySelectorAll(".rk-noktalar button").forEach((b, j) => { b.classList.toggle("rk-acik", j === sira); b.setAttribute("aria-current", j === sira); });
    const r = kartlar[sira];
    r.dom.querySelectorAll(".rk-dolu").forEach(d => { d.style.width = "0"; });
    requestAnimationFrame(() => setTimeout(() => r.dom.querySelectorAll(".rk-dolu").forEach(d => d.style.width = d.dataset.w + "%"), 60));
    if (r.oyna) r.oyna();
    try{ localStorage.setItem("ma_reklam", String(sira)); }catch(e){}
  }
  function ileri(){ if (!durdu) goster(sira + 1); }

  fetch("/api/reklam").then(r => r.json()).then(d => {
    const liste = (d.kartlar || []).filter(k => CIZ[k.tur]);
    if (!liste.length){ kok.style.display = "none"; return; }
    kok.setAttribute("role", "region"); kok.setAttribute("aria-roledescription", "dönen tanıtım"); kok.setAttribute("aria-label", "Maç Analist tanıtım kartları");
    liste.forEach(k => {
      const r = el("div", "rk"); r.setAttribute("aria-live", "off");
      const u = el("div", "ust"); u.appendChild(el("div", "bas", k.baslik));
      u.appendChild(el("span", "etk" + (k.ornek ? " ornek" : ""), k.ornek ? "ÖRNEK" : k.tur === "deneme" ? "ÜCRETSİZ" : "GERÇEK VERİ")); r.appendChild(u);
      const g = el("div"); r.appendChild(g);
      const oyna = CIZ[k.tur](k, g);
      if (k.alt) r.appendChild(el("div", "alt", k.alt));
      r.appendChild(el("div", "not", k.not || ""));
      kok.appendChild(r); kartlar.push({dom: r, oyna});
    });
    const n = el("div", "noktalar"); kartlar.forEach((_, i) => { const b = el("button"); b.setAttribute("aria-label", `${i + 1}. kart`); b.onclick = () => goster(i); n.appendChild(b); });
    kok.appendChild(n);
    let bas = 0;                              // her açılışta bir sonraki karttan başla
    try{ bas = (parseInt(localStorage.getItem("ma_reklam") || "-1", 10) + 1) % kartlar.length; }
    catch(e){ bas = Math.floor(Math.random() * kartlar.length); }
    if (isNaN(bas)) bas = 0;
    goster(bas);
    if (!AZ) zaman = setInterval(ileri, 7000);
    kok.addEventListener("mouseenter", () => durdu = true); kok.addEventListener("mouseleave", () => durdu = false);
    kok.addEventListener("focusin", () => durdu = true); kok.addEventListener("focusout", () => durdu = false);
    let x0 = null;
    kok.addEventListener("touchstart", e => { x0 = e.touches[0].clientX; }, {passive: true});
    kok.addEventListener("touchend", e => { if (x0 == null) return; const dx = e.changedTouches[0].clientX - x0;
      if (Math.abs(dx) > 40) goster(sira + (dx < 0 ? 1 : -1)); x0 = null; });
  }).catch(() => { kok.style.display = "none"; });
})();
