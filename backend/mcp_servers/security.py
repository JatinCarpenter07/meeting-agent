"""Shared-secret check for the MCP servers. Imports nothing from app/, so the
containers need no database or LLM settings."""
import logging
import os
import secrets

import uvicorn
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import PlainTextResponse

SECRET_HEADER = "x-mcp-secret"


class SharedSecretMiddleware:
    """Rejects any HTTP request that does not carry the shared secret."""

    def __init__(self, app, secret: str):
        self.app = app
        self.secret = secret.encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            sent = dict(scope["headers"]).get(SECRET_HEADER.encode(), b"")
            if not secrets.compare_digest(sent, self.secret):
                await PlainTextResponse("Unauthorized", status_code=401)(scope, receive, send)
                return
        await self.app(scope, receive, send)


def build_app(mcp: MCPServer, secret: str, service_name: str):
    if not secret:  # fail closed: never run an open server by mistake
        raise RuntimeError("MCP_SHARED_SECRET is not set.")
    app = mcp.streamable_http_app(
        host="0.0.0.0", stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=["localhost:*", "127.0.0.1:*", f"{service_name}:*"]))
    app.add_middleware(SharedSecretMiddleware, secret=secret)
    return app


def serve(mcp: MCPServer, port: int, service_name: str) -> None:
    logging.basicConfig(level=logging.INFO)
    app = build_app(mcp, os.environ.get("MCP_SHARED_SECRET", ""), service_name)
    uvicorn.run(app, host="0.0.0.0", port=port)
