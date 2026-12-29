from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.security import utc_now
from app.models import (
    BusinessAlert,
    Customer,
    DailySalesSummary,
    DataSyncStatus,
    Inventory,
    InventoryMovement,
    Order,
    OrderItem,
    Product,
    ProductCategory,
    ReturnRecord,
    Store,
    WebhookEvent,
)

COMPLETED_STATUSES = ("completed", "partially_refunded")


def _f(val: Any) -> float:
    if val is None:
        return 0.0
    return round(float(val), 2)


def _allowed_store_filter(query, model, store_ids: Optional[List[str]], store_id: Optional[str]):
    if store_id:
        if store_ids is not None and len(store_ids) > 0 and store_id not in store_ids:
            return query.where(model.store_id == "__forbidden__")
        return query.where(model.store_id == store_id)
    if store_ids is not None and len(store_ids) > 0:
        return query.where(model.store_id.in_(store_ids))
    return query


def _date_bounds(days: int) -> tuple[datetime, datetime]:
    now = utc_now()
    start = (now - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)
    return start, now


def get_executive_overview(
    db: Session,
    data_environment: str,
    days: int = 30,
    store_id: Optional[str] = None,
    allowed_store_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    start_dt, now = _date_bounds(days)
    prev_start_dt = start_dt - timedelta(days=days)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    orders_q = select(Order).where(
        Order.data_environment == data_environment,
        Order.event_time >= start_dt,
        Order.status.in_(COMPLETED_STATUSES),
    )
    orders_q = _allowed_store_filter(orders_q, Order, allowed_store_ids, store_id)
    orders = db.execute(orders_q).scalars().all()

    prev_q = select(Order).where(
        Order.data_environment == data_environment,
        Order.event_time >= prev_start_dt,
        Order.event_time < start_dt,
        Order.status.in_(COMPLETED_STATUSES),
    )
    prev_q = _allowed_store_filter(prev_q, Order, allowed_store_ids, store_id)
    prev_orders = db.execute(prev_q).scalars().all()

    net_revenue = sum((float(o.net_amount) for o in orders), 0.0)
    gross_sales = sum((float(o.gross_amount) for o in orders), 0.0)
    discounts = sum((float(o.discount_amount) for o in orders), 0.0)
    refunds = sum((float(o.refund_amount) for o in orders), 0.0)
    order_count = len(orders)
    units_sold = sum(int(o.total_units or 0) for o in orders)
    aov = net_revenue / order_count if order_count > 0 else 0.0

    prev_revenue = sum((float(o.net_amount) for o in prev_orders), 0.0)
    revenue_growth_pct = (
        round(((net_revenue - prev_revenue) / prev_revenue) * 100.0, 2)
        if prev_revenue > 0
        else None
    )

    today_orders = [o for o in orders if (o.event_time.replace(tzinfo=timezone.utc) if o.event_time.tzinfo is None else o.event_time) >= today_start]
    orders_today = len(today_orders)
    revenue_today = sum((float(o.net_amount) for o in today_orders), 0.0)

    # Cost-aware profitability from order_items
    order_ids = [o.id for o in orders]
    known_cost = 0.0
    cost_covered_revenue = 0.0
    total_item_net = 0.0
    cat_totals: Dict[str, float] = {}

    if order_ids:
        items = db.execute(select(OrderItem).where(OrderItem.order_id.in_(order_ids))).scalars().all()
        for it in items:
            ln = float(it.line_net)
            total_item_net += ln
            cat = it.category_name or "Uncategorized"
            cat_totals[cat] = cat_totals.get(cat, 0.0) + ln
            if it.line_cost is not None:
                known_cost += float(it.line_cost)
                cost_covered_revenue += ln

    cost_coverage_pct = round((cost_covered_revenue / total_item_net) * 100.0, 1) if total_item_net > 0 else 0.0
    margin_available = cost_covered_revenue > 0
    gross_profit = round(cost_covered_revenue - known_cost, 2) if margin_available else None
    gross_margin_pct = round(((cost_covered_revenue - known_cost) / cost_covered_revenue) * 100.0, 2) if margin_available else None

    # Daily trend
    trend_map: Dict[str, Dict[str, Any]] = {}
    for i in range(days + 1):
        d = (start_dt + timedelta(days=i)).date().isoformat()
        trend_map[d] = {"date": d, "net_revenue": 0.0, "gross_sales": 0.0, "orders": 0, "units": 0}
    for o in orders:
        et = o.event_time.date().isoformat()
        if et in trend_map:
            trend_map[et]["net_revenue"] += float(o.net_amount)
            trend_map[et]["gross_sales"] += float(o.gross_amount)
            trend_map[et]["orders"] += 1
            trend_map[et]["units"] += int(o.total_units or 0)
    revenue_trend = [
        {**v, "net_revenue": round(v["net_revenue"], 2), "gross_sales": round(v["gross_sales"], 2)}
        for v in trend_map.values()
    ]

    sales_by_category = sorted(
        [{"category": k, "revenue": round(v, 2)} for k, v in cat_totals.items()],
        key=lambda x: x["revenue"],
        reverse=True,
    )

    # Recent transactions
    recent_q = (
        select(Order)
        .where(Order.data_environment == data_environment)
        .order_by(Order.event_time.desc())
        .limit(12)
    )
    recent_q = _allowed_store_filter(recent_q, Order, allowed_store_ids, store_id)
    recent_orders = db.execute(recent_q).scalars().all()
    recent_transactions = [
        {
            "id": o.id,
            "order_number": o.order_number or o.external_order_id[-8:],
            "store_id": o.store_id,
            "channel": o.channel,
            "status": o.status,
            "net_amount": _f(o.net_amount),
            "discount_amount": _f(o.discount_amount),
            "total_units": o.total_units,
            "event_time": o.event_time.isoformat(),
            "ingested_at": o.ingested_at.isoformat(),
        }
        for o in recent_orders
    ]

    # Store statuses & freshness
    stores_q = select(Store).where(Store.data_environment == data_environment)
    stores = db.execute(stores_q).scalars().all()
    if allowed_store_ids:
        stores = [s for s in stores if s.id in allowed_store_ids]

    last_evt_ts = db.execute(
        select(func.max(Order.ingested_at)).where(Order.data_environment == data_environment)
    ).scalar()
    freshness_seconds = None
    if last_evt_ts:
        ts_utc = last_evt_ts if last_evt_ts.tzinfo else last_evt_ts.replace(tzinfo=timezone.utc)
        freshness_seconds = max(0, int((now - ts_utc).total_seconds()))

    open_alerts = db.execute(
        select(func.count(BusinessAlert.id)).where(
            BusinessAlert.data_environment == data_environment,
            BusinessAlert.status == "open",
        )
    ).scalar() or 0

    return {
        "data_environment": data_environment,
        "period_days": days,
        "kpis": {
            "total_revenue": _f(gross_sales),
            "gross_sales": _f(gross_sales),
            "net_revenue": _f(net_revenue),
            "revenue_today": _f(revenue_today),
            "orders_today": orders_today,
            "order_count": order_count,
            "average_order_value": _f(aov),
            "units_sold": units_sold,
            "discounts": _f(discounts),
            "refund_value": _f(refunds),
            "return_rate_pct": round((refunds / gross_sales) * 100.0, 2) if gross_sales > 0 else 0.0,
            "revenue_growth_pct": revenue_growth_pct,
            "gross_profit": gross_profit,
            "gross_margin_pct": gross_margin_pct,
            "margin_available": margin_available,
            "cost_coverage_pct": cost_coverage_pct,
            "open_alerts": int(open_alerts),
        },
        "revenue_trend": revenue_trend,
        "sales_by_category": sales_by_category,
        "recent_transactions": recent_transactions,
        "freshness": {
            "last_ingested_at": last_evt_ts.isoformat() if last_evt_ts else None,
            "age_seconds": freshness_seconds,
            "status": (
                "no_data"
                if freshness_seconds is None
                else ("live" if freshness_seconds < 300 else ("recent" if freshness_seconds < 3600 else "stale"))
            ),
        },
        "stores": [
            {
                "id": s.id,
                "name": s.name,
                "provider": s.provider,
                "city": s.city,
                "connection_status": s.connection_status,
                "data_environment": s.data_environment,
            }
            for s in stores
        ],
    }


def get_sales_intelligence(
    db: Session,
    data_environment: str,
    days: int = 30,
    store_id: Optional[str] = None,
    channel: Optional[str] = None,
    allowed_store_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    start_dt, _ = _date_bounds(days)
    q = select(Order).where(
        Order.data_environment == data_environment,
        Order.event_time >= start_dt,
    )
    q = _allowed_store_filter(q, Order, allowed_store_ids, store_id)
    if channel and channel != "all":
        q = q.where(Order.channel == channel)
    orders = db.execute(q).scalars().all()

    if not orders:
        return {
            "data_environment": data_environment,
            "period_days": days,
            "daily": [],
            "hourly": [{"hour": h, "revenue": 0.0, "orders": 0} for h in range(24)],
            "weekly": [],
            "monthly": [],
            "by_channel": [],
            "by_product": [],
            "by_category": [],
            "summary": {
                "gross_sales": 0.0,
                "discounts": 0.0,
                "refunds": 0.0,
                "net_revenue": 0.0,
                "return_rate_pct": 0.0,
                "order_count": 0,
            },
        }

    df = pd.DataFrame(
        [
            {
                "id": o.id,
                "event_time": o.event_time.replace(tzinfo=timezone.utc) if o.event_time.tzinfo is None else o.event_time,
                "status": o.status,
                "channel": o.channel,
                "gross": float(o.gross_amount),
                "discount": float(o.discount_amount),
                "refund": float(o.refund_amount),
                "net": float(o.net_amount),
                "units": int(o.total_units or 0),
            }
            for o in orders
        ]
    )
    df["date"] = df["event_time"].dt.strftime("%Y-%m-%d")
    df["hour"] = df["event_time"].dt.hour
    df["week"] = df["event_time"].dt.strftime("%G-W%V")
    df["month"] = df["event_time"].dt.strftime("%Y-%m")

    valid_df = df[df["status"].isin(COMPLETED_STATUSES)]
    daily_grp = valid_df.groupby("date", as_index=False).agg(
        revenue=("net", "sum"),
        gross=("gross", "sum"),
        discounts=("discount", "sum"),
        refunds=("refund", "sum"),
        orders=("id", "count"),
        units=("units", "sum"),
    ).sort_values("date")

    hourly_grp = valid_df.groupby("hour", as_index=False).agg(
        revenue=("net", "sum"),
        orders=("id", "count"),
    )
    hourly_map = {int(r["hour"]): {"hour": int(r["hour"]), "revenue": round(float(r["revenue"]), 2), "orders": int(r["orders"])} for _, r in hourly_grp.iterrows()}
    hourly = [hourly_map.get(h, {"hour": h, "revenue": 0.0, "orders": 0}) for h in range(24)]

    weekly_grp = valid_df.groupby("week", as_index=False).agg(revenue=("net", "sum"), orders=("id", "count")).sort_values("week")
    monthly_grp = valid_df.groupby("month", as_index=False).agg(revenue=("net", "sum"), orders=("id", "count")).sort_values("month")
    channel_grp = valid_df.groupby("channel", as_index=False).agg(revenue=("net", "sum"), orders=("id", "count"))

    # Product & category breakdown
    valid_ids = valid_df["id"].tolist()
    by_product: List[Dict[str, Any]] = []
    by_category: List[Dict[str, Any]] = []
    if valid_ids:
        items = db.execute(select(OrderItem).where(OrderItem.order_id.in_(valid_ids))).scalars().all()
        if items:
            idf = pd.DataFrame(
                [
                    {
                        "sku": it.sku,
                        "product_name": it.product_name,
                        "category": it.category_name or "Uncategorized",
                        "qty": int(it.quantity),
                        "net": float(it.line_net),
                        "discount": float(it.discount_amount),
                        "cost": float(it.line_cost) if it.line_cost is not None else np.nan,
                    }
                    for it in items
                ]
            )
            p_grp = idf.groupby(["sku", "product_name", "category"], as_index=False).agg(
                units=("qty", "sum"),
                revenue=("net", "sum"),
                discounts=("discount", "sum"),
            ).sort_values("revenue", ascending=False)
            by_product = [
                {
                    "sku": r["sku"],
                    "product_name": r["product_name"],
                    "category": r["category"],
                    "units": int(r["units"]),
                    "revenue": round(float(r["revenue"]), 2),
                    "discounts": round(float(r["discounts"]), 2),
                }
                for _, r in p_grp.head(20).iterrows()
            ]
            c_grp = idf.groupby("category", as_index=False).agg(
                units=("qty", "sum"),
                revenue=("net", "sum"),
                discounts=("discount", "sum"),
            ).sort_values("revenue", ascending=False)
            by_category = [
                {
                    "category": r["category"],
                    "units": int(r["units"]),
                    "revenue": round(float(r["revenue"]), 2),
                    "discounts": round(float(r["discounts"]), 2),
                }
                for _, r in c_grp.iterrows()
            ]

    gross_sum = float(valid_df["gross"].sum())
    refund_sum = float(df["refund"].sum())
    return {
        "data_environment": data_environment,
        "period_days": days,
        "daily": [
            {
                "date": r["date"],
                "revenue": round(float(r["revenue"]), 2),
                "gross": round(float(r["gross"]), 2),
                "discounts": round(float(r["discounts"]), 2),
                "refunds": round(float(r["refunds"]), 2),
                "orders": int(r["orders"]),
                "units": int(r["units"]),
            }
            for _, r in daily_grp.iterrows()
        ],
        "hourly": hourly,
        "weekly": [{"week": r["week"], "revenue": round(float(r["revenue"]), 2), "orders": int(r["orders"])} for _, r in weekly_grp.iterrows()],
        "monthly": [{"month": r["month"], "revenue": round(float(r["revenue"]), 2), "orders": int(r["orders"])} for _, r in monthly_grp.iterrows()],
        "by_channel": [{"channel": r["channel"], "revenue": round(float(r["revenue"]), 2), "orders": int(r["orders"])} for _, r in channel_grp.iterrows()],
        "by_product": by_product,
        "by_category": by_category,
        "summary": {
            "gross_sales": round(gross_sum, 2),
            "discounts": round(float(valid_df["discount"].sum()), 2),
            "refunds": round(refund_sum, 2),
            "net_revenue": round(float(valid_df["net"].sum()), 2),
            "return_rate_pct": round((refund_sum / gross_sum) * 100.0, 2) if gross_sum > 0 else 0.0,
            "order_count": int(len(valid_df)),
        },
    }


def get_product_intelligence(
    db: Session,
    data_environment: str,
    days: int = 30,
    store_id: Optional[str] = None,
    allowed_store_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    start_dt, now = _date_bounds(days)
    pq = select(Product).where(Product.data_environment == data_environment)
    pq = _allowed_store_filter(pq, Product, allowed_store_ids, store_id)
    products = db.execute(pq).scalars().all()
    if not products:
        return {"data_environment": data_environment, "top_products": [], "underperforming": [], "categories": [], "total_revenue": 0.0, "cost_coverage_pct": 0.0}

    cats = {c.id: c.name for c in db.execute(select(ProductCategory).where(ProductCategory.data_environment == data_environment)).scalars().all()}
    iq = (
        select(OrderItem, Order.event_time)
        .join(Order, Order.id == OrderItem.order_id)
        .where(
            OrderItem.data_environment == data_environment,
            Order.event_time >= start_dt,
            Order.status.in_(COMPLETED_STATUSES),
        )
    )
    if store_id:
        iq = iq.where(OrderItem.store_id == store_id)
    elif allowed_store_ids:
        iq = iq.where(OrderItem.store_id.in_(allowed_store_ids))
    item_rows = db.execute(iq).all()

    agg: Dict[str, Dict[str, Any]] = {}
    for p in products:
        agg[p.id] = {
            "product_id": p.id,
            "sku": p.sku,
            "name": p.name,
            "category": cats.get(p.category_id, "Uncategorized") if p.category_id else "Uncategorized",
            "unit_price": float(p.unit_price),
            "unit_cost": float(p.unit_cost) if p.unit_cost is not None else None,
            "has_cost_data": p.unit_cost is not None,
            "units_sold": 0,
            "net_revenue": 0.0,
            "total_cost": 0.0,
            "cost_covered_revenue": 0.0,
            "discounts": 0.0,
            "launched_at": p.launched_at,
            "recent_sales_days": set(),
        }

    for oi, et in item_rows:
        if oi.product_id in agg:
            row = agg[oi.product_id]
            row["units_sold"] += int(oi.quantity)
            row["net_revenue"] += float(oi.line_net)
            row["discounts"] += float(oi.discount_amount)
            row["recent_sales_days"].add(et.date().isoformat())
            if oi.line_cost is not None:
                row["total_cost"] += float(oi.line_cost)
                row["cost_covered_revenue"] += float(oi.line_net)

    total_rev = sum(r["net_revenue"] for r in agg.values())
    total_cov = sum(r["cost_covered_revenue"] for r in agg.values())

    records: List[Dict[str, Any]] = []
    cat_map: Dict[str, Dict[str, Any]] = {}
    for r in agg.values():
        share = round((r["net_revenue"] / total_rev) * 100.0, 2) if total_rev > 0 else 0.0
        has_margin = r["cost_covered_revenue"] > 0
        gp = round(r["cost_covered_revenue"] - r["total_cost"], 2) if has_margin else None
        gm_pct = round(((r["cost_covered_revenue"] - r["total_cost"]) / r["cost_covered_revenue"]) * 100.0, 2) if has_margin else None
        avg_daily = round(r["units_sold"] / max(days, 1), 2)

        age_days = (now - (r["launched_at"].replace(tzinfo=timezone.utc) if r["launched_at"] and r["launched_at"].tzinfo is None else (r["launched_at"] or now))).days if r["launched_at"] else 90
        if r["units_sold"] == 0:
            lifecycle = "dormant"
        elif age_days < 30 and avg_daily >= 0.5:
            lifecycle = "growth"
        elif avg_daily >= 2.0:
            lifecycle = "mature_star"
        elif avg_daily >= 0.5:
            lifecycle = "steady"
        else:
            lifecycle = "declining"

        rec = {
            "product_id": r["product_id"],
            "sku": r["sku"],
            "name": r["name"],
            "category": r["category"],
            "unit_price": round(r["unit_price"], 2),
            "unit_cost": round(r["unit_cost"], 2) if r["unit_cost"] is not None else None,
            "has_cost_data": r["has_cost_data"],
            "units_sold": r["units_sold"],
            "avg_daily_demand": avg_daily,
            "net_revenue": round(r["net_revenue"], 2),
            "revenue_share_pct": share,
            "gross_profit": gp,
            "gross_margin_pct": gm_pct,
            "discounts": round(r["discounts"], 2),
            "lifecycle": lifecycle,
        }
        records.append(rec)

        c = cat_map.setdefault(r["category"], {"category": r["category"], "products": 0, "units_sold": 0, "revenue": 0.0, "gross_profit": 0.0, "has_cost": False})
        c["products"] += 1
        c["units_sold"] += r["units_sold"]
        c["revenue"] += r["net_revenue"]
        if gp is not None:
            c["gross_profit"] += gp
            c["has_cost"] = True

    records_sorted = sorted(records, key=lambda x: x["net_revenue"], reverse=True)
    underperforming = sorted(records, key=lambda x: (x["units_sold"], x["net_revenue"]))[:10]
    categories = sorted(
        [
            {
                "category": c["category"],
                "products": c["products"],
                "units_sold": c["units_sold"],
                "revenue": round(c["revenue"], 2),
                "gross_profit": round(c["gross_profit"], 2) if c["has_cost"] else None,
                "margin_pct": round((c["gross_profit"] / c["revenue"]) * 100.0, 2) if c["has_cost"] and c["revenue"] > 0 else None,
            }
            for c in cat_map.values()
        ],
        key=lambda x: x["revenue"],
        reverse=True,
    )

    return {
        "data_environment": data_environment,
        "period_days": days,
        "total_revenue": round(total_rev, 2),
        "cost_coverage_pct": round((total_cov / total_rev) * 100.0, 1) if total_rev > 0 else 0.0,
        "top_products": records_sorted[:20],
        "all_products": records_sorted,
        "underperforming": underperforming,
        "categories": categories,
    }


def get_customer_intelligence(
    db: Session,
    data_environment: str,
    days: int = 90,
    store_id: Optional[str] = None,
    allowed_store_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    start_dt, now = _date_bounds(days)
    oq = select(Order).where(
        Order.data_environment == data_environment,
        Order.event_time >= start_dt,
        Order.customer_id.is_not(None),
        Order.status.in_(COMPLETED_STATUSES),
    )
    oq = _allowed_store_filter(oq, Order, allowed_store_ids, store_id)
    orders = db.execute(oq).scalars().all()

    cq = select(Customer).where(Customer.data_environment == data_environment)
    cq = _allowed_store_filter(cq, Customer, allowed_store_ids, store_id)
    customers = {c.id: c for c in db.execute(cq).scalars().all()}

    if not orders:
        return {
            "data_environment": data_environment,
            "summary": {
                "total_customers": 0,
                "new_customers": 0,
                "returning_customers": 0,
                "repeat_purchase_rate_pct": 0.0,
                "avg_customer_spend": 0.0,
                "avg_purchase_frequency": 0.0,
            },
            "rfm_available": False,
            "rfm_message": "No customer order history found in the selected period.",
            "segments": [],
            "top_customers": [],
        }

    cust_orders: Dict[str, List[Order]] = {}
    for o in orders:
        if o.customer_id:
            cust_orders.setdefault(o.customer_id, []).append(o)

    rows = []
    new_count = 0
    returning_count = 0
    for cid, ords in cust_orders.items():
        c = customers.get(cid)
        freq = len(ords)
        monetary = sum(float(o.net_amount) for o in ords)
        last_et = max((o.event_time.replace(tzinfo=timezone.utc) if o.event_time.tzinfo is None else o.event_time) for o in ords)
        recency_days = max(0, (now - last_et).days)
        if freq >= 2:
            returning_count += 1
        else:
            new_count += 1
        rows.append(
            {
                "customer_id": cid,
                "customer_ref": c.customer_ref if c else cid[:10],
                "display_label": c.display_label if c else "Anonymous",
                "region": c.region if c else "Unknown",
                "recency_days": recency_days,
                "frequency": freq,
                "monetary": round(monetary, 2),
                "avg_order_value": round(monetary / freq, 2),
            }
        )

    total_cust = len(rows)
    rfm_available = total_cust >= 10
    df = pd.DataFrame(rows)
    segments: List[Dict[str, Any]] = []

    if rfm_available:
        def _score_series(s: pd.Series, ascending: bool = True) -> pd.Series:
            ranked = s.rank(method="first", ascending=ascending)
            try:
                return pd.qcut(ranked, q=min(4, max(2, len(s.unique()))), labels=False, duplicates="drop") + 1
            except Exception:
                return pd.Series([2] * len(s), index=s.index)

        df["r_score"] = _score_series(df["recency_days"], ascending=False)
        df["f_score"] = _score_series(df["frequency"], ascending=True)
        df["m_score"] = _score_series(df["monetary"], ascending=True)
        # Scale to 1-5 feeling cleanly
        def _label(r: pd.Series) -> str:
            rfm_sum = int(r["r_score"]) + int(r["f_score"]) + int(r["m_score"])
            if r["r_score"] >= 3 and r["f_score"] >= 3 and r["m_score"] >= 3:
                return "Champions"
            if r["f_score"] >= 3 and r["m_score"] >= 2:
                return "Loyal"
            if r["r_score"] >= 3 and r["f_score"] <= 2:
                return "Potential Loyalist"
            if r["r_score"] <= 2 and rfm_sum >= 6:
                return "At Risk"
            return "Hibernating"

        df["segment"] = df.apply(_label, axis=1)
        seg_grp = df.groupby("segment", as_index=False).agg(
            customers=("customer_id", "count"),
            revenue=("monetary", "sum"),
            avg_spend=("monetary", "mean"),
            avg_frequency=("frequency", "mean"),
        ).sort_values("revenue", ascending=False)
        segments = [
            {
                "segment": r["segment"],
                "customers": int(r["customers"]),
                "revenue": round(float(r["revenue"]), 2),
                "avg_spend": round(float(r["avg_spend"]), 2),
                "avg_frequency": round(float(r["avg_frequency"]), 2),
            }
            for _, r in seg_grp.iterrows()
        ]
        df_sorted = df.sort_values("monetary", ascending=False)
        top_customers = df_sorted.head(25).to_dict(orient="records")
    else:
        top_customers = sorted(rows, key=lambda x: x["monetary"], reverse=True)[:25]

    return {
        "data_environment": data_environment,
        "period_days": days,
        "summary": {
            "total_customers": total_cust,
            "new_customers": new_count,
            "returning_customers": returning_count,
            "repeat_purchase_rate_pct": round((returning_count / total_cust) * 100.0, 2) if total_cust > 0 else 0.0,
            "avg_customer_spend": round(float(df["monetary"].mean()), 2),
            "avg_purchase_frequency": round(float(df["frequency"].mean()), 2),
            "avg_clv_observed": round(float(df["monetary"].mean()), 2) if rfm_available else None,
        },
        "rfm_available": rfm_available,
        "rfm_message": None if rfm_available else f"Need at least 10 active customers for RFM segmentation (currently {total_cust}).",
        "segments": segments,
        "top_customers": top_customers,
    }


def get_data_sources_monitoring(db: Session, data_environment: str) -> Dict[str, Any]:
    stores = db.execute(select(Store).where(Store.data_environment == data_environment)).scalars().all()
    sync_rows = db.execute(select(DataSyncStatus).where(DataSyncStatus.data_environment == data_environment)).scalars().all()
    events = db.execute(
        select(WebhookEvent)
        .where(WebhookEvent.data_environment == data_environment)
        .order_by(WebhookEvent.ingested_at.desc())
        .limit(50)
    ).scalars().all()

    total_ev = db.execute(
        select(func.count(WebhookEvent.id)).where(WebhookEvent.data_environment == data_environment)
    ).scalar() or 0
    processed_ev = db.execute(
        select(func.count(WebhookEvent.id)).where(
            WebhookEvent.data_environment == data_environment,
            WebhookEvent.status == "processed",
        )
    ).scalar() or 0
    failed_ev = db.execute(
        select(func.count(WebhookEvent.id)).where(
            WebhookEvent.data_environment == data_environment,
            WebhookEvent.status.in_(["failed", "dead_letter"]),
        )
    ).scalar() or 0
    pending_ev = db.execute(
        select(func.count(WebhookEvent.id)).where(
            WebhookEvent.data_environment == data_environment,
            WebhookEvent.status.in_(["pending", "processing"]),
        )
    ).scalar() or 0
    last_ev = db.execute(
        select(func.max(WebhookEvent.ingested_at)).where(WebhookEvent.data_environment == data_environment)
    ).scalar()

    success_rate = round((processed_ev / total_ev) * 100.0, 2) if total_ev > 0 else None

    return {
        "data_environment": data_environment,
        "metrics": {
            "total_events": int(total_ev),
            "processed_events": int(processed_ev),
            "failed_events": int(failed_ev),
            "pending_events": int(pending_ev),
            "success_rate_pct": success_rate,
            "last_event_received_at": last_ev.isoformat() if last_ev else None,
        },
        "stores": [
            {
                "id": s.id,
                "name": s.name,
                "provider": s.provider,
                "city": s.city,
                "country": s.country,
                "currency": s.currency,
                "connection_status": s.connection_status,
                "data_environment": s.data_environment,
                "updated_at": s.updated_at.isoformat(),
            }
            for s in stores
        ],
        "sync_statuses": [
            {
                "id": r.id,
                "store_id": r.store_id,
                "provider": r.provider,
                "resource_type": r.resource_type,
                "status": r.status,
                "last_successful_sync_at": r.last_successful_sync_at.isoformat() if r.last_successful_sync_at else None,
                "last_event_received_at": r.last_event_received_at.isoformat() if r.last_event_received_at else None,
                "records_synced": r.records_synced,
                "error_count": r.error_count,
                "last_error": r.last_error,
            }
            for r in sync_rows
        ],
        "recent_events": [
            {
                "id": e.id,
                "provider": e.provider,
                "topic": e.topic,
                "external_event_id": e.external_event_id,
                "signature_valid": e.signature_valid,
                "status": e.status,
                "retry_count": e.retry_count,
                "error_message": e.error_message,
                "event_time": e.event_time.isoformat(),
                "ingested_at": e.ingested_at.isoformat(),
                "processed_at": e.processed_at.isoformat() if e.processed_at else None,
            }
            for e in events
        ],
    }


# ============================================================
# Safe, Allowlisted SQL Analytics Lab (Read-Only Parameterized)
# ============================================================
SQL_LAB_CATALOG: List[Dict[str, str]] = [
    {
        "id": "monthly_revenue",
        "title": "Monthly Revenue",
        "description": "Monthly gross sales, discounts, refunds, net revenue, and order counts.",
        "sql": """SELECT
    SUBSTR(CAST(event_time AS TEXT), 1, 7) AS month,
    COUNT(DISTINCT id) AS orders,
    SUM(total_units) AS units_sold,
    ROUND(SUM(gross_amount), 2) AS gross_sales,
    ROUND(SUM(discount_amount), 2) AS discounts,
    ROUND(SUM(refund_amount), 2) AS refunds,
    ROUND(SUM(net_amount), 2) AS net_revenue
FROM orders
WHERE data_environment = :env
  AND status IN ('completed', 'partially_refunded')
GROUP BY SUBSTR(CAST(event_time AS TEXT), 1, 7)
ORDER BY month DESC""",
    },
    {
        "id": "top_10_products",
        "title": "Top 10 Products",
        "description": "Highest-revenue SKUs with unit volume and cost-aware gross margin.",
        "sql": """SELECT
    oi.sku,
    oi.product_name,
    COALESCE(oi.category_name, 'Uncategorized') AS category,
    SUM(oi.quantity) AS units_sold,
    ROUND(SUM(oi.line_net), 2) AS net_revenue,
    CASE
        WHEN COUNT(oi.line_cost) = COUNT(*) AND SUM(oi.line_net) > 0
        THEN ROUND(((SUM(oi.line_net) - SUM(oi.line_cost)) / SUM(oi.line_net)) * 100.0, 2)
        ELSE NULL
    END AS gross_margin_pct
FROM order_items oi
JOIN orders o ON o.id = oi.order_id
WHERE oi.data_environment = :env
  AND o.status IN ('completed', 'partially_refunded')
GROUP BY oi.sku, oi.product_name, COALESCE(oi.category_name, 'Uncategorized')
ORDER BY net_revenue DESC
LIMIT 10""",
    },
    {
        "id": "category_performance",
        "title": "Category Performance",
        "description": "Revenue, order volume, units sold, and discounts aggregated by category.",
        "sql": """SELECT
    COALESCE(oi.category_name, 'Uncategorized') AS category,
    COUNT(DISTINCT oi.order_id) AS orders,
    SUM(oi.quantity) AS units_sold,
    ROUND(SUM(oi.line_net), 2) AS net_revenue,
    ROUND(SUM(oi.discount_amount), 2) AS discounts
FROM order_items oi
JOIN orders o ON o.id = oi.order_id
WHERE oi.data_environment = :env
  AND o.status IN ('completed', 'partially_refunded')
GROUP BY COALESCE(oi.category_name, 'Uncategorized')
ORDER BY net_revenue DESC""",
    },
    {
        "id": "repeat_customers",
        "title": "Repeat Customers",
        "description": "Pseudonymous customers with 2 or more completed orders ranked by spend.",
        "sql": """SELECT
    c.customer_ref,
    c.display_label,
    c.region,
    COUNT(o.id) AS order_count,
    ROUND(SUM(o.net_amount), 2) AS lifetime_spend,
    ROUND(AVG(o.net_amount), 2) AS avg_order_value
FROM customers c
JOIN orders o ON o.customer_id = c.id
WHERE c.data_environment = :env
  AND o.status IN ('completed', 'partially_refunded')
GROUP BY c.customer_ref, c.display_label, c.region
HAVING COUNT(o.id) >= 2
ORDER BY lifetime_spend DESC
LIMIT 25""",
    },
    {
        "id": "inventory_turnover",
        "title": "Inventory Turnover",
        "description": "Ratio of units sold to current on-hand inventory per SKU.",
        "sql": """SELECT
    p.sku,
    p.name AS product_name,
    COALESCE(pc.name, 'Uncategorized') AS category,
    i.on_hand_qty,
    i.available_qty,
    COALESCE(s.units_sold, 0) AS units_sold,
    ROUND(CASE WHEN i.on_hand_qty > 0 THEN CAST(COALESCE(s.units_sold, 0) AS REAL) / i.on_hand_qty ELSE 0 END, 2) AS turnover_ratio
FROM inventory i
JOIN products p ON p.id = i.product_id
LEFT JOIN product_categories pc ON pc.id = p.category_id
LEFT JOIN (
    SELECT oi.product_id, SUM(oi.quantity) AS units_sold
    FROM order_items oi
    JOIN orders o ON o.id = oi.order_id
    WHERE oi.data_environment = :env
      AND o.status IN ('completed', 'partially_refunded')
    GROUP BY oi.product_id
) s ON s.product_id = p.id
WHERE i.data_environment = :env
ORDER BY turnover_ratio DESC""",
    },
    {
        "id": "low_stock_products",
        "title": "Low-Stock Products",
        "description": "Products currently at or below their configured reorder point.",
        "sql": """SELECT
    st.name AS store_name,
    p.sku,
    p.name AS product_name,
    i.available_qty,
    i.reorder_point,
    i.safety_stock,
    p.lead_time_days,
    CASE
        WHEN i.available_qty <= 0 THEN 'OUT_OF_STOCK'
        WHEN i.available_qty <= i.reorder_point THEN 'REORDER_NOW'
        ELSE 'HEALTHY'
    END AS stock_status
FROM inventory i
JOIN products p ON p.id = i.product_id
JOIN stores st ON st.id = i.store_id
WHERE i.data_environment = :env
  AND i.available_qty <= i.reorder_point
ORDER BY i.available_qty ASC""",
    },
    {
        "id": "store_comparisons",
        "title": "Store Comparisons",
        "description": "Side-by-side revenue, order volume, and AOV across stores in this environment.",
        "sql": """SELECT
    st.name AS store_name,
    st.provider,
    st.city,
    st.connection_status,
    COUNT(DISTINCT o.id) AS orders,
    COALESCE(SUM(o.total_units), 0) AS units_sold,
    ROUND(COALESCE(SUM(o.net_amount), 0), 2) AS net_revenue,
    ROUND(COALESCE(AVG(o.net_amount), 0), 2) AS avg_order_value
FROM stores st
LEFT JOIN orders o
    ON o.store_id = st.id
    AND o.status IN ('completed', 'partially_refunded')
WHERE st.data_environment = :env
GROUP BY st.id, st.name, st.provider, st.city, st.connection_status
ORDER BY net_revenue DESC""",
    },
]


def run_sql_lab_query(db: Session, query_id: str, data_environment: str) -> Dict[str, Any]:
    entry = next((q for q in SQL_LAB_CATALOG if q["id"] == query_id), None)
    if not entry:
        raise ValueError(f"Unknown SQL Lab query id: {query_id}")
    result = db.execute(text(entry["sql"]), {"env": data_environment})
    columns = list(result.keys())
    rows = [dict(zip(columns, [round(v, 2) if isinstance(v, float) else (str(v) if isinstance(v, Decimal) else v) for v in r])) for r in result.fetchall()]
    return {
        "id": entry["id"],
        "title": entry["title"],
        "description": entry["description"],
        "sql": entry["sql"],
        "data_environment": data_environment,
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
    }
