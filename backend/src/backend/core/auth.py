import logging
from functools import lru_cache
from typing import Any, Dict

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.config import get_settings

logger = logging.getLogger(__name__)

security = HTTPBearer()

ALLOWED_ALGORITHMS = ["ES256", "RS256"]
AUDIENCE = "authenticated"
LEEWAY_SECONDS = 10


def get_supabase_url() -> str:
    return get_settings().supabase_url.rstrip("/")


@lru_cache(maxsize=1)
def get_jwks_client() -> jwt.PyJWKClient:
    return jwt.PyJWKClient(
        f"{get_supabase_url()}/auth/v1/.well-known/jwks.json",
        lifespan=600,
        timeout=5,
    )


def get_signing_key(token: str) -> jwt.PyJWK:
    kid = jwt.get_unverified_header(token).get("kid")
    client = get_jwks_client()
    signing_key = client.match_kid(client.get_signing_keys(), kid)
    if signing_key is None:
        raise jwt.PyJWKClientError(f"No signing key matches kid {kid!r}")
    return signing_key


def decode_access_token(token: str) -> Dict[str, Any]:
    signing_key = get_signing_key(token)
    return jwt.decode(
        token,
        signing_key.key,
        algorithms=ALLOWED_ALGORITHMS,
        audience=AUDIENCE,
        issuer=f"{get_supabase_url()}/auth/v1",
        leeway=LEEWAY_SECONDS,
        options={"require": ["exp", "sub"]},
    )


def get_current_user_id(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> str:
    try:
        return decode_access_token(credentials.credentials)["sub"]

    except jwt.PyJWKClientConnectionError as e:
        logger.error("Could not fetch Supabase JWKS.", exc_info=e)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service unavailable",
        )

    except jwt.PyJWTError as e:
        logger.warning("Rejected access token: %s", e)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )
