#!/usr/bin/env python3
"""
CENTINELA FAMILIAR
Monitor de riesgos de gran escala que pueden cortar las comunicaciones.

Lee fuentes abiertas -> calcula nivel de riesgo -> publica:
  docs/pulso.json    (nivel + hora; lo lee el Atajo y los motores de respaldo)
  docs/estado.enc    (todo el detalle, CIFRADO si existe FAMILY_KEY)
  docs/status.json   (solo si NO hay FAMILY_KEY)
  docs/feed.xml      (RSS)
  docs/alerta.txt    (texto plano, respaldo mínimo)
  docs/index.html    (panel)
y envía notificación push (ntfy) y Telegram (opcional). Todo gratis.
cuando el nivel alcanza el umbral configurado.

Uso:  python monitor.py            (ejecución normal)
      python monitor.py --dry-run  (no envía notificaciones)
      python monitor.py --test-alert (envía una alerta de prueba)
"""
import os, sys, json, math, time, hashlib, html, re, csv, io
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta, date
from email.utils import format_datetime, parsedate_to_datetime
import requests, yaml

BASE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.join(BASE, "docs")
STATE_FILE = os.path.join(BASE, "state.json")
# Las órbitas crudas (TLE) no se publican en el repo: se guardan en privado/ (caché de GitHub Actions)
TLE_FILE = os.path.join(BASE, "privado", "tle_cache.json")
UA = {"User-Agent": "CentinelaFamiliar/1.0 (uso privado no comercial)"}
TIMEOUT = 20

NIVELES = ["NORMAL", "VIGILANCIA", "ELEVADO", "ALTO", "CRÍTICO", "RIESGO GLOBAL"]
EMOJI = ["🟢", "🔵", "🟡", "🟠", "🔴", "⚫"]
CFG = yaml.safe_load(open(os.path.join(BASE, "config.yaml"), encoding="utf-8"))
# Datos sensibles: vienen de Secrets/.env, nunca del repositorio público.
#   ZONAS_FAMILIA = [{"nombre":"Base","lat":18.2,"lon":-66.5,"radio_km":600}, ...]
#   PAISES_FAMILIA = PR,US
if os.getenv("ZONAS_FAMILIA"):
    CFG["zonas_familia"] = json.loads(os.getenv("ZONAS_FAMILIA"))
if os.getenv("PAISES_FAMILIA"):
    CFG["paises_familia"] = [c.strip().upper() for c in os.getenv("PAISES_FAMILIA").split(",") if c.strip()]
CLAVE = os.getenv("FAMILY_KEY", "")   # si existe, todo lo público se publica CIFRADO
NOW = datetime.now(timezone.utc)


# ------------------------------------------------------------------ util
def get(url, **kw):
    r = requests.get(url, headers=UA, timeout=TIMEOUT, **kw)
    r.raise_for_status()
    return r

def km(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2 +
         math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2)
    return 12742 * math.asin(math.sqrt(a))

def zona_cercana(lat, lon):
    for z in CFG.get("zonas_familia", []):
        d = km(lat, lon, z["lat"], z["lon"])
        if d <= z["radio_km"]:
            return z["nombre"], round(d)
    return None, None

def senal(fuente, categoria, nivel, titulo, detalle="", lat=None, lon=None,
          url="", clave=None, alcance="global", seccion="infra"):
    nivel = max(0, min(4, int(nivel)))   # el nivel 5 solo lo declara evaluar()
    return {
        "id": hashlib.sha1((clave or f"{fuente}|{titulo}").encode()).hexdigest()[:12],
        "fuente": fuente, "categoria": categoria, "nivel": nivel,
        "nivel_txt": NIVELES[nivel], "titulo": titulo, "detalle": detalle,
        "lat": lat, "lon": lon, "url": url, "alcance": alcance, "seccion": seccion,
        "hora_utc": NOW.isoformat(timespec="seconds"),
    }


# ------------------------------------------------------------------ fuentes
# Enfoque: PUERTO RICO + ESTADOS UNIDOS + amenazas a NORTEAMÉRICA +
# actividad MILITAR en el CARIBE. Lo global solo entra si afecta aquí.
TITULARES = []        # titulares en vivo para el panel (tipo RSS)
AVIONES = []          # aeronaves militares con transpondedor sobre el Caribe
ESTADO_REF = {}       # estado persistente (lo llena main) para líneas base

CARIBE = (8.0, 28.0, -90.0, -58.0)          # lat_min, lat_max, lon_min, lon_max
PR_CAJA = (16.5, 20.5, -68.5, -64.0)        # PR + Islas Vírgenes + Pasaje de la Mona

def en_caja(lat, lon, c):
    return lat is not None and lon is not None and c[0] <= lat <= c[1] and c[2] <= lon <= c[3]

def nws(params):
    h = dict(UA); h["Accept"] = "application/geo+json"
    r = requests.get("https://api.weather.gov/alerts/active", params=params, headers=h, timeout=TIMEOUT)
    r.raise_for_status(); return r.json().get("features", [])

def f_nws_pr():
    """Alertas OFICIALES del Servicio Nacional de Meteorología para PR e Islas Vírgenes."""
    out = []
    mapa = {"Extreme": 3, "Severe": 2, "Moderate": 1}
    criticos = ("Hurricane Warning", "Tsunami Warning", "Civil Danger", "Civil Emergency",
                "Nuclear", "Radiological", "Shelter In Place", "Evacuation", "Extreme Wind")
    vistos = set()
    for area in ("PR", "VI"):
        for f in nws({"area": area}):
            p = f["properties"]
            if p["event"] in vistos: continue
            vistos.add(p["event"])
            if not any(c in p["event"] for c in criticos): continue   # clima/mareas no cuentan
            n = 3
            if "Tsunami Warning" in p["event"] or "Hurricane Warning" in p["event"]: n = 4
            if n == 0: continue
            out.append(senal("NWS (oficial)", "Alerta oficial", n, f"{p['event']} — {area}",
                             (p.get("headline") or "")[:300], url="https://www.weather.gov/sju/",
                             clave=f"nws-{p['id']}", alcance="familia", seccion="pr"))
    return out

def f_nws_nacional():
    """Alertas EXTREMAS en todo EE. UU. y alertas civiles/nucleares (cualquier severidad)."""
    out = []
    civiles = ("Civil Danger Warning", "Civil Emergency Message", "Nuclear Power Plant Warning",
               "Radiological Hazard Warning", "Shelter In Place Warning", "Evacuation Immediate",
               "Law Enforcement Warning", "Hazardous Materials Warning")
    extremas = []   # el clima extremo no cuenta; solo alertas civiles/nucleares
    civ = [f for f in nws({"event": ",".join(civiles)})] if True else []
    for f in civ:
        p = f["properties"]
        out.append(senal("NWS (oficial)", "Alerta civil EE. UU.", 3, f"{p['event']}: {p.get('areaDesc','')[:80]}",
                         (p.get("headline") or "")[:300], url="https://alerts.weather.gov/",
                         clave=f"nwsciv-{p['id']}", seccion="eeuu"))
    eventos = {}
    for f in extremas:
        p = f["properties"]; eventos.setdefault(p["event"], []).append(p.get("areaDesc", ""))
    graves = ("Hurricane", "Tsunami", "Extreme Wind", "Storm Surge", "Tornado Emergency")
    for ev, areas in eventos.items():
        n = 1 if len(areas) < 5 else 2
        if any(g in ev for g in graves): n = 3 if len(areas) >= 3 else 2
        out.append(senal("NWS (oficial)", "Alerta extrema EE. UU.", n, f"{ev} — {len(areas)} zona(s) en EE. UU.",
                         "; ".join(areas)[:300], url="https://alerts.weather.gov/",
                         clave=f"nwsext-{ev}-{NOW:%Y%m%d}", seccion="eeuu"))
    return out

def f_huracanes():
    """Centro Nacional de Huracanes (Atlántico): sistemas activos y menciones de PR."""
    out = []
    x = ET.fromstring(get("https://www.nhc.noaa.gov/index-at.xml").content)
    for it in x.iter("item"):
        t = it.findtext("title", ""); d = it.findtext("description", "") or ""
        if not any(k in t for k in ("Advisory", "Summary for", "Watch", "Warning")): continue
        pr = "Puerto Rico" in d or "Puerto Rico" in t or "Virgin Islands" in d
        if not pr: continue
        n = 2
        if pr and ("Hurricane Warning" in d or "Hurricane Warning" in t): n = 4
        out.append(senal("NHC", "Huracán", n, t[:140], ("Menciona a Puerto Rico. " if pr else "") +
                         re.sub("<[^>]+>", " ", d)[:250], url=it.findtext("link", ""),
                         clave=f"nhc-{t}", alcance="familia" if pr else "global", seccion="pr" if pr else "infra"))
    return out

def f_tsunami():
    """Centro Nacional de Alerta de Tsunamis (cubre PR e Islas Vírgenes)."""
    out = []
    ns = {"a": "http://www.w3.org/2005/Atom", "geo": "http://www.w3.org/2003/01/geo/wgs84_pos#"}
    x = ET.fromstring(get("https://www.tsunami.gov/events/xml/PAAQAtom.xml").content)
    for e in x.findall("a:entry", ns):
        t = e.findtext("a:title", "", ns); sm = e.find("a:summary", ns)
        s = " ".join(sm.itertext()) if sm is not None else ""
        upd = e.findtext("a:updated", "", ns)
        try:
            if (NOW - datetime.fromisoformat(upd.replace("Z", "+00:00"))).total_seconds() > 86400: continue
        except ValueError:
            pass
        txt = (t + " " + s)
        cat = (re.search(r"Category:\s*([A-Za-z]+)", s) or [None, ""])[1].lower()
        n = 4 if cat in ("warning", "threat") else 3 if cat == "advisory" else 2 if cat == "watch" else 0
        if not n: continue
        cerca = any(k in txt for k in ("Puerto Rico", "Virgin Islands", "Caribbean"))
        try:
            la, lo = float(e.findtext("geo:lat", "", ns)), float(e.findtext("geo:long", "", ns))
        except ValueError:
            la = lo = None
        sg = senal("NTWC Tsunami", "Tsunami", n if cerca else max(1, n - 2), t[:140],
                   re.sub("<[^>]+>", " ", s)[:250], lat=la, lon=lo, url="https://www.tsunami.gov/",
                   clave=f"tsu-{t}-{upd}", alcance="familia" if cerca else "global",
                   seccion="pr" if cerca else "eeuu")
        mg = re.search(r"Magnitude:\s*</strong>\s*([\d.]+)", s) or re.search(r"Magnitude:\s*([\d.]+)", re.sub("<[^>]+>", " ", s))
        sg["mag"] = float(mg.group(1)) if mg else None
        sg["lugar"] = t[:140]
        out.append(sg)
    return out

# Puntos de PR para medir qué tan lejos está un sismo (oeste, norte, sur, este, islas)
PR_PUNTOS = [(18.20, -67.14), (18.47, -66.10), (18.01, -66.61), (18.33, -65.65), (18.12, -65.44), (18.31, -65.30), (18.09, -67.94)]
def _dist_pr_km(lat, lon):
    import math
    def d(a, b):
        la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
        h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
        return 6371 * 2 * math.asin(math.sqrt(h))
    return min(d((lat, lon), p) for p in PR_PUNTOS)
def _afecta_pr(lat, lon, mag):
    """Sismos de nuestra zona o que pueden afectarnos: cerca de PR, o grandes en el Caribe/Atlántico (posible tsunami)."""
    km = _dist_pr_km(lat, lon); mag = mag or 0
    return (km <= 100 or (mag >= 4.5 and km <= 400) or (mag >= 6.0 and km <= 1200)
            or (mag >= 7.0 and 0 <= lat <= 45 and -95 <= lon <= -10))

def f_sismos():
    """USGS: sismos de las últimas 24 h que pueden afectar a PR (cerca de la isla, o grandes en el Caribe/Atlántico)."""
    out = []
    ini = (NOW - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%S")
    q = "https://earthquake.usgs.gov/fdsnws/event/1/query"
    feats = get(q, params={"format": "geojson", "starttime": ini, "minmagnitude": 4.5,
                           "minlatitude": 0, "maxlatitude": 45, "minlongitude": -95, "maxlongitude": -10}).json()["features"]
    pr = [f for f in feats if _afecta_pr(f["geometry"]["coordinates"][1], f["geometry"]["coordinates"][0], f["properties"].get("mag"))]
    us = []
    for f, sec in [(f, "pr") for f in pr] + [(f, "eeuu") for f in us]:
        p = f["properties"]; lon, lat = f["geometry"]["coordinates"][:2]; m = p.get("mag") or 0
        n = 1 if m < 5.5 else 2 if m < 6.5 else 3 if m < 7.3 else 4
        if p.get("tsunami"): n = min(4, n + 1)
        out.append(senal("USGS", "Sismo", n, f"Sismo M{m:.1f} — {p.get('place')}",
                         "Bandera de tsunami USGS." if p.get("tsunami") else f"Profundidad {f['geometry']['coordinates'][2]:.0f} km",
                         lat, lon, p.get("url", ""), clave=f["id"], alcance="familia", seccion=sec))
    return out

def f_clima_espacial():
    """NOAA SWPC: tormentas que degradan GPS, satélites, radio HF y red eléctrica en EE. UU."""
    out = []
    d = get("https://services.swpc.noaa.gov/products/noaa-scales.json").json()
    act = d["0"]
    g = int(act["G"]["Scale"] or 0); r = int(act["R"]["Scale"] or 0)
    m = {3: 2, 4: 3, 5: 4}
    if g >= 3:
        out.append(senal("NOAA SWPC", "Clima espacial", m[g], f"Tormenta geomagnética G{g} ({act['G']['Text']})",
                         "Puede degradar GPS, satélites, radio y red eléctrica.", url="https://www.swpc.noaa.gov/",
                         clave=f"swpc-G{g}-{act['DateStamp']}", seccion="infra"))
    if r >= 3:
        out.append(senal("NOAA SWPC", "Clima espacial", m[r], f"Apagón de radio R{r} ({act['R']['Text']})",
                         "Afecta radio HF y navegación en el lado diurno.", url="https://www.swpc.noaa.gov/",
                         clave=f"swpc-R{r}-{act['DateStamp']}", seccion="infra"))
    for k in ("1", "2", "3"):
        gf = d.get(k, {}).get("G", {}).get("Scale")
        if gf and int(gf) >= 4:
            out.append(senal("NOAA SWPC", "Clima espacial", 2, f"Pronóstico: tormenta G{gf} el {d[k]['DateStamp']}",
                             url="https://www.swpc.noaa.gov/", clave=f"swpc-f{gf}-{d[k]['DateStamp']}", seccion="infra"))
    return out

def f_ioda():
    """IODA: caídas de internet a nivel país SOLO para PR, EE. UU. e Islas Vírgenes."""
    out = []
    until = int(time.time()); frm = until - 3 * 3600
    fam = set(CFG.get("paises_familia") or ["PR", "US"]) | {"PR", "US", "VI"}
    d = get("https://api.ioda.inetintel.cc.gatech.edu/v2/outages/alerts",
            params={"from": frm, "until": until, "entityType": "country", "limit": 500}).json()
    # BGP y ping son las mediciones firmes; el telescopio merit-nt da muchas falsas caídas y solo cuenta si otra lo confirma
    peor, tele = {}, {}
    for a in d.get("data") or []:
        e = a["entity"]
        if e["code"] not in fam or a.get("level") not in ("critical", "warning"): continue
        hv = a.get("historyValue") or 0; v = a.get("value") or 0
        caida = (1 - v / hv) * 100 if hv else 0
        dst = tele if a.get("datasource") == "merit-nt" else peor
        if caida > dst.get(e["code"], (0,))[0]:
            dst[e["code"]] = (caida, e["name"], a.get("datasource"))
    ESTADO_REF["_ioda_pr_caida"] = peor.get("PR", (0,))[0]
    for code, (caida, nombre) in {c: (v[0], v[1]) for c, v in tele.items() if c not in peor}.items():
        if caida >= 20:
            print(f"  IODA {code}: merit-nt marca -{caida:.0f}% pero BGP y ping no lo confirman; no cuenta")
    for code, (caida, nombre, src) in peor.items():
        if caida < 3: continue
        n = 1 if caida < 8 else 2 if caida < 20 else 3 if caida < 50 else 4
        out.append(senal("IODA", "Internet", n, f"Caída de internet en {nombre}: -{caida:.0f}% ({src})",
                         "Medido por IODA (Georgia Tech) en las últimas 3 h.",
                         url=f"https://ioda.inetintel.cc.gatech.edu/country/{code}",
                         clave=f"ioda-{code}-{NOW:%Y%m%d%H}", alcance="familia",
                         seccion="pr" if code in ("PR", "VI") else "eeuu"))
    return out

def f_apple():
    """iMessage, FaceTime, Find My: los canales que usa la familia."""
    out = []
    t = get("https://www.apple.com/support/systemstatus/data/system_status_en_US.js").text
    d = json.loads(t[t.find("{"): t.rfind("}") + 1])
    crit = set(CFG.get("apple_criticos", ["iMessage", "FaceTime", "Find My"]))
    for s in d.get("services", []):
        if s["serviceName"] not in crit: continue
        for ev in s.get("events", []):
            if ev.get("eventStatus") != "ongoing": continue
            n = 3 if ev.get("statusType") == "Outage" else 2
            out.append(senal("Apple", "Canal familiar", n, f"{s['serviceName']}: {ev.get('statusType')}",
                             ev.get("message", "")[:300], url="https://www.apple.com/support/systemstatus/",
                             clave=f"apple-{ev.get('messageId')}", alcance="familia", seccion="eeuu"))
    return out

def f_pizzint():
    """PizzINT: índice de actividad nocturna cerca del Pentágono (señal blanda, no oficial)."""
    out = []
    d = get("https://www.pizzint.watch/api/dashboard-data").json()
    lvl = int(d.get("defcon_level") or 5)
    mapa = {5: 0, 4: 1, 3: 2, 2: 2, 1: 3}
    det = (d.get("defcon_details") or {}).get("reason", "")
    n = mapa.get(lvl, 0)
    if d.get("has_active_spikes"): n = max(n, 1)
    if n:
        out.append(senal("PizzINT", "Indicador Pentágono", n, f"PizzINT nivel {lvl} — {d.get('active_spikes', 0)} pico(s) activos",
                         f"Señal no oficial; solo cuenta junto a otras. {det}", url="https://www.pizzint.watch/",
                         clave=f"pizz-{lvl}-{NOW:%Y%m%d%H}", seccion="amenazas"))
    return out

DEFCON_EST = {}
_COMANDOS = ["NORTHCOM", "SOUTHCOM", "CYBERCOM", "SPACECOM", "STRATCOM", "CENTCOM", "EUCOM", "INDOPACOM",
             "AFRICOM", "SOCOM", "TRANSCOM", "BIOCOM", "DISASTERCOM", "FINCOM"]
def f_defconlevel():
    """defconlevel.com: estimación OSINT (NO oficial) de DEFCON, riesgo nuclear y alertas por comando.
    Se lee como máximo 1 vez por hora y cuenta solo como medidor (no dispara alertas por sí sola)."""
    cache = ESTADO_REF.setdefault("defcon_cache", {})
    if cache.get("t") and cache.get("d", {}).get("comandos") and (NOW - datetime.fromisoformat(cache["t"])).total_seconds() < 3600:
        DEFCON_EST.update(cache["d"])
    else:
        h = get("https://www.defconlevel.com/current-level").text
        _raw = h
        h = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", h)
        t = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)))
        m = re.search(r"Current DEFCON.{0,120}?DEFCON\s*([1-5])", t, re.I) or re.search(r"\bDEFCON\s*([1-5])\b", t)
        if not m: raise RuntimeError("no se encontró el nivel DEFCON en la página")
        d = {"defcon": int(m.group(1))}
        cw = re.search(r"\bDEFCON\s*%s\b.{0,60}?\b([A-Z]{4,}(?: [A-Z]{4,})?)\b" % d["defcon"], t)
        if cw and cw.group(1) not in ("OSINT", "DEFCON", "NUCLEAR", "ESTIMATE"): d["codigo"] = cw.group(1).title()
        n = re.search(r"\bNUCLEAR\s*([1-5])\b", t)
        if n: d["nuclear"] = int(n.group(1))
        d["comandos"] = {}
        for c, v in re.findall(r'(?:title|alt)="([A-Z]{4,12}) Readiness Alert: ([1-5])', _raw):
            d["comandos"].setdefault("INDOPACOM" if c == "USPACOM" else c, int(v))
        dr = re.search(r"Primary driver\s*:?\s*(.{5,140}?)(?=\s+(?:Oil|Market|Last 24|Gold|Updated|\$)|$)", t, re.I)
        if dr: d["motivo"] = dr.group(1).strip(" :-–")
        cats = {}
        for k, es in (("Military", "Militar"), ("Cyber", "Ciber"), ("Terrorism", "Terrorismo"), ("Diplomatic", "Diplomático"), ("Space security", "Espacio")):
            mk = re.search(r"\b%s\s*:?\s*(\d{1,3})\b" % k, t)
            if mk: cats[es] = int(mk.group(1))
        d["ult_24h"] = cats
        ch = re.search(r"(?:Estimate last changed|last changed)\s*:?\s*([A-Z][a-z]{2,8}\.? \d{1,2},? \d{4})", t)
        if ch: d["cambio"] = ch.group(1)
        d["leido_utc"] = NOW.isoformat(timespec="minutes")
        print("  defconlevel:", {k: v for k, v in d.items() if k != "comandos"}, "comandos:", len(d["comandos"]))
        cache.update({"t": NOW.isoformat(timespec="minutes"), "d": d})
        DEFCON_EST.update(d)
    d = DEFCON_EST
    # DEFCON 5→0, 4→0, 3→1, 2/1→2 (tope 2: es una estimación no oficial)
    n = {5: 0, 4: 0, 3: 1, 2: 2, 1: 2}[d["defcon"]]
    out = []
    if False and n:      # se muestra solo en la sección "Más" del panel (no es oficial; no sube alertas)
        out.append(senal("Medidor DEFCON (OSINT, no oficial)", "Estimación DEFCON", n,
                         f"Estimación OSINT: DEFCON {d['defcon']}" + (f" · nuclear {d['nuclear']}" if d.get("nuclear") else ""),
                         (d.get("motivo") or "") + " — estimación de un sitio privado, no es el nivel oficial.",
                         url="https://www.defconlevel.com/current-level", clave=f"defcon-{d['defcon']}-{d.get('nuclear')}",
                         seccion="amenazas"))
    return out

# Aeronaves de interés (códigos ICAO de tipo)
TIPOS_CLAVE = {"E6": "E-6B Mercury (mando nuclear)", "E3TF": "E-3 AWACS", "E3CF": "E-3 AWACS",
               "R135": "RC-135 (reconocimiento)", "P8": "P-8 Poseidon (patrulla marítima)",
               "K35R": "KC-135 (reabastecimiento)", "KC46": "KC-46 (reabastecimiento)",
               "E2": "E-2 Hawkeye (portaaviones)", "C17": "C-17 (transporte)", "C5M": "C-5 (transporte)",
               "B52": "B-52", "B1": "B-1", "F35": "F-35", "FA18": "F/A-18 (portaaviones)",
               "MQ9": "MQ-9 Reaper", "Q4": "RQ-4 Global Hawk", "E8": "E-8 JSTARS", "V22": "V-22 Osprey"}

def f_militar_caribe():
    """ADS-B (adsb.lol): aeronaves militares con transpondedor sobre el Caribe vs. su promedio."""
    out = []
    d = get("https://api.adsb.lol/v2/mil").json()
    car = [a for a in d.get("ac", []) if en_caja(a.get("lat"), a.get("lon"), CARIBE)]
    for a in car:
        AVIONES.append({"callsign": (a.get("flight") or "").strip() or a.get("r") or a.get("hex"),
                        "tipo": a.get("t") or "?", "desc": TIPOS_CLAVE.get(a.get("t") or "", ""),
                        "lat": round(a["lat"], 2), "lon": round(a["lon"], 2),
                        "alt": a.get("alt_baro"), "cerca_pr": en_caja(a["lat"], a["lon"], PR_CAJA)})
    hist = ESTADO_REF.setdefault("mil_caribe", [])
    hist.append(len(car)); del hist[:-96]                 # ~24 h de corridas cada 15 min
    base = sorted(hist[:-1])[len(hist[:-1]) // 2] if len(hist) > 8 else None
    clave_t = [a for a in AVIONES if a["desc"]]
    det = ", ".join(sorted({f"{a['desc']}" for a in clave_t}))[:250]
    n = 0
    if base is not None and len(car) >= 6 and len(car) >= 2.5 * max(base, 1): n = 2
    elif len(car) >= 4: n = 1
    if any(a["tipo"] in ("E6", "E3TF", "E3CF", "R135", "B52", "B1") for a in AVIONES): n = max(n, 1)
    if n or car:
        out.append(senal("ADS-B (adsb.lol)", "Militar Caribe", n,
                         f"{len(car)} aeronave(s) militar(es) visibles sobre el Caribe" +
                         (f" (promedio {base})" if base is not None else ""),
                         det or "Solo aeronaves con transpondedor encendido; muchas vuelan sin él.",
                         url="https://adsb.lol/?mil", clave=f"mil-{NOW:%Y%m%d%H}", seccion="militar"))
    return out

def noticias(consultas, horas, seccion, categoria, peso_max=2, umbral=2):
    """Busca en los RSS directos de los medios. Solo cuenta artículos de las últimas `horas`. Guarda titulares."""
    out = []
    for c in consultas:
        q, idioma, etiqueta = c[:3]
        sec = c[3] if len(c) > 3 else seccion
        es = idioma == "es"
        try:
            arts = _rss(q, idioma)
        except Exception as e:
            print("  ! noticias", q, e); continue
        recientes = [(x["t"], x["titulo"], x["url"]) for x in arts if (NOW - x["t"]).total_seconds() <= horas * 3600]
        recientes.sort(reverse=True)
        for t, tit, link in recientes[:4]:
            TITULARES.append({"hora_utc": t.isoformat(timespec="minutes"), "titulo": tit[:200],
                              "url": link, "seccion": sec, "tema": etiqueta})
        if len(recientes) >= umbral:
            n = 1 if len(recientes) < umbral * 3 else min(peso_max, 2)
            out.append(senal("Prensa (sin verificar)", categoria, n,
                             f"{etiqueta}: {len(recientes)} noticia(s) en {horas} h",
                             recientes[0][1][:200], url=recientes[0][2],
                             clave=f"news-{q}-{NOW:%Y%m%d}", seccion=sec))
        time.sleep(0.7)
    return out

def f_noticias_comunicaciones():
    return noticias([
        ('Puerto Rico ("sin servicio" OR avería OR interrupción) (Claro OR Liberty OR "T-Mobile" OR AT&T OR internet OR celular)', "es", "Averías telecom PR"),
        ('Puerto Rico (apagón OR "relevo de carga") LUMA', "es", "Apagones PR (LUMA)"),
        ('("AT&T outage" OR "Verizon outage" OR "T-Mobile outage")', "en", "Caídas de celulares EE. UU.", "eeuu"),
        ('("911 outage" OR "nationwide cell outage" OR "internet outage" United States)', "en", "Caídas 911 / internet EE. UU.", "eeuu"),
        ('(cyberattack OR hack) (telecom OR "power grid") "United States"', "en", "Ciberataques a telecom/red eléctrica", "eeuu"),
        ('("undersea cable" OR "submarine cable") (Caribbean OR "Puerto Rico" OR "United States") damaged', "en", "Cables submarinos"),
    ], horas=6, seccion="pr", categoria="Comunicaciones (prensa)")

def f_noticias_amenazas():
    return noticias([
        ('(ICBM OR "missile launch" OR "missile test") ("United States" OR "North America" OR NORAD)', "en", "Misiles / ICBM"),
        ('NORAD (intercept OR alert OR scramble)', "en", "NORAD"),
        ('("homeland" OR "United States") ("nuclear threat" OR "imminent attack" OR "terror alert")', "en", "Amenazas a EE. UU."),
        ('("Emergency Alert System" OR "Presidential Alert" OR "national emergency") United States', "en", "Alertas nacionales"),
    ], horas=6, seccion="amenazas", categoria="Amenaza Norteamérica (prensa)")

def f_noticias_militar():
    return noticias([
        ('(Navy OR warship OR "aircraft carrier" OR destroyer OR "amphibious") (Caribbean OR "Puerto Rico")', "en", "Movimiento naval Caribe"),
        ('(Venezuela OR Cuba) (military OR warships OR navy OR strike) Caribbean', "en", "Venezuela / Cuba"),
        ('("Roosevelt Roads" OR "Fuerte Buchanan" OR "Guardia Nacional") Puerto Rico militares', "es", "Militares en PR"),
        ('(Russian OR Chinese) (warships OR submarine OR navy) (Cuba OR Caribbean OR Venezuela)', "en", "Rusia / China en el Caribe"),
    ], horas=12, seccion="militar", categoria="Militar Caribe (prensa)", umbral=3)

def f_gpsjam():
    """GPSJam: interferencia GPS solo en el Caribe / cerca de PR."""
    out = []
    import h3
    dia = get("https://gpsjam.org/data/manifest.csv").text.strip().splitlines()[-1].split(",")[0]
    malos = []
    for r in csv.DictReader(io.StringIO(get(f"https://gpsjam.org/data/{dia}-h3_4.csv").text)):
        g = int(r["count_good_aircraft"]); b = int(r["count_bad_aircraft"])
        if g + b >= 5 and b / (g + b) > 0.10:
            lat, lon = h3.cell_to_latlng(r["hex"])
            if en_caja(lat, lon, CARIBE): malos.append((lat, lon))
    if malos:
        cerca = [m for m in malos if en_caja(m[0], m[1], PR_CAJA)]
        out.append(senal("GPSJam", "GPS/GNSS", 2 if cerca else 1,
                         f"Interferencia GPS en {len(malos)} zona(s) del Caribe ({dia})" + (" — incluye PR" if cerca else ""),
                         "Puede indicar guerra electrónica o interferencia.", url=f"https://gpsjam.org/?date={dia}",
                         clave=f"gpsjam-car-{dia}", seccion="militar"))
    return out

# ------------------------------------------------------------------ noticieros de Puerto Rico (RSS abiertos)
PR_FEEDS = [
    ("El Nuevo Día", "https://www.elnuevodia.com/arc/outboundfeeds/rss/?outputType=xml"),
    ("Primera Hora", "https://www.primerahora.com/arc/outboundfeeds/rss/?outputType=xml"),
    ("Metro PR", "https://www.metro.pr/arc/outboundfeeds/rss/?outputType=xml"),
    ("NotiCel", "https://www.noticel.com/arc/outboundfeeds/rss/?outputType=xml"),
    ("El Vocero", "https://www.elvocero.com/search/?f=rss&t=article&l=50&s=start_time&sd=desc"),
    ("The Weekly Journal", "https://www.theweeklyjournal.com/search/?f=rss&t=article&l=50&s=start_time&sd=desc"),
    ("Telemundo PR", "https://www.telemundopr.com/feed/"),
    ("Centro de Periodismo Investigativo", "https://periodismoinvestigativo.com/feed/"),
    ("NotiUno", "https://www.notiuno.com/feed/"),
    ("Radio Isla", "https://radioisla.tv/feed/"),
    ("Es Noticia", "https://esnoticiapr.com/feed/"),
]
_SITIOS_PR = ("elnuevodia.com", "primerahora.com", "noticel.com", "elvocero.com", "metro.pr", "wapa.tv",
              "telemundopr.com", "periodismoinvestigativo.com", "notiuno.com", "radioisla.tv")
# Áreas del panel a las que se suma cada noticia de PR (por palabras clave)
AREAS_PR = {
    "electrica": r"apag[oó]n|\bluma\b|genera pr|relevos? de carga|sin luz|sin servicio el[eé]ctrico|aver[ií]as? el[eé]ctric|autoridad de energ[ií]a|\baee\b|generaci[oó]n|costa sur|aguirre|palo seco|ecoel[eé]ctrica",
    "telecom": r"\bliberty\b|\bclaro\b|t-mobile|at&t|sin internet|sin se[nñ]al|telecomunicacion|\b9-?1-?1\b|fibra [oó]ptica|cable submarino|servicio celular",
    "ciber": r"ciberataque|hacke|ransomware|ciberseguridad|filtraci[oó]n de datos|ciberdelincuen",
    "caribe": r"marina de guerra|buques? de guerra|portaaviones|destructor|roosevelt roads|comando sur|southcom|venezuela|\bcuba\b|ejercicios? militar|tropas|militares estadounidenses|fuerza a[eé]rea|navy",
    "pr": r"amenaza|evacuaci[oó]n|desalojo|guardia nacional|manejo de emergencias|negociado de manejo|\bfbi\b|seguridad nacional|bomba|terroris|tirador activo|estado de emergencia",
    "emergencia": r"estado de emergencia|declara(?:ci[oó]n de)? emergencia|orden ejecutiva",
    "espacio": r"\bgps\b|sat[eé]lite|tormenta (solar|geomagn)|starlink",
    "suministros": r"puerto de san juan|muelles?\b|crowley|\btote\b|trailer bridge|contenedores|navieras?|desabasto|escasez|gasolina|combustible|di[eé]sel|huelga|ley jones|cadena de suministro|abastecimiento|cargamento",
}
_RX_AREAS = {k: re.compile(v, re.I) for k, v in AREAS_PR.items()}
NOTICIAS_PR, _NPR = [], {"listo": False, "fuentes": {}}

_FEED_CACHE = {}
def _leer_feed(medio, url):
    if url not in _FEED_CACHE:                     # cada RSS se pide una sola vez por corrida (aunque falle)
        try: _FEED_CACHE[url] = _leer_feed_red(medio, url)
        except Exception as e: _FEED_CACHE[url] = e
    out = _FEED_CACHE[url]
    if isinstance(out, Exception): raise out
    return [dict(a) for a in out]
def _leer_feed_red(medio, url):
    x = ET.fromstring(get(url).content)
    out = []
    for it in list(x.iter("item")) + list(x.iter("{http://www.w3.org/2005/Atom}entry")):
        tit = (it.findtext("title") or it.findtext("{http://www.w3.org/2005/Atom}title") or "").strip()
        link = it.findtext("link") or ""
        if not link:
            l = it.find("{http://www.w3.org/2005/Atom}link"); link = l.get("href", "") if l is not None else ""
        fecha = (it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date")
                 or it.findtext("{http://www.w3.org/2005/Atom}updated") or "")
        try:
            t = parsedate_to_datetime(fecha) if "," in fecha else datetime.fromisoformat(fecha.replace("Z", "+00:00"))
            if t.tzinfo is None: t = t.replace(tzinfo=timezone.utc)
        except Exception:
            continue
        desc = re.sub(r"<[^>]+>", " ", it.findtext("description") or "")[:300]
        # Autor/periodista tal como lo publica el medio (dc:creator, author o Atom author/name)
        autor = (it.findtext("{http://purl.org/dc/elements/1.1/}creator") or it.findtext("author")
                 or it.findtext("{http://www.w3.org/2005/Atom}author/{http://www.w3.org/2005/Atom}name") or "")
        autor = re.sub(r"\s+", " ", re.sub(r"<[^>]+>|\S+@\S+|\(|\)", " ", autor)).strip(" ,")[:80]
        prim = re.sub(r"\W", "", medio.lower().split()[0]) if medio else ""
        if autor and (re.sub(r"\W", "", autor.lower()) in re.sub(r"\W", "", medio.lower())
                      or (len(prim) > 3 and prim in re.sub(r"\W", "", autor.lower())) or re.search(r"redacci|staff|newsroom", autor, re.I)):
            autor = ""   # el "autor" es el propio medio o su redacción
        if tit: out.append({"t": t.astimezone(timezone.utc), "titulo": tit, "url": link.strip(), "medio": medio, "desc": desc, "autor": autor})
    return out

def noticias_pr():
    """Lee una vez por corrida los RSS abiertos de los noticieros de PR (24 h) y clasifica cada noticia por área."""
    if _NPR["listo"]: return NOTICIAS_PR
    _NPR["listo"] = True
    todas, vistos = [], set()
    for medio, url in PR_FEEDS:
        try:
            its = [a for a in _leer_feed(medio, url) if (NOW - a["t"]).total_seconds() <= 86400]
            _NPR["fuentes"][medio] = len(its); todas += its
        except Exception as e:
            _NPR["fuentes"][medio] = None; print("  ! noticiero", medio, str(e)[:70])
    for a in sorted(todas, key=lambda a: a["t"], reverse=True):
        k = re.sub(r"\W+", " ", a["titulo"].rsplit(" - ", 1)[0].lower())[:70]
        if k in vistos: continue
        vistos.add(k)
        txt = a["titulo"] + " " + a.get("desc", "")
        a["areas"] = [ar for ar, rx in _RX_AREAS.items() if rx.search(txt) and ar != "electrica"]
        if RX_ELEC.search(a["titulo"]): a["areas"].append("electrica")
        NOTICIAS_PR.append(a)
    print("  noticieros PR:", _NPR["fuentes"], "→", len(NOTICIAS_PR), "noticias,",
          sum(1 for a in NOTICIAS_PR if a["areas"]), "con área")
    return NOTICIAS_PR

# ---------- Medios internacionales de referencia: NO cuentan para los medidores ----------
INTERNACIONALES = [  # (medio, rss, etiqueta)
    ("RT en Español", "https://actualidad.rt.com/feeds/all.rss", "medio estatal ruso"),
    ("RT", "https://www.rt.com/rss/news/", "medio estatal ruso"),
    ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml", "medio de Catar"),
    ("DW Español", "https://rss.dw.com/rdf/rss-sp-all", "medio público alemán"),
    ("France 24", "https://www.france24.com/es/rss", "medio público francés"),
]
INTERNACIONAL, TAMBIEN_EN, _INTL_FUENTES = [], {}, {}
def f_internacional():
    """Lee los RSS de medios internacionales (últimas 24 h) y los cruza con lo que ya publican los
    medios conocidos. El cruce es solo una marca de referencia: no sube ningún medidor."""
    INTERNACIONAL.clear(); TAMBIEN_EN.clear()
    rdf = "{http://purl.org/rss/1.0/}"; dc = "{http://purl.org/dc/elements/1.1/}"
    for medio, url, etq in INTERNACIONALES:
        try:
            r = requests.get(url, headers=UA, timeout=TIMEOUT, allow_redirects=True); r.raise_for_status()
            x = ET.fromstring(r.content)
        except Exception as e:
            _INTL_FUENTES[medio] = False; print("  ! internacional", medio, e); continue
        n = 0
        for it in list(x.iter("item")) + list(x.iter(rdf + "item")):
            tit = (it.findtext("title") or it.findtext(rdf + "title") or "").strip()
            link = (it.findtext("link") or it.findtext(rdf + "link") or "").strip()
            fecha = it.findtext("pubDate") or it.findtext(dc + "date") or ""
            try:
                t = parsedate_to_datetime(fecha) if "," in fecha else datetime.fromisoformat(fecha.replace("Z", "+00:00"))
                if t.tzinfo is None: t = t.replace(tzinfo=timezone.utc)
            except Exception:
                continue
            if not tit or (NOW - t).total_seconds() > 24 * 3600: continue
            INTERNACIONAL.append({"medio": medio, "etiqueta": etq, "titulo": tit[:200], "url": link,
                                  "hora_utc": t.astimezone(timezone.utc).isoformat(timespec="minutes")}); n += 1
        _INTL_FUENTES[medio] = n
    # cruce con medios conocidos (noticieros de PR, titulares y eventos de los medidores)
    conocidas = [{"titulo": a["titulo"].rsplit(" - ", 1)[0], "medio": a.get("medio", ""), "url": a.get("url", "")} for a in NOTICIAS_PR]
    conocidas += [{"titulo": t["titulo"].rsplit(" - ", 1)[0], "medio": (t["titulo"].rsplit(" - ", 1) + [""])[1], "url": t.get("url", "")} for t in TITULARES]
    for m in MEDIDORES:
        for e in m.get("candidatas", []) or []:
            conocidas.append({"titulo": e["titulo"], "medio": ", ".join(e.get("medios", [])[:2]), "url": e.get("url", "")})
    for it in INTERNACIONAL:
        co = []
        for c in conocidas:
            if c["url"] and _parecida(it["titulo"], c["titulo"]) and not any(c["url"] == y["url"] for y in co):
                co.append(c); TAMBIEN_EN.setdefault(c["url"], [])
                if it["medio"] not in TAMBIEN_EN[c["url"]]: TAMBIEN_EN[c["url"]].append(it["medio"])
        it["confirmada"] = bool(co); it["coincide"] = co[:3]
    INTERNACIONAL.sort(key=lambda x: x["hora_utc"], reverse=True)
    print("  internacionales:", _INTL_FUENTES, "→", len(INTERNACIONAL), "titulares,", sum(1 for x in INTERNACIONAL if x["confirmada"]), "confirmados")

def geo_internacional():
    """Puntos del mapa: cada noticia en el país que menciona, máximo 3 por país cada 4 horas."""
    try:
        import geo_pr
    except Exception:
        return []
    out, cuenta = [], {}
    for it in INTERNACIONAL:   # ya van de la más nueva a la más vieja
        lat, lon, lugar, prec = geo_pr.ubicar(it["titulo"], preferir_pr=False)
        if prec not in ("pais", "estado") or lugar == "Puerto Rico": continue
        t = datetime.fromisoformat(it["hora_utc"])
        ya = [u for u in cuenta.get(lugar, []) if abs((u - t).total_seconds()) < 4 * 3600]
        if len(ya) >= 3: continue
        cuenta.setdefault(lugar, []).append(t)
        lat, lon = geo_pr._jit(it["titulo"], lat, lon, .3)
        out.append({"tipo": "intl", "intl": it["etiqueta"], "lat": round(lat, 4), "lon": round(lon, 4), "lugar": lugar, "precision": prec,
                    "titulo": it["titulo"], "url": it["url"], "medio": it["medio"], "tema": "Medio internacional (no cuenta para los medidores)",
                    "hora_utc": it["hora_utc"], "confirmada": it["confirmada"]})
    return out

def _geo_seguro(senales=()):
    try:
        import geo_pr
        externos = [t["titulo"] for t in TITULARES] + [f'{s.get("titulo","")} {s.get("detalle","")}' for s in senales
                                                        if not str(s.get("fuente", "")).startswith("Noticieros")]
        prs = set(DOMINIO_PR)
        mundo = [x["titulo"] for x in (_POOL["items"] or []) if x["medio"] not in prs]
        return geo_pr.geo_noticias(NOTICIAS_PR, TITULARES, externos=externos, mundo=mundo)
    except Exception as e:
        print("  ! geo noticias", e); return []

def f_noticieros_pr():
    noticias_pr()
    ok = [m for m, n in _NPR["fuentes"].items() if n]
    if not ok: raise RuntimeError("ningún noticiero de PR respondió")
    return []

# ------------------------------------------------------------------ medidores de seguridad nacional
MEDIDORES_DEF = [
    ("telecom", "📡", "Comunicaciones y telecom",
     [('("cell outage" OR "phone outage" OR "internet outage" OR "911 outage" OR "network outage" OR "service outage") (AT&T OR Verizon OR "T-Mobile" OR Comcast OR Spectrum OR nationwide OR "United States")', "en")]),
    ("ciber", "💻", "Ciberataques a infraestructura",
     [('(cyberattack OR hackers OR ransomware OR "Salt Typhoon" OR "Volt Typhoon" OR CISA) ("critical infrastructure" OR telecom OR utilities OR "United States")', "en")]),
    ("electrica", "⚡", "Red eléctrica",
     [('("power outage" OR blackout OR "grid attack" OR substation OR "power grid") ("United States" OR nationwide OR "Puerto Rico")', "en"),
      ('Puerto Rico (apagón OR "relevo de carga" OR LUMA OR Genera)', "es")]),
    ("ataque", "🚀", "Ataque o amenaza militar",
     [('(missile OR ICBM OR nuclear OR NORAD OR "attack on the United States" OR "strike on US" OR "US forces") (Iran OR Russia OR China OR "North Korea")', "en")]),
    ("terror", "🛡️", "Terrorismo y seguridad interna",
     [('("terror plot" OR "dirty bomb" OR "terrorist attack" OR "Homeland Security" OR "NTAS bulletin" OR FBI) ("United States" OR Washington OR "New York")', "en")]),
    ("emergencia", "🚨", "Emergencia nacional y gobierno",
     [('("national emergency" OR "martial law" OR "continuity of government" OR "Emergency Alert System" OR "state of emergency" OR DEFCON OR "Insurrection Act")', "en")]),
    ("espacio", "🛰️", "Satélites, GPS y espacio",
     [('("GPS outage" OR "GPS jamming" OR "satellite outage" OR "Starlink outage" OR "anti-satellite" OR "geomagnetic storm" OR "solar storm")', "en")]),
    ("caribe", "⚓", "Militar y naval en el Caribe",
     [('(Navy OR warship OR "aircraft carrier" OR military OR troops OR strike) (Caribbean OR "Puerto Rico" OR Venezuela OR Cuba)', "en")]),
    ("suministros", "🚢", "Suministros y puertos de PR",
     [('Puerto Rico (escasez OR desabasto OR "puerto de San Juan" OR naviera OR "huelga portuaria" OR "Ley Jones" OR combustible)', "es")]),
    ("economia", "💵", "Economía y banca",
     [('("bank failure" OR "bank run" OR "banking crisis" OR "stock market crash" OR "market crash" OR recession OR "debt default" OR FDIC) ("United States" OR global OR "Wall Street")', "en"),
      ('Puerto Rico (quiebra OR "crisis económica" OR banco OR cooperativa OR inflación OR "alza en precios" OR despidos)', "es")]),
    ("salud", "🏥", "Salud y hospitales",
     [('(outbreak OR epidemic OR pandemic OR "health emergency" OR "hospital overwhelmed" OR CDC) ("United States" OR global OR "Puerto Rico")', "en"),
      ('Puerto Rico (hospital OR dengue OR brote OR epidemia OR "Departamento de Salud" OR "sala de emergencia" OR medicamentos)', "es")]),
    ("agua", "💧", "Agua potable",
     [('Puerto Rico (AAA OR "sin agua" OR racionamiento OR sequía OR embalse OR "servicio de agua")', "es"),
      ('("water shortage" OR "boil water" OR "water contamination" OR "water main break") ("United States" OR "Puerto Rico")', "en")]),
    ("petroleo", "🛢️", "Petróleo y combustible",
     [('("oil prices" OR OPEC OR "oil supply" OR "fuel shortage" OR "Strait of Hormuz" OR refinery OR "gas prices") (surge OR spike OR shortage OR attack OR cut OR disruption)', "en"),
      ('Puerto Rico (gasolina OR combustible OR diésel OR "precio del petróleo" OR gasolineras)', "es")]),
    ("transporte", "✈️", "Transporte y viajes",
     [('("flights canceled" OR "ground stop" OR "airport closed" OR "air traffic control" OR "rail strike" OR "port strike" OR "transit shutdown") ("United States" OR nationwide)', "en"),
      ('Puerto Rico (aeropuerto OR "vuelos cancelados" OR AMA OR "Tren Urbano" OR lanchas OR "cierre de carretera" OR ATM)', "es")]),
    ("guerra", "🌐", "Guerra y tensiones mundiales",
     [('("world war" OR "declaration of war" OR "declares war" OR "nuclear war" OR "general mobilization" OR "severs diplomatic ties" OR "Article 5" OR "military escalation")', "en"),
      ('("guerra mundial" OR "declara la guerra" OR "guerra nuclear" OR "rompe relaciones diplomáticas" OR "movilización militar")', "es")]),
    ("pr", "🇵🇷", "Seguridad en Puerto Rico",
     [('Puerto Rico (emergencia OR avería OR "sin servicio" OR ciberataque OR amenaza OR "Guardia Nacional" OR militares OR evacuación OR "sin señal")', "es")]),
]
# Frases que, si las repiten 3+ medios distintos en 3 h, suben el medidor a ALTO
FRASES_GRAVES = ["nationwide outage", "nationwide blackout", "attack on the united states", "attack on us soil",
                 "martial law", "national emergency declared", "nuclear attack", "missile attack on",
                 "defcon 2", "defcon 1", "all networks down", "internet shutdown", "cyberattack on us grid",
                 "apagón general", "sin comunicaciones", "ataque contra estados unidos",
                 "world war iii", "declares war on", "declaration of war", "nuclear strike", "nuclear war",
                 "bank run", "banking collapse", "market crash", "pandemic declared", "guerra mundial", "declara la guerra"]
# Solo cuentan como riesgo las noticias que hablan de daño real: muertes, militares, ataques, economía, salud,
# energía, petróleo, agua, suministros, transporte, ciberseguridad o banca. Las noticias normales no suben los medidores.
PELIGRO = re.compile(
    r"muert|fallec|asesin|herid|v[ií]ctima|killed|\bdead\b|deaths?\b|injur|casualt|"
    r"milit|tropa|soldad|ej[eé]rcito|naval|armada|troops|army|navy|marines|warship|"
    r"ataque|atac|bomb|misil|dispar|tiroteo|explosi|terror|attack|strike|missile|shoot|explos|"
    r"guerra|\bwar\b|invasi|invad|nuclear|escalat|escalad|"
    r"econom|recesi|recession|inflaci|inflation|crash|colaps|collapse|quiebra|bankrupt|default|despid|layoff|"
    r"banc|bank|financ|cooperativa|bolsa|stocks?\b|"
    r"salud|health|hospital|brote|outbreak|epidem|pandem|dengue|virus|"
    r"energ|el[eé]ctric|apag[oó]n|\bluz\b|power|blackout|grid|"
    r"petr[oó]le|\boil\b|gasolin|combustib|fuel|di[eé]sel|"
    r"\bagua\b|water|sequ[ií]a|drought|racionamiento|embalse|"
    r"suministr|supply|escasez|shortage|desabast|puerto|port\b|navier|"
    r"transport|aeropuerto|airport|vuelos?\b|flights?\b|carreter|tren|rail|"
    r"ciber|cyber|hack|ransomware|"
    r"emergenc|evacua|desastre|disaster|hurac|tsunami|sismo|terremoto|earthquake|outage|interrupci|ca[ií]da|falla", re.I)
# Solo cuentan en los medidores los noticieros conocidos y las fuentes oficiales de gobierno (PR y EE. UU.).
MEDIOS_FIABLES = {
    # agencias y cadenas nacionales
    "apnews.com", "reuters.com", "nbcnews.com", "cbsnews.com", "abcnews.go.com", "abcnews.com", "cnn.com", "foxnews.com",
    "npr.org", "pbs.org", "nytimes.com", "washingtonpost.com", "wsj.com", "usatoday.com", "bloomberg.com", "politico.com",
    "thehill.com", "axios.com", "cnbc.com", "bbc.com", "bbc.co.uk", "theguardian.com", "latimes.com", "time.com",
    "newsweek.com", "aljazeera.com", "france24.com", "dw.com", "efe.com", "swissinfo.ch", "europapress.es",
    "infobae.com", "elpais.com", "univision.com", "telemundo.com", "cnnespanol.cnn.com", "elnuevoherald.com", "nbcmiami.com", "local10.com",
    # defensa, ciberseguridad e infraestructura
    "militarytimes.com", "defensenews.com", "stripes.com", "news.usni.org", "breakingdefense.com", "defenseone.com",
    "therecord.media", "bleepingcomputer.com", "cyberscoop.com", "securityweek.com", "darkreading.com", "utilitydive.com",
    "spacenews.com", "space.com", "weather.com", "accuweather.com", "nhc.noaa.gov",
    # Puerto Rico
    "elnuevodia.com", "primerahora.com", "noticel.com", "elvocero.com", "metro.pr", "wapa.tv", "telemundopr.com",
    "newsismybusiness.com", "periodismoinvestigativo.com", "theweeklyjournal.com", "notiuno.com", "radioisla.tv",
    "esnoticiapr.com", "noticentro.tv", "kp43.com", "elsoldepr.com", "sincomillas.com", "caribbeanbusiness.com",
}
# Gobierno: solo las agencias que publican avisos y noticias (no páginas de empleos ni sitios de terceros).
GOBIERNO_FIABLE = {
    "whitehouse.gov", "dhs.gov", "cisa.gov", "fbi.gov", "justice.gov", "state.gov", "defense.gov", "war.gov", "fema.gov",
    "noaa.gov", "weather.gov", "nhc.noaa.gov", "cdc.gov", "hhs.gov", "faa.gov", "energy.gov", "usgs.gov", "epa.gov",
    "transportation.gov", "treasury.gov", "federalreserve.gov", "fdic.gov", "sec.gov", "uscg.mil", "news.uscg.mil",
    "southcom.mil", "northcom.mil", "navy.mil", "army.mil", "af.mil", "spacecom.mil", "dvidshub.net", "nasa.gov",
    "fortaleza.pr.gov", "salud.pr.gov", "policia.pr.gov", "manejodeemergencias.pr.gov", "acueductos.pr.gov",
    "aee.pr.gov", "jrsp.pr.gov", "daco.pr.gov", "dtop.pr.gov", "guardianacional.pr.gov", "seguridad.pr.gov",
}
PR_DOMINIOS = ("elnuevodia.com", "primerahora.com", "noticel.com", "elvocero.com", "metro.pr", "wapa.tv", "telemundopr.com",
               "newsismybusiness.com", "periodismoinvestigativo.com", "theweeklyjournal.com", "notiuno.com", "radioisla.tv",
               "esnoticiapr.com", "noticentro.tv", "kp43.com", "elsoldepr.com", "sincomillas.com", "caribbeanbusiness.com", ".pr.gov")
def de_pr(a):
    d = (a.get("dominio") or "").lower()
    return "areas" in a or any(d == x or d.endswith(x) or d.endswith("." + x.lstrip(".")) for x in PR_DOMINIOS)

def es_oficial(d):
    d = (d or "").lower()
    return d in GOBIERNO_FIABLE
def fuente_fiable(a):
    d = (a.get("dominio") or "").lower()
    if not d: return False
    if es_oficial(d): return True
    return any(d == f or d.endswith("." + f) for f in MEDIOS_FIABLES)
# Cada medidor solo cuenta titulares que hablen de SU tema (evita noticias sueltas que no van con la métrica).
TEMA_MEDIDOR = {k: re.compile(v, re.I) for k, v in {
    "telecom": r"outage|sin internet|internet (outage|down|ca[ií]do)|cell (service|network)|phone service|servicio (celular|telef[oó]nico)|\b9-?1-?1\b|telecom|sin se[nñ]al|Liberty|\bClaro\b|T-Mobile|AT&T|Verizon|fibra [oó]ptica|cable submarino",
    "ciber": r"cyber|ciber|hack|ransomware|data breach|filtraci[oó]n de datos|malware|phishing|brecha de seguridad",
    "electrica": r"power outage|power grid|blackout|apag[oó]n|sin luz|relevos? de carga|\bLUMA\b|Genera PR|el[eé]ctric|electricity|substation|subestaci",
    "ataque": r"missile|airstrike|air strike|strikes? on|attack|nuclear|ataque|misil|bombard|bombing|drone strike|dron(es)? ",
    "terror": r"terror|bomb threat|amenaza de bomba|\bplot\b|complot|extremis|mass shooting|tiroteo|tirador",
    "emergencia": r"state of emergency|estado de emergencia|evacua|disaster declaration|declaraci[oó]n de desastre|martial law|ley marcial|\bFEMA\b",
    "espacio": r"\bGPS\b|satellite|sat[eé]lite|solar storm|tormenta solar|geomagnetic|geomagn[eé]tica|Starlink|space weather",
    "caribe": r"(Caribbean|Caribe|Venezuela|Cuba|Puerto Rico|Vieques|Roosevelt Roads).{0,80}(Navy|warship|military|militar|naval|Armada|tropas|troops|buques?)|(Navy|warship|military|militar|naval|Armada|tropas|troops|buques?).{0,80}(Caribbean|Caribe|Venezuela|Cuba|Puerto Rico|Vieques|Roosevelt Roads)",
    "suministros": r"puerto de san juan|muelles?|\bports?\b|navieras?|shipping|escasez|shortage|desabast|suministros?|supply chain|cadena de suministro|combustible|gasolina|contenedores",
    "economia": r"econom|bank|banco|recession|recesi|inflation|inflaci|stock market|bolsa de valores|default|quiebra|despid|layoffs|deuda|debt",
    "salud": r"health|salud|hospital|outbreak|brote|dengue|virus|epidem|\bCDC\b|enfermedad|pandem",
    "agua": r"\bagua\b|water (outage|shortage|supply|service)|\bAAA\b|embalse|sequ[ií]a|drought|racionamiento|acueducto",
    "petroleo": r"\boil\b|petr[oó]le|gasolin|gas prices|fuel|combustib|OPEC|OPEP|refiner|di[eé]sel",
    "transporte": r"flights?|vuelos?|airport|aeropuerto|rail|tren|carretera|\bAMA\b|lancha|ferry|aerol[ií]nea|airline|tr[aá]nsito",
    "guerra": r"\bwar\b|guerra|mobiliz|movilizaci|\bNATO\b|\bOTAN\b|escalat|escalad|invasi|ceasefire|alto el fuego",
    "pr": r"Puerto Rico|boricua|San Juan|Bayam[oó]n|Ponce|Carolina|Caguas|Mayag[uü]ez|Arecibo|Vieques|Culebra|Polic[ií]a de PR|Negociado|NMEAD|Guardia Nacional",
}.items()}
NO_ACTUAL = re.compile(r"World War II|WWII|second world war|code talkers|Segunda Guerra Mundial|Primera Guerra Mundial|World War I\b|anniversary|aniversario|veterans? (day|return)|USAJobs|WhatsApp Here", re.I)
# Ámbito de cada medidor para los tres medidores de riesgo
AMBITO = {"social": ["pr", "agua", "salud", "suministros", "embalses", "electrica"],
          "nacional": ["telecom", "ciber", "terror", "emergencia", "economia", "transporte", "nube"],
          "mundial": ["ataque", "guerra", "caribe", "petroleo", "espacio"]}
MEDIDORES = []

# ---------- Noticias: RSS directos de los medios (sin Google News) ----------
# Cada corrida lee una vez los RSS abiertos de estos medios (los que más aparecen en la herramienta)
# y las "búsquedas" se hacen aquí mismo sobre esos titulares. (medio, dominio, url)
FEEDS_NOTICIAS = [
    ("NPR", "npr.org", "https://feeds.npr.org/1001/rss.xml"),
    ("CBS News", "cbsnews.com", "https://www.cbsnews.com/latest/rss/main"),
    ("ABC News", "abcnews.go.com", "https://feeds.abcnews.com/abcnews/topstories"),
    ("NBC News", "nbcnews.com", "https://feeds.nbcnews.com/nbcnews/public/news"),
    ("Fox News", "foxnews.com", "https://moxie.foxnews.com/google-publisher/latest.xml"),
    ("The Hill", "thehill.com", "https://thehill.com/feed/"),
    ("Axios", "axios.com", "https://api.axios.com/feed/"),
    ("BBC", "bbc.com", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("BBC", "bbc.com", "https://feeds.bbci.co.uk/news/world/us_and_canada/rss.xml"),
    ("The Guardian", "theguardian.com", "https://www.theguardian.com/world/rss"),
    ("The Guardian", "theguardian.com", "https://www.theguardian.com/us-news/rss"),
    ("The New York Times", "nytimes.com", "https://rss.nytimes.com/services/xml/rss/nyt/World.xml"),
    ("The New York Times", "nytimes.com", "https://rss.nytimes.com/services/xml/rss/nyt/US.xml"),
    ("The Washington Post", "washingtonpost.com", "https://feeds.washingtonpost.com/rss/world"),
    ("The Washington Post", "washingtonpost.com", "https://feeds.washingtonpost.com/rss/national"),
    ("Los Angeles Times", "latimes.com", "https://www.latimes.com/world-nation/rss2.0.xml"),
    ("Time", "time.com", "https://time.com/feed/"),
    ("Bloomberg", "bloomberg.com", "https://feeds.bloomberg.com/politics/news.rss"),
    ("PBS NewsHour", "pbs.org", "https://www.pbs.org/newshour/feeds/rss/headlines"),
    ("NBC Miami", "nbcmiami.com", "https://www.nbcmiami.com/news/feed/"),
    ("Local 10", "local10.com", "https://www.local10.com/arc/outboundfeeds/rss/?outputType=xml"),
    ("Military Times", "militarytimes.com", "https://www.militarytimes.com/arc/outboundfeeds/rss/?outputType=xml"),
    ("Defense News", "defensenews.com", "https://www.defensenews.com/arc/outboundfeeds/rss/?outputType=xml"),
    ("USNI News", "news.usni.org", "https://news.usni.org/feed"),
    ("Breaking Defense", "breakingdefense.com", "https://breakingdefense.com/feed/"),
    ("Defense One", "defenseone.com", "https://www.defenseone.com/rss/all/"),
    ("The Record", "therecord.media", "https://therecord.media/feed"),
    ("BleepingComputer", "bleepingcomputer.com", "https://www.bleepingcomputer.com/feed/"),
    ("CyberScoop", "cyberscoop.com", "https://cyberscoop.com/feed/"),
    ("SecurityWeek", "securityweek.com", "https://www.securityweek.com/feed/"),
    ("Dark Reading", "darkreading.com", "https://www.darkreading.com/rss.xml"),
    ("Utility Dive", "utilitydive.com", "https://www.utilitydive.com/feeds/news/"),
    ("SpaceNews", "spacenews.com", "https://spacenews.com/feed/"),
    ("Infobae", "infobae.com", "https://www.infobae.com/arc/outboundfeeds/rss/"),
    ("El País", "elpais.com", "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/portada"),
    ("Europa Press", "europapress.es", "https://www.europapress.es/rss/rss.aspx"),
    ("BBC Mundo", "bbc.com", "https://feeds.bbci.co.uk/mundo/rss.xml"),
]
DOMINIO_PR = {"El Nuevo Día": "elnuevodia.com", "Primera Hora": "primerahora.com", "Metro PR": "metro.pr", "NotiCel": "noticel.com",
              "El Vocero": "elvocero.com", "The Weekly Journal": "theweeklyjournal.com", "Telemundo PR": "telemundopr.com",
              "Centro de Periodismo Investigativo": "periodismoinvestigativo.com", "NotiUno": "notiuno.com",
              "Radio Isla": "radioisla.tv", "Es Noticia": "esnoticiapr.com"}
_POOL = {"items": None, "fuentes": {}}
def _pool():
    """Titulares de las últimas 48 h de todos los medios (se lee una sola vez por corrida)."""
    if _POOL["items"] is not None: return _POOL["items"]
    from concurrent.futures import ThreadPoolExecutor
    lista = [(m, d, u) for m, d, u in FEEDS_NOTICIAS] + [(m, DOMINIO_PR.get(m, ""), u) for m, u in PR_FEEDS]
    def leer(f):
        m, d, u = f
        try: return f, _leer_feed(m, u)
        except Exception as e:
            print("  ! medio", m, str(e)[:60]); return f, None
    items, vistos = [], set()
    with ThreadPoolExecutor(8) as ex:
        for (m, d, u), its in ex.map(leer, lista):
            _POOL["fuentes"][m] = (_POOL["fuentes"].get(m) or 0) + len(its) if its is not None else _POOL["fuentes"].get(m)
            for a in its or []:
                if (NOW - a["t"]).total_seconds() > 48 * 3600 or a["url"] in vistos: continue
                vistos.add(a["url"])
                items.append({"t": a["t"], "titulo": f"{a['titulo']} - {m}", "url": a["url"], "medio": m, "dominio": d,
                              "desc": a.get("desc", "")})
    items.sort(key=lambda a: a["t"], reverse=True)
    _POOL["items"] = items
    print("  medios leídos:", sum(1 for v in _POOL["fuentes"].values() if v), "de", len(set(m for m, _, _ in lista)), "·", len(items), "titulares (48 h)")
    return items

import unicodedata
def _norm(t):
    return "".join(c for c in unicodedata.normalize("NFD", (t or "").lower()) if unicodedata.category(c) != "Mn")
def _consulta(q):
    """Convierte una búsqueda estilo Google (palabras, "frases", OR, paréntesis, -excluir, site:) en una función."""
    toks = re.findall(r'"[^"]+"|\(|\)|-?site:\S+|-?[^\s()"]+', q)
    pos = [0]
    def mirar(): return toks[pos[0]] if pos[0] < len(toks) else None
    def atomo():
        t = mirar(); pos[0] += 1
        if t == "(":
            f = secuencia()
            if mirar() == ")": pos[0] += 1
            return f
        neg = t.startswith("-") and len(t) > 1
        if neg: t = t[1:]
        if t.startswith("site:"):
            dom = t[5:].lower(); f = lambda a, txt, dom=dom: (a.get("dominio") or "").endswith(dom)
        else:
            w = _norm(t.strip('"'))
            if t.startswith('"'): rx = re.compile(r"(?<!\w)" + re.escape(w) + r"(?!\w)")
            else: rx = re.compile(r"(?<!\w)" + re.escape(w) + r"(?:s|es)?(?!\w)")
            f = lambda a, txt, rx=rx: bool(rx.search(txt))
        return (lambda a, txt, f=f: not f(a, txt)) if neg else f
    def grupo():
        fs = [atomo()]
        while mirar() == "OR":
            pos[0] += 1
            if mirar() in (None, ")"): break
            fs.append(atomo())
        return fs[0] if len(fs) == 1 else (lambda a, txt, fs=fs: any(g(a, txt) for g in fs))
    def secuencia():
        fs = []
        while mirar() not in (None, ")"):
            if mirar() == "OR": pos[0] += 1; continue
            fs.append(grupo())
        return lambda a, txt, fs=fs: all(g(a, txt) for g in fs)
    return secuencia()

def _rss(q, idioma=None, solo_titulo=False):
    """Busca en los titulares (y su resumen) de los medios leídos. Devuelve lo mismo que antes: t, titulo, url, medio, dominio."""
    f = _consulta(q)
    out = []
    for a in _pool():
        txt = _norm(a["titulo"].rsplit(" - ", 1)[0] + ("" if solo_titulo else " " + a.get("desc", "")))
        if f(a, txt): out.append(a)
    return out

# ------------------------------------------------------------------ cómo se mide el riesgo (no el volumen de noticias)
_STOP_EV = set("para como este esta pero sobre desde entre hasta tras ante bajo segun cuando donde porque otro otra otros otras "
               "with from that this have will after over into about their they what were your more than says said news".split())
def _tok(t):
    t = t.rsplit(" - ", 1)[0].lower()
    return {w for w in re.findall(r"[a-záéíóúñü0-9]{4,}", t) if w not in _STOP_EV}

def _agrupar_eventos(arts):
    """Junta en un evento los titulares que cuentan lo mismo (palabras en común), aunque los publiquen 10 medios."""
    evs = []
    for a in sorted(arts, key=lambda a: a["t"]):
        tk = _tok(a["titulo"])
        if not tk: continue
        for e in evs:
            comun = len(tk & e["tok"])
            if comun >= 3 or (comun >= 2 and comun / max(1, min(len(tk), len(e["tok"]))) >= 0.4):
                e["tok"] |= tk; e["medios"].add(a.get("medio") or a.get("dominio") or "?")
                e["oficial"] = e["oficial"] or es_oficial(a.get("dominio"))
                e["textos"].append(a["titulo"]); e["ts"].append(a["t"]); e["de_pr"] = e["de_pr"] or de_pr(a); break
        else:
            evs.append({"tok": set(tk), "t": a["t"], "titulo": a["titulo"].rsplit(" - ", 1)[0], "url": a["url"],
                        "dominio": a.get("dominio", ""), "medios": {a.get("medio") or a.get("dominio") or "?"},
                        "oficial": es_oficial(a.get("dominio")), "textos": [a["titulo"]], "ts": [a["t"]], "de_pr": de_pr(a)})
    return evs

# Gravedad por lo que dice el titular. 3 = daño grave confirmado; 2 = daño o falla real; 1 = advertencia; 0 = informativo.
GRAV3 = re.compile(r"\b(killed|dead|deaths?|dies|muert[oa]s?|fallec|asesinad|massacre|masacre|explosion|explosi[oó]n|"
                   r"missile (strike|attack)|airstrike|bombard|bombing|invad|invasi[oó]n|declares? war|declara la guerra|"
                   r"state of emergency|estado de emergencia|martial law|ley marcial|evacuation order|orden de desalojo|"
                   r"nationwide (outage|blackout)|apag[oó]n general|collapse[sd]?|colaps|tsunami warning|aviso de tsunami|"
                   r"hurricane warning|aviso de hurac[aá]n|bank run|terror(ist)? attack|ataque terrorista|mass shooting|"
                   r"nuclear (strike|attack)|shot down|derriba)", re.I)
GRAV2 = re.compile(r"\b(outage|blackout|apag[oó]n|sin (luz|agua|servicio)|interrupci[oó]n|power cut|disrupt|ca[ií]da|"
                   r"injur|herid|hospitaliz|attack|ataque|hack(ed|ers? (stole|breach))|ransomware|breach|filtraci[oó]n|"
                   r"shortage|escasez|desabast|racionamiento|closed|closure|cierre|cancel|suspend|strike\b|huelga|"
                   r"outbreak|brote|epidemi|contamin|fire\b|incendio|crash|choque|accidente|derrumbe|flood|inundaci|"
                   r"layoffs?|despid|default|quiebra|bankrupt|recall|shooting|tiroteo|deployed|despleg)", re.I)
GRAV1 = re.compile(r"\b(warn|advierte|alerta|threat|amenaza|risk|riesgo|could|podr[ií]a|may\b|possible|posible|"
                   r"fear|temor|tension|tensi[oó]n|investigat|investiga|vigilancia|watch\b|plan(s|ea)?\b)", re.I)
INFORMATIVO = re.compile(r"\b(opinion|opini[oó]n|column|columna|analysis|an[aá]lisis|editorial|explainer|qu[eé] es|c[oó]mo|"
                         r"podcast|video:|fotos?:|anniversary|aniversario|recuerda|history|historia|review|rese[nñ]a|"
                         r"baja (la|el)|bajan|drop(s)? in price|precio baja|estad[ií]sticas|informe anual|report finds|"
                         r"tips|consejos|guide|gu[ií]a|award|premio|celebra|inaugura)", re.I)
CERCA_PR = re.compile(r"Puerto Rico|boricua|\bPR\b|San Juan|Bayam[oó]n|Ponce|Carolina|Caguas|Mayag[uü]ez|Arecibo|Vieques|Culebra|"
                      r"Guaynabo|Humacao|Fajardo|LUMA|\bAAA\b|Genera PR", re.I)
CERCA_CARIBE = re.compile(r"Caribbean|Caribe|Antillas|Virgin Islands|Islas V[ií]rgenes|Rep(ública)? Dominicana|Dominican", re.I)
OTRO_PAIS = re.compile(r"Russia|Rusia|Iran|Ir[aá]n|China|Chin[oa]|Ukrain|Ucrania|Israel|Gaza|Leban|L[ií]bano|Syria|Siria|Korea|Corea|"
                       r"Taiwan|India|Pakist|Venezuela|Cuba|Mexic|M[eé]xic|Europe|Europa|Britain|UK\b|Reino Unido|France|Francia|Germany|"
                       r"Alemania|Japan|Jap[oó]n|Africa|[AÁ]frica|Yemen|Hormuz|Ormuz", re.I)
CERCA_EEUU = re.compile(r"United States|\bU\.?S\.?\b|America|American|EE\.? ?UU|Estados Unidos|nationwide|federal|Florida|"
                        r"New York|Texas|California|Washington|Pentagon|Pent[aá]gono|FEMA|FBI|DHS|CISA|NORAD|Navy|Army|FAA|Northeast|"
                        r"Delta|United Airlines|American Airlines|JetBlue", re.I)
EEUU_FUERTE = re.compile(r"United States|Estados Unidos|on US soil|en suelo estadounidense|Pentagon|Pent[aá]gono|US forces|"
                         r"fuerzas de EE|American (troops|soldiers|cities)|nationwide|FEMA|FBI|DHS|CISA|NORAD|FAA", re.I)
ESPECULA = re.compile(r"\b(warns?|warning of|threat of|amenaza de|could|would|might|may\b|podr[ií]a|podr[ií]an|"
                      r"risk of|riesgo de|fears?|teme|temen|possible|posible|expected to|se espera|outlook|pron[oó]stico|"
                      r"preocupa|concern)", re.I)
AMBITO_MUNDIAL = {"ataque", "guerra", "petroleo", "caribe", "espacio"}

def _calificar_evento(e, clave):
    txt = " ".join(e["textos"])
    if INFORMATIVO.search(e["titulo"]) and not GRAV3.search(e["titulo"]): g = 0
    elif GRAV3.search(txt): g = 3
    elif ESPECULA.search(e["titulo"]): g = 1                 # "advierte", "podría", "amenaza de…": aún no pasó
    elif GRAV2.search(txt): g = 2
    elif GRAV1.search(txt): g = 1
    else: g = 0
    pr, car = bool(CERCA_PR.search(txt)), bool(CERCA_CARIBE.search(txt))
    if e.get("de_pr") and not OTRO_PAIS.search(e["titulo"]): pr = True      # publicada por un medio de PR sobre aquí
    us = bool(CERCA_EEUU.search(txt)) and (not OTRO_PAIS.search(e["titulo"]) or bool(EEUU_FUERTE.search(txt)))
    donde = "Puerto Rico" if pr else "Caribe" if car else "EE. UU." if us else "Otro país"
    lugar = 1.5 if pr else 1.2 if car else 1.0 if us else (0.8 if clave in AMBITO_MUNDIAL else 0.4)
    pr = pr or car
    confirmado = e["oficial"] or len(e["medios"]) >= 3
    conf = 1.3 if confirmado else 1.0 if len(e["medios"]) == 2 else 0.7
    horas = (NOW - e["t"]).total_seconds() / 3600
    nuevo = 1.0 if horas <= 6 else 0.6 if horas <= 24 else 0.3          # lo viejo que se sigue repitiendo pesa menos
    e.update({"gravedad": g, "cerca": pr or us or clave in AMBITO_MUNDIAL, "donde": donde, "confirmado": confirmado,
              "horas": round(horas, 1), "frase_grave": any(f in txt.lower() for f in FRASES_GRAVES),
              "puntos": {0: 0, 1: 4, 2: 15, 3: 35}[g] * lugar * conf * nuevo})
    por = []
    if g >= 3: por.append("daño grave")
    elif g == 2: por.append("falla o daño real")
    elif g == 1: por.append("advertencia, sin daño")
    else: por.append("informativa")
    por.append(donde)
    por.append(f"{len(e['medios'])} medio(s)" + (" + fuente oficial" if e["oficial"] else ""))
    if horas > 24: por.append("noticia de hace más de 24 h")
    e["porque"] = " · ".join(por)


def _cobertura(e):
    """Cuántos medios distintos y cuánto tiempo seguido llevan publicando sobre la misma situación."""
    ts = sorted(t for t in e["ts"] if (NOW - t).total_seconds() <= 12 * 3600)
    # racha actual: publicaciones seguidas (pausas de 75 min o menos) que terminan en la más reciente
    racha = 0.0
    if ts:
        ini = ts[-1]
        for t in reversed(ts[:-1]):
            if (ini - t).total_seconds() > 75 * 60: break
            ini = t
        racha = (ts[-1] - ini).total_seconds() / 3600
    n = len(e["medios"]); of = e["oficial"]
    ultima_h = (NOW - ts[-1]).total_seconds() / 3600 if ts else 99
    if n >= 6 and (of or n >= 8) and racha >= 3 and ultima_h <= 1: niv = 4          # rojo: cobertura continua 3 h+
    elif n >= 5 and racha >= 2 and ultima_h <= 1.5: niv = 3
    elif n >= 3 and (racha >= 1 or of) and ultima_h <= 3: niv = 2
    elif n >= 2 and ultima_h <= 12: niv = 1
    else: niv = 0
    e.update({"nivel_cob": niv, "racha_h": round(racha, 1), "n_medios": n})
    e["porque"] = (f"{n} medio(s)" + (" + fuente oficial" if of else "") +
                   (f" · publicando seguido {racha:.1f} h" if racha >= 0.5 else "") + f" · {e['donde']}")

def _importancia(e):
    """Qué tan importante es una noticia: cobertura, cantidad de medios, gravedad, fuente oficial y qué tan nueva."""
    horas = e["horas"] if "horas" in e else 0
    return (e.get("nivel_cob", e.get("nivel", 0)) * 100 + min(e.get("n_medios", len(e.get("medios", []))), 10) * 8
            + e.get("gravedad", 0) * 15 + (10 if e.get("oficial") else 0) - min(horas, 48) * 0.5)

def f_medidores():
    """Medidores de RIESGO por tema: no cuentan cuántas noticias hay, sino qué tan grave, cercano, confirmado y nuevo es cada evento."""
    out = []
    bases = ESTADO_REF.setdefault("medidores_base", {})
    if ESTADO_REF.get("med_ver") != 4:     # solo fuentes fiables: el "normal" se recalcula
        bases.clear(); ESTADO_REF["med_ver"] = 4
    for clave, ico, nombre, consultas in MEDIDORES_DEF:
        arts, vistos = [], set()
        for q, idioma in consultas + [(f"{consultas[0][0]} (" + " OR ".join("site:" + g for g in sorted(GOBIERNO_FIABLE)[:24]) + ")", consultas[0][1])]:
            try:
                for a in _rss(q, idioma):
                    if not fuente_fiable(a): continue      # solo noticieros conocidos y gobierno
                    k = a["titulo"].rsplit(" - ", 1)[0].lower()[:80]
                    if k not in vistos:
                        vistos.add(k); arts.append(a)
            except Exception as e:
                print("  ! medidor", clave, e)
            time.sleep(1)
        for a in noticias_pr():                       # noticieros de PR que tocan esta área
            if clave in a["areas"]:
                k = a["titulo"].rsplit(" - ", 1)[0].lower()[:80]
                if k not in vistos:
                    vistos.add(k); arts.append(a)
        tema = TEMA_MEDIDOR.get(clave)
        arts = [a for a in arts if PELIGRO.search(a["titulo"]) and not NO_ACTUAL.search(a["titulo"])
                and (tema is None or tema.search(a["titulo"])) and (NOW - a["t"]).total_seconds() <= 48 * 3600]   # riesgo real, del tema y reciente
        arts.sort(key=lambda a: a["t"], reverse=True)
        n24 = sum(1 for a in arts if (NOW - a["t"]).total_seconds() <= 86400)
        n3 = sum(1 for a in arts if (NOW - a["t"]).total_seconds() <= 3 * 3600)
        # 1) La misma noticia repetida por muchos medios es UN solo evento (no suma riesgo por repetirse).
        eventos = _agrupar_eventos(arts)
        # 2) Cada evento se califica por lo que dice (gravedad), dónde pasa, si está confirmado y qué tan nuevo es.
        for e in eventos: _calificar_evento(e, clave)
        # 3) El medidor sube por COBERTURA: muchos noticieros y fuentes oficiales publicando sin parar sobre la misma
        #    situación. Rojo solo si llevan 3 h o más publicando seguido (sin pausas de más de 75 min) y siguen ahora.
        for e in eventos: _cobertura(e)
        riesgos = [e for e in eventos if e["gravedad"] >= 2 and e["cerca"] and e["nivel_cob"] >= 1]
        riesgos.sort(key=lambda e: (-e["nivel_cob"], -e["n_medios"], -e["racha_h"]))
        nivel = max([e["nivel_cob"] for e in riesgos], default=0)
        top = riesgos[0] if riesgos else None
        if top:
            puntaje = min(100, top["n_medios"] * 7 + top["racha_h"] * 12 + (10 if top["oficial"] else 0))
            lo, hi = [(0, 19), (20, 39), (40, 59), (60, 79), (80, 100)][nivel]
            indice = int(max(lo, min(hi, puntaje)))
            motivo = (f"{top['n_medios']} medios" + (" + fuente oficial" if top["oficial"] else "") +
                      f" publicando sobre lo mismo durante {top['racha_h']:.1f} h")
        else:
            indice = 0
            motivo = "Ninguna situación con cobertura sostenida de varios noticieros"
        ev_json = lambda e: {"titulo": e["titulo"][:200], "url": e["url"], "hora_utc": e["t"].isoformat(timespec="minutes"),
                             "medios": sorted(e["medios"])[:6], "n_medios": len(e["medios"]), "oficial": e["oficial"],
                             "gravedad": e["gravedad"], "puntos": round(e["puntos"], 1), "donde": e["donde"], "nivel": e.get("nivel_cob", 0), "racha_h": e.get("racha_h", 0),
                             "confirmado": e["confirmado"], "porque": e["porque"]}
        MEDIDORES.append({"clave": clave, "icono": ico, "nombre": nombre, "indice": indice, "nivel": nivel,
                          "n3": n3, "n24": n24, "base": None, "medios3": 0, "motivo": motivo,
                          "eventos": [ev_json(e) for e in riesgos[:6]],
                          "candidatas": [ev_json(e) for e in sorted([e for e in eventos if e["gravedad"] >= 2],
                                         key=_importancia, reverse=True)[:12]],
                          "solo_noticias": [],
                          "titulares": [{"hora_utc": e["t"].isoformat(timespec="minutes"), "titulo": e["titulo"][:200],
                                         "url": e["url"], "dominio": e["dominio"], "oficial": e["oficial"]} for e in eventos[:5]]})
        for e in eventos[:3]:
            TITULARES.append({"hora_utc": e["t"].isoformat(timespec="minutes"), "titulo": e["titulo"][:200],
                              "url": e["url"], "seccion": clave, "tema": nombre})
        if nivel >= 2:
            out.append(senal("Medidor de riesgo", "Medidor: " + nombre, min(nivel, 3),
                             f"{ico} {nombre}: riesgo {indice}/100 ({len(riesgos)} evento(s) de riesgo)",
                             motivo + (" · " + riesgos[0]["titulo"][:160] if riesgos else ""), url=riesgos[0]["url"] if riesgos else "",
                             clave=f"med-{clave}-{nivel}-{NOW:%Y%m%d%H}", seccion="medidores"))
    return out

# ------------------------------------------------------------------ aeronaves, buques y puertos
PAISES_ICAO = [  # rangos de dirección ICAO (hex) -> país de registro
    (0xA00000, 0xAFFFFF, "EE. UU."), (0xC00000, 0xC3FFFF, "Canadá"), (0x0D0000, 0x0D7FFF, "México"),
    (0x0D8000, 0x0DFFFF, "Venezuela"), (0x0B0000, 0x0B0FFF, "Cuba"), (0x0AC000, 0x0ACFFF, "Colombia"),
    (0x0C4000, 0x0C4FFF, "Rep. Dominicana"), (0x0C8000, 0x0C8FFF, "Haití"), (0x0BE000, 0x0BEFFF, "Jamaica"),
    (0x140000, 0x15FFFF, "Rusia"), (0x780000, 0x7BFFFF, "China"), (0x730000, 0x737FFF, "Irán"),
    (0x400000, 0x43FFFF, "Reino Unido"), (0x380000, 0x3BFFFF, "Francia"), (0x480000, 0x487FFF, "Países Bajos"),
    (0x340000, 0x37FFFF, "España"), (0xE40000, 0xE7FFFF, "Brasil"), (0x3C0000, 0x3FFFFF, "Alemania"),
]
def pais_icao(hexcode):
    try:
        h = int(hexcode.strip("~"), 16)
    except (ValueError, AttributeError):
        return "desconocido"
    for a, b, p in PAISES_ICAO:
        if a <= h <= b: return p
    return "otro"

def f_aeronaves_pr():
    """Registro de aeronaves MILITARES (de cualquier país) y NO IDENTIFICADAS cerca de PR / Caribe."""
    out, nuevas = [], []
    log = ESTADO_REF.setdefault("log_aviones", [])
    # Dos redes abiertas de ADS-B: cada una tiene antenas distintas, juntas ven mucho más del Caribe
    FUENTES_MIL = ["https://api.adsb.lol/v2/mil"]                      # adsb.lol (ODbL); adsb.fi no permite uso público
    FUENTES_PR = ["https://api.adsb.lol/v2/point/18.2/-66.5/250"]
    vistos_hex = {}
    def _tomar(a, clase):
        hx = (a.get("hex") or "").lower()
        if not hx or a.get("lat") is None: return
        prev = vistos_hex.get(hx)
        if prev is None or (a.get("seen_pos") or 99) < (prev[0].get("seen_pos") or 99) or (clase == "militar" and prev[1] != "militar"):
            vistos_hex[hx] = (a, clase if prev is None or clase == "militar" else prev[1])
    def _get_ac(url):
        """adsb.lol a veces responde 429 (demasiadas consultas seguidas): espera y reintenta una vez."""
        try: return get(url).json().get("ac", []) or []
        except Exception as e:
            if "429" not in str(e): raise
            time.sleep(20); return get(url).json().get("ac", []) or []
    for url in FUENTES_MIL:
        try:
            for a in _get_ac(url):
                if en_caja(a.get("lat"), a.get("lon"), CARIBE): _tomar(a, "militar")
        except Exception as e:
            print("  ! adsb mil", url.split("/")[2], str(e)[:60])
    for url in FUENTES_PR:
        try:
            for a in _get_ac(url):
                cs = (a.get("flight") or "").strip()
                mil = bool((a.get("dbFlags") or 0) & 1) or (a.get("t") or "") in TIPOS_CLAVE
                # sin nombre de vuelo ni matrícula, o con código anónimo (~): no se puede saber quién es
                sin_id = (not cs and not a.get("r")) or str(a.get("hex", "")).startswith("~")
                if mil or sin_id: _tomar(a, "militar" if mil else "no identificada")
        except Exception as e:
            print("  ! adsb punto", url.split("/")[2], str(e)[:60])
    vistas = list(vistos_hex.values())
    print(f"  aeronaves militares/no identificadas vistas: {len(vistas)}")
    ahora = NOW.isoformat(timespec="minutes")
    for a, clase in vistas:
        hx = a.get("hex", "?")
        reg = {"hex": hx, "callsign": (a.get("flight") or "").strip() or a.get("r") or "sin identificar",
               "tipo": a.get("t") or "?", "desc": TIPOS_CLAVE.get(a.get("t") or "", ""), "clase": clase,
               "pais": pais_icao(hx), "lat": round(a["lat"], 2), "lon": round(a["lon"], 2),
               "alt": a.get("alt_baro"), "visto_utc": ahora,
               "dist_pr_km": round(km(a["lat"], a["lon"], 18.22, -66.59))}
        punto = {"lat": reg["lat"], "lon": reg["lon"], "t": ahora, "rumbo": a.get("track"), "nudos": a.get("gs"), "alt": a.get("alt_baro")}
        previo = next((x for x in log if x["hex"] == hx), None)
        if previo:
            tr = previo.get("trazas", []); previo.update(reg); previo["trazas"] = tr
        else:
            reg["primera_vez_utc"] = ahora; log.append(reg); nuevas.append(reg); previo = reg
        tr = previo.setdefault("trazas", [])
        if not tr or tr[-1]["t"] != ahora: tr.append(punto)
    lim3 = (NOW - timedelta(hours=3)).isoformat()
    for x in log:
        if _es_dron(x) or x.get("clase") == "no identificada":
            # drones y no identificados: estela completa mientras el transpondedor siga encendido
            # (un hueco de más de 45 min sin señal cuenta como apagado y empieza estela nueva)
            tr = x.get("trazas", []); ini = 0
            for i in range(1, len(tr)):
                if (datetime.fromisoformat(tr[i]["t"]) - datetime.fromisoformat(tr[i-1]["t"])).total_seconds() > 45 * 60: ini = i
            tr = tr[ini:]
            if tr and (NOW - datetime.fromisoformat(tr[-1]["t"])).total_seconds() > 3 * 3600: tr = []
            x["trazas"] = tr[-150:]
        else:
            x["trazas"] = [p for p in x.get("trazas", []) if p["t"] >= lim3][-6:]
    log.sort(key=lambda x: x["visto_utc"], reverse=True); del log[200:]
    raras = [x for x in nuevas if x["pais"] not in ("EE. UU.",) or x["clase"] == "no identificada"]
    n = 0
    if any(x["pais"] in ("Rusia", "China", "Irán", "Venezuela", "Cuba") and x["clase"] == "militar" for x in nuevas): n = 2
    elif raras: n = 1
    if nuevas:
        out.append(senal("ADS-B (adsb.lol)", "Aeronaves cerca de PR", n,
                         f"{len(nuevas)} aeronave(s) militar(es)/no identificada(s) nuevas cerca de PR/Caribe",
                         ", ".join(f"{x['callsign']} ({x['pais']}, {x['tipo']})" for x in nuevas[:6]),
                         url="https://adsb.lol/?mil", clave=f"avion-{NOW:%Y%m%d%H%M}", seccion="militar"))
    return out

def f_buques():
    """Reportes de buques militares en el Caribe: USNI Fleet Tracker, avisos NAVAREA IV y prensa (con fecha)."""
    out = []
    log = ESTADO_REF.setdefault("log_buques", [])
    claves = {x["id"] for x in log}
    def agregar(fecha, fuente, texto, url):
        i = hashlib.sha1((fuente + texto[:120]).encode()).hexdigest()[:12]
        if i not in claves:
            log.append({"id": i, "fecha_utc": fecha, "fuente": fuente, "texto": texto[:300], "url": url})
            claves.add(i); return True
        return False
    nuevos = 0
    # 1) USNI Fleet and Marine Tracker (semanal, ubica portaaviones y grupos anfibios)
    try:
        x = ET.fromstring(get("https://news.usni.org/feed").content)
        ns = {"c": "http://purl.org/rss/1.0/modules/content/"}
        for it in x.iter("item"):
            tit = it.findtext("title", "")
            if "Fleet" not in tit or "Tracker" not in tit: continue
            fecha = datetime.strptime(it.findtext("pubDate"), "%a, %d %b %Y %H:%M:%S %z").isoformat(timespec="minutes")
            txt = re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", it.findtext("c:encoded", "", ns)))
            for m in re.finditer(r"[^.]*(Caribbean|Puerto Rico|Venezuela|Cuba|4th Fleet|U\.S\. Southern Command|SOUTHCOM)[^.]*\.", txt):
                nuevos += agregar(fecha, "USNI Fleet Tracker", m.group(0).strip(), it.findtext("link", ""))
            break
    except Exception as e:
        print("  ! USNI", e)
    # 2) Avisos de navegación NAVAREA IV (NGA): ejercicios militares, zonas peligrosas
    try:
        d = get("https://msi.nga.mil/api/publications/broadcast-warn",
                params={"navArea": "4", "status": "active", "output": "json"}).json()
        for w in d.get("broadcast-warn", []):
            t = (w.get("text") or "").replace("\n", " ")
            if re.search(r"CARIBBEAN|PUERTO RICO|VIRGIN|MONA|ANEGADA", t) and re.search(r"MILITARY|NAVAL|GUNNERY|MISSILE|ROCKET|HAZARDOUS OPERATIONS|EXERCISE|SUBMARINE", t):
                nuevos += agregar(w.get("issueDate") or NOW.isoformat(timespec="minutes"), "Aviso NAVAREA IV (NGA)",
                                  t, "https://msi.nga.mil/NavWarnings")
    except Exception as e:
        print("  ! NGA", e)
    # 3) Prensa: buques de guerra en el Caribe / cerca de PR
    try:
        naval = re.compile(r"warship|destroyer|carrier|frigate|submarine|amphibious|navy|naval|uss |coast guard cutter|corvette|buque|fragata|submarino|armada", re.I)
        zona = re.compile(r"caribbean|puerto rico|venezuela|cuba|caribe|virgin islands|dominican|haiti|jamaica|trinidad|curaçao|curacao", re.I)
        for a in _rss('(warship OR destroyer OR "aircraft carrier" OR frigate OR submarine OR "amphibious ready group" OR "Navy ship") (Caribbean OR "Puerto Rico" OR Venezuela OR Cuba)', "en")[:25]:
            if not (naval.search(a["titulo"]) and zona.search(a["titulo"])): continue
            if (NOW - a["t"]).total_seconds() <= 3 * 86400:
                nuevos += agregar(a["t"].isoformat(timespec="minutes"), "Prensa: " + (a["medio"] or "?"),
                                  a["titulo"].rsplit(" - ", 1)[0], a["url"])
    except Exception as e:
        print("  ! prensa buques", e)
    log.sort(key=lambda x: x["fecha_utc"], reverse=True); del log[100:]
    if nuevos:
        out.append(senal("Buques (reportes)", "Buques militares Caribe", 1,
                         f"{nuevos} reporte(s) nuevo(s) de buques militares en el Caribe",
                         log[0]["texto"][:200] if log else "", url=log[0]["url"] if log else "",
                         clave=f"buques-{NOW:%Y%m%d%H}", seccion="militar"))
    return out

PUERTOS = [
    ("sanjuan", "🇵🇷 Puerto de San Juan (Puerto Nuevo / Isla Grande)", "Recibe la mayoría de los contenedores de la isla",
     '("Port of San Juan" OR "San Juan harbor" OR "puerto de San Juan" OR "Puerto Nuevo" OR "Isla Grande" OR "Sector San Juan") (closed OR closure OR cerrado OR cierre OR "port condition" OR "security zone" OR "Coast Guard" OR huelga)'),
    ("jax", "🇺🇸 JAXPORT — Jacksonville, Florida", "≈85–90 % de la carga EE. UU. ↔ PR (Crowley, TOTE, Trailer Bridge)",
     '(JAXPORT OR "Port of Jacksonville" OR "Blount Island" OR "Talleyrand") (closed OR closure OR "port condition" OR shutdown OR strike OR "security zone" OR halted)'),
    ("everglades", "🇺🇸 Port Everglades, Florida", "Combustible y carga hacia el Caribe",
     '("Port Everglades") (closed OR closure OR "port condition" OR shutdown OR strike OR "security zone")'),
    ("houston", "🇺🇸 Puerto de Houston, Texas", "Combustibles y carga a granel (Jones Act)",
     '("Port of Houston" OR "Houston Ship Channel") (closed OR closure OR "port condition" OR shutdown OR strike)'),
    ("sur", "🇵🇷 Ponce / Peñuelas / Guayanilla", "Combustibles y gas natural para generar electricidad",
     '(Ponce OR Peñuelas OR Guayanilla OR EcoEléctrica) (puerto OR muelle OR gas OR combustible) (cerrado OR cierre OR suspendido OR emergencia)'),
    ("navieras", "🚢 Navieras a PR (Crowley · TOTE · Trailer Bridge)", "Las líneas que traen la carga a PR",
     '(Crowley OR "TOTE Maritime" OR "Trailer Bridge") ("Puerto Rico") (suspend OR delay OR cancel OR halt OR strike OR "service disruption")'),
    ("estibadores", "⚓ Estibadores (huelga ILA, costa Este)", "Una huelga portuaria frena el abastecimiento",
     '(ILA OR longshoremen OR "port strike" OR "dockworkers") ("East Coast" OR "Gulf Coast" OR Jacksonville OR "Puerto Rico") (strike OR walkout OR huelga)'),
]
PUERTOS_EST = []
GRAVES_PUERTO = ["closed", "closure", "cerrado", "cierre", "shut", "halt", "suspend", "strike", "huelga",
                 "zulu", "x-ray", "yankee", "security zone", "evacuat"]

def f_puertos():
    """Estado de los puertos que abastecen a PR, según prensa reciente (48 h)."""
    out = []
    for clave, nombre, rol, q in PUERTOS:
        try:
            arts = [a for a in _rss(q, "es" if clave == "sur" else "en") if (NOW - a["t"]).total_seconds() <= 48 * 3600]
        except Exception as e:
            PUERTOS_EST.append({"clave": clave, "nombre": nombre, "rol": rol, "estado": "sin datos",
                                "nivel": 1, "reportes": [], "error": str(e)[:80]}); continue
        nombres = {"sanjuan": r"san juan|puerto nuevo|isla grande", "jax": r"jaxport|jacksonville|blount|talleyrand",
                   "everglades": r"everglades", "houston": r"houston", "sur": r"ponce|peñuelas|penuelas|guayanilla|ecoeléctrica|ecoelectrica",
                   "navieras": r"crowley|tote|trailer bridge", "estibadores": r"ila|longshore|dockworker|port strike|estibador"}[clave]
        malos = [a for a in arts if re.search(nombres, a["titulo"], re.I) and any(g in a["titulo"].lower() for g in GRAVES_PUERTO)]
        medios = {a["medio"] for a in malos if a["medio"]}
        nivel = 0 if not malos else 1 if len(medios) < 2 else 2 if len(medios) < 4 else 3
        estado = {0: "Sin reportes de cierre", 1: "Un reporte sin confirmar", 2: "Varios reportes de cierre o problemas",
                  3: "Probable cierre o interrupción"}[nivel]
        PUERTOS_EST.append({"clave": clave, "nombre": nombre, "rol": rol, "estado": estado, "nivel": nivel,
                            "reportes": [{"hora_utc": a["t"].isoformat(timespec="minutes"), "titulo": a["titulo"][:200],
                                          "url": a["url"]} for a in malos[:5]],
                            "revisados": len(arts)})
        if nivel >= 1:
            out.append(senal("Puertos (prensa)", "Puertos y suministros", nivel, f"{nombre}: {estado}",
                             malos[0]["titulo"][:200] if malos else "", url=malos[0]["url"] if malos else "",
                             clave=f"puerto-{clave}-{nivel}-{NOW:%Y%m%d}", seccion="pr"))
        time.sleep(1)
    return out

# ------------------------------------------------------------------ restricciones aéreas (FAA)
TFRS = []          # restricciones de vuelo para el panel
ESPACIO_AEREO = {}  # ground stops / cierres de aeropuertos
AEROP_PR = {"SJU", "BQN", "PSE", "MAZ", "NRR", "SIG", "VQS", "CPX"}

def _fecha_tfr(s):
    try:
        return datetime.strptime(s, "%m/%d/%Y").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None

def f_restricciones_aereas():
    """FAA: restricciones temporales de vuelo (TFR) por seguridad nacional, VIP e instrucciones especiales."""
    out = []
    d = get("https://tfr.faa.gov/tfrapi/exportTfrList").json()
    hist = ESTADO_REF.setdefault("tfr_vistos", {})
    nuevos_seg, en_pr = [], []
    for t in d:
        nid = t.get("notam_id", "?"); tipo = t.get("type", ""); est = t.get("state", "")
        creado = _fecha_tfr(t.get("creation_date"))
        es_nuevo = nid not in hist
        if es_nuevo: hist[nid] = NOW.isoformat(timespec="minutes")
        reciente = creado is not None and (NOW - creado).total_seconds() <= 48 * 3600
        seg = tipo in ("SECURITY", "SPECIAL", "VIP")
        pr = est == "PR" or t.get("facility") == "ZSU"
        nacional = est == "USA" and t.get("facility") == "FDC"
        reg = {"id": nid, "tipo": tipo, "estado": est, "centro": t.get("facility", ""),
               "lugar": (t.get("description") or "").strip()[:160], "creado": t.get("creation_date", ""),
               "pr": pr, "nacional": nacional, "nuevo": reciente,
               "url": "https://tfr.faa.gov/tfr3/?page=detail_" + nid.replace("/", "_")}
        if pr or nacional or (seg and reciente):
            TFRS.append(reg)
        if pr: en_pr.append(reg)
        if seg and reciente: nuevos_seg.append(reg)
    # limpiar vistos viejos
    for k in [k for k, v in hist.items() if v < (NOW - timedelta(days=30)).isoformat()]:
        hist.pop(k, None)
    TFRS.sort(key=lambda r: (not r["pr"], not r["nacional"], not r["nuevo"], r["id"]), reverse=False)
    # señales
    pr_nuevos = [r for r in en_pr if r["nuevo"]]
    if pr_nuevos:
        out.append(senal("FAA TFR (oficial)", "Restricción aérea", 2,
                         f"Nueva restricción de vuelo en Puerto Rico: {pr_nuevos[0]['tipo']} — {pr_nuevos[0]['lugar'][:80]}",
                         f"NOTAM {pr_nuevos[0]['id']}", url=pr_nuevos[0]["url"], clave=f"tfr-{pr_nuevos[0]['id']}",
                         alcance="familia", seccion="pr"))
    nac = [r for r in nuevos_seg if r["nacional"]]
    if nac:
        out.append(senal("FAA TFR (oficial)", "Restricción aérea", 2,
                         f"{len(nac)} instrucción(es) especial(es) de seguridad NACIONAL nueva(s) (FAA/FDC)",
                         "; ".join(r["id"] for r in nac[:6]), url="https://tfr.faa.gov/", clave=f"tfrnac-{NOW:%Y%m%d}",
                         seccion="eeuu"))
    base = ESTADO_REF.setdefault("tfr_base", [])
    base.append(len(nuevos_seg)); del base[:-144]
    med = sorted(base[:-1])[len(base[:-1]) // 2] if len(base) > 12 else None
    if med is not None and len(nuevos_seg) >= max(10, 2.5 * med):
        out.append(senal("FAA TFR (oficial)", "Restricción aérea", 2,
                         f"Aumento inusual de restricciones de seguridad: {len(nuevos_seg)} nuevas en 48 h (normal ≈{med})",
                         url="https://tfr.faa.gov/", clave=f"tfrsurge-{NOW:%Y%m%d%H}", seccion="eeuu"))
    return out

def f_espacio_aereo():
    """FAA NAS Status: ground stops y cierres de aeropuertos (PR y todo EE. UU.)."""
    out = []
    x = ET.fromstring(get("https://nasstatus.faa.gov/api/airport-status-information").content)
    gs, cierres, gdp, gdemoras = [], [], [], []
    for dt in x.findall("Delay_type"):
        nombre = dt.findtext("Name", "")
        if "Ground Stop" in nombre:
            for p in dt.iter("Program"):
                gs.append({"arpt": p.findtext("ARPT", ""), "motivo": p.findtext("Reason", ""), "fin": p.findtext("End_Time", "")})
        elif "Closure" in nombre:
            for a in dt.iter("Airport"):
                cierres.append({"arpt": a.findtext("ARPT", ""), "motivo": (a.findtext("Reason", "") or "")[:120],
                                "inicio": a.findtext("Start", ""), "fin": a.findtext("Reopen", "")})
        elif "General Arrival" in nombre:
            for g in dt.iter("Delay"):
                gdemoras.append({"arpt": g.findtext("ARPT", ""), "motivo": g.findtext("Reason", "")})
        elif "Ground Delay" in nombre:
            for g in dt.iter("Ground_Delay"):
                gdp.append({"arpt": g.findtext("ARPT", ""), "motivo": g.findtext("Reason", "")})
    ESPACIO_AEREO.update({"ground_stops": gs, "cierres": cierres, "demoras_programadas": gdp, "demoras": gdemoras,
                          "actualizado": x.findtext("Update_Time", "")})
    seguridad = [g for g in gs + cierres if re.search(r"secur|threat|military|national|equipment outage|comm", g["motivo"], re.I)]
    pr = [g for g in gs + cierres if g["arpt"] in AEROP_PR]
    if len(gs) >= 15:
        out.append(senal("FAA NAS (oficial)", "Espacio aéreo", 3, f"{len(gs)} aeropuertos en ground stop a la vez en EE. UU.",
                         ", ".join(g["arpt"] for g in gs[:20]), url="https://nasstatus.faa.gov/",
                         clave=f"gsmasivo-{NOW:%Y%m%d%H}", seccion="eeuu"))
    if seguridad:
        out.append(senal("FAA NAS (oficial)", "Espacio aéreo", 2,
                         f"Ground stop o cierre por motivo de seguridad/comunicaciones: {', '.join(g['arpt'] for g in seguridad[:6])}",
                         seguridad[0]["motivo"], url="https://nasstatus.faa.gov/", clave=f"gsseg-{NOW:%Y%m%d%H}", seccion="eeuu"))
    if pr:
        out.append(senal("FAA NAS (oficial)", "Espacio aéreo", 2,
                         f"Aeropuerto de PR afectado: {', '.join(g['arpt'] for g in pr)}", pr[0]["motivo"],
                         url="https://nasstatus.faa.gov/", clave=f"gspr-{NOW:%Y%m%d%H}", alcance="familia", seccion="pr"))
    return out

# ------------------------------------------------------------------ interrupciones de servicios e internet
INTERRUPCIONES = []   # tabla del panel: qué servicio/proveedor falla, desde cuándo y según qué fuente
NETBLOCKS = []
ISP_GRANDES = re.compile(r"ATT|AT&T|VERIZON|CELLCO|T-MOBILE|TMOBILE|COMCAST|CHARTER|SPECTRUM|COX|LUMEN|LEVEL3|CENTURYLINK|"
                         r"FRONTIER|STARLINK|SPACEX|CLARO|LIBERTY|TELECOMUNICACIONES|PRTC|CRITICAL HUB|AERONET|WORLDNET|"
                         r"OPTIMUM|ALTICE|WINDSTREAM|CABLEVISION|GOOGLE-FIBER|AMAZON|CLOUDFLARE|AKAMAI|MICROSOFT|GOOGLE", re.I)

PR_TXT = re.compile(r"puerto rico|\bPR\b|claro|liberty|prtc|critical hub|aeronet|worldnet|san juan|luma|islas v[ií]rgenes|virgin islands", re.I)
US_TXT = re.compile(r"united states|\bUS\b|U\.S\.|EE\. ?UU|usa|north america|virginia|ohio|oregon|california|florida|texas|"
                    r"new york|at&t|verizon|t-mobile|comcast|xfinity|spectrum|cox|starlink|apple|icloud|imessage|facetime|whatsapp|"
                    r"google|gmail|youtube|microsoft|outlook|teams|azure|aws|amazon|cloudflare|twilio|meta|instagram|facebook|"
                    r"github|discord|zoom|slack|openai|chatgpt|reddit|dropbox|911|netflix|spotify", re.I)
OTRO_PAIS = re.compile(r"france|francia|germany|alemania|uae|bahrain|india|pakistan|ukraine|ucrania|iran|irán|iraq|russia|rusia|"
                       r"china|côte d|ivoire|iceland|islandia|brazil|brasil|japan|japón|europe|europa|asia|africa|áfrica|"
                       r"australia|singapore|telekom germany|mexico|méxico|venezuela|cuba|colombia", re.I)

def _fecha_iso(v):
    if not v: return ""
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(timezone.utc).isoformat(timespec="minutes")
    except ValueError:
        pass
    try:
        from email.utils import parsedate_to_datetime
        return parsedate_to_datetime(str(v)).astimezone(timezone.utc).isoformat(timespec="minutes")
    except Exception:
        return str(v)

def _proximidad(nombre, estado, zona, tipo):
    """0 = afecta a Puerto Rico · 1 = EE. UU. (puede interferir con PR) · 2 = resto del mundo."""
    txt = f"{nombre} {estado}"
    zonas = {z.strip().upper() for z in (zona or "").replace(";", ",").split(",") if z.strip()}
    if zonas & {"PR", "VI"} or PR_TXT.search(txt): return 0
    if OTRO_PAIS.search(txt) and not (zonas & {"US"}): return 2
    if zonas & {"US"} or US_TXT.search(txt): return 1
    if tipo.startswith("País") or "NetBlocks" in tipo: return 2
    return 1

def _int(nombre, tipo, fuente, desde, estado, nivel, url, zona=""):
    INTERRUPCIONES.append({"nombre": nombre[:90], "tipo": tipo, "fuente": fuente, "desde_utc": _fecha_iso(desde),
                           "estado": estado[:200], "nivel": nivel, "url": url, "zona": zona,
                           "prox": _proximidad(nombre, estado, zona, tipo)})

def f_cloudflare_radar():
    """Cloudflare Radar (requiere token gratis CLOUDFLARE_RADAR_TOKEN): cortes y anomalías de tráfico."""
    tok = os.getenv("CLOUDFLARE_RADAR_TOKEN") or os.getenv("CLOUDFLARE_API_TOKEN")
    if not tok:
        raise RuntimeError("falta el token gratis CLOUDFLARE_RADAR_TOKEN")
    h = dict(UA); h["Authorization"] = f"Bearer {tok}"
    out = []
    base = "https://api.cloudflare.com/client/v4/radar"
    # 1) Outage Center: cortes verificados (7 días) en todo el mundo; resaltar PR/EE. UU.
    r = requests.get(f"{base}/annotations/outages", params={"dateRange": "7d", "limit": 100, "format": "json"},
                     headers=h, timeout=TIMEOUT); r.raise_for_status()
    for a in r.json()["result"]["annotations"]:
        locs = [l.get("code", "") if isinstance(l, dict) else str(l) for l in (a.get("locationsDetails") or a.get("locations") or [])]
        asns = [x.get("name", "") for x in (a.get("asnsDetails") or [])]
        activo = not a.get("endDate")
        nuestro = any(c in ("US", "PR", "VI") for c in locs)
        nivel = (3 if activo else 1) if nuestro else (1 if activo else 0)
        nombre = ", ".join(asns[:3]) or ", ".join(locs[:4]) or "Corte de internet"
        causa = (a.get("outage") or {}).get("outageCause", "") or ""
        if "PR" in locs and re.search(r"power|electric", causa + " " + (a.get("description") or ""), re.I):
            RADAR_PR_ELECTRICO.append({"activo": activo, "inicio": a.get("startDate", ""),
                                       "texto": f"Corte de internet por causa eléctrica: {a.get('description') or causa}"})
        _int(nombre, "Proveedor/ISP" if asns else "País/región", "Cloudflare Radar (Outage Center)",
             a.get("startDate", ""), f"{'ACTIVO' if activo else 'terminado'} · {a.get('outage', {}).get('outageCause', '')} · "
             f"{a.get('description') or ''}", nivel, a.get("linkedUrl") or "https://radar.cloudflare.com/outage-center",
             ",".join(locs))
        if nuestro and activo:
            out.append(senal("Cloudflare Radar", "Interrupción internet", 3, f"Corte de internet activo en {','.join(locs)}: {nombre}",
                             a.get("description") or "", url="https://radar.cloudflare.com/outage-center",
                             clave=f"cfout-{a.get('id')}", alcance="familia", seccion="pr" if "PR" in locs else "eeuu"))
    # 2) Anomalías de tráfico detectadas automáticamente en PR y EE. UU. (48 h)
    for loc in ("PR", "US"):
        r = requests.get(f"{base}/traffic_anomalies", params={"dateRange": "2d", "location": loc, "limit": 50, "format": "json"},
                         headers=h, timeout=TIMEOUT)
        if not r.ok: continue
        for an in r.json()["result"].get("trafficAnomalies", []):
            asn = (an.get("asnDetails") or {}).get("name") or (an.get("locationDetails") or {}).get("name") or loc
            activo = not an.get("endDate")
            _int(asn, "Anomalía de tráfico", "Cloudflare Radar", an.get("startDate", ""),
                 f"{'ACTIVA' if activo else 'terminada'} · {an.get('status', '')} · {an.get('type', '')}",
                 2 if activo else 0, "https://radar.cloudflare.com/traffic/" + loc.lower(), loc)
            if activo and an.get("status") == "VERIFIED":
                out.append(senal("Cloudflare Radar", "Interrupción internet", 2, f"Anomalía de tráfico verificada en {loc}: {asn}",
                                 url="https://radar.cloudflare.com/traffic/" + loc.lower(), clave=f"cfan-{an.get('uuid')}",
                                 alcance="familia", seccion="pr" if loc == "PR" else "eeuu"))
    return out

def f_netblocks():
    """NetBlocks (su canal público en Mastodon): cortes nacionales confirmados."""
    out = []
    x = ET.fromstring(get("https://mastodon.social/@netblocks.rss").content)
    for it in list(x.iter("item"))[:15]:
        try:
            t = datetime.strptime(it.findtext("pubDate"), "%a, %d %b %Y %H:%M:%S %z")
        except (TypeError, ValueError):
            continue
        txt = html.unescape(re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", it.findtext("description", "")))).strip()
        NETBLOCKS.append({"hora_utc": t.isoformat(timespec="minutes"), "texto": txt[:400], "url": it.findtext("link", "")})
        # Solo si el corte es EN EE. UU. o PR (no cuando EE. UU. solo se menciona, p. ej. "as the U.S. targets Iran")
        nuestro = re.search(r"(?:show|shows|in|across|affecting|hits?|disrupt\w*)\s+(?:#\s*)?(?:the\s+)?(?:United States|USA?\b|U\.S\.)|"
                            r"Puerto ?Rico|nationwide in the US|\b(?:AT&T|Verizon|T-Mobile|Comcast|Spectrum|Liberty)\b", txt)
        reciente = (NOW - t).total_seconds() <= 24 * 3600
        if reciente:
            _int(txt[:90], "País (NetBlocks)", "NetBlocks", t.isoformat(timespec="minutes"), txt[:200],
                 3 if nuestro and "Confirmed" in txt else 2 if nuestro else 1, it.findtext("link", ""))
        if nuestro and reciente:
            out.append(senal("NetBlocks", "Interrupción internet", 3 if "Confirmed" in txt else 2,
                             "NetBlocks reporta interrupción que afecta a EE. UU./PR", txt[:250], url=it.findtext("link", ""),
                             clave=f"nb-{it.findtext('guid', '')}", seccion="eeuu"))
    return out

def f_ioda_isp():
    """IODA por proveedor (ASN): caídas de ISPs grandes de EE. UU. y de cualquier ISP de PR."""
    out = []
    until = int(time.time()); frm = until - 3 * 3600
    for pais in ("PR", "US"):
        d = get("https://api.ioda.inetintel.cc.gatech.edu/v2/outages/alerts",
                params={"entityType": "asn", "relatedTo": f"country/{pais}", "from": frm, "until": until, "limit": 500}).json()
        peor = {}
        for a in d.get("data") or []:
            if a.get("level") != "critical": continue
            hv = a.get("historyValue") or 0; v = a.get("value") or 0
            caida = (1 - v / hv) * 100 if hv else 0
            nombre = a["entity"]["name"]
            if pais == "US" and not ISP_GRANDES.search(nombre): continue
            if caida < (20 if pais == "PR" else 30): continue
            if caida > peor.get(nombre, (0,))[0]:
                peor[nombre] = (caida, a.get("datasource"), a.get("time"), a["entity"]["code"])
        for nombre, (caida, src, t, code) in peor.items():
            n = 2 if caida < 60 else 3
            desde = datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="minutes") if t else ""
            _int(nombre, "Proveedor/ISP", "IODA (Georgia Tech)", desde, f"-{caida:.0f}% ({src})", n,
                 f"https://ioda.inetintel.cc.gatech.edu/asn/{code}", pais)
            out.append(senal("IODA", "Interrupción internet", n, f"Caída del proveedor {nombre} ({pais}): -{caida:.0f}%",
                             f"Fuente de datos: {src}", url=f"https://ioda.inetintel.cc.gatech.edu/asn/{code}",
                             clave=f"iodaasn-{code}-{NOW:%Y%m%d%H}", alcance="familia", seccion="pr" if pais == "PR" else "eeuu"))
    return out

# Páginas de estado oficiales de las empresas que mueven los datos del mundo.
# grande=True: si falla, se caen muchos otros servicios (nubes, redes de entrega, correo y oficina).
EMPRESAS_STATUSPAGE = [   # (nombre, página pública, grupo, grande)
    ("Cloudflare", "https://www.cloudflarestatus.com", "Nube e internet", True),
    ("Akamai", "https://www.akamaistatus.com", "Nube e internet", True),
    ("DigitalOcean", "https://status.digitalocean.com", "Nube e internet", False),
    ("Akamai Cloud (Linode)", "https://status.linode.com", "Nube e internet", False),
    ("Vercel", "https://www.vercel-status.com", "Nube e internet", False),
    ("Netlify", "https://www.netlifystatus.com", "Nube e internet", False),
    ("Zoom", "https://status.zoom.us", "Comunicación y oficina", False),
    ("Discord", "https://discordstatus.com", "Comunicación y oficina", False),
    ("Reddit", "https://www.redditstatus.com", "Comunicación y oficina", False),
    ("Dropbox", "https://status.dropbox.com", "Comunicación y oficina", False),
    ("Box", "https://status.box.com", "Comunicación y oficina", False),
    ("Atlassian (Jira, Confluence)", "https://status.atlassian.com", "Comunicación y oficina", False),
    ("Notion", "https://www.notion-status.com", "Comunicación y oficina", False),
    ("Figma", "https://status.figma.com", "Comunicación y oficina", False),
    ("Twilio (SMS y llamadas)", "https://status.twilio.com", "Comunicación y oficina", True),
    ("Shopify", "https://www.shopifystatus.com", "Pagos y comercio", False),
    ("Square", "https://issquareup.com", "Pagos y comercio", False),
    ("Coinbase", "https://status.coinbase.com", "Pagos y comercio", False),
    ("Robinhood", "https://status.robinhood.com", "Pagos y comercio", False),
    ("Plaid (bancos en apps)", "https://status.plaid.com", "Pagos y comercio", False),
    ("HubSpot", "https://status.hubspot.com", "Pagos y comercio", False),
    ("OpenAI / ChatGPT", "https://status.openai.com", "IA y desarrollo", False),
    ("Claude (Anthropic)", "https://status.claude.com", "IA y desarrollo", False),
    ("GitHub", "https://www.githubstatus.com", "IA y desarrollo", True),
    ("npm", "https://status.npmjs.org", "IA y desarrollo", False),
    ("Docker", "https://www.dockerstatus.com", "IA y desarrollo", False),
    ("MongoDB Cloud", "https://status.mongodb.com", "Datos y seguridad", False),
    ("Snowflake", "https://status.snowflake.com", "Datos y seguridad", False),
    ("Elastic Cloud", "https://status.elastic.co", "Datos y seguridad", False),
    ("Palo Alto Networks", "https://status.paloaltonetworks.com", "Datos y seguridad", True),
    ("New Relic", "https://status.newrelic.com", "Datos y seguridad", False),
    ("Supabase", "https://status.supabase.com", "Datos y seguridad", False),
    ("Epic Games", "https://status.epicgames.com", "Comunicación y oficina", False),
]
EMPRESAS = []   # tabla del panel: estado de cada empresa según su página oficial
_EST_TXT = {0: "Funciona normal", 1: "Problemas menores", 2: "Problemas importantes", 3: "Caída grave"}
US_REG = re.compile(r"US |U\.S\.|United States|Virginia|Ohio|Oregon|California|Iowa|Texas|Carolina|Chicago|Phoenix|Ashburn|"
                    r"San Jose|Columbus|Shawnee|Boardman|Global|Multi-?region|us-|North America", re.I)

# Incidentes que solo afectan otras partes del mundo: cuentan poco para PR y EE. UU.
FUERA_REG = re.compile(r"\b(Bahrain|Bahr[eé]in|UAE|Dubai|me-(central|south)|eu-|ap-|sa-east|India|INR|France|Francia|Germany|"
                       r"Frankfurt|London|UK\b|Ireland|Dublin|Paris|Madrid|Milan|Italy|Spain|Japan|Tokyo|Osaka|Seoul|Korea|"
                       r"Singapore|Sydney|Melbourne|Australia|Mumbai|Hyderabad|Jakarta|Hong Kong|Taiwan|China|Brazil|BR-GRU|"
                       r"S[aã]o Paulo|Santiago|Bogot[aá]|Johannesburg|South Africa|Tel Aviv|Israel|Stockholm|Zurich|"
                       r"Amsterdam|Netherlands|Warsaw|Poland|Europe|EMEA|APAC|LATAM|Canada|Toronto|Montreal)\b", re.I)

def _empresa(nombre, grupo, grande, nivel, url, incidentes, fuente):
    EMPRESAS.append({"nombre": nombre, "grupo": grupo, "grande": grande, "nivel": nivel, "estado": _EST_TXT[nivel],
                     "url": url, "fuente": fuente, "incidentes": incidentes[:4]})
    for inc in incidentes[:3]:
        _int(f"{nombre}: {inc['titulo']}", "Servicio" if not grande else "Nube", f"{nombre} (estado oficial)",
             inc.get("desde", ""), inc.get("detalle", ""), min(2, inc.get("nivel", nivel)), inc.get("url") or url)

def _statuspage(nombre, base, grupo, grande):
    d = get(base + "/api/v2/summary.json").json()
    ind = (d.get("status") or {}).get("indicator", "none")
    incs = []
    for inc in d.get("incidents", []):
        if inc.get("status") in ("resolved", "postmortem"): continue
        n = {"critical": 3, "major": 2, "minor": 1}.get(inc.get("impact"), 1)
        ult = (inc.get("incident_updates") or [{}])[0]
        afect = inc.get("name", "") + " " + " ".join(c.get("name", "") for c in inc.get("components", []))
        if FUERA_REG.search(afect) and not US_REG.search(afect): n = 1      # solo fuera de PR/EE. UU.
        incs.append({"titulo": inc.get("name", "")[:140], "nivel": n, "desde": inc.get("created_at", ""),
                     "detalle": (ult.get("body") or inc.get("status", ""))[:220], "url": inc.get("shortlink") or base})
    caidos = [c for c in d.get("components", []) if c.get("status") in ("major_outage", "partial_outage")
              and not (FUERA_REG.search(c.get("name", "")) and not US_REG.search(c.get("name", "")))]
    # el indicador general no distingue regiones: manda lo que digan los incidentes y componentes de aquí
    nivel = max([1 if ind in ("minor", "major", "critical") else 0] + [i["nivel"] for i in incs])
    if any(c["status"] == "major_outage" for c in caidos): nivel = max(nivel, 2)
    if ind == "maintenance" and not incs: nivel = 0
    _empresa(nombre, grupo, grande, nivel, base, incs, "Statuspage oficial")

def _rss_items(url):
    return list(ET.fromstring(get(url).content).iter("item"))

def _texto(h):
    return re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", h or "")).strip()

def f_servicios():
    """Estado oficial de las grandes de la tecnología: Amazon, Microsoft, Google, Apple, Oracle, IBM, Meta y más."""
    out = []
    def intentar(nombre, fn):
        try: fn()
        except Exception as e: print("  ! estado", nombre, str(e)[:120])

    def aws():
        raw = requests.get("https://health.aws.amazon.com/public/currentevents", headers=UA, timeout=TIMEOUT).content
        evs = json.loads(raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig"))
        incs = []
        for ev in evs:
            if NOW.timestamp() - int(ev.get("date", 0)) > 3 * 86400: continue
            reg = ev.get("region_name", "")
            n = (2 if str(ev.get("status")) in ("2", "3") else 1) if US_REG.search(reg) else 1
            incs.append({"titulo": f"{ev.get('service_name', '')} ({reg})", "nivel": n,
                         "desde": datetime.fromtimestamp(int(ev.get("date", 0)), timezone.utc).isoformat(timespec="minutes"),
                         "detalle": (ev.get("summary") or "")[:220]})
        _empresa("Amazon Web Services (AWS)", "Nube e internet", True, max([0] + [i["nivel"] for i in incs]),
                 "https://health.aws.amazon.com/health/status", incs, "AWS Health")
    def azure():
        incs = [{"titulo": it.findtext("title", "")[:140], "nivel": 2, "desde": it.findtext("pubDate", ""),
                 "detalle": _texto(it.findtext("description", ""))[:220], "url": it.findtext("link", "")}
                for it in _rss_items("https://azure.status.microsoft/en-us/status/feed/")]
        _empresa("Microsoft Azure", "Nube e internet", True, 2 if incs else 0, "https://azure.status.microsoft/", incs, "Azure Status")
    def m365():
        incs = [{"titulo": f"{p.get('ServiceDisplayName')}: {p.get('Title') or p.get('Status')}"[:140],
                 "nivel": 2 if re.search(r"Interruption|Outage|Degradation", p.get("Status", ""), re.I) else 1,
                 "desde": p.get("LastUpdatedTime", ""), "detalle": _texto(p.get("Message"))[:220]}
                for p in get("https://status.cloud.microsoft/api/posts/m365Consumer").json() if p.get("Status") != "Operational"]
        _empresa("Microsoft 365, Outlook y Teams", "Comunicación y oficina", True, max([0] + [i["nivel"] for i in incs]),
                 "https://status.cloud.microsoft/", incs, "Microsoft Service Status")
    def gcloud():
        incs = []
        for i in get("https://status.cloud.google.com/incidents.json").json():
            if i.get("end"): continue
            locs = " ".join(l.get("title", "") for l in i.get("currently_affected_locations", []))
            n = {"high": 3, "medium": 2}.get(i.get("severity"), 1)
            if locs and not US_REG.search(locs) and "Multi" not in locs: n = min(n, 1)
            incs.append({"titulo": f"{i.get('service_name', '')}: {(i.get('external_desc') or '')[:110]}", "nivel": n,
                         "desde": i.get("begin", ""), "detalle": locs[:220], "url": "https://status.cloud.google.com/" + i.get("uri", "")})
        _empresa("Google Cloud", "Nube e internet", True, max([0] + [i["nivel"] for i in incs]), "https://status.cloud.google.com/", incs, "Google Cloud Status")
    def gworkspace():
        incs = [{"titulo": f"{i.get('service_name', '')}: {(i.get('external_desc') or '')[:110]}",
                 "nivel": 2 if i.get("severity") in ("high", "medium") else 1, "desde": i.get("begin", ""),
                 "detalle": ""} for i in get("https://www.google.com/appsstatus/dashboard/incidents.json").json() if not i.get("end")]
        _empresa("Google (Gmail, YouTube, Drive)", "Comunicación y oficina", True, max([0] + [i["nivel"] for i in incs]),
                 "https://www.google.com/appsstatus/dashboard/", incs, "Google Workspace Status")
    def apple():
        t = get("https://www.apple.com/support/systemstatus/data/system_status_en_US.js").text
        d = json.loads(t[t.find("{"): t.rfind("}") + 1])
        incs = []
        for s in d.get("services", []):
            for ev in s.get("events", []):
                if ev.get("eventStatus") != "ongoing": continue
                n = 3 if ev.get("statusType") == "Outage" else 1 if ev.get("statusType") == "Maintenance" else 2
                incs.append({"titulo": f"{s['serviceName']}: {ev.get('statusType')}", "nivel": n,
                             "desde": ev.get("startDate", ""), "detalle": (ev.get("message") or "")[:220]})
        _empresa("Apple (iCloud, iMessage, App Store)", "Comunicación y oficina", True, max([0] + [i["nivel"] for i in incs]),
                 "https://www.apple.com/support/systemstatus/", incs, "Apple System Status")
    def oracle():
        d = get("https://ocistatus.oraclecloud.com/api/v2/components.json").json()
        incs, vistos = [], set()
        for r in d.get("regionHealthReports", []):
            for sv in r.get("serviceHealthReports", []):
                st = sv.get("serviceStatus", "NormalPerformance")
                if st == "NormalPerformance": continue
                us = r.get("geographicAreaName") == "North America"
                n = (3 if "Outage" in st or "Unavailable" in st else 2) if us else 1
                k = (sv.get("serviceName"), r.get("regionName"))
                if k in vistos: continue
                vistos.add(k)
                incs.append({"titulo": f"{sv.get('serviceName')} ({r.get('regionName', '').strip()})", "nivel": n,
                             "detalle": re.sub(r"(?<!^)(?=[A-Z])", " ", st)})
        incs.sort(key=lambda i: -i["nivel"])
        _empresa("Oracle Cloud", "Nube e internet", True, max([0] + [i["nivel"] for i in incs]), "https://ocistatus.oraclecloud.com/", incs, "OCI Status")
    def ibm():
        incs = []
        for it in _rss_items("https://cloud.ibm.com/status/api/notifications/feed.rss"):
            tit = it.findtext("title", "")
            cats = [c.text or "" for c in it.findall("category")]
            if "incident" not in cats or re.match(r"\s*(RESOLVED|CLOSED|COMPLETE)", tit, re.I): continue
            try: t = parsedate_to_datetime(it.findtext("pubDate", ""))
            except Exception: continue
            if (NOW - t).total_seconds() > 2 * 86400: continue
            det = _texto(it.findtext("description", ""))
            us = bool(re.search(r"us-south|us-east|Dallas|Washington|Global|All regions", det, re.I))
            incs.append({"titulo": tit[:140], "nivel": 2 if us else 1, "desde": t.isoformat(timespec="minutes"),
                         "detalle": det[:220], "url": it.findtext("link", "")})
        _empresa("IBM Cloud", "Nube e internet", True, max([0] + [i["nivel"] for i in incs]), "https://cloud.ibm.com/status", incs, "IBM Cloud Status")
    def meta():
        incs = []
        for o in get("https://metastatus.com/data/orgs.json").json():
            for sv in o.get("services", []):
                st = sv.get("status", "")
                if st == "No known issues": continue
                incs.append({"titulo": f"{o.get('name')}: {sv.get('name')}", "nivel": 2 if re.search(r"outage|disrupt", st, re.I) else 1,
                             "desde": sv.get("time") or "", "detalle": st})
        _empresa("Meta (WhatsApp, Instagram, Facebook)", "Comunicación y oficina", True, max([0] + [i["nivel"] for i in incs]),
                 "https://metastatus.com/", incs, "Meta Status")
    def salesforce():
        incs = []
        for i in get("https://api.status.salesforce.com/v1/incidents/active").json():
            n = 2 if i.get("type") == "Disruption" or i.get("affectsAll") else 1
            incs.append({"titulo": f"{i.get('type', 'Incidente')} en {', '.join((i.get('instanceKeys') or [])[:3]) or 'varios servidores'}",
                         "nivel": n, "desde": i.get("createdAt", ""), "detalle": i.get("additionalInformation") or "",
                         "url": "https://status.salesforce.com/"})
        nivel = max([0] + [i["nivel"] for i in incs])
        if nivel == 1 and len(incs) <= 2: nivel = 0 if not any(i.get("detalle") for i in incs) else 1
        _empresa("Salesforce", "Pagos y comercio", False, nivel, "https://status.salesforce.com/", incs, "Salesforce Trust")
    def slack():
        d = get("https://status.slack.com/api/v2.0.0/current").json()
        incs = [{"titulo": inc.get("title", "")[:140], "nivel": 2 if inc.get("type") == "outage" else 1,
                 "desde": inc.get("date_created", ""), "detalle": inc.get("type", ""), "url": inc.get("url", "")}
                for inc in d.get("active_incidents", [])]
        _empresa("Slack", "Comunicación y oficina", False, max([0] + [i["nivel"] for i in incs]), "https://status.slack.com/", incs, "Slack Status")

    for nombre, fn in [("AWS", aws), ("Azure", azure), ("Microsoft 365", m365), ("Google Cloud", gcloud),
                       ("Google Workspace", gworkspace), ("Apple", apple), ("Oracle", oracle), ("IBM", ibm),
                       ("Meta", meta), ("Salesforce", salesforce), ("Slack", slack)]:
        intentar(nombre, fn)
    for nombre, base, grupo, grande in EMPRESAS_STATUSPAGE:
        intentar(nombre, lambda: _statuspage(nombre, base, grupo, grande))

    # Medidor: cuán mal están los gigantes (las grandes pesan el triple)
    if EMPRESAS:
        pts = sum((3 if e["grande"] else 1) * {0: 0, 1: 1, 2: 7, 3: 18}[e["nivel"]] for e in EMPRESAS)
        grandes_mal = [e for e in EMPRESAS if e["grande"] and e["nivel"] >= 2]
        indice = int(min(100, pts))
        nivel = 0 if indice < 30 else 1 if indice < 60 else 2
        if len(grandes_mal) >= 3 or sum(1 for e in grandes_mal if e["nivel"] >= 3) >= 2: nivel, indice = 3, max(indice, 90)
        con = [e for e in EMPRESAS if e["nivel"] >= 1]
        peor = sorted(con, key=lambda e: (-e["nivel"], not e["grande"]))
        motivo = (f"{len(con)} de {len(EMPRESAS)} con problemas: " + ", ".join(e["nombre"].split(" (")[0] for e in peor[:3])) if con \
            else f"Las {len(EMPRESAS)} empresas funcionan normal"
        MEDIDORES.append({"clave": "nube", "icono": "☁️", "nombre": "Gigantes de la tecnología", "indice": indice, "nivel": nivel,
                          "n3": len(con), "n24": len(EMPRESAS), "base": None, "medios3": 0, "motivo": motivo, "titulares": [],
                          "empresas": sorted(EMPRESAS, key=lambda e: (-e["nivel"], not e["grande"], e["nombre"]))})
        if nivel >= 1:
            out.append(senal("Páginas de estado", "Interrupción servicios", nivel,
                             f"☁️ Gigantes de la tecnología: índice {indice}/100 · {motivo}",
                             "; ".join(f"{e['nombre']}: {e['estado']}" for e in peor[:5]),
                             url=peor[0]["url"] if peor else "", clave=f"nube-{nivel}-{NOW:%Y%m%d%H}", seccion="medidores"))
    return out

SERVICIOS_CONOCIDOS = ["AT&T", "Verizon", "T-Mobile", "Comcast", "Xfinity", "Spectrum", "Cox", "Starlink", "Claro", "Liberty",
    "WhatsApp", "iMessage", "FaceTime", "iCloud", "Apple", "Instagram", "Facebook", "Messenger", "Meta", "Signal", "Telegram",
    "YouTube", "Gmail", "Google", "Outlook", "Microsoft 365", "Microsoft Teams", "Teams", "Azure", "AWS", "Amazon", "Alexa",
    "X", "Twitter", "TikTok", "Snapchat", "Discord", "Reddit", "Zoom", "Slack", "ChatGPT", "OpenAI", "Netflix", "Spotify",
    "Disney+", "Hulu", "PlayStation", "Xbox", "Steam", "Roblox", "PayPal", "Venmo", "Cash App", "Zelle", "Chase", "Bank of America",
    "Wells Fargo", "Cloudflare", "Ring", "911"]
COMUNICACION = {"AT&T", "Verizon", "T-Mobile", "Comcast", "Xfinity", "Spectrum", "Cox", "Starlink", "Claro", "Liberty",
                "WhatsApp", "iMessage", "FaceTime", "iCloud", "Messenger", "Signal", "Telegram", "Gmail", "Outlook", "911",
                "Cloudflare", "AWS", "Azure", "Microsoft Teams", "Teams", "Zoom"}

def f_downdetector_prensa():
    """Downdetector no permite lectura automática: se agrupan, por servicio, las noticias que citan sus picos (6 h)."""
    out = []
    arts = [a for a in _rss('Downdetector (outage OR down OR "not working")', "en") if (NOW - a["t"]).total_seconds() <= 6 * 3600]
    arts += [a for a in _rss('Downdetector (caída OR "no funciona" OR avería) ("Puerto Rico" OR Claro OR Liberty)', "es")
             if (NOW - a["t"]).total_seconds() <= 6 * 3600]
    grupos = {}
    for a in arts:
        tit = a["titulo"].rsplit(" - ", 1)[0]
        srv = next((sv for sv in SERVICIOS_CONOCIDOS if re.search(r"(?<![\w])" + re.escape(sv) + r"(?![\w])", tit)), None)
        g = grupos.setdefault(srv or "Otros servicios", {"arts": [], "medios": set()})
        g["arts"].append(a); g["medios"].add(a["medio"])
    for srv, g in grupos.items():
        g["arts"].sort(key=lambda a: a["t"])
        primero, ultimo = g["arts"][0], g["arts"][-1]
        recuperado = bool(re.search(r"back|restored|recover|resolved|restablec", ultimo["titulo"], re.I))
        comm = srv in COMUNICACION
        n = (2 if comm and len(g["medios"]) >= 3 else 1) if not recuperado else 0
        _int(srv, "Servicio (reportes de usuarios)", f"Downdetector vía prensa ({len(g['arts'])} noticias, {len(g['medios'])} medios)",
             primero["t"].isoformat(timespec="minutes"),
             ("RECUPERADO · " if recuperado else "") + ultimo["titulo"].rsplit(" - ", 1)[0][:180], n, ultimo["url"])
        if n >= 2:
            out.append(senal("Downdetector (prensa)", "Interrupción comunicaciones", 2,
                             f"Caída reportada de {srv}: {len(g['arts'])} noticias de {len(g['medios'])} medios en 6 h",
                             ultimo["titulo"][:200], url="https://downdetector.com/", clave=f"dd-{srv}-{NOW:%Y%m%d}", seccion="eeuu"))
    return out

# ------------------------------------------------------------------ energía (PR principal, EE. UU.)
# El título debe tratar de electricidad en PR
RX_ELEC = re.compile(r"apag[oó]n|relevos? de carga|\bluma\b|\bgenera (pr|puerto rico)\b|\baee\b|autoridad de energ[ií]a el[eé]ctrica|"
    r"sin (luz|electricidad|servicio el[eé]ctrico)|servicio el[eé]ctrico|red el[eé]ctrica|sistema el[eé]ctrico|energ[ií]a el[eé]ctrica|"
    r"clientes sin servicio|d[eé]ficit de generaci[oó]n|generaci[oó]n (el[eé]ctrica|de energ[ií]a)|aver[ií]as? el[eé]ctric|"
    r"(central|planta|unidad)\w*\W+(\w+\W+){0,4}(costa sur|aguirre|palo seco|san juan|ecoel[eé]ctrica|cambalache|mayag[uü]ez|aes)|"
    r"ecoel[eé]ctrica|tarifa de (la )?luz|factura de (la )?luz|postes? el[eé]ctric|l[ií]neas? de transmisi[oó]n", re.I)
# Hecho en curso: falta de servicio
RX_APAGON = re.compile(r"apag[oó]n|relevos? de carga|sin (luz|electricidad|servicio)|clientes sin servicio|interrup|"
    r"fuera de servicio|sali[oó] de servicio|d[eé]ficit de generaci[oó]n|aver[ií]a|restablec|blackout|outage", re.I)
# No es un hecho de ahora: análisis, historia, política, dinero, consejos
RX_NO_EVENTO = re.compile(r"causas?|revela|informe|investigaci[oó]n|aniversario|hace (un|dos|tres|\d+) a[nñ]os|recuerd|lecciones|"
    r"qu[eé] pas[oó]|demanda|juicio|audiencia|vistas? p[uú]blicas?|legislatura|c[aá]mara|senado|proyecto de ley|contrato|"
    r"privatizaci|tarifa|factura|opini[oó]n|columna|editorial|simulacro|consejos|c[oó]mo prepar|qu[eé] hacer|podr[ií]a|"
    r"riesgo de|advierte|alerta sobre|plan de|propuesta|presupuesto|fondos|fema asigna", re.I)
RX_GENERAL = re.compile(r"apag[oó]n general|apag[oó]n total|toda la isla|todo puerto rico|isla completa|islawide|island-?wide|blackout", re.I)
RX_EXTENSO = re.compile(r"masivo|extenso|amplio|varios municipios|cientos de miles|\d{3}[.,]\d{3}\s*clientes|relevos? de carga", re.I)
RX_OFICIAL = re.compile(r"\bluma\b|\bgenera (pr|puerto rico)\b|\baee\b|gobernador|gobernadora|gobierno|negociado|nmead|manejo de emergencias|confirma|informa", re.I)
def _ano_viejo(t):
    return any(int(y) < NOW.year for y in re.findall(r"\b(19\d{2}|20\d{2})\b", t))
ENERGIA = {"pr": {}, "us": {}}
RADAR_PR_ELECTRICO = []      # cortes de Radar en PR con causa eléctrica (lo llena f_cloudflare_radar)

def f_energia_eeuu():
    """EIA-930: demanda eléctrica real vs. pronosticada (EE. UU. 48 estados y regiones clave)."""
    out = []
    ny = timezone(timedelta(hours=-5))
    ini = (NOW - timedelta(hours=30)).astimezone(ny).strftime("%m%d%Y %H:00:00")
    fin = NOW.astimezone(ny).strftime("%m%d%Y %H:00:00")
    regiones = {"US48": "EE. UU. (48 estados)", "FLA": "Florida", "SE": "Sureste", "TEX": "Texas",
                "MIDA": "Atlántico Medio", "NY": "Nueva York", "NE": "Nueva Inglaterra",
                "CAR": "Carolinas", "MIDW": "Medio Oeste", "CAL": "California", "NW": "Noroeste", "SW": "Suroeste"}
    params = {"type[0]": "D", "type[1]": "DF", "start": ini, "end": fin, "frequency": "hourly",
              "timezone": "Eastern", "limit": 10000, "offset": 0}
    for i, r in enumerate(regiones):
        params[f"respondent[{i}]"] = r
    d = get("https://www.eia.gov/electricity/930-api/region_data/series_data", params=params).json()
    series = {}
    for blk in d:
        for s in blk.get("data", []):
            series[(s["RESPONDENT_ID"], s["TYPE_ID"])] = s["VALUES"]
    filas = []
    for rid, nombre in regiones.items():
        dem, pro = series.get((rid, "D")), series.get((rid, "DF"))
        if not dem or not pro: continue
        # última hora con ambos datos
        for k in range(len(dem["DATA"]) - 1, -1, -1):
            a, b = dem["DATA"][k], (pro["DATA"][k] if k < len(pro["DATA"]) else None)
            if a is not None and b:
                dev = (a - b) / b * 100
                filas.append({"id": rid, "nombre": nombre, "demanda_mw": round(a), "pronostico_mw": round(b),
                              "desviacion_pct": round(dev, 1), "hora": dem["DATES"][k]})
                break
    total = next((f for f in filas if f["id"] == "US48"), None)
    nivel = 0
    for f in filas:
        lim = -10 if f["id"] == "US48" else -20
        if f["desviacion_pct"] <= lim:
            n = 3 if f["id"] == "US48" else 2
            nivel = max(nivel, n)
            out.append(senal("EIA (oficial)", "Energía EE. UU.", n,
                             f"Demanda eléctrica en {f['nombre']} {f['desviacion_pct']}% bajo lo pronosticado",
                             "Una caída fuerte de la demanda real frente a la esperada puede indicar apagones amplios.",
                             url="https://www.eia.gov/electricity/gridmonitor/", clave=f"eia-{f['id']}-{NOW:%Y%m%d%H}",
                             seccion="eeuu"))
    ENERGIA["us"] = {"nivel": nivel, "regiones": filas, "total": total,
                     "estado": "Red eléctrica de EE. UU. operando según lo esperado" if nivel == 0
                     else "Caída anormal de demanda en alguna región (posibles apagones)",
                     "fuente": "EIA Hourly Electric Grid Monitor (oficial)", "url": "https://www.eia.gov/electricity/gridmonitor/"}
    return out

def f_energia_pr():
    """Puerto Rico: LUMA y Genera no permiten lectura automática. Se combinan señales independientes."""
    out = []
    evid, nivel = [], 0
    clientes = None
    # 1) Prensa: solo noticias cuyo TÍTULO trata de la situación eléctrica de PR
    try:
        arts = [a for a in _rss('Puerto Rico (apagón OR "relevo de carga" OR "relevos de carga" OR "sin servicio eléctrico" '
                                'OR "sin luz" OR "clientes sin servicio") (LUMA OR Genera OR AEE)', "es")
                if (NOW - a["t"]).total_seconds() <= 12 * 3600]
        arts += [a for a in _rss('Genera PR (avería OR "fuera de servicio" OR "salió de servicio" OR "déficit de generación") '
                                 '(Aguirre OR "Costa Sur" OR "Palo Seco" OR "San Juan" OR EcoEléctrica OR AES OR unidad)', "es")
                 if (NOW - a["t"]).total_seconds() <= 24 * 3600]
    except Exception as e:
        arts = []; print("  ! prensa energía", e)
    arts += [x for x in noticias_pr() if (NOW - x["t"]).total_seconds() <= 12 * 3600]
    vistos, rel = set(), []
    for a in sorted(arts, key=lambda a: a["t"], reverse=True):
        tit = a["titulo"].rsplit(" - ", 1)[0]
        k = re.sub(r"\W+", " ", tit.lower())[:70]
        if k in vistos or not RX_ELEC.search(tit): continue
        vistos.add(k); rel.append((a, tit))
    # Hechos de ahora (no análisis, historia, tarifas, contratos ni consejos)
    ahora = [(a, t) for a, t in rel if RX_APAGON.search(t) and not RX_NO_EVENTO.search(t) and not _ano_viejo(t)]
    medios = lambda xs: {(a.get("medio") or "?").lower() for a, _ in xs}
    oficial = any(RX_OFICIAL.search(t) for _, t in ahora)
    general = [(a, t) for a, t in ahora if RX_GENERAL.search(t)]
    extenso = [(a, t) for a, t in ahora if RX_EXTENSO.search(t)]
    relevos = [(a, t) for a, t in ahora if re.search(r"relevos? de carga", t, re.I)]
    for a, t in ahora:
        m = re.search(r"(\d{1,3}(?:[.,]\d{3})+|\d{4,6})\s*(?:clientes|abonados)", t)
        if m and clientes is None:
            clientes = int(re.sub(r"[.,]", "", m.group(1)))
    n_ahora = len(medios(ahora))
    # Rojo (4) solo con apagón general confirmado por fuente oficial y reportado por 3 o más noticieros
    if len(medios(general)) >= 3 and oficial: nivel = 4
    elif (len(medios(extenso)) >= 3 or (clientes or 0) >= 300000) and n_ahora >= 3 and oficial: nivel = 3
    elif (len(medios(relevos)) >= 2 or ((clientes or 0) >= 100000 and n_ahora >= 2)): nivel = 2
    elif ahora: nivel = 1
    for a, t in rel[:8]:
        evid.append({"fuente": "Prensa: " + (a.get("medio") or "?"), "hora_utc": a["t"].isoformat(timespec="minutes"),
                     "texto": t[:200], "url": a["url"]})
    confirmado = n_ahora >= 3
    # 2) Cloudflare Radar: cortes de internet en PR atribuidos a la electricidad
    for r in RADAR_PR_ELECTRICO:
        nivel = max(nivel, (3 if confirmado else 2) if r.get("activo") else 1)
        evid.append({"fuente": "Cloudflare Radar", "hora_utc": r.get("inicio", ""), "texto": r.get("texto", ""),
                     "url": "https://radar.cloudflare.com/pr"})
    # 3) IODA: caída de internet en PR (suele acompañar apagones grandes)
    caida = ESTADO_REF.get("_ioda_pr_caida")
    if caida and caida >= 15:
        nivel = max(nivel, 3 if caida >= 40 and confirmado else 2)
        evid.append({"fuente": "IODA", "hora_utc": NOW.isoformat(timespec="minutes"),
                     "texto": f"Internet en PR {caida:.0f}% bajo lo normal (posible apagón)", "url": "https://ioda.inetintel.cc.gatech.edu/country/PR"})
    textos = {0: "Sin reportes de apagones importantes", 1: "Averías o apagones locales reportados",
              2: "Relevos de carga o apagones amplios", 3: "Apagón extenso en curso", 4: "Posible apagón general de la isla"}
    ENERGIA["pr"] = {"nivel": nivel, "estado": textos[nivel], "clientes_sin_servicio": clientes, "evidencia": evid[:10],
                     "nota": "Solo cuentan noticias sobre la situación eléctrica. Rojo únicamente con apagón general confirmado por LUMA, Genera o el Gobierno y reportado por 3 o más noticieros.",
                     "enlaces": [{"nombre": "Mapa de averías LUMA", "url": "https://miluma.lumapr.com/outages/outageMap"},
                                 {"nombre": "Genera PR", "url": "https://genera-pr.com/"},
                                 {"nombre": "Cloudflare Radar PR", "url": "https://radar.cloudflare.com/pr"}]}
    if nivel >= 2:
        out.append(senal("Energía PR", "Energía PR", nivel, f"Electricidad en Puerto Rico: {textos[nivel]}",
                         (f"{clientes:,} clientes sin servicio. " if clientes else "") + (evid[0]["texto"] if evid else ""),
                         url="https://miluma.lumapr.com/outages/outageMap", clave=f"enpr-{nivel}-{NOW:%Y%m%d%H}",
                         alcance="familia", seccion="pr"))
    return out

# ------------------------------------------------------------------ satélites
SATELITES = []
def clase_satelite(nombre):
    n = nombre.upper()
    if re.search(r"^USA[ -]\d|NROL|SBIRS|WGS|AEHF|MUOS|DSP|NOSS|MILSTAR|ORS-|STPSAT|X-37|OTV|PRAETORIAN|SDA|VICTUS|TETRA|SILENTBARKER", n): return "eeuu", "EE. UU. militar"
    if re.search(r"NAVSTAR|^GPS", n): return "eeuu", "EE. UU. · GPS (Fuerza Espacial)"
    if re.search(r"SAR-LUPE|SARAH|SAPPHIRE|CSO-|SICRAL|SKYNET|HELIOS|COSMO-SKYMED|OFEQ", n): return "eeuu", "Aliado (OTAN/socio)"
    if re.search(r"COSMOS|KOSMOS|BARS|LOTOS|PION|NIVELIR|LUCH|OLYMP|RAZDAN|TUNDRA|MERIDIAN", n): return "adversario", "Rusia"
    if re.search(r"YAOGAN|SHIYAN|SHIJIAN|TJS|TONGXIN JISHU|CHUANGXIN|JILIN-1 KUANFU|HUOYAN|GAOFEN|QIANFAN", n): return "adversario", "China"
    if re.search(r"NOOR|KHAYYAM|PARS|SORAYA|ZAFAR|KOWSAR|HODHOD", n): return "adversario", "Irán"
    if re.search(r"MALLIGYONG|KMS|KWANGMYONGSONG", n): return "adversario", "Corea del Norte"
    if re.search(r"OBJECT [A-Z]+$|^TBA|UNKNOWN|^OBJECT", n): return "no_identificado", "No identificado"
    return None, None

CONSULTAS_TLE = [("military", {"GROUP": "military"}), ("gps-ops", {"GROUP": "gps-ops"}),
                 ("usa", {"NAME": "USA"}), ("cosmos", {"NAME": "COSMOS 2"}), ("yaogan", {"NAME": "YAOGAN"}),
                 ("shiyan", {"NAME": "SHIYAN"}), ("shijian", {"NAME": "SHIJIAN"}), ("tjs", {"NAME": "TJS"}),
                 ("last-30-days", {"GROUP": "last-30-days"})]
_BASURA = re.compile(r"\bDEB\b|R/B|\bAKM\b|PLATFORM|FRAG|COOLANT|\bOBJECT [A-Z]{2,}\b.*DEB")

def _filtrar_tle(txt):
    """Quita escombros/cohetes y objetos con elementos viejos (ya reingresados); deja el caché pequeño."""
    l = [x.rstrip() for x in txt.splitlines() if x.strip()]
    out = []
    hoy = NOW.timetuple().tm_yday + (NOW.year % 100) * 1000
    for i in range(0, len(l) - 2, 3):
        n, l1, l2 = l[i].strip(), l[i + 1], l[i + 2]
        if not l1.startswith("1 ") or not l2.startswith("2 ") or _BASURA.search(n.upper()): continue
        try:
            ep = float(l1[18:32]); edad = (NOW - (datetime(2000 + int(ep // 1000), 1, 1, tzinfo=timezone.utc)
                                                  + timedelta(days=ep % 1000 - 1))).days
        except Exception:
            continue
        if edad > 45: continue
        out += [n, l1, l2]
    return "\n".join(out)

_TLE_FALLOS = [0]
_ST = {"s": None}
_ST_CONSULTA = {"gps-ops": "OBJECT_NAME/~~NAVSTAR", "usa": "OBJECT_NAME/^USA", "cosmos": "OBJECT_NAME/~~COSMOS 2",
                "yaogan": "OBJECT_NAME/~~YAOGAN", "shiyan": "OBJECT_NAME/~~SHIYAN", "shijian": "OBJECT_NAME/~~SHIJIAN",
                "tjs": "OBJECT_NAME/^TJS", "military": "OBJECT_NAME/~~PRAETORIAN", "last-30-days": "LAUNCH_DATE/>now-30"}
def _spacetrack(nombre):
    """Respaldo gratis (requiere cuenta): Space-Track.org, del Comando Espacial de EE. UU."""
    u, pw = os.getenv("SPACETRACK_USER"), os.getenv("SPACETRACK_PASS")
    if not (u and pw) or nombre not in _ST_CONSULTA: return ""
    if _ST["s"] is None:
        ses = requests.Session()
        r = ses.post("https://www.space-track.org/ajaxauth/login", data={"identity": u, "password": pw}, timeout=30)
        r.raise_for_status()
        _ST["s"] = ses
    q = f"https://www.space-track.org/basicspacedata/query/class/gp/{_ST_CONSULTA[nombre]}/DECAY_DATE/null-val/EPOCH/%3Enow-10/OBJECT_TYPE/PAYLOAD/format/3le"
    r = _ST["s"].get(q.replace(" ", "%20"), timeout=60); r.raise_for_status()
    return "\n".join(x[2:] if x.startswith("0 ") else x for x in r.text.splitlines())
def _tle(nombre, params):
    cache = ESTADO_REF.setdefault("tle_cache", {})
    c = cache.get(nombre)
    if c and (NOW - datetime.fromisoformat(c["t"])).total_seconds() < 4 * 3600:   # CelesTrak pide no repetir la misma consulta seguido
        return c["txt"]
    txt = ""
    if _TLE_FALLOS[0] < 2:                     # si CelesTrak está caído, no insistir en cada consulta
        for base in ("https://celestrak.org", "https://celestrak.com"):
            try:
                txt = get(base + "/NORAD/elements/gp.php", params={**params, "FORMAT": "tle"}).text
                break
            except Exception as e:
                print("  ! TLE", nombre, base, str(e)[:60])
        if "\n1 " not in txt:
            _TLE_FALLOS[0] += 1
    if "\n1 " not in txt:
        try:
            txt = _spacetrack(nombre)
        except Exception as e:
            print("  ! Space-Track", nombre, str(e)[:80])
    if "\n1 " in txt:
        txt = _filtrar_tle(txt)
        cache[nombre] = {"t": NOW.isoformat(timespec="minutes"), "txt": txt}
        time.sleep(1)
        return txt
    if c and (NOW - datetime.fromisoformat(c["t"])).total_seconds() < 4 * 86400:   # usar la copia guardada (vale unos días)
        return c["txt"]
    raise RuntimeError("CelesTrak no responde y no hay copia guardada")

def _vel(sat):
    from sgp4.api import jday
    jd, fr = jday(NOW.year, NOW.month, NOW.day, NOW.hour, NOW.minute, NOW.second)
    e, r, v = sat.sgp4(jd, fr)
    return round(math.sqrt(sum(x * x for x in v)), 2) if e == 0 else None

def _subpunto(sat, dt):
    from sgp4.api import jday
    jd, fr = jday(dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second)
    e, r, v = sat.sgp4(jd, fr)
    if e != 0: return None
    t = (jd - 2451545.0) + fr
    gmst = math.radians((280.46061837 + 360.98564736629 * t) % 360)
    x, y, z = r
    lon = math.degrees(math.atan2(y, x) - gmst)
    lon = (lon + 540) % 360 - 180
    lat = math.degrees(math.atan2(z, math.hypot(x, y)))
    alt = math.sqrt(x * x + y * y + z * z) - 6371
    return round(lat, 3), round(lon, 3), round(alt)

def _pasos_pr(sat, alt_km):
    """Estima con la órbita actual cuántas veces pasa el satélite sobre PR (elevación >= 10°) en los últimos 90 días
    y en las últimas 48 h, y cuántos minutos al día queda a la vista. Con numpy y SGP4 vectorizado."""
    import numpy as np
    from sgp4.api import jday
    Re, h = 6371.0, max(150.0, float(alt_km or 500))
    eps = math.radians(10)
    lam = math.acos(Re * math.cos(eps) / (Re + h)) - eps          # ángulo central máximo para verlo a 10° sobre el horizonte
    paso_min = 1 if h < 3000 else 5
    n = int(90 * 1440 / paso_min)
    t0 = NOW - timedelta(days=90)
    jd0, fr0 = jday(t0.year, t0.month, t0.day, t0.hour, t0.minute, t0.second)
    fr = fr0 + np.arange(n) * paso_min / 1440.0
    jd = np.full(n, jd0)
    e, r, _ = sat.sgp4_array(jd, fr)
    ok = e == 0
    x, y, z = r[:, 0], r[:, 1], r[:, 2]
    t = (jd - 2451545.0) + fr
    gmst = np.radians((280.46061837 + 360.98564736629 * t) % 360)
    lon = np.arctan2(y, x) - gmst
    lat = np.arctan2(z, np.hypot(x, y))
    la0, lo0 = math.radians(18.22), math.radians(-66.45)
    c = np.sin(lat) * math.sin(la0) + np.cos(lat) * math.cos(la0) * np.cos(lon - lo0)
    dentro = (np.arccos(np.clip(c, -1, 1)) <= lam) & ok
    entra = np.flatnonzero(dentro[1:] & ~dentro[:-1]) + 1
    if dentro[0]: entra = np.concatenate([[0], entra])
    lim48 = n - int(48 * 60 / paso_min)
    return {"pasos_90d": int(len(entra)), "prom_dia": round(len(entra) / 90, 2),
            "pasos_48h": int((entra >= lim48).sum()),
            "min_dia_90d": round(float(dentro.sum()) * paso_min / 90, 1),
            "min_dia_48h": round(float(dentro[lim48:].sum()) * paso_min / 2, 1)}

def estadisticas_pasos(sats_obj):
    """Calcula (y guarda 24 h) los pasos sobre PR de cada satélite mostrado y lo compara con los demás: Normal → Anormal."""
    cache = ESTADO_REF.setdefault("sat_pasos", {})
    for k in [k for k, v in cache.items() if (NOW - datetime.fromisoformat(v["t"])).total_seconds() > 86400]: cache.pop(k)
    for s in SATELITES:
        if s["norad"] in cache or s["norad"] not in sats_obj: continue
        try:
            cache[s["norad"]] = {"t": NOW.isoformat(timespec="minutes"), "alt": s.get("alt_km"), **_pasos_pr(sats_obj[s["norad"]], s.get("alt_km"))}
        except Exception as e:
            print("  ! pasos", s["nombre"], str(e)[:60])
    reg = lambda h: "LEO" if (h or 0) < 2000 else "MEO" if h < 30000 else "GEO"     # se compara con satélites de órbita parecida
    alt = {x["norad"]: x.get("alt_km") for x in SATELITES}
    meds = {}
    for k in ("LEO", "MEO", "GEO"):
        exp = sorted(v["min_dia_90d"] for n, v in cache.items() if v["min_dia_90d"] > 0 and reg(alt.get(n, v.get("alt")) or 500) == k)
        meds[k] = exp[len(exp) // 2] if len(exp) >= 3 else None
    for s in SATELITES:
        st = cache.get(s["norad"])
        if not st: continue
        med = meds.get(reg(s.get("alt_km") or 500)) or st["min_dia_90d"]
        r_pob = (st["min_dia_48h"] / med) if med else 0
        r_propio = (st["pasos_48h"] / 2) / st["prom_dia"] if st["prom_dia"] else 0
        nivel = 3 if r_pob >= 6 else 2 if r_pob >= 3 else 1 if (r_pob >= 1.5 or r_propio >= 1.5) else 0
        s["pasos"] = {k: v for k, v in st.items() if k not in ("t", "alt")} | {"orbita": reg(s.get("alt_km") or 500), "mediana_min_dia": med, "veces_lo_normal": round(r_pob, 1), "nivel": nivel}

def f_satelites():
    """CelesTrak + SGP4: satélites militares de EE. UU., de adversarios y no identificados que pasan cerca de PR."""
    from sgp4.api import Satrec
    out = []
    nuevos_ids = set()
    textos = {}
    for g, prm in CONSULTAS_TLE:
        try:
            textos[g] = _tle(g, prm)
        except Exception as e:
            print("  ! TLE", g, e)
    vistos = set()
    objs = {}
    for g, txt in textos.items():
        l = [x.rstrip() for x in txt.splitlines() if x.strip()]
        for i in range(0, len(l) - 2, 3):
            nombre, l1, l2 = l[i].strip(), l[i + 1], l[i + 2]
            if not l1.startswith("1 ") or not l2.startswith("2 "): continue
            norad = l1[2:7].strip()
            if norad in vistos: continue
            vistos.add(norad)
            if g == "last-30-days": nuevos_ids.add(norad)
            cat, pais = clase_satelite(nombre)
            if not cat: continue
            try:
                sat = Satrec.twoline2rv(l1, l2)
            except Exception:
                continue
            traza = []
            for m in range(-30, 61, 3):
                p = _subpunto(sat, NOW + timedelta(minutes=m))
                if p: traza.append([p[0], p[1], m, p[2]])
            if not traza: continue
            dmin = min(km(p[0], p[1], 18.22, -66.59) for p in traza)
            if dmin > 3000: continue
            objs[norad] = sat
            ahora = _subpunto(sat, NOW)
            SATELITES.append({"norad": norad, "nombre": nombre, "categoria": cat, "pais": pais,
                              "nuevo": norad in nuevos_ids, "lat": ahora[0] if ahora else traza[0][0],
                              "lon": ahora[1] if ahora else traza[0][1], "alt_km": ahora[2] if ahora else None,
                              "dist_min_km": round(dmin), "traza": traza, "vel_kms": _vel(sat),
                              "url": f"https://celestrak.org/satcat/table-satcat.php?CATNR={norad}"})
    orden = {"adversario": 0, "no_identificado": 1, "eeuu": 2}
    SATELITES.sort(key=lambda s: (orden[s["categoria"]], not s["nuevo"], s["dist_min_km"]))
    tope = {"adversario": 20, "no_identificado": 10, "eeuu": 18}
    cuenta = {}
    SATELITES[:] = [s for s in SATELITES if cuenta.setdefault(s["categoria"], 0) < tope[s["categoria"]]
                    and not cuenta.__setitem__(s["categoria"], cuenta[s["categoria"]] + 1)]
    try:
        estadisticas_pasos(objs)
    except Exception as e:
        print("  ! estadísticas de pasos", e)
    nuevos_adv = [s for s in SATELITES if s["categoria"] in ("adversario", "no_identificado") and s["nuevo"] and s["dist_min_km"] < 1500]
    if nuevos_adv:
        out.append(senal("CelesTrak", "Satélites", 1,
                         f"{len(nuevos_adv)} objeto(s) recién lanzado(s) (adversario/no identificado) pasando cerca de PR",
                         ", ".join(f"{s['nombre']} ({s['pais']})" for s in nuevos_adv[:5]),
                         url="https://celestrak.org/NORAD/elements/table.php?GROUP=last-30-days",
                         clave=f"sat-{NOW:%Y%m%d%H}", seccion="militar"))
    return out

# ------------------------------------------------------------------ buques AIS (opcional, clave gratis AISSTREAM_KEY)
def f_buques_ais():
    """AISStream.io: buques militares / de gobierno / fuerzas del orden que transmiten AIS en el Caribe."""
    key = os.getenv("AISSTREAM_KEY")
    if not key:
        raise RuntimeError("falta la clave gratis AISSTREAM_KEY (aisstream.io)")
    import asyncio, websockets
    vistos, tipos = {}, {}
    async def leer():
        async with websockets.connect("wss://stream.aisstream.io/v0/stream", open_timeout=40, ping_interval=None) as ws:
            await ws.send(json.dumps({"APIKey": key, "BoundingBoxes": [[[CARIBE[0], CARIBE[2]], [CARIBE[1], CARIBE[3]]]],
                                      "FilterMessageTypes": ["PositionReport", "ShipStaticData"]}))
            fin = time.time() + 45
            while time.time() < fin:
                try:
                    m = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
                except asyncio.TimeoutError:
                    continue
                md = m.get("MetaData", {}); mmsi = str(md.get("MMSI", ""))
                if m.get("MessageType") == "ShipStaticData":
                    tipos[mmsi] = m["Message"]["ShipStaticData"].get("Type")
                elif m.get("MessageType") == "PositionReport":
                    p = m["Message"]["PositionReport"]
                    vistos[mmsi] = {"nombre": (md.get("ShipName") or "").strip(), "lat": p.get("Latitude"),
                                    "lon": p.get("Longitude"), "rumbo": p.get("Cog"), "nudos": p.get("Sog")}
    for intento in range(3):              # AISStream a veces tarda en aceptar la conexión
        try:
            asyncio.run(leer()); break
        except Exception as e:
            print("  ! AISStream intento", intento + 1, str(e)[:80])
            if intento == 2: raise
            time.sleep(5)
    log = ESTADO_REF.setdefault("log_buques_ais", {})
    for k in [k for k, v in log.items() if v.get("clase") == "gobierno EE. UU."]: log.pop(k)   # criterio viejo, daba falsos positivos
    ahora = NOW.isoformat(timespec="minutes")
    for mmsi, v in vistos.items():
        t = tipos.get(mmsi)
        nom = v["nombre"].upper()
        clase = ("militar" if t == 35 else "fuerzas del orden" if t == 55 else
                 "militar" if re.search(r"WARSHIP|NAVY|USNS|USCGC|COAST GUARD|ARMADA|GUARDACOSTA", nom) else None)
        if not clase: continue
        reg = log.setdefault(mmsi, {"mmsi": mmsi, "nombre": v["nombre"] or "sin nombre", "clase": clase, "trazas": []})
        reg.update({"nombre": v["nombre"] or reg["nombre"], "clase": clase, "visto_utc": ahora})
        reg["trazas"].append({"lat": v["lat"], "lon": v["lon"], "t": ahora, "rumbo": v["rumbo"], "nudos": v["nudos"]})
    lim = (NOW - timedelta(hours=3)).isoformat()
    for mmsi in list(log):
        log[mmsi]["trazas"] = [p for p in log[mmsi]["trazas"] if p["t"] >= lim][-6:]
        if not log[mmsi]["trazas"]: del log[mmsi]
    return []

# ------------------------------------------------------------------ geometría de restricciones aéreas (FAA)
TFR_MAPA = []
def _coord(s):
    v = float(s[:-1]); return -v if s[-1] in "SW" else v

def f_tfr_geometria():
    """Descarga la geometría oficial (XNOTAM) de cada TFR para dibujarla en el mapa."""
    geo = ESTADO_REF.setdefault("tfr_geo", {})
    lista = get("https://tfr.faa.gov/tfrapi/exportTfrList").json()
    vivos = {t["notam_id"] for t in lista}
    for k in [k for k in geo if k not in vivos]: geo.pop(k, None)
    bajados = 0
    for t in lista:
        nid = t["notam_id"]
        if t.get("state") == "USA": continue          # instrucciones nacionales sin área concreta
        if nid not in geo and bajados < 45:
            bajados += 1
            try:
                xml = get("https://tfr.faa.gov/download/detail_" + nid.replace("/", "_") + ".xml").content.decode("utf-8-sig", "ignore")
                areas = []
                for area in re.findall(r"<TFRAreaGroup>(.*?)</TFRAreaGroup>", xml, re.S):
                    rad = re.search(r"<valRadiusArc>([\d.]+)</valRadiusArc>", area)
                    cen = re.search(r"<geoLatArc>([\d.]+[NS])</geoLatArc>\s*<geoLongArc>([\d.]+[EW])</geoLongArc>", area)
                    if rad and cen:
                        uom = re.search(r"<uomRadiusArc>(\w+)</uomRadiusArc>", area)
                        mult = 1852 if (uom and uom.group(1).upper() == "NM") else 1609 if (uom and uom.group(1).upper() == "SM") else 1852
                        areas.append({"tipo": "circulo", "centro": [_coord(cen.group(1)), _coord(cen.group(2))],
                                      "radio_m": float(rad.group(1)) * mult})
                    else:
                        pts = [[_coord(a), _coord(b)] for a, b in
                               re.findall(r"<geoLat>([\d.]+[NS])</geoLat>\s*<geoLong>([\d.]+[EW])</geoLong>", area)]
                        if len(pts) >= 3: areas.append({"tipo": "poligono", "puntos": pts})
                tr = re.search(r"<txtDescrTraditional>(.*?)</txtDescrTraditional>", xml, re.S)
                mod = html.unescape(html.unescape((re.search(r"<txtDescrModern>(.*?)</txtDescrModern>", xml, re.S) or [None, ""])[1] or ""))
                motivo = re.search(r"Reason for NOTAM\s*:.*?<font[^>]*>([^<]+)</font>", mod, re.S)
                alt = re.search(r"Altitude:\s*([^<]+)", mod)
                geo[nid] = {"areas": areas, "motivo": (motivo.group(1).strip() if motivo else ""),
                            "texto": html.unescape(tr.group(1)).strip()[:1200] if tr else "",
                            "altitud": alt.group(1).strip() if alt else ""}
            except Exception as e:
                print("  ! TFR", nid, e)
                continue
        g = geo.get(nid)
        if not g or not g["areas"]: continue
        creado = _fecha_tfr(t.get("creation_date"))
        nueva = creado is not None and (NOW - creado).total_seconds() <= 48 * 3600
        TFR_MAPA.append({"id": nid, "tipo": t.get("type", ""), "lugar": (t.get("description") or "").strip()[:160],
                         "estado": t.get("state", ""), "creado": t.get("creation_date", ""), "nueva": nueva,
                         "motivo": g["motivo"], "altitud": g["altitud"], "texto": g["texto"], "areas": g["areas"],
                         "url": "https://tfr.faa.gov/tfr3/?page=detail_" + nid.replace("/", "_")})
    return []

# ------------------------------------------------------------------ aeropuertos con problemas (triángulos)
AEROPUERTOS_COORD = {
 "SJU": (18.44, -66.00), "BQN": (18.49, -67.13), "PSE": (18.01, -66.56), "MAZ": (18.26, -67.15), "VQS": (18.11, -65.49),
 "CPX": (18.31, -65.30), "SIG": (18.46, -66.10), "NRR": (18.25, -65.64), "STT": (18.34, -64.97), "STX": (17.70, -64.80),
 "ATL": (33.64, -84.43), "LAX": (33.94, -118.41), "ORD": (41.98, -87.90), "DFW": (32.90, -97.04), "DEN": (39.86, -104.67),
 "JFK": (40.64, -73.78), "SFO": (37.62, -122.38), "SEA": (47.45, -122.31), "LAS": (36.08, -115.15), "MCO": (28.43, -81.31),
 "EWR": (40.69, -74.17), "CLT": (35.21, -80.94), "PHX": (33.43, -112.01), "IAH": (29.98, -95.34), "MIA": (25.79, -80.29),
 "BOS": (42.36, -71.01), "MSP": (44.88, -93.22), "FLL": (26.07, -80.15), "DTW": (42.21, -83.35), "PHL": (39.87, -75.24),
 "LGA": (40.78, -73.87), "BWI": (39.18, -76.67), "SLC": (40.79, -111.98), "DCA": (38.85, -77.04), "IAD": (38.95, -77.46),
 "SAN": (32.73, -117.19), "TPA": (27.98, -82.53), "MDW": (41.79, -87.75), "BNA": (36.12, -86.68), "AUS": (30.19, -97.67),
 "HNL": (21.32, -157.92), "PDX": (45.59, -122.60), "STL": (38.75, -90.37), "HOU": (29.65, -95.28), "RDU": (35.88, -78.79),
 "MSY": (29.99, -90.26), "SJC": (37.36, -121.93), "OAK": (37.72, -122.22), "SMF": (38.70, -121.59), "DAL": (32.85, -96.85),
 "SNA": (33.68, -117.87), "SAT": (29.53, -98.47), "RSW": (26.54, -81.76), "PBI": (26.68, -80.10), "JAX": (30.49, -81.69),
 "CLE": (41.41, -81.85), "PIT": (40.49, -80.23), "IND": (39.72, -86.29), "CMH": (39.99, -82.89), "MCI": (39.30, -94.71),
 "CVG": (39.05, -84.66), "MKE": (42.95, -87.90), "ANC": (61.17, -150.00), "TEB": (40.85, -74.06), "HPN": (41.07, -73.71),
 "ABQ": (35.04, -106.61), "BUR": (34.20, -118.36), "ONT": (34.06, -117.60), "OKC": (35.39, -97.60), "MEM": (35.04, -89.98),
 "SDF": (38.17, -85.74), "RIC": (37.51, -77.32), "ORF": (36.89, -76.20), "CHS": (32.90, -80.04), "SAV": (32.13, -81.20),
 "PNS": (30.47, -87.19), "ELP": (31.81, -106.38), "TUS": (32.12, -110.94), "BDL": (41.94, -72.68), "PVD": (41.73, -71.43),
 "BUF": (42.94, -78.73), "SYR": (43.11, -76.11), "ALB": (42.75, -73.80), "LGB": (33.82, -118.15), "PSP": (33.83, -116.51)}

def aeropuertos_mapa():
    ea = ESPACIO_AEREO or {}
    out = {}
    def add(lista, tipo, nivel):
        for g in lista or []:
            c = AEROPUERTOS_COORD.get(g.get("arpt"))
            if not c: continue
            x = out.setdefault(g["arpt"], {"arpt": g["arpt"], "lat": c[0], "lon": c[1], "problemas": [], "nivel": 0})
            x["problemas"].append({"tipo": tipo, "motivo": g.get("motivo", ""), "fin": g.get("fin", "")})
            x["nivel"] = max(x["nivel"], nivel)
    seg = [c for c in (ea.get("cierres") or []) if re.search(r"secur|threat|military|national|emergenc", c.get("motivo", ""), re.I)]
    otros = [c for c in (ea.get("cierres") or []) if c not in seg]
    add(seg, "Cerrado por seguridad", 3); add(otros, "Cierre programado (ver horario)", 2)
    add(ea.get("ground_stops"), "Ground stop (vuelos detenidos)", 3)
    add(ea.get("demoras_programadas"), "Demoras programadas", 2); add(ea.get("demoras"), "Demoras", 1)
    return list(out.values())

PUERTOS_COORD = {"sanjuan": (18.435, -66.095), "jax": (30.40, -81.52), "everglades": (26.09, -80.12),
                 "houston": (29.69, -95.00), "sur": (17.97, -66.62), "navieras": (30.36, -81.62), "estibadores": (30.32, -81.66)}

# ------------------------------------------------------------------ riesgo familiar y plan básico
PLANES = {
 "base": ("🧭 Plan base (siempre)", [
   "Celulares cargados y una batería externa llena.",
   "Agua para al menos 7 días: 1 galón por persona al día.",
   "Comida que no necesite nevera, y un abridor manual.",
   "Medicamentos para varias semanas y una foto de las recetas.",
   "Algo de efectivo en billetes pequeños.",
   "Linterna, baterías y un radio AM/FM de baterías.",
   "Acordar con tu familia cómo se van a comunicar y dónde se encuentran si no hay señal."]),
 "comunicaciones": ("📡 Caída de comunicaciones", [
   "Usa mensajes de texto (SMS): pasan cuando las llamadas no.",
   "Mantén las llamadas cortas para no saturar la red.",
   "Ahorra batería: baja el brillo y cierra las aplicaciones que no uses.",
   "Escucha la radio AM/FM para enterarte de lo que pasa.",
   "Si no logras comunicarte, sigue lo que acordó tu familia."]),
 "energia": ("⚡ Apagón eléctrico", [
   "Mantén la nevera y el congelador cerrados.",
   "Planta eléctrica solo afuera, lejos de puertas y ventanas.",
   "Desconecta los equipos delicados hasta que vuelva la luz.",
   "Usa linternas, no velas.",
   "Carga primero los celulares y los equipos médicos."]),
 "suministros": ("🚢 Escasez de suministros", [
   "Revisa qué tienes de agua, comida y medicinas.",
   "Compra solo lo necesario, sin acaparar.",
   "Llena el tanque del carro si es seguro.",
   "Ten algo de efectivo por si fallan los pagos con tarjeta.",
   "Cree solo en fuentes oficiales, no en rumores."]),
 "seguridad": ("🛡️ Amenaza de seguridad", [
   "Sigue solo las instrucciones oficiales: alertas del celular, NMEAD, FEMA y la radio.",
   "Si piden refugiarse: entra, quédate adentro y mantente informado.",
   "Mantente en contacto con tu familia.",
   "Aléjate de zonas militares y de áreas restringidas.",
   "Ten una mochila de emergencia lista."]),
 "desastre": ("🌊 Desastre natural", [
   "Tsunami: si estás en la costa y sientes un temblor fuerte o hay aviso, sube a terreno alto de inmediato, sin esperar.",
   "Huracán: asegura la casa, prepara agua y comida para 14 días y sigue los avisos de NMEAD.",
   "Terremoto: agáchate, cúbrete y agárrate; luego sal con cuidado y revisa si hay olor a gas.",
   "Cuando estés seguro, avisa a tu familia."]),
}
PLANES_EN = {
 "base": ("🧭 Basic plan (always)", [
   "Phones charged and a full power bank.",
   "Water for at least 7 days: 1 gallon per person per day.",
   "Food that doesn't need a fridge, and a manual can opener.",
   "Medicine for several weeks and a photo of your prescriptions.",
   "Some cash in small bills.",
   "Flashlight, batteries and a battery-powered AM/FM radio.",
   "Agree with your family on how you'll communicate and where to meet if there's no signal."]),
 "comunicaciones": ("📡 Communications outage", [
   "Use text messages (SMS): they get through when calls don't.",
   "Keep calls short so the network doesn't get overloaded.",
   "Save battery: lower the brightness and close apps you're not using.",
   "Listen to AM/FM radio to find out what's going on.",
   "If you can't reach anyone, follow what your family agreed on."]),
 "energia": ("⚡ Power outage", [
   "Keep the fridge and freezer closed.",
   "Generators only outside, away from doors and windows.",
   "Unplug sensitive devices until the power comes back.",
   "Use flashlights, not candles.",
   "Charge phones and medical equipment first."]),
 "suministros": ("🚢 Supply shortage", [
   "Check what water, food and medicine you have.",
   "Buy only what you need, without hoarding.",
   "Fill up the car's tank if it's safe.",
   "Keep some cash in case card payments fail.",
   "Trust only official sources, not rumors."]),
 "seguridad": ("🛡️ Security threat", [
   "Follow only official instructions: phone alerts, NMEAD, FEMA and the radio.",
   "If told to shelter: get inside, stay inside and stay informed.",
   "Stay in touch with your family.",
   "Keep away from military zones and restricted areas.",
   "Have an emergency backpack ready."]),
 "desastre": ("🌊 Natural disaster", [
   "Tsunami: if you're on the coast and feel a strong quake or there's a warning, go to high ground right away, without waiting.",
   "Hurricane: secure your home, have water and food for 14 days and follow NMEAD alerts.",
   "Earthquake: drop, cover and hold on; then leave carefully and check for a gas smell.",
   "Once you're safe, let your family know."]),
}

def evaluar_riesgo_familiar(senales):
    cats = {"comunicaciones": 0, "energia": 0, "suministros": 0, "seguridad": 0, "desastre": 0}
    motivos = {k: [] for k in cats}
    def sube(k, n, txt):
        if n > cats[k]: cats[k] = n
        if n >= 2: motivos[k].append(txt)
    for s in senales:
        c, n, t = s["categoria"], s["nivel"], s["titulo"]
        if c in ("Internet", "Interrupción internet", "Interrupción comunicaciones", "Canal familiar") or "telecom" in c.lower():
            sube("comunicaciones", n, t)
        elif c in ("Energía PR", "Energía EE. UU.") or "Red eléctrica" in c:
            sube("energia", n if c == "Energía PR" else max(0, n - 1), t)
        elif c in ("Puertos y suministros",):
            sube("suministros", n, t)
        elif c in ("Alerta oficial", "Tsunami", "Huracán", "Sismo"):
            sube("desastre", n, t)
        elif c in ("Alerta civil EE. UU.", "Restricción aérea", "Espacio aéreo", "Aeronaves cerca de PR", "Militar Caribe",
                   "Buques militares Caribe", "Indicador Pentágono", "Satélites") or "Ataque" in c or "Terrorismo" in c \
                or "Emergencia nacional" in c or "Militar" in c:
            sube("seguridad", n, t)
    cats["energia"] = max(cats["energia"], (ENERGIA.get("pr") or {}).get("nivel", 0))
    for p in PUERTOS_EST:
        if p["clave"] in ("sanjuan", "jax"):
            cats["suministros"] = max(cats["suministros"], p["nivel"])
    altos = [k for k, v in cats.items() if v >= 3]
    mx = max(cats.values())
    indice = min(100, mx * 18 + sum(v for v in cats.values()) * 4 + (15 if len(altos) >= 2 else 0))
    if mx >= 4 or len(altos) >= 2: etiqueta, color = "EXTREMO", 4
    elif mx >= 3 or indice >= 50: etiqueta, color = "ALTO", 3
    elif mx >= 2 or indice >= 35: etiqueta, color = "MODERADO", 2
    else: etiqueta, color = "BAJO", 0
    activos = [k for k, v in sorted(cats.items(), key=lambda kv: -kv[1]) if v >= 2]
    planes = [{"clave": k, "titulo": PLANES[k][0], "pasos": PLANES[k][1], "titulo_en": PLANES_EN[k][0], "pasos_en": PLANES_EN[k][1],
               "motivos": motivos.get(k, [])[:3]} for k in activos + ["base"]]
    nombres = {"comunicaciones": "Comunicaciones", "energia": "Energía", "suministros": "Suministros",
               "seguridad": "Seguridad nacional", "desastre": "Desastre natural"}
    return {"indice": indice, "etiqueta": etiqueta, "color": color,
            "categorias": [{"clave": k, "nombre": nombres[k], "nivel": v} for k, v in cats.items()],
            "planes": planes,
            "nota": "Evaluación automática con datos públicos. Ante cualquier duda, siguen mandando las instrucciones oficiales (NMEAD, FEMA, 911)."}

# ------------------------------------------------------------------ vuelos de patrón irregular
# Avionetas a baja altura sobre PR que vuelan en zigzag o en círculos durante mucho rato y vuelven a aparecer.
# Así vuelan, entre otros, los aviones de siembra de nubes, pero también los de fotografía aérea, mapeo,
# patrullaje, fumigación y entrenamiento: la herramienta muestra el patrón; no puede confirmar el propósito.
PR_VUELO = (17.6, 18.9, -67.7, -65.0)
AEROPUERTOS_PR = [(18.439, -66.002), (18.457, -66.098), (18.495, -67.129), (18.008, -66.563), (18.255, -67.149),
                  (18.245, -65.643), (18.450, -66.675), (18.115, -65.493), (18.313, -65.304), (18.138, -65.801)]
TIPOS_LIGEROS = re.compile(r"^(C1\d\d|C20[5-8]|C21\d|C3[0-4]\d|C402|C414|C421|C425|P28|PA\d|P32|PA3|BE\d\d|BE[0-9]|B350|"
                           r"BE20|BE9|M20|SR2\d|DA4\d|AA5|AC\d\d|PC12|PAY\d|TBM|DHC|GA8|AT\d\d|AN2|C182|C172)", re.I)
VUELOS_PATRON = {}

def _rumbo(a, b):
    y = math.sin(math.radians(b[1] - a[1])) * math.cos(math.radians(b[0]))
    x = math.cos(math.radians(a[0])) * math.sin(math.radians(b[0])) - \
        math.sin(math.radians(a[0])) * math.cos(math.radians(b[0])) * math.cos(math.radians(b[1] - a[1]))
    return (math.degrees(math.atan2(y, x)) + 360) % 360

def _analizar_sesion(pts):
    """pts: [[lat, lon, alt, epoch]] de un mismo vuelo. Devuelve métricas del patrón."""
    dur = (pts[-1][3] - pts[0][3]) / 60
    ruta = sum(km(a[0], a[1], b[0], b[1]) for a, b in zip(pts, pts[1:]))
    lats, lons = [p[0] for p in pts], [p[1] for p in pts]
    extension = max(1.0, km(min(lats), min(lons), max(lats), max(lons)))
    # giros: cambios de rumbo grandes entre tramos de al menos 1 km
    tramos = [(a, b) for a, b in zip(pts, pts[1:]) if km(a[0], a[1], b[0], b[1]) >= 1.0]
    rumbos = [_rumbo(a, b) for a, b in tramos]
    giros = [min(abs(r2 - r1), 360 - abs(r2 - r1)) for r1, r2 in zip(rumbos, rumbos[1:])]
    grandes = sum(1 for g in giros if g >= 60)
    cerca_arpt = sum(1 for p in pts if min(km(p[0], p[1], a, b) for a, b in AEROPUERTOS_PR) <= 6) / len(pts)
    altos = [p[2] for p in pts if isinstance(p[2], (int, float))]
    return {"duracion_min": round(dur), "ruta_km": round(ruta), "extension_km": round(extension),
            "tortuosidad": round(ruta / extension, 1), "giros": grandes, "cerca_aeropuerto": round(cerca_arpt, 2),
            "alt_media_ft": int(sum(altos) / len(altos)) if altos else None}

def f_vuelos_patron():
    """Toma 3 lecturas ADS-B (adsb.lol) por corrida, guarda la traza de cada avioneta sobre PR por 48 h
    y marca los vuelos largos en zigzag o círculos que se repiten."""
    out = []
    mem = ESTADO_REF.setdefault("vuelos_bajos", {})
    hist = ESTADO_REF.setdefault("patron_historial", {})
    for i in range(3):
        if i: time.sleep(40)
        ac = None
        for intento in range(2):
            try:
                ac = get("https://api.adsb.lol/v2/point/18.2/-66.4/140").json().get("ac", []); break
            except Exception as e:
                if "429" in str(e) and intento == 0: time.sleep(15); continue
                print("  ! adsb patrón", str(e)[:80])
        if ac is None: continue
        ahora = time.time()
        for a in ac:
            lat, lon, alt = a.get("lat"), a.get("lon"), a.get("alt_baro")
            if lat is None or not en_caja(lat, lon, PR_VUELO) or not isinstance(alt, (int, float)) or alt > 16000 or alt < 300:
                continue
            tipo = a.get("t") or ""; cat = a.get("category") or ""
            cs = (a.get("flight") or "").strip()
            if cat == "A7" or (tipo and tipo.startswith(("R44", "R22", "EC", "AS3", "B06", "B407", "H60", "S76"))): continue  # helicópteros
            if re.match(r"^[A-Z]{3}\d", cs): continue                    # vuelos de aerolíneas y rutas comerciales
            if not (cat in ("A1", "A2") or TIPOS_LIGEROS.match(tipo)): continue
            hx = a.get("hex", "?")
            r = mem.setdefault(hx, {"reg": a.get("r") or cs or hx, "tipo": tipo or "?", "pts": []})
            if a.get("r"): r["reg"] = a["r"]
            if tipo: r["tipo"] = tipo
            if not r["pts"] or ahora - r["pts"][-1][3] > 20:
                r["pts"].append([round(lat, 4), round(lon, 4), int(alt), int(ahora)])
    lim = time.time() - 48 * 3600
    for hx in list(mem):
        mem[hx]["pts"] = [p for p in mem[hx]["pts"] if p[3] >= lim][-500:]
        if not mem[hx]["pts"]: del mem[hx]
    sesiones = []
    for hx, r in mem.items():
        pts, act = r["pts"], []
        grupos = []
        for p in pts:
            if act and p[3] - act[-1][3] > 30 * 60: grupos.append(act); act = []
            act.append(p)
        if act: grupos.append(act)
        for g in grupos:
            if len(g) < 6: continue
            m = _analizar_sesion(g)
            irregular = (m["duracion_min"] >= 40 and m["ruta_km"] >= 50 and m["giros"] >= 4
                         and m["tortuosidad"] >= 2.5 and m["cerca_aeropuerto"] < 0.5)
            if not irregular: continue
            fin = datetime.fromtimestamp(g[-1][3], timezone.utc)
            dia = fin.astimezone(timezone(timedelta(hours=-4))).date().isoformat()
            dias = hist.setdefault(r["reg"], [])
            if dia not in dias: dias.append(dia)
            sesiones.append({"hex": hx, "registro": r["reg"], "tipo": r["tipo"], **m,
                             "inicio_utc": datetime.fromtimestamp(g[0][3], timezone.utc).isoformat(timespec="minutes"),
                             "fin_utc": fin.isoformat(timespec="minutes"),
                             "puntos": [[p[0], p[1]] for p in g]})
    lim30 = (NOW - timedelta(days=30)).date().isoformat()
    for k in list(hist):
        hist[k] = sorted(d for d in hist[k] if d >= lim30)[-30:]
        if not hist[k]: del hist[k]
    for se in sesiones: se["dias_vista_30d"] = len(hist.get(se["registro"], []))
    sesiones.sort(key=lambda x: x["fin_utc"], reverse=True)
    ultimo = sesiones[0] if sesiones else ESTADO_REF.get("patron_ultimo")
    if sesiones:
        ESTADO_REF["patron_ultimo"] = {k: v for k, v in sesiones[0].items()}
    mas_largo = max(sesiones, key=lambda x: x["duracion_min"]) if sesiones else None
    VUELOS_PATRON.update({"ultimo": ultimo, "mas_largo": mas_largo, "recientes": sesiones[:8],
                          "vigilando": len(mem), "repetidos": sorted(((k, len(v)) for k, v in hist.items() if len(v) >= 2),
                                                                      key=lambda x: -x[1])[:8],
                          "nota": "Patrón de vuelo en zigzag o círculos durante 40 min o más, lejos de los aeropuertos. "
                                  "Así vuelan los aviones de siembra de nubes, pero también los de fotografía aérea, mapeo, "
                                  "patrullaje y entrenamiento. Los datos ADS-B no dicen el propósito del vuelo.",
                          "fuente": {"nombre": "adsb.lol (ADS-B abierto, licencia ODbL)", "url": "https://adsb.lol/"}})
    return out

# ------------------------------------------------------------------ clima y polvo del Sahara
# Temperatura y lluvia por pueblo: Servicio Nacional de Meteorología (api.weather.gov, dominio público).
# Calidad del aire y polvo: Open-Meteo Air Quality (modelo Copernicus CAMS), igual que Sahara Alert PR.
# Se actualiza una vez por hora (las corridas intermedias reusan lo guardado).
MUNICIPIOS = [('72001', 'Adjuntas', 18.1778, -66.7511), ('72003', 'Aguada', 18.361, -67.1733), ('72005', 'Aguadilla', 18.4576, -67.1187), ('72007', 'Aguas Buenas', 18.2524, -66.1343), ('72009', 'Aibonito', 18.1321, -66.2583), ('72013', 'Arecibo', 18.4053, -66.6771), ('72015', 'Arroyo', 17.9903, -66.0573), ('72011', 'Añasco', 18.2898, -67.1227), ('72017', 'Barceloneta', 18.4464, -66.5634), ('72019', 'Barranquitas', 18.2019, -66.3075), ('72021', 'Bayamón', 18.3473, -66.1702), ('72023', 'Cabo Rojo', 18.0418, -67.154), ('72025', 'Caguas', 18.2186, -66.0537), ('72027', 'Camuy', 18.4208, -66.8641), ('72029', 'Canóvanas', 18.3196, -65.8844), ('72031', 'Carolina', 18.3778, -65.9618), ('72033', 'Cataño', 18.4388, -66.1403), ('72035', 'Cayey', 18.1087, -66.1437), ('72037', 'Ceiba', 18.2497, -65.6744), ('72039', 'Ciales', 18.2928, -66.5186), ('72041', 'Cidra', 18.1772, -66.1651), ('72043', 'Coamo', 18.0974, -66.3598), ('72045', 'Comerío', 18.2323, -66.2189), ('72047', 'Corozal', 18.3044, -66.3299), ('72049', 'Culebra', 18.3177, -65.2891), ('72051', 'Dorado', 18.4351, -66.2681), ('72053', 'Fajardo', 18.3158, -65.6765), ('72054', 'Florida', 18.3737, -66.5602), ('72057', 'Guayama', 18.0066, -66.1303), ('72059', 'Guayanilla', 18.04, -66.7979), ('72061', 'Guaynabo', 18.3457, -66.1146), ('72063', 'Gurabo', 18.264, -65.975), ('72055', 'Guánica', 17.9832, -66.9197), ('72065', 'Hatillo', 18.4099, -66.7994), ('72067', 'Hormigueros', 18.1337, -67.1117), ('72069', 'Humacao', 18.1411, -65.8124), ('72071', 'Isabela', 18.4519, -67.0025), ('72073', 'Jayuya', 18.2031, -66.5859), ('72075', 'Juana Díaz', 18.0502, -66.4965), ('72077', 'Juncos', 18.219, -65.9107), ('72079', 'Lajas', 18.0092, -67.0401), ('72081', 'Lares', 18.2647, -66.8626), ('72083', 'Las Marías', 18.2347, -66.9854), ('72085', 'Las Piedras', 18.1873, -65.8689), ('72087', 'Loíza', 18.4214, -65.8987), ('72089', 'Luquillo', 18.3463, -65.7266), ('72091', 'Manatí', 18.4203, -66.4916), ('72093', 'Maricao', 18.172, -66.9519), ('72095', 'Maunabo', 18.0175, -65.9172), ('72097', 'Mayagüez', 18.2069, -67.1105), ('72099', 'Moca', 18.3749, -67.0791), ('72101', 'Morovis', 18.3189, -66.4217), ('72103', 'Naguabo', 18.2283, -65.7618), ('72105', 'Naranjito', 18.2851, -66.2584), ('72107', 'Orocovis', 18.2151, -66.4417), ('72109', 'Patillas', 18.0282, -66.0084), ('72111', 'Peñuelas', 18.0645, -66.7285), ('72113', 'Ponce', 18.0604, -66.62), ('72115', 'Quebradillas', 18.4404, -66.9205), ('72117', 'Rincón', 18.336, -67.231), ('72119', 'Río Grande', 18.3492, -65.8062), ('72121', 'Sabana Grande', 18.0829, -66.9407), ('72123', 'Salinas', 18.012, -66.25), ('72125', 'San Germán', 18.1082, -67.0395), ('72127', 'San Juan', 18.3888, -66.0606), ('72129', 'San Lorenzo', 18.15, -65.9824), ('72131', 'San Sebastián', 18.3301, -66.9681), ('72133', 'Santa Isabel', 17.9945, -66.3928), ('72135', 'Toa Alta', 18.3601, -66.2452), ('72137', 'Toa Baja', 18.4285, -66.2008), ('72139', 'Trujillo Alto', 18.3276, -65.9947), ('72141', 'Utuado', 18.2657, -66.6959), ('72143', 'Vega Alta', 18.4097, -66.3394), ('72145', 'Vega Baja', 18.4253, -66.4004), ('72147', 'Vieques', 18.1226, -65.4391), ('72149', 'Villalba', 18.1267, -66.4769), ('72151', 'Yabucoa', 18.0709, -65.8992), ('72153', 'Yauco', 18.0897, -66.8588)]
CARIBE_PUNTOS = [(la, lo) for la in (10, 13, 16, 19, 22, 25) for lo in range(-84, -23, 5)]   # Caribe y Atlántico hasta cerca de África
POLVO_UMBRALES = [("Mínimo", 10), ("Leve", 40), ("Moderado", 80), ("Denso", 150), ("Muy denso", 10 ** 9)]
POLVO_EVENTO = 40          # µg/m³ en superficie: desde aquí se cuenta como evento de polvo (igual que Sahara Alert)
CLIMA = {}
NWS_H = {"User-Agent": "OSINT-PR (github.com/garta15/centinela)", "Accept": "application/geo+json"}

def _nivel_polvo(d):
    if d is None: return None
    return next(n for n, m in POLVO_UMBRALES if d < m)

def _aqi_txt(a):
    if a is None: return None
    for lim, t in ((50, "Buena"), (100, "Moderada"), (150, "Dañina para grupos sensibles"), (200, "Dañina"), (300, "Muy dañina")):
        if a <= lim: return t
    return "Peligrosa"

def _serie_horaria(prop):
    """Convierte una serie del NWS ({validTime: 'inicio/PTnH', value}) en {hora UTC: valor}."""
    out = {}
    for v in (prop or {}).get("values", []):
        ini, dur = v["validTime"].split("/")
        t = datetime.fromisoformat(ini)
        m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?", dur)
        horas = int(m.group(1) or 0) * 24 + int(m.group(2) or 0) if m else 1
        for h in range(max(1, horas)):
            out[(t + timedelta(hours=h)).replace(minute=0, second=0)] = (v["value"], max(1, horas))
    return out

def _clima_pueblo(fips, lat, lon, grid):
    url = grid.get(fips)
    if not url:
        url = requests.get(f"https://api.weather.gov/points/{lat},{lon}", headers=NWS_H, timeout=TIMEOUT).json()["properties"]["forecastGridData"]
        grid[fips] = url
    p = requests.get(url, headers=NWS_H, timeout=TIMEOUT).json()["properties"]
    ahora = NOW.replace(minute=0, second=0, microsecond=0)
    temp = _serie_horaria(p.get("temperature")); sens = _serie_horaria(p.get("apparentTemperature"))
    pop = _serie_horaria(p.get("probabilityOfPrecipitation")); qpf = _serie_horaria(p.get("quantitativePrecipitation"))
    def intervalo(prop):     # primer intervalo (mín. de la noche / máx. del día) que todavía no termina
        for v in (prop or {}).get("values", []):
            ini, dur = v["validTime"].split("/")
            t = datetime.fromisoformat(ini); m = re.match(r"PT?(\d+)H", dur)
            if t + timedelta(hours=int(m.group(1)) if m else 12) > NOW: return v["value"], t
        return None, None
    tmin, tmin_t = intervalo(p.get("minTemperature")); tmax, _ = intervalo(p.get("maxTemperature"))
    cielo = (_serie_horaria(p.get("skyCover")).get(ahora) or (None,))[0]
    wx = (_serie_horaria(p.get("weather")).get(ahora) or (None,))[0] or []
    tormenta = any((w or {}).get("weather") == "thunderstorms" for w in (wx if isinstance(wx, list) else []))
    # lluvias en las próximas 24 h: horas con 40 % o más de probabilidad, agrupadas en ventanas
    ventanas, act = [], None
    for h in range(24):
        t = ahora + timedelta(hours=h)
        pr_ = (pop.get(t) or (0, 1))[0] or 0
        mm = ((qpf.get(t) or (0, 1))[0] or 0) / (qpf.get(t) or (0, 1))[1]
        if pr_ >= 40:
            if act and act["_fin"] == t: act["_fin"] = t + timedelta(hours=1); act["prob"] = max(act["prob"], pr_); act["mm"] += mm
            else:
                act = {"_ini": t, "_fin": t + timedelta(hours=1), "prob": pr_, "mm": mm}; ventanas.append(act)
    for v in ventanas:
        v.update({"inicio_utc": v.pop("_ini").isoformat(timespec="minutes"), "fin_utc": v.pop("_fin").isoformat(timespec="minutes"),
                  "mm": round(v["mm"], 1)})
        v["horas"] = int((datetime.fromisoformat(v["fin_utc"]) - datetime.fromisoformat(v["inicio_utc"])).total_seconds() // 3600)
    c = lambda x: None if x is None else round(x, 1)
    return {"temp_c": c((temp.get(ahora) or (None,))[0]), "sensacion_c": c((sens.get(ahora) or (None,))[0]),
            "min_noche_c": c(tmin), "max_hoy_c": c(tmax), "prob_lluvia_ahora": (pop.get(ahora) or (0,))[0],
            "cielo_pct": cielo, "tormenta": tormenta,
            "lluvias_24h": ventanas[:4]}

def _pron6(horas, dust, pasos=21):
    """Polvo pronosticado cada 6 h desde la hora actual (0, 6, 12… hasta 120 h)."""
    ahora = NOW.replace(minute=0, second=0, microsecond=0)
    d = {datetime.fromisoformat(h).replace(tzinfo=timezone.utc): v for h, v in zip(horas, dust)}
    return [None if d.get(ahora + timedelta(hours=6 * i)) is None else round(d[ahora + timedelta(hours=6 * i)]) for i in range(pasos)]

def _condicion(lista):
    """Condición del tiempo en PR ahora (la que más pueblos tienen): soleado, parcial, nublado, lluvia o tormenta."""
    from collections import Counter
    hora = (NOW + timedelta(hours=-4)).hour
    def una(p):
        if p.get("tormenta"): return "tormenta"
        if (p.get("prob_lluvia_ahora") or 0) >= 50: return "lluvia"
        c = p.get("cielo_pct")
        if c is None: return None
        return "nublado" if c >= 75 else "parcial" if c >= 30 else "despejado"
    v = Counter(x for x in map(una, lista) if x)
    if not v: return None
    tipo = "tormenta" if v["tormenta"] >= 8 else "lluvia" if v["lluvia"] >= 15 else v.most_common(1)[0][0]
    if tipo in ("lluvia", "tormenta") and v[tipo] < 8: tipo = v.most_common(1)[0][0]
    return {"tipo": tipo, "noche": not (6 <= hora < 18),
            "texto": {"despejado": "Despejado", "parcial": "Parcialmente nublado", "nublado": "Nublado", "lluvia": "Lluvia", "tormenta": "Tormentas"}[tipo]}

def _episodio_polvo(horas, dust):
    """Desde ahora: si hay polvo de evento, hasta cuándo; si no, cuándo llega y cuánto dura (próximos 5 días)."""
    ahora = NOW.replace(minute=0, second=0, microsecond=0)
    serie = [(datetime.fromisoformat(h).replace(tzinfo=timezone.utc), d) for h, d in zip(horas, dust)]
    serie = [(t, d) for t, d in serie if t >= ahora and d is not None]
    ini = fin = None; pico = 0
    for t, d in serie:
        if d >= POLVO_EVENTO:
            if ini is None: ini = t
            fin = t + timedelta(hours=1); pico = max(pico, d)
        elif ini is not None and t - fin >= timedelta(hours=3):
            break
    if ini is None: return None
    return {"inicio_utc": ini.isoformat(timespec="minutes"), "fin_utc": fin.isoformat(timespec="minutes"),
            "horas": int((fin - ini).total_seconds() // 3600), "ya": ini <= ahora, "pico": round(pico)}

# Olas para quien navega: boyas de CariCOOS/NDBC (lo medido) + pronóstico de olas del NWS por costa.
COSTAS = [  # (nombre, lat, lon del mar frente a la costa, boya NDBC más cercana)
    ("Costa norte · San Juan", 18.55, -66.10, "41053"), ("Costa norte · Arecibo", 18.56, -66.70, "41121"),
    ("Costa oeste · Rincón y Mayagüez", 18.30, -67.35, "41115"), ("Costa sur · Ponce", 17.85, -66.55, "42085"),
    ("Costa sureste · Guayama y Yabucoa", 17.88, -65.95, None), ("Este · Fajardo y Vieques", 18.25, -65.50, "41056"),
    ("Culebra y Saint Thomas", 18.47, -65.20, "41058"),
]
OLAS = []

def _boya(est):
    txt = requests.get(f"https://www.ndbc.noaa.gov/data/realtime2/{est}.txt", headers=UA, timeout=TIMEOUT).text.splitlines()
    cab = txt[0].lstrip("#").split()
    for linea in txt[2:30]:
        v = dict(zip(cab, linea.split()))
        if v.get("WVHT", "MM") != "MM":
            t = datetime(int(v["YY"]), int(v["MM"]), int(v["DD"]), int(v["hh"]), int(v["mm"]), tzinfo=timezone.utc)
            num = lambda k: None if v.get(k, "MM") == "MM" else float(v[k])
            return {"hora_utc": t.isoformat(timespec="minutes"), "ola_m": num("WVHT"), "periodo_s": num("DPD"),
                    "direccion": num("MWD"), "agua_c": num("WTMP"), "viento_ms": num("WSPD"),
                    "url": f"https://www.ndbc.noaa.gov/station_page.php?station={est}"}
    return None

def _olas(grid):
    out = []
    for nombre, la, lo, boya in COSTAS:
        c = {"nombre": nombre, "lat": la, "lon": lo}
        try:
            k = f"mar{la},{lo}"
            url = grid.get(k) or requests.get(f"https://api.weather.gov/points/{la},{lo}", headers=NWS_H, timeout=TIMEOUT).json()["properties"]["forecastGridData"]
            grid[k] = url
            serie = _serie_horaria(requests.get(url, headers=NWS_H, timeout=TIMEOUT).json()["properties"].get("waveHeight"))
            ahora = NOW.replace(minute=0, second=0, microsecond=0)
            val = lambda h: (serie.get(ahora + timedelta(hours=h)) or (None,))[0]
            vals24 = [val(h) for h in range(24) if val(h) is not None]; vals48 = [val(h) for h in range(24, 48) if val(h) is not None]
            c.update({"pron_ahora_m": val(0), "pron_max24_m": max(vals24) if vals24 else None, "pron_max48_m": max(vals48) if vals48 else None,
                      "pron_url": f"https://marine.weather.gov/MapClick.php?lat={la}&lon={lo}"})
        except Exception as e:
            print("  ! olas NWS", nombre, str(e)[:60])
        if boya:
            try: c["boya"] = {"id": boya, **(_boya(boya) or {})}
            except Exception as e: print("  ! boya", boya, str(e)[:60])
        out.append(c)
    return out

SISMOS_PR = []
def f_temblores_pr():
    """Temblores de los últimos 7 días que pueden afectar a PR: M2+ hasta 100 km de PR (incluye Mona, Vieques y Culebra), M4.5+ hasta 400 km,
    M6+ hasta 1,200 km y M7+ en el Caribe/Atlántico (USGS, incluye la Red Sísmica de PR)."""
    ini = (NOW - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S")
    q = "https://earthquake.usgs.gov/fdsnws/event/1/query"
    cerca = get(q, params={"format": "geojson", "starttime": ini, "minlatitude": 16.0, "maxlatitude": 21.0,
                           "minlongitude": -69.5, "maxlongitude": -63.0, "minmagnitude": 2, "orderby": "time"}).json().get("features", [])
    try:
        grandes = get(q, params={"format": "geojson", "starttime": ini, "minlatitude": 0, "maxlatitude": 45,
                                 "minlongitude": -95, "maxlongitude": -10, "minmagnitude": 4.5, "orderby": "time"}).json().get("features", [])
    except Exception: grandes = []
    vistos, feats = set(), []
    for f in cerca + grandes:
        if f["id"] in vistos: continue
        vistos.add(f["id"]); lo, la = f["geometry"]["coordinates"][:2]
        if _afecta_pr(la, lo, f["properties"].get("mag")): feats.append(f)
    feats.sort(key=lambda f: -f["properties"]["time"])
    for f in feats[:120]:
        p, (lo, la, prof) = f["properties"], f["geometry"]["coordinates"]
        SISMOS_PR.append({"id": f["id"], "mag": round(p["mag"], 1) if p.get("mag") is not None else None, "tipo_mag": p.get("magType"),
                          "lugar": p.get("place") or "", "lat": round(la, 3), "lon": round(lo, 3), "prof_km": round(prof or 0, 1),
                          "hora_utc": datetime.fromtimestamp(p["time"] / 1000, timezone.utc).isoformat(timespec="minutes"),
                          "sentido": p.get("felt"), "tsunami": p.get("tsunami"), "url": p.get("url"),
                          "dist_pr_km": round(_dist_pr_km(la, lo))})
    return []

def f_clima():
    """Clima por pueblo (NWS) y calidad del aire / polvo del Sahara (Open-Meteo CAMS) + puntos del Caribe."""
    cache = ESTADO_REF.get("clima_cache") or {}
    if cache.get("t") and NOW.timestamp() - cache["t"] < 55 * 60 and "olas" in (cache.get("d") or {}) and (cache.get("d") or {}).get("pron_v") == 3:
        CLIMA.update(cache["d"]); return _senales_clima()
    grid = ESTADO_REF.setdefault("nws_grid", {})
    pueblos = {f: {"fips": f, "nombre": n, "lat": la, "lon": lo} for f, n, la, lo in MUNICIPIOS}
    from concurrent.futures import ThreadPoolExecutor
    def uno(m):
        try: return m[0], _clima_pueblo(m[0], m[2], m[3], grid)
        except Exception as e: return m[0], {"error": str(e)[:80]}
    with ThreadPoolExecutor(6) as ex:
        for f, r in ex.map(uno, MUNICIPIOS): pueblos[f].update(r)
    aq_ok = False
    try:
        lat = ",".join(str(m[2]) for m in MUNICIPIOS); lon = ",".join(str(m[3]) for m in MUNICIPIOS)
        aq = get("https://air-quality-api.open-meteo.com/v1/air-quality",
                 params={"latitude": lat, "longitude": lon, "current": "us_aqi,dust,pm10,pm2_5",
                         "hourly": "dust,us_aqi", "forecast_days": 5, "timezone": "GMT"}).json()
        for m, r in zip(MUNICIPIOS, aq):
            cur, hr = r.get("current", {}), r.get("hourly", {})
            d = cur.get("dust"); pm10 = cur.get("pm10"); a = cur.get("us_aqi")
            por_polvo = d is not None and (d >= POLVO_EVENTO or (pm10 and d >= 20 and d / pm10 >= 0.5))
            pueblos[m[0]].update({"aqi": a, "aqi_txt": _aqi_txt(a), "polvo": None if d is None else round(d), "pm10": pm10,
                                  "pm2_5": cur.get("pm2_5"), "polvo_nivel": _nivel_polvo(d), "por_polvo": bool(por_polvo),
                                  "episodio_polvo": _episodio_polvo(hr.get("time", []), hr.get("dust", [])),
                                  "polvo_pron": _pron6(hr.get("time", []), hr.get("dust", []))})
        aq_ok = True
    except Exception as e:
        print("  ! calidad del aire", str(e)[:100])
    caribe = []
    try:
        aq = get("https://air-quality-api.open-meteo.com/v1/air-quality",
                 params={"latitude": ",".join(str(p[0]) for p in CARIBE_PUNTOS), "longitude": ",".join(str(p[1]) for p in CARIBE_PUNTOS),
                         "current": "dust", "hourly": "dust", "forecast_days": 5, "timezone": "GMT"}).json()
        for (la, lo), r in zip(CARIBE_PUNTOS, aq):
            hd = (r.get("hourly") or {}).get("dust") or []
            caribe.append({"lat": la, "lon": lo, "polvo": (r.get("current") or {}).get("dust"),
                           "polvo_24h": _pron6((r.get("hourly") or {}).get("time", []), hd)})   # cada 6 h desde ahora, 5 días
    except Exception as e:
        print("  ! polvo Caribe", str(e)[:100])
    try: olas = _olas(grid)
    except Exception as e: print("  ! olas", e); olas = []
    lista = list(pueblos.values())
    ok = [p for p in lista if p.get("temp_c") is not None]
    if not ok and not aq_ok:
        if cache.get("d"): CLIMA.update(cache["d"]); return _senales_clima()
        raise RuntimeError("sin datos del NWS ni de Open-Meteo")
    prom = lambda k: round(sum(p[k] for p in lista if p.get(k) is not None) / max(1, sum(1 for p in lista if p.get(k) is not None)), 1)
    con_polvo = [p for p in lista if p.get("por_polvo")]
    llegan = [p["episodio_polvo"] for p in lista if p.get("episodio_polvo")]
    CLIMA.update({"actualizado_utc": NOW.isoformat(timespec="minutes"), "pron_v": 3, "pueblos": lista, "caribe": caribe, "olas": olas,
                  "resumen": {"temp_prom_c": prom("temp_c") if ok else None, "condicion": _condicion(lista), "min_noche_prom_c": prom("min_noche_c") if ok else None,
                              "pueblos_con_lluvia_24h": sum(1 for p in lista if p.get("lluvias_24h")),
                              "polvo_prom": prom("polvo") if aq_ok else None, "polvo_nivel": _nivel_polvo(prom("polvo")) if aq_ok else None,
                              "pueblos_con_polvo": len(con_polvo),
                              "polvo_proximo": min(llegan, key=lambda e: e["inicio_utc"]) if llegan else None},
                  "fuentes": [{"nombre": "Servicio Nacional de Meteorología (NWS) — temperatura y lluvia por pueblo", "url": "https://www.weather.gov/sju/"},
                              {"nombre": "Open-Meteo Air Quality (Copernicus CAMS) — polvo y calidad del aire", "url": "https://open-meteo.com/en/docs/air-quality-api"},
                              {"nombre": "Boyas CariCOOS / NOAA NDBC — olas medidas", "url": "https://www.caricoos.org/"},
                              {"nombre": "USGS — temblores", "url": "https://earthquake.usgs.gov/earthquakes/map/"}]})
    ESTADO_REF["clima_cache"] = {"t": NOW.timestamp(), "d": dict(CLIMA)}
    return _senales_clima()

def _senales_clima():
    r = CLIMA.get("resumen") or {}
    out = []
    n = len([p for p in CLIMA.get("pueblos", []) if p.get("por_polvo")])
    if n >= 20:
        out.append(senal("Open-Meteo CAMS", "Polvo del Sahara", 1, f"Polvo del Sahara en {n} pueblos de PR",
                         f"Polvo promedio {r.get('polvo_prom')} µg/m³ ({r.get('polvo_nivel')}).", url="https://open-meteo.com/",
                         clave=f"polvo-{NOW:%Y%m%d}", alcance="familia", seccion="pr"))
    return out

# ------------------------------------------------------------------ embalses de Puerto Rico
# Nivel en tiempo real: USGS (Servicio Geológico de EE. UU.), estaciones en cada represa, cada 15 min.
# Categoría oficial: gráfica diaria de la AAA (5:00 a.m.), leída por el color de cada barra.
# (nombre, municipio, estación USGS, parámetro USGS que usa la AAA, principal para el área metro/servicio)
EMBALSES_DEF = [
    ("Carraízo", "Trujillo Alto", "50059000", "72376", True), ("La Plata", "Toa Alta", "50045000", "72380", True),
    ("Cidra", "Cidra", "50047550", "72376", True), ("Toa Vaca", "Villalba", "50111210", "72376", False),
    ("Río Blanco", "Naguabo", "50076800", "72376", False), ("Fajardo", "Fajardo", "50071225", "72376", False),
    ("Carite", "Guayama", "50039995", "72376", False), ("Patillas", "Patillas", "50093045", "72376", True),
    ("Guineo", "Orocovis", "50032290", "72376", False), ("Matrullas", "Orocovis", "50032590", "72376", False),
    ("Guayabal", "Juana Díaz", "50111300", "72376", False), ("Garzas", "Adjuntas", "50020100", "72376", False),
    ("Guayo", "Lares", "50141500", "72376", False), ("Lucchetti", "Yauco", "50125780", "72376", False),
    ("Loco", "Yauco", "50128900", "72376", False), ("Dos Bocas", "Arecibo", "50027100", "72376", True),
    ("Caonillas", "Utuado", "50026140", "72376", True), ("Guajataca", "Quebradillas", "50010800", "72376", True),
    ("Cerrillos", "Ponce", "50113950", "72376", True),
]
# Umbrales en metros publicados por la AAA en su gráfica (entrada a seguridad, observación, ajustes, control).
# None = la gráfica no lo muestra; entonces manda la categoría oficial del día.
UMBRALES_AAA = {
    "Carraízo": (39.70, 38.50, 37.00, 30.00), "La Plata": (47.70, 44.90, 40.50, 30.00),
    "Cidra": (None, 400.23, 398.37, 395.50), "Toa Vaca": (None, 139.60, 132.60, 123.00),
    "Río Blanco": (26.50, 24.25, 22.50, 20.00), "Fajardo": (48.30, 44.50, 40.50, 36.00),
    "Carite": (541.16, 538.16, 536.16, 532.16), "Patillas": (None, 58.82, 57.00, 53.34),
    "Guineo": (899.16, 897.33, 895.50, 893.98), "Matrullas": (733.04, 731.22, 729.39, 727.86),
    "Guayabal": (102.72, 101.80, 99.97, 98.45), "Garzas": (733.04, 731.22, 729.39, 727.86),
    "Guayo": (441.96, 440.13, 438.30, 436.78), "Lucchetti": (170.69, 168.86, 167.03, 165.51),
    "Loco": (69.49, 68.88, 68.58, 67.06), "Dos Bocas": (88.09, 86.26, 84.43, 82.91),
    "Caonillas": (248.00, 244.00, 242.00, 235.00), "Guajataca": (194.00, 190.00, 186.00, 184.00),
    "Cerrillos": (160.90, 152.40, 144.80, 137.50),
}
CATEG = ["desborde", "seguridad", "observacion", "ajustes", "control", "fuera"]
CATEG_TXT = {"desborde": "Desborde", "seguridad": "Seguridad", "observacion": "Observación", "ajustes": "Ajustes operacionales",
             "control": "Control", "fuera": "Fuera de servicio"}
CATEG_PUNTOS = {"desborde": 0, "seguridad": 0, "observacion": 30, "ajustes": 60, "control": 85, "fuera": 100}
EMBALSES = {}

def _categorias_aaa():
    """Lee la gráfica oficial de hoy de la AAA y devuelve {embalse: categoría} según el color de cada barra."""
    from PIL import Image
    pag = get("https://www.acueductospr.com/infraestructura/niveles-de-los-embalses").text
    m = re.findall(r'https?://appweb\.acueductospr\.com/AAA_Embalses/ImageFiles/current_chart_(\d{8})\d*\.png', pag)
    url = re.search(r'https?://appweb\.acueductospr\.com/AAA_Embalses/ImageFiles/current_chart_\d+\.png', pag)
    if not url: raise RuntimeError("no se encontró la gráfica de la AAA")
    im = Image.open(io.BytesIO(get(url.group(0)).content)).convert("RGB")
    w, h = im.size
    # colores de la leyenda (columna izquierda): desborde, seguridad, observación, ajustes, control, fuera de servicio
    xl = int(w * 0.024)
    leyenda = {c: im.getpixel((xl, int(h * f))) for c, f in
               zip(CATEG, (0.43, 0.525, 0.625, 0.72, 0.82, 0.905))}
    y = int(h * 0.915)
    barras, cur = [], None
    for x in range(int(w * 0.11), w):
        col = max(im.getpixel((x, y))) > 90
        if col and cur is None: cur = [x, x]
        elif col: cur[1] = x
        elif cur:
            if cur[1] - cur[0] > w * 0.025: barras.append(cur)
            cur = None
    if cur and cur[1] - cur[0] > w * 0.025: barras.append(cur)
    barras = barras[:len(EMBALSES_DEF)]
    if len(barras) != len(EMBALSES_DEF): raise RuntimeError(f"la gráfica tiene {len(barras)} barras")
    dist = lambda a, b: sum((p - q) ** 2 for p, q in zip(a, b))
    out = {}
    for (nombre, *_), (a, b) in zip(EMBALSES_DEF, barras):
        px = im.getpixel(((a + b) // 2, y))
        out[nombre] = min(leyenda, key=lambda c: dist(px, leyenda[c]))
    fecha = m[0] if m else ""
    return out, url.group(0), (f"{fecha[:4]}-{fecha[4:6]}-{fecha[6:]}" if fecha else "")

def f_embalses():
    """Nivel de los 19 embalses que monitorea la AAA (USGS en tiempo real + categoría oficial de la AAA)."""
    out = []
    ids = ",".join(e[2] for e in EMBALSES_DEF)
    url = f"https://waterservices.usgs.gov/nwis/iv/?format=json&sites={ids}&parameterCd=72376,72380&period=P2D"
    d = None
    for espera in (45, 60):          # el servicio del USGS a veces tarda: se reintenta con más paciencia
        try:
            r = requests.get(url, headers=UA, timeout=espera); r.raise_for_status(); d = r.json(); break
        except Exception as e:
            print("  ! USGS embalses", str(e)[:80])
    if d is None:
        ult = ESTADO_REF.get("embalses_ult")
        if ult and (NOW - datetime.fromisoformat(ult["t"])).total_seconds() < 12 * 3600:
            # el USGS no respondió: se muestra la última lectura buena (hasta 12 h), marcada como copia
            EMBALSES.update(ult["embalses"]); EMBALSES["copia_utc"] = ult["t"]
            MEDIDORES.append(ult["medidor"])
            return []
        raise RuntimeError("USGS no respondió y no hay una lectura reciente guardada")
    serie = {}
    for t in d["value"]["timeSeries"]:
        sid = t["sourceInfo"]["siteCode"][0]["value"]; p = t["variable"]["variableCode"][0]["value"]
        vals = [(datetime.fromisoformat(v["dateTime"]), float(v["value"])) for v in t["values"][0]["value"]
                if v["value"] not in ("", "-999999")]
        serie[(sid, p)] = vals
    try:
        oficial, graf, fgraf = _categorias_aaa()
    except Exception as e:
        print("  ! gráfica AAA", str(e)[:100]); oficial, graf, fgraf = {}, "", ""
    lista = []
    for nombre, pueblo, sid, par, principal in EMBALSES_DEF:
        vals = serie.get((sid, par)) or []
        if not vals: continue
        t, v = vals[-1]
        hace24 = min(vals, key=lambda x: abs((t - x[0]).total_seconds() - 86400))
        cambio = round(v - hace24[1], 2) if abs((t - hace24[0]).total_seconds() - 86400) < 3 * 3600 else None
        u = UMBRALES_AAA.get(nombre, (None,) * 4)
        cat_calc = None
        if u[3] is not None and v < u[3]: cat_calc = "fuera"
        elif u[2] is not None and v < u[2]: cat_calc = "control"
        elif u[1] is not None and v < u[1]: cat_calc = "ajustes"
        elif u[0] is not None and v < u[0]: cat_calc = "observacion"
        elif u[0] is not None: cat_calc = "seguridad"
        cat_of = oficial.get(nombre)
        # Manda la AAA; si el nivel de ahora (USGS) ya cruzó un umbral publicado hacia abajo, se usa el de ahora.
        cat = cat_of or cat_calc or "seguridad"
        if cat_calc and cat_of and CATEG.index(cat_calc) > CATEG.index(cat_of) and cat_of != "desborde": cat = cat_calc
        if cat_of == "desborde" and cat_calc in ("seguridad", None): cat = "desborde"
        prox = None   # cuánto falta para bajar al siguiente nivel
        orden = ["seguridad", "observacion", "ajustes", "control"]
        if cat in orden:
            i = orden.index(cat)
            if u[i] is not None: prox = {"nivel": CATEG_TXT[orden[i + 1]] if i < 3 else "Fuera de servicio", "metros": round(v - u[i], 2)}
        lista.append({"nombre": nombre, "municipio": pueblo, "principal": principal, "nivel_m": round(v, 2),
                      "cambio_24h_m": cambio, "medido_utc": t.astimezone(timezone.utc).isoformat(timespec="minutes"),
                      "categoria": cat, "categoria_txt": CATEG_TXT[cat], "categoria_aaa": cat_of,
                      "hasta_siguiente": prox, "usgs": f"https://waterdata.usgs.gov/monitoring-location/{sid}/"})
    if not lista: raise RuntimeError("USGS no devolvió niveles")
    lista.sort(key=lambda e: (-CATEG_PUNTOS[e["categoria"]], not e["principal"], e["nombre"]))
    pesos = [(2 if e["principal"] else 1) for e in lista]
    indice = int(round(sum(CATEG_PUNTOS[e["categoria"]] * p for e, p in zip(lista, pesos)) / sum(pesos)))
    peores = [e for e in lista if CATEG_PUNTOS[e["categoria"]] >= 60]
    nivel = 0 if indice < 15 else 1 if indice < 30 else 2 if indice < 50 else 3
    if any(e["categoria"] in ("control", "fuera") and e["principal"] for e in lista): nivel = max(nivel, 2)
    cuenta = {c: sum(1 for e in lista if e["categoria"] == c) for c in CATEG}
    motivo = ", ".join(f"{n} en {CATEG_TXT[c].lower()}" for c, n in cuenta.items() if n and c not in ("seguridad", "desborde"))
    motivo = motivo or "Todos en seguridad o desborde"
    EMBALSES.update({"lista": lista, "indice": indice, "nivel": nivel, "conteo": cuenta, "motivo": motivo,
                     "grafica_aaa": graf, "fecha_grafica": fgraf,
                     "fuentes": [{"nombre": "USGS Water Data (nivel en tiempo real)", "url": "https://waterdata.usgs.gov/state/puerto-rico/"},
                                 {"nombre": "Autoridad de Acueductos y Alcantarillados (categorías y umbrales oficiales)",
                                  "url": "https://www.acueductospr.com/infraestructura/niveles-de-los-embalses"}]})
    MEDIDORES.append({"clave": "embalses", "icono": "💧", "nombre": "Embalses de Puerto Rico", "indice": indice, "nivel": nivel,
                      "n3": len(peores), "n24": len(lista), "base": None, "medios3": 0, "motivo": motivo, "titulares": [],
                      "embalses": True})
    ESTADO_REF["embalses_ult"] = {"t": NOW.isoformat(timespec="minutes"), "embalses": dict(EMBALSES), "medidor": MEDIDORES[-1]}
    if nivel >= 1:
        out.append(senal("Embalses (USGS + AAA)", "Agua", nivel, f"💧 Embalses: {motivo}",
                         "; ".join(f"{e['nombre']} {e['nivel_m']} m ({e['categoria_txt']})" for e in peores[:5]),
                         url="https://www.acueductospr.com/infraestructura/niveles-de-los-embalses",
                         clave=f"emb-{nivel}-{NOW:%Y%m%d}", alcance="familia", seccion="pr"))
    return out


FUENTES = [("Noticieros de Puerto Rico", f_noticieros_pr), ("Medidores de seguridad nacional", f_medidores),
           ("Alertas oficiales PR (NWS)", f_nws_pr), ("Alertas civiles EE. UU. (NWS)", f_nws_nacional),
           ("Huracán sobre PR (NHC)", f_huracanes), ("Tsunami (NTWC)", f_tsunami), ("Sismos fuertes (USGS)", f_sismos),
           ("Internet PR/EE. UU. (IODA)", f_ioda), ("Apple iMessage/FaceTime", f_apple),
           ("Clima espacial (NOAA)", f_clima_espacial), ("PizzINT", f_pizzint), ("DEFCON estimado (OSINT)", f_defconlevel),
           ("Aviones militares Caribe (ADS-B)", f_militar_caribe), ("GPS Caribe (GPSJam)", f_gpsjam),
           ("Aeronaves cerca de PR (registro)", f_aeronaves_pr), ("Buques militares (reportes)", f_buques),
           ("Puertos que abastecen a PR", f_puertos),
           ("Restricciones aéreas (FAA TFR)", f_restricciones_aereas), ("Espacio aéreo (FAA NAS)", f_espacio_aereo),
           ("Cloudflare Radar (cortes y anomalías)", f_cloudflare_radar), ("NetBlocks (cortes nacionales)", f_netblocks),
           ("IODA por proveedor (ISP)", f_ioda_isp), ("Estado oficial de los gigantes (AWS, Microsoft, Google, Apple, Oracle, IBM…)", f_servicios),
           ("Downdetector (vía prensa)", f_downdetector_prensa),
           ("Energía EE. UU. (EIA)", f_energia_eeuu), ("Satélites (CelesTrak)", f_satelites),
           ("Buques AIS (AISStream)", f_buques_ais), ("Restricciones aéreas en mapa (FAA)", f_tfr_geometria),
           ("Energía Puerto Rico", f_energia_pr), ("Embalses de PR (USGS + AAA)", f_embalses),
           ("Vuelos de patrón irregular (ADS-B)", f_vuelos_patron), ("Clima y polvo del Sahara (NWS + CAMS)", f_clima),
           ("Temblores cerca de PR (USGS)", f_temblores_pr)]


REDIR_INICIO = '<script>try{if((performance.getEntriesByType("navigation")[0]||{}).type==="reload"&&!/[?&]quedar/.test(location.search))location.replace("./?intro=1")}catch(e){}</script>\n'
# ------------------------------------------------------------------ evaluación
# ------------------------------------------------------------------ los 7 termómetros del panel
GRUPOS_DEF = [
    ("servicios", "💡", "Servicios esenciales", "¿Tengo luz, agua y señal?", ["electrica", "agua", "embalses", "telecom"]),
    ("seguridad", "🇵🇷", "Seguridad en Puerto Rico", "¿Hay peligro o una emergencia declarada?", ["pr", "terror", "emergencia"]),
    ("abasto", "🚢", "Abastecimiento", "¿Llegan comida y gasolina, salen los vuelos?", ["suministros", "petroleo", "transporte"]),
    ("salud", "🏥", "Salud", "¿Hay brotes o problemas en hospitales?", ["salud"]),
    ("economia", "💵", "Economía", "¿Hay problemas con bancos y precios?", ["economia"]),
    ("tecnologia", "💻", "Tecnología y ciber", "¿Funcionan apps, bancos en línea y GPS?", ["ciber", "nube", "espacio"]),
    ("militar", "⚓", "Militar y espacio aéreo", "¿Hay actividad militar que nos toque?", ["caribe", "ataque", "guerra"]),
]
# Casos personales que no miden el tema (sí cuentan en Seguridad en PR)
_PERSONAL = re.compile(r"herid[oa]s? de bala|baleado|asalto|robo\b|hostigamiento|demanda\b|demandan|despido|tap[oó]n|"
                       r"choque|accidente de tr[aá]nsito|arrestan|acusan|sentencia|tribunal|juicio|qu[eé] hacer|consejos", re.I)
_TAPON = re.compile(r"tap[oó]n|choque|accidente de tr[aá]nsito", re.I)
_PR_LUGAR = re.compile(r"\bPR\b|Puerto Rico|San Juan|Ceiba|Vieques|Culebra|Aguadilla|Ponce|Mayag", re.I)

def _misma_historia(a, b):
    """Igual que al agrupar los medidores: 3 palabras en común, o 2 si son buena parte del titular más corto."""
    ta, tb = _tok(a), _tok(b); c = len(ta & tb)
    return c >= 3 or (c >= 2 and c / max(1, min(len(ta), len(tb))) >= 0.4)
def _parecida(a, b):
    ta, tb = _tok(a), _tok(b)
    return len(ta & tb) / max(1, len(ta | tb)) >= 0.4

_EN_ES = {"Monday": "lunes", "Tuesday": "martes", "Wednesday": "miércoles", "Thursday": "jueves", "Friday": "viernes",
          "Saturday": "sábado", "Sunday": "domingo", "January": "enero", "February": "febrero", "March": "marzo",
          "April": "abril", "May": "mayo", "June": "junio", "July": "julio", "August": "agosto", "September": "septiembre",
          "October": "octubre", "November": "noviembre", "December": "diciembre", "through": "hasta", "Local": "hora local"}
def _es_fecha(t):
    t = re.sub(r"\b(" + "|".join(_EN_ES) + r")\b", lambda m: _EN_ES[m.group(1)], t)
    return re.sub(r"(\w+) (\d{1,2}), (\d{4})", r"\2 de \1 de \3", t)

_RX_DRON_TIPO = re.compile(r"^(Q4|Q9|Q1|Q25|RQ4|MQ4|MQ9|MQ1|MQ25|RQ170|GLHK|HRON|HERM|TB2|BAYK)$", re.I)
_RX_DRON_DESC = re.compile(r"triton|reaper|global hawk|predator|gray eagle|sea guardian|uav|unmanned", re.I)
_RX_DRON_CS = re.compile(r"^(BLKCAT|TRITN|REAPR|FORTE|GHAWK)", re.I)
def _es_dron(x):
    return bool(_RX_DRON_TIPO.match(x.get("tipo") or "") or _RX_DRON_DESC.search(x.get("desc") or "") or _RX_DRON_CS.match(x.get("callsign") or ""))

def _info_militar():
    """Datos informativos (no noticias): restricciones de vuelo nuevas sobre PR, aviones y buques militares cerca."""
    info, nivel = [], 0
    for t in TFRS:
        if t.get("pr") and t.get("nuevo"):
            info.append({"tipo": "tfr", "titulo": f"Restricción de vuelo nueva de la FAA: {_es_fecha(t['lugar'])}",
                         "detalle": f"{t['tipo'].title()} · creada {t['creado']}", "url": t["url"]})
            if t.get("tipo") in ("SECURITY", "VIP", "SPECIAL"): nivel = max(nivel, 1)
    cerca = [a for a in ESTADO_REF.get("log_aviones", []) if (a.get("dist_pr_km") or 9999) <= 500 and a.get("trazas")
             and a.get("visto_utc", "") >= (NOW - timedelta(hours=3)).isoformat(timespec="minutes")]
    vistos = set()
    for a in cerca:
        if a["hex"] in vistos: continue
        vistos.add(a["hex"])
        info.append({"tipo": "avion", "titulo": f"Avión {'sin identificar' if a.get('clase') == 'no identificada' else 'militar'}"
                     f" {a.get('callsign') or a['hex']} ({a.get('tipo') or '?'}, {a.get('pais') or '?'})",
                     "detalle": f"A {a.get('dist_pr_km')} km de PR", "hora_utc": (a.get("trazas") or [{}])[-1].get("t", ""),
                     "url": f"https://globe.adsb.lol/?icao={a['hex']}"})
    muy_cerca = [a for a in cerca if (a.get("dist_pr_km") or 9999) <= 300]
    if len(muy_cerca) >= 3 or any(a.get("clase") == "no identificada" for a in muy_cerca):
        nivel = max(nivel, 1)
    if any(i["tipo"] == "tfr" for i in info) and muy_cerca:
        nivel = 2                                   # restricción nueva + aviones militares cerca: Elevado (nunca rojo por sí solo)
    for b in list(ESTADO_REF.get("log_buques_ais", {}).values())[:10]:
        info.append({"tipo": "buque", "titulo": f"Buque {b.get('nombre') or b.get('mmsi', '')}",
                     "detalle": b.get("tipo", "") or "", "url": b.get("url", "")})
    return info[:12], nivel

_RX_MIL_FUERTE = re.compile(r"kill|dead|muert|attack|ataque|strike|bombard|missile|misil|invad|invasi|shoot|derrib|drone strike|explos|war\b|guerra", re.I)
_RX_MIL_NO = re.compile(r"mascot|mascota|Army-Navy|quarterback|football|f[uú]tbol|Army-Navy game|basketball|baloncesto|stock|shares|earnings|investor|revenue|growth|acciones|bolsa de valores|veteran|veterano|retire|jubila|parade|desfile|museum|museo|anniversary|aniversario|movie|película|game\b|juego|obituar|funeral|recipe|scholarship|beca", re.I)
def militar_mundo(maximo=10):
    """Noticias militares del mundo en desarrollo (últimas 24 h): RSS directos de los medios, en inglés y español,
    agrupadas por historia; la que más medios publican va primero."""
    hist = []
    for q, hl in (("military OR missile OR troops OR airstrike OR navy OR NATO", "en"),
                  ("militar OR misiles OR tropas OR bombardeo OR OTAN OR ejército", "es")):
        try:
            items = _rss(q, hl, solo_titulo=True)
        except Exception as e:
            print("  ! militar mundo", e); continue
        for it in items:
            t = it["t"]
            if (NOW - t).total_seconds() > 24 * 3600: continue
            full = it["titulo"]; tit, _, medio = full.rpartition(" - ")
            tit = tit or full
            if _RX_MIL_NO.search(tit) or _PERSONAL.search(tit) or re.search(r"puerto rico|boricua", tit, re.I): continue
            h = next((h for h in hist if _misma_historia(tit, h["titulo"])), None)
            if h:
                if medio and medio not in h["medios"]: h["medios"].append(medio)
                h["hora_utc"] = max(h["hora_utc"], t.isoformat(timespec="minutes"))
            else:
                hist.append({"titulo": tit[:200], "url": it["url"], "hora_utc": t.isoformat(timespec="minutes"), "medios": [medio] if medio else []})
    for h in hist:
        h["n_medios"] = len(h["medios"]); h["donde"] = ""
        horas = (NOW - datetime.fromisoformat(h["hora_utc"])).total_seconds() / 3600
        h["_p"] = h["n_medios"] * 2 + (3 if _RX_MIL_FUERTE.search(h["titulo"]) else 0) - horas / 6
        # gravedad = cuántos medios hablan de la noticia: 1 amarillo, 2 anaranjado, 3 o más rojo (lista fija de medios directos)
        h["fuerza"] = "rojo" if h["n_medios"] >= 3 else "naranja" if h["n_medios"] >= 2 else "amarillo"
    hist.sort(key=lambda h: h["_p"], reverse=True)
    return [{k: v for k, v in h.items() if k != "_p"} for h in hist[:maximo]]

def agrupar_medidores():
    medd = {m["clave"]: m for m in MEDIDORES}
    out = []
    for clave, ico, nombre, pregunta, miembros in GRUPOS_DEF:
        ms = [medd[k] for k in miembros if k in medd]
        nivel = max([m["nivel"] for m in ms], default=0)
        indice = max([m["indice"] for m in ms], default=0)
        info, niv_info = _info_militar() if clave == "militar" else ([], 0)
        if niv_info > nivel:
            nivel = niv_info; indice = max(indice, [0, 25, 45][niv_info])
        # noticias: juntar las de todos los análisis del grupo, sin repetir la misma historia
        todas = []
        for m in ms:
            for x in m.get("candidatas", []) or m.get("eventos", []):
                if (clave != "seguridad" and _PERSONAL.search(x["titulo"])) or (clave == "seguridad" and _TAPON.search(x["titulo"])):
                    continue
                if not any(_parecida(x["titulo"], y["titulo"]) for y in todas):
                    todas.append({**x, "tema": m["nombre"]})
        for x in todas:
            x["horas"] = max(0, (NOW - datetime.fromisoformat(x["hora_utc"])).total_seconds() / 3600)
        todas.sort(key=_importancia, reverse=True)
        extremo = nivel >= 3                         # casos raros: más noticias en desarrollo
        n_pr, n_resto = (6, 10) if extremo else (3, 5)
        pr = [x for x in todas if x.get("donde") == "Puerto Rico" or (x.get("donde") == "Caribe" and clave != "militar")][:n_pr]
        resto = [x for x in todas if x not in pr][:n_resto]
        if extremo:                                  # en desarrollo: lo más reciente primero
            pr.sort(key=lambda x: x["hora_utc"], reverse=True); resto.sort(key=lambda x: x["hora_utc"], reverse=True)
        # militar: hasta 10 noticias militares del mundo en desarrollo (últimas 24 h), las de más impacto primero
        desarrollo = []
        if clave == "militar":
            try:
                desarrollo = militar_mundo()
            except Exception as e:
                print("  ! militar mundo", e)
        if clave == "militar" and not desarrollo:
            for x in sorted(todas, key=_importancia, reverse=True):
                if x["horas"] > 24: continue

                fuerte = x.get("nivel", 0) >= 3 or x.get("gravedad", 0) >= 4 or x.get("n_medios", 0) >= 5 or (x.get("oficial") and x.get("gravedad", 0) >= 3)
                desarrollo.append({k: x.get(k) for k in ("titulo", "url", "hora_utc", "medios", "n_medios", "donde", "gravedad")} | {"fuerza": "rojo" if fuerte else "amarillo"})
                if len(desarrollo) == 10: break
        peor = max(ms, key=lambda m: (m["nivel"], m["indice"]), default=None)
        motivo = (peor["motivo"] if peor and peor["nivel"] else "") or ("Hay datos informativos para revisar" if niv_info else
                  "Nada con cobertura sostenida de varios noticieros")
        out.append({"clave": clave, "icono": ico, "nombre": nombre, "pregunta": pregunta, "nivel": nivel, "indice": indice,
                    "motivo": motivo, "extremo": extremo, "noticias_pr": pr, "noticias_resto": resto, "informativo": info, "desarrollo": desarrollo,
                    "componentes": [{"clave": m["clave"], "nombre": m["nombre"], "nivel": m["nivel"], "indice": m["indice"],
                                     "motivo": m["motivo"]} for m in ms]})
    return out

RIESGOS = []
def calcular_riesgos():
    """Tres medidores de resumen: riesgo social (vida diaria en PR), nacional (EE. UU.) y mundial."""
    RIESGOS.clear()
    medd = {m["clave"]: m for m in MEDIDORES}
    nombres = {"social": ("Riesgo social", "La vida diaria en Puerto Rico: agua, luz, salud, comida y seguridad"),
               "nacional": ("Riesgo nacional", "Estados Unidos: comunicaciones, ciberataques, terrorismo, economía y transporte"),
               "mundial": ("Riesgo mundial", "Guerra, ataques militares, petróleo y tensiones entre países")}
    for clave, miembros in AMBITO.items():
        ms = sorted([medd[k] for k in miembros if k in medd], key=lambda m: -m["indice"])
        if not ms: continue
        idx = [m["indice"] for m in ms]
        indice = int(round(0.6 * idx[0] + 0.4 * (sum(idx[1:4]) / max(1, len(idx[1:4]))))) if len(idx) > 1 else idx[0]
        altos = [m for m in ms if m["nivel"] >= 2]
        nivel = 0 if indice < 40 else 1 if indice < 60 else 2 if indice < 80 else 3
        if len(altos) >= 3: nivel = max(nivel, 3)
        elif altos: nivel = max(nivel, 2 if len(altos) >= 2 else 1)
        if any(m["nivel"] >= 3 for m in ms): nivel = max(nivel, 3 if len(altos) >= 2 else 2)
        nom, desc = nombres[clave]
        RIESGOS.append({"clave": clave, "nombre": nom, "descripcion": desc, "indice": indice, "nivel": nivel,
                        "motivo": ", ".join(f"{m['nombre']} ({m['indice']})" for m in ms[:3]),
                        "miembros": [m["clave"] for m in ms]})
    return RIESGOS

# El nivel grande solo sube por lo que la gente en Puerto Rico siente: luz, agua, internet, clima, temblores y avisos oficiales.
# Tecnología, satélites, medidores de noticias del mundo y militares fuera de PR quedan en sus propios medidores.
_CAT_PR = {"Energía PR", "Agua", "Sismo", "Tsunami", "Huracán", "Alerta oficial", "Polvo del Sahara"}
_CAT_SI_NOMBRA_PR = {"Internet", "Interrupción internet", "Interrupción comunicaciones", "Restricción aérea", "Espacio aéreo",
                     "Alerta extrema EE. UU.", "Alerta civil EE. UU.", "Militar"}
_RX_NOMBRA_PR = re.compile(r"puerto rico|\bPR\b|san juan|\bSJU\b|borinquen|aguadilla|ceiba|vieques|culebra", re.I)

def afecta_pr(s):
    if s["categoria"] in _CAT_PR: return True
    return s["categoria"] in _CAT_SI_NOMBRA_PR and bool(_RX_NOMBRA_PR.search(s["titulo"] + " " + (s.get("detalle") or "")))

def evaluar(senales):
    pr = [s for s in senales if afecta_pr(s)]
    for s in senales: s["afecta_pr"] = s in pr
    nivel = max([s["nivel"] for s in pr], default=0)
    # Convergencia: señales elevadas de CATEGORÍAS distintas, solo entre las que afectan a PR
    ofic = {s["categoria"] for s in pr if s["nivel"] >= 2}
    cats = ofic
    conv = CFG.get("convergencia_senales", 3)
    motivo = ""
    if len(cats) >= conv and len(ofic) >= 2 and nivel < 3:
        nivel = 3
        motivo = f"Convergencia: señales elevadas en {len(cats)} categorías ({', '.join(sorted(cats))})."
    # Nivel 5 — cierre y catástrofe global: guerra abierta entre potencias, sin diplomacia.
    # Exige a la vez: medidor de guerra en ALTO (3+ medios repiten frases como "declara la guerra"),
    # ataque militar en ALTO o DEFCON 1-2 estimado, y el riesgo mundial en ALTO.
    medn = {m["clave"]: m["nivel"] for m in MEDIDORES}
    rmund = next((r["nivel"] for r in RIESGOS if r["clave"] == "mundial"), 0)
    dfc = DEFCON_EST.get("defcon") or 5
    if medn.get("guerra", 0) >= 4 and (medn.get("ataque", 0) >= 4 or dfc <= 2) and rmund >= 3:
        nivel = 5
        motivo = "Riesgo global: guerra entre países sin vía diplomática, confirmada por varias fuentes a la vez."
    top = sorted(senales, key=lambda s: (-s["afecta_pr"], -s["nivel"], s["fuente"]))
    if nivel == 0:
        resumen = "Sin riesgos relevantes para Puerto Rico en este momento."
    elif nivel == 5:
        resumen = "; ".join(s["titulo"] for s in top if s["nivel"] >= 3)[:500]
    else:
        resumen = "; ".join(s["titulo"] for s in top if s["afecta_pr"] and s["nivel"] >= max(1, nivel - 1))[:500]
        if motivo:
            resumen = motivo + " " + resumen
    return nivel, resumen, top


# ------------------------------------------------------------------ cifrado
def cifrar(obj, clave):
    """AES-256-GCM con clave derivada por PBKDF2-SHA256 (compatible con WebCrypto del navegador)."""
    import base64
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    it = 250_000
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(hashes.SHA256(), 32, salt, it).derive(clave.encode("utf-8"))
    ct = AESGCM(key).encrypt(iv, json.dumps(obj, ensure_ascii=False).encode("utf-8"), None)
    b = lambda x: base64.b64encode(x).decode()
    return {"v": 1, "alg": "PBKDF2-SHA256/AES-256-GCM", "iter": it,
            "salt": b(salt), "iv": b(iv), "ct": b(ct)}


# ------------------------------------------------------------------ salidas
def archivar_dia(status):
    """Guarda en docs/archivo/AAAA-MM-DD.json (día de Puerto Rico) lo que pasó en el día: noticias de PR, alertas sobre PR,
    señales oficiales, nivel máximo y riesgo. Lo usa el resumen que se envía cada mañana. Se guardan 35 días."""
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("America/Puerto_Rico")
    carpeta = os.path.join(DOCS, "archivo"); os.makedirs(carpeta, exist_ok=True)
    def dia(iso):
        try: return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(tz).date().isoformat()
        except Exception: return None
    hoy = NOW.astimezone(tz).date().isoformat()
    por_dia = {}
    for n in status.get("geo", []):
        d = dia(n.get("hora_utc"))
        if d: por_dia.setdefault(d, {"noticias": []})["noticias"].append(
            {k: n.get(k) for k in ("tipo", "titulo", "url", "medio", "medio_c", "autor", "areas", "hora_utc", "lugar", "precision",
                                   "validacion", "eco_medios", "externas", "resumen")})
    por_dia.setdefault(hoy, {"noticias": []})
    for d, nuevo in por_dia.items():
        f = os.path.join(carpeta, d + ".json")
        try: viejo = json.load(open(f))
        except Exception: viejo = {"fecha": d, "noticias": [], "senales": [], "nivel_max": 0, "niveles": {}}
        vistos = {x["titulo"] for x in viejo["noticias"]}
        viejo["noticias"] += [x for x in nuevo["noticias"] if x["titulo"] not in vistos]
        if d == hoy:
            vs = {x["clave"] for x in viejo["senales"]}
            for s in status.get("senales", []):
                k = (s.get("fuente", "") + "|" + s.get("titulo", ""))[:200]
                if s.get("nivel", 0) >= 1 and k not in vs:
                    viejo["senales"].append({"clave": k, "fuente": s.get("fuente"), "titulo": s.get("titulo"), "detalle": (s.get("detalle") or "")[:300],
                                             "nivel": s.get("nivel"), "url": s.get("url"), "seccion": s.get("seccion"), "hora_utc": NOW.isoformat(timespec="minutes")})
                    vs.add(k)
            viejo["nivel_max"] = max(viejo.get("nivel_max", 0), status.get("nivel", 0))
            viejo["niveles"][NOW.astimezone(tz).strftime("%H:%M")] = status.get("nivel", 0)
            rf = status.get("riesgo_familiar") or {}
            if rf and rf.get("indice", 0) >= (viejo.get("riesgo") or {}).get("indice", -1):
                viejo["riesgo"] = {k: rf.get(k) for k in ("indice", "etiqueta", "color", "categorias", "planes")}
            viejo["actualizado_utc"] = NOW.isoformat(timespec="minutes")
        json.dump(viejo, open(f, "w"), ensure_ascii=False)
    for f in sorted(os.listdir(carpeta))[:-35]:
        if f.endswith(".json"): os.remove(os.path.join(carpeta, f))

SITIO = "https://www.alertapr.com"
META_VISTA = {   # título, descripción, h1, ruta
    "panel": ("Alerta PR: noticias y alertas de Puerto Rico en tiempo real, sin anuncios",
              "Noticias de Puerto Rico en tiempo real y sin anuncios: alertas de hoy, apagones y luz (LUMA), temblores, embalses y racionamiento de agua, huracanes, clima y tsunami.",
              "Alerta PR: noticias y alertas de Puerto Rico en tiempo real, sin anuncios", "/"),
    "mapa": ("Mapa en vivo de riesgos en Puerto Rico | Alerta PR",
             "Mapa en vivo de Puerto Rico con temblores, aviones, barcos, satélites, zonas restringidas, aeropuertos y alertas oficiales.",
             "Mapa en vivo de riesgos en Puerto Rico", "/mapa"),
    "clima": ("Clima por pueblo en Puerto Rico | Alerta PR",
              "Temperatura, lluvia, viento y polvo del Sahara por pueblo en Puerto Rico, con avisos del Servicio Nacional de Meteorología.",
              "Clima por pueblo en Puerto Rico", "/beta"),
}
JSON_LD = ('\n<script type="application/ld+json">' + json.dumps({"@context": "https://schema.org", "@graph": [
    {"@type": "WebSite", "@id": SITIO + "/#sitio", "url": SITIO + "/", "name": "Alerta PR", "inLanguage": ["es", "en"],
     "description": "Noticias y alertas de Puerto Rico en tiempo real, sin anuncios: apagones, temblores, embalses, huracanes, clima y tsunami.",
     "publisher": {"@id": SITIO + "/#org"}},
    {"@type": "Organization", "@id": SITIO + "/#org", "name": "Alerta PR", "url": SITIO + "/", "logo": SITIO + "/icono-512.png",
     "email": "issues@alertapr.com", "areaServed": "Puerto Rico"}]}, ensure_ascii=False) + "</script>")
def meta_vista(v):
    t, d, _, ruta = META_VISTA[v]; t, d = html.escape(t), html.escape(d); u = SITIO + ruta
    return (f'<title>{t}</title>\n<meta name="description" content="{d}">\n<link rel="canonical" href="{u}">\n'
            f'<meta property="og:type" content="website"><meta property="og:site_name" content="Alerta PR"><meta property="og:locale" content="es_PR">\n'
            f'<meta property="og:title" content="{t}"><meta property="og:description" content="{d}"><meta property="og:url" content="{u}">\n'
            f'<meta property="og:image" content="{SITIO}/og.jpg"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">'
            f'<meta property="og:image:alt" content="Alerta PR: clima y riesgos en Puerto Rico en tiempo real">\n'
            f'<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{t}"><meta name="twitter:description" content="{d}"><meta name="twitter:image" content="{SITIO}/og.jpg">' + (JSON_LD if v == "panel" else ""))

INDEXNOW_CLAVE = "c4e1a7f09b2d4e6fa83b5d7c91e02f46"   # clave pública de IndexNow (el archivo docs/<clave>.txt prueba que el sitio es nuestro)

def indexnow():
    """Avisa a Bing (y a los demás buscadores de IndexNow) que la portada cambió. Máximo una vez por hora."""
    ult = ESTADO_REF.get("indexnow_t")
    if ult and NOW - datetime.fromisoformat(ult) < timedelta(minutes=60): return
    r = requests.post("https://api.indexnow.org/indexnow", timeout=15, json={
        "host": "www.alertapr.com", "key": INDEXNOW_CLAVE, "keyLocation": f"{SITIO}/{INDEXNOW_CLAVE}.txt",
        "urlList": [SITIO + "/", SITIO + "/beta", SITIO + "/mapa"]})
    ESTADO_REF["indexnow_t"] = NOW.isoformat()
    print(f"✓ IndexNow: {r.status_code}")

def pre_html(st):
    """Resumen en texto normal de cómo está Puerto Rico ahora. Lo leen los buscadores y quien no tenga JavaScript;
    al abrir el panel se reemplaza por el panel completo. Todo sale de los mismos datos del panel."""
    from zoneinfo import ZoneInfo
    e = lambda x: html.escape(str(x or ""))
    try: hora = datetime.fromisoformat(st["actualizado_utc"]).astimezone(ZoneInfo("America/Puerto_Rico")).strftime("%-d/%-m/%Y, %-I:%M %p").replace("AM", "a. m.").replace("PM", "p. m.")
    except Exception: hora = ""
    rf = st.get("riesgo_familiar") or {}
    luz = ((st.get("energia") or {}).get("pr") or {}).get("estado") or "Sin datos"
    emb = st.get("embalses") or {}
    crit = [x for x in emb.get("lista") or [] if x.get("categoria") in ("ajustes", "control", "fuera")]
    agua = (f"{len(crit)} embalses en ajustes o racionamiento: " + ", ".join(f"{x['nombre']} ({x.get('categoria_txt','')})" for x in crit[:6])) if crit else (emb.get("motivo") or "Sin datos").capitalize()
    tem = st.get("temblores") or []
    t24 = [t for t in tem if t.get("hora_utc", "") >= (NOW - timedelta(hours=24)).isoformat()]
    mx = max(t24, key=lambda t: t.get("mag") or 0) if t24 else None
    temb = f"{len(t24)} temblores en las últimas 24 horas" + (f"; el mayor, magnitud {mx['mag']} ({e(mx.get('lugar'))})" if mx else "")
    hur = [x for x in st.get("senales") or [] if x.get("categoria") == "Huracán"]
    cl = ((st.get("clima") or {}).get("resumen") or {})
    clima = (f"{round(cl['temp_prom_c'] * 9 / 5 + 32)}°F de promedio en la isla, {e((cl.get('condicion') or {}).get('texto','')).lower()}" if cl.get("temp_prom_c") is not None else "Sin datos")
    tsu = "Sin amenaza de tsunami" if not (st.get("tsunami") or {}).get("nivel") else "Hay un aviso de tsunami: sigue las instrucciones oficiales"
    nots = "".join(f'<li><a href="{e(n.get("url"))}" rel="noopener">{e(n.get("titulo"))}</a> <small>({e(n.get("medio"))})</small></li>' for n in (st.get("noticias_pr") or [])[:10])
    return f"""<section id="pre" class="pre" aria-label="Resumen de Puerto Rico ahora">
<h2>Puerto Rico ahora</h2>
<p class="pre-h">Actualizado el {e(hora)} (hora de Puerto Rico). Se actualiza cada 10 minutos.</p>
<ul>
<li><b>Alertas en Puerto Rico hoy:</b> nivel {st.get("nivel", 0)} de 5, {e(str(st.get("nivel_txt","")).capitalize())}. {e(st.get("resumen"))}</li>
<li><b>Índice de riesgo:</b> {e(rf.get("indice"))} de 100 ({e(str(rf.get("etiqueta","")).lower())}).</li>
<li><b>Apagones y luz en Puerto Rico (LUMA):</b> {e(luz)}.</li>
<li><b>Niveles de los embalses y racionamiento de agua:</b> {e(agua)}.</li>
<li><b>Temblores en Puerto Rico hoy:</b> {temb}.</li>
<li><b>Huracanes y clima en Puerto Rico:</b> {"; ".join(e(x["titulo"]) for x in hur) or "Sin huracanes que amenacen a Puerto Rico"}. Clima: {clima}.</li>
<li><b>Tsunami Puerto Rico:</b> {tsu}.</li>
</ul>
<h3>Noticias de Puerto Rico en tiempo real</h3>
<ul>{nots}</ul>
<p>Alerta PR reúne noticias de Puerto Rico en tiempo real y sin anuncios, con alertas de hoy sobre apagones y luz (LUMA), temblores,
niveles de los embalses y racionamiento de agua, huracanes, clima y tsunami, y un <a href="/beta">mapa de riesgos de Puerto Rico</a>.
Los datos vienen de fuentes oficiales y noticieros conocidos; mira <a href="/fuentes">las fuentes</a>.</p>
</section>"""

def fecha_diseno(tpl):
    """Cuándo cambió el diseño por última vez: si la huella de los archivos de diseño cambia, se guarda la hora."""
    h = hashlib.sha1(tpl.encode())
    for f in ("beta.html", "i18n.js", "instalar.js", "avisos.js", "sw.js", "manifest.webmanifest"):
        try: h.update(open(os.path.join(DOCS, f), "rb").read())
        except OSError: pass
    huella = h.hexdigest()[:7]
    d = ESTADO_REF.get("diseno") or {}
    if d.get("hash") != huella:
        d = {"hash": huella, "fecha": NOW.isoformat(timespec="minutes")}
        ESTADO_REF["diseno"] = d
    return d

# ---------------- Modo viaje ----------------
# Lo grave por país (y estado de EE. UU.) para quien está de viaje. El sitio no sabe quién viaja ni a dónde:
# esto es público y va dentro de cada aviso; el teléfono de la persona escoge lo de su ruta.
_V_GRAVE = re.compile(r"hurac|tormenta tropical|terremoto|sismo|tsunami|terroris|atentado|\bataques?\b|\bbomba|explosi|evacua|tirador|"
                      r"tiroteo|guerra|misil|bombardeo|estado de emergencia|toque de queda|apag[oó]n|colaps|golpe de estado|"
                      r"hurricane|tropical storm|earthquake|\battacks?\b|\battacked\b|terror|missile|evacuat|state of emergency|curfew|blackout|"
                      r"shooting|gunman|coup|riot|warship|despliegue militar|invasi|invasion|airstrike|bombard", re.I)
_V_PREOC = re.compile(r"militar|ej[eé]rcito|marines|tropas|troops|military|navy|naval|portaaviones|bloqueo|blockade|sanciones|sanctions|"
                      r"protestas?|protests?|disturbios|huelga|strike|tensi[oó]n|tension|inunda|flood|incendio|wildfire|volc[aá]n|volcano|"
                      r"brote|outbreak|epidemi|c[oó]lera|cholera|dengue|secuestr|kidnap|crimen|crime|homicid|asesinat|murder|cancel|"
                      r"suspend|cierre|closed|closure|aeropuerto|airport|vuelos|flights|crucero|cruise|alerta|warning|advierte|warns|amenaza|threat|"
                      r"intervenci|interven|intervention|ejercicios|exercises|guant[aá]namo|tormenta|storm|nevada|snow", re.I)
_V_NO = re.compile(r"\b(f[uú]tbol|soccer|nba|nfl|mlb|b[eé]isbol|baseball|tenis|golf|f1|premios|awards|grammy|oscar|box office|taquilla|"
                   r"concierto|concert|album|serie de|netflix|celebrity|celebridad|reality|estrella de|star of|hip hop|gasto fiscal|en vivo)\b", re.I)
_V_ES = {"Infobae", "El País", "Europa Press", "BBC Mundo"} | set(DOMINIO_PR)
_V_ISO_GDACS = {"CUB": "Cuba", "JAM": "Jamaica", "HTI": "Haití", "DOM": "República Dominicana", "BHS": "Bahamas", "MEX": "México",
                "BLZ": "Belice", "HND": "Honduras", "GTM": "Guatemala", "CYM": "Islas Caimán", "VGB": "Islas Vírgenes Británicas",
                "VIR": "Islas Vírgenes", "PRI": "Puerto Rico", "ABW": "Aruba", "CUW": "Curazao", "BRB": "Barbados", "LCA": "Santa Lucía",
                "MTQ": "Martinica", "GLP": "Guadalupe", "DMA": "Dominica", "ATG": "Antigua", "KNA": "San Cristóbal y Nieves",
                "SXM": "San Martín", "MAF": "San Martín", "GRD": "Granada", "VCT": "San Vicente", "TTO": "Trinidad", "TCA": "Turcas y Caicos",
                "BMU": "Bermudas", "USA": "Estados Unidos", "COL": "Colombia", "PAN": "Panamá", "VEN": "Venezuela", "CRI": "Costa Rica",
                "ESP": "España", "PRT": "Portugal", "ITA": "Italia", "FRA": "Francia", "GBR": "Reino Unido", "DEU": "Alemania", "GRC": "Grecia"}

# ---------------- Seguimiento prioritario ----------------
# Temas que el dueño marcó como prioridad: se siguen aparte, salen arriba en el panel y el mapa, y avisan al teléfono.
# Marcas de racionamiento anunciadas por la AAA (además de las categorías oficiales). Fuente: AAA, diciembre de 2026.
RACIONAMIENTO_AAA = {"La Plata": 38.0}
_RX_CUBA = re.compile(r"\bcuba\b|\bcuban[oa]?s?\b|habana|havana|guant[aá]namo|d[ií]az[- ]canel", re.I)
_RX_CUBA_MOV = re.compile(r"despliegue|deploy|buques?|warships?|destructor|destroyer|portaaviones|carrier|marines|tropas|troops|"
                          r"bloqueo|blockade|cuarentena naval|ataque|attack|strike|bombard|invasi|intervenci|intervention|ultim[aá]tum|"
                          r"evacua|embajada|embassy|ejercicios|exercises|drill|sobrevuel|aviones|aircraft|fighter|cazas|submarin|"
                          r"misil|missile|movilizaci|mobiliz|alerta|alert|guardacostas|coast guard|espacio a[eé]reo|airspace", re.I)
CUBA_CAJA = (19.3, 24.8, -86.0, -73.0)
# reacciones, mercados y análisis: hablan del ataque pero no son movimiento militar
_RX_REACCION = re.compile(r"preocupaci[oó]n|condena|rechaz|expresa|reacci|lamenta|pide (calma|di[aá]logo)|llama a|subraya|compromiso con la paz|"
                          r"wall street|bolsa|mercado|d[oó]lar|petr[oó]leo|acciones|an[aá]lisis|escenario|claves|qu[eé] se sabe|por qu[eé]|"
                          r"divisi[oó]n|divide|opini|editorial|columna|entrevista|c[aá]rteles|concerns?|condemn|reacts?|markets?|stocks|analysis|explainer|"
                          r"what we know|opinion|protest|manifiest", re.I)
# Hasta cuándo son prioridad los temas fijos (lo pidió el dueño): 1 de enero de 2027, 10:30 pm hora de PR
SEG_HASTA = datetime(2027, 1, 1, 10, 0, tzinfo=timezone.utc)   # 1 de enero de 2027, 6:00 a. m. en PR: todo vuelve a como era antes
# Algo mucho más fuerte sube a prioridad temporal: 3 horas, o 4 si es muy grave
_RX_EXTREMO = re.compile(r"muert[oe]s|fallecid|v[ií]ctimas|heridos|killed|dead|casualt|terremoto|earthquake|tsunami|hurac[aá]n categor|"
                         r"explosi[oó]n|explosion|atentado|tiroteo masivo|mass shooting|ataque (a|contra)|invadi|invasi[oó]n|guerra|declares war|"
                         r"golpe de estado|coup|estado de emergencia|state of emergency|apag[oó]n general|blackout", re.I)

TEMP_MEDIOS = 4     # cuántos medios distintos tienen que estar publicando lo mismo (en 3 h) para subirlo

def _es_espanol(t):
    return bool(re.search(r"[áéíóúñ¿¡]|\b(de|la|el|en|los|las|que|del|por|con|una?)\b", t or ""))

def _temporales(geo_pr):
    """Historias que de pronto dominan los medios con algo grave: prioridad por 3-4 horas."""
    todos = [t for t in ESTADO_REF.get("seg_temp", []) if NOW - datetime.fromisoformat(t["hasta"]) < timedelta(hours=24)]   # vencidos se recuerdan 24 h
    act = [t for t in todos if datetime.fromisoformat(t["hasta"]) > NOW]
    def parecido(a, b):     # cuánto del más corto está en el otro (mejor que Jaccard cuando un grupo crece)
        a, b = set(a), set(b)
        return len(a & b) / max(1, min(len(a), len(b)))
    lim = NOW - timedelta(hours=3)
    grupos = []
    for a in (_pool() or []):
        if a["t"] < lim: continue
        tit = a["titulo"].rsplit(" - ", 1)[0].strip()
        if _V_NO.search(tit) or not _V_GRAVE.search(tit): continue
        tk = geo_pr._tokens(tit)
        for g in grupos:
            if len(tk & g["tk"]) / max(1, len(tk | g["tk"])) >= 0.25:
                g["medios"].add(a["medio"]); g["tk"] |= tk; g["tits"].append((a["medio"] in _V_ES, tit, a["url"], a["medio"], a["t"])); break
        else:
            grupos.append({"tk": tk, "medios": {a["medio"]}, "tits": [(a["medio"] in _V_ES, tit, a["url"], a["medio"], a["t"])]})
    for g in grupos:
        if len(g["medios"]) < TEMP_MEDIOS: continue
        if _RX_CUBA.search(" ".join(t[1] for t in g["tits"])): continue          # Cuba ya tiene su seguimiento
        previo = next((t for t in todos if parecido(g["tk"], t["tk"]) >= 0.35), None)
        if previo and previo not in act: continue      # ya fue prioridad hoy: no se repite la misma historia
        tits = sorted(g["tits"], key=lambda x: (not (x[0] or _es_espanol(x[1])), -x[4].timestamp()))
        extremo = bool(_RX_EXTREMO.search(" ".join(t[1] for t in g["tits"])))
        if previo:       # sigue creciendo: se actualiza (sin alargar más allá de 4 h desde que empezó)
            if not previo.get("es") and _es_espanol(tits[0][1]): previo.update(titulo=tits[0][1][:140], es=True)
            previo.update(medios=len(g["medios"]), tk=sorted(set(previo["tk"]) | g["tk"])[:60],
                          historias=[{"t": t[1][:180], "u": t[2], "medio": t[3], "h": t[4].isoformat(timespec="minutes")} for t in tits[:6]])
            continue
        horas = 4 if (extremo or len(g["medios"]) >= 6) else 3
        nuevo = {"id": hashlib.sha1(" ".join(sorted(g["tk"])).encode()).hexdigest()[:10], "titulo": tits[0][1][:140],
                    "desde": NOW.isoformat(timespec="minutes"), "hasta": (NOW + timedelta(hours=horas)).isoformat(timespec="minutes"),
                    "horas": horas, "extremo": extremo, "medios": len(g["medios"]), "tk": sorted(g["tk"])[:60],
                    "es": _es_espanol(tits[0][1]),
                    "historias": [{"t": t[1][:180], "u": t[2], "medio": t[3], "h": t[4].isoformat(timespec="minutes")} for t in tits[:6]]}
        act.append(nuevo); todos.append(nuevo)
    act = sorted(act, key=lambda t: (-t["extremo"], -t["medios"]))[:2]
    ESTADO_REF["seg_temp"] = [t for t in todos if t in act or datetime.fromisoformat(t["hasta"]) <= NOW]
    return [{k: v for k, v in t.items() if k != "tk"} for t in act]

# ---------------- Conflicto militar EE. UU.–Cuba ----------------
# Si EE. UU. ataca Cuba (o al revés), Puerto Rico queda expuesto: Roosevelt Roads y las bases de PR son apoyo de la operación.
#  · ALTO (3) mientras haya ataques confirmados por varios medios en las últimas 72 h.
#  · CRÍTICO (4) si Cuba o sus aliados responden contra objetivos de EE. UU., o si hay amenazas o ataques que nombran a Puerto Rico.
_RX_GOLPE = re.compile(r"(ataque|ataca|atac[oó]|bombarde|strikes?|struck|attack|missiles? (on|at)|ofensiva|operaci[oó]n militar)", re.I)
_RX_REPRESALIA = re.compile(r"\b(cuba|cuban|cuban[oa]s?|la habana|havana|rusia|russia|ir[aá]n|venezuela)\b\W+(\w+\W+){0,5}?"
                            r"(contraatac[aó]|counterattack(ed|s)|retaliated|retaliates with|respondi[oó] con (misiles|drones|un ataque)|"
                            r"lanz[oó] (misiles|drones|cohetes)|fired (missiles|rockets|drones)|launched (missiles|rockets|drones)|"
                            r"atac[oó] (la |una |el )?(base|buque|destructor|guant[aá]namo|florida|cayo hueso|key west|puerto rico)|"
                            r"(struck|attacked|hit) (a |the )?(u\.?s\.? )?(base|ship|warship|destroyer|guant[aá]namo|florida|key west|puerto rico))", re.I)
# Solo ataques o amenazas dirigidos A Puerto Rico; no protestas, marchas ni opiniones dentro de Puerto Rico
_RX_PR_BLANCO = re.compile(r"(atac(ar|a|ó|an|aron)|ataque (a|contra)|bombarde\w*|misil(es)? (hacia|contra|sobre)|amenaz\w*( con atacar)?|"
                           r"(attack(s|ed)?|strike(s)?|threaten(s|ed)?( to attack)?|missiles? (at|toward|on)))\s+(a |la |el |to )?"
                           r"(puerto rico|roosevelt roads|ceiba|ramey|aguadilla|fort buchanan|base muñiz)|"
                           r"(puerto rico|roosevelt roads)\W+(\w+\W+){0,4}?(es|ser[aá]|ser[ií]a|como|is|as|becomes?|would be)\W+(un |una |a )?(blanco|objetivo militar|target)", re.I)
_RX_NO_PR = re.compile(r"\?|manifiest|protest|marcha|rechaz|condena|opini|an[aá]lisis|analysis|explainer|qu[eé] (pasar|significa)|podr[ií]a|could|might", re.I)
_RX_NO_HECHO = re.compile(r"\?|podr[ií]a|could|would|might|si (cuba|ee|estados)|ability to|capacidad de|warn|advierte|amenaza con|"
                          r"manifiest|protest|marcha|rechaz|condena|opini|an[aá]lisis|analysis|explainer|qu[eé] (pasar|significa)", re.I)

def conflicto_cuba():
    if NOW >= SEG_HASTA: return []     # después del 1 de enero 6 am se vuelve a evaluar como antes (solo medidores)
    lim = NOW - timedelta(hours=72)
    notas = [(a["t"], a["titulo"].rsplit(" - ", 1)[0], a["medio"], a.get("url", "")) for a in (_pool() or []) if a["t"] >= lim]
    for it in INTERNACIONAL:
        try: t = datetime.fromisoformat(it["hora_utc"])
        except Exception: continue
        if t >= lim: notas.append((t, it["titulo"], it["medio"], it.get("url", "")))
    golpe = [n for n in notas if _RX_CUBA.search(n[1]) and _RX_GOLPE.search(n[1]) and not re.search(r"\?|podr[ií]a|could|would|si (ee|estados)|plan(ea|s)|considera|amenaza con", n[1], re.I)]
    medios = {n[2] for n in golpe}
    guardado = ESTADO_REF.get("conflicto_cuba") or {}
    if len(medios) >= 4:
        guardado = {"desde": guardado.get("desde") or min(n[0] for n in golpe).isoformat(timespec="minutes"),
                    "ultimo": max(n[0] for n in golpe).isoformat(timespec="minutes"), "medios": len(medios)}
        ESTADO_REF["conflicto_cuba"] = guardado
    if not guardado.get("ultimo") or NOW - datetime.fromisoformat(guardado["ultimo"]) > timedelta(hours=72):
        return []
    lim24 = NOW - timedelta(hours=24)
    repres = [n for n in notas if n[0] >= lim24 and _RX_REPRESALIA.search(n[1]) and not _RX_NO_HECHO.search(n[1])]
    contra_pr = [n for n in notas if n[0] >= lim24 and _RX_PR_BLANCO.search(n[1]) and not _RX_NO_PR.search(n[1])]
    out = []
    # CRÍTICO solo con hechos (no análisis, advertencias ni protestas) confirmados por 3 medios distintos en 24 h
    if len({n[2] for n in repres}) >= 3 or len({n[2] for n in contra_pr}) >= 3:
        ej = sorted(contra_pr or repres, key=lambda n: n[0])[-1]
        out.append(senal("Conflicto EE. UU.–Cuba", "Militar", 4,
                         "Puerto Rico en riesgo: " + ("amenazas o ataques que nombran a Puerto Rico" if contra_pr else "Cuba o sus aliados responden militarmente") + " tras el ataque de EE. UU. a Cuba",
                         ej[1][:200], url=ej[3], clave="conflicto-cuba", alcance="pr", seccion="militar"))
    else:
        ej = sorted(golpe, key=lambda n: (not _RX_REACCION.search(n[1]) and bool(re.search(r"bombarde|ataca|atac[oó]|ataques? (a|contra|de)|misil|ofensiva militar|strikes? on|bombs?|bombing", n[1], re.I)) and not re.search(r"chef|experiencia|libr(ar|a)la|dictadura|lleg[oó]|respald|apoy", n[1], re.I), bool(re.search(r"[áéíóúñ]|\b(de|la|el|en)\b", n[1])), n[0]))[-1] if golpe else None
        # Decisión editorial de Alerta PR: Nivel 4 mientras dure el seguimiento prioritario, por la tensión en el Caribe
        n_ed = 4 if NOW < SEG_HASTA else 3
        out.append(senal("Conflicto EE. UU.–Cuba", "Militar", n_ed,
                         (f"Tensión en el Caribe por el ataque de EE. UU. a Cuba: {len(medios) or guardado.get('medios', 0)} medios confirman ataques en las últimas 72 h. "
                          "Puerto Rico tiene bases de EE. UU. activas (Roosevelt Roads). Nivel 4 por decisión editorial de Alerta PR; hasta ahora ningún medio reporta amenazas contra Puerto Rico")
                         if n_ed == 4 else
                         f"Conflicto militar EE. UU.–Cuba en curso: {len(medios) or guardado.get('medios', 0)} medios confirman ataques en las últimas 72 h. Puerto Rico tiene bases de EE. UU. activas (Roosevelt Roads)",
                         ej[1][:200] if ej else "", url=ej[3] if ej else "", clave="conflicto-cuba", alcance="pr", seccion="militar"))
    print(f"✓ Conflicto EE. UU.–Cuba: nivel {out[0]['nivel']} ({len(medios)} medios con ataques, {len(repres)} de represalia, {len(contra_pr)} nombran a PR)")
    return out

# ---------------- Año Nuevo 2027: las noticias más mencionadas de la madrugada ----------------
AN_INI = datetime(2027, 1, 1, 4, 0, tzinfo=timezone.utc)     # 12:00 a. m. en Puerto Rico
AN_FIN = AN_INI + timedelta(hours=6)                         # 6:00 a. m. (modo espera)

def f_ano_nuevo():
    if not (AN_INI - timedelta(hours=6) <= NOW < AN_FIN): return {}
    import geo_pr
    notas = [(a["t"], a["titulo"].rsplit(" - ", 1)[0].strip(), a["medio"], a.get("url", "")) for a in (_pool() or []) if a["t"] >= AN_INI]
    for n in NOTICIAS_PR + INTERNACIONAL:
        try: t = datetime.fromisoformat(n["hora_utc"])
        except Exception: continue
        if t >= AN_INI: notas.append((t, n["titulo"], n["medio"], n.get("url", "")))
    grupos = []
    for t, tit, medio, url in sorted(notas):
        tk = geo_pr._tokens(tit)
        if not tk: continue
        for g in grupos:
            if len(tk & g["tk"]) / max(1, len(tk | g["tk"])) >= 0.25:
                g["medios"].add(medio); g["tk"] |= tk; g["tits"].append((t, tit, medio, url)); break
        else:
            grupos.append({"tk": tk, "medios": {medio}, "tits": [(t, tit, medio, url)]})
    grupos.sort(key=lambda g: (-len(g["medios"]), g["tits"][0][0]))
    top = []
    for g in grupos[:8]:
        t0 = min(x[0] for x in g["tits"])
        mejor = sorted(g["tits"], key=lambda x: (not _es_espanol(x[1]), x[0]))[0]
        top.append({"t": mejor[1][:180], "u": mejor[3], "medio": mejor[2], "m": len(g["medios"]),
                    "medios": sorted(g["medios"])[:5], "h": t0.isoformat(timespec="minutes")})
    print(f"✓ Año Nuevo: {len(notas)} titulares desde la medianoche, {len(top)} historias")
    return {"inicio": AN_INI.isoformat(), "fin": AN_FIN.isoformat(), "top": top}

# ---------------- Petróleo ----------------
# Precio oficial diario del barril (EIA, dominio público, vía FRED de la Reserva Federal; llega con unos días de atraso)
# y el precio de hoy tal como lo publican los medios en sus titulares. Las razones salen de los titulares sobre petróleo.
_RX_PETRO = re.compile(r"petr[oó]leo|\bcrudo\b|\boil\b|\bbrent\b|\bwti\b|\bopep\b|\bopec\b|\bbarril|\bbarrel|gasolina|combustible", re.I)
_RX_PRECIO = re.compile(r"\b(brent|wti|texas)\b[^0-9]{0,60}?(\d{2,3}[.,]\d{1,2})\s*(d[oó]lares|dollars|usd|\$)?", re.I)
_RX_CAMBIO = re.compile(r"(sube|subi[oó]|gana|avanza|repunta|baja|baj[oó]|cae|cay[oó]|pierde|retrocede|rises?|gains?|falls?|drops?|slips?)\D{0,25}?(\d+[.,]\d+)\s*%", re.I)
_PETRO_LUGAR = [(r"ormuz|hormuz", "Ormuz"), (r"\bir[aá]n", "Irán"), (r"\bopep\b|\bopec\b", "OPEP"), (r"arabia saud|saudi", "Arabia Saudita"),
                (r"rusia|russia|ruso", "Rusia"), (r"venezuel", "Venezuela"), (r"\bcuba", "Cuba"), (r"israel|gaza|l[ií]bano", "Israel"),
                (r"ucrania|ukrain", "Ucrania"), (r"china", "China"), (r"irak|iraq", "Irak"), (r"libia|libya", "Libia"), (r"nigeria", "Nigeria"),
                (r"m[eé]xico|pemex", "México"), (r"inventario|reservas? de ee|eia|fed\b|reserva federal|estados unidos|ee\.? ?uu|\bu\.?s\.?\b", "EE. UU.")]

_RX_RAZON_PETRO = re.compile(r"precio|barril|barrel|\bopep\b|\bopec\b|\bbrent\b|\bwti\b|\bcrudo\b|cotiza|\bprices?\b|"
                             r"petr[oó]leo\W+(?:\w+\W+){0,3}?(?:sube|subi[oó]|baja|baj[oó]|cae|cay[oó]|se dispara|dispara|repunta|gana|pierde|escala|se desploma|impacto)|"
                             r"petr[oó]leo.{0,50}?\d{2,3} d[oó]lares|\$\s?\d{2,3}", re.I)

def _fred(serie, desde):
    txt = requests.get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={serie}&cosd={desde}",
                       headers={"User-Agent": "AlertaPR/1.0 (+https://www.alertapr.com)"}, timeout=15).text.splitlines()[1:]
    return [(l.split(",")[0], float(l.split(",")[1])) for l in txt if "," in l and l.split(",")[1] not in (".", "")]

def f_petroleo():
    c = ESTADO_REF.get("petroleo_fred") or {}
    if c.get("dia") != NOW.date().isoformat() or not c.get("brent"):
        ini = f"{NOW.year}-01-01" if NOW.month > 1 else f"{NOW.year - 1}-12-01"
        try:
            c = {"dia": NOW.date().isoformat(), "brent": _fred("DCOILBRENTEU", ini), "wti": _fred("DCOILWTICO", ini)}
            ESTADO_REF["petroleo_fred"] = c
        except Exception as e:
            print("  ! petróleo FRED", str(e)[:80])
            if not c.get("brent"): return {}
    lim = NOW - timedelta(hours=48)
    notas = [a for a in (_pool() or []) if a["t"] >= lim and _RX_PETRO.search(a["titulo"])]
    for it in INTERNACIONAL:
        try: ti = datetime.fromisoformat(it["hora_utc"])
        except Exception: continue
        if ti >= lim and _RX_PETRO.search(it["titulo"]): notas.append({"titulo": it["titulo"], "medio": it["medio"], "t": ti, "url": it.get("url", "")})
    hoy_lim = NOW - timedelta(hours=24)
    def es(t): return bool(re.search(r"[áéíóúñ]|\b(de|la|el|en|los|las|que|del|por)\b", t))
    hoy = {}
    for a in sorted([n for n in notas if n["t"] >= hoy_lim], key=lambda a: (not es(a["titulo"]), -a["t"].timestamp())):
        t = a["titulo"].rsplit(" - ", 1)[0]
        for m in re.finditer(r"\b(brent|wti|texas)\b", t, re.I):
            tipo = "brent" if m.group(1).lower() == "brent" else "wti"
            if tipo in hoy: continue
            ofi = c[tipo][-1][1] if c.get(tipo) else None
            v = None
            for n in re.finditer(r"(\d{2,3}[.,]\d{1,2})(?!\s*%)", t[m.end():m.end() + 90]):   # la primera cifra que parezca un precio
                x = float(n.group(1).replace(",", "."))
                if ofi and 0.6 * ofi <= x <= 1.4 * ofi: v = x; break
            if v is None: continue
            cm = _RX_CAMBIO.search(t[m.start():])
            pct = float(cm.group(2).replace(",", ".")) * (-1 if cm and re.match(r"(baj|cae|cay|pierde|retro|fall|drop|slip)", cm.group(1), re.I) else 1) if cm else None
            hoy[tipo] = {"precio": v, "cambio_pct": pct, "medio": a["medio"], "h": a["t"].isoformat(timespec="minutes")}
    def bloque(tipo):
        serie = c.get(tipo) or []
        if not serie: return None
        ult_f, ult = serie[-1]
        prev = serie[-2][1] if len(serie) > 1 else ult
        b = {"precio": ult, "cambio_pct": round((ult - prev) / prev * 100, 2), "fecha": ult_f, "oficial": True}
        if tipo in hoy:
            h = hoy[tipo]
            pct = h["cambio_pct"] if h["cambio_pct"] is not None else round((h["precio"] - ult) / ult * 100, 2)
            b = {"precio": h["precio"], "cambio_pct": pct, "fecha": h["h"], "oficial": False, "medio": h["medio"]}
        b["serie"] = [v for _, v in serie[-29:]] + ([b["precio"]] if not b["oficial"] else [])
        return b
    brent, wti = bloque("brent"), bloque("wti")
    # "en el año": contra el último precio del año anterior; si el precio mostrado todavía es del año anterior, no hay dato
    antes = [v for f, v in c.get("brent", []) if f < f"{NOW.year}-01-01"]
    ini_b = antes[-1] if antes else next((v for f, v in c.get("brent", []) if f.startswith(str(NOW.year))), None)
    if brent and brent.get("oficial") and not str(brent.get("fecha", "")).startswith(str(NOW.year)): ini_b = None
    razones, vistos = [], []
    for a in sorted(notas, key=lambda a: (not es(a["titulo"]), -a["t"].timestamp())):
        t = a["titulo"].rsplit(" - ", 1)[0]
        if not _RX_RAZON_PETRO.search(t): continue     # tiene que hablar del precio, el barril o la OPEP
        if not es(t): continue                          # solo titulares en español
        tk = set(re.findall(r"[a-záéíóúñ]{4,}", t.lower()))
        if any(len(tk & v) / max(1, min(len(tk), len(v))) >= 0.5 for v in vistos): continue
        lugar = next((n for rx, n in _PETRO_LUGAR if re.search(rx, t, re.I)), "Mercado")
        vistos.append(tk)
        razones.append({"pais": lugar, "t": t[:200], "medio": a["medio"], "u": a.get("url", ""), "h": a["t"].isoformat(timespec="minutes")})
        if len(razones) >= 8: break
    medios_hoy = sorted({x["medio"] for x in (brent, wti) if x and not x["oficial"]})
    out = {"brent": brent, "wti": wti, "razones": razones,
           "anual_pct": round((brent["precio"] - ini_b) / ini_b * 100) if brent and ini_b else None,
           "fuente_hoy": ("hoy, según " + " y ".join(medios_hoy)) if medios_hoy else (f"oficial del {brent['fecha']}" if brent else "")}
    print(f"✓ Petróleo: Brent {brent and brent['precio']} ({'medios' if brent and not brent['oficial'] else 'oficial'}), WTI {wti and wti['precio']}, {len(razones)} razones")
    return out

def seguimiento():
    import geo_pr
    if NOW >= SEG_HASTA:      # venció el seguimiento prioritario: el panel vuelve a funcionar como antes
        return {}
    out = {"temporales": _temporales(geo_pr)}
    out["hasta"] = SEG_HASTA.isoformat(timespec="minutes")
    # --- Cuba y Estados Unidos: noticias de todos los medios + aviones militares cerca de la isla ---
    lim = NOW - timedelta(hours=48)
    notas = [{"t": a["t"], "tit": a["titulo"].rsplit(" - ", 1)[0].strip(), "medio": a["medio"], "url": a["url"]} for a in (_pool() or []) if a["t"] >= lim]
    for it in INTERNACIONAL:
        try: t = datetime.fromisoformat(it["hora_utc"])
        except Exception: continue
        if t >= lim: notas.append({"t": t, "tit": it["titulo"], "medio": it["medio"], "url": it.get("url", "")})
    hs = []
    for n in sorted(notas, key=lambda n: n["t"]):
        if not _RX_CUBA.search(n["tit"]) or _V_NO.search(n["tit"]): continue
        g = 2 if (_V_GRAVE.search(n["tit"]) or _RX_CUBA_MOV.search(n["tit"])) and not _RX_REACCION.search(n["tit"]) else 1
        tk = geo_pr._tokens(n["tit"]); es = n["medio"] in _V_ES or n["medio"] in {"DW Español", "France 24", "RT en Español", "Al Jazeera"} and bool(re.search(r"[áéíóúñ¿]| de | la | el ", n["tit"]))
        for h in hs:
            if len(tk & h["tk"]) / max(1, len(tk | h["tk"])) >= 0.3:
                h["medios"].add(n["medio"]); h["tk"] |= tk; h["g"] = max(h["g"], g); h["ult"] = max(h["ult"], n["t"])
                if es and not h["es"]: h.update(tit=n["tit"], url=n["url"], es=True)
                break
        else:
            hs.append({"tit": n["tit"], "url": n["url"], "es": es, "t": n["t"], "ult": n["t"], "g": g, "medios": {n["medio"]}, "tk": tk})
    hs.sort(key=lambda h: h["ult"], reverse=True)
    dia = [h for h in hs if h["ult"] >= NOW - timedelta(hours=24)]
    aviones = []
    for a in ESTADO_REF.get("log_aviones", []):
        tr = [x for x in a.get("trazas") or [] if CUBA_CAJA[0] <= x["lat"] <= CUBA_CAJA[1] and CUBA_CAJA[2] <= x["lon"] <= CUBA_CAJA[3]]
        if not tr: continue
        try: vt = datetime.fromisoformat(tr[-1]["t"])
        except Exception: continue
        if NOW - vt <= timedelta(hours=6):
            aviones.append({"hex": a["hex"], "callsign": a.get("callsign") or a["hex"], "tipo": a.get("tipo") or "", "pais": a.get("pais") or "",
                            "lat": tr[-1]["lat"], "lon": tr[-1]["lon"], "visto_utc": tr[-1]["t"]})
    flota = [b for b in ESTADO_REF.get("log_buques", [])[:20] if _RX_CUBA.search(b.get("texto", "")) or re.search(r"Caribbean|Caribe|SOUTHCOM|Southern Command|Guantanamo", b.get("texto", ""), re.I)]
    mov = [h for h in dia if h["g"] == 2]
    out["cuba"] = {
        "titulo": "Cuba y EE. UU.", "act": NOW.isoformat(timespec="minutes"),
        "noticias_24h": len(dia), "medios_24h": len(set().union(*(h["medios"] for h in dia))) if dia else 0, "movimiento_24h": len(mov),
        "historias": [{"t": h["tit"][:180], "u": h["url"], "h": h["ult"].isoformat(timespec="minutes"), "desde": h["t"].isoformat(timespec="minutes"),
                       "m": len(h["medios"]), "medios": sorted(h["medios"])[:6], "g": h["g"], "id": hashlib.sha1(" ".join(sorted(h["tk"])).encode()).hexdigest()[:10]}
                      for h in hs[:12]],
        "aviones": aviones[:15], "flota": [{"t": b.get("texto", "")[:220], "u": b.get("url", ""), "fecha": b.get("fecha_utc", ""), "fuente": b.get("fuente", "")} for b in flota[:3]],
        "lat": 21.8, "lon": -79.5,
    }
    # --- Embalses: los principales, su tendencia y cuánto falta para la próxima categoría o el racionamiento ---
    hist = ESTADO_REF.setdefault("emb_hist", {})
    hoy = NOW.astimezone(timezone(timedelta(hours=-4))).date().isoformat()
    criticos = []
    for e in EMBALSES.get("lista", []):
        if e.get("nivel_m") is None: continue
        h = hist.setdefault(e["nombre"], {}); h[hoy] = e["nivel_m"]
        for k in sorted(h)[:-15]: h.pop(k)
        dias = sorted(h)
        tasa = None
        if len(dias) >= 3:
            d0 = dias[max(0, len(dias) - 8)]
            n = (date.fromisoformat(dias[-1]) - date.fromisoformat(d0)).days
            if n: tasa = round((h[dias[-1]] - h[d0]) / n, 3)    # metros por día (negativo = baja)
        if tasa is None and e.get("cambio_24h_m") is not None: tasa = e["cambio_24h_m"]
        meta = RACIONAMIENTO_AAA.get(e["nombre"])
        fila = {"nombre": e["nombre"], "municipio": e.get("municipio"), "nivel_m": e["nivel_m"], "categoria": e.get("categoria"),
                "categoria_txt": e.get("categoria_txt"), "cambio_24h_m": e.get("cambio_24h_m"), "tasa_m_dia": tasa,
                "siguiente": e.get("hasta_siguiente"), "racionamiento_m": meta, "principal": e.get("principal")}
        if meta: fila["falta_racionamiento_m"] = round(e["nivel_m"] - meta, 2)
        obj = meta if meta and e["nivel_m"] > meta else ((e.get("hasta_siguiente") or {}).get("metros") and e["nivel_m"] - e["hasta_siguiente"]["metros"])
        if tasa and tasa < 0 and obj: fila["dias_estimados"] = max(0, round((e["nivel_m"] - obj) / -tasa))
        if e.get("categoria") in ("ajustes", "control", "fuera") or meta or \
           (e.get("categoria") == "observacion" and (e.get("principal") or fila.get("dias_estimados", 999) <= 10)):
            criticos.append(fila)
    criticos.sort(key=lambda f: (-CATEG.index(f["categoria"]) if f["categoria"] in CATEG else 0, f.get("dias_estimados", 999)))
    noticias_agua = [{"t": n["titulo"].rsplit(" - ", 1)[0][:180], "u": n.get("url", ""), "medio": n.get("medio", ""), "h": n.get("hora_utc", "")}
                     for n in NOTICIAS_PR if re.search(r"embalse|racionamiento|interrupciones de (agua|servicio)|\bAAA\b|sequ[ií]a|La Plata|Carra[ií]zo", n.get("titulo", ""), re.I)][:6]
    out["embalses"] = {"titulo": "Embalses de PR", "act": NOW.isoformat(timespec="minutes"), "criticos": criticos[:6], "noticias": noticias_agua,
                       "grafica_aaa": EMBALSES.get("grafica_aaa"), "conteo": EMBALSES.get("conteo")}
    print(f"✓ Seguimiento: {len(out['temporales'])} temporal(es) · Cuba {len(dia)} historias en 24 h ({len(mov)} de movimiento), {len(aviones)} aviones militares cerca · embalses {len(criticos)} a vigilar")
    return out

def viaje_clima():
    """Pronóstico de 24 h para los lugares del modo viaje: temperatura y cielo (MET Norway, CC BY 4.0) y oleaje
    (NOAA WaveWatch III vía ERDDAP, de uso libre). Se renueva cada 3 horas; entre medio se usa el guardado."""
    c = ESTADO_REF.get("viaje_clima") or {}
    lugares = json.load(open(os.path.join(DOCS, "viaje-lugares.json")))
    vv = f"{len(lugares)}-{sum(len(x[0]) for x in lugares)}"
    if c.get("v") == vv and c.get("t"):
        edad = (NOW - datetime.fromisoformat(c["t"])).total_seconds()
        con_olas = any((p.split(",") + ["", "", "", ""])[3] for p in (c.get("w") or "").split("|"))
        if edad < 3 * 3600 and (con_olas or edad < 1800):   # si la vez pasada no llegó el oleaje, se reintenta a la media hora
            return c
    from concurrent.futures import ThreadPoolExecutor
    MET_H = {"User-Agent": "AlertaPR/1.0 (www.alertapr.com; issues@alertapr.com)"}
    limite = time.time() + 75          # el pronóstico nunca puede atrasar la corrida
    def cielo(sym):
        s = sym or ""
        if "thunder" in s: return 5
        if "snow" in s or "sleet" in s: return 6
        if "heavyrain" in s: return 4
        if "rain" in s: return 3
        if "fog" in s: return 7
        if s.startswith("cloudy"): return 2
        if s.startswith("partlycloudy"): return 1
        return 0 if s else ""
    def met(x):
        if time.time() > limite + 30: return None
        try:
            ts = requests.get("https://api.met.no/weatherapi/locationforecast/2.0/compact", params={"lat": round(x[1], 3), "lon": round(x[2], 3)},
                              headers=MET_H, timeout=10).json()["properties"]["timeseries"]
            lim = NOW + timedelta(hours=24)
            tt = [t["data"]["instant"]["details"]["air_temperature"] for t in ts if datetime.fromisoformat(t["time"].replace("Z", "+00:00")) <= lim]
            sym = ((ts[0]["data"].get("next_12_hours") or ts[0]["data"].get("next_6_hours") or {}).get("summary") or {}).get("symbol_code")
            return [round(max(tt) * 9 / 5 + 32), round(min(tt) * 9 / 5 + 32), cielo(sym)]
        except Exception:
            return None
    fallos, malos = [], set()
    def ola(x):
        if x[3] is None: return ""
        t0, t1 = NOW.strftime("%Y-%m-%dT%H:00:00Z"), (NOW + timedelta(hours=24)).strftime("%Y-%m-%dT%H:00:00Z")
        for dla, dlo in ((0, 0), (0.5, 0), (-0.5, 0)):
            if time.time() > limite or len(malos) >= 2: return None      # ERDDAP no responde: se usa el oleaje anterior
            la, lo = x[3] + dla, (x[4] + dlo) % 360
            txt = None
            for base in ("https://pae-paha.pacioos.hawaii.edu/erddap/griddap/ww3_global.csv",       # PacIOOS (origen del modelo)
                         "https://coastwatch.pfeg.noaa.gov/erddap/griddap/NWW3_Global_Best.csv"):  # copia de NOAA CoastWatch
                if base in malos: continue
                try:
                    r = requests.get(f"{base}?Thgt[({t0}):3:({t1})][(0.0)][({la})][({lo})]", headers=UA, timeout=8); r.raise_for_status()
                    txt = r.text.splitlines()[2:]; break
                except Exception:
                    fallos.append(base)
                    if fallos.count(base) >= 3: malos.add(base)
            if txt is None: return None
            v = [float(l.split(",")[-1]) for l in txt if l and l.split(",")[-1] not in ("NaN", "")]
            if v: return f"{max(1, round(min(v) * 3.281))}-{max(1, round(max(v) * 3.281))}"
        return ""
    with ThreadPoolExecutor(6) as ex:
        tiempos = list(ex.map(met, lugares))
        olas = list(ex.map(ola, lugares))
    viejas = [(p.split(",") + ["", "", "", ""])[3] for p in (c.get("w") or "").split("|")] if c.get("v") == vv else []
    olas = [o if o is not None else (viejas[i] if i < len(viejas) else "") for i, o in enumerate(olas)]
    partes = [",".join(map(str, t + [o])) if t else "" for t, o in zip(tiempos, olas)]
    buenos = sum(1 for t in tiempos if t)
    print(f"✓ Tiempo para viajeros: {buenos} de {len(lugares)} lugares, oleaje en {sum(1 for o in olas if o)}")
    if buenos < len(lugares) // 2 and c.get("w"):
        return c   # la fuente falló: mejor el pronóstico de hace unas horas que nada
    c = {"t": NOW.isoformat(timespec="minutes"), "v": vv, "w": "|".join(partes)}
    ESTADO_REF["viaje_clima"] = c
    return c

def viaje_mundo():
    import geo_pr
    lim = NOW - timedelta(hours=24)
    grupos = {}   # país -> lista de historias
    for a in (_pool() or []):
        if a["t"] < lim: continue
        tit = a["titulo"].rsplit(" - ", 1)[0].strip()
        if _V_NO.search(tit): continue
        g = 2 if _V_GRAVE.search(tit) else 1 if _V_PREOC.search(tit) else 0
        if not g: continue
        _, _, lugar, prec = geo_pr.ubicar(tit, preferir_pr=False)
        if prec not in ("pais", "estado") or lugar == "Puerto Rico": continue
        tk = geo_pr._tokens(tit)
        for h in grupos.setdefault(lugar, []):
            if len(tk & h["tk"]) / max(1, len(tk | h["tk"])) >= 0.3:
                h["medios"].add(a["medio"]); h["tk"] |= tk; h["g"] = max(h["g"], g)
                if a["t"] < h["t"]: h["t"] = a["t"]
                if a["medio"] in _V_ES and not h["es"]: h["tit"], h["es"] = tit, True
                break
        else:
            grupos[lugar].append({"tit": tit, "es": a["medio"] in _V_ES, "t": a["t"], "g": g, "medios": {a["medio"]}, "tk": tk})
    out = {}
    for lugar, hs in grupos.items():
        # lo más grave primero (lo que está en español sube un escalón: la mayoría no lee inglés), luego lo que más medios publican
        hs.sort(key=lambda h: (-(h["g"] + h["es"]), -h["es"], -h["g"], -len(h["medios"]), -h["t"].timestamp()))
        medios = set().union(*(h["medios"] for h in hs))
        out[lugar] = {"n": [[h["tit"][:120], h["t"].isoformat(timespec="minutes"), len(h["medios"]), h["g"]] for h in hs[:2]],
                      "c": [len(hs), len(medios)]}
    # Desastres naturales en curso (GDACS: ONU y Comisión Europea, dominio público): naranja o rojo, y ciclones en el Caribe
    try:
        r = ET.fromstring(get("https://www.gdacs.org/xml/rss.xml").content)
        ns = {"g": "http://www.gdacs.org"}
        for it in r.iter("item"):
            tipo = it.findtext("g:eventtype", "", ns); nivel = it.findtext("g:alertlevel", "", ns)
            if tipo == "DR" or it.findtext("g:iscurrent", "true", ns) != "true": continue
            t = parsedate_to_datetime(it.findtext("g:datemodified", "", ns) or it.findtext("pubDate", ""))
            if NOW - t > timedelta(days=3): continue
            caribe = tipo == "TC" and any(_V_ISO_GDACS.get(c.strip()) for c in (it.findtext("g:iso3", "", ns) or "").split(","))
            if nivel not in ("Orange", "Red") and not caribe: continue
            txt = {"TC": "Ciclón tropical", "EQ": "Terremoto", "TS": "Tsunami", "VO": "Volcán", "FL": "Inundaciones", "WF": "Incendio forestal"}.get(tipo, "Desastre")
            sev = it.findtext("g:severity", "", ns).split("(")[0].strip()
            nom = it.findtext("g:eventname", "", ns)
            frase = f"{txt}{' ' + nom if nom and tipo == 'TC' else ''}: alerta {'roja' if nivel == 'Red' else 'naranja' if nivel == 'Orange' else 'verde'} de GDACS{(' · ' + sev) if sev and tipo != 'TC' else ''}"
            for c in (it.findtext("g:iso3", "", ns) or "").split(","):
                p = _V_ISO_GDACS.get(c.strip())
                if p: out.setdefault(p, {}).setdefault("d", []).append([frase[:120], t.isoformat(timespec="minutes")])
    except Exception as e:
        print("  ! viaje gdacs", str(e)[:80])
    # Alertas de viaje del Departamento de Estado de EE. UU. (dominio público): nivel 1 a 4
    try:
        r = ET.fromstring(get("https://travel.state.gov/_res/rss/TAsTWs.xml").content)
        for it in r.iter("item"):
            m = re.match(r"(.+?)\s+-\s+Level\s+(\d)", it.findtext("title", ""))
            if not m: continue
            _, _, p, prec = geo_pr.ubicar(m.group(1), preferir_pr=False)
            if prec != "pais": continue
            try: f = datetime.strptime(it.findtext("pubDate", "").strip()[:16], "%a, %d %b %Y").date().isoformat()
            except Exception: f = ""
            out.setdefault(p, {})["a"] = [int(m.group(2)), f]
    except Exception as e:
        print("  ! viaje estado", str(e)[:80])
    print(f"✓ Modo viaje: {sum(1 for v in out.values() if v.get('n') or v.get('d'))} países con algo que avisar")
    return {"t": NOW.isoformat(timespec="minutes"), "p": out, "clima": _seguro(viaje_clima, {})}

def _seguro(fn, defecto):
    try:
        return fn()
    except Exception as e:
        print("aviso:", e); return defecto
_RX_TSU = re.compile(r"tsunami|maremoto", re.I)
_RX_TSU_PR = re.compile(r"puerto rico|virgin islands|islas v[ií]rgenes|caribbean|caribe|vieques|culebra", re.I)
def estado_tsunami(senales):
    """Estado del riesgo de tsunami para PR y el Caribe, combinando los boletines oficiales
    (NTWC para PR/Islas Vírgenes, PTWC para el Caribe, NWS San Juan) con las noticias de PR."""
    ns = {"a": "http://www.w3.org/2005/Atom", "geo": "http://www.w3.org/2003/01/geo/wgs84_pos#"}
    bol = []
    for centro, feed in (("NTWC", "PAAQAtom"), ("PTWC", "PHEBAtom")):
        try:
            x = ET.fromstring(get(f"https://www.tsunami.gov/events/xml/{feed}.xml").content)
        except Exception:
            continue
        for e in x.findall("a:entry", ns):
            t = (e.findtext("a:title", "", ns) or "").strip(); sm = e.find("a:summary", ns)
            s = " ".join(sm.itertext()) if sm is not None else ""
            upd = e.findtext("a:updated", "", ns)
            try:
                h = datetime.fromisoformat(upd.replace("Z", "+00:00"))
            except ValueError:
                continue
            if (NOW - h).total_seconds() > 48 * 3600: continue
            txt = re.sub("<[^>]+>", " ", s); todo = t + " " + txt
            cat = re.search(r"Category:\s*([A-Za-z]+)", txt)
            cat = cat.group(1).strip() if cat else ""
            cl = cat.lower()
            n = 4 if ("warning" in cl or "threat" in cl) else 3 if "advisory" in cl else 2 if "watch" in cl else 0
            if "cancel" in cl or "final" in todo.lower() and n == 0: n = 0
            afecta = bool(_RX_TSU_PR.search(todo))
            try:
                la, lo = float(e.findtext("geo:lat", "", ns)), float(e.findtext("geo:long", "", ns))
            except ValueError:
                la = lo = None
            mg = re.search(r"Magnitude:\s*([\d.]+)", txt)
            link = next((l.get("href") for l in e.findall("a:link", ns) if l.get("href", "").startswith("http") and l.get("type") != "application/atom+xml"), "https://www.tsunami.gov/")
            bol.append({"centro": centro, "titulo": t[:140], "categoria": cat or "Información", "nivel": n if afecta or centro == "NTWC" and n else 0,
                        "afecta_pr": afecta, "hora_utc": h.isoformat(timespec="minutes"), "lat": la, "lon": lo,
                        "mag": float(mg.group(1)) if mg else None, "url": link.strip()})
    # NWS San Juan (alertas oficiales de PR/USVI con la palabra tsunami)
    for sg in senales:
        if sg.get("fuente", "").startswith("NWS") and _RX_TSU.search(sg.get("titulo", "")):
            bol.append({"centro": "NWS San Juan", "titulo": sg["titulo"], "categoria": "Warning" if "Warning" in sg["titulo"] else "Aviso",
                        "nivel": sg["nivel"], "afecta_pr": True, "hora_utc": sg["hora_utc"], "lat": None, "lon": None, "mag": None, "url": sg["url"]})
    bol.sort(key=lambda b: b["hora_utc"], reverse=True)
    # noticias de las últimas 24 h que hablan de tsunami
    lim = (NOW - timedelta(hours=24)).isoformat()
    vistas, notas = set(), []
    for a in NOTICIAS_PR:
        hh = a["t"].isoformat(timespec="minutes")
        if hh >= lim and _RX_TSU.search(a["titulo"]) and a["url"] not in vistas:
            vistas.add(a["url"]); notas.append({"titulo": a["titulo"].rsplit(" - ", 1)[0][:200], "medio": a["medio"], "url": a["url"], "hora_utc": hh})
    for a in TITULARES:
        if a["hora_utc"] >= lim and _RX_TSU.search(a["titulo"]) and a["url"] not in vistas:
            vistas.add(a["url"]); notas.append({"titulo": a["titulo"][:200], "medio": a.get("medio", ""), "url": a["url"], "hora_utc": a["hora_utc"]})
    notas.sort(key=lambda n: n["hora_utc"], reverse=True)
    nivel = max([b["nivel"] for b in bol if b["afecta_pr"] or b["centro"] != "PTWC"] or [0])
    return {"nivel": nivel, "revisado_utc": NOW.isoformat(timespec="minutes"), "boletines": bol[:8], "noticias": notas[:8]}

def escribir_salidas(nivel, resumen, senales, estado_fuentes, historial):
    os.makedirs(DOCS, exist_ok=True)
    url = CFG.get("url_panel", "")
    status = {
        "sistema": CFG["nombre_sistema"], "actualizado_utc": NOW.isoformat(timespec="seconds"),
        "nivel": nivel, "nivel_txt": NIVELES[nivel], "emoji": EMOJI[nivel],
        "resumen": resumen, "mensaje_corto": f"{EMOJI[nivel]} {NIVELES[nivel]}: {resumen}"[:300],
        "senales": senales, "fuentes": estado_fuentes, "panel": url,
        "tsunami": _seguro(lambda: estado_tsunami(senales), {"nivel": 0, "boletines": [], "noticias": []}),
        "motor": os.getenv("MOTOR", "github"),
        "titulares": sorted(TITULARES, key=lambda t: t["hora_utc"], reverse=True)[:40],
        "noticias_pr": [{"hora_utc": a["t"].isoformat(timespec="minutes"), "titulo": a["titulo"].rsplit(" - ", 1)[0][:200],
                         "url": a["url"], "medio": a["medio"], "autor": a.get("autor", ""), "areas": a.get("areas", [])} for a in NOTICIAS_PR[:40]],
        "noticieros_pr": _NPR["fuentes"],
        "geo": _geo_seguro(senales) + _seguro(geo_internacional, []),
        "internacional": sorted([x for x in INTERNACIONAL if x["confirmada"]] + [x for x in INTERNACIONAL if not x["confirmada"]][:max(0, 40 - sum(x["confirmada"] for x in INTERNACIONAL))], key=lambda x: x["hora_utc"], reverse=True), "tambien_en": TAMBIEN_EN, "petroleo": _seguro(f_petroleo, {}), "seguimiento": _seguro(seguimiento, {}), "ano_nuevo": _seguro(f_ano_nuevo, {}), "viaje": _seguro(viaje_mundo, {}), "internacionales_fuentes": _INTL_FUENTES,
        "aviones_militares": AVIONES[:60],
        "medidores": MEDIDORES,
        "grupos": agrupar_medidores(),
        "riesgos": RIESGOS,
        "embalses": EMBALSES,
        "vuelos_patron": VUELOS_PATRON,
        "clima": CLIMA,
        "temblores": SISMOS_PR,
        "log_aviones": ESTADO_REF.get("log_aviones", [])[:20],
        "log_buques": ESTADO_REF.get("log_buques", [])[:20],
        "puertos": PUERTOS_EST,
        "tfrs": TFRS[:60], "espacio_aereo": ESPACIO_AEREO,
        "interrupciones": sorted(sorted(INTERRUPCIONES, key=lambda x: x["desde_utc"], reverse=True),
                                 key=lambda x: x["prox"])[:90],
        "netblocks": NETBLOCKS[:15],
        "energia": ENERGIA,
        "defcon": DEFCON_EST,
        "riesgo_familiar": evaluar_riesgo_familiar(senales),
        "mapa": {
            "aviones": list({x["hex"]: x for x in reversed(ESTADO_REF.get("log_aviones", [])) if x.get("trazas")}.values())[::-1][:60],
            "buques": list(ESTADO_REF.get("log_buques_ais", {}).values())[:60],
            "satelites": SATELITES,
            "tfr": TFR_MAPA,
            "aeropuertos": aeropuertos_mapa(),
            "puertos": [dict(p, lat=PUERTOS_COORD[p["clave"]][0], lon=PUERTOS_COORD[p["clave"]][1])
                        for p in PUERTOS_EST if p["clave"] in PUERTOS_COORD],
        },
    }
    pulso = {"actualizado_utc": status["actualizado_utc"], "nivel": nivel, "motor": status["motor"],
             "fuentes_con_falla": sorted(k for k, v in estado_fuentes.items() if not v["ok"])}
    json.dump(pulso, open(os.path.join(DOCS, "pulso.json"), "w"), indent=1)

    if CLAVE:
        # ---- MODO CIFRADO: lo público no revela nada personal ----
        status["historial"] = historial[:40]
        status["consulta_manual"] = CFG.get("consulta_manual", [])
        status["diseno"] = fecha_diseno(open(os.path.join(BASE, "panel_cifrado.html"), encoding="utf-8").read())
        json.dump(status, open(os.path.join(DOCS, "estado.json"), "w"), ensure_ascii=False)   # público: solo datos públicos
        # versión ligera para el panel: sin los trazados que solo dibuja el mapa (la mitad del peso)
        try:
            lig = dict(status); lig.pop("geo", None)
            m = dict(lig.get("mapa") or {})
            m["tfr"] = [{k: v for k, v in t.items() if k not in ("areas", "texto")} for t in m.get("tfr") or []]
            m["satelites"] = [{k: v for k, v in x.items() if k not in ("traza", "pasos")} for x in m.get("satelites") or []]
            lig["mapa"] = m
            json.dump(lig, open(os.path.join(DOCS, "estado-panel.json"), "w"), ensure_ascii=False, separators=(",", ":"))
        except Exception as e: print("  ! estado-panel", e)
        try: archivar_dia(status)
        except Exception as e: print("  ! archivo diario", e)
        if os.path.exists(os.path.join(DOCS, "estado.enc")): os.remove(os.path.join(DOCS, "estado.enc"))
        for viejo in ("status.json", "alerta.txt"):
            if os.path.exists(os.path.join(DOCS, viejo)):
                os.remove(os.path.join(DOCS, viejo))
        items = "".join(
            f"""<item><title>{EMOJI[h['nivel']]} Nueva alerta (nivel {h['nivel']}) — abre el panel</title>
<link>{html.escape(url)}</link><guid isPermaLink="false">{h['id']}-{h['hora_utc']}</guid>
<pubDate>{format_datetime(datetime.fromisoformat(h['hora_utc']))}</pubDate>
<description>Contenido cifrado. Ábrelo en el panel familiar con la clave.</description></item>"""
            for h in historial[:40])
        rss = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>{CFG['nombre_sistema']} — {EMOJI[nivel]} nivel {nivel}</title>
<link>{url}</link><description>Contenido cifrado</description>
<lastBuildDate>{format_datetime(NOW)}</lastBuildDate><ttl>15</ttl>
{items}
</channel></rss>"""
        open(os.path.join(DOCS, "feed.xml"), "w", encoding="utf-8").write(rss)
        tpl = open(os.path.join(BASE, "panel_cifrado.html"), encoding="utf-8").read()
        diseno = json.dumps(fecha_diseno(tpl))
        for archivo, vista in (("index.html", "panel"), ("mapa.html", "mapa"), ("clima.html", "clima")):
            open(os.path.join(DOCS, archivo), "w", encoding="utf-8").write(
                tpl.replace("{{META}}", meta_vista(vista)).replace("{{H1}}", META_VISTA[vista][2])
                   .replace("{{NOMBRE}}", html.escape(CFG["nombre_sistema"])).replace("{{VISTA}}", vista).replace("{{REDIR}}", "" if vista == "panel" else REDIR_INICIO)
                .replace("{{DISENO}}", diseno).replace("{{PRE}}", pre_html(status) if vista == "panel" else ""))
        # el resumen en texto también va aparte: el servidor del sitio lo pone al día en la portada en cada visita
        open(os.path.join(DOCS, "pre.html"), "w", encoding="utf-8").write(pre_html(status))
        try: indexnow()
        except Exception as e: print("  ! IndexNow", str(e)[:80])
        return

    json.dump(status, open(os.path.join(DOCS, "status.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    open(os.path.join(DOCS, "alerta.txt"), "w", encoding="utf-8").write(
        f"{EMOJI[nivel]} {NIVELES[nivel]} | {NOW:%Y-%m-%d %H:%M} UTC\n{resumen}\n")

    # RSS: un item por alerta de historial (últimas 40)
    items = []
    for h in historial[:40]:
        items.append(f"""<item><title>{html.escape(h['titulo'])}</title>
<link>{html.escape(h.get('url') or url)}</link><guid isPermaLink="false">{h['id']}-{h['hora_utc']}</guid>
<pubDate>{format_datetime(datetime.fromisoformat(h['hora_utc']))}</pubDate>
<category>{h['nivel_txt']}</category><description>{html.escape(h['nivel_txt'] + ' · ' + h['fuente'] + ' · ' + (h.get('detalle') or ''))}</description></item>""")
    rss = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>{CFG['nombre_sistema']} — {EMOJI[nivel]} {NIVELES[nivel]}</title>
<link>{url}</link><description>{html.escape(resumen)}</description>
<lastBuildDate>{format_datetime(NOW)}</lastBuildDate><ttl>15</ttl>
{''.join(items)}
</channel></rss>"""
    open(os.path.join(DOCS, "feed.xml"), "w", encoding="utf-8").write(rss)
    open(os.path.join(DOCS, "index.html"), "w", encoding="utf-8").write(
        panel_html(nivel, resumen, senales, estado_fuentes, historial))


def panel_html(nivel, resumen, senales, fuentes, historial):
    colores = ["#1f9d55", "#2b6cb0", "#c99a06", "#dd6b20", "#c53030"]
    filas = "".join(
        f"<tr><td><span class='pill' style='background:{colores[s['nivel']]}'>{s['nivel_txt']}</span></td>"
        f"<td>{html.escape(s['categoria'])}</td><td><a href='{html.escape(s['url'] or '#')}' target='_blank'>"
        f"{html.escape(s['titulo'])}</a><div class='det'>{html.escape(s['detalle'] or '')}</div></td>"
        f"<td>{html.escape(s['fuente'])}</td></tr>" for s in senales) or \
        "<tr><td colspan=4 class='det'>Sin señales activas.</td></tr>"
    fu = "".join(f"<li>{'✅' if v['ok'] else '⚠️'} {html.escape(k)} <span class='det'>{html.escape(v.get('nota',''))}</span></li>"
                 for k, v in fuentes.items())
    man = "".join(f"<li><a href='{html.escape(m['url'])}' target='_blank' rel='noopener'>{html.escape(m['nombre'])}</a></li>"
                  for m in CFG.get("consulta_manual", []))
    hist = "".join(f"<li>{h['hora_utc'][:16].replace('T',' ')} · {EMOJI[h['nivel']]} {html.escape(h['titulo'])}</li>"
                   for h in historial[:25]) or "<li class='det'>Sin alertas registradas.</li>"
    return f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="refresh" content="300">
<meta name="robots" content="noindex,nofollow"><title>{CFG['nombre_sistema']} · {NIVELES[nivel]}</title>
<style>
:root{{color-scheme:light dark;--bg:#0f1115;--fg:#e8e8ea;--mut:#9aa0a6;--card:#181b22;--line:#2a2f3a}}
@media (prefers-color-scheme:light){{:root{{--bg:#f6f7f9;--fg:#15171c;--mut:#5f6368;--card:#fff;--line:#e3e5e8}}}}
body{{margin:0;font:15px/1.45 -apple-system,system-ui,sans-serif;background:var(--bg);color:var(--fg)}}
main{{max-width:980px;margin:auto;padding:20px}} a{{color:inherit}}
.hero{{border-radius:14px;padding:20px 22px;color:#fff;background:{colores[nivel]}}}
.hero h1{{margin:0;font-size:28px}} .hero p{{margin:6px 0 0}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;margin-top:16px}}
h2{{font-size:16px;margin:0 0 10px}} table{{width:100%;border-collapse:collapse}}
td{{border-top:1px solid var(--line);padding:8px 6px;vertical-align:top}}
.pill{{color:#fff;border-radius:99px;padding:2px 8px;font-size:12px;white-space:nowrap}}
.det{{color:var(--mut);font-size:13px}} ul{{margin:0;padding-left:18px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:16px}}
</style></head><body><main>
<div class="hero"><h1>{EMOJI[nivel]} {NIVELES[nivel]}</h1><p>{html.escape(resumen)}</p>
<p style="opacity:.85;font-size:13px">Actualizado {NOW:%Y-%m-%d %H:%M} UTC · se refresca cada 5 min</p></div>
<div class="card"><h2>Señales activas</h2><table>{filas}</table></div>
<div class="grid">
<div class="card"><h2>Historial de alertas</h2><ul>{hist}</ul></div>
<div class="card"><h2>Estado de las fuentes</h2><ul>{fu}</ul></div>
<div class="card"><h2>Consulta manual (OSINT)</h2><ul>{man}</ul></div>
</div>
<p class="det">Datos abiertos: NOAA SWPC, USGS, GDACS, IODA, Apple System Status, Statuspage, Google News, GPSJam.
Fuentes: <a href="status.json">status.json</a> · <a href="feed.xml">RSS</a></p>
</main></body></html>"""


# ------------------------------------------------------------------ notificaciones
def notificar(titulo, cuerpo, nivel, dry=False):
    url = CFG.get("url_panel", "")
    if CLAVE:
        for z in CFG.get("zonas_familia", []):
            cuerpo = cuerpo.replace(z["nombre"], "zona familiar")
    if dry:
        print(f"[DRY] {titulo}\n{cuerpo}")
        return
    topic = os.getenv("NTFY_TOPIC")
    if topic:
        server = os.getenv("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
        atajo = os.getenv("SHORTCUT_NAME") or "Alerta Familiar"
        msg = {"topic": topic, "title": titulo, "message": cuerpo,
               "priority": 5 if nivel >= 4 else 4 if nivel == 3 else 3,
               "tags": ["rotating_light"] if nivel >= 3 else ["warning"], "click": url,
               "actions": [
                   {"action": "view", "label": "Enviar mi ubicación",
                    # el riesgo viaja dentro del enlace: el Atajo no necesita internet para leerlo
                    "url": f"shortcuts://run-shortcut?name={requests.utils.quote(atajo)}"
                           f"&input=text&text={requests.utils.quote((titulo + ' | ' + cuerpo)[:400])}"},
                   {"action": "view", "label": "Confirmo / estoy bien",
                    "url": "shortcuts://run-shortcut?name=" + requests.utils.quote(os.getenv("SHORTCUT_CONFIRMO") or "Confirmo")},
                   {"action": "view", "label": "Ver panel", "url": url}]}
        h = {"Authorization": f"Bearer {os.getenv('NTFY_TOKEN')}"} if os.getenv("NTFY_TOKEN") else {}
        try:
            requests.post(server, json=msg, headers=h, timeout=TIMEOUT).raise_for_status()
            print("  ✓ ntfy enviado")
        except Exception as e:
            print("  ! ntfy:", e)
    # Telegram (opcional)
    bt, chats = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_IDS")
    if bt and chats:
        for c in chats.split(","):
            try:
                requests.post(f"https://api.telegram.org/bot{bt}/sendMessage", timeout=TIMEOUT,
                              data={"chat_id": c.strip(), "text": f"{titulo}\n{cuerpo}\n{url}"}).raise_for_status()
                print("  ✓ Telegram enviado")
            except Exception as e:
                print("  ! Telegram:", e)


# ------------------------------------------------------------------ multi-motor
def primario_vivo():
    """En motores de RESPALDO: devuelve True si algún motor primario publicó
    status.json hace menos de MAX_SILENCIO_MIN minutos (entonces no notificamos,
    para no duplicar alertas). Si todos callan, este motor toma el control."""
    if os.getenv("ROL", "primario").lower() != "respaldo":
        return False
    limite = int(os.getenv("MAX_SILENCIO_MIN", "45"))
    for u in [x.strip() for x in os.getenv("PRIMARIOS", "").split(",") if x.strip()]:
        try:
            d = get(u).json()
            t = datetime.fromisoformat(d["actualizado_utc"])
            edad = (NOW - t).total_seconds() / 60
            print(f"  primario {u}: hace {edad:.0f} min")
            if edad <= limite:
                return True
        except Exception as e:
            print(f"  primario {u}: sin respuesta ({e})")
    print("  ⚠️ Ningún primario responde: este motor de respaldo enviará alertas.")
    return False


# ------------------------------------------------------------------ main
def main():
    dry = "--dry-run" in sys.argv
    if "--test-alert" in sys.argv:
        notificar("🧪 PRUEBA — Alerta PR",
                  "Esto es una prueba. Si la recibiste, el canal funciona. Toca 'Enviar mi ubicación' para probar el Atajo.",
                  3, dry)
        return
    estado = json.load(open(STATE_FILE)) if os.path.exists(STATE_FILE) else {"enviadas": {}, "historial": [], "ultimo_nivel": 0}
    estado.pop("tle_cache", None)
    try: estado["tle_cache"] = json.load(open(TLE_FILE))
    except Exception: pass
    ESTADO_REF.update(estado)
    senales, fuentes = [], {}
    for nombre, fn in FUENTES:
        try:
            r = fn(); senales += r
            fuentes[nombre] = {"ok": True, "nota": f"{len(r)} señal(es)"}
            print(f"✓ {nombre}: {len(r)}")
        except Exception as e:
            fuentes[nombre] = {"ok": False, "nota": str(e)[:120]}
            print(f"✗ {nombre}: {e}")

    calcular_riesgos()
    _seguro(f_internacional, None)   # medios internacionales de referencia (no cuentan para los medidores)
    _cc = _seguro(conflicto_cuba, []) or []
    senales += _cc
    for m in MEDIDORES:   # el medidor militar del Caribe refleja el conflicto activo con Cuba
        if m["clave"] == "caribe" and _cc and _cc[0]["nivel"] > m["nivel"]:
            n = _cc[0]["nivel"]; m["nivel"] = n
            m["indice"] = max(m["indice"], [0, 20, 40, 60, 80][n])
            m["motivo"] = "Conflicto EE. UU.–Cuba en curso: " + _cc[0]["titulo"].split(": ", 1)[-1].split(". ")[0]
    # tecnología y satélites no suben el nivel grande, pero sí su propio medidor
    _propio = {"Interrupción servicios": "nube", "Canal familiar": "nube", "Satélites": "espacio", "GPS/GNSS": "espacio", "Clima espacial": "espacio"}
    for sx in senales:
        cl = _propio.get(sx["categoria"])
        for m in MEDIDORES:
            if cl and m["clave"] == cl and sx["nivel"] > m["nivel"]:
                m["nivel"] = sx["nivel"]; m["indice"] = max(m["indice"], [0, 20, 40, 60, 80][min(4, sx["nivel"])])
                m["motivo"] = re.sub(r"^\W+\s*", "", sx["titulo"])[:160]
    nivel, resumen, senales = evaluar(senales)
    # Si muchas fuentes fallan a la vez, eso también es una señal
    caidas = sum(1 for v in fuentes.values() if not v["ok"])
    if caidas >= max(4, len(FUENTES) // 2):
        s = senal("Centinela", "Sistema", 2, f"{caidas} fuentes de datos sin respuesta",
                  "Puede ser un problema de red amplio o del propio servidor.", clave=f"self-{NOW:%Y%m%d%H}")
        s["afecta_pr"] = False; senales.insert(0, s)   # problema del sistema: se informa, pero no sube el nivel

    umbral = CFG.get("nivel_minimo_alerta", 3)
    nuevas = [s for s in senales if s["nivel"] >= 2 and s["id"] not in estado["enviadas"]]
    for s in nuevas:
        estado["enviadas"][s["id"]] = s["hora_utc"]
        estado["historial"].insert(0, s)
    # historial sin repeticiones: el mismo aviso (misma fuente y tipo) aparece una sola vez cada 12 h, con su nivel más alto
    lim12, vistos, limpio = timedelta(hours=12), {}, []
    for h in estado["historial"]:
        k = (h.get("fuente"), h.get("categoria"))
        try: t = datetime.fromisoformat(h["hora_utc"])
        except Exception: limpio.append(h); continue
        if k in vistos and vistos[k][0] - t < lim12:
            j = vistos[k][1]
            if h.get("nivel", 0) > limpio[j].get("nivel", 0): limpio[j] = {**limpio[j], "nivel": h["nivel"], "nivel_txt": h.get("nivel_txt")}
            continue
        vistos[k] = (t, len(limpio)); limpio.append(h)
    estado["historial"] = limpio[:200]
    # limpiar ids viejos (7 días)
    lim = (NOW - timedelta(days=7)).isoformat()
    estado["enviadas"] = {k: v for k, v in estado["enviadas"].items() if v >= lim}

    criticas = [s for s in nuevas if s["nivel"] >= umbral]
    subio = nivel >= umbral and nivel > estado.get("ultimo_nivel", 0)
    silenciar = primario_vivo()
    if silenciar and (criticas or subio):
        print("  (respaldo) primario activo: no se envían alertas desde este motor")
    if silenciar:
        pass
    elif criticas or subio:
        cuerpo = "\n".join(f"• {s['titulo']}" for s in (criticas or senales[:4]))
        notificar(f"{EMOJI[nivel]} RIESGO {NIVELES[nivel]} — comunicaciones", cuerpo +
                  "\n\nActiva el protocolo familiar.", nivel, dry)
    elif nivel < umbral <= estado.get("ultimo_nivel", 0):
        notificar("🟢 Riesgo bajó", f"Nivel actual: {NIVELES[nivel]}. {resumen}", 2, dry)
    estado["ultimo_nivel"] = nivel
    estado["mil_caribe"] = ESTADO_REF.get("mil_caribe", [])
    estado["medidores_base"] = ESTADO_REF.get("medidores_base", {})
    estado["log_aviones"] = ESTADO_REF.get("log_aviones", [])
    estado["log_buques"] = ESTADO_REF.get("log_buques", [])
    estado["tfr_vistos"] = ESTADO_REF.get("tfr_vistos", {})
    estado["tfr_base"] = ESTADO_REF.get("tfr_base", [])
    estado["tfr_geo"] = ESTADO_REF.get("tfr_geo", {})
    estado["tle_cache"] = ESTADO_REF.get("tle_cache", {})
    estado["log_buques_ais"] = ESTADO_REF.get("log_buques_ais", {})
    estado["defcon_cache"] = ESTADO_REF.get("defcon_cache", {})
    estado["med_ver"] = ESTADO_REF.get("med_ver")
    estado["sat_pasos"] = ESTADO_REF.get("sat_pasos", {})

    escribir_salidas(nivel, resumen, senales, fuentes, estado["historial"])
    estado["diseno"] = ESTADO_REF.get("diseno", {})
    if ESTADO_REF.get("embalses_ult"): estado["embalses_ult"] = ESTADO_REF["embalses_ult"]
    tle = estado.pop("tle_cache", None) or ESTADO_REF.get("tle_cache")
    if tle:
        os.makedirs(os.path.dirname(TLE_FILE), exist_ok=True)
        json.dump(tle, open(TLE_FILE, "w"))
    json.dump(estado, open(STATE_FILE, "w"), ensure_ascii=False, indent=1)
    print(f"\nNIVEL: {EMOJI[nivel]} {NIVELES[nivel]} — {resumen}")


if __name__ == "__main__":
    main()
