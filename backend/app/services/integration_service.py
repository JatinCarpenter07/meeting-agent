import asyncio
import logging
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.encryption import EncryptionError, decrypt_token, encrypt_token
from app.db.models import IntegrationConnection, OAuthState
from app.providers import registry
from app.providers.base import Connection, OAuthError

log = logging.getLogger(__name__)


class NotConnected(RuntimeError):
    pass


def create_state(db: Session, user_id, key: str) -> str:
    now = datetime.now(timezone.utc)
    db.execute(delete(OAuthState).where(OAuthState.expires_at < now))
    state = secrets.token_urlsafe(32)
    db.add(OAuthState(state=state, user_id=user_id, provider_key=key,
                      expires_at=now + timedelta(minutes=get_settings().oauth_state_minutes)))
    db.commit()
    return state


def consume_state(db: Session, key: str, state: str):
    """Single use: the row is deleted as it is read. Returns the user id or None."""
    row = db.execute(delete(OAuthState)
                     .where(OAuthState.state == state, OAuthState.provider_key == key)
                     .returning(OAuthState.user_id, OAuthState.expires_at)).first()
    db.commit()
    if row is None or row.expires_at < datetime.now(timezone.utc):
        return None
    return row.user_id


def _get_row(db: Session, user_id, key: str, lock: bool = False):
    stmt = select(IntegrationConnection).where(
        IntegrationConnection.user_id == user_id,
        IntegrationConnection.provider_key == key)
    return db.scalar(stmt.with_for_update() if lock else stmt)


def _store(row: IntegrationConnection, conn: Connection) -> None:
    row.access_token_enc = encrypt_token(conn.access_token)
    row.refresh_token_enc = (encrypt_token(conn.refresh_token)
                             if conn.refresh_token else None)
    row.expires_at = conn.expires_at
    row.scopes = conn.scopes or row.scopes
    row.status = "active"


def _load(row: IntegrationConnection) -> Connection:
    return Connection(
        provider_key=row.provider_key,
        access_token=decrypt_token(row.access_token_enc),
        refresh_token=(decrypt_token(row.refresh_token_enc)
                       if row.refresh_token_enc else None),
        expires_at=row.expires_at, settings=row.settings or {}, scopes=row.scopes)


def connect(db: Session, user_id, key: str, code: str) -> None:
    """Exchange the code and save the tokens. The caller commits."""
    conn = asyncio.run(registry.get_task(key).handle_callback(str(user_id), code))
    row = _get_row(db, user_id, key)
    if row is None:
        row = IntegrationConnection(user_id=user_id, provider_key=key)
        db.add(row)
    _store(row, conn)


def get_valid_access_token(db: Session, user_id, key: str) -> str:
    """Refreshes if needed. Commits, which also releases the row lock."""
    row = _get_row(db, user_id, key, lock=True)
    if row is None or row.status != "active":
        raise NotConnected(key)
    conn = _load(row)
    soon = datetime.now(timezone.utc) + timedelta(minutes=5)
    if conn.expires_at and conn.expires_at <= soon:
        try:
            conn = asyncio.run(registry.get_task(key).refresh(conn))
        except OAuthError as e:
            if e.code != "invalid_grant":
                db.rollback()
                raise
            row.status = "revoked"
            db.commit()
            raise NotConnected(key) from e
        _store(row, conn)
    db.commit()
    return conn.access_token


def disconnect(db: Session, user_id, key: str) -> None:
    """Revoke if possible, then always delete the stored tokens. The caller commits."""
    try:
        get_valid_access_token(db, user_id, key)  # revoking needs a live token
        row = _get_row(db, user_id, key)
        asyncio.run(registry.get_task(key).disconnect(_load(row)))
    except (NotConnected, OAuthError, EncryptionError):
        log.warning("could not revoke %s token", key)
    except Exception:  # noqa: BLE001
        log.warning("revoke request for %s failed", key, exc_info=True)
    db.execute(delete(IntegrationConnection).where(
        IntegrationConnection.user_id == user_id,
        IntegrationConnection.provider_key == key))