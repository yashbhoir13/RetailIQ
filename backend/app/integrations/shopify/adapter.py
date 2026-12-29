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


def _dec(val: Any) -> Decimal:
    try:
        return Decimal(str(val or "0")).quantize(Decimal("0.01"))
    except Exception:
        return Decimal("0.00")


class ShopifyConnector(RetailConnector):
    """Shopify GraphQL Admin API adapter + webhook verification.

    Docs:
      https://shopify.dev/docs/apps/build/apis
      https://shopify.dev/docs/apps/build/webhooks
    """

    provider = "shopify"

    def __init__(
        self,
        shop_domain: str = "",
        access_token: str = "",
        webhook_secret: str = "",
        environment: str = "sandbox",
        api_version: str = "2025-01",
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        self.shop_domain = shop_domain.strip().replace("https://", "").replace("http://", "").rstrip("/")
        self.access_token = access_token.strip()
        self.webhook_secret = webhook_secret.strip()
        self.environment = environment if environment in {"production", "sandbox"} else "sandbox"
        self.api_version = api_version
        self._transport = transport
        self.graphql_url = f"https://{self.shop_domain}/admin/api/{self.api_version}/graphql.json"

    def is_configured(self) -> bool:
        return bool(self.shop_domain and self.access_token)

    def missing_configuration(self) -> List[str]:
        missing: List[str] = []
        if not self.shop_domain:
            missing.append("SHOPIFY_SHOP_DOMAIN (e.g., my-store.myshopify.com)")
        if not self.access_token:
            missing.append("SHOPIFY_ACCESS_TOKEN")
        if not self.webhook_secret:
            missing.append("SHOPIFY_WEBHOOK_SECRET (required for X-Shopify-Hmac-Sha256 verification)")
        return missing

    def get_setup_instructions(self) -> Dict[str, Any]:
        return {
            "provider": "shopify",
            "title": "Shopify GraphQL Admin API Setup",
            "environment": self.environment,
            "docs": [
                "https://shopify.dev/docs/apps/build/apis",
                "https://shopify.dev/docs/apps/build/webhooks",
            ],
            "required_scopes": [
                "read_products",
                "read_orders",
                "read_inventory",
                "read_locations",
            ],
            "webhook_topics": [
                "orders/create",
                "orders/updated",
                "inventory_levels/update",
                "products/update",
            ],
            "webhook_endpoint_path": "/api/v1/webhooks/shopify",
            "steps": [
                "Open Shopify Partners or your store's Admin -> Settings -> Apps and sales channels -> Develop apps.",
                "Create a custom app and configure Admin API scopes: read_products, read_orders, read_inventory, read_locations.",
                "Install the app on your authorized store (or a Shopify development store for Sandbox).",
                "Copy the Admin API access token and store domain (*.myshopify.com).",
                "Register webhook subscriptions pointing to https://<your-domain>/api/v1/webhooks/shopify for orders/create, orders/updated, and inventory_levels/update.",
                "Set SHOPIFY_SHOP_DOMAIN, SHOPIFY_ACCESS_TOKEN, and SHOPIFY_WEBHOOK_SECRET in your backend .env and restart.",
            ],
        }

    async def _graphql(self, query: str, variables: Optional[Dict[str, Any]] = None, max_retries: int = 3) -> Dict[str, Any]:
        if not self.is_configured():
            raise RuntimeError("Shopify connector is not configured (missing SHOPIFY_SHOP_DOMAIN or SHOPIFY_ACCESS_TOKEN).")

        headers = {
            "X-Shopify-Access-Token": self.access_token,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        async with httpx.AsyncClient(timeout=20.0, transport=self._transport) as client:
            for attempt in range(max_retries + 1):
                resp = await client.post(
                    self.graphql_url,
                    headers=headers,
                    json={"query": query, "variables": variables or {}},
                )
                if resp.status_code == 429 or resp.status_code >= 500:
                    if attempt < max_retries:
                        retry_after = float(resp.headers.get("Retry-After", min(2 ** attempt, 10)))
                        await asyncio.sleep(min(retry_after, 10.0))
                        continue
                resp.raise_for_status()
                body = resp.json()
                if body.get("errors"):
                    # Handle Shopify GraphQL THROTTLED errors gracefully
                    is_throttled = any(
                        (e.get("extensions") or {}).get("code") == "THROTTLED" for e in body["errors"]
                    )
                    if is_throttled and attempt < max_retries:
                        await asyncio.sleep(min(1.5 * (2 ** attempt), 8.0))
                        continue
                    raise RuntimeError(f"Shopify GraphQL error: {body['errors']}")
                return body.get("data") or {}
        raise RuntimeError("Shopify GraphQL request failed after retries")

    async def health_check(self) -> ConnectorHealth:
        if not self.is_configured():
            return ConnectorHealth(
                provider=self.provider,
                environment=self.environment,
                configured=False,
                status="configuration_required",
                message="Shopify credentials are not configured. Set SHOPIFY_SHOP_DOMAIN and SHOPIFY_ACCESS_TOKEN in .env.",
                missing_fields=self.missing_configuration(),
                setup_docs_url="https://shopify.dev/docs/apps/build/apis",
                checked_at=utc_now(),
            )
        try:
            data = await self._graphql("{ shop { name currencyCode ianaTimezone } }", max_retries=1)
            shop = data.get("shop") or {}
            return ConnectorHealth(
                provider=self.provider,
                environment=self.environment,
                configured=True,
                status="connected",
                message=f"Connected to Shopify shop '{shop.get('name', self.shop_domain)}'.",
                missing_fields=[f for f in self.missing_configuration() if "WEBHOOK" in f],
                setup_docs_url="https://shopify.dev/docs/apps/build/apis",
                checked_at=utc_now(),
            )
        except Exception as exc:
            return ConnectorHealth(
                provider=self.provider,
                environment=self.environment,
                configured=True,
                status="error",
                message=f"Shopify GraphQL health check failed: {exc}",
                setup_docs_url="https://shopify.dev/docs/apps/build/apis",
                checked_at=utc_now(),
            )

    async def sync_locations(self) -> List[NormalizedLocation]:
        query = """
        {
          shop { id name currencyCode ianaTimezone }
          locations(first: 25) {
            edges {
              node { id name address { city country } }
            }
          }
        }
        """
        data = await self._graphql(query)
        shop = data.get("shop") or {}
        result: List[NormalizedLocation] = []
        for edge in (data.get("locations") or {}).get("edges", []):
            node = edge["node"]
            addr = node.get("address") or {}
            result.append(
                NormalizedLocation(
                    external_store_id=node["id"],
                    name=node.get("name") or shop.get("name", "Shopify Store"),
                    currency=shop.get("currencyCode", "USD"),
                    timezone=shop.get("ianaTimezone", "UTC"),
                    city=addr.get("city"),
                    country=addr.get("country"),
                    raw=node,
                )
            )
        return result

    async def sync_products(self, cursor: Optional[str] = None) -> tuple[List[NormalizedProduct], Optional[str]]:
        query = """
        query($cursor: String) {
          products(first: 50, after: $cursor) {
            pageInfo { hasNextPage endCursor }
            edges {
              node {
                id
                title
                vendor
                productType
                status
                variants(first: 50) {
                  edges {
                    node {
                      id
                      title
                      sku
                      price
                      inventoryItem { unitCost { amount currencyCode } }
                    }
                  }
                }
              }
            }
          }
        }
        """
        data = await self._graphql(query, {"cursor": cursor})
        conn = data.get("products") or {}
        products: List[NormalizedProduct] = []

        for edge in conn.get("edges", []):
            p = edge["node"]
            for v_edge in (p.get("variants") or {}).get("edges", []):
                v = v_edge["node"]
                unit_cost_obj = (v.get("inventoryItem") or {}).get("unitCost")
                unit_cost = _dec(unit_cost_obj["amount"]) if unit_cost_obj and unit_cost_obj.get("amount") is not None else None
                title = p["title"] if v.get("title") in (None, "Default Title") else f"{p['title']} — {v['title']}"
                products.append(
                    NormalizedProduct(
                        external_product_id=p["id"],
                        external_variant_id=v["id"],
                        sku=v.get("sku") or v["id"].split("/")[-1],
                        name=title,
                        unit_price=_dec(v.get("price")),
                        unit_cost=unit_cost,
                        category_name=p.get("productType") or "Uncategorized",
                        brand=p.get("vendor"),
                        is_active=(p.get("status", "ACTIVE") == "ACTIVE"),
                        raw=p,
                    )
                )

        page_info = conn.get("pageInfo") or {}
        next_cursor = page_info.get("endCursor") if page_info.get("hasNextPage") else None
        return products, next_cursor

    async def sync_orders(
        self,
        since: Optional[datetime] = None,
        cursor: Optional[str] = None,
    ) -> tuple[List[NormalizedOrder], Optional[str]]:
        search_q = f"updated_at:>='{since.isoformat()}'" if since else None
        query = """
        query($cursor: String, $query: String) {
          orders(first: 50, after: $cursor, query: $query, sortKey: UPDATED_AT) {
            pageInfo { hasNextPage endCursor }
            edges {
              node {
                id
                name
                createdAt
                updatedAt
                displayFinancialStatus
                currencyCode
                customer { id }
                subtotalPriceSet { shopMoney { amount } }
                totalDiscountsSet { shopMoney { amount } }
                totalTaxSet { shopMoney { amount } }
                totalPriceSet { shopMoney { amount } }
                totalRefundedSet { shopMoney { amount } }
                lineItems(first: 50) {
                  edges {
                    node {
                      title
                      sku
                      quantity
                      originalUnitPriceSet { shopMoney { amount } }
                      totalDiscountSet { shopMoney { amount } }
                      variant { id product { id productType } }
                    }
                  }
                }
              }
            }
          }
        }
        """
        data = await self._graphql(query, {"cursor": cursor, "query": search_q})
        conn = data.get("orders") or {}
        orders: List[NormalizedOrder] = []
        for edge in conn.get("edges", []):
            orders.append(self._normalize_graphql_order(edge["node"]))

        page_info = conn.get("pageInfo") or {}
        next_cursor = page_info.get("endCursor") if page_info.get("hasNextPage") else None
        return orders, next_cursor

    async def sync_inventory(
        self,
        external_product_ids: Optional[List[str]] = None,
        cursor: Optional[str] = None,
    ) -> tuple[List[NormalizedInventoryLevel], Optional[str]]:
        query = """
        query($cursor: String) {
          inventoryItems(first: 50, after: $cursor) {
            pageInfo { hasNextPage endCursor }
            edges {
              node {
                id
                sku
                inventoryLevels(first: 10) {
                  edges {
                    node {
                      quantities(names: ["available", "on_hand", "reserved"]) {
                        name
                        quantity
                      }
                    }
                  }
                }
              }
            }
          }
        }
        """
        data = await self._graphql(query, {"cursor": cursor})
        conn = data.get("inventoryItems") or {}
        levels: List[NormalizedInventoryLevel] = []

        for edge in conn.get("edges", []):
            item = edge["node"]
            for lvl_edge in (item.get("inventoryLevels") or {}).get("edges", []):
                q_map = {q["name"]: int(q["quantity"]) for q in lvl_edge["node"].get("quantities", [])}
                levels.append(
                    NormalizedInventoryLevel(
                        external_product_id=item.get("id"),
                        sku=item.get("sku"),
                        available_qty=q_map.get("available", 0),
                        on_hand_qty=q_map.get("on_hand", q_map.get("available", 0)),
                        reserved_qty=q_map.get("reserved", 0),
                        event_time=utc_now(),
                        movement_type="count_sync",
                        raw=item,
                    )
                )

        page_info = conn.get("pageInfo") or {}
        next_cursor = page_info.get("endCursor") if page_info.get("hasNextPage") else None
        return levels, next_cursor

    def _normalize_graphql_order(self, node: Dict[str, Any]) -> NormalizedOrder:
        items: List[NormalizedOrderItem] = []
        gross = Decimal("0.00")
        for edge in (node.get("lineItems") or {}).get("edges", []):
            li = edge["node"]
            qty = int(li.get("quantity", 1))
            price = _dec(((li.get("originalUnitPriceSet") or {}).get("shopMoney") or {}).get("amount"))
            disc = _dec(((li.get("totalDiscountSet") or {}).get("shopMoney") or {}).get("amount"))
            gross += price * qty
            variant = li.get("variant") or {}
            product = variant.get("product") or {}
            items.append(
                NormalizedOrderItem(
                    sku=li.get("sku") or "SHOPIFY-ITEM",
                    product_name=li.get("title", "Shopify Item"),
                    quantity=qty,
                    unit_price=price,
                    discount_amount=disc,
                    category_name=product.get("productType") or "Uncategorized",
                    external_product_id=product.get("id"),
                    external_variant_id=variant.get("id"),
                )
            )

        disc_total = _dec(((node.get("totalDiscountsSet") or {}).get("shopMoney") or {}).get("amount"))
        tax_total = _dec(((node.get("totalTaxSet") or {}).get("shopMoney") or {}).get("amount"))
        refund_total = _dec(((node.get("totalRefundedSet") or {}).get("shopMoney") or {}).get("amount"))
        total_price = _dec(((node.get("totalPriceSet") or {}).get("shopMoney") or {}).get("amount"))
        fin_status = (node.get("displayFinancialStatus") or "PAID").upper()
        status = "refunded" if fin_status == "REFUNDED" else ("partially_refunded" if fin_status == "PARTIALLY_REFUNDED" else "completed")

        return NormalizedOrder(
            external_order_id=node["id"],
            order_number=node.get("name"),
            event_time=_parse_iso(node.get("updatedAt") or node.get("createdAt")),
            status=status,
            channel="online",
            currency=node.get("currencyCode", "USD"),
            external_customer_id=(node.get("customer") or {}).get("id"),
            gross_amount=gross,
            discount_amount=disc_total,
            tax_amount=tax_total,
            refund_amount=refund_total,
            net_amount=max(Decimal("0.00"), total_price - refund_total),
            items=items,
            raw=node,
        )

    def verify_webhook_signature(
        self,
        raw_body: bytes,
        signature_header: Optional[str],
        notification_url: Optional[str] = None,
    ) -> bool:
        if not self.webhook_secret or not signature_header:
            return False
        digest = hmac.new(
            self.webhook_secret.encode("utf-8"),
            raw_body,
            hashlib.sha256,
        ).digest()
        expected = base64.b64encode(digest).decode("utf-8")
        return hmac.compare_digest(expected, signature_header.strip())

    def parse_webhook_event(self, payload: Dict[str, Any], topic_hint: Optional[str] = None) -> ParsedWebhookEvent:
        topic = topic_hint or payload.get("topic") or "unknown"
        event_id = str(payload.get("admin_graphql_api_id") or payload.get("id") or hashlib.sha256(str(payload).encode()).hexdigest())
        event_time = _parse_iso(payload.get("updated_at") or payload.get("created_at"))
        norm_order = None
        norm_inv = None

        if topic in {"orders/create", "orders/updated"}:
            items: List[NormalizedOrderItem] = []
            gross = Decimal("0.00")
            for li in payload.get("line_items", []):
                qty = int(li.get("quantity", 1))
                price = _dec(li.get("price"))
                gross += price * qty
                items.append(
                    NormalizedOrderItem(
                        sku=li.get("sku") or f"SHOP-{li.get('variant_id', 'ITEM')}",
                        product_name=li.get("title", "Shopify Item"),
                        quantity=qty,
                        unit_price=price,
                        discount_amount=_dec(li.get("total_discount")),
                        external_product_id=str(li.get("product_id")) if li.get("product_id") else None,
                        external_variant_id=str(li.get("variant_id")) if li.get("variant_id") else None,
                    )
                )
            total = _dec(payload.get("total_price"))
            disc = _dec(payload.get("total_discounts"))
            tax = _dec(payload.get("total_tax"))
            cust = payload.get("customer") or {}
            email_hash = hashlib.sha256(cust["email"].lower().encode("utf-8")).hexdigest() if cust.get("email") else None
            norm_order = NormalizedOrder(
                external_order_id=str(payload.get("id") or event_id),
                order_number=payload.get("name"),
                event_time=event_time,
                status="completed",
                channel="online",
                currency=payload.get("currency", "USD"),
                external_customer_id=str(cust.get("id")) if cust.get("id") else None,
                customer_email_hash=email_hash,
                gross_amount=gross,
                discount_amount=disc,
                tax_amount=tax,
                net_amount=max(Decimal("0.00"), total),
                items=items,
                raw=payload,
            )
        elif topic == "inventory_levels/update":
            avail = int(payload.get("available") or 0)
            norm_inv = NormalizedInventoryLevel(
                external_product_id=str(payload.get("inventory_item_id")) if payload.get("inventory_item_id") else None,
                sku=payload.get("sku"),
                available_qty=avail,
                on_hand_qty=avail,
                event_time=event_time,
                external_event_id=event_id,
                movement_type="count_sync",
                raw=payload,
            )

        return ParsedWebhookEvent(
            external_event_id=f"{topic}:{event_id}",
            topic=topic,
            event_time=event_time,
            payload=payload,
            normalized_order=norm_order,
            normalized_inventory=norm_inv,
        )
