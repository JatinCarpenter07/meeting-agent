from datetime import date

from app.agents.guardrails.grounding import check_tasks, is_grounded
from app.agents.guardrails.pii import mask_pii, unmask_text
from app.agents.nodes.date_resolver import resolve_deadline
from app.agents.nodes.owner_resolver import resolve_owner
from app.domain.schemas import ExtractedTask, MemberRef

MEETING = date(2026, 12, 8)  # a Tuesday

MEMBERS = [
    MemberRef(name="Rahul Sharma", aliases=["Rahul S"]),
    MemberRef(name="Rahul Verma"),
    MemberRef(name="Priya Nair", aliases=["Pri"]),
]


def test_dates():
    assert resolve_deadline("tomorrow", MEETING) == (date(2026, 12, 9), "resolved")
    assert resolve_deadline("by Friday", MEETING) == (date(2026, 12, 11), "resolved")
    assert resolve_deadline("next Friday", MEETING) == (date(2026, 12, 18), "resolved")
    assert resolve_deadline("in 2 weeks", MEETING) == (date(2026, 12, 22), "resolved")
    assert resolve_deadline("end of month", MEETING) == (date(2026, 12, 31), "resolved")
    assert resolve_deadline("by 15 December", MEETING) == (date(2026, 12, 15), "resolved")
    assert resolve_deadline("soon", MEETING) == (None, "vague")
    assert resolve_deadline(None, MEETING) == (None, "missing")


def test_owner_resolution():
    assert resolve_owner("Rahul", MEMBERS).status == "ambiguous"       # name appears twice
    assert resolve_owner("Rahul S", MEMBERS).name == "Rahul Sharma"    # alias
    assert resolve_owner("Pri", MEMBERS).name == "Priya Nair"
    assert resolve_owner("Priyaa", MEMBERS).name == "Priya Nair"       # fuzzy
    assert resolve_owner("Zed", MEMBERS).status == "unknown"
    assert resolve_owner("everyone", MEMBERS).status == "unassigned"


TRANSCRIPT = "Priya: I will send the revised budget to finance by Friday.\nRahul: Okay."


def test_invented_task_is_rejected():
    real = ExtractedTask(title="Send budget", source_quote="I will send the revised budget to finance by Friday")
    fake = ExtractedTask(title="Book venue", source_quote="Rahul will book the venue for the offsite next month")
    kept, rejected = check_tasks([real, fake], TRANSCRIPT)
    assert [t.title for t in kept] == ["Send budget"]
    assert rejected[0].title == "Book venue"


def test_grounding_ignores_case_and_punctuation():
    assert is_grounded("i will send the revised budget to finance by friday!", TRANSCRIPT)


def test_pii_roundtrip():
    text = "Mail priya@example.com or call 98765 43210. PAN ABCDE1234F. Meet on 08-12-2026 10:30."
    masked, mapping = mask_pii(text)
    assert "priya@example.com" not in masked and "98765" not in masked
    assert "08-12-2026" in masked                    # dates are not masked
    assert unmask_text(masked, mapping) == text