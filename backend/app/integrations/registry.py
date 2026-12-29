from __future__ import annotations

from typing import Dict, List

from app.core.config import get_settings
from app.integrations.base import RetailConnector
from app.integrations.shopify.adapter import ShopifyConnector
from app.integrations.square.adapter import SquareConnector


def get_connector(provider: str) -> RetailConnector:
    s = get_settings()
    p = provider.lower().strip()
    if p == "square":
        return SquareConnector(
            access_token=s.square_access_token,
            location_id=s.square_location_id,
            environment=s.square_environment,
            webhook_signature_key=s.square_webhook_signature_key,
            webhook_notification_url=s.square_webhook_notification_url,
            api_version=s.square_api_version,
        )
    if p == "shopify":
        return ShopifyConnector(
            shop_domain=s.shopify_shop_domain,
            access_token=s.shopify_access_token,
            webhook_secret=s.shopify_webhook_secret,
            environment=s.shopify_environment,
            api_version=s.shopify_api_version,
        )
    raise ValueError(f"Unsupported connector provider: {provider}")


def list_connectors() -> Dict[str, RetailConnector]:
    return {
        "square": get_connector("square"),
        "shopify": get_connector("shopify"),
    }


def list_connector_statuses() -> List[Dict]:
    items = []
    for name, conn in list_connectors().items():
        configured = conn.is_configured()
        items.append(
            {
                "provider": name,
                "environment": conn.environment,
                "configured": configured,
                "status": "ready_to_verify" if configured else "configuration_required",
                "missing_fields": conn.missing_configuration(),
                "setup": conn.get_setup_instructions(),
            }
        )
    return items
