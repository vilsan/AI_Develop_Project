-- =============================================================================
-- Place Laurier — Due-Diligence EDA SQL Queries (PostgreSQL / Neon)
-- Schema: laurier_raw
-- 420-977-VA · Sprint 1 · Data Analyst
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Query 1: Data-Quality Audit Summary (Duplicates & Impossible Values)
-- -----------------------------------------------------------------------------
SELECT 'orders_duplicate_rows' AS check_name,
       COUNT(*) - COUNT(DISTINCT (order_id, customer_id, order_status, order_purchase_ts)) AS affected_rows
FROM laurier_raw.orders
UNION ALL
SELECT 'order_items_price_99999',
       COUNT(*)
FROM (SELECT DISTINCT * FROM laurier_raw.order_items) i
WHERE unit_price >= 99999
UNION ALL
SELECT 'order_items_qty_zero',
       COUNT(*)
FROM (SELECT DISTINCT * FROM laurier_raw.order_items) i
WHERE quantity <= 0
UNION ALL
SELECT 'order_items_negative_freight',
       COUNT(*)
FROM (SELECT DISTINCT * FROM laurier_raw.order_items) i
WHERE freight_value < 0
UNION ALL
SELECT 'orders_delivered_before_shipped',
       COUNT(*)
FROM (SELECT DISTINCT * FROM laurier_raw.orders) o
WHERE delivered_ts IS NOT NULL AND shipped_ts IS NOT NULL AND delivered_ts < shipped_ts;

-- -----------------------------------------------------------------------------
-- Query 2: Monthly GMV, Order Volume, and AOV on Cleaned Non-Cancelled Orders (Q1)
-- -----------------------------------------------------------------------------
WITH clean_orders AS (
    SELECT DISTINCT *
    FROM laurier_raw.orders
    WHERE order_status NOT IN ('canceled', 'unavailable')
),
clean_items AS (
    SELECT i.order_id,
           i.item_seq,
           i.product_id,
           i.quantity,
           CASE WHEN i.unit_price >= 99999 THEN p.list_price ELSE i.unit_price END AS unit_price,
           ABS(i.freight_value) AS freight_value
    FROM (SELECT DISTINCT * FROM laurier_raw.order_items) i
    JOIN laurier_raw.products p USING (product_id)
    WHERE i.quantity > 0
)
SELECT DATE_TRUNC('month', o.order_purchase_ts)::date AS order_month,
       COUNT(DISTINCT o.order_id) AS valid_orders,
       ROUND(SUM(ci.unit_price * ci.quantity + ci.freight_value), 2) AS gmv,
       ROUND(SUM(ci.unit_price * ci.quantity + ci.freight_value) / COUNT(DISTINCT o.order_id), 2) AS aov
FROM clean_orders o
JOIN clean_items ci USING (order_id)
GROUP BY 1
ORDER BY 1;

-- -----------------------------------------------------------------------------
-- Query 3: Revenue & Active Customers by Québec Region (Q4)
-- -----------------------------------------------------------------------------
WITH clean_orders AS (
    SELECT DISTINCT *
    FROM laurier_raw.orders
    WHERE order_status NOT IN ('canceled', 'unavailable')
),
clean_items AS (
    SELECT i.order_id,
           SUM((CASE WHEN i.unit_price >= 99999 THEN p.list_price ELSE i.unit_price END) * i.quantity
               + ABS(i.freight_value)) AS order_value
    FROM (SELECT DISTINCT * FROM laurier_raw.order_items) i
    JOIN laurier_raw.products p USING (product_id)
    WHERE i.quantity > 0
    GROUP BY 1
)
SELECT c.region,
       COUNT(DISTINCT o.customer_id) AS active_customers,
       COUNT(DISTINCT o.order_id) AS valid_orders,
       ROUND(SUM(ci.order_value), 2) AS gmv,
       ROUND(SUM(ci.order_value) / COUNT(DISTINCT o.customer_id), 2) AS rev_per_customer
FROM clean_orders o
JOIN clean_items ci USING (order_id)
JOIN laurier_raw.customers c USING (customer_id)
GROUP BY 1
ORDER BY gmv DESC;

-- -----------------------------------------------------------------------------
-- Query 4: Repeat Purchase Rate — BIENVENUE10 vs Organic Acquisition (Q7)
-- -----------------------------------------------------------------------------
WITH clean_orders AS (
    SELECT DISTINCT order_id, customer_id, order_purchase_ts, promo_code
    FROM laurier_raw.orders
    WHERE order_status NOT IN ('canceled', 'unavailable')
),
ranked AS (
    SELECT customer_id,
           promo_code,
           ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY order_purchase_ts) AS order_rank,
           COUNT(*) OVER (PARTITION BY customer_id) AS total_orders
    FROM clean_orders
)
SELECT (promo_code = 'BIENVENUE10') AS acquired_with_bienvenue10,
       COUNT(*) AS customers,
       SUM((total_orders >= 2)::int) AS repeat_customers,
       ROUND(100.0 * AVG((total_orders >= 2)::int), 2) AS repeat_rate_pct
FROM ranked
WHERE order_rank = 1
GROUP BY 1
ORDER BY 1 DESC;

-- -----------------------------------------------------------------------------
-- Query 5: Delivery Time & On-Time Rate by Region (Q12)
-- -----------------------------------------------------------------------------
WITH delivered AS (
    SELECT DISTINCT order_id, customer_id, order_purchase_ts, shipped_ts, delivered_ts, estimated_delivery_date
    FROM laurier_raw.orders
    WHERE delivered_ts IS NOT NULL
      AND (shipped_ts IS NULL OR delivered_ts >= shipped_ts)
)
SELECT c.region,
       COUNT(*) AS delivered_orders,
       ROUND(AVG(EXTRACT(EPOCH FROM (d.delivered_ts - d.order_purchase_ts)) / 86400.0)::numeric, 2) AS mean_delivery_days,
       ROUND(100.0 * AVG((d.delivered_ts::date <= d.estimated_delivery_date)::int), 2) AS on_time_pct
FROM delivered d
JOIN laurier_raw.customers c USING (customer_id)
GROUP BY 1
ORDER BY on_time_pct ASC;

-- -----------------------------------------------------------------------------
-- Query 6: Simpson's Paradox — Fulfilment Speed Overall vs Within Region (Q14)
-- -----------------------------------------------------------------------------
WITH delivered AS (
    SELECT DISTINCT order_id, customer_id, fulfillment, order_purchase_ts, shipped_ts, delivered_ts
    FROM laurier_raw.orders
    WHERE delivered_ts IS NOT NULL
      AND (shipped_ts IS NULL OR delivered_ts >= shipped_ts)
)
SELECT COALESCE(c.region, 'ALL REGIONS (OVERALL)') AS region,
       d.fulfillment,
       COUNT(*) AS orders,
       ROUND(AVG(EXTRACT(EPOCH FROM (d.delivered_ts - d.order_purchase_ts)) / 86400.0)::numeric, 2) AS mean_days
FROM delivered d
JOIN laurier_raw.customers c USING (customer_id)
GROUP BY GROUPING SETS ((d.fulfillment), (c.region, d.fulfillment))
ORDER BY region, d.fulfillment;

-- -----------------------------------------------------------------------------
-- Query 7: Cancellation Risk by Approval Delay (>48h vs <=48h) (Q16)
-- -----------------------------------------------------------------------------
WITH dedup_orders AS (
    SELECT DISTINCT * FROM laurier_raw.orders
)
SELECT (EXTRACT(EPOCH FROM (order_approved_ts - order_purchase_ts)) / 3600.0 > 48) AS approval_over_48h,
       COUNT(*) AS total_orders,
       SUM((order_status IN ('canceled', 'unavailable'))::int) AS canceled_orders,
       ROUND(100.0 * AVG((order_status IN ('canceled', 'unavailable'))::int), 2) AS cancel_rate_pct
FROM dedup_orders
WHERE order_approved_ts IS NOT NULL
GROUP BY 1
ORDER BY 1;

-- -----------------------------------------------------------------------------
-- Query 8: Payment Mix and BNPL Minimum Basket Eligibility Check (Q17–Q18)
-- -----------------------------------------------------------------------------
WITH clean_orders AS (
    SELECT DISTINCT order_id
    FROM laurier_raw.orders
    WHERE order_status NOT IN ('canceled', 'unavailable')
),
order_vals AS (
    SELECT i.order_id,
           SUM((CASE WHEN i.unit_price >= 99999 THEN p.list_price ELSE i.unit_price END) * i.quantity
               + ABS(i.freight_value)) AS order_value
    FROM (SELECT DISTINCT * FROM laurier_raw.order_items) i
    JOIN laurier_raw.products p USING (product_id)
    WHERE i.quantity > 0
    GROUP BY 1
),
main_pay AS (
    SELECT DISTINCT ON (order_id) order_id, payment_type
    FROM laurier_raw.payments
    ORDER BY order_id, payment_value DESC
)
SELECT mp.payment_type,
       COUNT(*) AS orders,
       ROUND(MIN(ov.order_value)::numeric, 2) AS min_order_value,
       ROUND(AVG(ov.order_value)::numeric, 2) AS mean_order_value,
       ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY ov.order_value)::numeric, 2) AS median_order_value
FROM clean_orders o
JOIN order_vals ov USING (order_id)
JOIN main_pay mp USING (order_id)
GROUP BY 1
ORDER BY orders DESC;
