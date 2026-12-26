from pydantic import BaseModel


class IntegrationOut(BaseModel):
    key: str
    name: str
    type: str
    capabilities: list[str]
    mcp_endpoint: str
    connected: bool