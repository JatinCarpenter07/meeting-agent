from pydantic import BaseModel, Field

from app.providers.base import Assignee, Container


class IntegrationOut(BaseModel):
    key: str
    name: str
    type: str
    capabilities: list[str]
    mcp_endpoint: str
    connected: bool


class ContainersOut(BaseModel):
    containers: list[Container]
    default_container_id: str | None = None


class AssigneesOut(BaseModel):
    assignees: list[Assignee]


class IntegrationSettingsIn(BaseModel):
    default_container_id: str = Field(min_length=1, max_length=100)
