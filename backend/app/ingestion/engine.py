from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import anonymize_customer_ref, ensure_utc, sha256_hex, utc_now
from app.ingestion.redis_stream import redis_bridge
from app.integrations.base import NormalizedInventoryLevel, NormalizedOrder, NormalizedProduct
from app.integrations.registry import get_connector
from app.models import (
    BusinessAlert,
    Customer,
    DailySalesSummary,
    DataSyncStatus,
    DimCustomer,
    DimDate,
    DimProduct,
    DimStore,
    FactInventoryMovements,
    FactReturns,
    FactSales,
    IngestionLog,
    Inventory,
    InventoryMovement,
    Order,
    OrderItem,
    Payment,
    Product,
    ProductCategory,
    ReturnRecord,
    Store,
    WebhookEvent,
)

logger = logging.getLogger(__name__)


def _date_key(d: date) -> int:
    return d.year * 10000 + d.month * 100 + d.day


def ensure_dim_date(db: Session, d: date) -> DimDate:
    dk = _date_key(d)
    existing = db.get(DimDate, dk)
    if existing:
        return existing
    dd = DimDate(
        date_key=dk,
        full_date=d,
        year=d.year,
        quarter=(d.month - 1) // 3 + 1,
        month=d.month,
        month_name=d.strftime("%B"),
        week_of_year=int(d.isocalendar()[1]),
        day_of_month=d.day,
        day_of_week=d.weekday(),
        day_name=d.strftime("%A"),
        is_weekend=d.weekday() >= 5,
    )
    db.add(dd)
    db.flush()
    return dd


def ensure_dim_store(db: Session, store: Store) -> DimStore:
    ds = db.get(DimStore, store.id)
    if not ds:
        ds = DimStore(
            store_key=store.id,
            store_name=store.name,
            provider=store.provider,
            data_environment=store.data_environment,
            currency=store.currency,
            timezone=store.timezone,
            country=store.country,
            city=store.city,
        )
        db.add(ds)
    else:
        ds.store_name = store.name
        ds.provider = store.provider
        ds.currency = store.currency
        ds.city = store.city
        ds.country = store.country
        ds.updated_at = utc_now()
    db.flush()
    return ds


def ensure_dim_product(db: Session, product: Product, category_name: str = "Uncategorized") -> DimProduct:
    dp = db.get(DimProduct, product.id)
    if not dp:
        dp = DimProduct(
            product_key=product.id,
            store_key=product.store_id,
            data_environment=product.data_environment,
            sku=product.sku,
            product_name=product.name,
            category_name=category_name,
            brand=product.brand,
            unit_price=product.unit_price,
            unit_cost=product.unit_cost,
            has_cost_data=product.unit_cost is not None,
            is_active=product.is_active,
        )
        db.add(dp)
    else:
        dp.product_name = product.name
        dp.category_name = category_name
        dp.unit_price = product.unit_price
        dp.unit_cost = product.unit_cost
        dp.has_cost_data = product.unit_cost is not None
        dp.is_active = product.is_active
        dp.updated_at = utc_now()
    db.flush()
    return dp


def ensure_dim_customer(db: Session, customer: Customer) -> DimCustomer:
    dc = db.get(DimCustomer, customer.id)
    first_dt = customer.first_order_at.date() if customer.first_order_at else None
    if not dc:
        dc = DimCustomer(
            customer_key=customer.id,
            store_key=customer.store_id,
            data_environment=customer.data_environment,
            customer_ref=customer.customer_ref,
            display_label=customer.display_label,
            segment=customer.segment,
            region=customer.region,
            first_order_date=first_dt,
        )
        db.add(dc)
    else:
        dc.segment = customer.segment
        dc.first_order_date = first_dt
        dc.updated_at = utc_now()
    db.flush()
    return dc


def refresh_daily_sales_summary(db: Session, store_id: str, data_environment: str, target_date: date) -> DailySalesSummary:
    """Recompute daily_sales_summary for a single (store, env, date) partition transaction-safely."""
    start_dt = datetime(target_date.year, target_date.month, target_date.day, tzinfo=timezone.utc)
    end_dt = start_dt + timedelta(days=1)

    orders = db.execute(
        select(Order).where(
            Order.store_id == store_id,
            Order.data_environment == data_environment,
            Order.event_time >= start_dt,
            Order.event_time < end_dt,
            Order.status.in_(["completed", "partially_refunded", "refunded"]),
        )
    ).scalars().all()

    gross = sum((Decimal(str(o.gross_amount)) for o in orders), Decimal("0.00"))
    discounts = sum((Decimal(str(o.discount_amount)) for o in orders), Decimal("0.00"))
    tax = sum((Decimal(str(o.tax_amount)) for o in orders), Decimal("0.00"))
    refunds = sum((Decimal(str(o.refund_amount)) for o in orders), Decimal("0.00"))
    net = sum((Decimal(str(o.net_amount)) for o in orders), Decimal("0.00"))
    units = sum(int(o.total_units or 0) for o in orders)
    unique_custs = len({o.customer_id for o in orders if o.customer_id})

    order_ids = [o.id for o in orders]
    known_cogs = Decimal("0.00")
    cost_covered_rev = Decimal("0.00")
    if order_ids:
        items = db.execute(
            select(OrderItem).where(OrderItem.order_id.in_(order_ids))
        ).scalars().all()
        for it in items:
            if it.line_cost is not None:
                known_cogs += Decimal(str(it.line_cost))
                cost_covered_rev += Decimal(str(it.line_net))

    gross_profit: Optional[Decimal] = (
        (cost_covered_rev - known_cogs).quantize(Decimal("0.01"))
        if cost_covered_rev > Decimal("0.00")
        else None
    )

    summary = db.execute(
        select(DailySalesSummary).where(
            DailySalesSummary.store_id == store_id,
            DailySalesSummary.data_environment == data_environment,
            DailySalesSummary.summary_date == target_date,
        )
    ).scalar_one_or_none()

    if not summary:
        summary = DailySalesSummary(
            store_id=store_id,
            data_environment=data_environment,
            summary_date=target_date,
        )
        db.add(summary)

    summary.order_count = len(orders)
    summary.units_sold = units
    summary.gross_sales = gross.quantize(Decimal("0.01"))
    summary.discounts = discounts.quantize(Decimal("0.01"))
    summary.tax = tax.quantize(Decimal("0.01"))
    summary.refunds = refunds.quantize(Decimal("0.01"))
    summary.net_revenue = net.quantize(Decimal("0.01"))
    summary.known_cogs = known_cogs.quantize(Decimal("0.01"))
    summary.cost_covered_revenue = cost_covered_rev.quantize(Decimal("0.01"))
    summary.gross_profit = gross_profit
    summary.unique_customers = unique_custs
    summary.updated_at = utc_now()
    db.flush()
    return summary


def log_ingestion(
    db: Session,
    provider: str,
    data_environment: str,
    operation: str,
    message: str,
    level: str = "INFO",
    store_id: Optional[str] = None,
    webhook_event_id: Optional[str] = None,
    records_processed: int = 0,
    duration_ms: Optional[int] = None,
    details: Optional[Dict[str, Any]] = None,
) -> None:
    db.add(
        IngestionLog(
            store_id=store_id,
            webhook_event_id=webhook_event_id,
            data_environment=data_environment,
            provider=provider,
            operation=operation,
            level=level,
            message=message,
            records_processed=records_processed,
            duration_ms=duration_ms,
            details=details or {},
            created_at=utc_now(),
        )
    )


def upsert_normalized_product(db: Session, store: Store, np: NormalizedProduct) -> Product:
    cat = db.execute(
        select(ProductCategory).where(
            ProductCategory.store_id == store.id,
            ProductCategory.name == (np.category_name or "Uncategorized"),
        )
    ).scalar_one_or_none()
    if not cat:
        cat = ProductCategory(
            store_id=store.id,
            data_environment=store.data_environment,
            name=np.category_name or "Uncategorized",
        )
        db.add(cat)
        db.flush()

    prod = db.execute(
        select(Product).where(Product.store_id == store.id, Product.sku == np.sku)
    ).scalar_one_or_none()
    if not prod:
        prod = Product(
            store_id=store.id,
            category_id=cat.id,
            data_environment=store.data_environment,
            external_product_id=np.external_product_id,
            external_variant_id=np.external_variant_id,
            sku=np.sku,
            name=np.name,
            brand=np.brand,
            unit_price=np.unit_price,
            unit_cost=np.unit_cost,
            currency=np.currency or store.currency,
            is_active=np.is_active,
        )
        db.add(prod)
        db.flush()
    else:
        prod.name = np.name
        prod.category_id = cat.id
        prod.unit_price = np.unit_price
        if np.unit_cost is not None:
            prod.unit_cost = np.unit_cost
        prod.external_product_id = np.external_product_id or prod.external_product_id
        prod.external_variant_id = np.external_variant_id or prod.external_variant_id
        prod.is_active = np.is_active
        prod.updated_at = utc_now()
        db.flush()

    # Ensure inventory row exists
    inv = db.execute(
        select(Inventory).where(Inventory.store_id == store.id, Inventory.product_id == prod.id)
    ).scalar_one_or_none()
    if not inv:
        inv = Inventory(
            store_id=store.id,
            product_id=prod.id,
            data_environment=store.data_environment,
            on_hand_qty=0,
            reserved_qty=0,
            available_qty=0,
        )
        db.add(inv)
        db.flush()

    ensure_dim_store(db, store)
    ensure_dim_product(db, prod, cat.name)
    return prod


def upsert_normalized_order(
    db: Session,
    store: Store,
    no: NormalizedOrder,
    update_inventory: bool = True,
    external_event_id: Optional[str] = None,
) -> tuple[Order, bool]:
    """Transaction-safe idempotent order upsert + order_items + inventory deduction + star schema sync.

    Returns (order, created_new).
    """
    ingested_at = utc_now()
    event_time = ensure_utc(no.event_time) or ingested_at

    ensure_dim_store(db, store)
    dd = ensure_dim_date(db, event_time.date())

    # Resolve or create pseudonymous customer
    customer: Optional[Customer] = None
    if no.external_customer_id:
        cust_ref = anonymize_customer_ref(f"{store.provider}:{no.external_customer_id}")
        customer = db.execute(
            select(Customer).where(Customer.store_id == store.id, Customer.customer_ref == cust_ref)
        ).scalar_one_or_none()
        if not customer:
            customer = Customer(
                store_id=store.id,
                data_environment=store.data_environment,
                external_customer_id=no.external_customer_id,
                customer_ref=cust_ref,
                email_hash=no.customer_email_hash,
                display_label=f"Customer {cust_ref[-6:]}",
                region=no.customer_region,
                is_anonymized=True,
                first_order_at=event_time,
                last_order_at=event_time,
            )
            db.add(customer)
            db.flush()
        else:
            if customer.first_order_at is None or event_time < ensure_utc(customer.first_order_at):
                customer.first_order_at = event_time
            if customer.last_order_at is None or event_time > ensure_utc(customer.last_order_at):
                customer.last_order_at = event_time
            db.flush()
        ensure_dim_customer(db, customer)

    existing = db.execute(
        select(Order).where(
            Order.store_id == store.id,
            Order.external_order_id == no.external_order_id,
        )
    ).scalar_one_or_none()

    created_new = existing is None
    if not existing:
        order = Order(
            store_id=store.id,
            customer_id=customer.id if customer else None,
            data_environment=store.data_environment,
            provider=store.provider,
            external_order_id=no.external_order_id,
            order_number=no.order_number,
            status=no.status,
            channel=no.channel,
            currency=no.currency or store.currency,
            gross_amount=no.gross_amount,
            discount_amount=no.discount_amount,
            tax_amount=no.tax_amount,
            refund_amount=no.refund_amount,
            net_amount=no.net_amount,
            total_units=sum(i.quantity for i in no.items),
            event_time=event_time,
            ingested_at=ingested_at,
        )
        db.add(order)
        db.flush()
    else:
        order = existing
        order.status = no.status
        order.refund_amount = no.refund_amount
        order.net_amount = no.net_amount
        order.updated_at = utc_now()
        db.flush()

    if created_new:
        for item in no.items:
            # Find product by SKU or external_product_id
            prod = db.execute(
                select(Product).where(Product.store_id == store.id, Product.sku == item.sku)
            ).scalar_one_or_none()
            if not prod and item.external_product_id:
                prod = db.execute(
                    select(Product).where(
                        Product.store_id == store.id,
                        Product.external_product_id == item.external_product_id,
                    )
                ).scalar_one_or_none()
            if not prod:
                prod = upsert_normalized_product(
                    db,
                    store,
                    NormalizedProduct(
                        external_product_id=item.external_product_id or item.sku,
                        external_variant_id=item.external_variant_id,
                        sku=item.sku,
                        name=item.product_name,
                        unit_price=item.unit_price,
                        unit_cost=item.unit_cost,
                        category_name=item.category_name or "Uncategorized",
                        currency=no.currency or store.currency,
                    ),
                )

            cat_name = item.category_name or (prod.category.name if prod.category else "Uncategorized")
            unit_cost = item.unit_cost if item.unit_cost is not None else prod.unit_cost
            line_gross = (Decimal(str(item.unit_price)) * item.quantity).quantize(Decimal("0.01"))
            line_disc = Decimal(str(item.discount_amount)).quantize(Decimal("0.01"))
            line_tax = Decimal(str(item.tax_amount)).quantize(Decimal("0.01"))
            line_net = max(Decimal("0.00"), line_gross - line_disc).quantize(Decimal("0.01"))
            line_cost = (Decimal(str(unit_cost)) * item.quantity).quantize(Decimal("0.01")) if unit_cost is not None else None
            gross_profit = (line_net - line_cost).quantize(Decimal("0.01")) if line_cost is not None else None

            oi = OrderItem(
                order_id=order.id,
                product_id=prod.id,
                store_id=store.id,
                data_environment=store.data_environment,
                sku=prod.sku,
                product_name=item.product_name,
                category_name=cat_name,
                quantity=item.quantity,
                unit_price=item.unit_price,
                unit_cost=unit_cost,
                discount_amount=line_disc,
                tax_amount=line_tax,
                line_gross=line_gross,
                line_net=line_net,
                line_cost=line_cost,
            )
            db.add(oi)
            db.flush()

            # Star schema FactSales
            db.add(
                FactSales(
                    sales_key=oi.id,
                    order_id=order.id,
                    date_key=dd.date_key,
                    store_key=store.id,
                    product_key=prod.id,
                    customer_key=customer.id if customer else None,
                    data_environment=store.data_environment,
                    channel=order.channel,
                    quantity=oi.quantity,
                    gross_amount=oi.line_gross,
                    discount_amount=oi.discount_amount,
                    tax_amount=oi.tax_amount,
                    net_amount=oi.line_net,
                    line_cost=oi.line_cost,
                    gross_profit=gross_profit,
                    event_time=event_time,
                )
            )

            # Update inventory & record movement
            if update_inventory and order.status in {"completed", "open", "partially_refunded"}:
                inv = db.execute(
                    select(Inventory).where(Inventory.store_id == store.id, Inventory.product_id == prod.id)
                ).scalar_one_or_none()
                if not inv:
                    inv = Inventory(
                        store_id=store.id,
                        product_id=prod.id,
                        data_environment=store.data_environment,
                        on_hand_qty=0,
                        available_qty=0,
                    )
                    db.add(inv)
                    db.flush()
                new_on_hand = max(0, inv.on_hand_qty - item.quantity)
                inv.on_hand_qty = new_on_hand
                inv.available_qty = max(0, new_on_hand - inv.reserved_qty)
                inv.last_event_time = event_time
                inv.updated_at = utc_now()

                mov = InventoryMovement(
                    store_id=store.id,
                    product_id=prod.id,
                    data_environment=store.data_environment,
                    movement_type="sale",
                    quantity_delta=-item.quantity,
                    quantity_after=new_on_hand,
                    reference_type="order",
                    reference_id=order.id,
                    external_event_id=external_event_id,
                    notes=f"Order {order.order_number or order.external_order_id}",
                    event_time=event_time,
                    ingested_at=ingested_at,
                )
                db.add(mov)
                db.flush()

                db.add(
                    FactInventoryMovements(
                        movement_key=mov.id,
                        date_key=dd.date_key,
                        store_key=store.id,
                        product_key=prod.id,
                        data_environment=store.data_environment,
                        movement_type="sale",
                        quantity_delta=-item.quantity,
                        quantity_after=new_on_hand,
                        event_time=event_time,
                    )
                )

                # Emit low stock / stockout alert automatically
                if inv.available_qty <= inv.reorder_point:
                    _emit_stock_alert(db, store, prod, inv)

        # Record payment
        pay_ext_id = no.external_payment_id or f"pay-{order.external_order_id}"
        db.add(
            Payment(
                order_id=order.id,
                store_id=store.id,
                data_environment=store.data_environment,
                external_payment_id=pay_ext_id,
                payment_method=no.payment_method or "card",
                status="captured" if order.status != "cancelled" else "voided",
                amount=order.net_amount,
                currency=order.currency,
                event_time=event_time,
                ingested_at=ingested_at,
            )
        )

    refresh_daily_sales_summary(db, store.id, store.data_environment, event_time.date())
    return order, created_new


def apply_inventory_level(db: Session, store: Store, level: NormalizedInventoryLevel) -> Optional[Inventory]:
    prod = None
    if level.sku:
        prod = db.execute(
            select(Product).where(Product.store_id == store.id, Product.sku == level.sku)
        ).scalar_one_or_none()
    if not prod and level.external_product_id:
        prod = db.execute(
            select(Product).where(
                Product.store_id == store.id,
                (Product.external_product_id == level.external_product_id)
                | (Product.external_variant_id == level.external_product_id),
            )
        ).scalar_one_or_none()
    if not prod:
        return None

    inv = db.execute(
        select(Inventory).where(Inventory.store_id == store.id, Inventory.product_id == prod.id)
    ).scalar_one_or_none()
    event_time = ensure_utc(level.event_time) or utc_now()
    if not inv:
        inv = Inventory(
            store_id=store.id,
            product_id=prod.id,
            data_environment=store.data_environment,
            on_hand_qty=level.on_hand_qty,
            reserved_qty=level.reserved_qty,
            available_qty=level.available_qty,
            last_event_time=event_time,
        )
        delta = level.on_hand_qty
        db.add(inv)
        db.flush()
    else:
        delta = level.on_hand_qty - inv.on_hand_qty
        inv.on_hand_qty = level.on_hand_qty
        inv.reserved_qty = level.reserved_qty
        inv.available_qty = level.available_qty
        inv.last_event_time = event_time
        inv.updated_at = utc_now()

    if delta != 0:
        dd = ensure_dim_date(db, event_time.date())
        ensure_dim_store(db, store)
        mov = InventoryMovement(
            store_id=store.id,
            product_id=prod.id,
            data_environment=store.data_environment,
            movement_type=level.movement_type or "count_sync",
            quantity_delta=delta,
            quantity_after=level.on_hand_qty,
            reference_type="inventory_sync",
            external_event_id=level.external_event_id,
            event_time=event_time,
            ingested_at=utc_now(),
        )
        db.add(mov)
        db.flush()
        db.add(
            FactInventoryMovements(
                movement_key=mov.id,
                date_key=dd.date_key,
                store_key=store.id,
                product_key=prod.id,
                data_environment=store.data_environment,
                movement_type=mov.movement_type,
                quantity_delta=delta,
                quantity_after=level.on_hand_qty,
                event_time=event_time,
            )
        )

    if inv.available_qty <= inv.reorder_point:
        _emit_stock_alert(db, store, prod, inv)
    return inv


def _emit_stock_alert(db: Session, store: Store, prod: Product, inv: Inventory) -> None:
    is_out = inv.available_qty <= 0
    alert_type = "stockout_risk" if is_out else "low_stock"
    dedup_key = f"{alert_type}:{store.id}:{prod.id}"
    existing = db.execute(
        select(BusinessAlert).where(
            BusinessAlert.dedup_key == dedup_key,
            BusinessAlert.status == "open",
        )
    ).scalar_one_or_none()
    if existing:
        return
    db.add(
        BusinessAlert(
            store_id=store.id,
            product_id=prod.id,
            data_environment=store.data_environment,
            alert_type=alert_type,
            severity="critical" if is_out else "warning",
            title=f"{'Out of Stock' if is_out else 'Low Stock'}: {prod.name}",
            message=(
                f"SKU {prod.sku} at {store.name} has {inv.available_qty} unit(s) available "
                f"(reorder point: {inv.reorder_point}). Human review recommended."
            ),
            dedup_key=dedup_key,
            alert_metadata={
                "sku": prod.sku,
                "available_qty": inv.available_qty,
                "reorder_point": inv.reorder_point,
                "lead_time_days": prod.lead_time_days,
            },
            status="open",
        )
    )


def enqueue_webhook_event(
    db: Session,
    provider: str,
    topic: str,
    external_event_id: str,
    raw_body: bytes,
    raw_payload: Dict[str, Any],
    event_time: datetime,
    data_environment: str,
    signature_valid: bool,
    store_id: Optional[str] = None,
) -> tuple[WebhookEvent, bool]:
    """Durably persist incoming webhook with idempotency guarantee.

    Returns (webhook_event, is_duplicate).
    """
    payload_hash = sha256_hex(raw_body)
    existing = db.execute(
        select(WebhookEvent).where(
            WebhookEvent.provider == provider,
            WebhookEvent.data_environment == data_environment,
            WebhookEvent.external_event_id == external_event_id,
        )
    ).scalar_one_or_none()

    if existing:
        log_ingestion(
            db,
            provider=provider,
            data_environment=data_environment,
            operation="webhook_dedup",
            level="INFO",
            message=f"Duplicate event ignored: {external_event_id}",
            store_id=store_id,
            webhook_event_id=existing.id,
        )
        db.commit()
        return existing, True

    evt = WebhookEvent(
        store_id=store_id,
        data_environment=data_environment,
        provider=provider,
        topic=topic,
        external_event_id=external_event_id,
        signature_valid=signature_valid,
        payload_hash=payload_hash,
        raw_payload=raw_payload,
        status="pending",
        event_time=ensure_utc(event_time) or utc_now(),
        ingested_at=utc_now(),
    )
    db.add(evt)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = db.execute(
            select(WebhookEvent).where(
                WebhookEvent.provider == provider,
                WebhookEvent.data_environment == data_environment,
                WebhookEvent.external_event_id == external_event_id,
            )
        ).scalar_one()
        return existing, True

    # Update sync status last_event_received_at
    if store_id:
        sync_row = db.execute(
            select(DataSyncStatus).where(
                DataSyncStatus.store_id == store_id,
                DataSyncStatus.resource_type == "webhooks",
            )
        ).scalar_one_or_none()
        if not sync_row:
            sync_row = DataSyncStatus(
                store_id=store_id,
                data_environment=data_environment,
                provider=provider,
                resource_type="webhooks",
                status="success",
                last_event_received_at=evt.ingested_at,
                records_synced=1,
            )
            db.add(sync_row)
        else:
            sync_row.last_event_received_at = evt.ingested_at
            sync_row.records_synced += 1
            sync_row.status = "success"

    log_ingestion(
        db,
        provider=provider,
        data_environment=data_environment,
        operation="webhook_received",
        message=f"Queued {provider} event {topic} ({external_event_id})",
        store_id=store_id,
        webhook_event_id=evt.id,
        details={"signature_valid": signature_valid},
    )
    db.commit()

    # Optional Redis Streams fan-out
    redis_bridge.publish_event(evt.id, provider, topic, data_environment)
    return evt, False


def process_webhook_event(db: Session, evt: WebhookEvent) -> Dict[str, Any]:
    """Process a single durable WebhookEvent inside a transaction with retry/backoff."""
    start = time.monotonic()
    settings = get_settings()
    evt.status = "processing"
    db.commit()

    try:
        # Resolve target store
        store: Optional[Store] = None
        if evt.store_id:
            store = db.get(Store, evt.store_id)
        if not store:
            store = db.execute(
                select(Store).where(
                    Store.provider == evt.provider,
                    Store.data_environment == evt.data_environment,
                )
            ).scalars().first()
        if not store:
            store = Store(
                name=f"{evt.provider.title()} Store ({evt.data_environment})",
                provider=evt.provider,
                data_environment=evt.data_environment,
                connection_status="demo_active" if evt.data_environment == "demo" else "connected",
            )
            db.add(store)
            db.flush()
            evt.store_id = store.id

        result_summary: Dict[str, Any] = {"event_id": evt.id, "topic": evt.topic}

        if evt.provider in {"square", "shopify"}:
            connector = get_connector(evt.provider)
            parsed = connector.parse_webhook_event(evt.raw_payload, topic_hint=evt.topic)
            if parsed.normalized_order:
                order, created = upsert_normalized_order(
                    db, store, parsed.normalized_order, external_event_id=evt.external_event_id
                )
                result_summary.update({
                    "kind": "order",
                    "order_id": order.id,
                    "created": created,
                    "net_amount": float(order.net_amount),
                })
            elif parsed.normalized_inventory:
                inv = apply_inventory_level(db, store, parsed.normalized_inventory)
                result_summary.update({
                    "kind": "inventory",
                    "updated": inv is not None,
                    "available_qty": inv.available_qty if inv else None,
                })
        elif evt.provider == "demo":
            payload = evt.raw_payload
            if evt.topic == "order.created":
                items_data = payload.get("items", [])
                from app.integrations.base import NormalizedOrderItem

                norm_items = [
                    NormalizedOrderItem(
                        sku=i["sku"],
                        product_name=i["product_name"],
                        quantity=int(i["quantity"]),
                        unit_price=Decimal(str(i["unit_price"])),
                        unit_cost=Decimal(str(i["unit_cost"])) if i.get("unit_cost") is not None else None,
                        discount_amount=Decimal(str(i.get("discount_amount", "0"))),
                        category_name=i.get("category_name"),
                    )
                    for i in items_data
                ]
                no = NormalizedOrder(
                    external_order_id=payload["external_order_id"],
                    order_number=payload.get("order_number"),
                    event_time=datetime.fromisoformat(payload["event_time"].replace("Z", "+00:00")),
                    status=payload.get("status", "completed"),
                    channel=payload.get("channel", "pos"),
                    currency=payload.get("currency", "USD"),
                    external_customer_id=payload.get("external_customer_id"),
                    customer_region=payload.get("customer_region"),
                    gross_amount=Decimal(str(payload["gross_amount"])),
                    discount_amount=Decimal(str(payload.get("discount_amount", "0"))),
                    tax_amount=Decimal(str(payload.get("tax_amount", "0"))),
                    refund_amount=Decimal(str(payload.get("refund_amount", "0"))),
                    net_amount=Decimal(str(payload["net_amount"])),
                    items=norm_items,
                    payment_method=payload.get("payment_method", "card"),
                )
                order, created = upsert_normalized_order(
                    db, store, no, external_event_id=evt.external_event_id
                )
                result_summary.update({
                    "kind": "order",
                    "order_id": order.id,
                    "order_number": order.order_number,
                    "created": created,
                    "net_amount": float(order.net_amount),
                })
            elif evt.topic == "inventory.count.updated":
                lvl = NormalizedInventoryLevel(
                    external_product_id=payload.get("external_product_id"),
                    sku=payload.get("sku"),
                    available_qty=int(payload["available_qty"]),
                    on_hand_qty=int(payload.get("on_hand_qty", payload["available_qty"])),
                    reserved_qty=int(payload.get("reserved_qty", 0)),
                    event_time=evt.event_time,
                    external_event_id=evt.external_event_id,
                    movement_type=payload.get("movement_type", "restock"),
                )
                inv = apply_inventory_level(db, store, lvl)
                result_summary.update({
                    "kind": "inventory",
                    "sku": payload.get("sku"),
                    "available_qty": inv.available_qty if inv else None,
                })

        evt.status = "processed"
        evt.processed_at = utc_now()
        evt.error_message = None
        duration_ms = int((time.monotonic() - start) * 1000)

        log_ingestion(
            db,
            provider=evt.provider,
            data_environment=evt.data_environment,
            operation="webhook_processed",
            message=f"Processed {evt.topic} ({evt.external_event_id})",
            store_id=store.id,
            webhook_event_id=evt.id,
            records_processed=1,
            duration_ms=duration_ms,
        )
        db.commit()
        return result_summary

    except Exception as exc:
        db.rollback()
        evt = db.get(WebhookEvent, evt.id)
        if evt:
            evt.retry_count += 1
            evt.error_message = str(exc)
            if evt.retry_count >= settings.ingestion_max_retries:
                evt.status = "dead_letter"
                evt.next_retry_at = None
            else:
                backoff_secs = min(2 ** evt.retry_count * 5, 300)
                evt.status = "failed"
                evt.next_retry_at = utc_now() + timedelta(seconds=backoff_secs)
            log_ingestion(
                db,
                provider=evt.provider,
                data_environment=evt.data_environment,
                operation="webhook_error",
                level="ERROR",
                message=f"Failed processing {evt.external_event_id}: {exc}",
                store_id=evt.store_id,
                webhook_event_id=evt.id,
                details={"retry_count": evt.retry_count, "status": evt.status},
            )
            db.commit()
        logger.exception("Error processing webhook event %s", evt.id if evt else "unknown")
        raise


def process_pending_events(db: Session, limit: int = 25) -> list[Dict[str, Any]]:
    """Drain due pending/retryable webhook events from durable DB storage."""
    now = utc_now()
    rows = db.execute(
        select(WebhookEvent)
        .where(
            WebhookEvent.status.in_(["pending", "failed"]),
            (WebhookEvent.next_retry_at.is_(None)) | (WebhookEvent.next_retry_at <= now),
        )
        .order_by(WebhookEvent.ingested_at.asc())
        .limit(limit)
    ).scalars().all()

    results = []
    for evt in rows:
        try:
            results.append(process_webhook_event(db, evt))
        except Exception:
            continue
    return results
