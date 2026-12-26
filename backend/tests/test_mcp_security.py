import pytest
from mcp.server.mcpserver import MCPServer
from starlette.testclient import TestClient

from mcp_servers.security import build_app


def test_request_without_secret_is_rejected():
    app = build_app(MCPServer("t"), "s3cret", "t-mcp")
    client = TestClient(app)
    assert client.post("/mcp", json={}).status_code == 401
    assert client.post("/mcp", json={}, headers={"X-MCP-Secret": "wrong"}).status_code == 401


def test_server_refuses_to_start_without_secret():
    with pytest.raises(RuntimeError):
        build_app(MCPServer("t"), "", "t-mcp")
