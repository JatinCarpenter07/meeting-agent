import asyncio

import httpx

from app.core.config import get_settings
from app.providers.mcp_client import call_mcp_tool


async def main() -> None:
    s = get_settings()
    for url in (s.todoist_mcp_url, s.email_mcp_url):
        result = await call_mcp_tool(url, "ping")
        print(url, "->", result.content[0].text)
        blocked = httpx.post(url, json={})
        print(url, "without secret -> HTTP", blocked.status_code)


if __name__ == "__main__":
    asyncio.run(main())
