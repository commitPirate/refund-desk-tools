-- The refund desk's store. Seeded so every refund rule has an order that trips it.
-- The desk's date is fixed at 2026-12-10 in agent.py, so these dates give the same answers on every run.

CREATE TABLE IF NOT EXISTS customers (
    customer_id text PRIMARY KEY,
    name text NOT NULL,
    email text NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS orders (
    order_id text PRIMARY KEY,
    customer_id text NOT NULL REFERENCES customers (customer_id),
    item text NOT NULL,
    total_cents integer NOT NULL,
    status text NOT NULL,
    delivered_on date,
    refunded_cents integer NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS refunds (
    refund_id text PRIMARY KEY,
    order_id text NOT NULL REFERENCES orders (order_id),
    amount_cents integer NOT NULL,
    refunded_on date NOT NULL
);

INSERT INTO customers (customer_id, name, email) VALUES
    ('C-001', 'Maya Patel', 'maya.patel@example.com'),
    ('C-002', 'Leo Martins', 'leo.martins@example.com'),
    ('C-003', 'Ava Chen', 'ava.chen@example.com')
ON CONFLICT (customer_id) DO NOTHING;

INSERT INTO orders (order_id, customer_id, item, total_cents, status, delivered_on, refunded_cents) VALUES
    ('O-101', 'C-001', 'Wireless headphones', 12900, 'delivered', '2026-12-01', 0),
    ('O-102', 'C-001', 'Phone case', 2500, 'delivered', '2026-10-20', 0),
    ('O-103', 'C-002', 'Running shoes', 8900, 'shipped', NULL, 0),
    ('O-104', 'C-002', 'Water bottle', 1800, 'delivered', '2026-12-05', 1800),
    ('O-105', 'C-003', 'Desk lamp', 4600, 'cancelled', NULL, 0),
    ('O-106', 'C-003', 'Backpack', 7400, 'delivered', '2026-11-28', 0)
ON CONFLICT (order_id) DO NOTHING;

-- O-104 was refunded in full before the call.
INSERT INTO refunds (refund_id, order_id, amount_cents, refunded_on) VALUES
    ('R-001', 'O-104', 1800, '2026-12-06')
ON CONFLICT (refund_id) DO NOTHING;
