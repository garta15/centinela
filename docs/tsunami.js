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
  window.APR_TSU_MAPAS = "https://redsismica.uprm.edu/spanish/tsunami/mapas_desalojo.php";
})();
