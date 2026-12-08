import uuid
from datetime import date

from app.core.security import hash_password
from app.db.models import Meeting, Task, User
from app.db.session import SessionLocal
from app.services.reference_context import build_reference_context


def make_user(name: str) -> User:
    return User(name=name, email=f"{uuid.uuid4().hex[:8]}@example.com",
                password_hash=hash_password("password123"))


def main() -> None:
    with SessionLocal() as db:
        owner, other = make_user("Context Owner"), make_user("Other User")
        db.add_all([owner, other])
        db.flush()
        meeting = Meeting(user_id=owner.id, title="Budget kickoff",
                          meeting_date=date(2026, 12, 1), transcript_text="(not used)",
                          summary="The team agreed to finalise the budget this week.\n\n"
                                  "Decisions:\n- Finance gets the revised numbers first.",
                          status="saved")
        db.add(meeting)
        db.flush()
        db.add_all([
            Task(meeting_id=meeting.id, title="Send revised budget to finance",
                 owner_name_raw="Rahul", deadline=date(2026, 12, 4),
                 source_quote="x", status="approved"),
            Task(meeting_id=meeting.id, title="THIS ONE WAS REJECTED",
                 source_quote="x", status="rejected")])
        db.commit()
        try:
            print("OWNER SEES:\n" + build_reference_context(owner.id, [meeting.id]))
            print("\nOTHER USER SEES:", repr(build_reference_context(other.id, [meeting.id])))
        finally:
            db.delete(owner)
            db.delete(other)
            db.commit()  # the database cascades to the meeting and tasks


if __name__ == "__main__":
    main()