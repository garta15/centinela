// Alerta PR: ofrece instalar la página como app (Android/Chrome) y explica cómo en iPhone.
(function(){
  if ("serviceWorker" in navigator) addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
  const instalada = matchMedia("(display-mode: standalone)").matches || navigator.standalone;
  if (instalada) return;
  const CLAVE = "apr_instalar_no", DIAS = 14;
  try { const t = +localStorage.getItem(CLAVE); if (t && Date.now() - t < DIAS * 864e5) return; } catch (e) {}
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent) && !/crios|fxios/i.test(navigator.userAgent);
  let aviso = null, evento = null;

  const css = document.createElement("style");
  css.textContent = `#apr-inst{position:fixed;left:12px;right:12px;bottom:calc(12px + env(safe-area-inset-bottom));z-index:8000;
  box-sizing:border-box;max-width:420px;margin:0 auto;display:grid;grid-template-columns:44px 1fr;column-gap:12px;row-gap:10px;
  padding:14px;border-radius:16px;background:#0A1626;border:1px solid rgba(59,140,246,.5);
  box-shadow:0 12px 32px rgba(0,0,0,.6),0 0 24px rgba(59,140,246,.2);color:#E6EEF8;text-align:left;
  font:14px/1.35 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;transform:translateY(150%);transition:transform .45s cubic-bezier(.2,.8,.2,1)}
  #apr-inst.ver{transform:none}
  #apr-inst img{width:44px;height:44px;border-radius:11px;margin:0}
  #apr-inst .tx{min-width:0}#apr-inst .tx b{display:block;font-size:15px;margin:0 0 2px}#apr-inst .tx span{display:block;color:#9FB2C8;font-size:13px}
  #apr-inst .bt{grid-column:1/-1;display:flex;justify-content:flex-end;gap:8px}
  #apr-inst .bt button{all:unset;box-sizing:border-box;font:600 14px/1 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
  border-radius:10px;padding:11px 16px;cursor:pointer;width:auto;flex:none}
  #apr-inst .bt .si{background:#3B8CF6;color:#fff}#apr-inst .bt .no{color:#9FB2C8}
  #apr-inst .bt button:focus-visible{outline:2px solid #fff;outline-offset:2px}
  @media (prefers-reduced-motion:reduce){#apr-inst{transition:none}}`;
  document.head.appendChild(css);

  function introVisible(){ const i = document.getElementById("intro"); return i && !i.hidden; }
  function mostrar(texto, conBoton){
    if (aviso) return;
    aviso = document.createElement("div"); aviso.id = "apr-inst"; aviso.setAttribute("role", "dialog");
    aviso.setAttribute("aria-label", "Instalar Alerta PR");
    aviso.innerHTML = `<img src="/icono-192.png" alt=""><div class="tx"><b>Instala Alerta PR</b><span>${texto}</span></div><div class="bt">` +
      `<button class="no">${conBoton ? "Ahora no" : "Entendido"}</button>` + (conBoton ? `<button class="si">Instalar</button>` : "") + `</div>`;
    document.body.appendChild(aviso);
    requestAnimationFrame(() => requestAnimationFrame(() => aviso.classList.add("ver")));
    aviso.querySelector(".no").onclick = () => { try { localStorage.setItem(CLAVE, Date.now()); } catch (e) {} cerrar(); };
    const si = aviso.querySelector(".si");
    if (si) si.onclick = async () => { cerrar(); if (!evento) return; evento.prompt();
      const r = await evento.userChoice.catch(() => ({})); evento = null;
      if (r.outcome !== "accepted") try { localStorage.setItem(CLAVE, Date.now()); } catch (e) {} };
  }
  function cerrar(){ if (!aviso) return; aviso.classList.remove("ver"); const a = aviso; setTimeout(() => a.remove(), 500); }
  // Espera a que termine el intro y a que la persona lleve unos segundos en la página
  function cuandoListo(fn){ let n = 0; const t = setInterval(() => { if (!introVisible() && ++n >= 4) { clearInterval(t); fn(); } }, 1000); }

  addEventListener("beforeinstallprompt", e => { e.preventDefault(); evento = e;
    cuandoListo(() => evento && mostrar("Ábrela como app, a pantalla completa, desde tu pantalla de inicio.", true)); });
  addEventListener("appinstalled", () => { evento = null; cerrar(); });
  if (ios) cuandoListo(() => mostrar("En Safari toca Compartir y luego “Añadir a pantalla de inicio”.", false));
})();
