// Anuncios discretos de OSINT Puerto Rico.
// Rellena cada <div class="anuncio"> con un patrocinio propio o con Google AdSense (según anuncios.json).
// Si la persona tiene la suscripción anual activa, no se muestra ningún anuncio.
(function () {
  const API = window.APR_API || "https://api.alertapr.com";
  let CONF = null, SUSCRITO = null, ADSENSE = false;

  function token() { try { return localStorage.getItem("apr_t") || ""; } catch (e) { return ""; } }
  async function suscrito() {
    if (SUSCRITO !== null) return SUSCRITO;
    const t = token();
    if (!t) return (SUSCRITO = false);
    try {
      const c = JSON.parse(localStorage.getItem("apr_c") || "null");
      if (c && c.t === t && Date.now() - c.cuando < 12 * 3600e3) return (SUSCRITO = c.activo);
    } catch (e) {}
    try {
      const r = await fetch(`${API}/api/cuenta?t=${encodeURIComponent(t)}`);
      const j = r.ok ? await r.json() : { activo: false };
      SUSCRITO = !!j.activo;
      try { localStorage.setItem("apr_c", JSON.stringify({ t, activo: SUSCRITO, cuando: Date.now() })); } catch (e) {}
    } catch (e) { SUSCRITO = true; }   // sin conexión al servicio: mejor no molestar a un posible suscriptor
    return SUSCRITO;
  }
  async function conf() {
    if (CONF) return CONF;
    try { CONF = await (await fetch("anuncios.json", { cache: "no-store" })).json(); } catch (e) { CONF = {}; }
    return CONF;
  }
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function patrocinio(p) {
    return `<a class="an-p" href="${esc(p.url)}" target="_blank" rel="sponsored noopener">
      ${p.imagen ? `<img src="${esc(p.imagen)}" alt="" loading="lazy">` : ""}
      <span><b>${esc(p.titulo)}</b><small>${esc(p.texto)}</small></span></a>`;
  }
  function adsense(c, slot) {
    if (!ADSENSE) {
      ADSENSE = true;
      const s = document.createElement("script");
      s.async = true; s.crossOrigin = "anonymous";
      s.src = `https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=${encodeURIComponent(c.adsense_client)}`;
      document.head.appendChild(s);
    }
    return `<ins class="adsbygoogle" style="display:block" data-ad-client="${esc(c.adsense_client)}" data-ad-slot="${esc(slot)}" data-ad-format="fluid" data-full-width-responsive="true"></ins>`;
  }

  async function pintar(raiz) {
    const huecos = [...(raiz || document).querySelectorAll(".anuncio:not([data-listo])")];
    if (!huecos.length) return;
    if (await suscrito()) { huecos.forEach(h => h.remove()); return; }
    const c = await conf();
    const pats = (c.patrocinios || []).filter(p => p.activo && (!p.hasta || new Date(p.hasta) > new Date()));
    huecos.forEach((h, i) => {
      h.dataset.listo = "1";
      const lugar = h.dataset.lugar || "panel";
      const p = pats.length ? pats[(i + new Date().getDate()) % pats.length] : null;
      const slot = (c.adsense_slots || {})[lugar];
      let dentro = "";
      if (p && (!c.adsense_client || i % 2 === 0)) dentro = patrocinio(p);
      else if (c.adsense_client && slot) dentro = adsense(c, slot);
      else if (p) dentro = patrocinio(p);
      if (!dentro) { h.remove(); return; }
      h.innerHTML = `<div class="an-cab"><span>Patrocinado</span><a href="suscripcion.html">Quitar anuncios</a></div>${dentro}`;
      if (dentro.startsWith("<ins")) try { (window.adsbygoogle = window.adsbygoogle || []).push({}); } catch (e) {}
    });
  }
  window.APR_ANUNCIOS = { pintar, suscrito, token };
  // El panel se pinta antes de que cargue este archivo: rellena lo que ya esté en la página.
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => pintar());
  else pintar();
})();
