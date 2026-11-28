-- products.embedding was reserved for product search and never written by any code
-- (0 of 3 live rows had a value on 2026-11-29). Dropping it removes the pgvector
-- dependency and Supabase's "extension in public schema" warning.
DROP INDEX IF EXISTS products_embedding_idx;
ALTER TABLE products DROP COLUMN IF EXISTS embedding;
DROP EXTENSION IF EXISTS vector;
