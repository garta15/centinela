// Alerta PR · Modo viaje (lo usan la página /viaje y el service worker).
// El viaje se guarda SOLO en este teléfono (IndexedDB del navegador). Nunca se envía a ningún servidor:
// cada aviso trae lo grave de muchos países y aquí se escoge lo de la ruta de la persona.
(function (g) {
  const DB = "aprViaje", ST = "kv";
  // Lugares con pronóstico (mismo orden que docs/viaje-lugares.json; el aviso trae el tiempo en ese orden)
  const LUGARES = ["St. Thomas", "St. Croix", "Tórtola", "St. Maarten", "Antigua", "St. Kitts", "Barbados", "Santa Lucía", "Dominica", "Martinica", "Guadalupe", "Granada", "Aruba", "Curazao", "Bonaire", "La Romana", "Samaná", "Puerto Plata", "Cozumel", "Costa Maya", "Progreso", "Roatán", "Belice", "Gran Caimán", "Ocho Ríos", "Montego Bay", "Falmouth", "Nassau", "Freeport", "Cayo privado (Bahamas)", "Gran Turca", "Bermudas", "Cartagena", "Colón", "Puerto Limón", "San Juan", "Miami", "Fort Lauderdale", "Port Canaveral", "Tampa", "Galveston", "Florida", "Nueva York", "Texas", "Pensilvania", "Massachusetts", "Nueva Jersey", "Connecticut", "Illinois", "Carolina del Norte", "Carolina del Sur", "Georgia", "Ohio", "Virginia", "Washington D.C.", "California", "Nevada", "Arizona", "Colorado", "Hawái", "Luisiana", "Michigan", "Minnesota", "Tennessee", "Washington (estado)", "Estados Unidos", "República Dominicana", "México", "Colombia", "Panamá", "Costa Rica", "Jamaica", "Bahamas", "Cuba", "Islas Vírgenes", "Venezuela", "Perú", "Ecuador", "Argentina", "Chile", "Brasil", "Canadá", "Japón", "Corea del Sur", "Israel", "Egipto", "Marruecos", "Europa", "Europa (sur)", "Europa (oeste)", "Europa (centro y norte)", "Europa (este)"];
  function abrir() {
    return new Promise((ok, mal) => {
      const r = indexedDB.open(DB, 1);
      r.onupgradeneeded = () => r.result.createObjectStore(ST);
      r.onsuccess = () => ok(r.result); r.onerror = () => mal(r.error);
    });
  }
  async function op(modo, fn) {
    const db = await abrir();
    return new Promise((ok, mal) => {
      const tx = db.transaction(ST, modo), st = tx.objectStore(ST), r = fn(st);
      tx.oncomplete = () => { db.close(); ok(r && r.result); }; tx.onerror = () => { db.close(); mal(tx.error); };
    });
  }
  const leer = k => op("readonly", s => s.get(k)).catch(() => null);
  const guardar = (k, v) => op("readwrite", s => s.put(v, k));
  const borrar = k => op("readwrite", s => s.delete(k));

  // Fecha de hoy según el reloj del teléfono (AAAA-MM-DD)
  function hoy(d) { d = d || new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; }
  function dias(a, b) { return Math.round((Date.parse(b + "T12:00:00") - Date.parse(a + "T12:00:00")) / 864e5); }

  // ¿En qué parte del viaje está la persona hoy? (por la fecha del teléfono)
  // El viaje termina a las 8:00 am (hora del teléfono) del día de regreso
  const HORA_FIN = 8;
  function terminado(v, ahora) {
    ahora = ahora || new Date();
    if (!v || !v.hasta) return false;
    const h = hoy(ahora);
    return h > v.hasta || (h === v.hasta && ahora.getHours() >= HORA_FIN);
  }
  function donde(v, h, ahora) {
    h = h || hoy();
    if (!v || !v.desde || !v.hasta || h < v.desde || h > v.hasta) return null;
    if (h === v.hasta && (ahora || new Date()).getHours() >= HORA_FIN && hoy(ahora || new Date()) === h) return null;
    const ds = (v.destinos || []).filter(x => x.f).sort((a, b) => a.f < b.f ? -1 : 1);
    let act = null, sig = null;
    for (const x of ds) { if (x.f <= h) act = x; else { sig = x; break; } }
    if (!act && !sig) sig = (v.destinos || [])[0] || null;
    return { act, sig, dia: dias(v.desde, h) + 1, total: dias(v.desde, v.hasta) + 1 };
  }

  // Lo que trae estado.json (formato largo) a la forma corta de los avisos
  function corto(p) {
    const out = {}, ep = s => Math.floor(Date.parse(s) / 6e4) || 0;
    for (const [pais, x] of Object.entries(p || {})) {
      const i = [...(x.d || []).slice(0, 1).map(([t, h]) => [t, ep(h), 0, 3]), ...(x.n || []).slice(0, 2).map(([t, h, m, gr]) => [t, ep(h), m, gr])];
      out[pais] = { i: i.slice(0, 2), c: x.c || [0, 0], a: x.a || [] };
    }
    return out;
  }

  const NIV_EE = ["", "precaución normal", "más precaución", "reconsiderar el viaje", "no viajar"];
  function hora(min, ahora) {
    const d = new Date(min * 6e4), h = d.getHours(), hh = `${h % 12 || 12}:${String(d.getMinutes()).padStart(2, "0")} ${h < 12 ? "am" : "pm"}`;
    const dd = dias(hoy(d), hoy(ahora));
    return dd === 0 ? hh : dd === 1 ? "ayer " + hh : d.toLocaleDateString("es", { day: "numeric", month: "short" }) + " " + hh;
  }

  const CIELO = ["despejado", "parcialmente nublado", "nublado", "aguaceros", "lluvia fuerte", "tormentas eléctricas", "nieve", "niebla"];
  // Tiempo de las próximas 24 h para un destino. W = { w: "84,80,1,2-5|...", wv } (viene en cada aviso y en estado.json)
  function tiempo(W, nombres) {
    if (!W || !W.w || W.wv !== `${LUGARES.length}-${LUGARES.reduce((a, n) => a + n.length, 0)}`) return null;
    const partes = W.w.split("|");
    for (const n of nombres) {
      const i = LUGARES.indexOf(n); if (i < 0 || !partes[i]) continue;
      const [mx, mn, ci, ol] = partes[i].split(",");
      const [o1, o2] = (ol || "").split("-");
      return { n, mx: +mx, mn: +mn, cielo: CIELO[ci] || "", ola: o1 ? (o1 === o2 ? `olas de ${o1} pies` : `olas de ${o1} a ${o2} pies`) : "",
        txt: `${n}: ${mx}°/${mn}°F${CIELO[ci] ? ", " + CIELO[ci] : ""}${o1 ? ", " + (o1 === o2 ? `olas de ${o1} pies` : `olas de ${o1} a ${o2} pies`) : ""}` };
    }
    return null;
  }

  // Arma el aviso del viaje. v = viaje guardado, V = bloque "v" del aviso, pr = "Nivel 1: Atención", W = tiempo
  function componer(v, V, pr, ahora, W) {
    ahora = ahora || new Date();
    const w = donde(v, hoy(ahora), ahora); if (!w) return null;
    const lugares = [];
    for (const x of [w.act, w.sig]) if (x && !lugares.some(l => l.n === x.n)) lugares.push(x);
    const filas = [], vistos = new Set();
    for (const l of lugares) for (const p of l.p || []) {
      if (vistos.has(p)) continue; vistos.add(p);
      const x = (V || {})[p]; if (!x) continue;
      const et = p === "Estados Unidos" ? "EE. UU." : l.p[0] === l.n ? l.n : p;
      for (const [t, min, m, gr] of x.i || []) filas.push({ p: et, t, min, m, gr, c: x.c || [0, 0], l });
      if (x.a && x.a[0] >= 3) filas.push({ p: et, t: `EE. UU. recomienda ${NIV_EE[x.a[0]]} (nivel ${x.a[0]} de 4)`, min: 0, m: 0, gr: x.a[0] >= 4 ? 3 : 2, c: [0, 0], l });
    }
    filas.sort((a, b) => b.gr - a.gr || b.min - a.min);
    const top = filas.slice(0, 2);
    const nombre = l => l.n === l.p[0] ? l.n : `${l.n} (${l.p[0]})`;
    let cuerpo = top.map((f, k) => {
      const extra = [f.min ? hora(f.min, ahora) : "", f.m > 1 ? `${f.m} medios` : ""].filter(Boolean).join(", ");
      return `${top.length > 1 ? k + 1 + ") " : ""}${f.p}: ${f.t.replace(/[.\s]+$/, "")}${extra ? ` (${extra})` : ""}.`;
    }).join(" ");
    const sinNada = lugares.filter(l => !top.some(f => f.l === l)).map(l => l.p[0] === l.n ? l.n : l.p[0]);
    if (!top.length) {
      cuerpo = `Sin noticias graves para ${lugares.map(nombre).join(" ni ") || "tu destino"}.`;
      // si la ruta está tranquila, lo más fuerte de la región (seguimiento prioritario)
      const X = W && W.vx && /[áéíóúñ¿¡]|\b(de|la|el|en|los|las|que|del|por|con|una?)\b/.test(W.vx[1] || "") ? W.vx : null;   // nada en inglés
      if (X && X[1]) cuerpo += X[0] === "prioridad" ? ` Lo más fuerte ahora: ${X[1].replace(/[.\s]+$/, "")}${X[2] ? ` (${hora(X[2], ahora)}${X[3] > 1 ? `, ${X[3]} medios` : ""})` : ""}.` : ` Lo más fuerte en la región, ${X[0]}: ${X[1].replace(/[.\s]+$/, "")}${X[2] ? ` (${hora(X[2], ahora)}${X[3] > 1 ? `, ${X[3]} medios` : ""})` : ""}.`;
    }
    else if (sinNada.length) cuerpo += ` ${sinNada.join(" y ")}: sin alertas graves.`;
    const c0 = top.length && top[0].c[0] > 2 ? ` ${top[0].c[0]} noticias de ${top[0].p} hoy.` : "";
    const h = hoy(ahora);
    // el tiempo del lugar donde está hoy (o hacia donde va el barco)
    const dondeT = w.act && (w.act.f === h || v.tipo !== "crucero" || !w.sig) ? w.act : w.sig || w.act;
    const ti = dondeT ? tiempo(W, [dondeT.n, ...(dondeT.p || [])]) : null;
    cuerpo += c0 + (ti ? ` Tiempo en ${ti.txt}.` : "") + (pr ? ` PR: ${pr}.` : "");
    const aqui = w.act && w.act.f === h ? w.act.n : v.tipo === "crucero" && w.sig ? `rumbo a ${w.sig.n}` : (w.act || w.sig || {}).n || "";
    return {
      titulo: `Modo viaje${aqui ? " · " + aqui : ""} · Día ${w.dia} de ${w.total}`,
      cuerpo: cuerpo.slice(0, 440), urgente: top.some(f => f.gr >= 3)
    };
  }

  g.APRViaje = { leer, guardar, borrar, hoy, donde, terminado, corto, componer, tiempo, LUGARES };
})(typeof self !== "undefined" ? self : window);
