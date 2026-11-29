-- Sellers can pick simple English as their language, next to Urdu and Roman Urdu.
-- The language decides the seller app's default, the shop and confirmation pages'
-- default, and the WhatsApp confirmation message text.
ALTER TABLE sellers DROP CONSTRAINT IF EXISTS sellers_language_check;
ALTER TABLE sellers ADD CONSTRAINT sellers_language_check CHECK (language IN ('ur', 'roman', 'en'));
