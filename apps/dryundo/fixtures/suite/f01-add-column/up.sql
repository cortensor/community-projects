ALTER TABLE customers ADD COLUMN nickname TEXT;
CREATE INDEX idx_customers_nickname ON customers(nickname);
