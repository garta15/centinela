// Alerta PR — sirve los datos en vivo (guardados en Cloudflare KV por el monitor cada 10 minutos).
// También manda alertapr.com y http:// a https://www.alertapr.com. Logos y mapas los sirve Cloudflare directo.
const CANON = "www.alertapr.com";
const TIPOS = { json: "application/json; charset=utf-8", xml: "application/rss+xml; charset=utf-8" };

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    const clave = url.pathname.replace(/^\/+/, "");
    const esDato = /^(estado\.json|pulso\.json|feed\.xml|archivo\/\d{4}-\d{2}-\d{2}\.json)$/.test(clave);
    // Las páginas siempre en https://www.alertapr.com (alertapr.com y http:// se cambian solos)
    const enDominio = url.hostname === "alertapr.com" || url.hostname === "www.alertapr.com";
    if (enDominio && !esDato && (url.hostname !== CANON || url.protocol !== "https:")) {
      url.hostname = CANON; url.protocol = "https:"; url.port = "";
      return Response.redirect(url.toString(), 301);
    }
    // Darse de baja del resumen semanal con un solo clic (y volver a suscribirse si fue un error)
    if (url.pathname === "/baja" || url.pathname === "/alta") {
      if (url.hostname !== CANON) { url.hostname = CANON; return Response.redirect(url.toString(), 302); }
      return suscripcion(url, req, env);
    }
    if (esDato) {
      const cuerpo = await env.DATOS.get(clave, { type: "stream", cacheTtl: 60 });
      if (!cuerpo) return new Response("Todavía no hay datos.", { status: 404 });
      return new Response(cuerpo, {
        headers: {
          "content-type": TIPOS[clave.split(".").pop()] || "application/octet-stream",
          "cache-control": "public, max-age=60",
          "access-control-allow-origin": "*",
        },
      });
    }
    const r = await env.ASSETS.fetch(req);
    if (url.hostname !== CANON) return r;
    const h = new Response(r.body, r);
    h.headers.set("strict-transport-security", "max-age=31536000; includeSubDomains");
    return h;
  },
};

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
