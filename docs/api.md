# RetailIQ API Reference

Interactive OpenAPI documentation is served automatically at `/docs` and `/redoc`.

## Health & Realtime
- `GET /health` — Service, database dialect, connector config flags, realtime client count.
- `WS /ws/live` — Real-time event broadcast stream.
- `GET /api/v1/stream` — Server-Sent Events stream.

## Authentication
- `POST /api/v1/auth/login` — Exchange credentials for JWT Bearer token.
- `POST /api/v1/auth/register` — Register an `analyst` account.
- `GET /api/v1/auth/me` — Current authenticated user profile.

## Webhooks (HMAC-SHA256 Verified, Idempotent)
- `POST /api/v1/webhooks/square` — Receives `order.created`, `order.updated`, `inventory.count.updated`.
- `POST /api/v1/webhooks/shopify` — Receives `orders/create`, `orders/updated`, `inventory_levels/update`.

## Analytics (all accept `data_environment=demo|sandbox|production`)
- `GET /api/v1/analytics/overview?days=30`
- `GET /api/v1/analytics/sales?days=30&channel=all`
- `GET /api/v1/analytics/inventory?lookback_days=30`
- `PATCH /api/v1/inventory/{product_id}/policy` *(admin/owner)*
- `GET /api/v1/analytics/products?days=30`
- `GET /api/v1/analytics/customers?days=90`

## Forecasting & Anomalies
- `GET /api/v1/forecasting/sales?horizon_days=14`
- `POST /api/v1/forecasting/retrain?horizon_days=14` *(analyst+)*

## Alerts, Integrations, Demo & SQL Lab
- `GET /api/v1/alerts?status=all`
- `PATCH /api/v1/alerts/{alert_id}` *(analyst+)*
- `GET /api/v1/integrations/status`
- `POST /api/v1/integrations/{provider}/check` *(analyst+)*
- `POST /api/v1/integrations/{provider}/sync` *(admin/owner)*
- `POST /api/v1/ingestion/drain` *(analyst+)*
- `GET /api/v1/ingestion/logs`
- `POST /api/v1/demo/emit-order` *(analyst+, strictly scoped to `demo`)*
- `GET /api/v1/sql-lab/queries`
- `POST /api/v1/sql-lab/execute/{query_id}`
- `GET /api/v1/audit-logs` *(admin/owner)*
