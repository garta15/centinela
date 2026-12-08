// Alerta PR: avisos importantes en el navegador (solo si la persona los activa).
(function(){
  const ok = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  const CLAVE_NO = "apr_avisos_no", DIAS = 14;
  const b64 = s => { const p = "=".repeat((4 - s.length % 4) % 4), r = atob((s + p).replace(/-/g, "+").replace(/_/g, "/"));
    return Uint8Array.from([...r].map(c => c.charCodeAt(0))); };
  const post = (ruta, sub) => fetch(ruta, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(sub) });

  async function suscripcion(crear){
    const reg = await navigator.serviceWorker.ready;
    let sub = await reg.pushManager.getSubscription();
    if (!sub && crear) {
      const r = await fetch("/push/clave"); if (!r.ok) throw new Error("clave");
      const { clave } = await r.json();
      sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64(clave) });
    }
    return { reg, sub };
  }
  async function activar(){
    if (!ok) return "no";
    const perm = await Notification.requestPermission();
    if (perm !== "granted") { try { localStorage.setItem(CLAVE_NO, Date.now()); } catch (e) {} return perm; }
    const { reg, sub } = await suscripcion(true);
    const r = await post("/push/alta", sub.toJSON()); if (!r.ok) throw new Error("alta");
    try { localStorage.setItem("apr_avisos_ep", sub.endpoint); } catch (e) {}
    reg.showNotification("Avisos activados", { body: "Recibirás un resumen a las 6 am, 11 am y 9 pm, y solo lo urgente entre esas horas.", icon: "/icono-192.png", tag: "apr-ok" });
    pintarCtl(); return "granted";
  }
  async function desactivar(){
    const { sub } = await suscripcion(false);
    if (sub) { await post("/push/baja", { endpoint: sub.endpoint }).catch(() => {}); await sub.unsubscribe().catch(() => {}); }
    pintarCtl();
  }
  async function estado(){
    if (!ok) return "no";
    if (Notification.permission === "denied") return "bloqueado";
    if (Notification.permission !== "granted") return "apagado";
    const { sub } = await suscripcion(false); return sub ? "activo" : "apagado";
  }
  window.aprAvisos = { activar, desactivar, estado };

  // Mantener la suscripción al día si ya están activados
  if (ok && Notification.permission === "granted") addEventListener("load", async () => {
    // Solo se vuelve a guardar si el navegador cambió la suscripción (así no gastamos escrituras de KV cada día)
    try { const { sub } = await suscripcion(false); if (!sub || localStorage.getItem("apr_avisos_ep") === sub.endpoint) return;
      if ((await post("/push/alta", sub.toJSON())).ok) localStorage.setItem("apr_avisos_ep", sub.endpoint); } catch (e) {}
  });

  // Control dentro del panel (sección "Más"): <div id="avisosCtl"></div>
  async function pintarCtl(){
    const el = document.getElementById("avisosCtl"); if (!el) return;
    const s = await estado(); el.dataset.listo = s;
    const txt = { activo: ["Activados en este dispositivo", "Desactivar"], apagado: ["Desactivados", "Activar avisos"],
      bloqueado: ["Bloqueados en el navegador. Actívalos en la configuración del sitio.", ""],
      no: [/iphone|ipad/i.test(navigator.userAgent) ? "En iPhone, primero instala Alerta PR en tu pantalla de inicio." : "Este navegador no permite avisos.", ""] }[s];
    el.innerHTML = `<span>${txt[0]}</span>` + (txt[1] ? ` <button type="button" class="avbtn">${txt[1]}</button>` : "");
    const b = el.querySelector("button"); if (b) b.onclick = async () => { b.disabled = true;
      try { s === "activo" ? await desactivar() : await activar(); } catch (e) { el.querySelector("span").textContent = "No se pudo. Intenta de nuevo."; } pintarCtl(); };
  }
  new MutationObserver(() => { const el = document.getElementById("avisosCtl"); if (el && !el.dataset.listo) { el.dataset.listo = "…"; pintarCtl(); } })
    .observe(document.documentElement, { childList: true, subtree: true });

  // Invitación propia (el navegador solo pregunta cuando la persona toca "Activar avisos")
  if (!ok || Notification.permission !== "default") return;
  try { const t = +localStorage.getItem(CLAVE_NO); if (t && Date.now() - t < DIAS * 864e5) return; } catch (e) {}
  const css = document.createElement("style");
  css.textContent = `#apr-av{position:fixed;left:12px;right:12px;bottom:calc(12px + env(safe-area-inset-bottom));z-index:8001;box-sizing:border-box;
  max-width:420px;margin:0 auto;display:grid;grid-template-columns:44px 1fr;column-gap:12px;row-gap:10px;padding:14px;border-radius:16px;
  background:#0A1626;border:1px solid rgba(59,140,246,.5);box-shadow:0 12px 32px rgba(0,0,0,.6),0 0 24px rgba(59,140,246,.2);color:#E6EEF8;text-align:left;
  font:14px/1.35 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;transform:translateY(150%);transition:transform .45s cubic-bezier(.2,.8,.2,1)}
  #apr-av.ver{transform:none}#apr-av .ic{width:44px;height:44px;border-radius:11px;background:#12284a;display:grid;place-items:center}
  #apr-av .ic svg{width:24px;height:24px}#apr-av b{display:block;font-size:15px;margin:0 0 2px}#apr-av .tx span{display:block;color:#9FB2C8;font-size:13px}
  #apr-av .bt{grid-column:1/-1;display:flex;justify-content:flex-end;gap:8px}
  #apr-av .bt button{all:unset;box-sizing:border-box;font:600 14px/1 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;border-radius:10px;padding:11px 16px;cursor:pointer}
  #apr-av .bt .si{background:#3B8CF6;color:#fff}#apr-av .bt .no{color:#9FB2C8}#apr-av button:focus-visible{outline:2px solid #fff;outline-offset:2px}
  @media (prefers-reduced-motion:reduce){#apr-av{transition:none}}
  .avbtn{font:inherit;font-weight:600;background:#3B8CF6;color:#fff;border:0;border-radius:8px;padding:6px 12px;margin-left:6px;cursor:pointer}`;
  document.head.appendChild(css);
  const libre = () => { const i = document.getElementById("intro"); return !(i && !i.hidden) && !document.getElementById("apr-inst"); };
  let n = 0;
  const t = setInterval(() => { if (!libre()) { n = 0; return; } if (++n < 12) return; clearInterval(t); mostrar(); }, 1000);
  function mostrar(){
    if (Notification.permission !== "default") return;
    const a = document.createElement("div"); a.id = "apr-av"; a.setAttribute("role", "dialog"); a.setAttribute("aria-label", "Avisos de Alerta PR");
    a.innerHTML = `<div class="ic"><svg viewBox="0 0 24 24" fill="none" stroke="#3B8CF6" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/></svg></div>
      <div class="tx"><b>¿Te avisamos si pasa algo importante?</b><span>Un resumen a las 6 am, 11 am y 9 pm con el nivel de alerta. Fuera de esas horas, solo si una noticia domina todos los medios por 3 horas o hay una emergencia oficial.</span></div>
      <div class="bt"><button class="no">Ahora no</button><button class="si">Activar avisos</button></div>`;
    document.body.appendChild(a);
    requestAnimationFrame(() => requestAnimationFrame(() => a.classList.add("ver")));
    const cerrar = () => { a.classList.remove("ver"); setTimeout(() => a.remove(), 500); };
    a.querySelector(".no").onclick = () => { try { localStorage.setItem(CLAVE_NO, Date.now()); } catch (e) {} cerrar(); };
    a.querySelector(".si").onclick = async () => { cerrar(); try { await activar(); } catch (e) {} };
  }
})();
