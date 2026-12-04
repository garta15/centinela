// Alerta PR — sirve los datos en vivo (guardados en Cloudflare KV por el monitor cada 10 minutos).
// Todo lo demás (HTML, logo, mapas) lo sirve Cloudflare directo desde los archivos del sitio.
const TIPOS = { json: "application/json; charset=utf-8", xml: "application/rss+xml; charset=utf-8" };

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (url.hostname === "www.alertapr.com") {
      url.hostname = "alertapr.com";
      return Response.redirect(url.toString(), 301);
    }
    const clave = url.pathname.replace(/^\/+/, "");
    if (/^(estado\.json|pulso\.json|feed\.xml|archivo\/\d{4}-\d{2}-\d{2}\.json)$/.test(clave)) {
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
    return env.ASSETS.fetch(req);
  },
};
