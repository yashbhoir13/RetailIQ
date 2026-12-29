# RetailIQ — Real-Time Retail Business Intelligence, Sales Analytics & Inventory Intelligence Platform

RetailIQ is a production-oriented, full-stack retail analytics platform that connects to real POS and e-commerce sources (**Square POS** and **Shopify GraphQL Admin API**), validates and ingests incoming webhook events durably, persists them in a normalized SQL database + star-schema analytical warehouse, computes cost-aware retail KPIs, trains evaluated demand/sales forecasting models, detects anomalies, generates human-approval reorder recommendations, and streams live updates to a 9-page React + TypeScript dashboard.

---

## Strict Data-Source Environment Policy

RetailIQ enforces **hard separation** between three environments across every table, API endpoint, analytics query, ML model, alert, and Power BI view (`data_environment` column + explicit filtering):

| Environment | Purpose | Default State |
| --- | --- | --- |
| **`production`** | Authorized live Square/Shopify store data | Empty until credentials are configured (`configuration_required`) |
| **`sandbox`** | Official provider test/development store data | Empty until sandbox credentials are configured |
| **`demo`** | Explicitly labelled synthetic, anonymized demonstration data | Pre-seeded for interactive exploration & pipeline testing |

> **Demo and sandbox records NEVER mix into production analytics.** RetailIQ never fabricates live external API responses or claims a disconnected store is connected.

---

## System Architecture

```mermaid
flowchart LR
    SQ[Square POS API & Webhooks] --> WH[FastAPI Webhook Receiver]
    SH[Shopify GraphQL Admin & Webhooks] --> WH
    DM[Demo Event Generator] --> WH
    WH -->|HMAC Check + Idempotency| Q[(webhook_events Durable Queue)]
    Q -. optional .-> RD[(Redis Streams)]
    Q --> WK[Async Ingestion Worker]
    WK --> OLTP[(PostgreSQL 16 OLTP — 17 Tables)]
    WK --> DW[(Star Schema — 4 Dims + 3 Facts)]
    WK --> WS[WebSocket / SSE Live Hub]
    OLTP --> AN[Pandas / NumPy / SQL Analytics]
    OLTP --> ML[Scikit-learn Forecasting & Anomaly]
    OLTP --> PBI[Power BI Analytical Views]
    WS --> UI[React + TypeScript + Recharts Dashboard]
    AN --> UI
    ML --> UI
```

---

## Technology Stack

- **Backend**: Python 3.10+, FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2, httpx, python-jose (JWT), bcrypt
- **Data & ML**: Pandas, NumPy, Scikit-learn (Ridge Regression, IsolationForest), Statsmodels, SQL
- **Database**: PostgreSQL 16 (production / Docker Compose) with SQLite fallback for local development & CI testing
- **Streaming**: Webhooks (HMAC-SHA256 verified), durable DB-backed queue, optional Redis Streams, WebSockets (`/ws/live`), Server-Sent Events (`/api/v1/stream`)
- **Frontend**: React 18, TypeScript, Vite, Tailwind CSS, Recharts, TanStack Query, Lucide Icons
- **BI**: Power BI star-schema views + DAX measure library
- **Testing**: Pytest (unit + E2E integration), Vitest + Testing Library
- **Deployment**: Docker & Docker Compose with health checks and persistent volumes

---

## Dashboard Pages (9 Modules)

1. **Executive Overview** — Live net revenue, orders today, AOV, units sold, cost-aware gross profit & coverage %, revenue trend, sales by category, recent transactions, data freshness, store statuses.
2. **Sales Intelligence** — Daily, hourly, weekly, and monthly trends, channel filter (`pos` / `online` / `mobile`), discounts, refunds, return rate, revenue by SKU.
3. **Inventory Intelligence** — Current stock, out-of-stock/low-stock/overstock/dead-stock tracking, turnover, cost vs retail valuation, `Reorder Point = Avg Daily Demand × Lead Time + Safety Stock` with editable supplier lead-time & service-level policies (human approval required).
4. **Product Intelligence** — Top/underperforming SKUs, category revenue vs profit, revenue contribution share, product lifecycle classification.
5. **Customer Intelligence** — New vs returning customers, repeat purchase rate, average spend/frequency, RFM segmentation (only shown when ≥ 10 active customers exist), anonymized customer references.
6. **Forecasting & ML** — Chronological holdout evaluation (no future leakage) comparing Seasonal Naive baseline vs Ridge lag/calendar model with MAE, RMSE, MAPE, 95% intervals, Isolation Forest anomalies, model monitoring registry, and explicit `insufficient_data` guardrails.
7. **Business Alerts** — Low-stock, stockout risk, revenue decline, sales anomaly, and sync alerts with acknowledge/resolve workflow.
8. **Data Sources & Monitoring** — Square & Shopify connection status, missing config keys, step-by-step OAuth/webhook setup instructions, manual sync controls, ingestion success rate, webhook audit log, and a `DEMO`-only synthetic event emitter.
9. **SQL Analytics Lab** — 7 documented, read-only, parameterized analytical queries executable against the selected environment.

---

## Quick Start

### Option A: Docker Compose (Recommended for PostgreSQL + Redis)
```bash
cp .env.example .env
# Edit .env with a strong SECRET_KEY and optional Square/Shopify credentials
docker compose up --build
```
- Frontend: `http://localhost:3000`
- Backend API & Swagger Docs: `http://localhost:8000/docs`
- Health Check: `http://localhost:8000/health`

### Option B: Local Development (No Docker Required)
```bash
# 1. Start FastAPI backend (uses SQLite fallback by default)
cd backend
pip install -r requirements.txt
set PYTHONPATH=.
uvicorn app.main:app --reload --port 8000

# 2. Start React frontend
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. Default local owner bootstrap credentials come from `.env` (`admin@retailiq.local` / `ChangeMe123!`). **Change these before any production deployment.**

---

## Connecting Live Retail Stores

- **Square POS**: See [docs/setup.md](docs/setup.md#square-pos-integration) (`SQUARE_ACCESS_TOKEN`, `SQUARE_LOCATION_ID`, `SQUARE_WEBHOOK_SIGNATURE_KEY`, `SQUARE_WEBHOOK_NOTIFICATION_URL`).
- **Shopify GraphQL Admin API**: See [docs/setup.md](docs/setup.md#shopify-integration) (`SHOPIFY_SHOP_DOMAIN`, `SHOPIFY_ACCESS_TOKEN`, `SHOPIFY_WEBHOOK_SECRET`).

Without credentials, connectors safely report `configuration_required` and never fabricate live data.

---

## Running Tests

```bash
# Backend unit + full E2E workflow tests
python -m pytest tests -v

# Frontend tests & production build
cd frontend
npm run test
npm run build
```

---

## Documentation Index

- [Architecture Overview](docs/architecture.md)
- [Database Schema & Star Schema](docs/database.md)
- [API Reference](docs/api.md)
- [Setup & Store Authorization Guide](docs/setup.md)
- [Power BI Integration Guide](docs/powerbi.md)
- [Power BI DAX Measures](powerbi/documentation/dax_measures.dax)
- [Analytical SQL Library](analytics/sql/retail_analytics_queries.sql)

---

## Known Limitations

- No live Square or Shopify credentials are bundled; live API connectivity must be verified after entering your own authorized merchant tokens.
- Docker and PostgreSQL are defined in `docker-compose.yml` and `database/schemas/postgres_schema.sql`; if running without Docker, SQLite is used for local dev/testing.
- Forecasting requires ≥ 28 consecutive days of historical orders; fewer days return an explicit `insufficient_data` state.
- Cost-derived profitability requires `unit_cost` on products/items; Square Catalog API does not expose COGS by default.
- Power BI Service scheduled refresh requires a Pro/PPU/Fabric license and an On-Premises Data Gateway (or cloud-hosted PostgreSQL with SSL).
- Redis Streams are optional; without `REDIS_URL`, durability relies on the transactional `webhook_events` database table.

## License

MIT — see [LICENSE](LICENSE).
