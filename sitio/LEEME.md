# Alerta PR en Cloudflare (alertapr.com)

Un solo Worker de Cloudflare sirve todo el sitio:
- **Páginas** (`docs/`): se publican solas cuando cambia el diseño (flujo `sitio`).
- **Datos en vivo** (`estado.json`, `pulso.json`, `feed.xml`, `archivo/`): el monitor los guarda en Cloudflare KV cada 10 minutos.

## Activarlo (una sola vez)
1. Cloudflare → My Profile → API Tokens → Create Token → plantilla **Edit Cloudflare Workers**. Añade el permiso **Account · Workers KV Storage · Edit** y, en Zone Resources, la zona **alertapr.com**. Copia el token.
2. Copia tu **Account ID** (Workers & Pages → panel derecho).
3. GitHub → Settings → Secrets and variables → Actions → New repository secret:
   - `CLOUDFLARE_API_TOKEN`
   - `CLOUDFLARE_ACCOUNT_ID`
4. GitHub → Actions → **sitio** → Run workflow. Crea el espacio de datos, sube los datos y publica en alertapr.com y www.alertapr.com.
5. Cuando alertapr.com ya muestre la página, apaga GitHub Pages: Settings → Pages → Source: **None**.
6. Cambia en los Atajos del iPhone la dirección de `pulso.json` a `https://www.alertapr.com/pulso.json`.
