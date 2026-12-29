"""Email MCP server. SMTP settings come from this container's environment only."""
import os
from email.message import EmailMessage
from email.utils import formataddr

import aiosmtplib
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from mcp_servers.security import serve

mcp = MCPServer("email")


def _line(value: str) -> str:
    """Header values must be a single line (blocks header injection)."""
    return " ".join(value.split())


def build_message(to_email: str, to_name: str, subject: str, body_text: str,
                  body_html: str | None, reply_to: str | None,
                  from_name: str | None) -> EmailMessage:
    msg = EmailMessage()
    sender = os.environ.get("MAIL_FROM") or "meeting-agent@localhost"
    msg["From"] = formataddr((_line(from_name or "Meeting-to-Action"), sender))
    msg["To"] = formataddr((_line(to_name), _line(to_email)))
    msg["Subject"] = _line(subject)
    if reply_to:
        msg["Reply-To"] = _line(reply_to)
    msg.set_content(body_text)
    if body_html:
        msg.add_alternative(body_html, subtype="html")
    return msg


@mcp.tool()
def ping() -> str:
    """Connection check."""
    return "email ok"


@mcp.tool()
async def send(to_email: str, to_name: str, subject: str, body_text: str,
               body_html: str | None = None, reply_to: str | None = None,
               from_name: str | None = None) -> str:
    """Send one email to one person."""
    msg = build_message(to_email, to_name, subject, body_text, body_html, reply_to, from_name)
    port = int(os.environ.get("SMTP_PORT") or 1025)
    try:
        await aiosmtplib.send(
            msg, hostname=os.environ.get("SMTP_HOST") or "localhost", port=port,
            username=os.environ.get("SMTP_USER") or None,
            password=os.environ.get("SMTP_PASSWORD") or None,
            use_tls=port == 465, timeout=20)
    except aiosmtplib.SMTPConnectError as e:  # nothing was sent
        raise ToolError("Could not reach the mail server.") from e
    except (aiosmtplib.SMTPTimeoutError, aiosmtplib.SMTPServerDisconnected) as e:
        raise ToolError("EMAIL_UNKNOWN: The mail server did not confirm the message.") from e
    except aiosmtplib.SMTPException as e:
        raise ToolError("The mail server rejected the message.") from e
    except OSError as e:
        raise ToolError("Could not reach the mail server.") from e
    return "sent"


if __name__ == "__main__":
    serve(mcp, port=8002, service_name="email-mcp")
