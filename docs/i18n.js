// Alerta PR: cambia la interfaz a inglés. Las noticias se quedan en su idioma original (vienen así de cada medio).
(function () {
  const L = (() => { try { return localStorage.getItem("apr_lang") || "es"; } catch (e) { return "es"; } })();
  window.APR_LANG = L;
  window.aprIdioma = l => { try { localStorage.setItem("apr_lang", l); } catch (e) {} location.reload(); };
  if (L !== "en") return;
  document.documentElement.lang = "en";

  const NIV = { "Normal": "Normal", "Atención": "Watch", "Elevado": "Elevated", "Alto": "High", "Crítico": "Critical",
    "Riesgo global": "Global risk", "RIESGO GLOBAL": "GLOBAL RISK", "Moderado": "Moderate", "Leve": "Low", "Muy alto": "Very high",
    "Máximo": "Maximum", "Mínimo": "Minimal", "Denso": "Dense", "Muy denso": "Very dense", "Graves": "Severe", "De cuidado": "Caution" };
  const D = Object.assign({}, NIV, {
    // intro
    "Encendiendo el radar…": "Powering up the radar…", "Escuchando satélites…": "Listening to satellites…",
    "Rastreando aviones y barcos…": "Tracking aircraft and ships…", "Leyendo sismos…": "Reading earthquakes…",
    "Midiendo temperaturas por pueblo…": "Measuring temperatures by town…", "Listo": "Ready", "Saltar": "Skip",
    "Panel de noticias": "News dashboard", "Ver el mapa": "Open the map", "Moderno, en 3D": "Modern, in 3D",
    "Nivel de alerta": "Alert level", "Introducción: radar sobre Puerto Rico": "Intro: radar over Puerto Rico",
    "Ir al inicio": "Go to start", "Cargando…": "Loading…",
    // panel
    "Panel": "Dashboard", "Más": "More", "Resumen": "Summary", "Noticias": "News", "Fuentes": "Sources", "Términos": "Terms",
    "Privacidad": "Privacy", "Fuentes y derechos de autor": "Sources and copyright", "Cerrar": "Close", "Ahora": "Now", "Ayer": "Yesterday",
    "Índice de riesgo": "Risk index", "¿Por qué?": "Why?", "Qué hacer": "What to do", "Plan base (siempre)": "Basic plan (always)",
    "Termómetro de riesgos": "Risk thermometer", "Por tema": "By topic", "Riesgo social": "Social risk", "Riesgo nacional": "National risk",
    "Riesgo mundial": "Global risk", "Avisos oficiales": "Official alerts", "Historial de alertas": "Alert history",
    "Alertas en las últimas 24 h": "Alerts in the last 24 h", "Sin novedades": "Nothing new", "Sin novedades.": "Nothing new.",
    "Nivel de amenaza en Puerto Rico": "Threat level in Puerto Rico", "Escala de amenaza": "Threat scale", "Escala al revés:": "Reverse scale:",
    "Servicios esenciales": "Essential services", "Seguridad en Puerto Rico": "Safety in Puerto Rico", "Seguridad PR": "Safety in PR",
    "Abastecimiento": "Supplies", "Salud": "Health", "Economía": "Economy", "Tecnología y ciber": "Tech and cyber",
    "Militar y espacio aéreo": "Military and airspace", "Militar y aéreo": "Military and air",
    "¿Tengo luz, agua y señal?": "Do I have power, water and signal?", "¿Hay peligro o una emergencia declarada?": "Is there danger or a declared emergency?",
    "¿Llegan comida y gasolina, salen los vuelos?": "Are food and fuel arriving, are flights leaving?",
    "¿Hay brotes o problemas en hospitales?": "Are there outbreaks or hospital problems?", "¿Hay problemas con bancos y precios?": "Are there problems with banks and prices?",
    "¿Funcionan apps, bancos en línea y GPS?": "Are apps, online banking and GPS working?", "¿Hay actividad militar que nos toque?": "Is there military activity that affects us?",
    "En Puerto Rico": "In Puerto Rico", "EE. UU. y el mundo": "U.S. and the world", "Caribe, EE. UU. y el mundo": "Caribbean, U.S. and the world",
    "Nada importante en Puerto Rico ahora.": "Nothing important in Puerto Rico right now.", "Nada importante fuera de Puerto Rico ahora.": "Nothing important outside Puerto Rico right now.",
    "Lo que mide": "What it measures", "Toca uno para ver su detalle.": "Tap one to see its details.", "Datos informativos": "Informational data",
    "Hay datos informativos para revisar.": "There is informational data to review.",
    "Nada con cobertura sostenida de varios noticieros.": "Nothing with sustained coverage from several news outlets.",
    "Poca cobertura": "Little coverage", "Varios medios": "Several outlets", "Muchos medios": "Many outlets", "Cobertura amplia": "Wide coverage",
    "Cobertura continua": "Continuous coverage", "Fuente oficial": "Official source",
    "Se calcula con estos medidores (toca uno para verlo):": "Calculated with these meters (tap one to see it):",
    "La vida diaria en Puerto Rico: agua, luz, salud, comida y seguridad": "Daily life in Puerto Rico: water, power, health, food and safety",
    "Red eléctrica": "Power grid", "Agua potable": "Drinking water", "Embalses de Puerto Rico": "Puerto Rico reservoirs", "Comunicaciones": "Communications",
    "Comunicaciones y telecom": "Communications and telecom", "Terrorismo": "Terrorism", "Salud y hospitales": "Health and hospitals",
    "Suministros y puertos de PR": "PR supplies and ports", "Guerra y tensiones mundiales": "War and global tensions", "Ataque o amenaza militar": "Military attack or threat",
    "Militar y naval en el Caribe": "Military and naval in the Caribbean", "Avisos en este dispositivo": "Alerts on this device",
    "6 am, 11 am y 9 pm, y solo lo urgente entre medio": "6 am, 11 am and 9 pm, and only urgent ones in between",
    "Activados en este dispositivo": "On for this device", "Desactivados": "Off", "Desactivar": "Turn off", "Activar avisos": "Turn on alerts",
    "Ahora no": "Not now", "Instalar": "Install", "Entendido": "Got it", "Instala Alerta PR": "Install Alerta PR",
    "¿Te avisamos si pasa algo importante?": "Want an alert if something important happens?",
    "Electricidad": "Electricity", "Energía": "Energy", "Energía Puerto Rico": "Puerto Rico energy", "Puertos": "Ports", "Puertos y suministros": "Ports and supplies",
    "Puertos que abastecen a PR": "Ports that supply PR", "Espacio aéreo": "Airspace", "Militar": "Military", "Vigilancia": "Watch",
    "Seguridad y servicios": "Safety and services", "Seguridad nacional": "National security", "Internet y aplicaciones": "Internet and apps",
    "Infraestructura y espacio": "Infrastructure and space", "Noticias de Puerto Rico": "Puerto Rico news", "Noticias de PR": "PR news",
    "Noticieros de Puerto Rico": "Puerto Rico news outlets", "Noticieros consultados": "News outlets checked", "Noticieros más al día": "Most up-to-date outlets",
    "Ranking de noticieros": "News outlet ranking", "Titulares": "Headlines", "Todas": "All", "Validadas": "Verified", "Prensa sin verificar": "Unverified press",
    "Resto del mundo": "Rest of the world", "Estados Unidos": "United States", "Puerto Rico": "Puerto Rico", "Atlántico": "Atlantic",
    "Clima y polvo del Sahara": "Weather and Saharan dust", "Ver el clima": "See the weather", "Mar y temblores": "Sea and earthquakes",
    "Olas para navegar": "Waves for boating", "Polvo del Sahara": "Saharan dust", "Sin polvo del Sahara sobre PR": "No Saharan dust over PR",
    "Pronóstico del polvo, cada 6 horas": "Dust forecast, every 6 hours", "Toca un pueblo": "Tap a town", "En cada pueblo": "In each town",
    "temperatura ahora (°F)": "temperature now (°F)", "promedio ahora": "average now", "mínima esta noche": "low tonight",
    "lluvia en las próximas 6 h": "rain in the next 6 h", "pueblos con lluvia en 24 h": "towns with rain in 24 h", "altura de las olas": "wave height",
    "Temblores cerca de PR (7 días)": "Earthquakes near PR (7 days)", "temblor (magnitud)": "earthquake (magnitude)",
    "Mapa de Puerto Rico y alrededores": "Map of Puerto Rico and surroundings", "Toca cualquier elemento para ver sus detalles.": "Tap anything to see its details.",
    "Mapa de noticias y riesgos": "News and risk map", "Mapa del clima del Caribe": "Caribbean weather map", "Mapa táctico": "Tactical map",
    "Aviones": "Aircraft", "Barcos": "Ships", "Satélites": "Satellites", "Zonas restringidas": "Restricted zones", "Aeropuertos": "Airports",
    "Alertas sobre PR": "Alerts about PR", "Moderna": "Modern", "Clásica": "Classic", "Versión del mapa": "Map version", "Volver al globo": "Back to globe",
    "Acercar": "Zoom in", "Alejar": "Zoom out", "Acercar a Puerto Rico": "Zoom to Puerto Rico", "Símbolos": "Legend", "Preocupantes": "Concerning",
    "Aviones militares cerca": "Military aircraft nearby", "Aviones, barcos y satélites": "Aircraft, ships and satellites",
    "Restricciones aéreas (FAA TFR)": "Flight restrictions (FAA TFR)", "Zonas aéreas restringidas": "Restricted airspace",
    "Vuelos de patrón irregular": "Irregular flight patterns", "Nueva": "New", "Nueva (últimas 48 h)": "New (last 48 h)", "Lleva más de 48 h": "Over 48 h old",
    "Cerrado": "Closed", "cerrado": "closed", "Demoras o incidente": "Delays or incident", "Sin reportes de cierre": "No closure reports",
    "Todas responden": "All responding", "Otros servicios": "Other services", "Extranjero": "Foreign", "No identificado o sin bandera": "Unidentified or flagless",
    "Dron militar": "Military drone", "No identificado": "Unidentified", "Militar de EE. UU.": "U.S. military", "Militar extranjero": "Foreign military",
    "Embalses de PR (USGS + AAA)": "PR reservoirs (USGS + AAA)", "Estimación DEFCON": "DEFCON estimate", "DEFCON estimado (OSINT)": "Estimated DEFCON (OSINT)",
    "Actualizado": "Updated", "Situación en desarrollo: se muestran más noticias, las más recientes primero.": "Developing situation: showing more stories, newest first.",
    "Bloqueados en el navegador. Actívalos en la configuración del sitio.": "Blocked in the browser. Turn them on in the site settings.",
    "Cada noticia pertenece a su medio y periodista; aquí solo se enlaza a la fuente original.": "Each story belongs to its outlet and reporter; we only link to the original source.",
    "Tener la mochila de emergencia lista junto a la puerta.": "Keep the emergency backpack ready by the door.",
    "Teléfonos cargados y una batería externa llena por persona.": "Phones charged and one full power bank per person.",
    "Agua: 1 galón por persona por día, para al menos 7 días.": "Water: 1 gallon per person per day, for at least 7 days.",
    "Comida que no necesite nevera para 7 días, y abridor manual.": "Food that needs no fridge for 7 days, and a manual can opener.",
    "Medicamentos para 30 días y copia de recetas.": "Medicines for 30 days and copies of prescriptions.",
    "Efectivo en billetes pequeños; tanque del carro sobre la mitad.": "Cash in small bills; car tank above half.",
    "Radio de baterías o de manivela (AM/FM) para noticias oficiales.": "Battery or hand-crank radio (AM/FM) for official news.",
    "Tener el protocolo familiar impreso y en una Nota sin conexión.": "Keep the family plan printed and in an offline note.",
    "Hay señales que merecen atención. Tengan el teléfono cargado y estén pendientes.": "Some signals deserve attention. Keep your phone charged and stay alert.",
    "Sin riesgos relevantes para Puerto Rico y EE. UU. en este momento.": "No relevant risks for Puerto Rico and the U.S. right now.",
    "Caribe": "Caribbean", "Otro país": "Other country", "EE. UU.": "U.S.", "y": "and",
  });
  const MES = { ene: "Jan", feb: "Feb", mar: "Mar", abr: "Apr", may: "May", jun: "Jun", jul: "Jul", ago: "Aug", sep: "Sep", sept: "Sep", oct: "Oct", nov: "Nov", dic: "Dec" };
  const DIA = { lunes: "Monday", martes: "Tuesday", "miércoles": "Wednesday", jueves: "Thursday", viernes: "Friday", "sábado": "Saturday", domingo: "Sunday" };
  const CAPA = { Aviones: "Aircraft", Barcos: "Ships", "Satélites": "Satellites", "Zonas restringidas": "Restricted zones", Aeropuertos: "Airports",
    Temblores: "Earthquakes", "Avionetas de siembra": "Cloud-seeding planes" };
  const P = [
    [/^hace (\d+) (min|h|d)$/, (m, n, u) => `${n} ${u} ago`],
    [/^(·\s*)?actualizado hace (\d+ (?:min|h|d))$/i, (m, a, t) => `${a || ""}updated ${t} ago`],
    [/^Actualizado hace (.+)$/, (m, t) => `Updated ${t} ago`],
    [/^Nivel (\d) · (.+)$/, (m, n, x) => `Level ${n} · ${NIV[x] || x}`],
    [/^Nivel (\d) de 5$/, (m, n) => `Level ${n} of 5`],
    [/^Nivel (\d)$/, (m, n) => `Level ${n}`],
    [/^(Aviones|Barcos|Satélites|Zonas restringidas|Aeropuertos|Temblores|Avionetas de siembra) (\d+)$/, (m, k, n) => `${CAPA[k]} ${n}`],
    [/^(.+) · (\d+) menci[oó]n(es)?$/, (m, l, n) => `${l} · ${n} mention${n == 1 ? "" : "s"}`],
    [/^Validación (\d+)%$/, (m, n) => `Validation ${n}%`],
    [/^Otras (\d+) noticias$/, (m, n) => `${n} more stories`],
    [/^·\s*(\d+) noticias revisadas \(48 h\)$/, (m, n) => `· ${n} stories reviewed (48 h)`],
    [/^(lunes|martes|miércoles|jueves|viernes|sábado|domingo), (\d+) (\w+)$/, (m, d, n, me) => `${DIA[d]}, ${MES[me] || me} ${n}`],
    [/^(\d+) (\w+), (\d{1,2}:\d{2}) ([ap])\. m\.$/, (m, n, me, h, ap) => `${MES[me] || me} ${n}, ${h} ${ap.toUpperCase()}M`],
  ];
  const orig = new WeakMap();
  function tr(t) {
    const s = t.trim(); if (!s) return null;
    if (D[s]) return t.replace(s, D[s]);
    for (const [rx, f] of P) { const m = s.match(rx); if (m) return t.replace(s, f(...m)); }
    return null;
  }
  const NO = "script,style,textarea,input,[data-noi18n],.lista li > a";
  // datos pequeños bajo cada noticia ("Caribe · hace 1 d"): se traduce pieza por pieza, nunca el titular
  const piezas = t => { const out = t.split(" · ").map(x => { const y = tr(x); return y == null ? x : y; }).join(" · "); return out === t ? null : out; };
  function nodo(n) {
    const p = n.parentElement; if (!p || p.closest(NO)) return;
    const base = orig.has(n) ? orig.get(n) : n.nodeValue;
    const x = p.closest(".det") ? (tr(base) ?? piezas(base)) : tr(base);
    if (x != null && x !== n.nodeValue) { orig.set(n, base); n.nodeValue = x; }
  }
  function attrs(el) {
    for (const a of ["aria-label", "title", "placeholder"]) { const v = el.getAttribute && el.getAttribute(a); if (v) { const x = tr(v); if (x) el.setAttribute(a, x); } }
  }
  function todo(raiz) {
    const w = document.createTreeWalker(raiz, NodeFilter.SHOW_TEXT); let n; while ((n = w.nextNode())) nodo(n);
    if (raiz.querySelectorAll) raiz.querySelectorAll("[aria-label],[title],[placeholder]").forEach(attrs);
  }
  let pend = false;
  const mo = new MutationObserver(ms => {
    if (pend) return; pend = true;
    requestAnimationFrame(() => { pend = false; mo.disconnect(); todo(document.body); mo.observe(document.body, { childList: true, subtree: true, characterData: true }); });
  });
  const ini = () => { todo(document.body); document.title = document.title.replace("Mapa", "Map").replace("Clima", "Weather"); mo.observe(document.body, { childList: true, subtree: true, characterData: true }); };
  if (document.body) ini(); else document.addEventListener("DOMContentLoaded", ini);
})();
