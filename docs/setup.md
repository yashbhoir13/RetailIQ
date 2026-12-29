# RetailIQ Setup & External Store Authorization Guide

## Environment Setup
1. Copy `.env.example` to `.env`.
2. Generate a strong random `SECRET_KEY` (at least 32 characters).
3. Update `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` before production launch.

## Square POS Integration
Official docs:
- https://developer.squareup.com/docs/orders-api/what-it-does
- https://developer.squareup.com/docs/inventory-api/webhooks

1. Create an application in the Square Developer Dashboard.
2. Choose **Sandbox** for test data or **Production** for an authorized live merchant store.
3. Grant OAuth/token scopes: `MERCHANT_PROFILE_READ`, `ORDERS_READ`, `ITEMS_READ`, `INVENTORY_READ`, `PAYMENTS_READ`.
4. Copy the target Location ID.
5. Configure a webhook subscription targeting `https://<your-domain>/api/v1/webhooks/square` for:
   - `order.created`
   - `order.updated`
   - `inventory.count.updated`
6. Set these variables in `.env`:
   ```env
   SQUARE_ENVIRONMENT=sandbox   # or production
   SQUARE_ACCESS_TOKEN=...
   SQUARE_LOCATION_ID=...
   SQUARE_WEBHOOK_SIGNATURE_KEY=...
   SQUARE_WEBHOOK_NOTIFICATION_URL=https://<your-domain>/api/v1/webhooks/square
   ```
7. Restart the backend and click **Test Connection** on the **Data Sources** page.

## Shopify Integration
Official docs:
- https://shopify.dev/docs/apps/build/apis
- https://shopify.dev/docs/apps/build/webhooks

1. In Shopify Admin -> Settings -> Apps and sales channels -> **Develop apps**, create a custom app.
2. Grant Admin API scopes: `read_products`, `read_orders`, `read_inventory`, `read_locations`.
3. Install the app on your store (or Shopify Development Store for `sandbox`).
4. Register webhooks pointing to `https://<your-domain>/api/v1/webhooks/shopify` for `orders/create`, `orders/updated`, and `inventory_levels/update`.
5. Set these variables in `.env`:
   ```env
   SHOPIFY_ENVIRONMENT=sandbox   # or production
   SHOPIFY_SHOP_DOMAIN=your-store.myshopify.com
   SHOPIFY_ACCESS_TOKEN=shpat_...
   SHOPIFY_WEBHOOK_SECRET=...
   ```
6. Restart the backend and verify via **Data Sources -> Test Connection**.

## Production Checklist
- Use PostgreSQL 16 (`DATABASE_URL=postgresql+psycopg2://...`).
- Terminate TLS (HTTPS) in front of the API so HMAC webhooks run over encrypted transport.
- Restrict `CORS_ORIGINS` to your deployed frontend origin.
- Set `DEFAULT_DATA_ENVIRONMENT=production` so users land on live store analytics.
