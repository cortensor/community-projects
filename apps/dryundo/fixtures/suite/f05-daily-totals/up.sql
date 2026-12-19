CREATE TABLE daily_totals (
    day TEXT PRIMARY KEY,
    total REAL NOT NULL,
    orders_count INTEGER NOT NULL
);
INSERT INTO daily_totals (day, total, orders_count)
SELECT substr(created_at, 1, 10), SUM(amount), COUNT(*)
FROM orders
GROUP BY substr(created_at, 1, 10);
DROP TABLE orders;
