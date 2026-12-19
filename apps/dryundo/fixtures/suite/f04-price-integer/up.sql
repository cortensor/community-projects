CREATE TABLE products_v2 (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    price INTEGER
);
INSERT INTO products_v2 (id, name, price)
SELECT id, name, CAST(price AS INTEGER) FROM products;
DROP TABLE products;
ALTER TABLE products_v2 RENAME TO products;
