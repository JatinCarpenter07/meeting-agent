"""The one place the API talks to an MCP server."""
import logging

import httpx2  # the HTTP library used by MCP SDK v2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.core.config import get_settings
from app.core.tracing import span

log = logging.getLogger(__name__)


class MCPCallError(RuntimeError):
    pass


async def call_mcp_tool(url: str, tool: str, arguments: dict | None = None,
                        headers: dict | None = None, timeout: float = 30):
    """Call one tool and return its result object. Per-user tokens go in headers."""
    all_headers = {"X-MCP-Secret": get_settings().mcp_shared_secret, **(headers or {})}
    with span(f"mcp:{tool}", "tool"):
        try:
            async with httpx2.AsyncClient(headers=all_headers, timeout=timeout) as http:
                async with Client(streamable_http_client(url, http_client=http)) as client:
                    result = await client.call_tool(tool, arguments or {})
        except Exception as e:  # noqa: BLE001 - server down, wrong secret, timeout
            log.warning("MCP call %s at %s failed: %r", tool, url, e)
            raise MCPCallError("The integration service is unavailable.") from e
        if result.is_error:
            raise MCPCallError(result.content[0].text if result.content else "Tool failed.")
    return result