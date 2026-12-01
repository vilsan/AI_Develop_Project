-- Place Laurier marketplace — PostgreSQL schema (Neon)
-- 420-977-VA · Sprint 1 · Data Analyst
--
-- The raw CSVs are loaded AS-IS (traps included) into schema `laurier_raw`.
-- Students are expected to discover and handle duplicates, placeholders and
-- inconsistencies themselves, so there are deliberately NO primary keys on
-- orders / order_items in the raw schema (duplicate rows must be loadable).
-- A clean, constrained schema `laurier` is left for students to populate
-- (optional stretch goal — see brief).

CREATE SCHEMA IF NOT EXISTS laurier_raw;

DROP TABLE IF EXISTS laurier_raw.customers;
CREATE TABLE laurier_raw.customers (
    customer_id     TEXT,
    city            TEXT,
    region          TEXT,
    postal_fsa      TEXT,
    language_pref   TEXT,
    signup_date     DATE
);

DROP TABLE IF EXISTS laurier_raw.sellers;
CREATE TABLE laurier_raw.sellers (
    seller_id       TEXT,
    seller_city     TEXT,
    seller_region   TEXT,
    seller_since    DATE
);

DROP TABLE IF EXISTS laurier_raw.products;
CREATE TABLE laurier_raw.products (
    product_id      TEXT,
    category        TEXT,
    list_price      NUMERIC(10,2),
    weight_g        NUMERIC(10,1),
    length_cm       NUMERIC(6,1),
    seller_id       TEXT
);

DROP TABLE IF EXISTS laurier_raw.orders;
CREATE TABLE laurier_raw.orders (
    order_id                TEXT,
    customer_id             TEXT,
    order_status            TEXT,
    channel                 TEXT,
    fulfillment             TEXT,
    order_purchase_ts       TIMESTAMP,
    order_approved_ts       TIMESTAMP,
    shipped_ts              TIMESTAMP,
    delivered_ts            TIMESTAMP,
    estimated_delivery_date DATE,
    promo_code              TEXT
);

DROP TABLE IF EXISTS laurier_raw.order_items;
CREATE TABLE laurier_raw.order_items (
    order_id        TEXT,
    item_seq        INTEGER,
    product_id      TEXT,
    seller_id       TEXT,
    quantity        INTEGER,
    unit_price      NUMERIC(10,2),
    freight_value   NUMERIC(10,2)
);

DROP TABLE IF EXISTS laurier_raw.payments;
CREATE TABLE laurier_raw.payments (
    order_id        TEXT,
    payment_seq     INTEGER,
    payment_type    TEXT,
    installments    INTEGER,
    payment_value   NUMERIC(10,2)
);

DROP TABLE IF EXISTS laurier_raw.reviews;
CREATE TABLE laurier_raw.reviews (
    review_id       TEXT,
    order_id        TEXT,
    review_score    INTEGER,
    review_comment  TEXT,
    review_ts       TIMESTAMP
);

-- Indexes that make the students' joins fast on Neon's free tier
CREATE INDEX IF NOT EXISTS ix_raw_orders_customer   ON laurier_raw.orders (customer_id);
CREATE INDEX IF NOT EXISTS ix_raw_orders_purchase   ON laurier_raw.orders (order_purchase_ts);
CREATE INDEX IF NOT EXISTS ix_raw_items_order       ON laurier_raw.order_items (order_id);
CREATE INDEX IF NOT EXISTS ix_raw_items_seller      ON laurier_raw.order_items (seller_id);
CREATE INDEX IF NOT EXISTS ix_raw_payments_order    ON laurier_raw.payments (order_id);
CREATE INDEX IF NOT EXISTS ix_raw_reviews_order     ON laurier_raw.reviews (order_id);

-- Read-only role for students (run once as the Neon owner; replace the password)
-- CREATE ROLE student_ro LOGIN PASSWORD 'change-me';
-- GRANT USAGE ON SCHEMA laurier_raw TO student_ro;
-- GRANT SELECT ON ALL TABLES IN SCHEMA laurier_raw TO student_ro;
-- ALTER DEFAULT PRIVILEGES IN SCHEMA laurier_raw GRANT SELECT ON TABLES TO student_ro;

-- Clean target schema (students build it in the stretch goal)
CREATE SCHEMA IF NOT EXISTS laurier;
