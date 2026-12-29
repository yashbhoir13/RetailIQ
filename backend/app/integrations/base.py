from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional


@dataclass
class NormalizedLocation:
    external_store_id: str
    name: str
    currency: str = "USD"
    timezone: str = "UTC"
    country: Optional[str] = None
    city: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass
class NormalizedProduct:
    external_product_id: str
    sku: str
    name: str
    unit_price: Decimal
    unit_cost: Optional[Decimal] = None  # None when provider does not supply cost
    external_variant_id: Optional[str] = None
    category_name: str = "Uncategorized"
    brand: Optional[str] = None
    currency: str = "USD"
    is_active: bool = True
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass
class NormalizedOrderItem:
    sku: str
    product_name: str
    quantity: int
    unit_price: Decimal
    discount_amount: Decimal = Decimal("0.00")
    tax_amount: Decimal = Decimal("0.00")
    unit_cost: Optional[Decimal] = None
    category_name: Optional[str] = None
    external_product_id: Optional[str] = None
    external_variant_id: Optional[str] = None


@dataclass
class NormalizedOrder:
    external_order_id: str
    event_time: datetime
    status: str = "completed"
    channel: str = "pos"
    order_number: Optional[str] = None
    currency: str = "USD"
    external_customer_id: Optional[str] = None
    customer_email_hash: Optional[str] = None
    customer_region: Optional[str] = None
    gross_amount: Decimal = Decimal("0.00")
    discount_amount: Decimal = Decimal("0.00")
    tax_amount: Decimal = Decimal("0.00")
    refund_amount: Decimal = Decimal("0.00")
    net_amount: Decimal = Decimal("0.00")
    items: List[NormalizedOrderItem] = field(default_factory=list)
    payment_method: str = "card"
    external_payment_id: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass
class NormalizedInventoryLevel:
    external_product_id: Optional[str]
    sku: Optional[str]
    available_qty: int
    on_hand_qty: int
    reserved_qty: int = 0
    event_time: Optional[datetime] = None
    external_event_id: Optional[str] = None
    movement_type: str = "count_sync"
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ConnectorHealth:
    provider: str
    environment: str
    configured: bool
    status: str  # connected | configuration_required | disabled | error
    message: str
    missing_fields: List[str] = field(default_factory=list)
    setup_docs_url: Optional[str] = None
    checked_at: Optional[datetime] = None


@dataclass
class ParsedWebhookEvent:
    external_event_id: str
    topic: str
    event_time: datetime
    payload: Dict[str, Any]
    normalized_order: Optional[NormalizedOrder] = None
    normalized_inventory: Optional[NormalizedInventoryLevel] = None
    normalized_product: Optional[NormalizedProduct] = None


class RetailConnector(ABC):
    """Common interface implemented by Square, Shopify, and future POS/e-commerce adapters."""

    provider: str
    environment: str

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True only when required credentials are present."""

    @abstractmethod
    def missing_configuration(self) -> List[str]:
        """Return human-readable list of missing environment/config keys."""

    @abstractmethod
    def get_setup_instructions(self) -> Dict[str, Any]:
        """Return authorization and webhook subscription steps for store owners."""

    @abstractmethod
    async def health_check(self) -> ConnectorHealth:
        """Verify live connectivity (or report configuration_required without fabricating data)."""

    @abstractmethod
    async def sync_locations(self) -> List[NormalizedLocation]:
        """Fetch store locations."""

    @abstractmethod
    async def sync_products(self, cursor: Optional[str] = None) -> tuple[List[NormalizedProduct], Optional[str]]:
        """Fetch products page with pagination cursor."""

    @abstractmethod
    async def sync_orders(
        self,
        since: Optional[datetime] = None,
        cursor: Optional[str] = None,
    ) -> tuple[List[NormalizedOrder], Optional[str]]:
        """Fetch orders page with pagination cursor."""

    @abstractmethod
    async def sync_inventory(
        self,
        external_product_ids: Optional[List[str]] = None,
        cursor: Optional[str] = None,
    ) -> tuple[List[NormalizedInventoryLevel], Optional[str]]:
        """Fetch inventory counts page."""

    @abstractmethod
    def verify_webhook_signature(
        self,
        raw_body: bytes,
        signature_header: Optional[str],
        notification_url: Optional[str] = None,
    ) -> bool:
        """Cryptographically verify incoming webhook signature."""

    @abstractmethod
    def parse_webhook_event(self, payload: Dict[str, Any], topic_hint: Optional[str] = None) -> ParsedWebhookEvent:
        """Convert provider-specific webhook payload into a normalized event."""
