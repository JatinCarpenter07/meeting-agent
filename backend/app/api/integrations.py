from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.encryption import EncryptionError
from app.db.models import IntegrationConnection, User
from app.db.session import get_db
from app.domain.integration_schemas import (AssigneesOut, ContainersOut, IntegrationOut,
                                            IntegrationSettingsIn)
from app.providers import registry
from app.providers.base import OAuthError, ProviderError
from app.services import audit, integration_service

router = APIRouter(prefix="/integrations", tags=["integrations"])

# never 401 here: the UI would treat it as an expired login
ERROR_STATUS = {"UNAUTHORIZED": 409, "LIMIT": 409, "RATE_LIMIT": 429,
                "UNAVAILABLE": 503, "TIMEOUT": 503, "ERROR": 502}


def _oauth_provider(key: str):
    try:
        return registry.get_task(key)
    except KeyError:
        raise HTTPException(404, "Integration not found.")


@contextmanager
def _provider_errors(name: str):
    try:
        yield
    except (integration_service.NotConnected, EncryptionError):
        raise HTTPException(409, f"Connect {name} on the Settings page first.")
    except ProviderError as e:
        raise HTTPException(ERROR_STATUS.get(e.code, 502), str(e))
    except OAuthError as e:
        raise HTTPException(502, str(e))


def _containers(db: Session, user: User, key: str):
    return integration_service.call_with_refresh(
        db, user.id, key, lambda p, c: p.list_containers(c))

def _page(message: str, status: int = 200) -> HTMLResponse:
    # fixed text only: never echo query parameters into HTML
    return HTMLResponse(f"<h3>{message}</h3><p>You can close this tab.</p>", status)


@router.get("", response_model=list[IntegrationOut])
def list_integrations(user: User = Depends(get_current_user),
                      db: Session = Depends(get_db)) -> list[dict]:
    active = set(db.scalars(select(IntegrationConnection.provider_key).where(
        IntegrationConnection.user_id == user.id,
        IntegrationConnection.status == "active")))
    return [{**item, "connected": "oauth" not in item["capabilities"] or item["key"] in active}
            for item in registry.describe()]


@router.get("/{key}/connect")
def connect(key: str, user: User = Depends(get_current_user),
            db: Session = Depends(get_db)) -> dict:
    provider = _oauth_provider(key)
    state = integration_service.create_state(db, user.id, key)
    try:
        return {"url": provider.auth_url(str(user.id), state)}
    except OAuthError as e:
        raise HTTPException(503, str(e))


@router.get("/{key}/callback", response_class=HTMLResponse)
def callback(key: str, state: str = "", code: str = "", error: str = "",
             db: Session = Depends(get_db)) -> HTMLResponse:
    _oauth_provider(key)
    user_id = integration_service.consume_state(db, key, state)
    if user_id is None:
        return _page("This link is invalid or has expired.", 400)
    if error or not code:
        return _page("Connection cancelled.")
    try:
        integration_service.connect(db, user_id, key, code)
    except OAuthError:
        return _page("Could not connect. Please try again.", 502)
    audit.log_event(db, user_id, "integration_connected", {"provider": key})
    db.commit()
    return _page("Connected successfully.")


@router.delete("/{key}", status_code=204)
def disconnect(key: str, user: User = Depends(get_current_user),
               db: Session = Depends(get_db)) -> None:
    _oauth_provider(key)
    integration_service.disconnect(db, user.id, key)
    audit.log_event(db, user.id, "integration_disconnected", {"provider": key})
    db.commit()


@router.get("/{key}/containers", response_model=ContainersOut)
def list_containers(key: str, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)) -> dict:
    provider = _oauth_provider(key)
    with _provider_errors(provider.display_name):
        containers = _containers(db, user, key)
    return {"containers": containers,
            "default_container_id": integration_service.get_default_container(db, user.id, key)}


@router.get("/{key}/containers/{container_id}/assignees", response_model=AssigneesOut)
def list_assignees(key: str, container_id: str, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)) -> dict:
    provider = _oauth_provider(key)
    with _provider_errors(provider.display_name):
        assignees = integration_service.call_with_refresh(
            db, user.id, key, lambda p, c: p.list_assignees(c, container_id))
    return {"assignees": assignees}


@router.put("/{key}/settings", status_code=204)
def save_settings(key: str, body: IntegrationSettingsIn,
                  user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)) -> None:
    provider = _oauth_provider(key)
    with _provider_errors(provider.display_name):
        ids = {c.id for c in _containers(db, user, key)}
        if body.default_container_id not in ids:
            raise HTTPException(422, "That project was not found.")
        integration_service.set_default_container(db, user.id, key, body.default_container_id)
    db.commit()
