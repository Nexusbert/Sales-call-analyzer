"""
Privy auth verification.

Privy issues a signed JWT to the frontend after login (email/OTP or wallet).
The frontend sends this as a Bearer token; we verify it against Privy's JWKS
and upsert a local User row keyed on the Privy user id.

Docs: https://docs.privy.io/guide/server/authorization/verification
"""
import httpx
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.db_models import User

bearer_scheme = HTTPBearer()

_jwks_cache: dict | None = None


async def _get_jwks() -> dict:
    global _jwks_cache
    if _jwks_cache is None:
        async with httpx.AsyncClient() as client:
            resp = await client.get(settings.privy_jwks_url)
            resp.raise_for_status()
            _jwks_cache = resp.json()
    return _jwks_cache


async def verify_privy_token(token: str) -> dict:
    jwks = await _get_jwks()
    try:
        claims = jwt.decode(
            token,
            jwks,
            algorithms=["ES256"],
            audience=settings.privy_app_id,
            options={"verify_exp": True},
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid Privy token: {exc}",
        )
    return claims


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    claims = await verify_privy_token(credentials.credentials)
    privy_user_id = claims.get("sub")
    if not privy_user_id:
        raise HTTPException(status_code=401, detail="Token missing subject claim")

    result = await db.execute(select(User).where(User.privy_user_id == privy_user_id))
    user = result.scalar_one_or_none()

    if user is None:
        user = User(
            privy_user_id=privy_user_id,
            email=claims.get("email"),
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)

    return user
