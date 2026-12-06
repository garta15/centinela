// Alerta PR: permite instalar la página como app y abrirla aunque falle la señal.
// Siempre busca primero la versión nueva en la red; la copia guardada solo se usa sin conexión.
const CACHE = "alertapr-v2";
const BASE = ["/", "/index.html", "/beta.html", "/mapa.html", "/clima.html", "/radar.svg",
  "/favicon-v3.svg", "/icono-192.png", "/manifest.webmanifest"];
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
  // Librerías del mapa: casi nunca cambian, sirve la guardada y actualiza en segundo plano
  if (u.pathname.startsWith("/vendor/")) {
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
self.addEventListener("push", e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (x) { d = { cuerpo: e.data && e.data.text() }; }
  const titulo = d.titulo || "Alerta PR";
  e.waitUntil(self.registration.showNotification(titulo, {
    body: d.cuerpo || "Hay una actualización importante.",
    icon: "/icono-192.png", badge: "/icono-192.png",
    tag: d.tag || "alertapr", renotify: true, requireInteraction: !!d.importante,
    data: { url: d.url || "/" }
  }));
});
self.addEventListener("notificationclick", e => {
  e.notification.close();
  const url = new URL((e.notification.data && e.notification.data.url) || "/", self.location.origin).href;
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(cs => {
    for (const c of cs) if (c.url.startsWith(self.location.origin) && "focus" in c) { c.navigate(url).catch(() => {}); return c.focus(); }
    return self.clients.openWindow(url);
  }));
});
