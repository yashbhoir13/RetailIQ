# RetailIQ Database Design

Primary production database: **PostgreSQL 16** (`database/schemas/postgres_schema.sql`).
Migrations: **Alembic** (`database/migrations/versions/0001_initial_retailiq.py`).

## 17 Normalized OLTP Tables
1. `stores` — Merchant locations, provider, timezone, currency, `data_environment`, connection status.
2. `users` — Authenticated users, bcrypt `password_hash`, RBAC `role`, `store_ids` scope.
3. `product_categories` — Hierarchical store categories.
4. `products` — Catalog SKUs, `unit_price`, nullable `unit_cost`, supplier `lead_time_days`, `safety_stock_service_level`.
5. `customers` — Pseudonymous `customer_ref`, SHA-256 `email_hash`, region, first/last order timestamps.
6. `orders` — Order headers with `event_time` + `ingested_at`, gross/discount/tax/refund/net totals.
7. `order_items` — Line items with sale-time `unit_cost` snapshot for accurate historical profit.
8. `inventory` — Current `on_hand_qty`, `reserved_qty`, `available_qty`, `reorder_point`, `safety_stock`.
9. `inventory_movements` — Immutable ledger of `sale`, `restock`, `return`, `adjustment`, `count_sync`.
10. `payments` — Captured/voided tenders linked to orders.
11. `returns` — Refund and restock records.
12. `webhook_events` — Durable raw audit log + idempotency queue (`unique(provider, data_environment, external_event_id)`).
13. `ingestion_logs` — Operational logs with duration, record count, level, details.
14. `data_sync_status` — Per-store per-resource cursors, last success, error count.
15. `demand_forecasts` — Persisted forecasts with confidence intervals and evaluation metrics.
16. `business_alerts` — Deduplicated alerts (`open` / `acknowledged` / `resolved`).
17. `daily_sales_summary` — Transaction-safe daily roll-up table per store and environment.

Supporting tables: `model_registry` (ML versioning & monitoring) and `audit_logs` (security audit trail).

## 7 Star-Schema Warehouse Tables
- **Dimensions**: `dim_date`, `dim_store`, `dim_product`, `dim_customer`
- **Facts**: `fact_sales`, `fact_inventory_movements`, `fact_returns`

## Power BI Views (`database/schemas/powerbi_views.sql`)
- `vw_pbi_exec_sales_daily`
- `vw_pbi_production_sales_daily` (locked to `data_environment = 'production'`)
- `vw_pbi_product_performance`
- `vw_pbi_inventory_snapshot`
- `vw_pbi_customer_metrics`
