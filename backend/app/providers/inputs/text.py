from datetime import date

from app.domain.schemas import MemberRef, Transcript


class TextInputAdapter:
    key = "text"

    async def to_transcript(self, payload: dict) -> Transcript:
        text = (payload.get("text") or "").replace("\r\n", "\n").strip()
        if not text:
            raise ValueError("Transcript is empty")
        meeting_date = payload.get("meeting_date")
        if not isinstance(meeting_date, date):
            raise ValueError("meeting_date is required")
        attendees = [a if isinstance(a, MemberRef) else MemberRef(name=a)
                     for a in payload.get("attendees", [])]
        return Transcript(text=text, title=payload.get("title") or "Untitled meeting",
                          meeting_date=meeting_date, attendees=attendees)