from mcp.server.mcpserver import MCPServer

from mcp_servers.security import serve

mcp = MCPServer("email")


@mcp.tool()
def ping() -> str:
    """Connection check."""
    return "email ok"


if __name__ == "__main__":
    serve(mcp, port=8002, service_name="email-mcp")
