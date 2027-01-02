// Alerta PR — sirve los datos en vivo (guardados en Cloudflare KV por el monitor cada 10 minutos).
// También manda alertapr.com y http:// a https://www.alertapr.com. Logos y mapas los sirve Cloudflare directo.
const CANON = "www.alertapr.com";
const GITHUB = "https://raw.githubusercontent.com/garta15/centinela/main/docs/";
// Cabeceras de seguridad para todas las respuestas
const CSP = "default-src 'self'; script-src 'self' 'unsafe-inline' https://static.cloudflareinsights.com; style-src 'self' 'unsafe-inline'; " +
  "font-src 'self' data:; img-src 'self' data: blob: https:; connect-src 'self' https://cloudflareinsights.com https://epqs.nationalmap.gov; worker-src 'self' blob:; " +
  "manifest-src 'self'; frame-src 'none'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'; upgrade-insecure-requests";
const SEGURIDAD = {
  "strict-transport-security": "max-age=31536000; includeSubDomains",
  "content-security-policy": CSP,
  "x-content-type-options": "nosniff",
  "x-frame-options": "DENY",
  "referrer-policy": "strict-origin-when-cross-origin",
  "permissions-policy": "camera=(), microphone=(), geolocation=(self), payment=(), usb=(), interest-cohort=()",
  "cross-origin-opener-policy": "same-origin",
};
const SECURITY_TXT = `Contact: mailto:issues@alertapr.com
Expires: 2027-12-31T23:59:59Z
Preferred-Languages: es, en
Canonical: https://www.alertapr.com/.well-known/security.txt
Policy: https://www.alertapr.com/terminos
`;
function conSeguridad(r) {
  const h = new Response(r.body, r);
  for (const [k, v] of Object.entries(SEGURIDAD)) h.headers.set(k, v);
  return h;
}
const TIPOS = { json: "application/json; charset=utf-8", xml: "application/rss+xml; charset=utf-8" };

export default {
  async fetch(req, env, ctx) {
    return conSeguridad(await atender(req, env, ctx));
  },
};

async function atender(req, env, ctx) {
  {
    const url = new URL(req.url);
    const clave = url.pathname.replace(/^\/+/, "");
    const esDato = /^(estado\.json|estado-panel\.json|pulso\.json|feed\.xml|archivo\/\d{4}-\d{2}-\d{2}\.json)$/.test(clave);
    // Las páginas siempre en https://www.alertapr.com (alertapr.com y http:// se cambian solos)
    const enDominio = url.hostname === "alertapr.com" || url.hostname === "www.alertapr.com";
    if (enDominio && !esDato && (url.hostname !== CANON || url.protocol !== "https:")) {
      url.hostname = CANON; url.protocol = "https:"; url.port = "";
      return Response.redirect(url.toString(), 301);
    }
    if (url.pathname === "/.well-known/security.txt" || url.pathname === "/security.txt")
      return new Response(SECURITY_TXT, { headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "public, max-age=86400" } });
    // Avisos en el navegador (Web Push): clave pública, alta y baja de suscripciones
    if (url.pathname.startsWith("/push/")) return push(url, req, env);
    // Darse de baja del resumen semanal con un solo clic (y volver a suscribirse si fue un error)
    if (url.pathname === "/baja" || url.pathname === "/alta") {
      if (url.hostname !== CANON) { url.hostname = CANON; return Response.redirect(url.toString(), 302); }
      return suscripcion(url, req, env);
    }
    if (esDato) {
      // Caché de 60 s en el borde: así cada visita no gasta una lectura de KV
      const cache = caches.default, llave = new Request(url.origin + "/" + clave);
      const guardada = await cache.match(llave);
      if (guardada) return guardada;
      // Los datos los guarda el motor en GitHub cada 10 minutos: se leen de ahí (no gastan escrituras de KV).
      let cuerpo = null;
      try {
        const r = await fetch(GITHUB + clave, { cf: { cacheTtl: 60, cacheEverything: true } });
        if (r.ok) cuerpo = r.body;
      } catch (e) {}
      if (!cuerpo) cuerpo = await env.DATOS.get(clave, { type: "stream", cacheTtl: 60 });   // respaldo: última copia en KV
      if (!cuerpo) return new Response("Todavía no hay datos.", { status: 404 });
      const resp = new Response(cuerpo, {
        headers: {
          "content-type": TIPOS[clave.split(".").pop()] || "application/octet-stream",
          "cache-control": "public, max-age=60",
          "access-control-allow-origin": "*",
        },
      });
      ctx.waitUntil(cache.put(llave, resp.clone()));
      return resp;
    }
    // Portada: el resumen en texto de "Puerto Rico ahora" (para buscadores y sin JavaScript) se pone al día en cada visita
    if (url.pathname === "/" || url.pathname === "/index.html") {
      const r = await env.ASSETS.fetch(req);
      if (r.status !== 200 || !(r.headers.get("content-type") || "").includes("text/html")) return r;
      let pre = "";
      try {
        const cache = caches.default, llave = new Request(url.origin + "/__pre.html");
        let g = await cache.match(llave);
        if (!g) {
          const x = await fetch(GITHUB + "pre.html", { cf: { cacheTtl: 60, cacheEverything: true } });
          if (x.ok) { g = new Response(await x.text(), { headers: { "cache-control": "public, max-age=60" } }); ctx.waitUntil(cache.put(llave, g.clone())); }
        }
        if (g) pre = await g.text();
      } catch (e) {}
      if (!pre.startsWith('<section id="pre"')) return r;
      const cuerpo = (await r.text()).replace(/<section id="pre"[\s\S]*?<\/section>/, () => pre);
      const h = new Headers(r.headers); h.delete("etag"); h.delete("content-length");
      return new Response(cuerpo, { status: 200, headers: h });
    }
    return env.ASSETS.fetch(req);
  }
}

async function suscripcion(url, req, env) {
  const t = (url.searchParams.get("t") || "").replace(/[^A-Za-z0-9_-]/g, "").slice(0, 64);
  const hash = t.length >= 20 ? await env.DATOS.get("sus:tok:" + t) : null;
  const alta = url.pathname === "/alta";
  if (!hash) return pagina("Enlace no válido", "Este enlace no es válido o ya no existe. Si quieres dejar de recibir el resumen, escribe a issues@alertapr.com.", "", 404);
  if (alta) await env.DATOS.delete("sus:baja:" + hash);
  else await env.DATOS.put("sus:baja:" + hash, new Date().toISOString());
  if (req.method === "POST") return new Response("ok");            // botón "Cancelar suscripción" de Gmail/Apple Mail
  return alta
    ? pagina("Listo, vuelves a estar suscrito", "Recibirás el resumen de Alerta PR cada viernes a las 5:16 pm.", "")
    : pagina("Listo, te diste de baja", "Ya no recibirás el resumen semanal de Alerta PR.",
             `<a class="b2" href="/alta?t=${t}">Fue un error, volver a suscribirme</a>`);
}

function pagina(titulo, texto, extra, status = 200) {
  const h = `<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>${titulo} · Alerta PR</title><link rel="icon" href="/favicon-v3.svg">
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:radial-gradient(circle at 50% 30%,#0d1f38,#050B14 70%);
color:#E6EEF8;font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;padding:24px;box-sizing:border-box}
.c{max-width:440px;text-align:center}img{width:72px;height:72px;filter:drop-shadow(0 0 18px rgba(59,140,246,.55))}
h1{font-size:26px;margin:20px 0 8px}p{color:#9FB2C8;margin:0 0 26px}
a.b{display:inline-block;background:#3B8CF6;color:#fff;font-weight:700;text-decoration:none;padding:14px 28px;border-radius:12px}
a.b2{display:block;margin-top:18px;color:#9FB2C8;font-size:14px}a:focus-visible{outline:2px solid #fff;outline-offset:3px}</style></head>
<body><main class="c"><img src="/radar.svg" alt=""><h1>${titulo}</h1><p>${texto}</p>
<a class="b" href="/">Abrir Alerta PR</a>${extra}</main></body></html>`;
  return new Response(h, { status, headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" } });
}

// ---------------------------------------------------------------- avisos en el navegador
const PUSH_HOSTS = /(^|\.)(fcm\.googleapis\.com|push\.services\.mozilla\.com|push\.apple\.com|notify\.windows\.com|push\.api\.chrome\.google\.com)$/;
async function sha(t) {
  const b = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(t));
  return [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, "0")).join("").slice(0, 40);
}
function js(o, status = 200) {
  return new Response(JSON.stringify(o), { status, headers: { "content-type": "application/json", "cache-control": "no-store" } });
}
async function push(url, req, env) {
  if (url.pathname === "/push/clave") {
    const k = await env.DATOS.get("push:vapid_pub");
    return k ? new Response(JSON.stringify({ clave: k }), { headers: { "content-type": "application/json", "cache-control": "public, max-age=3600" } })
             : js({ error: "Los avisos se activan en unos minutos." }, 503);
  }
  if (req.method !== "POST") return js({ error: "Método no permitido" }, 405);
  const origen = req.headers.get("origin") || "";
  if (origen && !/^https:\/\/(www\.)?alertapr\.com$/.test(origen)) return js({ error: "Origen no permitido" }, 403);
  let b;
  try { b = await req.json(); } catch (e) { return js({ error: "JSON no válido" }, 400); }
  const ep = String(b.endpoint || "");
  let host = "";
  try { const u = new URL(ep); if (u.protocol === "https:") host = u.hostname; } catch (e) {}
  if (!host || !PUSH_HOSTS.test(host) || ep.length > 700) return js({ error: "Suscripción no válida" }, 400);
  const clave = "push:sus:" + await sha(ep);
  if (url.pathname === "/push/baja") { await env.DATOS.delete(clave); return js({ ok: true }); }
  if (url.pathname === "/push/alta") {
    const p = String(b.keys?.p256dh || ""), a = String(b.keys?.auth || "");
    if (!/^[A-Za-z0-9_-]{60,120}$/.test(p) || !/^[A-Za-z0-9_-]{16,40}$/.test(a)) return js({ error: "Claves no válidas" }, 400);
    await env.DATOS.put(clave, "1", { metadata: { e: ep, p, a, t: Date.now() } });
    return js({ ok: true });
  }
  return js({ error: "No encontrado" }, 404);
}
