from __future__ import annotations

import logging
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import utc_now
from app.ingestion.engine import (
    enqueue_webhook_event,
    process_webhook_event,
    upsert_normalized_product,
)
from app.integrations.base import NormalizedOrder, NormalizedOrderItem, NormalizedProduct
from app.models import (
    BusinessAlert,
    DataSyncStatus,
    Inventory,
    InventoryMovement,
    Product,
    Store,
)

logger = logging.getLogger(__name__)

DEMO_PRODUCTS = [
    ("SKU-COF-001", "Artisan Pour-Over Kettle", "Home & Kitchen", 68.00, 31.50, 7, 45),
    ("SKU-COF-002", "Single-Origin Espresso Beans (1kg)", "Grocery & Beverage", 28.50, 11.20, 5, 110),
    ("SKU-COF-003", "Double-Wall Glass Tumbler", "Home & Kitchen", 24.00, 8.90, 10, 85),
    ("SKU-APP-101", "Heavyweight Merino Crewneck", "Apparel", 94.00, 41.00, 14, 28),
    ("SKU-APP-102", "Organic Cotton Utility Jacket", "Apparel", 148.00, 62.00, 14, 18),
    ("SKU-APP-103", "All-Weather Canvas Tote", "Accessories", 46.00, 16.50, 7, 64),
    ("SKU-TEC-201", "USB-C GaN 65W Travel Charger", "Electronics", 54.00, 22.00, 10, 52),
    ("SKU-TEC-202", "Wireless Mechanical Numpad", "Electronics", 79.00, 36.00, 12, 12),
    ("SKU-TEC-203", "Braided Thunderbolt Cable (2m)", "Electronics", 29.00, 7.80, 7, 9),
    ("SKU-WEL-301", "Ceramic Ultrasonic Diffuser", "Wellness", 58.00, 23.00, 10, 34),
    ("SKU-WEL-302", "Cold-Pressed Cedarwood Oil", "Wellness", 22.00, 6.50, 7, 72),
    ("SKU-WEL-303", "Weighted Linen Eye Mask", "Wellness", 32.00, None, 7, 4),  # Intentional missing cost to verify cost-awareness
    ("SKU-OUT-401", "Insulated Titanium Flask (750ml)", "Outdoors", 62.00, 27.00, 10, 6),
    ("SKU-OUT-402", "Ultralight Packing Cube Set", "Outdoors", 44.00, 18.00, 10, 39),
    ("SKU-STA-501", "Hardcover Dot-Grid Journal", "Stationery", 19.50, 5.40, 5, 140),
    ("SKU-STA-502", "Machined Brass Rollerball Pen", "Stationery", 48.00, None, 10, 0),  # Out of stock + no cost
]

REGIONS = ["Northeast", "West Coast", "Midwest", "Southeast", "Southwest"]


def seed_demo_environment(db: Session, days: int = 90) -> Dict[str, int]:
    """Seed an explicitly labelled synthetic DEMO dataset (isolated in data_environment='demo').

    Safe to call repeatedly — skips seeding if demo stores already exist.
    """
    existing_store = db.execute(
        select(Store).where(Store.data_environment == "demo")
    ).scalars().first()
    if existing_store:
        return {"skipped": 1, "orders": 0}

    rng = random.Random(42)

    stores = [
        Store(
            name="RetailIQ Flagship — Downtown (DEMO)",
            provider="demo",
            external_store_id="demo-store-nyc",
            data_environment="demo",
            currency="USD",
            timezone="America/New_York",
            country="US",
            city="New York",
            connection_status="demo_active",
        ),
        Store(
            name="RetailIQ Westside Studio (DEMO)",
            provider="demo",
            external_store_id="demo-store-sf",
            data_environment="demo",
            currency="USD",
            timezone="America/Los_Angeles",
            country="US",
            city="San Francisco",
            connection_status="demo_active",
        ),
    ]
    for s in stores:
        db.add(s)
    db.flush()

    # Upsert products + initial inventory across both demo stores
    store_products: Dict[str, List[Product]] = {s.id: [] for s in stores}
    for s_idx, s in enumerate(stores):
        for sku, name, cat, price, cost, lead_time, init_qty in DEMO_PRODUCTS:
            prod = upsert_normalized_product(
                db,
                s,
                NormalizedProduct(
                    external_product_id=f"demo-{sku}",
                    sku=sku,
                    name=name,
                    unit_price=Decimal(str(price)),
                    unit_cost=Decimal(str(cost)) if cost is not None else None,
                    category_name=cat,
                    currency="USD",
                ),
            )
            prod.lead_time_days = lead_time
            prod.launched_at = utc_now() - timedelta(days=rng.randint(20, 180))
            inv = db.execute(
                select(Inventory).where(Inventory.store_id == s.id, Inventory.product_id == prod.id)
            ).scalar_one()
            # Slightly vary stock between stores while keeping low/out-of-stock examples visible
            qty = max(0, init_qty + (rng.randint(-4, 15) if init_qty > 10 else (0 if s_idx == 0 else rng.randint(2, 6))))
            inv.on_hand_qty = qty
            inv.available_qty = qty
            inv.reorder_point = max(6, int(lead_time * 1.4))
            inv.safety_stock = max(3, int(lead_time * 0.6))
            inv.last_event_time = utc_now() - timedelta(days=days)
            db.add(
                InventoryMovement(
                    store_id=s.id,
                    product_id=prod.id,
                    data_environment="demo",
                    movement_type="restock",
                    quantity_delta=qty,
                    quantity_after=qty,
                    reference_type="demo_seed",
                    notes="Initial synthetic demo opening stock",
                    event_time=utc_now() - timedelta(days=days),
                )
            )
            store_products[s.id].append(prod)

    # Also register Square & Shopify placeholders in disabled/configuration_required state
    # (never fabricate connected external stores!)
    db.flush()

    now = utc_now()
    cust_pool = [f"demo-cust-{i:03d}" for i in range(1, 55)]
    order_seq = 1000
    orders_created = 0

    from app.ingestion.engine import upsert_normalized_order

    for day_offset in range(days, -1, -1):
        day_dt = now - timedelta(days=day_offset)
        dow = day_dt.weekday()
        weekend_mult = 1.38 if dow >= 5 else 1.0
        # Gentle upward trend + occasional anomaly spike/drop for ML detection demo
        trend_mult = 0.88 + 0.28 * ((days - day_offset) / max(days, 1))
        anomaly_mult = 1.0
        if day_offset == 3:
            anomaly_mult = 0.35  # Notable drop
        elif day_offset == 12:
            anomaly_mult = 2.05  # Notable promo spike

        for s in stores:
            base_orders = 6 if s.city == "New York" else 4
            n_orders = max(1, int(round(rng.gauss(base_orders, 1.4) * weekend_mult * trend_mult * anomaly_mult)))
            prods = store_products[s.id]
            for _ in range(n_orders):
                order_seq += 1
                hour = rng.choices(
                    population=list(range(9, 22)),
                    weights=[2, 4, 6, 8, 9, 7, 6, 7, 9, 11, 10, 6, 3],
                    k=1,
                )[0]
                minute = rng.randint(0, 59)
                event_time = day_dt.replace(hour=hour, minute=minute, second=rng.randint(0, 59), microsecond=0)
                if event_time > now:
                    event_time = now - timedelta(minutes=rng.randint(1, 45))

                k_items = rng.choices([1, 2, 3], weights=[55, 32, 13], k=1)[0]
                chosen = rng.sample(prods, k=min(k_items, len(prods)))
                norm_items: List[NormalizedOrderItem] = []
                gross = Decimal("0.00")
                disc_total = Decimal("0.00")
                for prod in chosen:
                    qty = rng.choices([1, 2, 3], weights=[72, 21, 7], k=1)[0]
                    price = Decimal(str(prod.unit_price))
                    line_gross = price * qty
                    line_disc = (line_gross * Decimal("0.10")).quantize(Decimal("0.01")) if rng.random() < 0.18 else Decimal("0.00")
                    gross += line_gross
                    disc_total += line_disc
                    norm_items.append(
                        NormalizedOrderItem(
                            sku=prod.sku,
                            product_name=prod.name,
                            quantity=qty,
                            unit_price=price,
                            unit_cost=prod.unit_cost,
                            discount_amount=line_disc,
                            category_name=prod.category.name if prod.category else "Uncategorized",
                        )
                    )
                tax = ((gross - disc_total) * Decimal("0.08")).quantize(Decimal("0.01"))
                refund = Decimal("0.00")
                status = "completed"
                if rng.random() < 0.04:
                    refund = ((gross - disc_total) * Decimal("0.50")).quantize(Decimal("0.01"))
                    status = "partially_refunded"
                net = max(Decimal("0.00"), gross - disc_total + tax - refund)

                cust_id = rng.choice(cust_pool[:22]) if rng.random() < 0.62 else rng.choice(cust_pool)
                channel = rng.choices(["pos", "online", "mobile"], weights=[52, 35, 13], k=1)[0]
                upsert_normalized_order(
                    db,
                    s,
                    NormalizedOrder(
                        external_order_id=f"DEMO-ORD-{order_seq}",
                        order_number=f"DM-{order_seq}",
                        event_time=event_time,
                        status=status,
                        channel=channel,
                        currency="USD",
                        external_customer_id=cust_id,
                        customer_region=rng.choice(REGIONS),
                        gross_amount=gross,
                        discount_amount=disc_total,
                        tax_amount=tax,
                        refund_amount=refund,
                        net_amount=net,
                        items=norm_items,
                        payment_method=rng.choices(["card", "apple_pay", "cash"], weights=[72, 18, 10], k=1)[0],
                    ),
                    update_inventory=False,  # Keep seeded current stock realistic & deterministic
                )
                orders_created += 1

    # Sync status entries for demo stores
    for s in stores:
        for res in ("orders", "products", "inventory", "webhooks"):
            db.add(
                DataSyncStatus(
                    store_id=s.id,
                    data_environment="demo",
                    provider="demo",
                    resource_type=res,
                    status="success",
                    last_successful_sync_at=now - timedelta(minutes=2),
                    last_event_received_at=now - timedelta(minutes=1),
                    records_synced=orders_created if res == "orders" else len(DEMO_PRODUCTS),
                )
            )

    # Emit initial low-stock / stockout demo alerts based on current stock
    for s in stores:
        invs = db.execute(select(Inventory, Product).join(Product, Product.id == Inventory.product_id).where(Inventory.store_id == s.id)).all()
        for inv, prod in invs:
            if inv.available_qty <= inv.reorder_point:
                is_out = inv.available_qty <= 0
                db.add(
                    BusinessAlert(
                        store_id=s.id,
                        product_id=prod.id,
                        data_environment="demo",
                        alert_type="stockout_risk" if is_out else "low_stock",
                        severity="critical" if is_out else "warning",
                        title=f"{'Out of Stock' if is_out else 'Low Stock'}: {prod.name}",
                        message=f"SKU {prod.sku} at {s.name} has {inv.available_qty} unit(s) available (reorder point: {inv.reorder_point}).",
                        dedup_key=f"{'stockout_risk' if is_out else 'low_stock'}:{s.id}:{prod.id}",
                        alert_metadata={"sku": prod.sku, "available_qty": inv.available_qty, "reorder_point": inv.reorder_point},
                        status="open",
                    )
                )

    db.commit()
    logger.info("Seeded DEMO environment with %d stores and %d synthetic orders.", len(stores), orders_created)
    return {"stores": len(stores), "orders": orders_created, "products": len(DEMO_PRODUCTS) * len(stores)}


def emit_live_demo_order(db: Session) -> Dict:
    """Emit a single explicitly-labelled synthetic Demo order through the REAL webhook ingestion pipeline."""
    store = db.execute(select(Store).where(Store.data_environment == "demo")).scalars().first()
    if not store:
        seed_demo_environment(db, days=45)
        store = db.execute(select(Store).where(Store.data_environment == "demo")).scalars().first()

    prods = db.execute(select(Product).where(Product.store_id == store.id)).scalars().all()
    chosen = random.sample(prods, k=min(2, len(prods)))
    now = utc_now()
    ext_id = f"DEMO-LIVE-{int(now.timestamp() * 1000)}"
    items = []
    gross = Decimal("0.00")
    for p in chosen:
        qty = random.randint(1, 2)
        gross += Decimal(str(p.unit_price)) * qty
        items.append(
            {
                "sku": p.sku,
                "product_name": p.name,
                "quantity": qty,
                "unit_price": str(p.unit_price),
                "unit_cost": str(p.unit_cost) if p.unit_cost is not None else None,
                "discount_amount": "0.00",
                "category_name": p.category.name if p.category else "Uncategorized",
            }
        )
    tax = (gross * Decimal("0.08")).quantize(Decimal("0.01"))
    net = gross + tax
    payload = {
        "external_order_id": ext_id,
        "order_number": f"DL-{str(int(now.timestamp()))[-5:]}",
        "event_time": now.isoformat(),
        "status": "completed",
        "channel": random.choice(["pos", "online", "mobile"]),
        "currency": "USD",
        "external_customer_id": f"demo-cust-{random.randint(1, 50):03d}",
        "customer_region": random.choice(REGIONS),
        "gross_amount": str(gross),
        "discount_amount": "0.00",
        "tax_amount": str(tax),
        "refund_amount": "0.00",
        "net_amount": str(net),
        "payment_method": "card",
        "items": items,
    }
    import json

    raw_bytes = json.dumps(payload).encode("utf-8")
    evt, is_dup = enqueue_webhook_event(
        db,
        provider="demo",
        topic="order.created",
        external_event_id=f"evt-{ext_id}",
        raw_body=raw_bytes,
        raw_payload=payload,
        event_time=now,
        data_environment="demo",
        signature_valid=True,
        store_id=store.id,
    )
    if is_dup:
        return {"duplicate": True, "event_id": evt.id}
    return process_webhook_event(db, evt)
