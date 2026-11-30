# Activar suscripciones, resumen diario y anuncios (alertapr.com)

Cada paso lo haces tú en tu cuenta: las llaves y contraseñas nunca pasan por el chat.

## 1. Dominio alertapr.com
1. Compra `alertapr.com` en Cloudflare (Domain Registration → Register). Queda conectado a Cloudflare solo.
2. En Cloudflare → DNS, añade 4 registros `A` de `alertapr.com` a GitHub Pages: `185.199.108.153`, `185.199.109.153`, `185.199.110.153`, `185.199.111.153` (nube **gris**, “DNS only”), y un `CNAME` `www` → `garta15.github.io`.
3. Avísame y añado el archivo `docs/CNAME`. Luego en GitHub → Settings → Pages → Custom domain: `alertapr.com` y marca “Enforce HTTPS”.

## 2. Cloudflare (servicio y base de datos, gratis)
1. Workers & Pages → D1 → Create database → nombre `alertapr`. Copia su **Database ID**.
2. My Profile → API Tokens → Create Token → plantilla “Edit Cloudflare Workers”, y añade el permiso **D1: Edit**. Copia el token.
3. Copia tu **Account ID** (aparece en la página principal de Workers).

## 3. Stripe
1. Crea la cuenta en stripe.com y completa los datos del negocio y del banco.
2. Product catalog → Add product: “OSINT Puerto Rico — anual”, precio **$5.99, Recurring, Yearly**. Copia el **Price ID** (`price_...`).
3. Developers → Webhooks → Add endpoint: `https://api.alertapr.com/api/stripe`, eventos `checkout.session.completed`, `customer.subscription.updated`, `customer.subscription.deleted`. Copia el **Signing secret** (`whsec_...`).
4. Settings → Billing → Customer portal: actívalo (cancelar, cambiar tarjeta, ver facturas).
5. Settings → Billing → Subscriptions and emails: activa “Send emails about upcoming renewals” (lo prometen los Términos).
6. Copia la **Secret key** (`sk_live_...`). Para probar primero, usa las llaves de modo prueba.

## 4. Resend (emails, gratis hasta 3,000/mes y 100/día)
1. Domains → Add domain → `alertapr.com`, y crea en Cloudflare DNS los registros que te muestra. Espera “Verified”.
2. API Keys → Create (permiso “Sending access”). Copia la llave (`re_...`).

## 5. Guardar todo en GitHub
Repositorio → Settings → Secrets and variables → Actions.
- **Secrets**: `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `STRIPE_SECRET`, `STRIPE_WEBHOOK_SECRET`, `RESEND_API_KEY`
- **Variables**: `D1_ID`, `STRIPE_PRICE_ID`, `DIRECCION_POSTAL` (dirección postal real o apartado; la ley CAN-SPAM la exige en cada email)

Luego Actions → “servicio” → Run workflow. Publica el servicio en `api.alertapr.com` y crea la tabla.

## 6. Google AdSense
1. Cuando el sitio ya abra en alertapr.com, solicita en adsense.google.com con ese dominio.
2. Al aprobarte: pega la línea que te dan en `docs/ads.txt`, y en `docs/anuncios.json` pon `adsense_client` (`ca-pub-...`) y el ID de dos bloques de anuncio “In-feed/Display” en `adsense_slots.panel` y `adsense_slots.globo`.
3. Mientras tanto se muestran tus patrocinios propios de `anuncios.json`.

## Probar
Con llaves de prueba de Stripe, suscríbete con la tarjeta `4242 4242 4242 4242`, escoge temas en Mi cuenta y pulsa “Enviarme un resumen de muestra ahora”.
