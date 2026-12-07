from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

from backend.config import get_settings
from backend.core.auth import (
    DUMMY_PASSWORD_HASH,
    create_access_token,
    get_current_user_id,
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    verify_password,
)
from backend.core.user_repository import (
    create_user,
    get_user,
    get_user_by_email,
    revoke_refresh_token,
    rotate_refresh_token,
    store_refresh_token,
)
from backend.rate_limit import limiter
from backend.schemas.api import AuthResponse, Credentials, UserOut
from backend.schemas.db import UserRecord, utc_now
from backend.schemas.exceptions import EmailAlreadyRegistered, InvalidRefreshToken

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "refresh_token"
REFRESH_COOKIE_PATH = "/api/auth"

INVALID_CREDENTIALS = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Invalid email or password.",
)


def invalid_refresh() -> JSONResponse:
    response = JSONResponse(
        status_code=status.HTTP_401_UNAUTHORIZED,
        content={"detail": "Session expired, please sign in again."},
    )
    clear_refresh_cookie(response)
    return response


def refresh_expiry():
    return utc_now() + timedelta(days=get_settings().refresh_token_days)


def set_refresh_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=settings.refresh_token_days * 24 * 3600,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)


def to_user_out(user: UserRecord) -> UserOut:
    return UserOut(id=str(user.id), email=user.email)


def start_session(response: Response, user: UserRecord) -> AuthResponse:
    refresh_token = new_refresh_token()
    store_refresh_token(user.id, hash_refresh_token(refresh_token), refresh_expiry())
    set_refresh_cookie(response, refresh_token)
    return AuthResponse(access_token=create_access_token(str(user.id)), user=to_user_out(user))


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=AuthResponse)
@limiter.limit("5/minute")
def register(request: Request, response: Response, body: Credentials) -> AuthResponse:
    try:
        user = create_user(body.email, hash_password(body.password))
    except EmailAlreadyRegistered:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    return start_session(response, user)


@router.post("/login", response_model=AuthResponse)
@limiter.limit("10/minute")
def login(request: Request, response: Response, body: Credentials) -> AuthResponse:
    user = get_user_by_email(body.email)
    if user is None:
        verify_password(DUMMY_PASSWORD_HASH, body.password)
        raise INVALID_CREDENTIALS

    if not verify_password(user.password_hash, body.password):
        raise INVALID_CREDENTIALS

    return start_session(response, user)


@router.post("/refresh", response_model=AuthResponse)
@limiter.limit("30/minute")
def refresh(request: Request, response: Response) -> AuthResponse | JSONResponse:
    old_token = request.cookies.get(REFRESH_COOKIE)
    if not old_token:
        return invalid_refresh()

    new_token = new_refresh_token()
    try:
        user_id = rotate_refresh_token(
            hash_refresh_token(old_token), hash_refresh_token(new_token), refresh_expiry()
        )
    except InvalidRefreshToken:
        return invalid_refresh()

    user = get_user(str(user_id))
    if user is None:
        return invalid_refresh()

    set_refresh_cookie(response, new_token)
    return AuthResponse(access_token=create_access_token(str(user.id)), user=to_user_out(user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response) -> None:
    token = request.cookies.get(REFRESH_COOKIE)
    if token:
        revoke_refresh_token(hash_refresh_token(token))
    clear_refresh_cookie(response)


@router.get("/me", response_model=UserOut)
def me(user_id: str = Depends(get_current_user_id)) -> UserOut:
    user = get_user(user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User no longer exists.")
    return to_user_out(user)
