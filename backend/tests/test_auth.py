from __future__ import annotations

import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm
from fastapi import HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials

from backend.core import auth


SUPABASE_URL = "https://example.supabase.co"
ISSUER = f"{SUPABASE_URL}/auth/v1"
SIGNING_KEY = ec.generate_private_key(ec.SECP256R1())
OTHER_KEY = ec.generate_private_key(ec.SECP256R1())


KID = "test-key"


def make_jwk(key, kid: str = KID) -> jwt.PyJWK:
    jwk = json.loads(ECAlgorithm.to_jwk(key.public_key()))
    return jwt.PyJWK.from_dict({**jwk, "kid": kid, "alg": "ES256"})


class FakeJWKSClient:
    match_kid = staticmethod(jwt.PyJWKClient.match_kid)

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.refresh_calls = 0

    def get_signing_keys(self, refresh: bool = False) -> list[jwt.PyJWK]:
        if refresh:
            self.refresh_calls += 1
        if self.error is not None:
            raise self.error
        return [make_jwk(SIGNING_KEY)]


@pytest.fixture(autouse=True)
def supabase_env(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setattr(auth, "get_jwks_client", lambda: FakeJWKSClient())


def make_token(key=SIGNING_KEY, kid: str | None = KID, **overrides) -> str:
    now = int(time.time())
    claims = {
        "sub": "user-123",
        "aud": "authenticated",
        "iss": ISSUER,
        "iat": now,
        "exp": now + 3600,
    }
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    headers = {"kid": kid} if kid is not None else None
    return jwt.encode(claims, key, algorithm="ES256", headers=headers)


def call(token: str) -> str:
    return auth.get_current_user_id(
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    )


def test_valid_token_returns_subject():
    assert call(make_token()) == "user-123"


@pytest.mark.parametrize(
    "token",
    [
        make_token(exp=int(time.time()) - 10),
        make_token(aud="anon"),
        make_token(iss="https://evil.example.com/auth/v1"),
        make_token(key=OTHER_KEY),
        make_token(sub=None),
        make_token(kid="unknown-kid"),
        make_token(kid=None),
        "not-a-jwt",
    ],
    ids=["expired", "wrong-audience", "wrong-issuer", "wrong-key", "missing-sub", "unknown-kid", "missing-kid", "garbage"],
)
def test_invalid_tokens_are_rejected_with_401(token):
    with pytest.raises(HTTPException) as exc:
        call(token)

    assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED


def test_small_clock_skew_is_tolerated():
    assert call(make_token(iat=int(time.time()) + 5)) == "user-123"


def test_unknown_kid_does_not_force_jwks_refetch(monkeypatch):
    client = FakeJWKSClient()
    monkeypatch.setattr(auth, "get_jwks_client", lambda: client)

    with pytest.raises(HTTPException):
        call(make_token(kid="unknown-kid"))

    assert client.refresh_calls == 0


def test_empty_jwks_returns_401(monkeypatch):
    monkeypatch.setattr(
        auth,
        "get_jwks_client",
        lambda: FakeJWKSClient(jwt.PyJWKClientError("The JWKS endpoint did not contain any signing keys")),
    )

    with pytest.raises(HTTPException) as exc:
        call(make_token())

    assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED


def test_unreachable_jwks_endpoint_returns_503(monkeypatch):
    monkeypatch.setattr(
        auth,
        "get_jwks_client",
        lambda: FakeJWKSClient(jwt.PyJWKClientConnectionError("timeout")),
    )

    with pytest.raises(HTTPException) as exc:
        call(make_token())

    assert exc.value.status_code == status.HTTP_503_SERVICE_UNAVAILABLE


def test_missing_supabase_url_is_a_configuration_error(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL")

    with pytest.raises(ValueError):
        auth.get_supabase_url()
