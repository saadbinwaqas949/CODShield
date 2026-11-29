-- Round 2b: courier APIs with tracking, bill payments, prepaid links for high-risk
-- orders, SMS tracking links, and two-way sheet sync. Every outside service sits
-- behind an adapter whose default mode is fake (recorded responses, no network).

-- More couriers to pick from. API couriers need the seller's own courier account.
ALTER TABLE sellers DROP CONSTRAINT IF EXISTS sellers_courier_check;
ALTER TABLE sellers ADD CONSTRAINT sellers_courier_check
  CHECK (courier IN ('manual','sandbox','postex','leopards','tcs','mnp','trax'));
ALTER TABLE sellers ADD COLUMN IF NOT EXISTS sms_tracking boolean NOT NULL DEFAULT false;

-- A seller's own accounts with outside services. Secrets are Fernet-encrypted JSON
-- (secretbox.py); config holds only non-secret settings.
CREATE TABLE IF NOT EXISTS seller_integrations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  seller_id uuid NOT NULL REFERENCES sellers(id) ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('courier','prepaid','sheets')),
  provider text NOT NULL,
  mode text NOT NULL DEFAULT 'fake' CHECK (mode IN ('fake','sandbox','live')),
  config jsonb NOT NULL DEFAULT '{}'::jsonb,
  secret_enc bytea,
  hook_token_hash text UNIQUE,
  last_ok_at timestamptz,
  last_error text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (seller_id, kind, provider)
);

-- Courier tracking: who to ask, what they said last, when to ask again.
ALTER TABLE deliveries
  ADD COLUMN IF NOT EXISTS courier_code text,
  ADD COLUMN IF NOT EXISTS label_url text,
  ADD COLUMN IF NOT EXISTS courier_status text,
  ADD COLUMN IF NOT EXISTS courier_status_at timestamptz,
  ADD COLUMN IF NOT EXISTS next_poll_at timestamptz,
  ADD COLUMN IF NOT EXISTS poll_failures integer NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS last_poll_error text,
  ADD COLUMN IF NOT EXISTS track_token_hash text;
CREATE INDEX IF NOT EXISTS deliveries_next_poll_idx ON deliveries (next_poll_at) WHERE next_poll_at IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS deliveries_track_token_uq ON deliveries (track_token_hash) WHERE track_token_hash IS NOT NULL;

CREATE TABLE IF NOT EXISTS courier_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  order_id uuid NOT NULL REFERENCES orders(id),
  courier text NOT NULL,
  raw_status text NOT NULL,
  mapped text CHECK (mapped IN ('delivered','returned','refused')),
  source text NOT NULL CHECK (source IN ('poll','webhook','seller')),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS courier_events_order_idx ON courier_events (order_id, created_at);

-- Payment screenshots (bill payments and prepaid orders), kept like product photos.
CREATE TABLE IF NOT EXISTS payment_proofs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  seller_id uuid NOT NULL REFERENCES sellers(id),
  content_type text NOT NULL,
  data bytea NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- A seller paying us their monthly bill.
CREATE TABLE IF NOT EXISTS bill_payments (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  seller_id uuid NOT NULL REFERENCES sellers(id),
  month text NOT NULL CHECK (month ~ '^[0-9]{4}-[0-9]{2}$'),
  amount_rs integer NOT NULL CHECK (amount_rs > 0),
  method text NOT NULL CHECK (method IN ('manual','jazzcash','safepay')),
  mode text NOT NULL DEFAULT 'fake',
  status text NOT NULL CHECK (status IN ('started','submitted','paid','rejected','failed')),
  reference text,
  proof_id uuid REFERENCES payment_proofs(id),
  provider_ref text,
  review_note text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS bill_payments_paid_once_uq ON bill_payments (seller_id, month) WHERE status = 'paid';
CREATE INDEX IF NOT EXISTS bill_payments_status_idx ON bill_payments (status, created_at);

-- A customer paying the seller in advance. The money goes to the seller's own
-- account (their wallet details or their own merchant keys), never through us.
ALTER TABLE orders ADD COLUMN IF NOT EXISTS payment_mode text NOT NULL DEFAULT 'cod';
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'orders_payment_mode_check') THEN
    ALTER TABLE orders ADD CONSTRAINT orders_payment_mode_check CHECK (payment_mode IN ('cod','prepaid'));
  END IF;
END $$;
CREATE TABLE IF NOT EXISTS prepaid_offers (
  order_id uuid PRIMARY KEY REFERENCES orders(id),
  seller_id uuid NOT NULL REFERENCES sellers(id),
  offered_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS prepaid_payments (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  order_id uuid NOT NULL REFERENCES orders(id),
  seller_id uuid NOT NULL REFERENCES sellers(id),
  method text NOT NULL CHECK (method IN ('manual','jazzcash','safepay')),
  mode text NOT NULL DEFAULT 'fake',
  status text NOT NULL CHECK (status IN ('started','submitted','paid','rejected','failed')),
  amount numeric(12,2) NOT NULL,
  reference text,
  proof_id uuid REFERENCES payment_proofs(id),
  provider_ref text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS prepaid_payments_order_idx ON prepaid_payments (order_id, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS prepaid_payments_paid_once_uq ON prepaid_payments (order_id) WHERE status = 'paid';

-- SMS tracking links: at most one per order. Neither the phone nor the text is stored.
ALTER TABLE customers ADD COLUMN IF NOT EXISTS no_sms boolean NOT NULL DEFAULT false;
CREATE TABLE IF NOT EXISTS sms_messages (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  seller_id uuid NOT NULL REFERENCES sellers(id),
  order_id uuid NOT NULL REFERENCES orders(id),
  kind text NOT NULL DEFAULT 'tracking',
  provider text NOT NULL,
  mode text NOT NULL,
  status text NOT NULL CHECK (status IN ('queued','sent','failed','skipped')),
  provider_ref text,
  error text,
  attempts integer NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now(),
  sent_at timestamptz,
  UNIQUE (order_id, kind)
);
CREATE INDEX IF NOT EXISTS sms_messages_queued_idx ON sms_messages (status, created_at) WHERE status = 'queued';

-- Two-way sheet sync: the last values both sides agreed on, per row.
CREATE TABLE IF NOT EXISTS sync_snapshots (
  seller_id uuid NOT NULL REFERENCES sellers(id) ON DELETE CASCADE,
  target text NOT NULL,
  key text NOT NULL,
  data jsonb NOT NULL,
  PRIMARY KEY (seller_id, target, key)
);

ALTER TABLE seller_integrations ENABLE ROW LEVEL SECURITY;
ALTER TABLE courier_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE payment_proofs ENABLE ROW LEVEL SECURITY;
ALTER TABLE bill_payments ENABLE ROW LEVEL SECURITY;
ALTER TABLE prepaid_offers ENABLE ROW LEVEL SECURITY;
ALTER TABLE prepaid_payments ENABLE ROW LEVEL SECURITY;
ALTER TABLE sms_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE sync_snapshots ENABLE ROW LEVEL SECURITY;
