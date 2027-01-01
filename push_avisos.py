#!/usr/bin/env python3
"""Alerta PR — avisos en el navegador (Web Push).

Corre después del monitor (cada 10 min):
  • 6:00 am, 11:00 am y 9:00 pm (hora de PR): resumen con el nivel de alerta y cuántas noticias nuevas hubo
  • entre resúmenes, solo si una noticia lleva 3 h o más en casi todos los noticieros de PR (una vez por noticia)
  • emergencias que no pueden esperar: alerta oficial crítica para PR (huracán, tsunami, NWS), apagón general
    confirmado, sismo de M4.5+ a 100 km o menos, y Riesgo global
Cada aviso se envía una sola vez (registro en avisos_estado.json, en el proyecto). Las suscripciones viven
en Cloudflare KV (las guarda el sitio en /push/alta): una escritura por persona nueva.
Las claves VAPID se crean solas la primera vez y se guardan en KV: nunca pasan por el repositorio.

  python3 push_avisos.py            # decide y envía
  python3 push_avisos.py --simular  # dice qué enviaría, sin enviar ni guardar nada
"""
import argparse, base64, hashlib, json, os, re, sys, time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from resumen_semanal import KV

TZ = ZoneInfo("America/Puerto_Rico")
AQUI = os.path.dirname(os.path.abspath(__file__))
NIVTXT = ["Normal", "Atención", "Elevado", "Alto", "Crítico", "Riesgo global"]
OFICIALES = ("NWS", "NHC", "NTWC")
CONTACTO = "mailto:issues@alertapr.com"
MAX_POR_CORRIDA = 2
# Qué avisos ya salieron: se guarda en el proyecto de GitHub (no gasta escrituras de KV)
ESTADO_AV = os.path.join(AQUI, "avisos_estado.json")


def guardar(est):
    json.dump(est, open(ESTADO_AV, "w"), ensure_ascii=False, separators=(",", ":"))


def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def claves_vapid(kv, crear=True):
    priv = kv.get("push:vapid_priv")
    if priv or not crear:
        return priv
    k = ec.generate_private_key(ec.SECP256R1())
    priv = b64u(k.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    pub = b64u(k.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    kv.put("push:vapid_priv", priv)
    kv.put("push:vapid_pub", pub)
    print("Claves de avisos creadas.")
    return priv


def suscripciones(kv):
    base = kv.url.rsplit("/values/", 1)[0] + "/keys"
    cursor, out = None, []
    while True:
        p = {"prefix": "push:sus:", "limit": 1000}
        if cursor: p["cursor"] = cursor
        r = requests.get(base, headers=kv.h, params=p, timeout=30).json()
        for it in r.get("result", []):
            m = it.get("metadata") or {}
            if m.get("e") and m.get("p") and m.get("a"):
                out.append((it["name"], {"endpoint": m["e"], "keys": {"p256dh": m["p"], "auth": m["a"]}}))
        cursor = (r.get("result_info") or {}).get("cursor")
        if not cursor: return out


def _hora_pr(iso):
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(TZ)
    except Exception:
        return None


HORAS_RESUMEN = (6, 11, 21)          # hora de Puerto Rico
VENTANA_MIN = 50                      # el motor corre cada 10 min (a veces con retraso)
MEDIOS_TODOS = 5                      # "en todos los medios": 5 noticieros de PR o más
# Deportes y farándula no son una alerta, aunque todos los medios los cubran
_NO_ALERTA = re.compile(r"\b(juego|partido|campeonato|serie final|s[eé]ptimo juego|criollas|vaqueros|cangrejeros|indios|lobos|"
                        r"atenienses|santeros|leones|gigantes|piratas|capitanes|metros de santo domingo|bsn|lbprc|lvsf|b[eé]isbol|"
                        r"baloncesto|voleibol|f[uú]tbol|boxeo|nocaut|medalla|ol[ií]mpic|mlb|nba|nfl|grammy|premios|"
                        r"reggaet[oó]n|concierto|artista|cantante|actriz|actor|miss universe|miss universo|bad bunny)\b", re.I)
HORAS_SEGUIDAS = 3


def _txt_hora(h):
    return {0: "12:00 a. m.", 12: "12:00 p. m."}.get(h, f"{h % 12}:00 {'a. m.' if h < 12 else 'p. m.'}")


def _tok(t):
    return {w for w in re.findall(r"[a-záéíóúñü0-9]{4,}", (t or "").lower())}


def _historias_pr(d):
    """Agrupa las noticias de PR por historia (eco_id): medios, horas cubriéndola, última publicación."""
    g = {}
    for n in d.get("geo", []):
        if n.get("tipo") != "pr":
            continue
        h = _hora_pr(n.get("hora_utc"))
        k = n.get("eco_id", n.get("titulo"))
        x = g.setdefault(k, {"titulo": n["titulo"], "medios": 0, "horas": 0, "ultima": h, "primera": h})
        x["medios"] = max(x["medios"], n.get("eco_medios") or 1)
        x["horas"] = max(x["horas"], n.get("eco_horas") or 0)
        if h and (not x["ultima"] or h > x["ultima"]): x["ultima"] = h
        if h and (not x["primera"] or h < x["primera"]): x["primera"] = h; x["titulo"] = n["titulo"]
    return list(g.values())


_REACCION = re.compile(r"preocupaci[oó]n|condena|rechaz|expresa|reacci|lamenta|pide (calma|di[aá]logo)|llama a|subraya|compromiso con la paz|"
                       r"wall street|bolsa|mercado|d[oó]lar|petr[oó]leo|acciones|an[aá]lisis|escenario|claves|qu[eé] se sabe|por qu[eé]|"
                       r"divisi[oó]n|divide|opini|editorial|columna|entrevista|niega|desmiente|c[aá]rteles|m[eé]xico descarta", re.I)
ORDEN_CAT = ["desborde", "seguridad", "observacion", "ajustes", "control", "fuera"]
_ESCALADA = re.compile(r"atac[aó]|bombarde|invad[ei]|invasi[oó]n (de|a) cuba (comenz|empez|inici)|desembarc|bloqueo naval|cuarentena naval|"
                       r"evacua(ci[oó]n|n) (de la |la )?embajada|declara(ci[oó]n de)? guerra|ataques? (a|contra|sobre) cuba|operaci[oó]n militar (en|contra) cuba (comenz|empez|inici)", re.I)


def decidir(d, est):
    """Devuelve la lista de avisos nuevos (id, payload)."""
    ahora = datetime.now(timezone.utc); pr = ahora.astimezone(TZ)
    avisos = []
    nivel = int(d.get("nivel") or 0)
    historias = _historias_pr(d)

    # 1) Resumen a las 6:00 am, 11:00 am y 9:00 pm: nivel de alerta y cuántas noticias nuevas
    for i, H in enumerate(HORAS_RESUMEN):
        inicio = pr.replace(hour=H, minute=0, second=0, microsecond=0)
        if not (inicio <= pr < inicio + timedelta(minutes=VENTANA_MIN)):
            continue
        Hp = HORAS_RESUMEN[i - 1]
        desde = inicio.replace(hour=Hp) - (timedelta(days=1) if Hp > H else timedelta(0))
        nuevas = [h for h in historias if h["primera"] and h["primera"] >= desde]
        top = max(nuevas, key=lambda h: (h["medios"], h["horas"]), default=None)
        cuerpo = f"{len(nuevas)} noticia{'s' if len(nuevas) != 1 else ''} nueva{'s' if len(nuevas) != 1 else ''} desde las {_txt_hora(Hp)}".rstrip(".") + "."
        if top and top["medios"] >= 3:
            cuerpo += f" La más cubierta: {top['titulo']}"
        crit = [f for f in ((d.get("seguimiento") or {}).get("embalses") or {}).get("criticos", []) if f.get("racionamiento_m") or f["categoria"] in ("control", "fuera")]
        if crit and H == HORAS_RESUMEN[0]:   # en el resumen de la mañana, cómo amanecen los embalses que preocupan
            f = crit[0]
            cuerpo += (f" Embalses: {f['nombre']} {f['nivel_m']:.2f} m ({f['categoria_txt']}"
                       + (f", {abs(f['cambio_24h_m']) * 100:.0f} cm {'menos' if f['cambio_24h_m'] < 0 else 'más'} que ayer" if f.get("cambio_24h_m") else "") + ")"
                       + (f"; racionamiento a {f['racionamiento_m']:.0f} m" if f.get("racionamiento_m") else "") + ".")
        avisos.append((f"r-{inicio:%Y%m%d}-{H}", {
            "titulo": f"Alerta PR · Nivel {min(nivel, 5)}: {NIVTXT[min(nivel, 5)]}",
            "cuerpo": cuerpo[:300], "url": "/", "tag": "resumen", "importante": False}))

    # 2) Entre resúmenes: solo una noticia que lleva 3 h o más en casi todos los medios (una sola vez)
    avisadas = [set(t) for t in est.get("historias", [])]
    for h in sorted(historias, key=lambda h: -h["medios"]):
        if h["medios"] < MEDIOS_TODOS or h["horas"] < HORAS_SEGUIDAS or not h["ultima"]:
            continue
        if _NO_ALERTA.search(h["titulo"]):   # deportes / entretenimiento: se quedan en el panel, sin notificación
            continue
        if ahora - h["ultima"].astimezone(timezone.utc) > timedelta(minutes=90):   # ya no se está publicando
            continue
        tk = _tok(h["titulo"])
        if any(len(tk & a) / max(1, len(tk | a)) >= 0.3 for a in avisadas):
            continue
        avisadas.append(tk)
        avisos.append(("h-" + hashlib.sha1(" ".join(sorted(tk)).encode()).hexdigest()[:12], {
            "titulo": f"En todos los medios · {h['medios']} noticieros",
            "cuerpo": h["titulo"][:200], "url": "/", "tag": "historia", "importante": False, "_tokens": sorted(tk)}))

    # 3) Emergencias oficiales que no pueden esperar: aviso de huracán, tsunami o NWS crítico para PR,
    #    apagón general confirmado, sismo de 4.5+ a 100 km o menos, y Riesgo global
    for s in d.get("senales", []):
        if s.get("seccion") != "pr" or s["nivel"] < 4:
            continue
        if not (s["fuente"].startswith(OFICIALES) or s["fuente"] == "Energía PR"):
            continue
        avisos.append((f"s-{s['id']}", {"titulo": f"{s['categoria']} · {NIVTXT[s['nivel']]}", "cuerpo": s["titulo"][:180],
                                        "url": "/", "tag": f"s-{s['id']}", "importante": True}))
    for t in d.get("temblores", []):
        h = _hora_pr(t.get("hora_utc"))
        if not h or ahora - h.astimezone(timezone.utc) > timedelta(hours=2):
            continue
        if not (((t.get("mag") or 0) >= 4.5 and (t.get("dist_pr_km") or 999) <= 100) or t.get("tsunami")):
            continue
        cuerpo = f"{t.get('lugar', '')} · {t.get('prof_km', '?')} km de profundidad · {h:%-I:%M %p}".replace("AM", "a. m.").replace("PM", "p. m.")
        if t.get("tsunami"):
            cuerpo = "Hay aviso de tsunami. " + cuerpo
        avisos.append((f"t-{t['id']}", {"titulo": f"Sismo M{t['mag']:.1f} cerca de Puerto Rico", "cuerpo": cuerpo[:180],
                                        "url": "/clima.html", "tag": f"t-{t['id']}", "importante": True}))
    # 4) Seguimiento prioritario
    seg = d.get("seguimiento") or {}
    noche = pr.hour >= 23 or pr.hour < 6
    # Vigilancia especial de Cuba esta noche: avisos activos de madrugada hasta el 1 de enero de 2027, 6:00 am (PR)
    vigilia = ahora < datetime(2027, 1, 1, 10, 0, tzinfo=timezone.utc)
    c = seg.get("cuba") or {}
    ya = set(est.get("seg_cuba", []))
    ult = est.get("seg_cuba_t", 0)
    for h in c.get("historias", []):
        if h["id"] in ya or h.get("g") != 2: continue
        tk = set(re.findall(r"[a-záéíóúñ]{4,}", h["t"].lower()))
        if any(len(tk & set(v)) / max(1, min(len(tk), len(v))) >= 0.5 for v in est.get("seg_cuba_tk", [])): continue   # ya se avisó algo casi igual
        hh = _hora_pr(h.get("h"))
        if not hh or ahora - hh.astimezone(timezone.utc) > timedelta(hours=2): continue
        if not re.search(r"[áéíóúñ¿¡]|\b(de|la|el|en|los|las|que)\b", h["t"]): continue      # solo titulares en español
        if _REACCION.search(h["t"]): continue      # reacciones, mercados y análisis: se ven en el panel, no merecen aviso
        fuerte = bool(_ESCALADA.search(h["t"]))
        if noche and not fuerte and not vigilia: continue
        if not fuerte and time.time() - ult < (1800 if vigilia else 3600): continue          # máximo uno por hora (30 min en vigilancia)
        extra = f" ({hh:%-I:%M %p}".replace("AM", "a. m.").replace("PM", "p. m.") + (f", {h['m']} medios)" if h.get("m", 1) > 1 else ")")
        avisos.append((f"c-{h['id']}", {"titulo": "Seguimiento · Cuba y EE. UU.", "cuerpo": (h["t"] + extra)[:220], "url": "/beta#cuba",
                                         "tag": "seg-cuba", "importante": fuerte, "_seg": ("cuba", h["id"]), "_segtk": sorted(tk)}))
        break
    n_av = len(c.get("aviones") or [])
    if (vigilia and n_av >= 2 and n_av >= est.get("seg_cuba_av", 0) + 1 and time.time() - est.get("seg_cuba_av_t", 0) > 3600) or \
       (n_av >= 3 and n_av >= est.get("seg_cuba_av", 0) + 2 and time.time() - est.get("seg_cuba_av_t", 0) > 6 * 3600 and not noche):
        tipos = ", ".join(sorted({a.get("tipo") or "?" for a in c["aviones"]})[:4])
        avisos.append((f"ca-{ahora:%Y%m%d%H}", {"titulo": "Seguimiento · Cuba y EE. UU.", "url": "/beta#cuba", "tag": "seg-cuba-av", "importante": False,
                       "cuerpo": f"{n_av} aviones militares cerca de Cuba en las últimas horas ({tipos}).", "_seg": ("cuba-av", n_av)}))
    for t in seg.get("temporales", []):     # algo mucho más fuerte: prioridad por 3-4 horas, un aviso al empezar
        if f"p-{t['id']}" in set(est.get("vistos", [])): continue
        if not t.get("es"): continue                                   # solo si ya hay titular en español
        if noche and not t.get("extremo"): continue
        if time.time() - est.get("seg_temp_t", 0) < 3 * 3600: continue  # como mucho un aviso de prioridad cada 3 horas
        hasta = _hora_pr(t.get("hasta"))
        avisos.append((f"p-{t['id']}", {"titulo": f"Prioridad · {t['medios']} medios lo publican", "url": "/", "tag": f"p-{t['id']}",
                       "importante": bool(t.get("extremo")) and t.get("medios", 0) >= 6, "_temp": t["id"],
                       "cuerpo": (t["titulo"].rstrip(". ") + (f". Lo seguimos de cerca hasta las {hasta:%-I:%M %p}".replace("AM", "a. m.").replace("PM", "p. m.") if hasta else ".")).rstrip()[:230]}))
    e = seg.get("embalses") or {}
    cats = est.get("seg_emb", {})
    for f in e.get("criticos", []):
        antes = cats.get(f["nombre"])
        if not f.get("principal") and not f.get("racionamiento_m"): continue
        if antes and antes != f["categoria"] and f["categoria"] in ORDEN_CAT and antes in ORDEN_CAT:
            baja = ORDEN_CAT.index(f["categoria"]) > ORDEN_CAT.index(antes)
            cuerpo = (f"{f['nombre']} {'bajó' if baja else 'subió'} a nivel de {f['categoria_txt']}: {f['nivel_m']:.2f} m"
                      + (f". Racionamiento a {f['racionamiento_m']:.0f} m (faltan {f['falta_racionamiento_m']:.2f} m)" if f.get("racionamiento_m") else "") + ".")
            avisos.append((f"e-{f['nombre']}-{f['categoria']}-{ahora:%Y%m%d}", {"titulo": "Embalses de PR", "cuerpo": cuerpo[:220], "url": "/",
                           "tag": "seg-emb", "importante": baja and f["categoria"] in ("control", "fuera"), "_emb": (f["nombre"], f["categoria"])}))
        if f.get("racionamiento_m") and f["nivel_m"] <= f["racionamiento_m"] and not est.get("seg_emb_rac", {}).get(f["nombre"]):
            avisos.append((f"er-{f['nombre']}-{ahora:%Y%m}", {"titulo": "Embalses de PR · Racionamiento", "importante": True, "url": "/", "tag": "seg-emb-rac",
                           "cuerpo": f"{f['nombre']} llegó a {f['nivel_m']:.2f} m, la marca en que la AAA dijo que activaría el plan de racionamiento ({f['racionamiento_m']:.0f} m).",
                           "_rac": f["nombre"]}))
    if nivel >= 5:
        avisos.append((f"n5-{ahora:%Y%m%d}", {"titulo": "Riesgo global", "cuerpo": (d.get("resumen") or "")[:180] or
                       "Alerta PR declaró el nivel máximo.", "url": "/", "tag": "nivel5", "importante": True}))
    vistos = set(est.get("vistos", []))
    return [a for a in avisos if a[0] not in vistos]


def destacado(d):
    """Lo más fuerte del seguimiento prioritario (en español), para el modo viaje cuando la ruta está tranquila."""
    tm = [t for t in ((d.get("seguimiento") or {}).get("temporales") or []) if t.get("es")]   # solo en español
    if tm:
        h = (tm[0].get("historias") or [{}])[0]
        try: m = int(datetime.fromisoformat(h.get("h", "")).timestamp() // 60)
        except Exception: m = 0
        return ["prioridad", tm[0]["titulo"][:150], m, tm[0].get("medios", 1)]
    c = (d.get("seguimiento") or {}).get("cuba") or {}
    hs = [h for h in c.get("historias", []) if re.search(r"[áéíóúñ¿¡]|\b(de|la|el|en|los|las|que)\b", h["t"])]
    hs.sort(key=lambda h: (h.get("g", 1), h.get("h", "")), reverse=True)
    if not hs: return None
    h = hs[0]
    try: m = int(datetime.fromisoformat(h["h"]).timestamp() // 60)
    except Exception: m = 0
    return [c.get("titulo", "Cuba y EE. UU."), h["t"][:150], m, h.get("m", 1)]


def marcar_seguimiento(d, est, nuevos):
    """Recuerda qué se avisó del seguimiento y las categorías actuales de los embalses (para avisar solo cambios)."""
    est = dict(est)
    for _, p in nuevos:
        if p.get("_seg", (None,))[0] == "cuba":
            est["seg_cuba"] = (est.get("seg_cuba", []) + [p["_seg"][1]])[-80:]; est["seg_cuba_t"] = time.time()
            est["seg_cuba_tk"] = (est.get("seg_cuba_tk", []) + [p.get("_segtk", [])])[-40:]
        if p.get("_seg", (None,))[0] == "cuba-av":
            est["seg_cuba_av"] = p["_seg"][1]; est["seg_cuba_av_t"] = time.time()
        if p.get("_temp"):
            est["seg_temp_t"] = time.time()
        if p.get("_rac"):
            est.setdefault("seg_emb_rac", {})[p["_rac"]] = time.time()
    crit = ((d.get("seguimiento") or {}).get("embalses") or {}).get("criticos", [])
    est["seg_emb"] = {**est.get("seg_emb", {}), **{f["nombre"]: f["categoria"] for f in crit}}
    return est


# ---------------- Modo viaje ----------------
# Cada aviso lleva, además de su texto normal, lo grave por país (público, igual para todos). Si la persona tiene un
# viaje guardado en su teléfono, el teléfono arma con esto un aviso de su ruta en vez del general. El sitio no sabe
# quién viaja ni a dónde: el viaje nunca sale del teléfono.
MAX_VIAJE = 2900   # bytes: un aviso del navegador no puede pasar de ~4 KB
_PRIORIDAD = ["Cuba", "Jamaica", "Bahamas", "República Dominicana", "Haití", "México", "Islas Caimán", "Islas Vírgenes", "Islas Vírgenes Británicas",
              "San Martín", "Antigua", "San Cristóbal y Nieves", "Santa Lucía", "Barbados", "Dominica", "Martinica", "Guadalupe", "Granada",
              "Aruba", "Curazao", "Bonaire", "Belice", "Honduras", "Turcas y Caicos", "Bermudas", "Estados Unidos", "Florida", "Nueva York",
              "Texas", "España", "Italia", "Francia", "Reino Unido", "Portugal", "Grecia", "Alemania", "Colombia", "Panamá", "Costa Rica"]

def bloque_viaje(d, presupuesto=MAX_VIAJE):
    v = (d.get("viaje") or {}).get("p") or {}
    def ep(iso):
        try: return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() // 60)
        except Exception: return 0
    filas = []
    for pais, x in v.items():
        it = [[t[:95], ep(h), 0, 3] for t, h in (x.get("d") or [])[:1]] + [[t[:95], ep(h), m, g] for t, h, m, g in (x.get("n") or [])[:2]]
        a = x.get("a") or []
        # la alerta del Departamento de Estado solo cuenta si es nivel 3-4 o cambió en la última semana
        if a and not (a[0] >= 3 or (a[1] and (datetime.now(timezone.utc).date() - datetime.fromisoformat(a[1]).date()).days <= 7)): a = []
        if not it and not a: continue
        # primero los destinos de viaje habituales desde PR; luego el resto del mundo por gravedad
        pri = (1000 - _PRIORIDAD.index(pais) if pais in _PRIORIDAD else 0) + (3 if x.get("d") else max([g for *_, g in it] or [0])) * 100
        filas.append((pri, pais, {"i": it[:2], "c": x.get("c") or [0, 0], "a": a}))
    out, tam = {}, 2
    for _, pais, x in sorted(filas, key=lambda f: -f[0]):
        if not x["i"]: x.pop("i"); x.pop("c")
        if not x["a"]: x.pop("a", None)
        n = len(json.dumps({pais: x}, ensure_ascii=False).encode())
        if tam + n > presupuesto: continue
        out[pais] = x; tam += n
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--simular", action="store_true"); a = ap.parse_args()
    d = json.load(open(os.path.join(AQUI, "docs", "estado.json")))
    kv = KV()
    priv = claves_vapid(kv, crear=not a.simular)
    est = json.load(open(ESTADO_AV)) if os.path.exists(ESTADO_AV) else {}
    nuevos = decidir(d, est)
    if not est:   # primera vez: no avisar de lo que ya estaba pasando
        print(f"Primera corrida: {len(nuevos)} aviso(s) ya existentes quedan marcados como vistos.")
        if not a.simular:
            guardar({"vistos": [i for i, _ in nuevos][-300:], "desde": time.time(),
                     "historias": [p["_tokens"] for _, p in nuevos if p.get("_tokens")]})
        return
    if not nuevos:
        est2 = marcar_seguimiento(d, est, [])
        if est2 != est and not a.simular: guardar(est2)
        print("Sin avisos nuevos."); return
    for i, p in nuevos: print("Aviso:", p["titulo"], "|", p["cuerpo"])
    if a.simular: return
    from pywebpush import webpush, WebPushException
    subs = suscripciones(kv)
    enviados = borrados = 0
    nivel = int(d.get("nivel") or 0)
    for _, p in nuevos[:MAX_POR_CORRIDA]:
        cl = (d.get("viaje") or {}).get("clima") or {}
        base = {**{k: v for k, v in p.items() if not k.startswith("_")}, "pr": f"Nivel {min(nivel, 5)}: {NIVTXT[min(nivel, 5)]}"}
        if cl.get("w"): base.update({"w": cl["w"], "wv": cl.get("v", "")})   # tiempo y oleaje de los lugares del modo viaje
        fx = destacado(d)
        if fx: base["vx"] = fx   # lo más fuerte de la región, para viajeros cuyo destino no tiene nada grave
        datos = json.dumps({**base, "v": bloque_viaje(d, 3800 - len(json.dumps(base, ensure_ascii=False).encode()))}, ensure_ascii=False)
        for clave, sub in subs:
            try:
                webpush(sub, datos, vapid_private_key=priv, vapid_claims={"sub": CONTACTO},
                        ttl=6 * 3600, headers={"Urgency": "high" if p.get("importante") else "normal"}, timeout=20)
                enviados += 1
            except WebPushException as e:
                code = getattr(e.response, "status_code", None)
                if code in (404, 410):   # la persona desactivó los avisos o desinstaló
                    requests.delete(kv.url + requests.utils.quote(clave, safe=""), headers=kv.h, timeout=30); borrados += 1
                    subs = [s for s in subs if s[0] != clave]
                else:
                    print("  ! envío:", code, str(e)[:120])
            except Exception as e:
                print("  ! envío:", str(e)[:120])
    est = marcar_seguimiento(d, est, nuevos)
    vistos = (est.get("vistos", []) + [i for i, _ in nuevos])[-300:]
    historias = (est.get("historias", []) + [p["_tokens"] for _, p in nuevos if p.get("_tokens")])[-60:]
    guardar({**est, "vistos": vistos, "historias": historias, "ultimo": time.time()})
    print(f"{len(nuevos)} aviso(s) · {enviados} notificaciones enviadas a {len(subs)} dispositivo(s) · {borrados} suscripciones vencidas borradas.")


if __name__ == "__main__":
    main()
