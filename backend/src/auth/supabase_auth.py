"""
Supabase Auth integration.
Validates JWT tokens issued by Supabase for Pro/Team tier features.

All Pro-gated endpoints call `require_user()` as a FastAPI dependency.
Free tier endpoints (query, ingest) are unauthenticated — no token needed.
"""

from __future__ import annotations

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.models.settings import settings

bearer = HTTPBearer(auto_error=False)


class AuthUser:
    def __init__(self, user_id: str, email: str, tier: str) -> None:
        self.user_id = user_id
        self.email = email
        self.tier = tier  # "free" | "pro" | "team"

    @property
    def is_pro(self) -> bool:
        return self.tier in ("pro", "team")


async def require_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> AuthUser:
    if not credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing token")

    token = credentials.credentials
    try:
        payload = jwt.decode(
            token,
            settings.supabase_jwt_secret,
            algorithms=["HS256"],
            audience="authenticated",
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired")
    except jwt.InvalidTokenError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=f"Invalid token: {e}")

    user_id = payload.get("sub", "")
    email = payload.get("email", "")
    # Tier is stored in Supabase user metadata (set via webhook on Stripe payment)
    tier = payload.get("user_metadata", {}).get("tier", "free")

    return AuthUser(user_id=user_id, email=email, tier=tier)


async def optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> AuthUser | None:
    """Returns None if no valid token — used for endpoints that allow anonymous access."""
    if not credentials:
        return None
    try:
        return await require_user(credentials)
    except HTTPException:
        return None
