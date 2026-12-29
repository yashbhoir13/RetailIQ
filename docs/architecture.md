# RetailIQ Architecture

## Layers
1. **Connectors (`backend/app/integrations/`)**: Common `RetailConnector` ABC with `SquareConnector` (REST v2 + cursor pagination + HMAC-SHA256) and `ShopifyConnector` (GraphQL Admin API + cursor pagination + throttling retries + HMAC-SHA256).
2. **Ingestion Engine (`backend/app/ingestion/`)**:
   - Webhooks are authenticated via HMAC-SHA256 and immediately persisted to `webhook_events` with `(provider, data_environment, external_event_id)` uniqueness.
   - Dual timestamps tracked on every order/event: `event_time` (source timestamp) and `ingested_at` (receipt timestamp).
   - Asynchronous durable worker (`worker.py`) processes `pending` and retryable `failed` events with exponential backoff up to `INGESTION_MAX_RETRIES`, moving permanently failing records to `dead_letter`.
   - Optional Redis Streams bridge (`redis_stream.py`) publishes event metadata when `REDIS_URL` is configured.
3. **Storage (`backend/app/models/`, `database/`)**: 17 normalized OLTP tables + `audit_logs` + `model_registry` + 7 star-schema tables (`dim_date`, `dim_store`, `dim_product`, `dim_customer`, `fact_sales`, `fact_inventory_movements`, `fact_returns`).
4. **Analytics & ML (`backend/app/analytics/`, `backend/app/forecasting/`)**: Pandas/NumPy/SQL metrics, cost-aware profitability, RFM segmentation, chronological holdout forecasting (Seasonal Naive baseline vs Ridge lag model), Isolation Forest anomaly detection, and reorder point engine.
5. **Realtime (`backend/app/services/realtime.py`)**: WebSocket (`/ws/live`) and SSE (`/api/v1/stream`) hub broadcasting processed events to dashboards.
6. **Frontend (`frontend/`)**: React + TypeScript + Tailwind CSS + Recharts + TanStack Query across 9 enterprise BI pages with light/dark mode and strict environment switching.
7. **Security**: JWT HS256 auth, bcrypt hashing (12 rounds), RBAC (`owner`, `admin`, `analyst`, `viewer`), store-level isolation, audit logging, sliding-window rate limiter, security headers, CORS restrictions, and read-only allowlisted parameterized SQL Lab.
