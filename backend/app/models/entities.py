from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.security import utc_now

DATA_ENV_CHECK = "data_environment IN ('production', 'sandbox', 'demo')"


def _uuid() -> str:
    return str(uuid.uuid4())


# 1. stores
class Store(Base):
    __tablename__ = "stores"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_stores_env"),
        UniqueConstraint("provider", "external_store_id", "data_environment", name="uq_store_ext"),
        Index("ix_stores_env_provider", "data_environment", "provider"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False, default="demo")  # square|shopify|demo|manual
    external_store_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, default="demo", index=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    country: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    connection_status: Mapped[str] = mapped_column(
        String(40), nullable=False, default="configuration_required"
    )  # connected|configuration_required|disabled|error|demo_active
    config_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


# 2. users
class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('owner', 'admin', 'analyst', 'viewer')", name="ck_users_role"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="analyst")
    store_ids: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)  # Empty/None = all stores for owner/admin
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


# 3. product_categories
class ProductCategory(Base):
    __tablename__ = "product_categories"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_categories_env"),
        UniqueConstraint("store_id", "name", name="uq_category_store_name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    store_id: Mapped[str] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, default="demo", index=True)
    external_category_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    parent_id: Mapped[Optional[str]] = mapped_column(ForeignKey("product_categories.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


# 4. products
class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_products_env"),
        UniqueConstraint("store_id", "sku", name="uq_product_store_sku"),
        Index("ix_products_env_store", "data_environment", "store_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    store_id: Mapped[str] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True)
    category_id: Mapped[Optional[str]] = mapped_column(ForeignKey("product_categories.id", ondelete="SET NULL"), nullable=True, index=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, default="demo", index=True)
    external_product_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    external_variant_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    sku: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(220), nullable=False)
    brand: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    unit_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)  # Nullable: never fabricate cost!
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    safety_stock_service_level: Mapped[float] = mapped_column(Float, nullable=False, default=0.95)
    min_reorder_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    launched_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    category: Mapped[Optional[ProductCategory]] = relationship("ProductCategory")


# 5. customers
class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_customers_env"),
        UniqueConstraint("store_id", "customer_ref", name="uq_customer_store_ref"),
        Index("ix_customers_env_store", "data_environment", "store_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    store_id: Mapped[str] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, default="demo", index=True)
    external_customer_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    customer_ref: Mapped[str] = mapped_column(String(64), nullable=False, index=True)  # Pseudonymous ref
    email_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)  # SHA-256 hash, no raw PII leakage
    display_label: Mapped[str] = mapped_column(String(120), nullable=False)
    segment: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    region: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    is_anonymized: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    first_order_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_order_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


# 6. orders
class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_orders_env"),
        UniqueConstraint("store_id", "external_order_id", name="uq_order_store_ext"),
        Index("ix_orders_env_event_time", "data_environment", "event_time"),
        Index("ix_orders_store_event_time", "store_id", "event_time"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    store_id: Mapped[str] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_id: Mapped[Optional[str]] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"), nullable=True, index=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, default="demo", index=True)
    provider: Mapped[str] = mapped_column(String(40), nullable=False, default="demo")
    external_order_id: Mapped[str] = mapped_column(String(140), nullable=False, index=True)
    order_number: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="completed")  # open|completed|cancelled|refunded|partially_refunded
    channel: Mapped[str] = mapped_column(String(40), nullable=False, default="pos")  # pos|online|mobile
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    refund_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    net_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    total_units: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    event_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    items: Mapped[List[OrderItem]] = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")
    payments: Mapped[List[Payment]] = relationship("Payment", back_populates="order", cascade="all, delete-orphan")
    returns: Mapped[List[ReturnRecord]] = relationship("ReturnRecord", back_populates="order", cascade="all, delete-orphan")


# 7. order_items
class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_order_items_env"),
        Index("ix_order_items_order_product", "order_id", "product_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id: Mapped[Optional[str]] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True)
    store_id: Mapped[str] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, default="demo", index=True)
    sku: Mapped[str] = mapped_column(String(100), nullable=False)
    product_name: Mapped[str] = mapped_column(String(220), nullable=False)
    category_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    unit_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)  # Snapshot at sale time
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    line_gross: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    line_net: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    line_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)

    order: Mapped[Order] = relationship("Order", back_populates="items")


# 8. inventory
class Inventory(Base):
    __tablename__ = "inventory"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_inventory_env"),
        UniqueConstraint("store_id", "product_id", name="uq_inventory_store_product"),
        Index("ix_inventory_env_store", "data_environment", "store_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    store_id: Mapped[str] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, default="demo", index=True)
    on_hand_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reserved_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    available_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reorder_point: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    safety_stock: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    last_event_time: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    product: Mapped[Product] = relationship("Product")


# 9. inventory_movements
class InventoryMovement(Base):
    __tablename__ = "inventory_movements"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_inv_mov_env"),
        Index("ix_inv_mov_env_event_time", "data_environment", "event_time"),
        Index("ix_inv_mov_product_time", "product_id", "event_time"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    store_id: Mapped[str] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, default="demo", index=True)
    movement_type: Mapped[str] = mapped_column(String(40), nullable=False)  # sale|restock|return|adjustment|damage|count_sync
    quantity_delta: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reference_type: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    reference_id: Mapped[Optional[str]] = mapped_column(String(140), nullable=True)
    external_event_id: Mapped[Optional[str]] = mapped_column(String(140), nullable=True, index=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    event_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


# 10. payments
class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_payments_env"),
        UniqueConstraint("store_id", "external_payment_id", name="uq_payment_store_ext"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    store_id: Mapped[str] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, default="demo", index=True)
    external_payment_id: Mapped[str] = mapped_column(String(140), nullable=False)
    payment_method: Mapped[str] = mapped_column(String(40), nullable=False, default="card")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="captured")
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    event_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    order: Mapped[Order] = relationship("Order", back_populates="payments")


# 11. returns
class ReturnRecord(Base):
    __tablename__ = "returns"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_returns_env"),
        UniqueConstraint("store_id", "external_return_id", name="uq_return_store_ext"),
        Index("ix_returns_env_event_time", "data_environment", "event_time"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    order_item_id: Mapped[Optional[str]] = mapped_column(ForeignKey("order_items.id", ondelete="SET NULL"), nullable=True)
    product_id: Mapped[Optional[str]] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True)
    store_id: Mapped[str] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, default="demo", index=True)
    external_return_id: Mapped[str] = mapped_column(String(140), nullable=False)
    quantity_returned: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    refund_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    reason: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    restocked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    event_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    order: Mapped[Order] = relationship("Order", back_populates="returns")


# 12. webhook_events (durable queue + raw audit log + idempotency)
class WebhookEvent(Base):
    __tablename__ = "webhook_events"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_webhook_env"),
        UniqueConstraint("provider", "data_environment", "external_event_id", name="uq_webhook_idempotency"),
        Index("ix_webhook_status_next_retry", "status", "next_retry_at"),
        Index("ix_webhook_env_ingested", "data_environment", "ingested_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    store_id: Mapped[Optional[str]] = mapped_column(ForeignKey("stores.id", ondelete="SET NULL"), nullable=True, index=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, default="demo", index=True)
    provider: Mapped[str] = mapped_column(String(40), nullable=False, index=True)  # square|shopify|demo
    topic: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    external_event_id: Mapped[str] = mapped_column(String(180), nullable=False)
    signature_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_payload: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")  # pending|processing|processed|failed|dead_letter|duplicate
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_retry_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    event_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


# 13. ingestion_logs
class IngestionLog(Base):
    __tablename__ = "ingestion_logs"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_ingestion_logs_env"),
        Index("ix_ingestion_logs_env_created", "data_environment", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    store_id: Mapped[Optional[str]] = mapped_column(ForeignKey("stores.id", ondelete="SET NULL"), nullable=True, index=True)
    webhook_event_id: Mapped[Optional[str]] = mapped_column(ForeignKey("webhook_events.id", ondelete="SET NULL"), nullable=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, default="demo", index=True)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    operation: Mapped[str] = mapped_column(String(80), nullable=False)
    level: Mapped[str] = mapped_column(String(20), nullable=False, default="INFO")  # INFO|WARNING|ERROR
    message: Mapped[str] = mapped_column(Text, nullable=False)
    records_processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    details: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)


# 14. data_sync_status
class DataSyncStatus(Base):
    __tablename__ = "data_sync_status"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_sync_status_env"),
        UniqueConstraint("store_id", "resource_type", name="uq_sync_store_resource"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    store_id: Mapped[str] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, default="demo", index=True)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(50), nullable=False)  # orders|products|inventory|locations|webhooks
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="idle")  # idle|running|success|failed|configuration_required|disabled
    last_successful_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_event_received_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_attempt_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    cursor: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    records_synced: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


# 15. demand_forecasts
class DemandForecast(Base):
    __tablename__ = "demand_forecasts"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_forecasts_env"),
        Index("ix_forecasts_env_target_date", "data_environment", "forecast_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    store_id: Mapped[Optional[str]] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"), nullable=True, index=True)
    product_id: Mapped[Optional[str]] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=True, index=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, default="demo", index=True)
    forecast_type: Mapped[str] = mapped_column(String(40), nullable=False)  # daily_sales|product_demand
    model_name: Mapped[str] = mapped_column(String(80), nullable=False)
    model_version: Mapped[str] = mapped_column(String(40), nullable=False)
    forecast_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    predicted_value: Mapped[float] = mapped_column(Float, nullable=False)
    lower_bound: Mapped[float] = mapped_column(Float, nullable=False)
    upper_bound: Mapped[float] = mapped_column(Float, nullable=False)
    mae: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    rmse: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    mape: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    training_start_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    training_end_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


# 16. business_alerts
class BusinessAlert(Base):
    __tablename__ = "business_alerts"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_alerts_env"),
        Index("ix_alerts_env_status_created", "data_environment", "status", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    store_id: Mapped[Optional[str]] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"), nullable=True, index=True)
    product_id: Mapped[Optional[str]] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, default="demo", index=True)
    alert_type: Mapped[str] = mapped_column(String(60), nullable=False, index=True)  # low_stock|stockout_risk|sales_anomaly|revenue_decline|high_return_rate|sync_failure
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="warning")  # info|warning|critical
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    dedup_key: Mapped[Optional[str]] = mapped_column(String(180), nullable=True, index=True)
    alert_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")  # open|acknowledged|resolved
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


# 17. daily_sales_summary
class DailySalesSummary(Base):
    __tablename__ = "daily_sales_summary"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_daily_summary_env"),
        UniqueConstraint("store_id", "summary_date", "data_environment", name="uq_daily_summary"),
        Index("ix_daily_summary_env_date", "data_environment", "summary_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    store_id: Mapped[str] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, default="demo", index=True)
    summary_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    order_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    units_sold: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    gross_sales: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    discounts: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    tax: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    refunds: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    net_revenue: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    known_cogs: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    cost_covered_revenue: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    gross_profit: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    unique_customers: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


# Supporting table: ML Model Registry (Section 8.D Model Monitoring)
class ModelRegistry(Base):
    __tablename__ = "model_registry"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_model_reg_env"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, default="demo", index=True)
    store_id: Mapped[Optional[str]] = mapped_column(ForeignKey("stores.id", ondelete="CASCADE"), nullable=True)
    model_task: Mapped[str] = mapped_column(String(60), nullable=False)  # daily_sales_forecast|demand_forecast|anomaly_detection
    model_name: Mapped[str] = mapped_column(String(80), nullable=False)
    model_version: Mapped[str] = mapped_column(String(40), nullable=False)
    training_start_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    training_end_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    training_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    mae: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    rmse: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    mape: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    baseline_mae: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    metrics_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="active")
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


# Supporting table: Security Audit Log (Section 12 Security)
class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    user_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    action: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(60), nullable=False)
    resource_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    details: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)
