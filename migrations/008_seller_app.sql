-- Seller app: accounts, shop links, confirmation links, courier booking, billing meter.

-- Sellers sign in with their phone (stored hashed) and a PIN (scrypt hash).
ALTER TABLE sellers
  ADD COLUMN IF NOT EXISTS slug text,
  ADD COLUMN IF NOT EXISTS phone_hash text,
  ADD COLUMN IF NOT EXISTS phone_enc bytea,
  ADD COLUMN IF NOT EXISTS pin_hash text,
  ADD COLUMN IF NOT EXISTS language text NOT NULL DEFAULT 'roman',
  ADD COLUMN IF NOT EXISTS confirm_method text NOT NULL DEFAULT 'link',
  ADD COLUMN IF NOT EXISTS courier text NOT NULL DEFAULT 'manual',
  ADD COLUMN IF NOT EXISTS baseline_return_pct numeric(5,2),
  ADD COLUMN IF NOT EXISTS return_cost_rs integer,
  ADD COLUMN IF NOT EXISTS failed_logins integer NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS locked_until timestamptz,
  ADD COLUMN IF NOT EXISTS first_order_at timestamptz,
  ADD COLUMN IF NOT EXISTS last_seen_at timestamptz;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'sellers_slug_key') THEN
    ALTER TABLE sellers ADD CONSTRAINT sellers_slug_key UNIQUE (slug);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'sellers_phone_hash_key') THEN
    ALTER TABLE sellers ADD CONSTRAINT sellers_phone_hash_key UNIQUE (phone_hash);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'sellers_language_check') THEN
    ALTER TABLE sellers ADD CONSTRAINT sellers_language_check CHECK (language IN ('ur','roman'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'sellers_confirm_method_check') THEN
    ALTER TABLE sellers ADD CONSTRAINT sellers_confirm_method_check
      CHECK (confirm_method IN ('link','call','none'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'sellers_courier_check') THEN
    ALTER TABLE sellers ADD CONSTRAINT sellers_courier_check CHECK (courier IN ('manual','sandbox','postex'));
  END IF;
END $$;

-- Sign-in sessions; only a SHA-256 of the cookie value is stored.
CREATE TABLE IF NOT EXISTS seller_sessions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  seller_id uuid NOT NULL REFERENCES sellers(id) ON DELETE CASCADE,
  token_hash text NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS seller_sessions_seller_idx ON seller_sessions (seller_id);

-- Products can be hidden without deleting them (old orders still point at them).
ALTER TABLE products ADD COLUMN IF NOT EXISTS active boolean NOT NULL DEFAULT true;

-- Customers can ask not to be phoned.
ALTER TABLE customers ADD COLUMN IF NOT EXISTS no_calls boolean NOT NULL DEFAULT false;

-- Confirmation links reuse call_sessions (provider 'link'); track when they were sent and opened.
ALTER TABLE call_sessions DROP CONSTRAINT IF EXISTS call_sessions_provider_check;
ALTER TABLE call_sessions ADD CONSTRAINT call_sessions_provider_check
  CHECK (provider IN ('fake','browser','twilio','link'));
ALTER TABLE call_sessions
  ADD COLUMN IF NOT EXISTS sent_at timestamptz,
  ADD COLUMN IF NOT EXISTS opened_at timestamptz;
DROP INDEX IF EXISTS call_sessions_provider_attempt_uq;
CREATE UNIQUE INDEX IF NOT EXISTS call_sessions_provider_attempt_uq
  ON call_sessions (order_id, attempt)
  WHERE provider IN ('browser', 'twilio', 'link');

-- One confirmation result per order attempt (README known limitation).
CREATE UNIQUE INDEX IF NOT EXISTS confirmation_calls_order_attempt_uq
  ON confirmation_calls (order_id, attempt);

-- Courier booking details.
ALTER TABLE deliveries
  ADD COLUMN IF NOT EXISTS mode text NOT NULL DEFAULT 'manual',
  ADD COLUMN IF NOT EXISTS cod_amount numeric(12,2),
  ADD COLUMN IF NOT EXISTS booked_at timestamptz,
  ADD COLUMN IF NOT EXISTS outcome_source text;

-- Billing meter: one row per shipped order, never more.
CREATE TABLE IF NOT EXISTS billing_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  seller_id uuid NOT NULL REFERENCES sellers(id),
  order_id uuid NOT NULL UNIQUE REFERENCES orders(id),
  kind text NOT NULL DEFAULT 'shipped_order',
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS billing_events_seller_month_idx ON billing_events (seller_id, created_at);

-- Product photos live in the database so a stateless host keeps them.
CREATE TABLE IF NOT EXISTS product_images (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  seller_id uuid NOT NULL REFERENCES sellers(id),
  content_type text NOT NULL CHECK (content_type IN ('image/jpeg','image/png','image/webp')),
  data bytea NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- AI cost per seller (agent_runs had only an order id).
ALTER TABLE agent_runs ADD COLUMN IF NOT EXISTS seller_id uuid;

-- Faster seller order lists.
CREATE INDEX IF NOT EXISTS orders_seller_created_idx ON orders (seller_id, created_at DESC);

ALTER TABLE seller_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE billing_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE product_images ENABLE ROW LEVEL SECURITY;
