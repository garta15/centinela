#!/usr/bin/env python3
"""Alerta PR — resumen semanal por correo (viernes 5:16 pm de Puerto Rico).

Toma los últimos 7 días de docs/archivo/ y el estado en vivo de https://www.alertapr.com/estado.json,
elige lo más impactante y lo envía con Resend desde resumen@alertapr.com.

  python3 resumen_semanal.py --vista salida.html   # solo genera el HTML (no envía)
  python3 resumen_semanal.py --enviar              # envía a RESUMEN_PARA (secreto, correos separados por coma)

Variables: RESEND_API_KEY, RESUMEN_PARA, CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID (para el enlace de baja de un clic).
Nada de esto se guarda en el repositorio.
"""
import argparse, glob, hashlib, html, json, os, re, secrets, sys
from urllib.parse import quote
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

TZ = ZoneInfo("America/Puerto_Rico")
SITIO = "https://www.alertapr.com"
REMITE = "Alerta PR <resumen@alertapr.com>"
RESPONDER = "issues@alertapr.com"
AQUI = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- qué cuenta como impactante
FUERA = re.compile(r"^(opini[oó]n|columna|editorial|carta)\b|hor[oó]scopo|receta|farándula|far[aá]ndula|\bvideo:|fotos?:|"
                   r"cartelera|concierto|premios|reality|telenovela|influencer|famos[oa]s?\b", re.I)
GRAVE = re.compile(r"hurac|tormenta tropical|terremoto|sismo|tsunami|terroris|atentado|ataque|bomba|explosi|amenaza|evacua|tirador|"
                   r"tiroteo|asesinat|masacre|apag[oó]n|relevos? de carga|sin (luz|agua|servicio)|emergencia|inundaci|colaps|"
                   r"incendio|derrumbe|naufrag|militar|guerra|misil|cocaína|narc|arrest|fraude|corrupci|acus|investig|"
                   r"cierre|cancel|vuelos|aeropuerto|precio|alza|aumento|tarifa|despid|huelga|paro|escasez|salud|brote|dengue", re.I)
PALABRAS_VACIAS = set("de la el los las un una en y a por para con del al que se su sus es lo como más tras sobre ante "
                      "puerto rico pr hoy ayer esta este".split())


def _tok(t):
    return {w for w in re.findall(r"[a-záéíóúñü0-9]{3,}", t.lower()) if w not in PALABRAS_VACIAS}


def _parecidas(a, b):
    i = len(a & b)
    return i >= 3 and i / max(1, min(len(a), len(b))) >= 0.45


NOMBRES_COMUNES = {"Puerto", "Rico", "San", "Juan", "Gobierno", "Policía", "Senado", "Cámara", "Estados", "Unidos", "Negociado"}
def _nombres(t):
    """Nombres propios del titular (palabras con mayúscula que no abren la oración)."""
    pal = re.findall(r"[A-ZÁÉÍÓÚÑ][a-záéíóúñü]{2,}", t)[1:]
    return {w for w in pal if w not in NOMBRES_COMUNES}


def _hora(iso):
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(TZ)
    except Exception:
        return None


def cargar_semana(hoy):
    """Noticias de los últimos 7 días de PR (sin contar hoy después de la hora de envío)."""
    desde = (hoy - timedelta(days=6)).date()
    notas = []
    for f in sorted(glob.glob(os.path.join(AQUI, "docs", "archivo", "*.json"))):
        try:
            d = json.load(open(f))
        except Exception:
            continue
        try:
            fecha = datetime.fromisoformat(d["fecha"]).date()
        except Exception:
            continue
        if not (desde <= fecha <= hoy.date()):
            continue
        for n in d.get("noticias", []):
            if n.get("tipo") != "pr" or not n.get("titulo") or FUERA.search(n["titulo"]):
                continue
            notas.append(n)
    return notas, desde


def lo_mas_impactante(notas, cuantas=6):
    """Agrupa la misma historia contada por varios medios y la ordena por cobertura y gravedad."""
    historias = []
    for n in notas:
        tk = _tok(n["titulo"]); nm = _nombres(n["titulo"])
        if len(tk) < 3:
            continue
        for h in historias:
            if _parecidas(tk, h["tk"]) or len(nm & h["nm"]) >= 2:
                h["nm"] |= nm
                h["notas"].append(n)
                h["tk"] |= tk if len(h["tk"]) < 14 else set()
                break
        else:
            historias.append({"tk": set(tk), "nm": set(nm), "notas": [n]})
    out = []
    for h in historias:
        medios = {(x.get("medio_c") or x.get("medio") or "").strip() for x in h["notas"]} - {""}
        eco = max((x.get("eco_medios") or 0) for x in h["notas"])
        ext = max((x.get("externas") or 0) for x in h["notas"])
        n_medios = max(len(medios), eco)
        principal = max(h["notas"], key=lambda x: ((x.get("eco_medios") or 0), len(x.get("resumen") or "")))
        grave = bool(GRAVE.search(principal["titulo"])) or bool(principal.get("areas"))
        puntos = n_medios * 3 + ext * 2 + (4 if grave else 0) + min(3, len(h["notas"]) - 1)
        if n_medios < 2 and not grave:
            continue
        out.append({"titulo": principal["titulo"], "url": principal.get("url", ""), "medio": principal.get("medio") or "",
                    "autor": principal.get("autor") or "", "resumen": principal.get("resumen") or "",
                    "hora": _hora(principal.get("hora_utc")), "n_medios": n_medios, "externas": ext,
                    "medios": sorted(medios), "puntos": puntos, "lugar": principal.get("lugar") or ""})
    out.sort(key=lambda x: -x["puntos"])
    return out[:cuantas]


def estado_vivo():
    try:
        return requests.get(SITIO + "/estado.json", timeout=30, headers={"User-Agent": "AlertaPR-resumen"}).json()
    except Exception as e:
        print("  ! estado en vivo:", e)
        return {}


# ---------------------------------------------------------------- diseño del correo
AZUL, FONDO, TARJETA, BORDE, TEXTO, SUAVE = "#3B8CF6", "#050B14", "#0A1626", "#1B2B44", "#E6EEF8", "#9FB2C8"
NIV = ["#22C55E", "#3B8CF6", "#E9A825", "#F07A2B", "#E5484D"]
NIV_TXT = ["Normal", "Atención", "Elevado", "Alto", "Crítico"]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
FUENTE = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
e = lambda s: html.escape(str(s or ""), quote=True)


def _f(d):
    return f"{d.day} {MESES[d.month - 1]}"


def _boton(texto, url, principal=True):
    bg = AZUL if principal else TARJETA
    borde = AZUL
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" align="center"><tr><td align="center" bgcolor="{bg}" '
            f'style="border-radius:12px;border:1px solid {borde};mso-padding-alt:16px 34px">'
            f'<a href="{e(url)}" target="_blank" style="display:inline-block;padding:16px 34px;font:700 16px/1 {FUENTE};color:#ffffff;'
            f'text-decoration:none;border-radius:12px;letter-spacing:.2px">{e(texto)}</a></td></tr></table>')


def _seccion(titulo, cuerpo, nota=""):
    return (f'<tr><td style="padding:30px 28px 6px"><div style="font:700 13px/1 {FUENTE};color:{AZUL};letter-spacing:.06em">{e(titulo)}</div>'
            + (f'<div style="font:400 13px/1.45 {FUENTE};color:{SUAVE};margin-top:6px">{e(nota)}</div>' if nota else "")
            + f'</td></tr><tr><td style="padding:8px 28px 0">{cuerpo}</td></tr>')


def _historia(i, h):
    otros = [m for m in h["medios"] if m.lower() != (h["medio"] or "").lower()]
    resto = h["n_medios"] - 1 - len(otros[:3])
    medios = ", ".join(otros[:3]) + (f" y {resto} más" if resto > 0 else "")
    cobertura = f"Publicado por {h['n_medios']} medios" if h["n_medios"] >= 2 else "Noticia de riesgo"
    fecha = f"{DIAS[h['hora'].weekday()]} {_f(h['hora'])}" if h["hora"] else ""
    credito = e(h["medio"]) + (f" · {e(h['autor'])}" if h["autor"] else "")
    resumen = f'<div style="font:400 14px/1.55 {FUENTE};color:{SUAVE};margin-top:8px">{e(h["resumen"][:220])}</div>' if h["resumen"] else ""
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 12px">'
            f'<tr><td bgcolor="{TARJETA}" style="border:1px solid {BORDE};border-radius:14px;padding:18px 18px 16px">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>'
            f'<td width="34" valign="top" style="font:800 22px/1 {FUENTE};color:{AZUL};padding-top:2px">{i}</td>'
            f'<td valign="top"><a href="{e(h["url"])}" target="_blank" style="font:700 17px/1.35 {FUENTE};color:{TEXTO};text-decoration:none">{e(h["titulo"])}</a>'
            f'{resumen}'
            f'<div style="font:600 12px/1.4 {FUENTE};color:{AZUL};margin-top:10px">{cobertura}'
            f'<span style="color:{SUAVE};font-weight:400"> · {e(fecha)}</span></div>'
            f'<div style="font:400 12px/1.4 {FUENTE};color:{SUAVE};margin-top:3px">Fuente: {credito}'
            + (f' · también en {e(medios)}' if medios else "") +
            '</div></td></tr></table></td></tr></table>')


def _dato(valor, etiqueta, color=TEXTO):
    return (f'<td width="33%" valign="top" style="padding:4px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
            f'<tr><td bgcolor="{TARJETA}" style="border:1px solid {BORDE};border-radius:12px;padding:14px 12px" align="center">'
            f'<div class="dv" style="font:800 24px/1.1 {FUENTE};color:{color}">{valor}</div>'
            f'<div class="dl" style="font:500 12px/1.35 {FUENTE};color:{SUAVE};margin-top:6px">{e(etiqueta)}</div></td></tr></table></td>')


def construir(hoy, historias, vivo, desde):
    clima = (vivo.get("clima") or {}).get("resumen") or {}
    sismos = [s for s in (vivo.get("temblores") or []) if (s.get("mag") or 0) >= 2.5]
    mayor = max(sismos, key=lambda s: s.get("mag") or 0) if sismos else None
    nivel = int(vivo.get("nivel") or 0)
    rango = f"{_f(datetime.combine(desde, datetime.min.time()))} – {_f(hoy)}"

    # cabecera
    cab = (f'<tr><td align="left" style="padding:26px 22px 4px"><a href="{SITIO}" target="_blank" style="text-decoration:none">'
           f'<img src="{SITIO}/marca-email.png" width="166" height="50" alt="ALERTA OSINT PR" '
           f'style="display:block;width:166px;height:50px;border:0;outline:none;color:{TEXTO};font:800 18px {FUENTE}"></a></td></tr>'
           f'<tr><td style="padding:22px 28px 0"><div style="font:800 30px/1.15 {FUENTE};color:{TEXTO}">Tu resumen de la semana</div>'
           f'<div style="font:400 15px/1.5 {FUENTE};color:{SUAVE};margin-top:8px">Lo más importante que pasó en Puerto Rico del {e(rango)}, '
           f'según lo que más medios confiables cubrieron.</div></td></tr>')

    # panorama
    temp = clima.get("temp_prom_c")
    datos = ('<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>'
             + _dato(NIV_TXT[min(nivel, 4)], "Nivel de alerta ahora", NIV[min(nivel, 4)])
             + _dato(f"{round(temp * 9 / 5 + 32)}°F" if temp is not None else "—", "Temperatura promedio")
             + _dato(f"M{mayor['mag']:.1f}" if mayor else "—", "Temblor mayor")
             + '</tr></table>')
    panorama = _seccion("ASÍ ESTÁ PUERTO RICO", datos)

    # historias
    if historias:
        cuerpo = "".join(_historia(i + 1, h) for i, h in enumerate(historias))
    else:
        cuerpo = f'<div style="font:400 15px/1.5 {FUENTE};color:{SUAVE}">Fue una semana tranquila: ninguna noticia tuvo cobertura amplia.</div>'
    top = _seccion("LO MÁS IMPACTANTE DE LA SEMANA", cuerpo, "Ordenado por cuántos noticieros cubrieron cada historia.")

    # fin de semana
    puntos = []
    cond = (clima.get("condicion") or {}).get("texto")
    if cond: puntos.append(f"Ahora: {cond.lower()}" + (f", {round(temp * 9 / 5 + 32)}°F de promedio" if temp is not None else "") + ".")
    if clima.get("pueblos_con_lluvia_24h"): puntos.append(f"Lluvia prevista en {clima['pueblos_con_lluvia_24h']} pueblos en las próximas 24 horas.")
    pp = clima.get("polvo_proximo")
    if pp and pp.get("inicio_utc"):
        ini = _hora(pp["inicio_utc"])
        if ini: puntos.append(f"Polvo del Sahara llegando el {DIAS[ini.weekday()]} {_f(ini)}.")
    elif clima.get("polvo_nivel"): puntos.append(f"Polvo del Sahara: {clima['polvo_nivel'].lower()}.")
    olas = [o for o in ((vivo.get("clima") or {}).get("olas") or []) if o.get("pron_max24_m")]
    if olas:
        o = max(olas, key=lambda x: x["pron_max24_m"])
        puntos.append(f"Olas de hasta {o['pron_max24_m'] * 3.281:.0f} pies en la {o['nombre'].split('·')[0].strip().lower()}.")
    finde = ""
    if puntos:
        li = "".join(f'<tr><td width="18" valign="top" style="font:700 15px/1.5 {FUENTE};color:{AZUL}">•</td>'
                     f'<td style="font:400 15px/1.5 {FUENTE};color:{TEXTO};padding-bottom:6px">{e(p)}</td></tr>' for p in puntos)
        finde = _seccion("PARA EL FIN DE SEMANA",
                         f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="{TARJETA}" '
                         f'style="border:1px solid {BORDE};border-radius:14px"><tr><td style="padding:16px 18px 10px">'
                         f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{li}</table></td></tr></table>')

    # botón
    cta = (f'<tr><td style="padding:34px 28px 8px" align="center">'
           f'<div style="font:700 20px/1.3 {FUENTE};color:{TEXTO};margin-bottom:6px">Mira todo en vivo</div>'
           f'<div style="font:400 14px/1.5 {FUENTE};color:{SUAVE};margin-bottom:20px">Mapa, clima por pueblo, temblores y el nivel de alerta, actualizados cada 10 minutos.</div>'
           + _boton("Abrir Alerta PR", SITIO) +
           f'<div style="font:400 13px/1.5 {FUENTE};margin-top:16px">'
           f'<a href="{SITIO}/beta.html" style="color:{AZUL};text-decoration:none">Ver el mapa</a>'
           f'<span style="color:{BORDE}">&nbsp;&nbsp;|&nbsp;&nbsp;</span>'
           f'<a href="{SITIO}/clima.html" style="color:{AZUL};text-decoration:none">Ver el clima</a></div></td></tr>')

    pie = (f'<tr><td style="padding:30px 28px 34px"><div style="border-top:1px solid {BORDE};padding-top:20px;font:400 12px/1.6 {FUENTE};color:{SUAVE}">'
           f'Alerta PR reúne información pública de noticieros, agencias de gobierno y sensores. Cada noticia enlaza a su medio original; '
           f'el contenido pertenece a sus autores. Ante una emergencia sigue siempre las instrucciones de '
           f'<a href="https://www.nmead.pr.gov/" style="color:{SUAVE}">NMEAD</a> y llama al '
           f'<a href="https://www.911.pr.gov/" style="color:{SUAVE}">9-1-1</a>.<br><br>'
           f'Recibes este resumen cada viernes a las 5:16 pm. '
           f'<a href="__BAJA__" style="color:{AZUL};text-decoration:underline">Darme de baja con un clic</a>. '
           f'¿Preguntas? Escribe a <a href="mailto:{RESPONDER}" style="color:{AZUL};text-decoration:none">{RESPONDER}</a>.'
           f'<br><a href="{SITIO}/terminos.html" style="color:{SUAVE}">Términos</a> · <a href="{SITIO}/privacidad.html" style="color:{SUAVE}">Privacidad</a> · '
           f'<a href="{SITIO}/fuentes.html" style="color:{SUAVE}">Fuentes</a></div></td></tr>')

    preheader = (historias[0]["titulo"] if historias else "Una semana tranquila en Puerto Rico")[:110]
    asunto = f"Alerta PR · Tu semana en Puerto Rico ({rango})"
    cuerpo_html = f"""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark"><meta name="supported-color-schemes" content="dark"><title>{e(asunto)}</title>
<style>a{{color:{AZUL}}}@media (max-width:600px){{.cont{{width:100%!important;border-radius:0!important;border-left:0!important;border-right:0!important}}.marco{{padding:0!important}}.dv{{font-size:19px!important}}.dl{{font-size:11px!important}}}}</style></head>
<body style="margin:0;padding:0;background:{FONDO}" bgcolor="{FONDO}">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:{FONDO}">{e(preheader)}&nbsp;&zwnj;&nbsp;&zwnj;&nbsp;&zwnj;</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="{FONDO}" style="background:{FONDO}"><tr><td class="marco" align="center" style="padding:20px 10px">
<table role="presentation" class="cont" width="600" cellpadding="0" cellspacing="0" border="0" bgcolor="#07101D"
 style="width:600px;max-width:600px;background:#07101D;border:1px solid {BORDE};border-radius:20px;border-top:3px solid {AZUL}">
{cab}{panorama}{top}{finde}{cta}{pie}
</table></td></tr></table></body></html>"""

    texto = [asunto, "", "LO MÁS IMPACTANTE DE LA SEMANA", ""]
    for i, h in enumerate(historias, 1):
        texto += [f"{i}. {h['titulo']}", f"   {h['n_medios']} medios · Fuente: {h['medio']}", f"   {h['url']}", ""]
    texto += ["Mira todo en vivo: " + SITIO, "", "Darme de baja con un clic: __BAJA__"]
    return asunto, cuerpo_html, "\n".join(texto)


# ---------------------------------------------------------------- suscripción (Cloudflare KV, el mismo del sitio)
class KV:
    """Guarda quién se dio de baja. Nunca guarda el correo: solo su huella (sha256) y un enlace secreto por persona."""
    def __init__(self):
        self.tk = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
        self.cuenta = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
        if not (self.tk and self.cuenta):
            sys.exit("Faltan CLOUDFLARE_API_TOKEN o CLOUDFLARE_ACCOUNT_ID para el enlace de baja.")
        self.h = {"Authorization": f"Bearer {self.tk}"}
        base = f"https://api.cloudflare.com/client/v4/accounts/{self.cuenta}/storage/kv/namespaces"
        r = requests.get(base, headers=self.h, params={"per_page": 100}, timeout=30).json()
        ns = next((n["id"] for n in r.get("result", []) if n.get("title") == "alertapr-datos"), None)
        if not ns:
            sys.exit("No encontré el espacio KV 'alertapr-datos' en Cloudflare.")
        self.url = f"{base}/{ns}/values/"

    def get(self, k):
        r = requests.get(self.url + quote(k, safe=""), headers=self.h, timeout=30)
        return r.text if r.status_code == 200 else None

    def put(self, k, v):
        r = requests.put(self.url + quote(k, safe=""), headers=self.h, data=v.encode(), timeout=30)
        r.raise_for_status()


def enlace_baja(kv, correo):
    """Devuelve (dado_de_baja, url). Cada persona tiene un enlace propio que no cambia."""
    h = hashlib.sha256(correo.strip().lower().encode()).hexdigest()
    if kv.get("sus:baja:" + h):
        return True, None
    t = kv.get("sus:tokde:" + h)
    if not t:
        t = secrets.token_urlsafe(24)
        kv.put("sus:tok:" + t, h); kv.put("sus:tokde:" + h, t)
    return False, f"{SITIO}/baja?t={t}"


def enviar(asunto, cuerpo_html, texto):
    llave = os.environ.get("RESEND_API_KEY", "").strip()
    para = [x.strip() for x in os.environ.get("RESUMEN_PARA", "").split(",") if x.strip()]
    if not llave or not para:
        sys.exit("Faltan RESEND_API_KEY o RESUMEN_PARA (secretos de GitHub).")
    kv = KV()
    ok = bajas = 0
    for destino in para:   # uno por persona: nadie ve los correos de los demás
        baja, url = enlace_baja(kv, destino)
        if baja:
            bajas += 1; continue
        r = requests.post("https://api.resend.com/emails", timeout=30,
                          headers={"Authorization": f"Bearer {llave}", "Content-Type": "application/json"},
                          json={"from": REMITE, "to": [destino], "reply_to": RESPONDER, "subject": asunto,
                                "html": cuerpo_html.replace("__BAJA__", url), "text": texto.replace("__BAJA__", url),
                                "headers": {"List-Unsubscribe": f"<{url}>, <mailto:{RESPONDER}?subject=Baja>",
                                            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}})
        if r.status_code >= 300:
            print(f"  ! envío falló ({r.status_code}): {r.text[:200]}")
        else:
            ok += 1
    print(f"Resumen enviado a {ok} de {len(para)} destinatario(s); {bajas} se dieron de baja.")
    if ok == 0 and bajas < len(para):
        sys.exit(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vista", help="guardar el HTML en este archivo y no enviar")
    ap.add_argument("--enviar", action="store_true")
    a = ap.parse_args()
    hoy = datetime.now(TZ)
    notas, desde = cargar_semana(hoy)
    historias = lo_mas_impactante(notas)
    asunto, cuerpo_html, texto = construir(hoy, historias, estado_vivo(), desde)
    print(asunto); [print(f"  {h['n_medios']} medios · {h['titulo'][:90]}") for h in historias]
    if a.vista:
        open(a.vista, "w").write(cuerpo_html.replace("__BAJA__", SITIO + "/baja?t=ejemplo")); print("Vista guardada en", a.vista)
    if a.enviar:
        enviar(asunto, cuerpo_html, texto)


if __name__ == "__main__":
    main()
