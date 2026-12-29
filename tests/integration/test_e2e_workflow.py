from __future__ import annotations

import base64
import hashlib
import hmac
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings, reset_settings_cache  # noqa: E402
from app.core.database import Base, reinitialize_database  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "e2e_retailiq.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setenv("DEFAULT_DATA_ENVIRONMENT", "demo")
    monkeypatch.setenv("INGESTION_WORKER_ENABLED", "false")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_EMAIL", "owner@test.local")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", "StrongPass123!")
    monkeypatch.setenv("SHOPIFY_WEBHOOK_SECRET", "test_shopify_secret")
    reset_settings_cache()
    engine = reinitialize_database(f"sqlite:///{db_path}")
    Base.metadata.create_all(bind=engine)

    app = create_app()
    with TestClient(app) as tc:
        yield tc
    engine.dispose()
    reset_settings_cache()


def _login(client: TestClient) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@test.local", "password": "StrongPass123!"},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_complete_retailiq_e2e_workflow(client: TestClient):
    # 1. Health check
    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["database"]["connected"] is True

    # 2. Protected route rejects unauthenticated access
    unauth = client.get("/api/v1/analytics/overview?data_environment=demo")
    assert unauth.status_code == 401

    # 3. Authenticate
    headers = _login(client)

    # 4. Demo overview populated; production strictly EMPTY (zero leakage!)
    demo_ov = client.get("/api/v1/analytics/overview?data_environment=demo&days=30", headers=headers)
    assert demo_ov.status_code == 200
    assert demo_ov.json()["kpis"]["order_count"] > 0

    prod_ov = client.get("/api/v1/analytics/overview?data_environment=production&days=30", headers=headers)
    assert prod_ov.status_code == 200
    assert prod_ov.json()["kpis"]["order_count"] == 0
    assert prod_ov.json()["kpis"]["net_revenue"] == 0.0

    # 5. Live synthetic Demo order flows through webhook -> DB -> analytics -> inventory
    before_orders = demo_ov.json()["kpis"]["order_count"]
    emitted = client.post("/api/v1/demo/emit-order", headers=headers)
    assert emitted.status_code == 200
    assert emitted.json()["synthetic"] is True

    after_ov = client.get("/api/v1/analytics/overview?data_environment=demo&days=30", headers=headers)
    assert after_ov.json()["kpis"]["order_count"] == before_orders + 1

    # 6. Production webhook signature rejection + valid acceptance + duplicate idempotency
    payload = {
        "id": 777001,
        "name": "#S-777001",
        "created_at": "2026-12-28T10:00:00Z",
        "updated_at": "2026-12-28T10:00:00Z",
        "currency": "USD",
        "total_price": "120.00",
        "total_discounts": "0.00",
        "total_tax": "10.00",
        "line_items": [
            {"sku": "SHP-SKU-1", "title": "Shopify Widget", "quantity": 2, "price": "55.00", "total_discount": "0.00"}
        ],
    }
    raw_body = json.dumps(payload).encode("utf-8")

    # Invalid signature must be rejected (401)
    bad_wh = client.post(
        "/api/v1/webhooks/shopify?data_environment=production",
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Shopify-Topic": "orders/create",
            "X-Shopify-Webhook-Id": "wh-unique-777",
            "X-Shopify-Hmac-Sha256": "invalid_hmac",
        },
    )
    assert bad_wh.status_code == 401

    # Valid signature accepted (202)
    valid_sig = base64.b64encode(
        hmac.new(b"test_shopify_secret", raw_body, hashlib.sha256).digest()
    ).decode("utf-8")
    good_wh = client.post(
        "/api/v1/webhooks/shopify?data_environment=production",
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Shopify-Topic": "orders/create",
            "X-Shopify-Webhook-Id": "wh-unique-777",
            "X-Shopify-Hmac-Sha256": valid_sig,
        },
    )
    assert good_wh.status_code == 202
    assert good_wh.json()["status"] == "accepted"
    assert good_wh.json()["signature_valid"] is True

    # Duplicate webhook safely ignored
    dup_wh = client.post(
        "/api/v1/webhooks/shopify?data_environment=production",
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Shopify-Topic": "orders/create",
            "X-Shopify-Webhook-Id": "wh-unique-777",
            "X-Shopify-Hmac-Sha256": valid_sig,
        },
    )
    assert dup_wh.status_code == 202
    assert dup_wh.json()["status"] == "duplicate_ignored"

    # Drain durable queue -> production now has EXACTLY 1 order (and cost is NULL so margin unavailable!)
    drain = client.post("/api/v1/ingestion/drain", headers=headers)
    assert drain.status_code == 200
    assert drain.json()["processed_count"] == 1

    prod_after = client.get("/api/v1/analytics/overview?data_environment=production&days=30", headers=headers)
    assert prod_after.json()["kpis"]["order_count"] == 1
    assert prod_after.json()["kpis"]["net_revenue"] == 120.0
    assert prod_after.json()["kpis"]["margin_available"] is False
    assert prod_after.json()["kpis"]["gross_profit"] is None

    # 7. Sales, Inventory, Products, Customers, Forecasting, Alerts, SQL Lab, Integrations
    assert client.get("/api/v1/analytics/sales?data_environment=demo&days=30", headers=headers).status_code == 200
    assert client.get("/api/v1/analytics/inventory?data_environment=demo", headers=headers).status_code == 200
    assert client.get("/api/v1/analytics/products?data_environment=demo", headers=headers).status_code == 200
    cust = client.get("/api/v1/analytics/customers?data_environment=demo", headers=headers)
    assert cust.status_code == 200
    assert cust.json()["rfm_available"] is True

    fc = client.get("/api/v1/forecasting/sales?data_environment=demo&horizon_days=14", headers=headers)
    assert fc.status_code == 200
    assert fc.json()["status"] == "ok"
    assert fc.json()["evaluation"]["mae"] >= 0
    assert len(fc.json()["forecasts"]) == 14

    alerts = client.get("/api/v1/alerts?data_environment=demo", headers=headers)
    assert alerts.status_code == 200
    assert len(alerts.json()["alerts"]) > 0

    sql_res = client.post("/api/v1/sql-lab/execute/top_10_products?data_environment=demo", headers=headers)
    assert sql_res.status_code == 200
    assert sql_res.json()["row_count"] == 10

    integ = client.get("/api/v1/integrations/status?data_environment=demo", headers=headers)
    assert integ.status_code == 200
    statuses = {c["provider"]: c["status"] for c in integ.json()["connectors"]}
    assert statuses["square"] == "configuration_required"
    assert statuses["shopify"] == "configuration_required"
