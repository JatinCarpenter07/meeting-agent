"""Builds one member's email. Plain code: no LLM."""
from html import escape

from app.providers.base import Message


def build_email(member_name: str, meeting, tasks: list, organizer_name: str,
                organizer_email: str, include_summary: bool) -> Message:
    title = " ".join(meeting.title.split())
    when = meeting.meeting_date.isoformat()
    intro = f"Here are your action items from '{title}' on {when}."
    footer = (f"You received this because {organizer_name} listed you as a team member. "
              "Reply to this email to reach them.")
    rows = [(t.title, t.deadline.isoformat() if t.deadline else "No deadline", t.priority)
            for t in tasks]
    summary = (meeting.summary or "").strip() if include_summary else ""

    text = [f"Hi {member_name},", "", intro, ""]
    text += [f"- {name} (due: {due}, priority: {priority})" for name, due, priority in rows]
    if summary:
        text += ["", "Meeting summary:", summary]
    text += ["", footer]

    html = [f"<p>Hi {escape(member_name)},</p>", f"<p>{escape(intro)}</p>",
            "<table border='1' cellpadding='6' cellspacing='0'>",
            "<tr><th>Task</th><th>Deadline</th><th>Priority</th></tr>"]
    html += [f"<tr><td>{escape(n)}</td><td>{escape(d)}</td><td>{escape(p)}</td></tr>"
             for n, d, p in rows]
    html.append("</table>")
    if summary:
        html.append("<p><b>Meeting summary</b><br>"
                    + escape(summary).replace("\n", "<br>") + "</p>")
    html.append(f"<p><small>{escape(footer)}</small></p>")

    return Message(subject=f"Your tasks from {title} ({when})",
                   body_text="\n".join(text), body_html="".join(html),
                   reply_to=organizer_email,
                   from_name=f"{organizer_name} via Meeting-to-Action")
