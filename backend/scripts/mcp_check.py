import asyncio

from mcp import Client

from app.core.config import get_settings


async def main() -> None:
    s = get_settings()
    for url in (s.todoist_mcp_url, s.email_mcp_url):
        async with Client(url) as client:
            result = await client.call_tool("ping", {})
            print(url, "->", result.content[0].text)


if __name__ == "__main__":
    asyncio.run(main())