import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.models import Member, User
from app.db.session import get_db
from app.domain.member_schemas import MemberIn, MemberOut

router = APIRouter(prefix="/members", tags=["members"])

DUPLICATE_MSG = "You already have a member with this email."


def _get_owned(db: Session, user: User, member_id: uuid.UUID) -> Member:
    member = db.scalar(
        select(Member).where(Member.id == member_id, Member.user_id == user.id))
    if member is None:
        raise HTTPException(404, "Member not found.")
    return member


@router.get("", response_model=list[MemberOut])
def list_members(user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)) -> list[Member]:
    stmt = select(Member).where(Member.user_id == user.id).order_by(Member.name)
    return list(db.scalars(stmt))


@router.post("", response_model=MemberOut, status_code=201)
def create_member(body: MemberIn, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)) -> Member:
    email = body.email.lower()
    if db.scalar(select(Member).where(Member.user_id == user.id, Member.email == email)):
        raise HTTPException(409, DUPLICATE_MSG)
    member = Member(user_id=user.id, name=body.name, email=email,
                    aliases=body.aliases, notify_enabled=body.notify_enabled)
    db.add(member)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, DUPLICATE_MSG)
    return member


@router.put("/{member_id}", response_model=MemberOut)
def update_member(member_id: uuid.UUID, body: MemberIn,
                  user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)) -> Member:
    member = _get_owned(db, user, member_id)
    email = body.email.lower()
    clash = db.scalar(select(Member).where(
        Member.user_id == user.id, Member.email == email, Member.id != member.id))
    if clash:
        raise HTTPException(409, DUPLICATE_MSG)
    member.name = body.name
    member.email = email
    member.aliases = body.aliases
    member.notify_enabled = body.notify_enabled
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, DUPLICATE_MSG)
    return member


@router.delete("/{member_id}", status_code=204)
def delete_member(member_id: uuid.UUID, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)) -> None:
    member = _get_owned(db, user, member_id)
    db.delete(member)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409, "This member is linked to a meeting and cannot be deleted yet.")