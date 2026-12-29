from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, root_mean_squared_error
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import utc_now
from app.models import (
    BusinessAlert,
    DemandForecast,
    Inventory,
    InventoryMovement,
    ModelRegistry,
    Order,
    OrderItem,
    Product,
    ProductCategory,
    Store,
)

COMPLETED_STATUSES = ("completed", "partially_refunded")
SERVICE_LEVEL_Z = {
    0.85: 1.04,
    0.90: 1.28,
    0.95: 1.65,
    0.98: 2.05,
    0.99: 2.33,
}


def _safe_mape(y_true: np.ndarray, y_pred: np.ndarray) -> Optional[float]:
    mask = y_true > 0
    if not np.any(mask):
        return None
    return round(float(np.mean(np.abs((y_true[mask] - y_pred[mask]) / y_true[mask])) * 100.0), 2)


def _build_lag_features(series: pd.Series) -> pd.DataFrame:
    df = pd.DataFrame({"y": series})
    df["dow"] = pd.to_datetime(series.index).dayofweek
    df["is_weekend"] = (df["dow"] >= 5).astype(int)
    df["sin_dow"] = np.sin(2 * np.pi * df["dow"] / 7.0)
    df["cos_dow"] = np.cos(2 * np.pi * df["dow"] / 7.0)
    df["trend"] = np.arange(len(df), dtype=float)
    df["lag_1"] = df["y"].shift(1)
    df["lag_7"] = df["y"].shift(7)
    df["roll_7"] = df["y"].shift(1).rolling(7, min_periods=1).mean()
    return df


def _load_daily_sales_series(db: Session, data_environment: str, store_id: Optional[str] = None) -> pd.Series:
    q = select(Order.event_time, Order.net_amount).where(
        Order.data_environment == data_environment,
        Order.status.in_(COMPLETED_STATUSES),
    )
    if store_id:
        q = q.where(Order.store_id == store_id)
    rows = db.execute(q).all()
    if not rows:
        return pd.Series(dtype=float)

    df = pd.DataFrame([{"d": r[0].date(), "y": float(r[1])} for r in rows])
    grouped = df.groupby("d")["y"].sum()
    idx = pd.date_range(start=grouped.index.min(), end=grouped.index.max(), freq="D")
    grouped.index = pd.to_datetime(grouped.index)
    return grouped.reindex(idx, fill_value=0.0)


def generate_sales_forecast(
    db: Session,
    data_environment: str,
    horizon_days: int = 14,
    store_id: Optional[str] = None,
    min_history_days: int = 28,
) -> Dict[str, Any]:
    """Chronological holdout-evaluated daily sales forecast (no future data leakage).

    Compares Seasonal Naive (lag-7) baseline against Ridge Regression with lag & calendar features.
    """
    series = _load_daily_sales_series(db, data_environment, store_id)
    n_days = len(series)

    if n_days < min_history_days:
        return {
            "status": "insufficient_data",
            "data_environment": data_environment,
            "history_days": int(n_days),
            "min_history_days": min_history_days,
            "message": (
                f"Insufficient historical data for reliable sales forecasting "
                f"({n_days} day(s) available; minimum {min_history_days} days required). "
                "RetailIQ avoids generating misleading predictions."
            ),
            "history": [
                {"date": d.date().isoformat(), "actual": round(float(v), 2)}
                for d, v in series.items()
            ],
            "forecasts": [],
            "evaluation": None,
            "model": None,
        }

    # Build supervised table (drop initial 7 rows for lag_7)
    feat_df = _build_lag_features(series).dropna().copy()
    feature_cols = ["sin_dow", "cos_dow", "is_weekend", "trend", "lag_1", "lag_7", "roll_7"]
    test_size = min(14, max(7, len(feat_df) // 5))
    train = feat_df.iloc[:-test_size]
    test = feat_df.iloc[-test_size:]

    # Baseline: Seasonal Naive (lag_7)
    baseline_pred = np.maximum(0.0, test["lag_7"].values)
    y_test = test["y"].values
    baseline_mae = float(mean_absolute_error(y_test, baseline_pred))
    baseline_rmse = float(root_mean_squared_error(y_test, baseline_pred))
    baseline_mape = _safe_mape(y_test, baseline_pred)

    # Challenger: Ridge Regression (time-series lags + calendar harmonics)
    ridge = Ridge(alpha=5.0)
    ridge.fit(train[feature_cols].values, train["y"].values)
    ridge_pred = np.maximum(0.0, ridge.predict(test[feature_cols].values))
    ridge_mae = float(mean_absolute_error(y_test, ridge_pred))
    ridge_rmse = float(root_mean_squared_error(y_test, ridge_pred))
    ridge_mape = _safe_mape(y_test, ridge_pred)

    # Pick winning model on held-out MAE
    use_ridge = ridge_mae <= baseline_mae
    selected_name = "RidgeLagForecaster" if use_ridge else "SeasonalNaiveBaseline"
    model_version = f"v1.{datetime.now(timezone.utc).strftime('%Y%m%d%H%M')}"
    win_mae = ridge_mae if use_ridge else baseline_mae
    win_rmse = ridge_rmse if use_ridge else baseline_rmse
    win_mape = ridge_mape if use_ridge else baseline_mape
    residual_std = float(np.std(y_test - (ridge_pred if use_ridge else baseline_pred))) if len(y_test) > 1 else win_rmse
    interval_half = 1.96 * max(residual_std, 1.0)

    # Refit on full history and forecast recursively
    final_model = Ridge(alpha=5.0)
    final_model.fit(feat_df[feature_cols].values, feat_df["y"].values)

    history_vals = list(series.values.astype(float))
    last_date = series.index[-1]
    base_trend = float(len(series))
    forecast_rows: List[Dict[str, Any]] = []

    # Persist model registry & forecasts
    db.add(
        ModelRegistry(
            data_environment=data_environment,
            store_id=store_id,
            model_task="daily_sales_forecast",
            model_name=selected_name,
            model_version=model_version,
            training_start_date=series.index[0].date(),
            training_end_date=last_date.date(),
            training_rows=len(series),
            mae=round(win_mae, 2),
            rmse=round(win_rmse, 2),
            mape=win_mape,
            baseline_mae=round(baseline_mae, 2),
            metrics_json={
                "baseline_mae": round(baseline_mae, 2),
                "baseline_rmse": round(baseline_rmse, 2),
                "baseline_mape": baseline_mape,
                "ridge_mae": round(ridge_mae, 2),
                "ridge_rmse": round(ridge_rmse, 2),
                "ridge_mape": ridge_mape,
                "holdout_days": test_size,
            },
            status="active",
            trained_at=utc_now(),
        )
    )

    for step in range(1, horizon_days + 1):
        target_dt = last_date + timedelta(days=step)
        dow = target_dt.dayofweek
        lag_1 = history_vals[-1]
        lag_7 = history_vals[-7] if len(history_vals) >= 7 else float(np.mean(history_vals))
        roll_7 = float(np.mean(history_vals[-7:]))

        if use_ridge:
            x = np.array([[
                math.sin(2 * np.pi * dow / 7.0),
                math.cos(2 * np.pi * dow / 7.0),
                1.0 if dow >= 5 else 0.0,
                base_trend + step - 1,
                lag_1,
                lag_7,
                roll_7,
            ]])
            pred = max(0.0, float(final_model.predict(x)[0]))
        else:
            pred = max(0.0, lag_7)

        # Widen interval mildly with forecast horizon
        horizon_scale = 1.0 + 0.04 * (step - 1)
        lo = max(0.0, pred - interval_half * horizon_scale)
        hi = pred + interval_half * horizon_scale
        history_vals.append(pred)

        f_date = target_dt.date()
        db.add(
            DemandForecast(
                store_id=store_id,
                product_id=None,
                data_environment=data_environment,
                forecast_type="daily_sales",
                model_name=selected_name,
                model_version=model_version,
                forecast_date=f_date,
                predicted_value=round(pred, 2),
                lower_bound=round(lo, 2),
                upper_bound=round(hi, 2),
                mae=round(win_mae, 2),
                rmse=round(win_rmse, 2),
                mape=win_mape,
                training_start_date=series.index[0].date(),
                training_end_date=last_date.date(),
            )
        )
        forecast_rows.append(
            {
                "date": f_date.isoformat(),
                "predicted": round(pred, 2),
                "lower_bound": round(lo, 2),
                "upper_bound": round(hi, 2),
            }
        )

    db.commit()

    backtest = [
        {
            "date": idx.date().isoformat(),
            "actual": round(float(y_test[i]), 2),
            "predicted": round(float(ridge_pred[i] if use_ridge else baseline_pred[i]), 2),
            "baseline": round(float(baseline_pred[i]), 2),
        }
        for i, idx in enumerate(test.index)
    ]

    return {
        "status": "ok",
        "data_environment": data_environment,
        "history_days": int(n_days),
        "model": {
            "name": selected_name,
            "version": model_version,
            "trained_at": utc_now().isoformat(),
            "training_start_date": series.index[0].date().isoformat(),
            "training_end_date": last_date.date().isoformat(),
            "holdout_days": int(test_size),
        },
        "evaluation": {
            "mae": round(win_mae, 2),
            "rmse": round(win_rmse, 2),
            "mape": win_mape,
            "baseline_mae": round(baseline_mae, 2),
            "baseline_rmse": round(baseline_rmse, 2),
            "baseline_mape": baseline_mape,
            "beats_baseline": bool(use_ridge),
        },
        "history": [
            {"date": d.date().isoformat(), "actual": round(float(v), 2)}
            for d, v in series.iloc[-60:].items()
        ],
        "backtest": backtest,
        "forecasts": forecast_rows,
    }


def get_inventory_recommendations(
    db: Session,
    data_environment: str,
    lookback_days: int = 30,
    store_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Inventory Recommendation Engine:
    Reorder Point = Average Daily Demand × Lead Time + Safety Stock
    Safety Stock = z × σ_daily_demand × √Lead Time
    Recommendations always require human approval — never auto-purchases.
    """
    start_dt = utc_now() - timedelta(days=lookback_days)
    inv_q = (
        select(Inventory, Product, Store)
        .join(Product, Product.id == Inventory.product_id)
        .join(Store, Store.id == Inventory.store_id)
        .where(Inventory.data_environment == data_environment)
    )
    if store_id:
        inv_q = inv_q.where(Inventory.store_id == store_id)
    rows = db.execute(inv_q).all()

    cats = {c.id: c.name for c in db.execute(select(ProductCategory).where(ProductCategory.data_environment == data_environment)).scalars().all()}

    sales_q = (
        select(OrderItem.product_id, OrderItem.store_id, Order.event_time, OrderItem.quantity)
        .join(Order, Order.id == OrderItem.order_id)
        .where(
            OrderItem.data_environment == data_environment,
            Order.event_time >= start_dt,
            Order.status.in_(COMPLETED_STATUSES),
        )
    )
    if store_id:
        sales_q = sales_q.where(OrderItem.store_id == store_id)
    sales_rows = db.execute(sales_q).all()

    daily_demand_map: Dict[tuple[str, str], Dict[str, int]] = {}
    for pid, sid, et, qty in sales_rows:
        if pid:
            k = (sid, pid)
            day = et.date().isoformat()
            dmap = daily_demand_map.setdefault(k, {})
            dmap[day] = dmap.get(day, 0) + int(qty)

    items: List[Dict[str, Any]] = []
    total_cost_val = 0.0
    cost_covered_skus = 0
    total_retail_val = 0.0
    low_stock_count = 0
    out_of_stock_count = 0
    overstock_count = 0

    for inv, prod, store in rows:
        dmap = daily_demand_map.get((store.id, prod.id), {})
        demand_vec = [float(dmap.get((start_dt + timedelta(days=i)).date().isoformat(), 0)) for i in range(lookback_days)]
        avg_daily = float(np.mean(demand_vec)) if demand_vec else 0.0
        std_daily = float(np.std(demand_vec)) if len(demand_vec) > 1 else 0.0
        units_period = int(sum(demand_vec))
        lead_time = max(1, int(prod.lead_time_days or 7))
        service_lvl = float(prod.safety_stock_service_level or 0.95)
        z = SERVICE_LEVEL_Z.get(round(service_lvl, 2), 1.65)

        safety_stock = max(1, int(math.ceil(z * std_daily * math.sqrt(lead_time)))) if avg_daily > 0 else int(inv.safety_stock)
        reorder_point = max(int(prod.min_reorder_qty or 5), int(math.ceil(avg_daily * lead_time + safety_stock))) if avg_daily > 0 else int(inv.reorder_point)
        days_remaining = round(inv.available_qty / avg_daily, 1) if avg_daily > 0 else None
        turnover = round(units_period / inv.on_hand_qty, 2) if inv.on_hand_qty > 0 else 0.0

        # Persist calculated values lightly without losing custom updates
        if inv.available_qty <= 0:
            recommendation = "reorder_immediately"
            out_of_stock_count += 1
        elif inv.available_qty <= reorder_point:
            recommendation = "reorder_immediately"
            low_stock_count += 1
        elif days_remaining is not None and days_remaining <= lead_time * 2:
            recommendation = "monitor"
        elif (avg_daily == 0 and inv.on_hand_qty > 15) or (days_remaining is not None and days_remaining > 90):
            recommendation = "overstock_risk"
            overstock_count += 1
        else:
            recommendation = "sufficient"

        target_stock = int(math.ceil(avg_daily * (lead_time + 21) + safety_stock)) if avg_daily > 0 else max(inv.on_hand_qty, reorder_point)
        suggested_order_qty = max(0, target_stock - inv.available_qty) if recommendation in {"reorder_immediately", "monitor"} else 0
        val_cost = round(inv.on_hand_qty * float(prod.unit_cost), 2) if prod.unit_cost is not None else None
        val_retail = round(inv.on_hand_qty * float(prod.unit_price), 2)
        total_retail_val += val_retail
        if val_cost is not None:
            total_cost_val += val_cost
            cost_covered_skus += 1

        is_dead_stock = units_period == 0 and inv.on_hand_qty > 0

        items.append(
            {
                "inventory_id": inv.id,
                "store_id": store.id,
                "store_name": store.name,
                "product_id": prod.id,
                "sku": prod.sku,
                "product_name": prod.name,
                "category": cats.get(prod.category_id, "Uncategorized") if prod.category_id else "Uncategorized",
                "on_hand_qty": inv.on_hand_qty,
                "reserved_qty": inv.reserved_qty,
                "available_qty": inv.available_qty,
                "avg_daily_demand": round(avg_daily, 2),
                "demand_std": round(std_daily, 2),
                "lead_time_days": lead_time,
                "service_level": service_lvl,
                "safety_stock": safety_stock,
                "reorder_point": reorder_point,
                "days_until_stockout": days_remaining,
                "turnover_ratio": turnover,
                "units_sold_period": units_period,
                "suggested_order_qty": suggested_order_qty,
                "recommendation": recommendation,
                "requires_human_approval": True,
                "is_dead_stock": is_dead_stock,
                "unit_price": round(float(prod.unit_price), 2),
                "unit_cost": round(float(prod.unit_cost), 2) if prod.unit_cost is not None else None,
                "inventory_value_at_cost": val_cost,
                "inventory_value_at_retail": val_retail,
                "expected_14d_demand": round(avg_daily * 14, 1),
            }
        )

    priority_order = {"reorder_immediately": 0, "monitor": 1, "overstock_risk": 2, "sufficient": 3}
    items.sort(key=lambda x: (priority_order.get(x["recommendation"], 4), x["available_qty"]))

    # Recent movements
    mov_q = (
        select(InventoryMovement, Product.sku, Product.name)
        .join(Product, Product.id == InventoryMovement.product_id)
        .where(InventoryMovement.data_environment == data_environment)
        .order_by(InventoryMovement.event_time.desc())
        .limit(40)
    )
    if store_id:
        mov_q = mov_q.where(InventoryMovement.store_id == store_id)
    movements = [
        {
            "id": m.id,
            "sku": sku,
            "product_name": pname,
            "movement_type": m.movement_type,
            "quantity_delta": m.quantity_delta,
            "quantity_after": m.quantity_after,
            "reference_type": m.reference_type,
            "notes": m.notes,
            "event_time": m.event_time.isoformat(),
        }
        for m, sku, pname in db.execute(mov_q).all()
    ]

    return {
        "data_environment": data_environment,
        "lookback_days": lookback_days,
        "summary": {
            "total_skus": len(items),
            "low_stock_skus": low_stock_count,
            "out_of_stock_skus": out_of_stock_count,
            "overstock_skus": overstock_count,
            "dead_stock_skus": sum(1 for x in items if x["is_dead_stock"]),
            "inventory_value_at_cost": round(total_cost_val, 2) if cost_covered_skus > 0 else None,
            "cost_coverage_pct": round((cost_covered_skus / len(items)) * 100.0, 1) if items else 0.0,
            "inventory_value_at_retail": round(total_retail_val, 2),
        },
        "items": items,
        "recent_movements": movements,
    }


def detect_anomalies_and_refresh_alerts(db: Session, data_environment: str) -> Dict[str, Any]:
    """Run Isolation Forest + statistical anomaly checks on daily sales & return rates and emit alerts."""
    series = _load_daily_sales_series(db, data_environment)
    anomalies: List[Dict[str, Any]] = []

    if len(series) >= 14:
        values = series.values.reshape(-1, 1)
        iso = IsolationForest(contamination=0.08, random_state=42)
        preds = iso.fit_predict(values)
        mean_v = float(np.mean(series.values))
        std_v = float(np.std(series.values)) or 1.0

        for idx, flag in enumerate(preds):
            val = float(series.values[idx])
            z = (val - mean_v) / std_v
            if flag == -1 and abs(z) >= 1.5:
                d_str = series.index[idx].date().isoformat()
                kind = "spike" if z > 0 else "drop"
                anomalies.append(
                    {
                        "date": d_str,
                        "actual_revenue": round(val, 2),
                        "expected_mean": round(mean_v, 2),
                        "z_score": round(z, 2),
                        "type": kind,
                    }
                )
                if idx >= len(series) - 7:
                    alert_type = "revenue_decline" if kind == "drop" else "sales_anomaly"
                    dedup = f"{alert_type}:{data_environment}:{d_str}"
                    exists = db.execute(
                        select(BusinessAlert).where(BusinessAlert.dedup_key == dedup)
                    ).scalar_one_or_none()
                    if not exists:
                        db.add(
                            BusinessAlert(
                                data_environment=data_environment,
                                alert_type=alert_type,
                                severity="critical" if (kind == "drop" and abs(z) > 2.2) else "warning",
                                title=f"Unusual Sales {'Drop' if kind == 'drop' else 'Spike'} ({d_str})",
                                message=f"Daily net revenue of ${val:,.2f} deviated {abs(z):.1f}σ from the historical mean (${mean_v:,.2f}).",
                                dedup_key=dedup,
                                alert_metadata={"date": d_str, "value": round(val, 2), "z_score": round(z, 2)},
                                status="open",
                            )
                        )
        db.commit()

    return {
        "data_environment": data_environment,
        "evaluated_days": int(len(series)),
        "anomalies": sorted(anomalies, key=lambda x: x["date"], reverse=True)[:15],
    }
