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

  // Vista de ejemplo: negocios inventados y una muestra del espacio de Google, para ver cómo se verían.
  function ejemplo(p, grande) {
    return `<div class="an-p an-ej${grande ? " grande" : ""}">
      ${p.imagen ? `<img src="${esc(p.imagen)}" alt="" loading="lazy">` : ""}
      <span><b>${esc(p.titulo)}</b><small>${esc(p.texto)}</small>${p.boton ? `<em class="an-bt">${esc(p.boton)}</em>` : ""}</span></div>`;
  }
  function googleEjemplo(grande) {
    return `<div class="an-g${grande ? " grande" : ""}"><span class="an-gi">i</span>
      <b>Aquí va un anuncio de Google</b><small>AdSense escoge el anuncio y el tamaño se ajusta a la pantalla</small></div>`;
  }
  function estilos() {
    if (document.getElementById("an-css")) return;
    const st = document.createElement("style"); st.id = "an-css";
    st.textContent = `.an-ej{cursor:default}.an-ej .an-bt{display:inline-block;margin-top:8px;font-style:normal;font-size:13px;font-weight:600;padding:6px 12px;border-radius:99px;background:#2B6CB0;color:#fff}
.an-ej.grande{flex-direction:column;align-items:stretch;text-align:left}.an-ej.grande img{width:100%;height:170px;object-fit:contain;background:rgba(255,255,255,.04);border-radius:12px}
.an-g{position:relative;display:flex;flex-direction:column;justify-content:center;min-height:90px;padding:14px;border:1px dashed rgba(140,163,191,.5);border-radius:12px;background:repeating-linear-gradient(135deg,rgba(255,255,255,.03) 0 10px,transparent 10px 20px);text-align:center}
.an-g.grande{min-height:250px}.an-g b{font-size:15px}.an-g small{opacity:.7;font-size:12.5px}
.an-gi{position:absolute;top:6px;right:8px;width:14px;height:14px;border:1px solid currentColor;border-radius:50%;font:600 10px/12px sans-serif;opacity:.6}`;
    document.head.appendChild(st);
  }

  async function pintar(raiz) {
    const huecos = [...(raiz || document).querySelectorAll(".anuncio:not([data-listo])")];
    if (!huecos.length) return;
    if (await suscrito()) { huecos.forEach(h => h.remove()); return; }
    const c = await conf();
    if (c.demo) {
      estilos();
      const ej = c.ejemplos || [];
      huecos.forEach((h, i) => {
        h.dataset.listo = "1";
        const grande = h.dataset.lugar === "globo";
        const dentro = i % 3 === 2 || !ej.length ? googleEjemplo(grande) : ejemplo(ej[(i + new Date().getDate()) % ej.length], grande);
        h.innerHTML = `<div class="an-cab"><span>Anuncio de ejemplo</span><a href="suscripcion.html">Quitar anuncios</a></div>${dentro}`;
      });
      return;
    }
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
