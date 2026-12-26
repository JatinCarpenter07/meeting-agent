from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

mcp = MCPServer("todoist")


@mcp.tool()
def ping() -> str:
    """Connection check."""
    return "todoist ok"


if __name__ == "__main__":
    mcp.run(
        transport="streamable-http", host="0.0.0.0", port=8001,
        stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=["localhost:*", "127.0.0.1:*", "todoist-mcp:*"]))