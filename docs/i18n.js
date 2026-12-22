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
    "Panel de noticias": "News dashboard", "Ver el mapa": "Open the map", "Moderno, en 3D": "Modern, in 3D", "Modo viaje": "Travel mode", "Crucero o avión": "Cruise or flight",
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
    // ---- Sección del clima (mapa en modo clima) ----
    "Temperatura": "Temperature", "Lluvia": "Rain", "Polvo del Sahara": "Saharan dust", "Olas": "Waves", "Temblores": "Earthquakes", "Zonas de tsunami": "Tsunami zones",
    "Mapa": "Map", "Clima": "Weather", "Mapa 3D en vivo de Puerto Rico y el mundo": "Live 3D map of Puerto Rico and the world",
    "Globo con noticias y elementos de seguridad alrededor de Puerto Rico": "Globe with news and safety items around Puerto Rico",
    "Lluvia en las próximas 24 h": "Rain in the next 24 h", "No se esperan lluvias en las próximas 24 h.": "No rain expected in the next 24 h.",
    "Calidad del aire": "Air quality", "Buena": "Good", "Moderada": "Moderate", "Sensibles": "Sensitive groups", "Dañina": "Unhealthy",
    "Muy dañina": "Very unhealthy", "Peligrosa": "Hazardous", "La calidad del aire es por polvo del Sahara": "Air quality is affected by Saharan dust",
    "Llega polvo del Sahara": "Saharan dust arrives", "y dura": "and lasts", "Sin dato de polvo ahora.": "No dust data right now.", "Sin pronóstico de polvo.": "No dust forecast.",
    "Polvo del Sahara en San Juan, próximos 5 días": "Saharan dust in San Juan, next 5 days", "Próximos 5 días (cada 6 h)": "Next 5 days (every 6 h)",
    "Pronóstico del polvo del Sahara para 5 días": "5-day Saharan dust forecast", "Pronóstico del polvo del Sahara, cada 6 horas": "Saharan dust forecast, every 6 hours",
    "Estimado del modelo Copernicus CAMS vía Open-Meteo. Mueve la barra de abajo para ver cómo avanza la nube.": "Estimate from the Copernicus CAMS model via Open-Meteo. Move the bar below to see how the cloud moves.",
    "µg/m³ máximo en 5 días": "µg/m³ peak in 5 days", "µg/m³ ahora": "µg/m³ now", "moderado": "moderate", "mínimo": "minimal", "alto": "high", "muy alto": "very high", "bajo": "low",
    "Temperatura y lluvia: Servicio Nacional de Meteorología. Aire y polvo: Open-Meteo (Copernicus CAMS). Los pronósticos del polvo son estimados de modelo.": "Temperature and rain: National Weather Service. Air and dust: Open-Meteo (Copernicus CAMS). Dust forecasts are model estimates.",
    "ahora": "now", "Ahora": "Now", "máxima": "high", "máximo mañana": "high tomorrow", "máximo próximas 24 h": "high next 24 h", "mínima esta noche": "low tonight",
    "pronóstico ahora": "forecast now", "Medido": "Measured", "En el mar": "At sea", "En tierra": "On land", "Altura de las olas": "Wave height", "Periodo": "Period",
    "Vienen del": "Coming from", "Agua": "Water", "Viento": "Wind", "Ver la boya": "See the buoy", "Fuentes:": "Sources:", "boletín": "bulletin",
    "Mar tranquilo para la mayoría de las embarcaciones": "Calm seas for most boats", "Mar moderado: precaución en embarcaciones pequeñas": "Moderate seas: small craft use caution",
    "Mar picado: no recomendado para embarcaciones pequeñas": "Choppy seas: not recommended for small craft", "Mar peligroso: no salgas en embarcaciones pequeñas": "Dangerous seas: do not go out in small craft",
    "Pronóstico de olas del Servicio Nacional de Meteorología; boyas de CariCOOS y NOAA. Antes de salir revisa siempre el": "Wave forecast from the National Weather Service; CariCOOS and NOAA buoys. Before heading out always check the",
    "pronóstico marino oficial": "official marine forecast", "y los avisos de la Guardia Costera.": "and Coast Guard notices.",
    "Costa norte": "North coast", "Costa sur": "South coast", "Costa este": "East coast", "Costa oeste": "West coast", "Costa sureste": "Southeast coast", "Costa noreste": "Northeast coast",
    "Costa noroeste": "Northwest coast", "Costa suroeste": "Southwest coast", "Guayama y Yabucoa": "Guayama and Yabucoa", "Culebra y Saint Thomas": "Culebra and Saint Thomas",
    "Dónde": "Where", "Profundidad": "Depth", "Cuándo": "When", "Magnitud": "Magnitude", "Distancia a PR": "Distance to PR", "Lo sintieron": "Felt by",
    "El USGS lo marcó; revisa el estado del tsunami": "USGS flagged it; check the tsunami status",
    "Los temblores de menos de 3 rara vez se sienten. Los menos profundos y más cercanos se sienten más fuerte.": "Earthquakes under 3 are rarely felt. Shallower and closer ones are felt more strongly.",
    "Ver en el USGS": "See on USGS", "Estado del tsunami": "Tsunami status", "Boletines oficiales": "Official bulletins",
    "Centros de Alerta de Tsunamis de NOAA (NTWC y PTWC)": "NOAA Tsunami Warning Centers (NTWC and PTWC)", "Red Sísmica de PR": "PR Seismic Network",
    "Ningún centro oficial tiene un aviso, advertencia ni vigilancia de tsunami para Puerto Rico ni el Caribe.": "No official center has a tsunami warning, advisory or watch for Puerto Rico or the Caribbean.",
    "Hay un boletín oficial que afecta a Puerto Rico o al Caribe. Sigue las instrucciones de NMEAD y de tu municipio.": "There is an official bulletin affecting Puerto Rico or the Caribbean. Follow instructions from NMEAD and your municipality.",
    "Ningún noticiero de PR ha publicado sobre tsunamis en las últimas 24 horas.": "No PR news outlet has published about tsunamis in the last 24 hours.",
    "No hay boletines de tsunami en las últimas 48 horas.": "No tsunami bulletins in the last 48 hours.", "Noticias de Puerto Rico": "Puerto Rico news",
    "menciona a Puerto Rico o el Caribe": "mentions Puerto Rico or the Caribbean", "no menciona a Puerto Rico ni el Caribe": "does not mention Puerto Rico or the Caribbean",
    "Ver zonas de tsunami y rutas de escape": "See tsunami zones and escape routes", "ALERTA": "ALERT",
    "En Safari toca Compartir y luego “Añadir a pantalla de inicio”.": "In Safari tap Share, then “Add to Home Screen”.", "Instalar Alerta PR": "Install Alerta PR",
    "Norte": "North", "Sur": "South", "Este": "East", "Oeste": "West", "Noreste": "Northeast", "Noroeste": "Northwest", "Sureste": "Southeast", "Suroeste": "Southwest",
    "Clima en Puerto Rico ahora": "Weather in Puerto Rico now", "Despejado": "Clear", "Parcialmente nublado": "Partly cloudy", "Nublado": "Cloudy", "Tormentas": "Storms",
    "promedio de los 78 pueblos": "average of the 78 towns", "Advertencia del tiempo vigente": "Weather warning in effect", "Se actualiza cada hora": "Updated every hour",
    "Emitidas por el Servicio Nacional de Meteorología (NWS San Juan). Mantente pendiente a los medios oficiales: NWS San Juan, NMEAD y tu municipio.": "Issued by the National Weather Service (NWS San Juan). Stay tuned to official sources: NWS San Juan, NMEAD and your municipality.",
    "sin dato": "no data", "leve": "low", "denso": "dense", "muy denso": "very dense",
    "dom": "Sun", "lun": "Mon", "mar": "Tue", "mié": "Wed", "jue": "Thu", "vie": "Fri", "sáb": "Sat",
  });
  const MES = { ene: "Jan", feb: "Feb", mar: "Mar", abr: "Apr", may: "May", jun: "Jun", jul: "Jul", ago: "Aug", sep: "Sep", sept: "Sep", oct: "Oct", nov: "Nov", dic: "Dec" };
  const DIA = { lunes: "Monday", martes: "Tuesday", "miércoles": "Wednesday", jueves: "Thursday", viernes: "Friday", "sábado": "Saturday", domingo: "Sunday" };
  const CAPA = { Aviones: "Aircraft", Barcos: "Ships", "Satélites": "Satellites", "Zonas restringidas": "Restricted zones", Aeropuertos: "Airports",
    Temblores: "Earthquakes", "Avionetas de siembra": "Cloud-seeding planes" };
  const P = [
    [/^Mínima esta noche (.+)$/, (m, x) => `Low tonight ${x}`],
    [/^Lluvia en (\d+) pueblos \(24 h\)$/, (m, n) => `Rain in ${n} towns (24 h)`],
    [/^(\d+) advertencias del tiempo vigentes$/, (m, n) => `${n} weather warnings in effect`],
    [/^Polvo del Sahara en (\d+) pueblos$/, (m, n) => `Saharan dust over ${n} towns`],
    [/^Polvo del Sahara llega (.+)$/, (m, x) => `Saharan dust arrives ${(tr(x) || x).trim()}`],
    [/^Polvo del Sahara: (.+)$/, (m, x) => `Saharan dust: ${D[x] || x}`],
    [/^(dom|lun|mar|mié|jue|vie|sáb),? (\d{1,2}:\d{2}) ([ap])\. m\.$/, (m, d, h, ap) => `${D[d]} ${h} ${ap.toUpperCase()}M`],
    [/^(\d+) reportes?$/, (m, n) => `${n} report${n == 1 ? "" : "s"}`],
    [/^(\d+) km \((superficial|intermedio|profundo)\)$/, (m, n, k) => `${n} km (${{ superficial: "shallow", intermedio: "intermediate", profundo: "deep" }[k]})`],
    [/^(\d+) nudos$/, (m, n) => `${n} knots`],
    [/^(\d+) km al ([NSEO]{1,3}) de (.+)$/, (m, n, d, l) => `${n} km ${d.replace(/O/g, "W")} of ${l.replace("Rep. Dominicana", "Dominican Rep.").replace("Islas Vírgenes", "Virgin Islands")}`],
    [/^Temblor de magnitud ([\d.]+)$/, (m, n) => `Magnitude ${n} earthquake`],
    [/^Temblor ([\d.]+)$/, (m, n) => `Earthquake ${n}`],
    [/^Zona de ([\d.-]+)° N, ([\d.-]+)° O$/, (m, a, b) => `Area at ${a}° N, ${b}° W`],
    [/^Calidad del aire (\d+): (.+)$/, (m, n, x) => `Air quality ${n}: ${D[x] || x}`],
    [/^(Buena|Moderada|Sensibles|Dañina|Muy dañina|Peligrosa) \(AQI (\d+)\)$/, (m, x, n) => `${D[x]} (AQI ${n})`],
    [/^Ahora: (.+)$/, (m, x) => `Now: ${x}`],
    [/^se siente (.+)$/, (m, x) => `feels like ${x}`],
    [/^Medido por la boya (.+)$/, (m, x) => `Measured by buoy ${x}`],
    [/^Revisado (.+) · se revisa cada 10 minutos\.$/, (m, x) => `Checked ${(tr(x) || x).trim()} · checked every 10 minutes.`],
    [/^Revisado (.+)$/, (m, x) => `Checked ${x}`], [/^se revisa cada 10 minutos\.$/, () => "checked every 10 minutes."],
    [/^Polvo (\S+) \(([\d.]+) µg\/m³\)\. No se espera polvo del Sahara en los próximos 5 días\.$/, (m, x, n) => `${(D[x] || x).replace(/^./, c => c.toUpperCase())} dust (${n} µg/m³). No Saharan dust expected in the next 5 days.`],
    [/^\(hasta (.+), pico de (\d+) µg\/m³\)\.$/, (m, a, n) => `(until ${a}, peak of ${n} µg/m³).`],
    [/^unos (\d+) días$/, (m, n) => `about ${n} days`], [/^1 día y (\d+) h$/, (m, n) => `1 day and ${n} h`],
    [/^De (.+) a (.+?)\s*·?$/, (m, a, b) => `From ${a} to ${b}` + (m.trim().endsWith("·") ? " ·" : "")],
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
    const x = tr(base) ?? piezas(base);
    if (x != null && x !== n.nodeValue) { orig.set(n, base); n.nodeValue = x; }
  }
  function attrs(el) {
    for (const a of ["aria-label", "title", "placeholder"]) { const v = el.getAttribute && el.getAttribute(a); if (v) { const x = tr(v) ?? piezas(v); if (x) el.setAttribute(a, x); } }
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
