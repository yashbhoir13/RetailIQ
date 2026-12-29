-- ============================================================
-- RetailIQ PostgreSQL 16 Production Schema
-- 17 Normalized OLTP Tables + Supporting Audit/ML Tables
-- + 7 Star-Schema Warehouse Tables
-- Strict separation via data_environment ('production'|'sandbox'|'demo')
-- ============================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. stores
CREATE TABLE IF NOT EXISTS stores (
    id                  VARCHAR(36) PRIMARY KEY,
    name                VARCHAR(160) NOT NULL,
    provider            VARCHAR(40) NOT NULL DEFAULT 'demo',
    external_store_id   VARCHAR(120),
    data_environment    VARCHAR(20) NOT NULL DEFAULT 'demo'
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    currency            CHAR(3) NOT NULL DEFAULT 'USD',
    timezone            VARCHAR(64) NOT NULL DEFAULT 'UTC',
    country             VARCHAR(64),
    city                VARCHAR(100),
    connection_status   VARCHAR(40) NOT NULL DEFAULT 'configuration_required',
    config_metadata     JSONB,
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_store_ext UNIQUE (provider, external_store_id, data_environment)
);
CREATE INDEX IF NOT EXISTS ix_stores_env_provider ON stores (data_environment, provider);

-- 2. users
CREATE TABLE IF NOT EXISTS users (
    id              VARCHAR(36) PRIMARY KEY,
    email           VARCHAR(255) NOT NULL UNIQUE,
    full_name       VARCHAR(160) NOT NULL,
    password_hash   VARCHAR(255) NOT NULL,
    role            VARCHAR(20) NOT NULL DEFAULT 'analyst'
        CHECK (role IN ('owner', 'admin', 'analyst', 'viewer')),
    store_ids       JSONB,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    last_login_at   TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 3. product_categories
CREATE TABLE IF NOT EXISTS product_categories (
    id                      VARCHAR(36) PRIMARY KEY,
    store_id                VARCHAR(36) NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    data_environment        VARCHAR(20) NOT NULL DEFAULT 'demo'
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    external_category_id    VARCHAR(120),
    name                    VARCHAR(120) NOT NULL,
    parent_id               VARCHAR(36) REFERENCES product_categories(id) ON DELETE SET NULL,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_category_store_name UNIQUE (store_id, name)
);

-- 4. products
CREATE TABLE IF NOT EXISTS products (
    id                          VARCHAR(36) PRIMARY KEY,
    store_id                    VARCHAR(36) NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    category_id                 VARCHAR(36) REFERENCES product_categories(id) ON DELETE SET NULL,
    data_environment            VARCHAR(20) NOT NULL DEFAULT 'demo'
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    external_product_id         VARCHAR(120),
    external_variant_id         VARCHAR(120),
    sku                         VARCHAR(100) NOT NULL,
    name                        VARCHAR(220) NOT NULL,
    brand                       VARCHAR(120),
    unit_price                  NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    unit_cost                   NUMERIC(12, 2), -- Nullable: never assume or fabricate COGS
    currency                    CHAR(3) NOT NULL DEFAULT 'USD',
    lead_time_days              INTEGER NOT NULL DEFAULT 7,
    safety_stock_service_level  DOUBLE PRECISION NOT NULL DEFAULT 0.95,
    min_reorder_qty             INTEGER NOT NULL DEFAULT 5,
    is_active                   BOOLEAN NOT NULL DEFAULT TRUE,
    launched_at                 TIMESTAMPTZ,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_product_store_sku UNIQUE (store_id, sku)
);
CREATE INDEX IF NOT EXISTS ix_products_env_store ON products (data_environment, store_id);

-- 5. customers
CREATE TABLE IF NOT EXISTS customers (
    id                      VARCHAR(36) PRIMARY KEY,
    store_id                VARCHAR(36) NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    data_environment        VARCHAR(20) NOT NULL DEFAULT 'demo'
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    external_customer_id    VARCHAR(120),
    customer_ref            VARCHAR(64) NOT NULL,
    email_hash              VARCHAR(64),
    display_label           VARCHAR(120) NOT NULL,
    segment                 VARCHAR(50),
    region                  VARCHAR(100),
    is_anonymized           BOOLEAN NOT NULL DEFAULT TRUE,
    first_order_at          TIMESTAMPTZ,
    last_order_at           TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_customer_store_ref UNIQUE (store_id, customer_ref)
);

-- 6. orders
CREATE TABLE IF NOT EXISTS orders (
    id                  VARCHAR(36) PRIMARY KEY,
    store_id            VARCHAR(36) NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    customer_id         VARCHAR(36) REFERENCES customers(id) ON DELETE SET NULL,
    data_environment    VARCHAR(20) NOT NULL DEFAULT 'demo'
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    provider            VARCHAR(40) NOT NULL DEFAULT 'demo',
    external_order_id   VARCHAR(140) NOT NULL,
    order_number        VARCHAR(80),
    status              VARCHAR(40) NOT NULL DEFAULT 'completed',
    channel             VARCHAR(40) NOT NULL DEFAULT 'pos',
    currency            CHAR(3) NOT NULL DEFAULT 'USD',
    gross_amount        NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    discount_amount     NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    tax_amount          NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    refund_amount       NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    net_amount          NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    total_units         INTEGER NOT NULL DEFAULT 0,
    event_time          TIMESTAMPTZ NOT NULL,
    ingested_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_order_store_ext UNIQUE (store_id, external_order_id)
);
CREATE INDEX IF NOT EXISTS ix_orders_env_event_time ON orders (data_environment, event_time);
CREATE INDEX IF NOT EXISTS ix_orders_store_event_time ON orders (store_id, event_time);

-- 7. order_items
CREATE TABLE IF NOT EXISTS order_items (
    id                  VARCHAR(36) PRIMARY KEY,
    order_id            VARCHAR(36) NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id          VARCHAR(36) REFERENCES products(id) ON DELETE SET NULL,
    store_id            VARCHAR(36) NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    data_environment    VARCHAR(20) NOT NULL DEFAULT 'demo'
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    sku                 VARCHAR(100) NOT NULL,
    product_name        VARCHAR(220) NOT NULL,
    category_name       VARCHAR(120),
    quantity            INTEGER NOT NULL DEFAULT 1,
    unit_price          NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    unit_cost           NUMERIC(12, 2),
    discount_amount     NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    tax_amount          NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    line_gross          NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    line_net            NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    line_cost           NUMERIC(14, 2)
);
CREATE INDEX IF NOT EXISTS ix_order_items_order_product ON order_items (order_id, product_id);

-- 8. inventory
CREATE TABLE IF NOT EXISTS inventory (
    id                  VARCHAR(36) PRIMARY KEY,
    store_id            VARCHAR(36) NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    product_id          VARCHAR(36) NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    data_environment    VARCHAR(20) NOT NULL DEFAULT 'demo'
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    on_hand_qty         INTEGER NOT NULL DEFAULT 0,
    reserved_qty        INTEGER NOT NULL DEFAULT 0,
    available_qty       INTEGER NOT NULL DEFAULT 0,
    reorder_point       INTEGER NOT NULL DEFAULT 10,
    safety_stock        INTEGER NOT NULL DEFAULT 5,
    last_event_time     TIMESTAMPTZ,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_inventory_store_product UNIQUE (store_id, product_id)
);

-- 9. inventory_movements
CREATE TABLE IF NOT EXISTS inventory_movements (
    id                  VARCHAR(36) PRIMARY KEY,
    store_id            VARCHAR(36) NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    product_id          VARCHAR(36) NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    data_environment    VARCHAR(20) NOT NULL DEFAULT 'demo'
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    movement_type       VARCHAR(40) NOT NULL,
    quantity_delta      INTEGER NOT NULL,
    quantity_after      INTEGER NOT NULL,
    reference_type      VARCHAR(40),
    reference_id        VARCHAR(140),
    external_event_id   VARCHAR(140),
    notes               TEXT,
    event_time          TIMESTAMPTZ NOT NULL,
    ingested_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_inv_mov_env_event_time ON inventory_movements (data_environment, event_time);

-- 10. payments
CREATE TABLE IF NOT EXISTS payments (
    id                      VARCHAR(36) PRIMARY KEY,
    order_id                VARCHAR(36) NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    store_id                VARCHAR(36) NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    data_environment        VARCHAR(20) NOT NULL DEFAULT 'demo'
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    external_payment_id     VARCHAR(140) NOT NULL,
    payment_method          VARCHAR(40) NOT NULL DEFAULT 'card',
    status                  VARCHAR(30) NOT NULL DEFAULT 'captured',
    amount                  NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    currency                CHAR(3) NOT NULL DEFAULT 'USD',
    event_time              TIMESTAMPTZ NOT NULL,
    ingested_at             TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_payment_store_ext UNIQUE (store_id, external_payment_id)
);

-- 11. returns
CREATE TABLE IF NOT EXISTS returns (
    id                      VARCHAR(36) PRIMARY KEY,
    order_id                VARCHAR(36) NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    order_item_id           VARCHAR(36) REFERENCES order_items(id) ON DELETE SET NULL,
    product_id              VARCHAR(36) REFERENCES products(id) ON DELETE SET NULL,
    store_id                VARCHAR(36) NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    data_environment        VARCHAR(20) NOT NULL DEFAULT 'demo'
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    external_return_id      VARCHAR(140) NOT NULL,
    quantity_returned       INTEGER NOT NULL DEFAULT 1,
    refund_amount           NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    reason                  VARCHAR(200),
    restocked               BOOLEAN NOT NULL DEFAULT TRUE,
    event_time              TIMESTAMPTZ NOT NULL,
    ingested_at             TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_return_store_ext UNIQUE (store_id, external_return_id)
);

-- 12. webhook_events
CREATE TABLE IF NOT EXISTS webhook_events (
    id                  VARCHAR(36) PRIMARY KEY,
    store_id            VARCHAR(36) REFERENCES stores(id) ON DELETE SET NULL,
    data_environment    VARCHAR(20) NOT NULL DEFAULT 'demo'
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    provider            VARCHAR(40) NOT NULL,
    topic               VARCHAR(120) NOT NULL,
    external_event_id   VARCHAR(180) NOT NULL,
    signature_valid     BOOLEAN NOT NULL DEFAULT FALSE,
    payload_hash        VARCHAR(64) NOT NULL,
    raw_payload         JSONB NOT NULL,
    status              VARCHAR(30) NOT NULL DEFAULT 'pending',
    retry_count         INTEGER NOT NULL DEFAULT 0,
    next_retry_at       TIMESTAMPTZ,
    error_message       TEXT,
    event_time          TIMESTAMPTZ NOT NULL,
    ingested_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    processed_at        TIMESTAMPTZ,
    CONSTRAINT uq_webhook_idempotency UNIQUE (provider, data_environment, external_event_id)
);
CREATE INDEX IF NOT EXISTS ix_webhook_status_next_retry ON webhook_events (status, next_retry_at);

-- 13. ingestion_logs
CREATE TABLE IF NOT EXISTS ingestion_logs (
    id                  VARCHAR(36) PRIMARY KEY,
    store_id            VARCHAR(36) REFERENCES stores(id) ON DELETE SET NULL,
    webhook_event_id    VARCHAR(36) REFERENCES webhook_events(id) ON DELETE SET NULL,
    data_environment    VARCHAR(20) NOT NULL DEFAULT 'demo'
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    provider            VARCHAR(40) NOT NULL,
    operation           VARCHAR(80) NOT NULL,
    level               VARCHAR(20) NOT NULL DEFAULT 'INFO',
    message             TEXT NOT NULL,
    records_processed   INTEGER NOT NULL DEFAULT 0,
    duration_ms         INTEGER,
    details             JSONB,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 14. data_sync_status
CREATE TABLE IF NOT EXISTS data_sync_status (
    id                          VARCHAR(36) PRIMARY KEY,
    store_id                    VARCHAR(36) NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    data_environment            VARCHAR(20) NOT NULL DEFAULT 'demo'
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    provider                    VARCHAR(40) NOT NULL,
    resource_type               VARCHAR(50) NOT NULL,
    status                      VARCHAR(40) NOT NULL DEFAULT 'idle',
    last_successful_sync_at     TIMESTAMPTZ,
    last_event_received_at      TIMESTAMPTZ,
    last_attempt_at             TIMESTAMPTZ,
    cursor                      VARCHAR(255),
    records_synced              INTEGER NOT NULL DEFAULT 0,
    error_count                 INTEGER NOT NULL DEFAULT 0,
    last_error                  TEXT,
    updated_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_sync_store_resource UNIQUE (store_id, resource_type)
);

-- 15. demand_forecasts
CREATE TABLE IF NOT EXISTS demand_forecasts (
    id                  VARCHAR(36) PRIMARY KEY,
    store_id            VARCHAR(36) REFERENCES stores(id) ON DELETE CASCADE,
    product_id          VARCHAR(36) REFERENCES products(id) ON DELETE CASCADE,
    data_environment    VARCHAR(20) NOT NULL DEFAULT 'demo'
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    forecast_type       VARCHAR(40) NOT NULL,
    model_name          VARCHAR(80) NOT NULL,
    model_version       VARCHAR(40) NOT NULL,
    forecast_date       DATE NOT NULL,
    predicted_value     DOUBLE PRECISION NOT NULL,
    lower_bound         DOUBLE PRECISION NOT NULL,
    upper_bound         DOUBLE PRECISION NOT NULL,
    mae                 DOUBLE PRECISION,
    rmse                DOUBLE PRECISION,
    mape                DOUBLE PRECISION,
    training_start_date DATE,
    training_end_date   DATE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 16. business_alerts
CREATE TABLE IF NOT EXISTS business_alerts (
    id                  VARCHAR(36) PRIMARY KEY,
    store_id            VARCHAR(36) REFERENCES stores(id) ON DELETE CASCADE,
    product_id          VARCHAR(36) REFERENCES products(id) ON DELETE SET NULL,
    data_environment    VARCHAR(20) NOT NULL DEFAULT 'demo'
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    alert_type          VARCHAR(60) NOT NULL,
    severity            VARCHAR(20) NOT NULL DEFAULT 'warning',
    title               VARCHAR(200) NOT NULL,
    message             TEXT NOT NULL,
    dedup_key           VARCHAR(180),
    alert_metadata      JSONB,
    status              VARCHAR(20) NOT NULL DEFAULT 'open',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    acknowledged_at     TIMESTAMPTZ,
    resolved_at         TIMESTAMPTZ
);

-- 17. daily_sales_summary
CREATE TABLE IF NOT EXISTS daily_sales_summary (
    id                      VARCHAR(36) PRIMARY KEY,
    store_id                VARCHAR(36) NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    data_environment        VARCHAR(20) NOT NULL DEFAULT 'demo'
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    summary_date            DATE NOT NULL,
    order_count             INTEGER NOT NULL DEFAULT 0,
    units_sold              INTEGER NOT NULL DEFAULT 0,
    gross_sales             NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    discounts               NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    tax                     NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    refunds                 NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    net_revenue             NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    known_cogs              NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    cost_covered_revenue    NUMERIC(14, 2) NOT NULL DEFAULT 0.00,
    gross_profit            NUMERIC(14, 2),
    unique_customers        INTEGER NOT NULL DEFAULT 0,
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_daily_summary UNIQUE (store_id, summary_date, data_environment)
);

-- Supporting: model_registry & audit_logs
CREATE TABLE IF NOT EXISTS model_registry (
    id                  VARCHAR(36) PRIMARY KEY,
    data_environment    VARCHAR(20) NOT NULL DEFAULT 'demo'
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    store_id            VARCHAR(36) REFERENCES stores(id) ON DELETE CASCADE,
    model_task          VARCHAR(60) NOT NULL,
    model_name          VARCHAR(80) NOT NULL,
    model_version       VARCHAR(40) NOT NULL,
    training_start_date DATE,
    training_end_date   DATE,
    training_rows       INTEGER NOT NULL DEFAULT 0,
    mae                 DOUBLE PRECISION,
    rmse                DOUBLE PRECISION,
    mape                DOUBLE PRECISION,
    baseline_mae        DOUBLE PRECISION,
    metrics_json        JSONB,
    status              VARCHAR(30) NOT NULL DEFAULT 'active',
    trained_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id              VARCHAR(36) PRIMARY KEY,
    user_id         VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL,
    user_email      VARCHAR(255),
    action          VARCHAR(120) NOT NULL,
    resource_type   VARCHAR(60) NOT NULL,
    resource_id     VARCHAR(120),
    ip_address      VARCHAR(64),
    details         JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================
-- Star-Schema Analytical Layer (7 Warehouse Tables)
-- ============================================================

CREATE TABLE IF NOT EXISTS dim_date (
    date_key        INTEGER PRIMARY KEY,
    full_date       DATE NOT NULL UNIQUE,
    year            INTEGER NOT NULL,
    quarter         INTEGER NOT NULL,
    month           INTEGER NOT NULL,
    month_name      VARCHAR(20) NOT NULL,
    week_of_year    INTEGER NOT NULL,
    day_of_month    INTEGER NOT NULL,
    day_of_week     INTEGER NOT NULL,
    day_name        VARCHAR(20) NOT NULL,
    is_weekend      BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS dim_store (
    store_key           VARCHAR(36) PRIMARY KEY,
    store_name          VARCHAR(160) NOT NULL,
    provider            VARCHAR(40) NOT NULL,
    data_environment    VARCHAR(20) NOT NULL
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    currency            CHAR(3) NOT NULL DEFAULT 'USD',
    timezone            VARCHAR(64) NOT NULL DEFAULT 'UTC',
    country             VARCHAR(64),
    city                VARCHAR(100),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS dim_product (
    product_key         VARCHAR(36) PRIMARY KEY,
    store_key           VARCHAR(36) NOT NULL REFERENCES dim_store(store_key) ON DELETE CASCADE,
    data_environment    VARCHAR(20) NOT NULL
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    sku                 VARCHAR(100) NOT NULL,
    product_name        VARCHAR(220) NOT NULL,
    category_name       VARCHAR(120) NOT NULL DEFAULT 'Uncategorized',
    brand               VARCHAR(120),
    unit_price          NUMERIC(12, 2) NOT NULL DEFAULT 0.00,
    unit_cost           NUMERIC(12, 2),
    has_cost_data       BOOLEAN NOT NULL DEFAULT FALSE,
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS dim_customer (
    customer_key        VARCHAR(36) PRIMARY KEY,
    store_key           VARCHAR(36) NOT NULL REFERENCES dim_store(store_key) ON DELETE CASCADE,
    data_environment    VARCHAR(20) NOT NULL
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    customer_ref        VARCHAR(64) NOT NULL,
    display_label       VARCHAR(120) NOT NULL,
    segment             VARCHAR(50),
    region              VARCHAR(100),
    first_order_date    DATE,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fact_sales (
    sales_key           VARCHAR(36) PRIMARY KEY,
    order_id            VARCHAR(36) NOT NULL,
    date_key            INTEGER NOT NULL REFERENCES dim_date(date_key),
    store_key           VARCHAR(36) NOT NULL REFERENCES dim_store(store_key) ON DELETE CASCADE,
    product_key         VARCHAR(36) REFERENCES dim_product(product_key) ON DELETE SET NULL,
    customer_key        VARCHAR(36) REFERENCES dim_customer(customer_key) ON DELETE SET NULL,
    data_environment    VARCHAR(20) NOT NULL
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    channel             VARCHAR(40) NOT NULL DEFAULT 'pos',
    quantity            INTEGER NOT NULL,
    gross_amount        NUMERIC(14, 2) NOT NULL,
    discount_amount     NUMERIC(14, 2) NOT NULL,
    tax_amount          NUMERIC(14, 2) NOT NULL,
    net_amount          NUMERIC(14, 2) NOT NULL,
    line_cost           NUMERIC(14, 2),
    gross_profit        NUMERIC(14, 2),
    event_time          TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_inventory_movements (
    movement_key        VARCHAR(36) PRIMARY KEY,
    date_key            INTEGER NOT NULL REFERENCES dim_date(date_key),
    store_key           VARCHAR(36) NOT NULL REFERENCES dim_store(store_key) ON DELETE CASCADE,
    product_key         VARCHAR(36) NOT NULL REFERENCES dim_product(product_key) ON DELETE CASCADE,
    data_environment    VARCHAR(20) NOT NULL
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    movement_type       VARCHAR(40) NOT NULL,
    quantity_delta      INTEGER NOT NULL,
    quantity_after      INTEGER NOT NULL,
    event_time          TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_returns (
    return_key          VARCHAR(36) PRIMARY KEY,
    order_id            VARCHAR(36) NOT NULL,
    date_key            INTEGER NOT NULL REFERENCES dim_date(date_key),
    store_key           VARCHAR(36) NOT NULL REFERENCES dim_store(store_key) ON DELETE CASCADE,
    product_key         VARCHAR(36) REFERENCES dim_product(product_key) ON DELETE SET NULL,
    data_environment    VARCHAR(20) NOT NULL
        CHECK (data_environment IN ('production', 'sandbox', 'demo')),
    quantity_returned   INTEGER NOT NULL,
    refund_amount       NUMERIC(14, 2) NOT NULL,
    restocked           BOOLEAN NOT NULL DEFAULT TRUE,
    event_time          TIMESTAMPTZ NOT NULL
);
