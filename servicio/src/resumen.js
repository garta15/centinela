// Arma el resumen de la mañana para un suscriptor: lo que pasó ayer, los riesgos de ayer
// y un recordatorio del plan de seguridad familiar según el riesgo actual.

export const TEMAS = {
  electrica: "Electricidad", telecom: "Comunicaciones", ciber: "Ciberataques", caribe: "Militar en el Caribe",
  pr: "Seguridad en PR", emergencia: "Emergencias", espacio: "GPS y espacio", suministros: "Suministros y puertos",
  mundo: "Alertas de afuera sobre PR", eeuu: "Noticias de PR sobre EE. UU.", general: "Otras noticias de PR",
};
const NIVEL = ["Normal", "Atención", "Elevado", "Alto", "Crítico", "Catástrofe global"];
const COLOR = ["#2FBF71", "#3B8CF6", "#E9A825", "#F07A2B", "#E5484D", "#F2F2F2"];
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


/* Posibles riesgos de hoy: se deducen de TODAS las noticias de ayer (no solo los temas escogidos)
   y de los avisos. Cada regla busca palabras en el título y el resumen; la probabilidad sube si
   la noticia es grave, si la publicaron varios medios, si está bien validada y si es de la noche. */
const REGLAS = [
  { id: "lluvia", nombre: "Lluvias, inundaciones o marejadas", area: "emergencia",
    re: /hurac|tormenta|onda tropical|vaguada|lluvia|aguacero|inundac|crecida|desbordamiento|marejada|oleaje|advertencia de|vigilancia de|deslizamiento|derrumbe/i,
    hacer: "Revisa el pronóstico del Servicio Nacional de Meteorología antes de salir y evita cruzar calles o quebradas inundadas." },
  { id: "luz", nombre: "Interrupciones de luz", area: "electrica",
    re: /apag[oó]n|sin (luz|servicio el[eé]ctrico)|interrupci[oó]n.*(luz|el[eé]ctric)|relevos? de carga|LUMA|Genera PR|aver[ií]a|planta generatriz|AEE/i,
    hacer: "Carga teléfonos y baterías desde temprano, ten linternas a mano y protege equipos con regletas." },
  { id: "agua", nombre: "Cortes de agua", area: null,
    re: /\bAAA\b|Acueductos|sin agua|servicio de agua|racionamiento|sequ[ií]a|embalse|tuber[ií]a rota/i,
    hacer: "Llena algunos envases con agua potable por si acaso y revisa los avisos de la AAA para tu sector." },
  { id: "red", nombre: "Fallas de celular o internet", area: "telecom",
    re: /(sin|falla|interrupci[oó]n|ca[ií]da|aver[ií]a)[^.]{0,30}(internet|celular|se[nñ]al|telecomunicaci|fibra|red|911)|(internet|celular|telecomunicaci)[^.]{0,30}(fall|interrump|ca[ií]d)/i,
    hacer: "Acuerda con tu familia un punto de encuentro y guarda números importantes en papel." },
  { id: "ciber", nombre: "Fraudes y ataques en línea", area: "ciber",
    re: /ciberataque|hacke|ransomware|fraude|estafa|phishing|robo de (datos|identidad)|filtraci[oó]n|datos personales/i,
    hacer: "No abras enlaces de mensajes inesperados, aunque parezcan del banco o del gobierno; entra tú directo a la página." },
  { id: "sismo", nombre: "Temblores", area: "emergencia",
    re: /sismo|terremoto|temblor|tsunami|magnitud/i,
    hacer: "Recuerda: agáchate, cúbrete y agárrate. Si estás en la costa y sientes un temblor fuerte, sube a terreno alto." },
  { id: "seguridad", nombre: "Incidentes de seguridad", area: "pr",
    re: /tirote|asesinat|disparo|baleado|asalto|robo|carjacking|escalamiento|narcotr|amenaza de bomba|tirador|arresto/i,
    hacer: "Evita las zonas donde ocurrieron los incidentes, sobre todo de noche, y avisa a tu familia de tu ruta." },
  { id: "vias", nombre: "Carreteras cerradas o tránsito lento", area: null,
    re: /cierre de (la )?(carretera|v[ií]a|carril|puente)|PR-\d+|expreso|autopista|tap[oó]n|choque|accidente|desv[ií]o/i,
    hacer: "Sal con tiempo y revisa el tránsito antes de salir." },
  { id: "militar", nombre: "Actividad militar en el Caribe", area: "caribe",
    re: /militar|Venezuela|buque|portaaviones|marines|Guardia Nacional|Roosevelt Roads|despliegue|ejercicios? militar|misil|Fuerza A[eé]rea|Comando Sur/i,
    hacer: "Sigue solo fuentes oficiales; puede haber restricciones de vuelo y más tráfico aéreo cerca de las bases." },
  { id: "salud", nombre: "Brotes de enfermedades", area: null,
    re: /dengue|brote|epidemia|influenza|COVID|virus|contagio|Departamento de Salud/i,
    hacer: "Usa repelente, elimina agua estancada y consulta a tu médico si tienes fiebre." },
  { id: "suministros", nombre: "Escasez o problemas en puertos", area: "suministros",
    re: /\bpuertos?\b(?! ?Rico)|muelle|naviera|barco de carga|contenedor|gasolina|combustible|di[eé]sel|escasez|huelga|camioneros|supermercado|desabasto/i,
    hacer: "No hace falta hacer compras de pánico; mantén tu reserva básica de comida, agua y medicinas para unos días." },
  { id: "calor", nombre: "Calor extremo o polvo del Sahara", area: null,
    re: /calor|temperatura|polvo del Sahara|calima|calidad del aire/i,
    hacer: "Toma agua, evita el sol del mediodía y, si tienes asma, ten tus medicamentos a mano." },
];

const FUTURO = /afectar[aá]n?|ma[nñ]ana|programad|a partir de|este (lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo)|pr[oó]xim[oa]s? (horas|d[ií]as)|se espera|pron[oó]stico|advertencia|vigilancia/i;
const FUERA = /Los [AÁ]ngeles|California|Florida|Texas|Nueva York|New York|Chicago|Washington|Georgia|Carolina del|Ohio|Arizona|Nevada|Colorado|Hawai|Alaska|Espa[nñ]a|M[eé]xico|Europa|Asia|Jap[oó]n|China|Rusia|Ucrania|Israel|Gaza|Ir[aá]n/;
export function posiblesHoy(archivo) {
  const ns = archivo?.noticias || [];
  const senales = archivo?.senales || [];
  const res = [];
  for (const r of REGLAS) {
    // Solo lo que pasa en PR (se excluyen noticias de estados o países) y que menciona el riesgo
    const hit = ns.filter(n => !["estado", "pais"].includes(n.precision) && !FUERA.test(n.titulo || "") && r.re.test(`${n.titulo || ""} ${n.resumen || ""}`));
    const avisos = senales.filter(s => r.re.test(s.titulo || "") || (r.area && s.seccion === r.area));
    if (!hit.length && !avisos.length) continue;
    let p = 0;
    for (const n of hit) {
      const h = new Date(n.hora_utc).getUTCHours() - 4;                       // hora de PR
      p += 1 + (r.area && (n.areas || []).includes(r.area) ? 1 : 0) + gravedad(n) * 1.5 + Math.min(3, (n.eco_medios || 1) - 1) * 0.7
        + (n.validacion === "alta" ? 1 : n.validacion === "media" ? 0.5 : 0) + ((h + 24) % 24 >= 17 ? 0.5 : 0)
        + (FUTURO.test(`${n.titulo || ""} ${n.resumen || ""}`) ? 2.5 : 0);   // habla de lo que viene
    }
    p += avisos.reduce((a, s) => a + s.nivel * 2, 0);
    const lugares = [...new Set(hit.filter(n => n.precision === "pueblo" && n.lugar).map(n => n.lugar))].slice(0, 4);
    const ejemplo = [...hit].sort((a, b) => gravedad(b) - gravedad(a) || (b.eco_medios || 0) - (a.eco_medios || 0))[0];
    res.push({ id: r.id, nombre: r.nombre, hacer: r.hacer, puntos: p, n: hit.length, avisos: avisos.length, lugares, ejemplo });
  }
  return res.sort((a, b) => b.puntos - a.puntos).slice(0, 5).filter(x => x.puntos >= 2)
    .map(x => ({ ...x, prob: x.puntos >= 9 ? "Probable" : x.puntos >= 4.5 ? "Posible" : "Vigilar" }));
}

export function armarResumen({ archivo, estado, suscriptor, sitio }) {
  const temas = new Set(suscriptor.temas || []);
  const noticias = (archivo?.noticias || []).filter(n => temasDe(n).some(t => temas.has(t)))
    .sort((a, b) => gravedad(b) - gravedad(a) || (b.eco_medios || 0) - (a.eco_medios || 0) || new Date(b.hora_utc) - new Date(a.hora_utc))
    .slice(0, 14);
  const riesgos = (archivo?.senales || []).filter(s => s.nivel >= 1).sort((a, b) => b.nivel - a.nivel).slice(0, 6);
  const hoy = posiblesHoy(archivo);
  const nmax = archivo?.nivel_max ?? 0;
  const plan = planActual(estado?.riesgo_familiar || archivo?.riesgo);
  const nivelHoy = estado?.nivel ?? 0;
  const fecha = archivo?.fecha || fechaAyerPR();
  const asunto = `Resumen de ayer ${fechaLarga(fecha).split(",")[0]}: nivel máximo ${NIVEL[nmax]}${hoy[0] && hoy[0].prob !== "Vigilar" ? ` · hoy: ${hoy[0].nombre.toLowerCase()}` : noticias.some(n => gravedad(n) === 2) ? " · hay noticias graves" : ""}`;
  const t = suscriptor.token;
  const enlaceCuenta = `${sitio}/cuenta.html?t=${encodeURIComponent(t)}`;
  const baja = `${sitio}/cuenta.html?t=${encodeURIComponent(t)}&baja=1`;

  const fila = n => {
    const g = gravedad(n), c = g === 2 ? "#E5484D" : g === 1 ? "#E9A825" : "#8A97A8";
    const val = n.validacion ? `validación ${n.validacion}` : "";
    return `<tr><td style="padding:10px 0;border-top:1px solid #22324a">
      <div style="font-size:12px;color:${c};font-weight:600">${["Calma", "De cuidado", "Grave"][g]}${val ? ` · <span style="color:#8FA6BF;font-weight:400">${esc(val)}</span>` : ""}</div>
      <a href="${esc(url(n.url))}" style="color:#E8EEF6;font-size:15px;line-height:1.4;text-decoration:none">${esc(limpio(n.titulo))}</a>
      <div style="font-size:12px;color:#8FA6BF;margin-top:2px">Fuente: ${esc(n.medio_c || n.medio || "")}${n.autor ? ` · Por ${esc(n.autor)}` : ""} · ${horaPR(n.hora_utc)}${(n.eco_medios || 0) >= 2 ? ` · la publicaron ${n.eco_medios} medios` : ""}</div></td></tr>`;
  };
  const html = `<!doctype html><html lang="es"><body style="margin:0;background:#0A1626;font-family:Arial,Helvetica,sans-serif;color:#E8EEF6">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#0A1626"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="100%" style="max-width:600px" cellpadding="0" cellspacing="0">
<tr><td style="font-size:13px;color:#8FA6BF">OSINT Puerto Rico · resumen de la mañana</td></tr>
<tr><td style="font-size:24px;font-weight:bold;padding:4px 0 2px">${esc(fechaLarga(fecha))}</td></tr>
<tr><td style="padding:14px 16px;background:#10223A;border-radius:12px;border-left:4px solid ${COLOR[nmax]}">
  <div style="font-size:13px;color:#8FA6BF">Nivel máximo de amenaza ayer</div>
  <div style="font-size:22px;font-weight:bold;color:${COLOR[nmax]}">${NIVEL[nmax]} (nivel ${nmax} de 5)</div>
  <div style="font-size:13px;color:#C9D6E6;margin-top:4px">Ahora mismo: ${NIVEL[nivelHoy]}.</div></td></tr>
${riesgos.length ? `<tr><td style="padding:20px 0 4px;font-size:17px;font-weight:bold">Riesgos de ayer</td></tr>
<tr><td><table role="presentation" width="100%" cellpadding="0" cellspacing="0">${riesgos.map(s => `<tr><td style="padding:8px 0;border-top:1px solid #22324a">
  <span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${COLOR[s.nivel]};margin-right:6px"></span>
  <span style="font-size:14px">${esc(limpio(s.titulo))}</span><div style="font-size:12px;color:#8FA6BF">${esc(s.fuente || "")}</div></td></tr>`).join("")}</table></td></tr>`
  : `<tr><td style="padding:20px 0 4px;font-size:14px;color:#C9D6E6">Ayer no hubo avisos oficiales de riesgo para Puerto Rico.</td></tr>`}
${hoy.length ? `<tr><td style="padding:22px 0 2px;font-size:17px;font-weight:bold">Posibles riesgos de hoy</td></tr>
<tr><td style="font-size:12px;color:#8FA6BF;padding-bottom:6px">Calculado con las noticias y avisos de ayer. Es una estimación, no un pronóstico oficial.</td></tr>
<tr><td><table role="presentation" width="100%" cellpadding="0" cellspacing="0">${hoy.map(x => { const c = x.prob === "Probable" ? "#F07A2B" : x.prob === "Posible" ? "#E9A825" : "#3B8CF6"; return `<tr><td style="padding:10px 12px;background:#10223A;border-radius:10px;border-left:3px solid ${c}">
  <div style="font-size:12px;font-weight:600;color:${c}">${x.prob}</div>
  <div style="font-size:15px;font-weight:bold;margin:2px 0">${esc(x.nombre)}${x.lugares.length ? `<span style="font-weight:400;color:#C9D6E6"> · ${esc(x.lugares.join(", "))}</span>` : ""}</div>
  <div style="font-size:12px;color:#8FA6BF">${[x.n ? `${x.n} noticia${x.n === 1 ? "" : "s"}` : "", x.avisos ? `${x.avisos} aviso${x.avisos === 1 ? "" : "s"}` : ""].filter(Boolean).join(" y ")} ayer${x.ejemplo ? ` · por ejemplo: <a href="${esc(url(x.ejemplo.url))}" style="color:#BFD8FF">${esc(limpio(x.ejemplo.titulo))}</a>` : ""}</div>
  <div style="font-size:14px;color:#E8EEF6;margin-top:6px">${esc(x.hacer)}</div></td></tr><tr><td style="height:8px"></td></tr>`; }).join("")}</table></td></tr>`
  : `<tr><td style="padding:22px 0 4px;font-size:14px;color:#C9D6E6"><b>Posibles riesgos de hoy:</b> las noticias de ayer no apuntan a riesgos nuevos para hoy.</td></tr>`}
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
  Recibes este correo porque te suscribiste a OSINT Puerto Rico. Cada noticia pertenece a su medio y periodista; aquí solo va el título y el enlace a la fuente original.<br>
  <a href="${enlaceCuenta}" style="color:#BFD8FF">Cambiar mis temas</a> · <a href="${baja}" style="color:#BFD8FF">Dejar de recibir este resumen</a><br>
  ${esc(suscriptor.direccion || "")}</td></tr>
</table></td></tr></table></body></html>`;
  const texto = [`OSINT Puerto Rico — ${fechaLarga(fecha)}`, `Nivel máximo ayer: ${NIVEL[nmax]}. Ahora: ${NIVEL[nivelHoy]}.`, "",
    "Riesgos de ayer:", ...(riesgos.length ? riesgos.map(s => `- ${limpio(s.titulo)}`) : ["- Ninguno oficial."]), "",
    "Posibles riesgos de hoy:", ...(hoy.length ? hoy.map(x => `- ${x.prob}: ${x.nombre}${x.lugares.length ? " (" + x.lugares.join(", ") + ")" : ""}. ${x.hacer}`) : ["- Nada nuevo."]), "",
    "Noticias de tus temas:", ...(noticias.length ? noticias.map(n => `- ${limpio(n.titulo)} (${n.medio_c || n.medio}) ${n.url}`) : ["- Ninguna."]), "",
    ...(plan ? [`Plan de seguridad familiar (riesgo ${plan.etiqueta}):`, ...plan.planes.flatMap(p => [limpio(p.titulo), ...(p.pasos || []).slice(0, 5).map(x => `  · ${limpio(x)}`)])] : []),
    "", `Cambiar temas: ${enlaceCuenta}`, `Darse de baja: ${baja}`, suscriptor.direccion || ""].join("\n");
  return { asunto, html, texto, noticias: noticias.length };
}
