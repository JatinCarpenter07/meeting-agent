"""Suggest which project collaborator a member is. The user confirms it in the UI."""
from app.providers.base import Assignee


def match_assignee(email: str | None, name: str | None,
                   assignees: list[Assignee]) -> Assignee | None:
    if email:
        for a in assignees:
            if a.email and a.email.lower() == email.lower():
                return a
    if name:  # only a unique full-name match: never guess between two people
        same = [a for a in assignees if a.name.strip().lower() == name.strip().lower()]
        if len(same) == 1:
            return same[0]
    return None
