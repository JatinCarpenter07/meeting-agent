from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.models import IntegrationConnection, User
from app.db.session import get_db
from app.domain.integration_schemas import IntegrationOut
from app.providers import registry
from app.providers.base import OAuthError
from app.services import audit, integration_service

router = APIRouter(prefix="/integrations", tags=["integrations"])


def _oauth_provider(key: str):
    try:
        return registry.get_task(key)
    except KeyError:
        raise HTTPException(404, "Integration not found.")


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