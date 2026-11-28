-- CODShield base schema, read from the live PostgreSQL 17 catalog on 2026-11-25.
-- It is the live design without the parts that migrations/ add later
-- (call_sessions, address flags, event retries, product details, handoff).
--
-- For an EMPTY database only. Apply this file first, then run: python migrate.py
-- It needs the pgvector extension, which Supabase includes.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TYPE order_status AS ENUM (
  'created','scoring','cleared','awaiting_confirmation','needs_human','confirmed',
  'cancelled','dispatched','delivered','refused','returned'
);
CREATE TYPE risk_level AS ENUM ('low','medium','high');

CREATE TABLE sellers (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name text NOT NULL,
  whatsapp_number_id text UNIQUE,
  shop_domain text,
  plan text NOT NULL DEFAULT 'free',
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE customers (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  seller_id uuid NOT NULL REFERENCES sellers(id),
  phone_hash text NOT NULL,
  phone_enc bytea,
  name text,
  language text NOT NULL DEFAULT 'ur',
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (seller_id, phone_hash)
);

-- embedding is reserved for product search; no code uses it yet.
CREATE TABLE products (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  seller_id uuid NOT NULL REFERENCES sellers(id),
  sku text,
  name text NOT NULL,
  name_ur text,
  price numeric(12,2) NOT NULL,
  stock integer NOT NULL DEFAULT 0,
  embedding vector(1024),
  UNIQUE (seller_id, sku)
);
CREATE INDEX products_embedding_idx ON products USING hnsw (embedding vector_cosine_ops);

CREATE TABLE conversations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  seller_id uuid NOT NULL REFERENCES sellers(id),
  customer_id uuid NOT NULL REFERENCES customers(id),
  channel text NOT NULL DEFAULT 'whatsapp',
  state jsonb NOT NULL DEFAULT '{}'::jsonb,
  started_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE messages (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  conversation_id uuid NOT NULL REFERENCES conversations(id),
  direction text NOT NULL CHECK (direction IN ('in','out')),
  kind text NOT NULL CHECK (kind IN ('text','voice')),
  body text,
  audio_url text,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX messages_conversation_id_created_at_idx ON messages (conversation_id, created_at);

CREATE TABLE addresses (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  customer_id uuid NOT NULL REFERENCES customers(id),
  raw_text text NOT NULL,
  city text,
  area text,
  street text,
  lat double precision,
  lng double precision,
  quality_score real,
  addr_hash text,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Orders made by demo scripts have no chat, so conversation_id may be empty.
CREATE TABLE orders (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  seller_id uuid NOT NULL REFERENCES sellers(id),
  customer_id uuid NOT NULL REFERENCES customers(id),
  address_id uuid REFERENCES addresses(id),
  conversation_id uuid REFERENCES conversations(id),
  status order_status NOT NULL DEFAULT 'created',
  total_amount numeric(12,2) NOT NULL,
  risk_score real,
  risk_level risk_level,
  source text NOT NULL DEFAULT 'whatsapp',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX orders_seller_id_status_created_at_idx ON orders (seller_id, status, created_at DESC);

CREATE TABLE order_items (
  order_id uuid NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
  product_id uuid NOT NULL REFERENCES products(id),
  qty integer NOT NULL CHECK (qty > 0),
  unit_price numeric(12,2) NOT NULL,
  PRIMARY KEY (order_id, product_id)
);

-- The event payload is validated by events.py; retry columns arrive in migration 004.
CREATE TABLE events (
  id uuid PRIMARY KEY,
  type text NOT NULL,
  seller_id uuid NOT NULL,
  correlation_id uuid NOT NULL,
  idempotency_key text NOT NULL UNIQUE,
  payload jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  processed_at timestamptz
);
CREATE INDEX events_correlation_id_created_at_idx ON events (correlation_id, created_at);

CREATE TABLE risk_assessments (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  order_id uuid NOT NULL REFERENCES orders(id),
  model_version text NOT NULL,
  score real NOT NULL,
  level risk_level NOT NULL,
  reasons jsonb NOT NULL DEFAULT '[]'::jsonb,
  features jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE risk_entities (
  entity_type text NOT NULL CHECK (entity_type IN ('phone','address','device')),
  entity_hash text NOT NULL,
  orders_total integer NOT NULL DEFAULT 0,
  orders_refused integer NOT NULL DEFAULT 0,
  orders_returned integer NOT NULL DEFAULT 0,
  sellers_seen integer NOT NULL DEFAULT 1,
  flagged boolean NOT NULL DEFAULT false,
  last_seen timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (entity_type, entity_hash)
);

-- Reserved for the possible cross-seller fraud graph; no code uses it yet.
CREATE TABLE entity_links (
  a_type text NOT NULL,
  a_hash text NOT NULL,
  b_type text NOT NULL,
  b_hash text NOT NULL,
  weight real NOT NULL DEFAULT 1,
  PRIMARY KEY (a_type, a_hash, b_type, b_hash)
);

CREATE TABLE confirmation_calls (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  order_id uuid NOT NULL REFERENCES orders(id),
  attempt integer NOT NULL DEFAULT 1,
  outcome text CHECK (outcome IN ('confirmed','cancelled','changed_address','no_answer','unclear')),
  transcript text,
  recording_url text,
  duration_s integer,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE deliveries (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  order_id uuid NOT NULL UNIQUE REFERENCES orders(id),
  courier text NOT NULL,
  tracking_no text,
  attempts integer NOT NULL DEFAULT 0,
  outcome text CHECK (outcome IN ('delivered','refused','returned','unreachable')),
  outcome_reason text,
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- Reserved for staff decisions on orders; no code uses it yet.
CREATE TABLE human_approvals (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  order_id uuid NOT NULL REFERENCES orders(id),
  reason text NOT NULL,
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
  decided_at timestamptz
);

CREATE TABLE agent_runs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  order_id uuid,
  agent text NOT NULL,
  model text NOT NULL,
  tool_calls jsonb,
  tokens_in integer,
  tokens_out integer,
  latency_ms integer,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Row security with no policies hides these tables from Supabase's public API roles.
-- The app connects as the table owner, so it is unaffected.
ALTER TABLE sellers ENABLE ROW LEVEL SECURITY;
ALTER TABLE customers ENABLE ROW LEVEL SECURITY;
ALTER TABLE products ENABLE ROW LEVEL SECURITY;
ALTER TABLE conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE addresses ENABLE ROW LEVEL SECURITY;
ALTER TABLE orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE order_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE events ENABLE ROW LEVEL SECURITY;
ALTER TABLE risk_assessments ENABLE ROW LEVEL SECURITY;
ALTER TABLE risk_entities ENABLE ROW LEVEL SECURITY;
ALTER TABLE entity_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE confirmation_calls ENABLE ROW LEVEL SECURITY;
ALTER TABLE deliveries ENABLE ROW LEVEL SECURITY;
ALTER TABLE human_approvals ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_runs ENABLE ROW LEVEL SECURITY;
