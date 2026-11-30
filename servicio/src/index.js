// Servicio de OSINT Puerto Rico (Cloudflare Worker, plan gratis):
// suscripción anual con Stripe, cuenta sin anuncios, temas del resumen y envío diario por Resend.
import { armarResumen, fechaAyerPR, TEMAS } from "./resumen.js";

const json = (data, status = 200, env, req) => new Response(JSON.stringify(data), {
  status, headers: { "content-type": "application/json; charset=utf-8", ...cors(env, req) },
});
function cors(env, req) {
  const o = req?.headers.get("origin") || "";
  const ok = [env.SITIO, "https://garta15.github.io", "http://localhost:8765"].includes(o);
  return ok ? { "access-control-allow-origin": o, "access-control-allow-methods": "GET,POST,OPTIONS",
                "access-control-allow-headers": "content-type", vary: "origin" } : {};
}
const emailOk = e => typeof e === "string" && e.length <= 200 && /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(e);
const nuevoToken = () => [...crypto.getRandomValues(new Uint8Array(24))].map(b => b.toString(16).padStart(2, "0")).join("");

async function stripe(env, ruta, datos, metodo = "POST") {
  const r = await fetch("https://api.stripe.com/v1/" + ruta, {
    method: metodo, headers: { authorization: `Bearer ${env.STRIPE_SECRET}`, "content-type": "application/x-www-form-urlencoded" },
    body: metodo === "GET" ? undefined : new URLSearchParams(datos),
  });
  const j = await r.json();
  if (!r.ok) throw new Error(j.error?.message || "Stripe falló");
  return j;
}
async function firmaStripeValida(env, cuerpo, cabecera) {
  const partes = Object.fromEntries((cabecera || "").split(",").map(x => x.split("=")));
  if (!partes.t || !partes.v1 || Math.abs(Date.now() / 1000 - +partes.t) > 600) return false;
  const k = await crypto.subtle.importKey("raw", new TextEncoder().encode(env.STRIPE_WEBHOOK_SECRET), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const f = await crypto.subtle.sign("HMAC", k, new TextEncoder().encode(`${partes.t}.${cuerpo}`));
  const hex = [...new Uint8Array(f)].map(b => b.toString(16).padStart(2, "0")).join("");
  return hex.length === partes.v1.length && hex.split("").every((c, i) => c === partes.v1[i]);
}
async function enviar(env, para, asunto, html, texto, baja) {
  const r = await fetch("https://api.resend.com/emails", {
    method: "POST", headers: { authorization: `Bearer ${env.RESEND_API_KEY}`, "content-type": "application/json" },
    body: JSON.stringify({ from: env.REMITENTE, to: [para], subject: asunto, html, text: texto,
      ...(baja ? { headers: { "List-Unsubscribe": `<${baja}>` } } : {}) }),
  });
  if (!r.ok) throw new Error("Resend: " + (await r.text()).slice(0, 200));
}
async function guardarSuscriptor(env, email, campos) {
  const ya = await env.DB.prepare("SELECT token FROM suscriptores WHERE email=?").bind(email).first();
  const token = ya?.token || nuevoToken();
  await env.DB.prepare(`INSERT INTO suscriptores (email, token, estado, stripe_customer, stripe_sub, vence, actualizado)
      VALUES (?1, ?2, ?3, ?4, ?5, ?6, datetime('now'))
      ON CONFLICT(email) DO UPDATE SET estado=?3, stripe_customer=COALESCE(?4, stripe_customer), stripe_sub=COALESCE(?5, stripe_sub),
      vence=COALESCE(?6, vence), actualizado=datetime('now')`)
    .bind(email, token, campos.estado, campos.customer || null, campos.sub || null, campos.vence || null).run();
  return token;
}
const activo = s => s && s.estado === "activo" && (!s.vence || new Date(s.vence) > new Date(Date.now() - 3 * 86400e3));

export default {
  async fetch(req, env) {
    const u = new URL(req.url), p = u.pathname;
    if (req.method === "OPTIONS") return new Response(null, { headers: cors(env, req) });
    try {
      if (p === "/api/salud") return json({ ok: true, temas: TEMAS }, 200, env, req);

      // 1) Empezar a pagar: crea la sesión de Stripe Checkout (suscripción anual)
      if (p === "/api/checkout" && req.method === "POST") {
        const { email } = await req.json();
        if (!emailOk(email)) return json({ error: "Escribe un email válido." }, 400, env, req);
        const s = await stripe(env, "checkout/sessions", {
          mode: "subscription", "line_items[0][price]": env.STRIPE_PRICE_ID, "line_items[0][quantity]": "1",
          customer_email: email.toLowerCase(), allow_promotion_codes: "true", locale: "es",
          success_url: `${env.SITIO}/cuenta.html?s={CHECKOUT_SESSION_ID}`, cancel_url: `${env.SITIO}/suscripcion.html?cancelado=1`,
        });
        return json({ url: s.url }, 200, env, req);
      }
      // 2) Al volver de Stripe: confirma el pago y entrega la llave de la cuenta
      if (p === "/api/confirmar") {
        const id = u.searchParams.get("s") || "";
        if (!/^cs_[A-Za-z0-9_]+$/.test(id)) return json({ error: "Sesión inválida." }, 400, env, req);
        const s = await stripe(env, `checkout/sessions/${id}?expand[]=subscription`, null, "GET");
        if (s.status !== "complete") return json({ error: "El pago no se completó." }, 402, env, req);
        const email = (s.customer_details?.email || s.customer_email || "").toLowerCase();
        const sub = s.subscription || {};
        const token = await guardarSuscriptor(env, email, { estado: "activo", customer: s.customer, sub: sub.id,
          vence: sub.current_period_end ? new Date(sub.current_period_end * 1000).toISOString() : null });
        return json({ token, email }, 200, env, req);
      }
      // 3) Avisos de Stripe (renovación, cancelación, pago fallido)
      if (p === "/api/stripe" && req.method === "POST") {
        const cuerpo = await req.text();
        if (!(await firmaStripeValida(env, cuerpo, req.headers.get("stripe-signature")))) return new Response("firma inválida", { status: 400 });
        const ev = JSON.parse(cuerpo), o = ev.data.object;
        if (ev.type === "checkout.session.completed" && o.mode === "subscription") {
          await guardarSuscriptor(env, (o.customer_details?.email || o.customer_email || "").toLowerCase(), { estado: "activo", customer: o.customer, sub: o.subscription });
        } else if (ev.type.startsWith("customer.subscription.")) {
          const est = ev.type === "customer.subscription.deleted" ? "cancelado" : (o.status === "active" || o.status === "trialing") ? "activo" : o.status === "past_due" ? "pago_fallido" : "cancelado";
          await env.DB.prepare("UPDATE suscriptores SET estado=?, vence=?, actualizado=datetime('now') WHERE stripe_sub=? OR stripe_customer=?")
            .bind(est, o.current_period_end ? new Date(o.current_period_end * 1000).toISOString() : null, o.id, o.customer).run();
        }
        return new Response("ok");
      }
      // 4) Entrar desde otro teléfono: envía un enlace a su email
      if (p === "/api/entrar" && req.method === "POST") {
        const { email } = await req.json();
        if (emailOk(email)) {
          const s = await env.DB.prepare("SELECT * FROM suscriptores WHERE email=?").bind(email.toLowerCase()).first();
          if (s && (!s.ultimo_enlace || Date.now() - new Date(s.ultimo_enlace + "Z") > 120e3)) {
            const l = `${env.SITIO}/cuenta.html?t=${s.token}`;
            await enviar(env, s.email, "Tu enlace para entrar a OSINT Puerto Rico",
              `<p>Toca este enlace para entrar a tu cuenta en este teléfono:</p><p><a href="${l}">${l}</a></p><p>Si no lo pediste, ignora este correo.</p>`,
              `Entra a tu cuenta: ${l}`);
            await env.DB.prepare("UPDATE suscriptores SET ultimo_enlace=datetime('now') WHERE email=?").bind(s.email).run();
          }
        }
        return json({ ok: true, mensaje: "Si ese email tiene una suscripción, te llegó un enlace para entrar." }, 200, env, req);
      }
      // 5) Cuenta: estado (para quitar anuncios), temas y preferencias
      const tok = u.searchParams.get("t") || (req.method === "POST" ? (await req.clone().json().catch(() => ({}))).t : null);
      const s = tok && /^[a-f0-9]{48}$/.test(tok) ? await env.DB.prepare("SELECT * FROM suscriptores WHERE token=?").bind(tok).first() : null;
      if (p === "/api/cuenta") {
        if (!s) return json({ error: "No encontramos esa cuenta." }, 404, env, req);
        return json({ email: s.email, estado: s.estado, activo: activo(s), vence: s.vence, temas: JSON.parse(s.temas), resumen: !!s.resumen, todos: TEMAS }, 200, env, req);
      }
      if (p === "/api/preferencias" && req.method === "POST") {
        if (!s) return json({ error: "No encontramos esa cuenta." }, 404, env, req);
        const b = await req.json();
        const temas = (Array.isArray(b.temas) ? b.temas : []).filter(x => x in TEMAS);
        await env.DB.prepare("UPDATE suscriptores SET temas=?, resumen=?, actualizado=datetime('now') WHERE token=?")
          .bind(JSON.stringify(temas), b.resumen === false ? 0 : 1, tok).run();
        return json({ ok: true }, 200, env, req);
      }
      if (p === "/api/baja") {
        if (s) await env.DB.prepare("UPDATE suscriptores SET resumen=0 WHERE token=?").bind(tok).run();
        return json({ ok: true }, 200, env, req);
      }
      if (p === "/api/portal" && req.method === "POST") {
        if (!s?.stripe_customer) return json({ error: "No encontramos esa cuenta." }, 404, env, req);
        const ps = await stripe(env, "billing_portal/sessions", { customer: s.stripe_customer, return_url: `${env.SITIO}/cuenta.html` });
        return json({ url: ps.url }, 200, env, req);
      }
      if (p === "/api/prueba-resumen" && req.method === "POST") {   // el suscriptor puede pedirse una muestra
        if (!activo(s)) return json({ error: "Necesitas una suscripción activa." }, 403, env, req);
        if (s.ultimo_envio && Date.now() - new Date(s.ultimo_envio + "Z") < 600e3) return json({ error: "Espera unos minutos antes de pedir otra muestra." }, 429, env, req);
        const n = await enviarResumen(env, s);
        return json({ ok: true, noticias: n }, 200, env, req);
      }
      return json({ error: "No existe." }, 404, env, req);
    } catch (e) {
      console.error(e);
      return json({ error: "Algo falló. Intenta otra vez en unos minutos." }, 500, env, req);
    }
  },

  // Cada mañana a las 6:30 a.m. (hora de PR)
  async scheduled(_ev, env, ctx) {
    ctx.waitUntil(enviarTodos(env));
  },
};

async function datosDelDia(env) {
  const ayer = fechaAyerPR();
  const [archivo, estado] = await Promise.all([
    fetch(`${env.DATOS}/archivo/${ayer}.json`, { cf: { cacheTtl: 300 } }).then(r => (r.ok ? r.json() : { fecha: ayer, noticias: [], senales: [] })),
    fetch(`${env.DATOS}/estado.json`).then(r => (r.ok ? r.json() : null)),
  ]);
  return { archivo, estado };
}
async function enviarResumen(env, s, datos) {
  datos = datos || (await datosDelDia(env));
  const r = armarResumen({ ...datos, suscriptor: { ...s, temas: JSON.parse(s.temas), direccion: env.DIRECCION_POSTAL }, sitio: env.SITIO });
  await enviar(env, s.email, r.asunto, r.html, r.texto, `${env.SITIO}/cuenta.html?t=${s.token}&baja=1`);
  await env.DB.prepare("UPDATE suscriptores SET ultimo_envio=datetime('now') WHERE email=?").bind(s.email).run();
  return r.noticias;
}
async function enviarTodos(env) {
  const datos = await datosDelDia(env);
  const { results } = await env.DB.prepare("SELECT * FROM suscriptores WHERE estado='activo' AND resumen=1").all();
  let ok = 0, fallos = 0;
  for (const s of results) {
    if (!activo(s)) continue;
    try { await enviarResumen(env, s, datos); ok++; } catch (e) { fallos++; console.error(s.email, e.message); }
    await new Promise(r => setTimeout(r, 120));   // Resend gratis: hasta ~10 por segundo
  }
  console.log(`resumen diario: ${ok} enviados, ${fallos} fallos`);
}
