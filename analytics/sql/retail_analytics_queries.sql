-- ============================================================
-- RetailIQ Analytical SQL Library
-- Works with minor dialect notes on PostgreSQL 16 & SQLite 3.x
-- Always filter by data_environment to prevent mixing Demo/Sandbox/Production.
-- ============================================================

-- 1. Monthly Revenue Trend
-- Parameter: :env ('production' | 'sandbox' | 'demo')
SELECT
    SUBSTR(CAST(event_time AS TEXT), 1, 7) AS month,
    COUNT(DISTINCT id) AS orders,
    SUM(total_units) AS units_sold,
    ROUND(SUM(gross_amount), 2) AS gross_sales,
    ROUND(SUM(discount_amount), 2) AS discounts,
    ROUND(SUM(refund_amount), 2) AS refunds,
    ROUND(SUM(net_amount), 2) AS net_revenue
FROM orders
WHERE data_environment = :env
  AND status IN ('completed', 'partially_refunded')
GROUP BY SUBSTR(CAST(event_time AS TEXT), 1, 7)
ORDER BY month DESC;

-- 2. Top 10 Products by Net Revenue
SELECT
    oi.sku,
    oi.product_name,
    COALESCE(oi.category_name, 'Uncategorized') AS category,
    SUM(oi.quantity) AS units_sold,
    ROUND(SUM(oi.line_net), 2) AS net_revenue,
    ROUND(SUM(oi.line_cost), 2) AS known_cost,
    CASE
        WHEN COUNT(oi.line_cost) = COUNT(*) AND SUM(oi.line_net) > 0
        THEN ROUND(((SUM(oi.line_net) - SUM(oi.line_cost)) / SUM(oi.line_net)) * 100.0, 2)
        ELSE NULL
    END AS gross_margin_pct
FROM order_items oi
JOIN orders o ON o.id = oi.order_id
WHERE oi.data_environment = :env
  AND o.status IN ('completed', 'partially_refunded')
GROUP BY oi.sku, oi.product_name, COALESCE(oi.category_name, 'Uncategorized')
ORDER BY net_revenue DESC
LIMIT 10;

-- 3. Category Performance
SELECT
    COALESCE(oi.category_name, 'Uncategorized') AS category,
    COUNT(DISTINCT oi.order_id) AS orders,
    SUM(oi.quantity) AS units_sold,
    ROUND(SUM(oi.line_net), 2) AS net_revenue,
    ROUND(SUM(oi.discount_amount), 2) AS total_discounts
FROM order_items oi
JOIN orders o ON o.id = oi.order_id
WHERE oi.data_environment = :env
  AND o.status IN ('completed', 'partially_refunded')
GROUP BY COALESCE(oi.category_name, 'Uncategorized')
ORDER BY net_revenue DESC;

-- 4. Repeat Customers Summary
SELECT
    c.customer_ref,
    c.display_label,
    c.region,
    COUNT(o.id) AS order_count,
    ROUND(SUM(o.net_amount), 2) AS lifetime_spend,
    ROUND(AVG(o.net_amount), 2) AS avg_order_value,
    MIN(o.event_time) AS first_order_at,
    MAX(o.event_time) AS last_order_at
FROM customers c
JOIN orders o ON o.customer_id = c.id
WHERE c.data_environment = :env
  AND o.status IN ('completed', 'partially_refunded')
GROUP BY c.customer_ref, c.display_label, c.region
HAVING COUNT(o.id) >= 2
ORDER BY lifetime_spend DESC
LIMIT 25;

-- 5. Inventory Turnover (units sold vs current on-hand)
SELECT
    p.sku,
    p.name AS product_name,
    COALESCE(pc.name, 'Uncategorized') AS category,
    i.on_hand_qty,
    i.available_qty,
    COALESCE(s.units_sold, 0) AS units_sold_period,
    ROUND(
        CASE WHEN i.on_hand_qty > 0 THEN CAST(COALESCE(s.units_sold, 0) AS REAL) / i.on_hand_qty ELSE 0 END,
        2
    ) AS turnover_ratio
FROM inventory i
JOIN products p ON p.id = i.product_id
LEFT JOIN product_categories pc ON pc.id = p.category_id
LEFT JOIN (
    SELECT oi.product_id, SUM(oi.quantity) AS units_sold
    FROM order_items oi
    JOIN orders o ON o.id = oi.order_id
    WHERE oi.data_environment = :env
      AND o.status IN ('completed', 'partially_refunded')
    GROUP BY oi.product_id
) s ON s.product_id = p.id
WHERE i.data_environment = :env
ORDER BY turnover_ratio DESC;

-- 6. Low-Stock & Out-of-Stock Products
SELECT
    st.name AS store_name,
    p.sku,
    p.name AS product_name,
    i.available_qty,
    i.reorder_point,
    i.safety_stock,
    p.lead_time_days,
    CASE
        WHEN i.available_qty <= 0 THEN 'OUT_OF_STOCK'
        WHEN i.available_qty <= i.reorder_point THEN 'REORDER_NOW'
        ELSE 'HEALTHY'
    END AS stock_status
FROM inventory i
JOIN products p ON p.id = i.product_id
JOIN stores st ON st.id = i.store_id
WHERE i.data_environment = :env
  AND i.available_qty <= i.reorder_point
ORDER BY i.available_qty ASC;

-- 7. Store Comparisons
SELECT
    st.name AS store_name,
    st.provider,
    st.city,
    st.connection_status,
    COUNT(DISTINCT o.id) AS orders,
    COALESCE(SUM(o.total_units), 0) AS units_sold,
    ROUND(COALESCE(SUM(o.net_amount), 0), 2) AS net_revenue,
    ROUND(COALESCE(AVG(o.net_amount), 0), 2) AS avg_order_value
FROM stores st
LEFT JOIN orders o
    ON o.store_id = st.id
    AND o.status IN ('completed', 'partially_refunded')
WHERE st.data_environment = :env
GROUP BY st.id, st.name, st.provider, st.city, st.connection_status
ORDER BY net_revenue DESC;
