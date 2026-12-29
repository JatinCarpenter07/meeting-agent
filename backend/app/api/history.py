import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.exports import _members
from app.api.meetings import _get_owned
from app.db.models import User
from app.db.session import get_db
from app.services import history

router = APIRouter(prefix="/history", tags=["history"])


def _names(db: Session, user: User) -> dict:
    return {i: m.name for i, m in _members(db, user).items()}


@router.get("")
def all_meetings(user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)) -> dict:
    return history.summaries(db, user.id, _names(db, user))


@router.get("/{meeting_id}")
def one_meeting(meeting_id: uuid.UUID, user: User = Depends(get_current_user),
                db: Session = Depends(get_db)) -> dict:
    meeting = _get_owned(db, user, meeting_id)  # 404 for another user's meeting
    return history.detail(db, meeting.id, _names(db, user))
