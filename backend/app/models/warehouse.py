from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.security import utc_now

DATA_ENV_CHECK = "data_environment IN ('production', 'sandbox', 'demo')"


class DimDate(Base):
    __tablename__ = "dim_date"

    date_key: Mapped[int] = mapped_column(Integer, primary_key=True)  # YYYYMMDD
    full_date: Mapped[date] = mapped_column(Date, nullable=False, unique=True, index=True)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    quarter: Mapped[int] = mapped_column(Integer, nullable=False)
    month: Mapped[int] = mapped_column(Integer, nullable=False)
    month_name: Mapped[str] = mapped_column(String(20), nullable=False)
    week_of_year: Mapped[int] = mapped_column(Integer, nullable=False)
    day_of_month: Mapped[int] = mapped_column(Integer, nullable=False)
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)  # 0=Mon..6=Sun
    day_name: Mapped[str] = mapped_column(String(20), nullable=False)
    is_weekend: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class DimStore(Base):
    __tablename__ = "dim_store"
    __table_args__ = (CheckConstraint(DATA_ENV_CHECK, name="ck_dim_store_env"),)

    store_key: Mapped[str] = mapped_column(String(36), primary_key=True)  # Mirrors stores.id
    store_name: Mapped[str] = mapped_column(String(160), nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    country: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class DimProduct(Base):
    __tablename__ = "dim_product"
    __table_args__ = (CheckConstraint(DATA_ENV_CHECK, name="ck_dim_product_env"),)

    product_key: Mapped[str] = mapped_column(String(36), primary_key=True)  # Mirrors products.id
    store_key: Mapped[str] = mapped_column(ForeignKey("dim_store.store_key", ondelete="CASCADE"), nullable=False, index=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    sku: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    product_name: Mapped[str] = mapped_column(String(220), nullable=False)
    category_name: Mapped[str] = mapped_column(String(120), nullable=False, default="Uncategorized")
    brand: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    unit_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    has_cost_data: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class DimCustomer(Base):
    __tablename__ = "dim_customer"
    __table_args__ = (CheckConstraint(DATA_ENV_CHECK, name="ck_dim_customer_env"),)

    customer_key: Mapped[str] = mapped_column(String(36), primary_key=True)  # Mirrors customers.id
    store_key: Mapped[str] = mapped_column(ForeignKey("dim_store.store_key", ondelete="CASCADE"), nullable=False, index=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    customer_ref: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    display_label: Mapped[str] = mapped_column(String(120), nullable=False)
    segment: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    region: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    first_order_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class FactSales(Base):
    __tablename__ = "fact_sales"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_fact_sales_env"),
        Index("ix_fact_sales_env_date", "data_environment", "date_key"),
    )

    sales_key: Mapped[str] = mapped_column(String(36), primary_key=True)  # Mirrors order_items.id
    order_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    date_key: Mapped[int] = mapped_column(ForeignKey("dim_date.date_key"), nullable=False, index=True)
    store_key: Mapped[str] = mapped_column(ForeignKey("dim_store.store_key", ondelete="CASCADE"), nullable=False, index=True)
    product_key: Mapped[Optional[str]] = mapped_column(ForeignKey("dim_product.product_key", ondelete="SET NULL"), nullable=True, index=True)
    customer_key: Mapped[Optional[str]] = mapped_column(ForeignKey("dim_customer.customer_key", ondelete="SET NULL"), nullable=True, index=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(40), nullable=False, default="pos")
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    net_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    line_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    gross_profit: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    event_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class FactInventoryMovements(Base):
    __tablename__ = "fact_inventory_movements"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_fact_inv_mov_env"),
        Index("ix_fact_inv_mov_env_date", "data_environment", "date_key"),
    )

    movement_key: Mapped[str] = mapped_column(String(36), primary_key=True)  # Mirrors inventory_movements.id
    date_key: Mapped[int] = mapped_column(ForeignKey("dim_date.date_key"), nullable=False, index=True)
    store_key: Mapped[str] = mapped_column(ForeignKey("dim_store.store_key", ondelete="CASCADE"), nullable=False, index=True)
    product_key: Mapped[str] = mapped_column(ForeignKey("dim_product.product_key", ondelete="CASCADE"), nullable=False, index=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    movement_type: Mapped[str] = mapped_column(String(40), nullable=False)
    quantity_delta: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_after: Mapped[int] = mapped_column(Integer, nullable=False)
    event_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class FactReturns(Base):
    __tablename__ = "fact_returns"
    __table_args__ = (
        CheckConstraint(DATA_ENV_CHECK, name="ck_fact_returns_env"),
        Index("ix_fact_returns_env_date", "data_environment", "date_key"),
    )

    return_key: Mapped[str] = mapped_column(String(36), primary_key=True)  # Mirrors returns.id
    order_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    date_key: Mapped[int] = mapped_column(ForeignKey("dim_date.date_key"), nullable=False, index=True)
    store_key: Mapped[str] = mapped_column(ForeignKey("dim_store.store_key", ondelete="CASCADE"), nullable=False, index=True)
    product_key: Mapped[Optional[str]] = mapped_column(ForeignKey("dim_product.product_key", ondelete="SET NULL"), nullable=True, index=True)
    data_environment: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    quantity_returned: Mapped[int] = mapped_column(Integer, nullable=False)
    refund_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    restocked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    event_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
