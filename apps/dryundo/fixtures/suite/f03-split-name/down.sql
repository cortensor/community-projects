CREATE TABLE customers_restored (
    id INTEGER PRIMARY KEY,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL,
    phone TEXT NOT NULL,
    status TEXT NOT NULL
);
INSERT INTO customers_restored (id, full_name, email, phone, status)
SELECT id, first_name || ' ' || last_name, email, phone, status
FROM customers;
DROP TABLE customers;
ALTER TABLE customers_restored RENAME TO customers;
