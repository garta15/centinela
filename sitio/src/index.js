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
