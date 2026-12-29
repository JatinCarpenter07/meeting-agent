import re

from app.core.config import get_settings
from app.providers.base import Message, Recipient, SendResult
from app.providers.mcp_client import MCPCallError, call_mcp_tool


class EmailProvider:
    key = "email"
    display_name = "Email"

    @property
    def mcp_endpoint(self) -> str:
        return get_settings().email_mcp_url

    async def send(self, recipient: Recipient, message: Message) -> SendResult:
        args = {"to_email": recipient.email, "to_name": recipient.name,
                "subject": message.subject, "body_text": message.body_text,
                "body_html": message.body_html, "reply_to": message.reply_to,
                "from_name": message.from_name}
        try:
            await call_mcp_tool(self.mcp_endpoint, "send", args)
        except MCPCallError as e:
            text = re.sub(r"^Error executing tool \w+: ", "", str(e))
            # a cause means the call itself broke, so the outcome is not known
            unknown = e.__cause__ is not None or "EMAIL_UNKNOWN" in text
            return SendResult(ok=False, error=text.replace("EMAIL_UNKNOWN: ", ""),
                              unknown=unknown)
        return SendResult(ok=True)
