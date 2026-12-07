import uuid
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError
from sqlmodel import col, select, update

from backend.core.session_repository import db_operation
from backend.schemas.db import RefreshTokenRecord, UserRecord, utc_now
from backend.schemas.exceptions import EmailAlreadyRegistered, InvalidRefreshToken


def as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def create_user(email: str, password_hash: str) -> UserRecord:
    with db_operation("creating a user") as db:
        user = UserRecord(email=email, password_hash=password_hash)
        db.add(user)
        try:
            db.commit()
        except IntegrityError as e:
            raise EmailAlreadyRegistered() from e
        return user


def get_user_by_email(email: str) -> UserRecord | None:
    with db_operation("looking up a user by email") as db:
        return db.exec(select(UserRecord).where(UserRecord.email == email)).first()


def get_user(user_id: str) -> UserRecord | None:
    try:
        user_uuid = uuid.UUID(user_id)
    except ValueError:
        return None

    with db_operation("looking up a user") as db:
        return db.get(UserRecord, user_uuid)


def store_refresh_token(user_id: uuid.UUID, token_hash: str, expires_at: datetime) -> None:
    with db_operation("storing a refresh token") as db:
        db.add(RefreshTokenRecord(user_id=user_id, token_hash=token_hash, expires_at=expires_at))
        db.commit()


def rotate_refresh_token(old_hash: str, new_hash: str, expires_at: datetime) -> uuid.UUID:
    with db_operation("rotating a refresh token") as db:
        record = db.exec(
            select(RefreshTokenRecord).where(RefreshTokenRecord.token_hash == old_hash).with_for_update()
        ).first()
        if record is None:
            raise InvalidRefreshToken()

        now = utc_now()
        if record.revoked_at is not None:
            db.exec(
                update(RefreshTokenRecord)
                .where(
                    col(RefreshTokenRecord.user_id) == record.user_id,
                    col(RefreshTokenRecord.revoked_at).is_(None),
                )
                .values(revoked_at=now)
            )
            db.commit()
            raise InvalidRefreshToken()

        if as_utc(record.expires_at) <= now:
            raise InvalidRefreshToken()

        record.revoked_at = now
        db.add(record)
        db.add(RefreshTokenRecord(user_id=record.user_id, token_hash=new_hash, expires_at=expires_at))
        db.commit()
        return record.user_id


def revoke_refresh_token(token_hash: str) -> None:
    with db_operation("revoking a refresh token") as db:
        db.exec(
            update(RefreshTokenRecord)
            .where(
                col(RefreshTokenRecord.token_hash) == token_hash,
                col(RefreshTokenRecord.revoked_at).is_(None),
            )
            .values(revoked_at=utc_now())
        )
        db.commit()
