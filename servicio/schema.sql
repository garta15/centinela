CREATE TABLE IF NOT EXISTS suscriptores (
  email TEXT PRIMARY KEY,
  token TEXT UNIQUE NOT NULL,
  estado TEXT NOT NULL DEFAULT 'pendiente',      -- activo | pendiente | cancelado | pago_fallido
  stripe_customer TEXT, stripe_sub TEXT, vence TEXT,
  temas TEXT NOT NULL DEFAULT '["electrica","telecom","ciber","caribe","pr","emergencia","suministros","mundo"]',
  resumen INTEGER NOT NULL DEFAULT 1,
  creado TEXT NOT NULL DEFAULT (datetime('now')), actualizado TEXT, ultimo_envio TEXT, ultimo_enlace TEXT
);
CREATE INDEX IF NOT EXISTS idx_estado ON suscriptores(estado, resumen);
