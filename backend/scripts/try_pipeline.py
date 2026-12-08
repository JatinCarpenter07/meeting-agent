import json
import sys
from datetime import date
from pathlib import Path

from app.agents.pipeline import run_pipeline
from app.domain.schemas import MemberRef, Transcript


def load(txt_path: str) -> Transcript:
    p = Path(txt_path)
    meta_path = p.parent / (p.stem + ".meta.json")
    meta = {}
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
    else:
        print(f"Warning: {meta_path.name} not found, using today's date and no attendees")
    raw_date = meta.get("meeting_date") or meta.get("date")
    attendees = []
    for a in meta.get("attendees", []):
        if isinstance(a, str):
            attendees.append(MemberRef(name=a))
        else:
            attendees.append(MemberRef(name=a["name"], email=a.get("email"),
                                       aliases=a.get("aliases", [])))
    return Transcript(text=p.read_text(encoding="utf-8-sig"),
                      title=meta.get("title") or p.stem,
                      meeting_date=date.fromisoformat(raw_date) if raw_date else date.today(),
                      attendees=attendees)

if __name__ == "__main__":
    result = run_pipeline(load(sys.argv[1]))
    print(f"\nTASKS ({len(result.tasks)})")
    for t in result.tasks:
        owner = t.owner_member or t.owner_name or "-"
        print(f"- {t.title} | owner={owner} ({t.owner_status}) | due={t.deadline or t.deadline_text or '-'} | {t.priority.value}")
    print(f"\nREJECTED ({len(result.rejected)})")
    for r in result.rejected:
        print(f"- {r.title}: {r.reason}")
    print(f"\nQUESTIONS ({len(result.questions)})")
    for q in result.questions:
        print(f"- {q.question}")