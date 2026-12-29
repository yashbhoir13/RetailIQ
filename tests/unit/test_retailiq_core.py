from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.database import Base, reinitialize_database, session_scope  # noqa: E402
from app.core.security import anonymize_customer_ref, hash_password, verify_password  # noqa: E402
from app.forecasting.engine import generate_sales_forecast, get_inventory_recommendations  # noqa: E402
from app.ingestion.engine import upsert_normalized_order, upsert_normalized_product  # noqa: E402
from app.integrations.base import NormalizedOrder, NormalizedOrderItem, NormalizedProduct  # noqa: E402
from app.integrations.shopify.adapter import ShopifyConnector  # noqa: E402
from app.integrations.square.adapter import SquareConnector  # noqa: E402
from app.models import Inventory, Store  # noqa: E402


@pytest.fixture()
def temp_db(tmp_path):
    db_file = tmp_path / "unit_test.db"
    engine = reinitialize_database(f"sqlite:///{db_file}")
    Base.metadata.create_all(bind=engine)
    yield engine
    engine.dispose()


def test_password_hashing_and_verification():
    hashed = hash_password("SuperSecret123!")
    assert hashed != "SuperSecret123!"
    assert verify_password("SuperSecret123!", hashed) is True
    assert verify_password("WrongPassword", hashed) is False


def test_anonymize_customer_ref_is_deterministic_and_pseudonymous():
    ref1 = anonymize_customer_ref("square:cust_abc")
    ref2 = anonymize_customer_ref("square:cust_abc")
    assert ref1 == ref2
    assert "cust_abc" not in ref1
    assert ref1.startswith("CUST-")


def test_square_webhook_hmac_validation():
    key = "sq-test-signing-key"
    url = "https://retailiq.example.com/api/v1/webhooks/square"
    body = json.dumps({"event_id": "evt_1", "type": "order.created"}).encode("utf-8")
    expected_sig = base64.b64encode(
        hmac.new(key.encode("utf-8"), url.encode("utf-8") + body, hashlib.sha256).digest()
    ).decode("utf-8")

    conn = SquareConnector(webhook_signature_key=key, webhook_notification_url=url)
    assert conn.verify_webhook_signature(body, expected_sig, url) is True
    assert conn.verify_webhook_signature(body, "invalid-sig", url) is False
    assert conn.is_configured() is False  # No access token!


def test_shopify_webhook_hmac_validation():
    secret = "shpss_test_secret"
    body = json.dumps({"id": 999, "total_price": "45.00"}).encode("utf-8")
    expected_sig = base64.b64encode(
        hmac.new(secret.encode("utf-8"), body, hashlib.sha256).digest()
    ).decode("utf-8")

    conn = ShopifyConnector(webhook_secret=secret)
    assert conn.verify_webhook_signature(body, expected_sig) is True
    assert conn.verify_webhook_signature(body, "bad-signature") is False
    assert conn.is_configured() is False


@pytest.mark.asyncio
async def test_square_connector_mocked_pagination_and_health():
    call_count = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        call_count["n"] += 1
        if request.url.path == "/v2/locations":
            return httpx.Response(
                200,
                json={"locations": [{"id": "LOC1", "name": "Test Square Store", "currency": "USD", "timezone": "UTC"}]},
            )
        if request.url.path == "/v2/orders/search":
            payload = json.loads(request.content.decode())
            if not payload.get("cursor"):
                return httpx.Response(
                    200,
                    json={
                        "orders": [
                            {
                                "id": "SQ-ORD-1",
                                "state": "COMPLETED",
                                "created_at": "2026-12-01T12:00:00Z",
                                "total_money": {"amount": 5000, "currency": "USD"},
                                "line_items": [
                                    {"catalog_object_id": "ITEM-1", "name": "Coffee", "quantity": "2", "base_price_money": {"amount": 2500, "currency": "USD"}}
                                ],
                            }
                        ],
                        "cursor": "page2",
                    },
                )
            return httpx.Response(
                200,
                json={
                    "orders": [
                        {
                            "id": "SQ-ORD-2",
                            "state": "COMPLETED",
                            "created_at": "2026-12-02T12:00:00Z",
                            "total_money": {"amount": 3000, "currency": "USD"},
                            "line_items": [],
                        }
                    ]
                },
            )
        return httpx.Response(404)

    conn = SquareConnector(
        access_token="mock-token",
        location_id="LOC1",
        environment="sandbox",
        transport=httpx.MockTransport(handler),
    )
    health = await conn.health_check()
    assert health.status == "connected"

    page1, cursor1 = await conn.sync_orders()
    assert len(page1) == 1 and page1[0].net_amount == Decimal("50.00")
    assert cursor1 == "page2"

    page2, cursor2 = await conn.sync_orders(cursor=cursor1)
    assert len(page2) == 1 and cursor2 is None


@pytest.mark.asyncio
async def test_shopify_graphql_connector_mocked_sync():
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode())
        if "shop {" in body["query"]:
            return httpx.Response(200, json={"data": {"shop": {"name": "Mock Shop", "currencyCode": "USD", "ianaTimezone": "UTC"}}})
        if "products(" in body["query"]:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "products": {
                            "pageInfo": {"hasNextPage": False, "endCursor": None},
                            "edges": [
                                {
                                    "node": {
                                        "id": "gid://shopify/Product/1",
                                        "title": "Test Mug",
                                        "vendor": "RetailIQ",
                                        "productType": "Home",
                                        "status": "ACTIVE",
                                        "variants": {
                                            "edges": [
                                                {
                                                    "node": {
                                                        "id": "gid://shopify/ProductVariant/1",
                                                        "title": "Default Title",
                                                        "sku": "MUG-01",
                                                        "price": "24.00",
                                                        "inventoryItem": {"unitCost": {"amount": "9.50", "currencyCode": "USD"}},
                                                    }
                                                }
                                            ]
                                        },
                                    }
                                }
                            ],
                        }
                    }
                },
            )
        return httpx.Response(404)

    conn = ShopifyConnector(
        shop_domain="mock-shop.myshopify.com",
        access_token="shpat_mock",
        environment="sandbox",
        transport=httpx.MockTransport(handler),
    )
    health = await conn.health_check()
    assert health.status == "connected"
    prods, nxt = await conn.sync_products()
    assert nxt is None
    assert len(prods) == 1
    assert prods[0].sku == "MUG-01"
    assert prods[0].unit_cost == Decimal("9.50")


def test_forecast_insufficient_data_guardrail(temp_db):
    with session_scope() as db:
        store = Store(name="Sparse Store", provider="demo", data_environment="demo", connection_status="demo_active")
        db.add(store)
        db.flush()
        now = datetime.now(timezone.utc)
        for i in range(5):
            upsert_normalized_order(
                db,
                store,
                NormalizedOrder(
                    external_order_id=f"SP-{i}",
                    event_time=now - timedelta(days=i),
                    gross_amount=Decimal("100.00"),
                    net_amount=Decimal("100.00"),
                    items=[NormalizedOrderItem(sku="A", product_name="Item A", quantity=1, unit_price=Decimal("100.00"))],
                ),
            )
        db.commit()
        res = generate_sales_forecast(db, data_environment="demo", min_history_days=28)
        assert res["status"] == "insufficient_data"
        assert res["forecasts"] == []


def test_cost_aware_profit_and_reorder_formula(temp_db):
    with session_scope() as db:
        store = Store(name="Calc Store", provider="demo", data_environment="demo", connection_status="demo_active")
        db.add(store)
        db.flush()
        # One product WITH cost, one WITHOUT cost
        p1 = upsert_normalized_product(
            db,
            store,
            NormalizedProduct(external_product_id="P1", sku="SKU-COST", name="Cost Item", unit_price=Decimal("50.00"), unit_cost=Decimal("20.00")),
        )
        p1.lead_time_days = 10
        p2 = upsert_normalized_product(
            db,
            store,
            NormalizedProduct(external_product_id="P2", sku="SKU-NOCOST", name="No Cost Item", unit_price=Decimal("40.00"), unit_cost=None),
        )
        inv1 = db.query(Inventory).filter_by(product_id=p1.id).one()
        inv1.on_hand_qty = 5
        inv1.available_qty = 5
        db.commit()

        recs = get_inventory_recommendations(db, data_environment="demo", lookback_days=30)
        by_sku = {i["sku"]: i for i in recs["items"]}
        assert by_sku["SKU-COST"]["inventory_value_at_cost"] == 100.0
        assert by_sku["SKU-NOCOST"]["inventory_value_at_cost"] is None
        assert by_sku["SKU-COST"]["requires_human_approval"] is True
