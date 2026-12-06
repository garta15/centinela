#!/usr/bin/env python3
"""Alerta PR — avisos en el navegador (Web Push).

Corre después del monitor (cada 10 min). Solo avisa cuando es importante para Puerto Rico:
  • alerta oficial para PR en nivel Alto o Crítico (NWS, NHC, NTWC tsunami) o apagón general confirmado
  • sismo de M4.5+ a 100 km o menos de PR, o con aviso de tsunami
  • nivel 5 (Riesgo global)
Cada aviso se envía una sola vez. Las suscripciones viven en Cloudflare KV (las guarda el sitio en /push/alta).
Las claves VAPID se crean solas la primera vez y se guardan en KV: nunca pasan por el repositorio.

  python3 push_avisos.py            # decide y envía
  python3 push_avisos.py --simular  # dice qué enviaría, sin enviar ni guardar nada
"""
import argparse, base64, json, os, sys, time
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
MAX_POR_CORRIDA = 3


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


def decidir(d, est):
    """Devuelve la lista de avisos nuevos (id, payload)."""
    ahora = datetime.now(timezone.utc)
    avisos = []
    # 1) Alertas oficiales para PR
    for s in d.get("senales", []):
        if s.get("seccion") != "pr":
            continue
        oficial = s["fuente"].startswith(OFICIALES) and s["nivel"] >= 3
        apagon = s["fuente"] == "Energía PR" and s["nivel"] >= 4
        if not (oficial or apagon):
            continue
        avisos.append((f"s-{s['id']}", {
            "titulo": f"{s['categoria']} · {NIVTXT[s['nivel']]}",
            "cuerpo": s["titulo"][:180], "url": "/", "tag": f"s-{s['id']}", "importante": s["nivel"] >= 4}))
    # 2) Sismos fuertes cerca de PR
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
                                        "url": "/clima.html", "tag": f"t-{t['id']}", "importante": (t.get("mag") or 0) >= 6}))
    # 3) Riesgo global
    if int(d.get("nivel") or 0) >= 5:
        avisos.append((f"n5-{ahora:%Y%m%d}", {"titulo": "Riesgo global", "cuerpo": (d.get("resumen") or "")[:180] or
                       "Alerta PR declaró el nivel máximo.", "url": "/", "tag": "nivel5", "importante": True}))
    vistos = set(est.get("vistos", []))
    return [a for a in avisos if a[0] not in vistos]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--simular", action="store_true"); a = ap.parse_args()
    d = json.load(open(os.path.join(AQUI, "docs", "estado.json")))
    kv = KV()
    priv = claves_vapid(kv, crear=not a.simular)
    est = json.loads(kv.get("push:estado") or "{}")
    nuevos = decidir(d, est)
    if not est:   # primera vez: no avisar de lo que ya estaba pasando
        print(f"Primera corrida: {len(nuevos)} aviso(s) ya existentes quedan marcados como vistos.")
        if not a.simular:
            kv.put("push:estado", json.dumps({"vistos": [i for i, _ in nuevos][-300:], "desde": time.time()}))
        return
    if not nuevos:
        print("Sin avisos nuevos."); return
    for i, p in nuevos: print("Aviso:", p["titulo"], "|", p["cuerpo"])
    if a.simular: return
    from pywebpush import webpush, WebPushException
    subs = suscripciones(kv)
    enviados = borrados = 0
    for _, p in nuevos[:MAX_POR_CORRIDA]:
        for clave, sub in subs:
            try:
                webpush(sub, json.dumps(p, ensure_ascii=False), vapid_private_key=priv, vapid_claims={"sub": CONTACTO},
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
    vistos = (est.get("vistos", []) + [i for i, _ in nuevos])[-300:]
    kv.put("push:estado", json.dumps({**est, "vistos": vistos, "ultimo": time.time()}))
    print(f"{len(nuevos)} aviso(s) · {enviados} notificaciones enviadas a {len(subs)} dispositivo(s) · {borrados} suscripciones vencidas borradas.")


if __name__ == "__main__":
    main()
