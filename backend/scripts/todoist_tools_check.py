"""Real check against your connected Todoist account.
   python -m scripts.todoist_tools_check APP_EMAIL                             (projects)
   python -m scripts.todoist_tools_check APP_EMAIL PROJECT_ID                  (assignees)
   python -m scripts.todoist_tools_check APP_EMAIL PROJECT_ID ASSIGNEE_EMAIL   (test task)
"""
import sys
from datetime import timedelta

from sqlalchemy import select

from app.agents.nodes.date_resolver import today_ist
from app.db.models import User
from app.db.session import SessionLocal
from app.domain.schemas import TaskDraft
from app.services.assignee_match import match_assignee
from app.services.integration_service import call_with_refresh


def main() -> None:
    args = sys.argv[1:]
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == args[0].lower()))
        if user is None:
            sys.exit("No user with that email.")

        def run(action):
            return call_with_refresh(db, user.id, "todoist", action)

        if len(args) == 1:
            for p in run(lambda p, c: p.list_containers(c)):
                print(p.id, p.name)
            return
        people = run(lambda p, c: p.list_assignees(c, args[1]))
        if len(args) == 2:
            for a in people:
                print(a.id, a.name, a.email)
            if not people:
                print("No collaborators. Share the project in Todoist first.")
            return
        person = match_assignee(args[2], None, people)
        if person is None:
            sys.exit("That email is not a collaborator of this project.")
        task = TaskDraft(title="Test assigned task", description="From Meeting-to-Action",
                         deadline=today_ist() + timedelta(days=3), priority="high",
                         source_quote="test")
        print(run(lambda p, c: p.create_task(c, args[1], task, person.id)))


if __name__ == "__main__":
    main()
