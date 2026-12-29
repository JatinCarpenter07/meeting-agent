import asyncio

from app.services.email_content import build_email
from mcp_servers.email_server import server


def test_headers_cannot_be_injected():
    msg = server.build_message("a@example.com", "A", "Hi\r\nBcc: x@evil.com", "body",
                               None, None, "Org")
    assert msg["Bcc"] is None and "\n" not in str(msg["Subject"])


def test_send_passes_the_message_to_smtp(monkeypatch):
    seen = {}

    async def fake(msg, **kwargs):
        seen.update(to=msg["To"], reply=msg["Reply-To"], **kwargs)

    monkeypatch.setattr(server.aiosmtplib, "send", fake)
    monkeypatch.setenv("SMTP_HOST", "mailhog")
    monkeypatch.setenv("SMTP_PORT", "1025")
    assert asyncio.run(server.send("a@example.com", "A", "S", "B",
                                   reply_to="o@example.com")) == "sent"
    assert (seen["hostname"], seen["port"], seen["reply"]) == ("mailhog", 1025, "o@example.com")


def test_html_is_escaped():
    from datetime import date
    from types import SimpleNamespace
    meeting = SimpleNamespace(title="<b>x</b>", meeting_date=date(2026, 12, 1), summary=None)
    tasks = [SimpleNamespace(title="<script>", deadline=None, priority="low")]
    html = build_email("A", meeting, tasks, "O", "o@example.com", False).body_html
    assert "<script>" not in html and "&lt;script&gt;" in html
