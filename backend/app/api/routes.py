from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics.engine import (
    SQL_LAB_CATALOG,
    get_customer_intelligence,
    get_data_sources_monitoring,
    get_executive_overview,
    get_product_intelligence,
    get_sales_intelligence,
    run_sql_lab_query,
)
from app.api.deps import get_allowed_store_ids, get_current_user, require_role, validate_data_env
from app.core.database import get_db
from app.core.security import create_access_token, hash_password, utc_now, verify_password
from app.forecasting.engine import (
    detect_anomalies_and_refresh_alerts,
    generate_sales_forecast,
    get_inventory_recommendations,
)
from app.ingestion.engine import (
    apply_inventory_level,
    process_pending_events,
    upsert_normalized_order,
    upsert_normalized_product,
)
from app.integrations.registry import get_connector, list_connector_statuses
from app.models import (
    AuditLog,
    BusinessAlert,
    DataSyncStatus,
    IngestionLog,
    Inventory,
    ModelRegistry,
    Product,
    Store,
    User,
    WebhookEvent,
)
from app.services.audit import record_audit
from app.services.demo_seed import emit_live_demo_order, seed_demo_environment
from app.services.realtime import realtime_hub

router = APIRouter(prefix="/api/v1")


# ============================================================
# Request Schemas
# ============================================================
class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=1)


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=8, max_length=128)


class InventoryPolicyUpdate(BaseModel):
    lead_time_days: int = Field(ge=1, le=180)
    safety_stock_service_level: float = Field(ge=0.85, le=0.99)
    min_reorder_qty: int = Field(ge=1, le=10000)


class AlertStatusUpdate(BaseModel):
    status: str = Field(pattern="^(open|acknowledged|resolved)$")


# ============================================================
# Authentication & User Info
# ============================================================
@router.post("/auth/login", tags=["Auth"])
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    user = db.execute(select(User).where(User.email == body.email.lower().strip())).scalar_one_or_none()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")

    user.last_login_at = utc_now()
    db.commit()
    token = create_access_token(subject=user.id, role=user.role, store_ids=user.store_ids)
    record_audit(
        db,
        action="auth.login",
        resource_type="user",
        resource_id=user.id,
        user_id=user.id,
        user_email=user.email,
        ip_address=request.client.host if request.client else None,
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "role": user.role,
            "store_ids": user.store_ids or [],
        },
    }


@router.post("/auth/register", status_code=status.HTTP_201_CREATED, tags=["Auth"])
def register(body: RegisterRequest, db: Session = Depends(get_db)):
    email = body.email.lower().strip()
    existing = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.")
    user = User(
        email=email,
        full_name=body.full_name.strip(),
        password_hash=hash_password(body.password),
        role="analyst",
        is_active=True,
    )
    db.add(user)
    db.commit()
    token = create_access_token(subject=user.id, role=user.role, store_ids=[])
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": user.id, "email": user.email, "full_name": user.full_name, "role": user.role},
    }


@router.get("/auth/me", tags=["Auth"])
def get_me(user: User = Depends(get_current_user)):
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "store_ids": user.store_ids or [],
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
    }


# ============================================================
# Analytics Pages 1–5
# ============================================================
@router.get("/analytics/overview", tags=["Analytics"])
def api_overview(
    days: int = Query(default=30, ge=1, le=365),
    store_id: Optional[str] = Query(default=None),
    data_environment: str = Depends(validate_data_env),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_executive_overview(
        db,
        data_environment=data_environment,
        days=days,
        store_id=store_id,
        allowed_store_ids=get_allowed_store_ids(user),
    )


@router.get("/analytics/sales", tags=["Analytics"])
def api_sales(
    days: int = Query(default=30, ge=1, le=365),
    store_id: Optional[str] = Query(default=None),
    channel: Optional[str] = Query(default=None),
    data_environment: str = Depends(validate_data_env),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_sales_intelligence(
        db,
        data_environment=data_environment,
        days=days,
        store_id=store_id,
        channel=channel,
        allowed_store_ids=get_allowed_store_ids(user),
    )


@router.get("/analytics/inventory", tags=["Analytics"])
def api_inventory(
    lookback_days: int = Query(default=30, ge=7, le=180),
    store_id: Optional[str] = Query(default=None),
    data_environment: str = Depends(validate_data_env),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_inventory_recommendations(
        db,
        data_environment=data_environment,
        lookback_days=lookback_days,
        store_id=store_id,
    )


@router.patch("/inventory/{product_id}/policy", tags=["Inventory"])
def api_update_inventory_policy(
    product_id: str,
    body: InventoryPolicyUpdate,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    prod = db.get(Product, product_id)
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found.")
    prod.lead_time_days = body.lead_time_days
    prod.safety_stock_service_level = body.safety_stock_service_level
    prod.min_reorder_qty = body.min_reorder_qty
    db.commit()
    record_audit(
        db,
        action="inventory.policy_updated",
        resource_type="product",
        resource_id=prod.id,
        user_id=user.id,
        user_email=user.email,
        details=body.model_dump(),
    )
    return {"status": "updated", "product_id": prod.id, **body.model_dump()}


@router.get("/analytics/products", tags=["Analytics"])
def api_products(
    days: int = Query(default=30, ge=1, le=365),
    store_id: Optional[str] = Query(default=None),
    data_environment: str = Depends(validate_data_env),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_product_intelligence(
        db,
        data_environment=data_environment,
        days=days,
        store_id=store_id,
        allowed_store_ids=get_allowed_store_ids(user),
    )


@router.get("/analytics/customers", tags=["Analytics"])
def api_customers(
    days: int = Query(default=90, ge=7, le=365),
    store_id: Optional[str] = Query(default=None),
    data_environment: str = Depends(validate_data_env),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_customer_intelligence(
        db,
        data_environment=data_environment,
        days=days,
        store_id=store_id,
        allowed_store_ids=get_allowed_store_ids(user),
    )


# ============================================================
# Page 6: Forecasting, Anomalies & Model Monitoring
# ============================================================
@router.get("/forecasting/sales", tags=["Forecasting"])
def api_sales_forecast(
    horizon_days: int = Query(default=14, ge=7, le=60),
    store_id: Optional[str] = Query(default=None),
    data_environment: str = Depends(validate_data_env),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    result = generate_sales_forecast(
        db,
        data_environment=data_environment,
        horizon_days=horizon_days,
        store_id=store_id,
    )
    anomalies = detect_anomalies_and_refresh_alerts(db, data_environment=data_environment)
    registry = db.execute(
        select(ModelRegistry)
        .where(ModelRegistry.data_environment == data_environment)
        .order_by(ModelRegistry.trained_at.desc())
        .limit(10)
    ).scalars().all()
    result["anomalies"] = anomalies["anomalies"]
    result["model_registry"] = [
        {
            "id": m.id,
            "model_task": m.model_task,
            "model_name": m.model_name,
            "model_version": m.model_version,
            "training_rows": m.training_rows,
            "mae": m.mae,
            "rmse": m.rmse,
            "mape": m.mape,
            "baseline_mae": m.baseline_mae,
            "trained_at": m.trained_at.isoformat(),
            "status": m.status,
        }
        for m in registry
    ]
    return result


@router.post("/forecasting/retrain", tags=["Forecasting"])
def api_retrain_forecast(
    horizon_days: int = Query(default=14, ge=7, le=60),
    data_environment: str = Depends(validate_data_env),
    user: User = Depends(require_role("analyst")),
    db: Session = Depends(get_db),
):
    res = generate_sales_forecast(db, data_environment=data_environment, horizon_days=horizon_days)
    record_audit(
        db,
        action="ml.retrain",
        resource_type="model",
        user_id=user.id,
        user_email=user.email,
        details={"data_environment": data_environment, "status": res["status"]},
    )
    return res


# ============================================================
# Page 7: Business Alerts
# ============================================================
@router.get("/alerts", tags=["Alerts"])
def api_list_alerts(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    data_environment: str = Depends(validate_data_env),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = (
        select(BusinessAlert)
        .where(BusinessAlert.data_environment == data_environment)
        .order_by(BusinessAlert.created_at.desc())
        .limit(100)
    )
    if status_filter and status_filter != "all":
        q = q.where(BusinessAlert.status == status_filter)
    rows = db.execute(q).scalars().all()
    return {
        "data_environment": data_environment,
        "alerts": [
            {
                "id": a.id,
                "store_id": a.store_id,
                "product_id": a.product_id,
                "alert_type": a.alert_type,
                "severity": a.severity,
                "title": a.title,
                "message": a.message,
                "status": a.status,
                "metadata": a.alert_metadata or {},
                "created_at": a.created_at.isoformat(),
                "acknowledged_at": a.acknowledged_at.isoformat() if a.acknowledged_at else None,
                "resolved_at": a.resolved_at.isoformat() if a.resolved_at else None,
            }
            for a in rows
        ],
    }


@router.patch("/alerts/{alert_id}", tags=["Alerts"])
def api_update_alert(
    alert_id: str,
    body: AlertStatusUpdate,
    user: User = Depends(require_role("analyst")),
    db: Session = Depends(get_db),
):
    alert = db.get(BusinessAlert, alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found.")
    alert.status = body.status
    now = utc_now()
    if body.status == "acknowledged":
        alert.acknowledged_at = now
    elif body.status == "resolved":
        alert.resolved_at = now
    db.commit()
    return {"id": alert.id, "status": alert.status}


# ============================================================
# Page 8: Data Sources, Connectors & Monitoring
# ============================================================
@router.get("/integrations/status", tags=["Integrations"])
async def api_integrations_status(
    data_environment: str = Depends(validate_data_env),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    connectors = list_connector_statuses()
    monitoring = get_data_sources_monitoring(db, data_environment=data_environment)
    return {
        "data_environment": data_environment,
        "connectors": connectors,
        "monitoring": monitoring,
    }


@router.post("/integrations/{provider}/check", tags=["Integrations"])
async def api_check_connector(
    provider: str,
    user: User = Depends(require_role("analyst")),
):
    try:
        conn = get_connector(provider)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    health = await conn.health_check()
    return {
        "provider": health.provider,
        "environment": health.environment,
        "configured": health.configured,
        "status": health.status,
        "message": health.message,
        "missing_fields": health.missing_fields,
        "setup_docs_url": health.setup_docs_url,
        "checked_at": health.checked_at.isoformat() if health.checked_at else None,
    }


@router.post("/integrations/{provider}/sync", tags=["Integrations"])
async def api_manual_sync(
    provider: str,
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    if provider not in {"square", "shopify"}:
        raise HTTPException(status_code=400, detail="Unsupported provider. Use 'square' or 'shopify'.")
    conn = get_connector(provider)
    if not conn.is_configured():
        return {
            "status": "configuration_required",
            "provider": provider,
            "message": f"{provider.title()} is not configured. Add credentials in .env before syncing.",
            "missing_fields": conn.missing_configuration(),
            "setup": conn.get_setup_instructions(),
        }

    locations = await conn.sync_locations()
    synced_orders = 0
    synced_products = 0
    for loc in locations:
        store = db.execute(
            select(Store).where(
                Store.provider == provider,
                Store.external_store_id == loc.external_store_id,
                Store.data_environment == conn.environment,
            )
        ).scalar_one_or_none()
        if not store:
            store = Store(
                name=loc.name,
                provider=provider,
                external_store_id=loc.external_store_id,
                data_environment=conn.environment,
                currency=loc.currency,
                timezone=loc.timezone,
                country=loc.country,
                city=loc.city,
                connection_status="connected",
            )
            db.add(store)
            db.flush()

        p_cursor = None
        while True:
            prods, p_cursor = await conn.sync_products(cursor=p_cursor)
            for np in prods:
                upsert_normalized_product(db, store, np)
                synced_products += 1
            if not p_cursor:
                break

        o_cursor = None
        while True:
            orders, o_cursor = await conn.sync_orders(cursor=o_cursor)
            for no in orders:
                upsert_normalized_order(db, store, no, update_inventory=False)
                synced_orders += 1
            if not o_cursor:
                break

        i_cursor = None
        while True:
            levels, i_cursor = await conn.sync_inventory(cursor=i_cursor)
            for lvl in levels:
                apply_inventory_level(db, store, lvl)
            if not i_cursor:
                break

        db.commit()

    await realtime_hub.broadcast(
        "sync.completed",
        {"provider": provider, "orders": synced_orders, "products": synced_products},
        data_environment=conn.environment,
    )
    return {
        "status": "success",
        "provider": provider,
        "environment": conn.environment,
        "locations": len(locations),
        "products_synced": synced_products,
        "orders_synced": synced_orders,
    }


@router.post("/demo/emit-order", tags=["Demo"])
async def api_emit_demo_order(
    user: User = Depends(require_role("analyst")),
    db: Session = Depends(get_db),
):
    """Explicitly emit a synthetic DEMO order through the full webhook -> DB -> analytics -> WS pipeline."""
    result = emit_live_demo_order(db)
    await realtime_hub.broadcast(
        event_type="ingestion.order",
        data={**result, "source": "demo_generator"},
        data_environment="demo",
    )
    return {"data_environment": "demo", "synthetic": True, **result}


@router.post("/ingestion/drain", tags=["Integrations"])
async def api_drain_queue(
    user: User = Depends(require_role("analyst")),
    db: Session = Depends(get_db),
):
    processed = process_pending_events(db, limit=50)
    for item in processed:
        await realtime_hub.broadcast(
            event_type=f"ingestion.{item.get('kind', 'event')}",
            data=item,
        )
    return {"processed_count": len(processed), "items": processed}


@router.get("/ingestion/logs", tags=["Integrations"])
def api_ingestion_logs(
    limit: int = Query(default=50, ge=1, le=200),
    data_environment: str = Depends(validate_data_env),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(IngestionLog)
        .where(IngestionLog.data_environment == data_environment)
        .order_by(IngestionLog.created_at.desc())
        .limit(limit)
    ).scalars().all()
    return {
        "logs": [
            {
                "id": r.id,
                "provider": r.provider,
                "operation": r.operation,
                "level": r.level,
                "message": r.message,
                "records_processed": r.records_processed,
                "duration_ms": r.duration_ms,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }


# ============================================================
# Page 9: SQL Analytics Lab (Read-Only Allowlisted)
# ============================================================
@router.get("/sql-lab/queries", tags=["SQL Lab"])
def api_sql_lab_catalog(user: User = Depends(get_current_user)):
    return {"queries": SQL_LAB_CATALOG}


@router.post("/sql-lab/execute/{query_id}", tags=["SQL Lab"])
def api_sql_lab_execute(
    query_id: str,
    data_environment: str = Depends(validate_data_env),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return run_sql_lab_query(db, query_id=query_id, data_environment=data_environment)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# ============================================================
# Audit Logs (Admin/Owner only)
# ============================================================
@router.get("/audit-logs", tags=["Security"])
def api_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    user: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    rows = db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)).scalars().all()
    return {
        "logs": [
            {
                "id": r.id,
                "user_email": r.user_email,
                "action": r.action,
                "resource_type": r.resource_type,
                "resource_id": r.resource_id,
                "ip_address": r.ip_address,
                "details": r.details,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }
