CREATE TABLE products_v2 (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    price TEXT
);
INSERT INTO products_v2 (id, name, price)
SELECT id, name, CAST(price AS TEXT) FROM products;
DROP TABLE products;
ALTER TABLE products_v2 RENAME TO products;
