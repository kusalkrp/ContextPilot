"""
Stripe webhook handler.
Listens for subscription events and updates the user's tier in Supabase user metadata.

Events handled:
  - checkout.session.completed     → activate Pro/Team
  - customer.subscription.deleted  → downgrade to Free
  - invoice.payment_failed         → mark as payment_failed (grace period logic TBD)

Webhook endpoint: POST /billing/webhook
Stripe sends this to your public URL — set up via Stripe Dashboard → Webhooks.
"""

from __future__ import annotations

import structlog
import stripe  # type: ignore[import]
from fastapi import APIRouter, HTTPException, Request

from src.models.settings import settings

log = structlog.get_logger(__name__)
router = APIRouter(prefix="/billing")

# Map Stripe price IDs to tiers (set these in Stripe Dashboard)
PRICE_TO_TIER: dict[str, str] = {
    # Set via settings / env vars in production
    # settings.stripe_pro_price_id: "pro",
    # settings.stripe_team_price_id: "team",
    # settings.stripe_lifetime_price_id: "pro",  # lifetime = permanent Pro
}


@router.post("/webhook")
async def stripe_webhook(request: Request) -> dict:
    payload = await request.body()
    sig_header = request.headers.get("stripe-signature", "")

    try:
        event = stripe.Webhook.construct_event(
            payload, sig_header, settings.stripe_webhook_secret
        )
    except stripe.error.SignatureVerificationError:
        raise HTTPException(status_code=400, detail="Invalid Stripe signature")

    event_type: str = event["type"]
    data = event["data"]["object"]

    log.info("Stripe webhook received", event_type=event_type)

    if event_type == "checkout.session.completed":
        await _handle_checkout_completed(data)

    elif event_type == "customer.subscription.deleted":
        await _handle_subscription_cancelled(data)

    elif event_type == "invoice.payment_failed":
        log.warning("Payment failed", customer=data.get("customer"))

    return {"received": True}


async def _handle_checkout_completed(session: dict) -> None:
    """Activate Pro or Team tier for the user."""
    customer_email = session.get("customer_email") or session.get("customer_details", {}).get("email")
    price_id = _extract_price_id(session)
    tier = PRICE_TO_TIER.get(price_id, "pro")

    if not customer_email:
        log.error("No email in checkout session", session_id=session.get("id"))
        return

    await _update_supabase_tier(customer_email, tier)
    log.info("Tier activated", email=customer_email, tier=tier)


async def _handle_subscription_cancelled(subscription: dict) -> None:
    """Downgrade to Free tier when subscription is cancelled."""
    customer_id = subscription.get("customer")
    if not customer_id:
        return

    # Retrieve customer email from Stripe
    import httpx
    async with httpx.AsyncClient() as client:
        resp = await client.get(
            f"https://api.stripe.com/v1/customers/{customer_id}",
            auth=(settings.stripe_secret_key, ""),
        )
        if resp.is_success:
            email = resp.json().get("email")
            if email:
                await _update_supabase_tier(email, "free")
                log.info("Tier downgraded to free", email=email)


async def _update_supabase_tier(email: str, tier: str) -> None:
    """Update user metadata in Supabase via Admin API."""
    import httpx
    async with httpx.AsyncClient() as client:
        # Find user by email
        resp = await client.get(
            f"{settings.supabase_url}/auth/v1/admin/users",
            headers={
                "apikey": settings.supabase_service_role_key,
                "Authorization": f"Bearer {settings.supabase_service_role_key}",
            },
            params={"email": email},
        )
        if not resp.is_success:
            log.error("Failed to find Supabase user", email=email)
            return

        users = resp.json().get("users", [])
        if not users:
            log.warning("User not found in Supabase", email=email)
            return

        user_id = users[0]["id"]

        # Update user metadata with new tier
        update_resp = await client.put(
            f"{settings.supabase_url}/auth/v1/admin/users/{user_id}",
            headers={
                "apikey": settings.supabase_service_role_key,
                "Authorization": f"Bearer {settings.supabase_service_role_key}",
            },
            json={"user_metadata": {"tier": tier}},
        )
        if not update_resp.is_success:
            log.error("Failed to update Supabase user tier", user_id=user_id, tier=tier)


def _extract_price_id(session: dict) -> str:
    line_items = session.get("line_items", {}).get("data", [])
    if line_items:
        return line_items[0].get("price", {}).get("id", "")
    return ""
