// Arma el resumen de la mañana para un suscriptor: lo que pasó ayer, los riesgos de ayer
// y un recordatorio del plan de seguridad familiar según el riesgo actual.

export const TEMAS = {
  electrica: "Electricidad", telecom: "Comunicaciones", ciber: "Ciberataques", caribe: "Militar en el Caribe",
  pr: "Seguridad en PR", emergencia: "Emergencias", espacio: "GPS y espacio", suministros: "Suministros y puertos",
  mundo: "Alertas de afuera sobre PR", eeuu: "Noticias de PR sobre EE. UU.", general: "Otras noticias de PR",
};
const NIVEL = ["Normal", "Atención", "Elevado", "Alto", "Crítico"];
const COLOR = ["#2FBF71", "#3B8CF6", "#E9A825", "#F07A2B", "#E5484D"];
const GRAVE = /hurac|tormenta tropical|terremoto|sismo de magnitud [5-9]|tsunami|terroris|atentado|ataque|bomba|explosi|amenaza|evacua|tirador|seguridad nacional|guerra|misil|estado de emergencia|apag[oó]n (general|total|masivo)|toda la isla|colaps|hurricane|earthquake|attack|terror|threat|missile|evacuat|state of emergency|blackout|islandwide|warship|buques? de guerra|despliegue militar/i;

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const limpio = s => String(s ?? "").replace(/[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\u{1F1E6}-\u{1F1FF}]️?/gu, "").trim();
const url = u => (/^https?:\/\//.test(u || "") ? u : "#");

export function temasDe(n) {
  const t = [...(n.areas || [])];
  if (n.tipo === "mundo") t.push("mundo");
  if (n.precision === "estado") t.push("eeuu");
  if (!t.length) t.push("general");
  return t;
}
export function gravedad(n) {
  const a = n.areas || [];
  if (GRAVE.test(n.titulo || "") || a.includes("emergencia")) return 2;
  return a.length || n.tipo === "mundo" ? 1 : 0;
}

export function fechaAyerPR(ahora = new Date()) {
  const pr = new Date(ahora.getTime() - 4 * 3600e3);          // PR = UTC-4 todo el año
  pr.setUTCDate(pr.getUTCDate() - 1);
  return pr.toISOString().slice(0, 10);
}
const fechaLarga = iso => new Date(iso + "T12:00:00Z").toLocaleDateString("es-PR", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });
const horaPR = iso => new Date(iso).toLocaleTimeString("es-PR", { hour: "numeric", minute: "2-digit", timeZone: "America/Puerto_Rico" });

/** Elige el plan que corresponde al riesgo actual (el primero con motivo, o el plan base). */
function planActual(riesgo) {
  if (!riesgo || !riesgo.planes || !riesgo.planes.length) return null;
  const conMotivo = riesgo.planes.filter(p => (p.motivos || []).length);
  return { etiqueta: riesgo.etiqueta, indice: riesgo.indice, planes: (conMotivo.length ? conMotivo : riesgo.planes).slice(0, 2) };
}

export function armarResumen({ archivo, estado, suscriptor, sitio }) {
  const temas = new Set(suscriptor.temas || []);
  const noticias = (archivo?.noticias || []).filter(n => temasDe(n).some(t => temas.has(t)))
    .sort((a, b) => gravedad(b) - gravedad(a) || (b.eco_medios || 0) - (a.eco_medios || 0) || new Date(b.hora_utc) - new Date(a.hora_utc))
    .slice(0, 14);
  const riesgos = (archivo?.senales || []).filter(s => s.nivel >= 1).sort((a, b) => b.nivel - a.nivel).slice(0, 6);
  const nmax = archivo?.nivel_max ?? 0;
  const plan = planActual(estado?.riesgo_familiar || archivo?.riesgo);
  const nivelHoy = estado?.nivel ?? 0;
  const fecha = archivo?.fecha || fechaAyerPR();
  const asunto = `Resumen de ayer ${fechaLarga(fecha).split(",")[0]}: nivel máximo ${NIVEL[nmax]}${noticias.some(n => gravedad(n) === 2) ? " · hay noticias graves" : ""}`;
  const t = suscriptor.token;
  const enlaceCuenta = `${sitio}/cuenta.html?t=${encodeURIComponent(t)}`;
  const baja = `${sitio}/cuenta.html?t=${encodeURIComponent(t)}&baja=1`;

  const fila = n => {
    const g = gravedad(n), c = g === 2 ? "#E5484D" : g === 1 ? "#E9A825" : "#8A97A8";
    const val = n.validacion ? `validación ${n.validacion}` : "";
    return `<tr><td style="padding:10px 0;border-top:1px solid #22324a">
      <div style="font-size:12px;color:${c};font-weight:600">${["Calma", "De cuidado", "Grave"][g]}${val ? ` · <span style="color:#8FA6BF;font-weight:400">${esc(val)}</span>` : ""}</div>
      <a href="${esc(url(n.url))}" style="color:#E8EEF6;font-size:15px;line-height:1.4;text-decoration:none">${esc(limpio(n.titulo))}</a>
      <div style="font-size:12px;color:#8FA6BF;margin-top:2px">${esc(n.medio_c || n.medio || "")} · ${horaPR(n.hora_utc)}${(n.eco_medios || 0) >= 2 ? ` · la publicaron ${n.eco_medios} medios` : ""}</div></td></tr>`;
  };
  const html = `<!doctype html><html lang="es"><body style="margin:0;background:#0A1626;font-family:Arial,Helvetica,sans-serif;color:#E8EEF6">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#0A1626"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="100%" style="max-width:600px" cellpadding="0" cellspacing="0">
<tr><td style="font-size:13px;color:#8FA6BF">OSINT Puerto Rico · resumen de la mañana</td></tr>
<tr><td style="font-size:24px;font-weight:bold;padding:4px 0 2px">${esc(fechaLarga(fecha))}</td></tr>
<tr><td style="padding:14px 16px;background:#10223A;border-radius:12px;border-left:4px solid ${COLOR[nmax]}">
  <div style="font-size:13px;color:#8FA6BF">Nivel máximo de amenaza ayer</div>
  <div style="font-size:22px;font-weight:bold;color:${COLOR[nmax]}">${NIVEL[nmax]} (nivel ${nmax} de 4)</div>
  <div style="font-size:13px;color:#C9D6E6;margin-top:4px">Ahora mismo: ${NIVEL[nivelHoy]}.</div></td></tr>
${riesgos.length ? `<tr><td style="padding:20px 0 4px;font-size:17px;font-weight:bold">Riesgos de ayer</td></tr>
<tr><td><table role="presentation" width="100%" cellpadding="0" cellspacing="0">${riesgos.map(s => `<tr><td style="padding:8px 0;border-top:1px solid #22324a">
  <span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${COLOR[s.nivel]};margin-right:6px"></span>
  <span style="font-size:14px">${esc(limpio(s.titulo))}</span><div style="font-size:12px;color:#8FA6BF">${esc(s.fuente || "")}</div></td></tr>`).join("")}</table></td></tr>`
  : `<tr><td style="padding:20px 0 4px;font-size:14px;color:#C9D6E6">Ayer no hubo avisos oficiales de riesgo para Puerto Rico.</td></tr>`}
<tr><td style="padding:20px 0 4px;font-size:17px;font-weight:bold">Noticias de tus temas</td></tr>
<tr><td><table role="presentation" width="100%" cellpadding="0" cellspacing="0">${noticias.length ? noticias.map(fila).join("") : `<tr><td style="font-size:14px;color:#C9D6E6;padding:8px 0">No hubo noticias de los temas que escogiste.</td></tr>`}</table></td></tr>
${plan ? `<tr><td style="padding:22px 0 4px;font-size:17px;font-weight:bold">Tu plan de seguridad familiar hoy</td></tr>
<tr><td style="padding:12px 16px;background:#10223A;border-radius:12px">
  <div style="font-size:13px;color:#8FA6BF;margin-bottom:6px">Riesgo actual: <b style="color:#E8EEF6">${esc(plan.etiqueta)}</b> (${plan.indice} de 100)</div>
  ${plan.planes.map(p => `<div style="font-size:15px;font-weight:bold;margin:8px 0 4px">${esc(limpio(p.titulo))}</div>
  <ol style="margin:0;padding-left:20px;font-size:14px;line-height:1.5;color:#C9D6E6">${(p.pasos || []).slice(0, 5).map(x => `<li>${esc(limpio(x))}</li>`).join("")}</ol>`).join("")}
  <div style="font-size:12px;color:#8FA6BF;margin-top:8px">Repasa con tu familia dónde se encuentran y cómo se comunican si fallan los celulares.</div></td></tr>` : ""}
<tr><td style="padding:22px 0"><a href="${sitio}" style="background:#3B8CF6;color:#fff;text-decoration:none;padding:12px 18px;border-radius:99px;font-size:14px;display:inline-block">Abrir el panel</a></td></tr>
<tr><td style="font-size:12px;color:#8FA6BF;line-height:1.6;border-top:1px solid #22324a;padding-top:12px">
  Recibes este correo porque te suscribiste a OSINT Puerto Rico. Las noticias vienen de los noticieros de PR y fuentes abiertas; los enlaces llevan a la fuente original.<br>
  <a href="${enlaceCuenta}" style="color:#BFD8FF">Cambiar mis temas</a> · <a href="${baja}" style="color:#BFD8FF">Dejar de recibir este resumen</a><br>
  ${esc(suscriptor.direccion || "")}</td></tr>
</table></td></tr></table></body></html>`;
  const texto = [`OSINT Puerto Rico — ${fechaLarga(fecha)}`, `Nivel máximo ayer: ${NIVEL[nmax]}. Ahora: ${NIVEL[nivelHoy]}.`, "",
    "Riesgos de ayer:", ...(riesgos.length ? riesgos.map(s => `- ${limpio(s.titulo)}`) : ["- Ninguno oficial."]), "",
    "Noticias de tus temas:", ...(noticias.length ? noticias.map(n => `- ${limpio(n.titulo)} (${n.medio_c || n.medio}) ${n.url}`) : ["- Ninguna."]), "",
    ...(plan ? [`Plan de seguridad familiar (riesgo ${plan.etiqueta}):`, ...plan.planes.flatMap(p => [limpio(p.titulo), ...(p.pasos || []).slice(0, 5).map(x => `  · ${limpio(x)}`)])] : []),
    "", `Cambiar temas: ${enlaceCuenta}`, `Darse de baja: ${baja}`, suscriptor.direccion || ""].join("\n");
  return { asunto, html, texto, noticias: noticias.length };
}
