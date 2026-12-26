from app.core.config import get_settings
from app.providers.base import Message, Recipient, SendResult


class EmailProvider:
    key = "email"
    display_name = "Email"

    @property
    def mcp_endpoint(self) -> str:
        return get_settings().email_mcp_url

    async def send(self, recipient: Recipient, message: Message) -> SendResult:
        raise NotImplementedError("Day 3 step 4")