/* Alerta PR · tsunami: detecta un aviso que afecte a PR y carga las zonas oficiales (Red Sísmica de PR). */
(function () {
  const EN = window.APR_LANG === "en";
  const TIPO = EN ? { 4: "Tsunami warning", 3: "Tsunami advisory", 2: "Tsunami watch" }
                  : { 4: "Aviso de tsunami", 3: "Advertencia de tsunami", 2: "Vigilancia de tsunami" };
  const QUE = EN ? {
      4: "If you are in the yellow zone, go to high ground or inland now. Don't wait to see the water.",
      3: "Stay out of the water and away from beaches, piers and harbors.",
      2: "Stay tuned to official alerts and be ready to leave the coast." }
    : { 4: "Si estás en la zona amarilla, sube a terreno alto o tierra adentro ahora. No esperes a ver el agua.",
      3: "Sal del agua y aléjate de playas, muelles y puertos.",
      2: "Mantente pendiente a las alertas oficiales y listo para salir de la costa." };

  // Aviso de tsunami que menciona a PR, Islas Vírgenes o el Caribe (nivel 2 o más)
  window.aprTsunami = function (d) {
    if (!d) return null;
    if (/[?&]tsunami=demo/.test(location.search) && window.APR_TSU_DEMO) return window.APR_TSU_DEMO;
    let s = (d.senales || []).filter(x => x.categoria === "Tsunami" && x.alcance === "familia" && x.nivel >= 2)
      .sort((a, b) => b.nivel - a.nivel)[0];
    if (!s) { const b = ((d.tsunami || {}).boletines || []).find(x => x.nivel >= 2 && x.afecta_pr);
      if (!b) return null;
      s = { nivel: b.nivel, titulo: b.titulo, url: b.url, lat: b.lat, lon: b.lon, mag: b.mag, lugar: b.titulo, hora_utc: b.hora_utc }; }
    let epi = null;
    if (s.lat != null && s.lon != null) epi = { lat: s.lat, lon: s.lon, mag: s.mag || null, lugar: s.lugar || s.titulo, hora: s.hora_utc };
    if (!epi || !epi.mag) {
      const t = (d.temblores || []).filter(x => x.tsunami || x.mag >= 6.5)
        .sort((a, b) => new Date(b.hora_utc) - new Date(a.hora_utc) || b.mag - a.mag)[0];
      if (t && (!epi || Math.abs(t.lat - epi.lat) + Math.abs(t.lon - epi.lon) < 3))
        epi = { lat: t.lat, lon: t.lon, mag: t.mag, lugar: t.lugar, hora: t.hora_utc, url: t.url };
    }
    return { nivel: s.nivel, tipo: TIPO[s.nivel] || TIPO[2], que: QUE[s.nivel] || QUE[2], titulo: s.titulo, detalle: s.detalle,
             url: s.url || "https://www.tsunami.gov/", epi, origen: epi && epi.mag ? "epicentro" : "origen" };
  };

  let zonas = null;
  window.aprTsunamiZonas = function () {
    if (!zonas) zonas = Promise.all(["tsunami_desalojo.geojson", "tsunami_inundacion.geojson"]
      .map(f => fetch("/" + f).then(r => r.json())))
      .then(([e, i]) => ({ evac: e.features, inund: i.features }))
      .catch(e => { zonas = null; throw e; });
    return zonas;
  };
  window.TSUT = EN ? { btn: "Possible flood zones", evac: "Evacuation zone", inund: "Possible flooding", epi: "Epicenter", ori: "Point of origin",
      ori2: "Origin", mapas: "Official maps from the", rspr: "Puerto Rico Seismic Network", zonas: "Tsunami zones",
      zonasq: "Official tsunami evacuation and flood zones for Puerto Rico." }
    : { btn: "Zonas de posible inundación", evac: "Zona de desalojo", inund: "Posible inundación", epi: "Epicentro", ori: "Punto de origen",
      ori2: "Origen", mapas: "Mapas oficiales de la", rspr: "Red Sísmica de PR", zonas: "Zonas de tsunami",
      zonasq: "Zonas oficiales de desalojo e inundación por tsunami en Puerto Rico." };
  // ¿Está este punto dentro de una zona? (todo se calcula en el teléfono; la ubicación no se envía a ningún lado)
  const dentroAnillo = (x, y, r) => { let d = false;
    for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
      const [xi, yi] = r[i], [xj, yj] = r[j];
      if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) d = !d; }
    return d; };
  const dentro = (g, x, y) => (g.type === "Polygon" ? [g.coordinates] : g.coordinates)
    .some(p => dentroAnillo(x, y, p[0]) && !p.slice(1).some(h => dentroAnillo(x, y, h)));
  window.aprTsunamiDonde = function (lat, lon) {
    return aprTsunamiZonas().then(z => {
      const e = z.evac.find(f => dentro(f.geometry, lon, lat));
      return { evac: e ? (e.properties.m || true) : null, inund: z.inund.some(f => dentro(f.geometry, lon, lat)),
               enPR: lat > 17.6 && lat < 18.7 && lon > -67.98 && lon < -65.1 };
    });
  };
  // Pide la ubicación solo cuando la persona toca el botón
  window.aprTsunamiUbicar = function () {
    return new Promise((ok, mal) => {
      if (!navigator.geolocation) return mal(new Error("sin gps"));
      navigator.geolocation.getCurrentPosition(p => ok([p.coords.latitude, p.coords.longitude, p.coords.altitude, p.coords.altitudeAccuracy]), mal,
        { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 });
    }).then(([la, lo, al, alAc]) => aprTsunamiDonde(la, lo).then(r => ({ ...r, lat: la, lon: lo, gps: al, gpsAc: alAc })));
  };
  window.aprTsunamiResultado = function (r) {
    if (!r.enPR) return { c: "gris", t: EN ? "You don't seem to be in Puerto Rico, so these zones don't apply to your location." : "No pareces estar en Puerto Rico, así que estas zonas no aplican a tu ubicación." };
    if (r.evac) return { c: "rojo", t: EN ? `You are INSIDE the tsunami evacuation zone${typeof r.evac === "string" ? " (" + r.evac + ")" : ""}. If there is a warning, go to high ground or inland now.`
                                          : `Estás DENTRO de la zona de desalojo por tsunami${typeof r.evac === "string" ? " (" + r.evac + ")" : ""}. Si hay aviso, sube a terreno alto o tierra adentro ahora.` };
    if (r.inund) return { c: "rojo", t: EN ? "You are inside a possible flood zone. Move away from the coast and follow official instructions."
                                           : "Estás dentro de una zona de posible inundación. Aléjate de la costa y sigue las instrucciones oficiales." };
    return { c: "verde", t: EN ? "You are OUTSIDE the tsunami evacuation zone. Stay where you are, keep away from the coast and follow official alerts."
                               : "Estás FUERA de la zona de desalojo por tsunami. Quédate donde estás, no vayas a la costa y sigue las alertas oficiales." };
  };
  window.TSU_UBI = EN ? { btn: "Am I in a risk zone?", aviso: "Your location is only used on this device to compare it with the tsunami zones. It is not saved or sent anywhere.",
      buscando: "Finding your location…", error: "We couldn't get your location. Check that location is allowed for this site, or look for your area on the map." }
    : { btn: "¿Estoy en zona de riesgo?", aviso: "Tu ubicación solo se usa en este dispositivo para compararla con las zonas de tsunami. No se guarda ni se envía a ningún lado.",
      buscando: "Buscando tu ubicación…", error: "No pudimos obtener tu ubicación. Revisa que el sitio tenga permiso de ubicación, o busca tu área en el mapa." };
  // ---------- Sugerencia de escape: 2 puntos altos fuera de la zona (topografía USGS 3DEP) ----------
  let altos = null;
  const cargarAltos = () => altos || (altos = fetch("/tsunami_altos.json").then(r => r.json()).then(d => d.p).catch(e => { altos = null; throw e; }));
  const km = (a, b, c, d) => { const r = Math.PI / 180, x = (d - b) * r * Math.cos((a + c) / 2 * r), y = (c - a) * r; return 6371 * Math.hypot(x, y); };
  // Altura del terreno donde está la persona, del mapa topográfico de USGS (lidar). Si no responde a tiempo, seguimos sin ella.
  const alturaTerreno = (la, lo) => Promise.race([
    fetch(`https://epqs.nationalmap.gov/v1/json?x=${lo}&y=${la}&wkid=4326&units=Meters`).then(r => r.json())
      .then(j => { const v = parseFloat(j.value); return isFinite(v) && v > -100 ? v : null; }),
    new Promise(r => setTimeout(() => r(null), 7000))]).catch(() => null);
  window.aprTsunamiEscape = function (r) {
    return Promise.all([cargarAltos(), alturaTerreno(r.lat, r.lon)]).then(([P, dem]) => {
      // preferimos ir tierra adentro: un punto pegado a la costa "cuesta" hasta 1 km extra
      const c = P.map(p => { const d = km(r.lat, r.lon, p[0], p[1]), costa = (p[3] || 0) / 10;
          return { lat: p[0], lon: p[1], z: p[2], d, costa, s: d + Math.max(0, 1.2 - costa) }; })
        .filter(p => p.d <= 25).sort((a, b) => a.s - b.s);
      const base = dem != null ? dem : (r.gps != null ? r.gps : 0);
      const A = c.find(p => p.z >= Math.max(15, base + 5)) || c[0];
      const B = A && (c.find(p => p !== A && p.z >= Math.max(30, A.z + 10)) || c.filter(p => p !== A).sort((a, b) => b.z - a.z)[0]);
      return { dem, gps: r.gps, gpsAc: r.gpsAc, lat: r.lat, lon: r.lon, puntos: [A, B].filter(Boolean) };
    });
  };
  const IOS = /iPhone|iPad|iPod/.test(navigator.userAgent), ANDROID = /Android/.test(navigator.userAgent);
  window.aprTsunamiEnlaces = function (p, n, yo) {
    const q = `${p.lat},${p.lon}`, et = encodeURIComponent((EN ? "Escape point " : "Punto de escape ") + n);
    return {
      app: IOS ? `https://maps.apple.com/?saddr=Current%20Location&daddr=${q}&dirflg=d`
             : ANDROID ? `geo:${q}?q=${q}(${et})` : `https://www.google.com/maps/dir/?api=1&destination=${q}&travelmode=driving`,
      google: `https://www.google.com/maps/dir/?api=1&destination=${q}&travelmode=driving`,
      waze: `https://waze.com/ul?ll=${q}&navigate=yes`
    };
  };
  // Los dos puntos en un solo mapa de Google, con el tráfico, saliendo desde donde está la persona
  window.aprTsunamiAmbos = (e) => e.puntos.length < 2 ? null :
    `https://www.google.com/maps/dir/?api=1&origin=${e.lat},${e.lon}&destination=${e.puntos[1].lat},${e.puntos[1].lon}&waypoints=${e.puntos[0].lat},${e.puntos[0].lon}&travelmode=driving`;
  window.aprTsunamiEscapeHTML = function (e) {
    const T = TSU_ESC, f = n => Math.round(n), dk = d => d < 1 ? Math.round(d * 1000) + " m" : d.toFixed(1) + " km";
    const alt = `<p class="esc-alt">${T.tuAltura}: ${e.dem != null ? `<b>${f(e.dem)} m</b> ${T.segunMapa}` : T.sinMapa}` +
      (e.gps != null ? ` · GPS ${f(e.gps)} m${e.gpsAc ? " (±" + f(e.gpsAc) + " m)" : ""}` : "") + `</p>`;
    const ya = e.dem != null && e.dem >= 30 ? `<p class="esc-ya">${T.ya}</p>` : "";
    const pts = e.puntos.map((p, i) => { const L = aprTsunamiEnlaces(p, i + 1);
      return `<div class="esc-p"><div class="esc-i"><div class="esc-n"><b>${i + 1}</b><span>${i ? T.alto : T.cerca}</span></div>
        <div class="esc-d"><b>${f(p.z)} m</b> ${T.sobreMar} · ${dk(p.d)}</div>
        <div class="esc-o"><a href="${L.google}" target="_blank" rel="noopener">Google Maps</a> · <a href="${L.waze}" target="_blank" rel="noopener">Waze</a></div></div>
        <a class="esc-ir" href="${L.app}" target="_blank" rel="noopener">${T.ir}${TSU_IC("flecha")}</a></div>`; }).join("");
    const amb = aprTsunamiAmbos(e);
    return alt + ya + pts + (amb ? `<a class="esc-ambos" href="${amb}" target="_blank" rel="noopener">${TSU_IC("mapa")}${T.ambos}</a>` : "") + `<p class="esc-nota">${T.nota}</p>`;
  };
  window.TSU_ESC = EN ? {
      btn: "Escape suggestion", buscando: "Looking for high ground near you…", tuAltura: "Your elevation", segunMapa: "per USGS topographic map",
      sinMapa: "topographic map didn't respond", ya: "You are already 30 m or more above sea level. If you're outside the yellow zone, staying put is usually safest.",
      cerca: "Closest high ground", alto: "Higher ground", sobreMar: "above sea level", lineaRecta: "away (straight line)", ir: "Go",
      ambos: "See both points with traffic in Google Maps",
      nota: "Distances are in a straight line. Suggestions only, from USGS topographic maps and the official tsunami zones. Your maps app picks the road and shows traffic. Always follow official instructions and local news. If you can't drive, walk inland or up right away.",
      error: "We couldn't calculate escape points. Head inland or to high ground and follow official instructions." }
    : { btn: "Sugerencia de escape", buscando: "Buscando terreno alto cerca de ti…", tuAltura: "Tu altura", segunMapa: "según el mapa topográfico de USGS",
      sinMapa: "el mapa topográfico no respondió", ya: "Ya estás a 30 m o más sobre el nivel del mar. Si estás fuera de la zona amarilla, quedarte donde estás suele ser lo más seguro.",
      cerca: "Terreno alto más cercano", alto: "Terreno más alto", sobreMar: "sobre el mar", lineaRecta: "de distancia (línea recta)", ir: "Ir",
      ambos: "Ver los 2 puntos con tráfico en Google Maps",
      nota: "Distancias en línea recta. Son sugerencias hechas con mapas topográficos de USGS y las zonas oficiales de tsunami. Tu app de mapas escoge la calle y te enseña el tráfico. Sigue siempre las instrucciones oficiales y las noticias locales. Si no puedes ir en carro, camina tierra adentro o hacia arriba de inmediato.",
      error: "No pudimos calcular puntos de escape. Ve tierra adentro o a terreno alto y sigue las instrucciones oficiales." };
  const ICO = {
    ola: '<path d="M2 15c2.2 0 2.2-2 4.4-2s2.2 2 4.4 2 2.2-2 4.4-2 2.2 2 4.4 2 1.4-.8 2.4-1.4"/><path d="M2 19c2.2 0 2.2-2 4.4-2s2.2 2 4.4 2 2.2-2 4.4-2 2.2 2 4.4 2"/><path d="M4 11c1.2-3.8 4.5-6.5 8.6-6.5 3 0 5.6 1.5 6.9 3.8-1.6-.6-3.4-.4-4.5.7-1.4 1.4-1.2 3.6.3 4.9"/>',
    pin: '<path d="M12 21s-6.5-5.6-6.5-11A6.5 6.5 0 0 1 18.5 10c0 5.4-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.4"/>',
    brujula: '<circle cx="12" cy="12" r="9"/><path d="M15.5 8.5 13.4 13.4 8.5 15.5l2.1-4.9z"/>',
    candado: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    mapa: '<path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2z"/><path d="M9 4v14M15 6v14"/>',
    flecha: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    monte: '<path d="M2 20 9 8l4 6 2-3 7 9z"/><path d="M7.5 10.5 9 12l1.5-1.5"/>',
    escudo: '<path d="M12 3 4 6v6c0 4.5 3.4 8.3 8 9 4.6-.7 8-4.5 8-9V6z"/>',
    ok: '<path d="M12 3 4 6v6c0 4.5 3.4 8.3 8 9 4.6-.7 8-4.5 8-9V6z"/><path d="m8.5 12 2.5 2.5 4.5-5"/>',
    alerta: '<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17.2v.1"/>'
  };
  window.TSU_IC = (k, c) => `<svg class="tsi${c ? " " + c : ""}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICO[k] || ""}</svg>`;

  // ---------- Estado del riesgo de tsunami (boletines oficiales + noticias) ----------
  const NIV_TSU = EN ? ["No tsunami risk", "No tsunami risk", "Tsunami watch", "Tsunami advisory", "Tsunami warning"]
                     : ["Sin riesgo de tsunami", "Sin riesgo de tsunami", "Vigilancia de tsunami", "Advertencia de tsunami", "Aviso de tsunami"];
  const CAT_ES = { Warning: "Aviso", Threat: "Amenaza", Advisory: "Advertencia", Watch: "Vigilancia", Information: "Información", Cancellation: "Cancelado" };
  window.aprTsunamiEstado = function (d) {
    const t = (d && d.tsunami) || {}, sen = ((d && d.senales) || []).filter(x => x.categoria === "Tsunami" && x.alcance === "familia");
    const n = Math.max(t.nivel || 0, ...sen.map(x => x.nivel), 0);
    return { nivel: n, texto: NIV_TSU[n], color: n >= 4 ? "#E5484D" : n === 3 ? "#F07A2B" : n === 2 ? "#E9A825" : "#2FBF71",
             revisado: t.revisado_utc || (d && d.actualizado_utc), boletines: t.boletines || [], noticias: t.noticias || [],
             cat: c => EN ? c : (CAT_ES[c] || c) };
  };

  window.APR_TSU_MAPAS = "https://redsismica.uprm.edu/spanish/tsunami/mapas_desalojo.php";
})();
