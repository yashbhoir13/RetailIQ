-- ============================================================
-- RetailIQ Power BI Analytical Views (PostgreSQL)
-- Strict separation: filter data_environment in Power BI
-- (Production views explicitly exclude demo and sandbox data!)
-- ============================================================

CREATE OR REPLACE VIEW vw_pbi_exec_sales_daily AS
SELECT
    d.full_date AS sale_date,
    d.year,
    d.quarter,
    d.month,
    d.month_name,
    d.week_of_year,
    d.day_name,
    d.is_weekend,
    s.store_key,
    s.store_name,
    s.provider,
    s.data_environment,
    s.currency,
    COUNT(DISTINCT f.order_id) AS order_count,
    SUM(f.quantity) AS units_sold,
    SUM(f.gross_amount) AS gross_sales,
    SUM(f.discount_amount) AS discounts,
    SUM(f.tax_amount) AS tax_amount,
    SUM(f.net_amount) AS net_revenue,
    SUM(CASE WHEN f.line_cost IS NOT NULL THEN f.line_cost ELSE 0 END) AS known_cogs,
    SUM(CASE WHEN f.line_cost IS NOT NULL THEN f.net_amount ELSE 0 END) AS cost_covered_revenue,
    SUM(CASE WHEN f.gross_profit IS NOT NULL THEN f.gross_profit ELSE NULL END) AS gross_profit
FROM fact_sales f
JOIN dim_date d ON f.date_key = d.date_key
JOIN dim_store s ON f.store_key = s.store_key
GROUP BY
    d.full_date, d.year, d.quarter, d.month, d.month_name,
    d.week_of_year, d.day_name, d.is_weekend,
    s.store_key, s.store_name, s.provider, s.data_environment, s.currency;

-- Production-only locked view for executive Power BI workspaces
CREATE OR REPLACE VIEW vw_pbi_production_sales_daily AS
SELECT *
FROM vw_pbi_exec_sales_daily
WHERE data_environment = 'production';

CREATE OR REPLACE VIEW vw_pbi_product_performance AS
SELECT
    p.product_key,
    p.sku,
    p.product_name,
    p.category_name,
    p.brand,
    p.unit_price,
    p.unit_cost,
    p.has_cost_data,
    s.store_key,
    s.store_name,
    s.data_environment,
    COALESCE(SUM(f.quantity), 0) AS units_sold,
    COALESCE(SUM(f.gross_amount), 0) AS gross_sales,
    COALESCE(SUM(f.net_amount), 0) AS net_revenue,
    SUM(f.line_cost) AS total_cost,
    SUM(f.gross_profit) AS gross_profit,
    CASE
        WHEN p.has_cost_data AND COALESCE(SUM(f.net_amount), 0) > 0
        THEN ROUND((SUM(f.gross_profit) / SUM(f.net_amount)) * 100.0, 2)
        ELSE NULL
    END AS gross_margin_pct
FROM dim_product p
JOIN dim_store s ON p.store_key = s.store_key
LEFT JOIN fact_sales f ON f.product_key = p.product_key
GROUP BY
    p.product_key, p.sku, p.product_name, p.category_name, p.brand,
    p.unit_price, p.unit_cost, p.has_cost_data,
    s.store_key, s.store_name, s.data_environment;

CREATE OR REPLACE VIEW vw_pbi_inventory_snapshot AS
SELECT
    i.store_id AS store_key,
    s.name AS store_name,
    s.data_environment,
    p.id AS product_key,
    p.sku,
    p.name AS product_name,
    COALESCE(c.name, 'Uncategorized') AS category_name,
    i.on_hand_qty,
    i.reserved_qty,
    i.available_qty,
    i.reorder_point,
    i.safety_stock,
    p.unit_price,
    p.unit_cost,
    CASE WHEN p.unit_cost IS NOT NULL THEN i.on_hand_qty * p.unit_cost ELSE NULL END AS inventory_value_at_cost,
    i.on_hand_qty * p.unit_price AS inventory_value_at_retail,
    CASE
        WHEN i.available_qty <= 0 THEN 'out_of_stock'
        WHEN i.available_qty <= i.reorder_point THEN 'low_stock'
        ELSE 'healthy'
    END AS stock_status,
    i.updated_at AS last_updated_at
FROM inventory i
JOIN stores s ON i.store_id = s.id
JOIN products p ON i.product_id = p.id
LEFT JOIN product_categories c ON p.category_id = c.id;

CREATE OR REPLACE VIEW vw_pbi_customer_metrics AS
SELECT
    c.id AS customer_key,
    c.customer_ref,
    c.display_label,
    c.region,
    c.segment,
    c.data_environment,
    s.id AS store_key,
    s.name AS store_name,
    COUNT(DISTINCT o.id) AS total_orders,
    COALESCE(SUM(o.net_amount), 0) AS total_spend,
    COALESCE(AVG(o.net_amount), 0) AS avg_order_value,
    MIN(o.event_time) AS first_order_at,
    MAX(o.event_time) AS last_order_at
FROM customers c
JOIN stores s ON c.store_id = s.id
LEFT JOIN orders o ON o.customer_id = c.id AND o.status IN ('completed', 'partially_refunded')
GROUP BY
    c.id, c.customer_ref, c.display_label, c.region, c.segment,
    c.data_environment, s.id, s.name;
