from __future__ import annotations

import json
import logging
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import utc_now
from app.ingestion.engine import enqueue_webhook_event, log_ingestion, process_webhook_event
from app.integrations.registry import get_connector

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/webhooks", tags=["Webhooks"])


@router.post("/square", status_code=status.HTTP_202_ACCEPTED)
async def receive_square_webhook(
    request: Request,
    x_square_hmacsha256_signature: Optional[str] = Header(default=None, alias="x-square-hmacsha256-signature"),
    data_environment: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    raw_body = await request.body()
    connector = get_connector("square")
    env = (data_environment or connector.environment).lower()
    if env not in {"production", "sandbox"}:
        env = connector.environment

    # Always require valid signature if signing key is configured
    sig_valid = connector.verify_webhook_signature(
        raw_body=raw_body,
        signature_header=x_square_hmacsha256_signature,
        notification_url=str(request.url),
    )
    if connector.webhook_signature_key and not sig_valid:
        log_ingestion(
            db,
            provider="square",
            data_environment=env,
            operation="webhook_rejected",
            level="WARNING",
            message="Rejected Square webhook due to invalid HMAC-SHA256 signature.",
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Square webhook signature.")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON webhook payload.")

    parsed = connector.parse_webhook_event(payload)
    evt, is_dup = enqueue_webhook_event(
        db,
        provider="square",
        topic=parsed.topic,
        external_event_id=parsed.external_event_id,
        raw_body=raw_body,
        raw_payload=payload,
        event_time=parsed.event_time,
        data_environment=env,
        signature_valid=sig_valid,
    )
    return {
        "status": "duplicate_ignored" if is_dup else "accepted",
        "event_id": evt.id,
        "external_event_id": evt.external_event_id,
        "topic": evt.topic,
        "signature_valid": sig_valid,
        "data_environment": env,
    }


@router.post("/shopify", status_code=status.HTTP_202_ACCEPTED)
async def receive_shopify_webhook(
    request: Request,
    x_shopify_hmac_sha256: Optional[str] = Header(default=None, alias="X-Shopify-Hmac-Sha256"),
    x_shopify_topic: Optional[str] = Header(default=None, alias="X-Shopify-Topic"),
    x_shopify_webhook_id: Optional[str] = Header(default=None, alias="X-Shopify-Webhook-Id"),
    data_environment: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    raw_body = await request.body()
    connector = get_connector("shopify")
    env = (data_environment or connector.environment).lower()
    if env not in {"production", "sandbox"}:
        env = connector.environment

    sig_valid = connector.verify_webhook_signature(
        raw_body=raw_body,
        signature_header=x_shopify_hmac_sha256,
    )
    if connector.webhook_secret and not sig_valid:
        log_ingestion(
            db,
            provider="shopify",
            data_environment=env,
            operation="webhook_rejected",
            level="WARNING",
            message="Rejected Shopify webhook due to invalid HMAC-SHA256 signature.",
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Shopify webhook signature.")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON webhook payload.")

    parsed = connector.parse_webhook_event(payload, topic_hint=x_shopify_topic)
    ext_event_id = x_shopify_webhook_id or parsed.external_event_id
    evt, is_dup = enqueue_webhook_event(
        db,
        provider="shopify",
        topic=parsed.topic,
        external_event_id=ext_event_id,
        raw_body=raw_body,
        raw_payload=payload,
        event_time=parsed.event_time,
        data_environment=env,
        signature_valid=sig_valid,
    )
    return {
        "status": "duplicate_ignored" if is_dup else "accepted",
        "event_id": evt.id,
        "external_event_id": evt.external_event_id,
        "topic": evt.topic,
        "signature_valid": sig_valid,
        "data_environment": env,
    }
