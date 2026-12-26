"""Real check against your connected Todoist account.
   python -m scripts.todoist_tools_check you@example.com            (lists projects)
   python -m scripts.todoist_tools_check you@example.com PROJECT_ID (also creates a test task)
"""
import asyncio
import sys

from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import User
from app.db.session import SessionLocal
from app.providers.mcp_client import call_mcp_tool
from app.services.integration_service import get_valid_access_token


def main() -> None:
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == sys.argv[1].lower()))
        if user is None:
            sys.exit("No user with that email.")
        token = get_valid_access_token(db, user.id, "todoist")

    def call(tool: str, args: dict) -> dict:
        result = asyncio.run(call_mcp_tool(
            get_settings().todoist_mcp_url, tool, args, {"X-Todoist-Token": token}))
        return result.structured_content

    for p in call("list_containers", {})["containers"]:
        print(p["id"], p["name"])
    if len(sys.argv) > 2:
        print(call("create_task", {"content": "Test task from Meeting-to-Action",
                                   "project_id": sys.argv[2], "priority": 3}))


if __name__ == "__main__":
    main()
