import re
from typing import Literal

from pydantic import BaseModel, Field
from rapidfuzz import fuzz

from app.domain.schemas import MemberRef, OwnerStatus

GROUP_WORDS = {"everyone", "everybody", "team", "all", "we", "someone", "somebody",
               "anyone", "tbd", "nobody", "none", "unknown"}
FUZZY_MIN = 85
FUZZY_TIE = 5


class OwnerMatch(BaseModel):
    status: OwnerStatus
    name: str | None = None
    member_id: str | None = None
    candidates: list[str] = Field(default_factory=list)
    method: Literal["exact", "first_name", "fuzzy", "as_spoken"] | None = None


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", "", s.lower())).strip()


def _resolved(m: MemberRef, method: str) -> OwnerMatch:
    return OwnerMatch(status="resolved", name=m.name, member_id=m.id, method=method)


def resolve_owner(raw: str | None, members: list[MemberRef]) -> OwnerMatch:
    if not raw or not raw.strip():
        return OwnerMatch(status="unassigned")
    key = _norm(raw)
    if not key or key in GROUP_WORDS:
        return OwnerMatch(status="unassigned")

    # Guest with no attendee list: keep the name as spoken
    if not members:
        return OwnerMatch(status="resolved", name=raw.strip(), method="as_spoken")

    # 1) exact full name or alias
    exact = [m for m in members
             if key == _norm(m.name) or key in {_norm(a) for a in m.aliases}]
    if len(exact) == 1:
        return _resolved(exact[0], "exact")
    if len(exact) > 1:
        return OwnerMatch(status="ambiguous", candidates=[m.name for m in exact])

    # 2) first name (or any single name part)
    parts = [m for m in members if key in _norm(m.name).split()]
    if len(parts) == 1:
        return _resolved(parts[0], "first_name")
    if len(parts) > 1:
        return OwnerMatch(status="ambiguous", candidates=[m.name for m in parts])

    # 3) fuzzy match
    scored = []
    for m in members:
        forms = [m.name, *m.aliases, *m.name.split()]
        scored.append((max(fuzz.ratio(key, _norm(f)) for f in forms), m))
    scored.sort(key=lambda x: -x[0])
    top = scored[0][0]
    if top >= FUZZY_MIN:
        close = [m for s, m in scored if s >= FUZZY_MIN and top - s <= FUZZY_TIE]
        if len(close) == 1:
            return _resolved(close[0], "fuzzy")
        return OwnerMatch(status="ambiguous", candidates=[m.name for m in close])
    return OwnerMatch(status="unknown")