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
    const s = (d.senales || []).filter(x => x.categoria === "Tsunami" && x.alcance === "familia" && x.nivel >= 2)
      .sort((a, b) => b.nivel - a.nivel)[0];
    if (!s) return null;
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
      navigator.geolocation.getCurrentPosition(p => ok([p.coords.latitude, p.coords.longitude]), mal,
        { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 });
    }).then(([la, lo]) => aprTsunamiDonde(la, lo).then(r => ({ ...r, lat: la, lon: lo })));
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
  window.TSU_UBI = EN ? { btn: "📍 Am I in a risk zone?", aviso: "Your location is only used on this device to compare it with the tsunami zones. It is not saved or sent anywhere.",
      buscando: "Finding your location…", error: "We couldn't get your location. Check that location is allowed for this site, or look for your area on the map." }
    : { btn: "📍 ¿Estoy en zona de riesgo?", aviso: "Tu ubicación solo se usa en este dispositivo para compararla con las zonas de tsunami. No se guarda ni se envía a ningún lado.",
      buscando: "Buscando tu ubicación…", error: "No pudimos obtener tu ubicación. Revisa que el sitio tenga permiso de ubicación, o busca tu área en el mapa." };
  window.APR_TSU_MAPAS = "https://redsismica.uprm.edu/spanish/tsunami/mapas_desalojo.php";
})();
