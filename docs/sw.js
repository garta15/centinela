// Alerta PR: permite instalar la página como app y abrirla aunque falle la señal.
// Siempre busca primero la versión nueva en la red; la copia guardada solo se usa sin conexión.
importScripts("/viaje-comun.js?v=6");
const CACHE = "alertapr-v10";
const BASE = ["/", "/index.html", "/beta.html", "/mapa.html", "/clima.html", "/radar.svg",
  "/favicon-v3.svg", "/icono-192.png", "/manifest.webmanifest", "/viaje.html", "/viaje-comun.js"];
self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(BASE)).catch(() => {}).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", e => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== "GET" || u.origin !== location.origin) return;
  // Librerías del mapa y letras: casi nunca cambian, sirve la guardada y actualiza en segundo plano
  if (u.pathname.startsWith("/vendor/") || u.pathname.startsWith("/fonts/")) {
    e.respondWith(caches.open(CACHE).then(async c => {
      const g = await c.match(r);
      const red = fetch(r).then(x => { if (x.ok) c.put(r, x.clone()); return x; }).catch(() => g);
      return g || red;
    }));
    return;
  }
  // Todo lo demás (páginas y datos en vivo): red primero, copia guardada si no hay conexión
  e.respondWith(fetch(r).then(x => {
    if (x.ok && (r.mode === "navigate" || /\.(json|svg|png|html)$/.test(u.pathname))) {
      const c2 = x.clone(); caches.open(CACHE).then(c => c.put(r, c2));
    }
    return x;
  }).catch(async () => (await caches.match(r, { ignoreSearch: r.mode === "navigate" }))
    || (r.mode === "navigate" ? caches.match("/") : Response.error())));
});

// Avisos importantes (Web Push). Solo llegan si la persona los activó.
// Modo viaje: si hay un viaje guardado en este teléfono y hoy (según su reloj) está entre la salida y el regreso,
// el aviso general se cambia por uno de la ruta. Las emergencias oficiales de PR siempre llegan tal cual.
async function avisoDe(d) {
  let titulo = d.titulo || "Alerta PR", body = d.cuerpo || "Hay una actualización importante.", tag = d.tag || "alertapr", url = d.url || "/";
  try {
    const v = await APRViaje.leer("viaje");
    if (v && APRViaje.terminado(v)) {
      // el viaje terminó (8 am del día de regreso): se borra solo y se avisa con el primer aviso después de esa hora
      await APRViaje.borrar("viaje"); await APRViaje.borrar("ultimo");
      if (!d.importante) {
        titulo = "Modo viaje terminado";
        body = `Bienvenido de vuelta. Desde ahora tus avisos vuelven a ser los de siempre. ${body}`.slice(0, 380);
        tag = "viaje-fin"; url = "/";
      }
    } else if (v && !d.importante && d.v) {
      const a = APRViaje.componer(v, d.v, d.pr, undefined, d);
      if (a) {
        titulo = a.titulo; body = a.cuerpo; tag = "viaje"; url = "/viaje#ultimo";
        await APRViaje.guardar("ultimo", { titulo, cuerpo: body, t: Date.now() });     // para enseñarlo arriba en /viaje
      }
    } else if (v && d.importante && APRViaje.donde(v)) titulo = "Puerto Rico · " + titulo;
  } catch (x) {}
  return self.registration.showNotification(titulo, {
    body, icon: "/icono-192.png", badge: "/icono-192.png",
    tag, renotify: true, requireInteraction: !!d.importante,
    data: { url }
  });
}
self.addEventListener("push", e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (x) { d = { cuerpo: e.data && e.data.text() }; }
  // cada aviso también revisa si hay una versión nueva de este archivo, para que los cambios lleguen sin tener que abrir la app
  e.waitUntil(Promise.all([avisoDe(d), self.registration.update().catch(() => {})]));
});
self.addEventListener("notificationclick", e => {
  e.notification.close();
  const url = new URL((e.notification.data && e.notification.data.url) || "/", self.location.origin).href;
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(cs => {
    for (const c of cs) if (c.url.startsWith(self.location.origin) && "focus" in c) { c.navigate(url).catch(() => {}); return c.focus(); }
    return self.clients.openWindow(url);
  }));
});
