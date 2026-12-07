from __future__ import annotations

import time
from types import SimpleNamespace

import jwt
import pytest
from fastapi import HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials

from backend.core import auth

SECRET = "s" * 32


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: SimpleNamespace(jwt_secret=SECRET, access_token_minutes=15),
    )


def encode(secret: str = SECRET, **overrides) -> str:
    now = int(time.time())
    claims = {"sub": "user-123", "type": "access", "iat": now, "exp": now + 600}
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, secret, algorithm="HS256")


def call(token: str) -> str:
    return auth.get_current_user_id(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))


def test_password_hash_verifies_only_the_original_password():
    password_hash = auth.hash_password("correct horse battery")

    assert password_hash != "correct horse battery"
    assert auth.verify_password(password_hash, "correct horse battery") is True
    assert auth.verify_password(password_hash, "wrong password") is False


def test_verify_password_rejects_malformed_hash():
    assert auth.verify_password("not-a-hash", "anything") is False


def test_created_access_token_resolves_to_user_id():
    assert call(auth.create_access_token("user-42")) == "user-42"


def test_small_clock_skew_is_tolerated():
    assert call(encode(iat=int(time.time()) + 5)) == "user-123"


@pytest.mark.parametrize(
    "token",
    [
        encode(exp=int(time.time()) - 60),
        encode(secret="x" * 32),
        encode(type="refresh"),
        encode(sub=None),
        encode(type=None),
        "not-a-jwt",
    ],
    ids=["expired", "wrong-secret", "wrong-type", "missing-sub", "missing-type", "garbage"],
)
def test_invalid_tokens_are_rejected_with_401(token):
    with pytest.raises(HTTPException) as exc:
        call(token)

    assert exc.value.status_code == status.HTTP_401_UNAUTHORIZED


def test_refresh_tokens_are_random_and_hashed_deterministically():
    first, second = auth.new_refresh_token(), auth.new_refresh_token()

    assert first != second
    assert auth.hash_refresh_token(first) == auth.hash_refresh_token(first)
    assert auth.hash_refresh_token(first) != first
