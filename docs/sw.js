// Alerta PR: permite instalar la página como app y abrirla aunque falle la señal.
// Siempre busca primero la versión nueva en la red; la copia guardada solo se usa sin conexión.
const CACHE = "alertapr-v1";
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
