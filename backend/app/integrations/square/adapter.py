from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import logging
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

import httpx

from app.core.security import utc_now
from app.integrations.base import (
    ConnectorHealth,
    NormalizedInventoryLevel,
    NormalizedLocation,
    NormalizedOrder,
    NormalizedOrderItem,
    NormalizedProduct,
    ParsedWebhookEvent,
    RetailConnector,
)

logger = logging.getLogger(__name__)


def _parse_iso(ts: Optional[str]) -> datetime:
    if not ts:
        return utc_now()
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return utc_now()


def _money(obj: Optional[Dict[str, Any]]) -> Decimal:
    if not obj:
        return Decimal("0.00")
    cents = obj.get("amount", 0) or 0
    return (Decimal(str(cents)) / Decimal("100")).quantize(Decimal("0.01"))


class SquareConnector(RetailConnector):
    """Square POS REST API adapter (Orders, Catalog, Inventory, Locations, Webhooks).

    Docs:
      https://developer.squareup.com/docs/orders-api/what-it-does
      https://developer.squareup.com/docs/inventory-api/webhooks
    """

    provider = "square"

    def __init__(
        self,
        access_token: str = "",
        location_id: str = "",
        environment: str = "sandbox",
        webhook_signature_key: str = "",
        webhook_notification_url: str = "",
        api_version: str = "2025-01-23",
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        self.access_token = access_token.strip()
        self.location_id = location_id.strip()
        self.environment = environment if environment in {"production", "sandbox"} else "sandbox"
        self.webhook_signature_key = webhook_signature_key.strip()
        self.webhook_notification_url = webhook_notification_url.strip()
        self.api_version = api_version
        self._transport = transport
        self.base_url = (
            "https://connect.squareup.com"
            if self.environment == "production"
            else "https://connect.squareupsandbox.com"
        )

    def is_configured(self) -> bool:
        return bool(self.access_token)

    def missing_configuration(self) -> List[str]:
        missing: List[str] = []
        if not self.access_token:
            missing.append("SQUARE_ACCESS_TOKEN")
        if not self.location_id:
            missing.append("SQUARE_LOCATION_ID (recommended for orders/inventory sync)")
        if not self.webhook_signature_key:
            missing.append("SQUARE_WEBHOOK_SIGNATURE_KEY (required for webhook verification)")
        return missing

    def get_setup_instructions(self) -> Dict[str, Any]:
        return {
            "provider": "square",
            "title": "Square POS Integration Setup",
            "environment": self.environment,
            "docs": [
                "https://developer.squareup.com/docs/orders-api/what-it-does",
                "https://developer.squareup.com/docs/inventory-api/webhooks",
            ],
            "required_scopes": [
                "MERCHANT_PROFILE_READ",
                "ORDERS_READ",
                "ITEMS_READ",
                "INVENTORY_READ",
                "PAYMENTS_READ",
            ],
            "webhook_topics": [
                "order.created",
                "order.updated",
                "inventory.count.updated",
            ],
            "webhook_endpoint_path": "/api/v1/webhooks/square",
            "steps": [
                "Create a Square Developer application at https://developer.squareup.com/apps.",
                "Select Sandbox for testing or Production for an authorized live merchant store.",
                "Generate or complete OAuth to obtain an Access Token with the required read scopes.",
                "Copy the target Location ID from the Locations API or Square Dashboard.",
                "Create a Webhook Subscription pointing to https://<your-domain>/api/v1/webhooks/square for order.created, order.updated, and inventory.count.updated.",
                "Set SQUARE_ACCESS_TOKEN, SQUARE_LOCATION_ID, SQUARE_WEBHOOK_SIGNATURE_KEY, and SQUARE_WEBHOOK_NOTIFICATION_URL in your backend .env and restart.",
            ],
        }

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Square-Version": self.api_version,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    async def _request(
        self,
        method: str,
        path: str,
        json_body: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        max_retries: int = 3,
    ) -> Dict[str, Any]:
        if not self.is_configured():
            raise RuntimeError("Square connector is not configured (missing SQUARE_ACCESS_TOKEN).")

        url = f"{self.base_url}{path}"
        last_exc: Optional[Exception] = None

        async with httpx.AsyncClient(timeout=20.0, transport=self._transport) as client:
            for attempt in range(max_retries + 1):
                try:
                    resp = await client.request(
                        method,
                        url,
                        headers=self._headers(),
                        json=json_body,
                        params=params,
                    )
                    if resp.status_code == 429 or resp.status_code >= 500:
                        retry_after = float(resp.headers.get("Retry-After", min(2 ** attempt, 16)))
                        if attempt < max_retries:
                            logger.warning(
                                "Square API %s %s returned %s; retrying in %.1fs (attempt %d/%d)",
                                method, path, resp.status_code, retry_after, attempt + 1, max_retries,
                            )
                            await asyncio.sleep(min(retry_after, 10.0))
                            continue
                    resp.raise_for_status()
                    return resp.json()
                except httpx.HTTPError as exc:
                    last_exc = exc
                    if attempt < max_retries:
                        await asyncio.sleep(min(0.5 * (2 ** attempt), 8.0))
                        continue
                    raise
        if last_exc:
            raise last_exc
        raise RuntimeError("Unexpected Square API failure")

    async def health_check(self) -> ConnectorHealth:
        if not self.is_configured():
            return ConnectorHealth(
                provider=self.provider,
                environment=self.environment,
                configured=False,
                status="configuration_required",
                message="Square credentials are not configured. Set SQUARE_ACCESS_TOKEN in .env to enable live sync.",
                missing_fields=self.missing_configuration(),
                setup_docs_url="https://developer.squareup.com/docs/orders-api/what-it-does",
                checked_at=utc_now(),
            )
        try:
            data = await self._request("GET", "/v2/locations", max_retries=1)
            locations = data.get("locations", [])
            return ConnectorHealth(
                provider=self.provider,
                environment=self.environment,
                configured=True,
                status="connected",
                message=f"Connected to Square ({self.environment}). Found {len(locations)} location(s).",
                missing_fields=[f for f in self.missing_configuration() if "TOKEN" not in f],
                setup_docs_url="https://developer.squareup.com/docs/orders-api/what-it-does",
                checked_at=utc_now(),
            )
        except Exception as exc:
            return ConnectorHealth(
                provider=self.provider,
                environment=self.environment,
                configured=True,
                status="error",
                message=f"Square API health check failed: {exc}",
                setup_docs_url="https://developer.squareup.com/docs/orders-api/what-it-does",
                checked_at=utc_now(),
            )

    async def sync_locations(self) -> List[NormalizedLocation]:
        data = await self._request("GET", "/v2/locations")
        result: List[NormalizedLocation] = []
        for loc in data.get("locations", []):
            addr = loc.get("address") or {}
            result.append(
                NormalizedLocation(
                    external_store_id=loc["id"],
                    name=loc.get("name", "Square Location"),
                    currency=loc.get("currency", "USD"),
                    timezone=loc.get("timezone", "UTC"),
                    country=addr.get("country"),
                    city=addr.get("locality"),
                    raw=loc,
                )
            )
        return result

    async def sync_products(self, cursor: Optional[str] = None) -> tuple[List[NormalizedProduct], Optional[str]]:
        params: Dict[str, Any] = {"types": "ITEM"}
        if cursor:
            params["cursor"] = cursor
        data = await self._request("GET", "/v2/catalog/list", params=params)
        products: List[NormalizedProduct] = []

        for obj in data.get("objects", []):
            item_data = obj.get("item_data") or {}
            item_name = item_data.get("name", "Unnamed Item")
            category_name = item_data.get("category_id") or "Uncategorized"
            for var in item_data.get("variations", []):
                var_data = var.get("item_variation_data") or {}
                sku = var_data.get("sku") or var.get("id", obj["id"])
                price_money = var_data.get("price_money") or {}
                products.append(
                    NormalizedProduct(
                        external_product_id=obj["id"],
                        external_variant_id=var.get("id"),
                        sku=sku,
                        name=f"{item_name} — {var_data.get('name')}" if var_data.get("name") and var_data.get("name") != "Regular" else item_name,
                        unit_price=_money(price_money),
                        unit_cost=None,  # Square Catalog does not expose COGS by default
                        category_name=category_name,
                        currency=price_money.get("currency", "USD"),
                        is_active=not obj.get("is_deleted", False),
                        raw=obj,
                    )
                )
        return products, data.get("cursor")

    async def sync_orders(
        self,
        since: Optional[datetime] = None,
        cursor: Optional[str] = None,
    ) -> tuple[List[NormalizedOrder], Optional[str]]:
        body: Dict[str, Any] = {
            "location_ids": [self.location_id] if self.location_id else [],
            "limit": 100,
        }
        if cursor:
            body["cursor"] = cursor
        if since:
            body["query"] = {
                "filter": {
                    "date_time_filter": {
                        "updated_at": {"start_at": since.isoformat()}
                    }
                },
                "sort": {"sort_field": "UPDATED_AT", "sort_order": "ASC"},
            }
        data = await self._request("POST", "/v2/orders/search", json_body=body)
        orders = [self._normalize_order(o) for o in data.get("orders", [])]
        return orders, data.get("cursor")

    async def sync_inventory(
        self,
        external_product_ids: Optional[List[str]] = None,
        cursor: Optional[str] = None,
    ) -> tuple[List[NormalizedInventoryLevel], Optional[str]]:
        body: Dict[str, Any] = {}
        if self.location_id:
            body["location_ids"] = [self.location_id]
        if external_product_ids:
            body["catalog_object_ids"] = external_product_ids
        if cursor:
            body["cursor"] = cursor

        data = await self._request("POST", "/v2/inventory/counts/batch-retrieve", json_body=body)
        levels: List[NormalizedInventoryLevel] = []
        for count in data.get("counts", []):
            qty = int(float(count.get("quantity", "0") or 0))
            state = count.get("state", "IN_STOCK")
            levels.append(
                NormalizedInventoryLevel(
                    external_product_id=count.get("catalog_object_id"),
                    sku=None,
                    available_qty=qty if state == "IN_STOCK" else 0,
                    on_hand_qty=qty,
                    reserved_qty=0 if state == "IN_STOCK" else qty,
                    event_time=_parse_iso(count.get("calculated_at")),
                    movement_type="count_sync",
                    raw=count,
                )
            )
        return levels, data.get("cursor")

    def _normalize_order(self, order: Dict[str, Any]) -> NormalizedOrder:
        items: List[NormalizedOrderItem] = []
        gross = Decimal("0.00")
        discount = Decimal("0.00")
        tax = Decimal("0.00")

        for li in order.get("line_items", []):
            qty = int(float(li.get("quantity", "1") or 1))
            base_price = _money(li.get("base_price_money"))
            li_disc = _money(li.get("total_discount_money"))
            li_tax = _money(li.get("total_tax_money"))
            li_gross = base_price * qty
            gross += li_gross
            discount += li_disc
            tax += li_tax
            items.append(
                NormalizedOrderItem(
                    sku=li.get("catalog_object_id") or li.get("uid") or "UNKNOWN-SKU",
                    product_name=li.get("name", "Square Item"),
                    quantity=qty,
                    unit_price=base_price,
                    discount_amount=li_disc,
                    tax_amount=li_tax,
                    unit_cost=None,
                    external_product_id=li.get("catalog_object_id"),
                )
            )

        total_money = _money(order.get("total_money"))
        refund_money = _money((order.get("return_amounts") or {}).get("total_money"))
        net = total_money - refund_money if total_money else (gross - discount + tax - refund_money)
        state = (order.get("state") or "COMPLETED").lower()
        status_map = {"completed": "completed", "open": "open", "canceled": "cancelled", "cancelled": "cancelled"}

        tenders = order.get("tenders") or []
        pay_method = tenders[0].get("type", "card").lower() if tenders else "card"
        pay_id = tenders[0].get("id") if tenders else None

        return NormalizedOrder(
            external_order_id=order["id"],
            event_time=_parse_iso(order.get("updated_at") or order.get("created_at")),
            status=status_map.get(state, state),
            channel="pos",
            order_number=order.get("reference_id") or order["id"][-8:],
            currency=(order.get("total_money") or {}).get("currency", "USD"),
            external_customer_id=order.get("customer_id"),
            gross_amount=gross,
            discount_amount=discount,
            tax_amount=tax,
            refund_amount=refund_money,
            net_amount=max(Decimal("0.00"), net),
            items=items,
            payment_method=pay_method,
            external_payment_id=pay_id,
            raw=order,
        )

    def verify_webhook_signature(
        self,
        raw_body: bytes,
        signature_header: Optional[str],
        notification_url: Optional[str] = None,
    ) -> bool:
        if not self.webhook_signature_key or not signature_header:
            return False
        url = (notification_url or self.webhook_notification_url).strip()
        if not url:
            return False
        # Square HMAC-SHA256 formula: base64(HMAC-SHA256(key, notification_url + raw_body))
        message = url.encode("utf-8") + raw_body
        digest = hmac.new(
            self.webhook_signature_key.encode("utf-8"),
            message,
            hashlib.sha256,
        ).digest()
        expected = base64.b64encode(digest).decode("utf-8")
        return hmac.compare_digest(expected, signature_header.strip())

    def parse_webhook_event(self, payload: Dict[str, Any], topic_hint: Optional[str] = None) -> ParsedWebhookEvent:
        topic = payload.get("type") or topic_hint or "unknown"
        event_id = str(payload.get("event_id") or hashlib.sha256(str(payload).encode()).hexdigest())
        event_time = _parse_iso(payload.get("created_at"))
        data_obj = (payload.get("data") or {}).get("object") or {}

        norm_order = None
        norm_inv = None

        if topic.startswith("order.") and isinstance(data_obj.get("order"), dict):
            norm_order = self._normalize_order(data_obj["order"])
        elif topic == "inventory.count.updated" and isinstance(data_obj.get("count"), dict):
            c = data_obj["count"]
            qty = int(float(c.get("quantity", "0") or 0))
            norm_inv = NormalizedInventoryLevel(
                external_product_id=c.get("catalog_object_id"),
                sku=None,
                available_qty=qty if c.get("state", "IN_STOCK") == "IN_STOCK" else 0,
                on_hand_qty=qty,
                event_time=_parse_iso(c.get("calculated_at")),
                external_event_id=event_id,
                movement_type="count_sync",
                raw=c,
            )

        return ParsedWebhookEvent(
            external_event_id=event_id,
            topic=topic,
            event_time=event_time,
            payload=payload,
            normalized_order=norm_order,
            normalized_inventory=norm_inv,
        )
