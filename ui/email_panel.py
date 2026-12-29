"""'Send by email' panel: choose members, map tasks, preview, then send."""
import streamlit as st
import pandas as pd

import api_client as api

SKIP = "Skip"
SEND_TO = "Send to"


def _labels(members: list[dict]) -> dict[str, str]:
    """id -> label. The email is added only when two members share a name."""
    names = [m["name"] for m in members]
    return {m["id"]: (f"{m['name']} ({m['email']})" if names.count(m["name"]) > 1
                      else m["name"]) for m in members}


def _add_member(mid: str) -> None:
    with st.expander("Add a new member"):
        with st.form(f"em_add_{mid}", clear_on_submit=True):
            c1, c2 = st.columns(2)
            name = c1.text_input("Name", key=f"em_name_{mid}")
            email = c2.text_input("Email", key=f"em_mail_{mid}")
            if st.form_submit_button("Add and select"):
                created = api.request("POST", "/members", json={
                    "name": name, "email": email.strip(), "aliases": [],
                    "notify_enabled": True})
                st.session_state[f"em_new_{mid}"] = created["id"]
                st.rerun()


def _task_table(mid: str, tasks: list[dict], selected: list[str], labels: dict) -> dict:
    """Returns {member_id: [task_id]}. The user's own picks survive member changes."""
    state = st.session_state
    latest = state.setdefault(f"em_latest_{mid}", {})  # task id -> member id or ""
    if state.get(f"em_sig_{mid}") != selected:
        state[f"em_sig_{mid}"] = list(selected)
        state[f"em_base_{mid}"] = dict(latest)
        state[f"em_ver_{mid}"] = state.get(f"em_ver_{mid}", 0) + 1
    base = state[f"em_base_{mid}"]

    defaults = []
    for t in tasks:
        who = base.get(t["id"], t["owner_member_id"])
        defaults.append(who if who in selected else None)
    rows = [{"Title": t["title"],
             "Owner": labels.get(t["owner_member_id"]) or t["owner_name_raw"] or "",
             "Deadline": t["deadline"] or "", "Priority": t["priority"],
             SEND_TO: labels[who] if who else SKIP} for t, who in zip(tasks, defaults)]
    id_by_label = {labels[i]: i for i in selected}
    edited = st.data_editor(
        pd.DataFrame(rows), hide_index=True, width="stretch",
        key=f"em_table_{mid}_{state[f'em_ver_{mid}']}",
        disabled=[c for c in rows[0] if c != SEND_TO],
        column_config={SEND_TO: st.column_config.SelectboxColumn(
            SEND_TO, options=[SKIP, *id_by_label], required=True)})

    mapping: dict[str, list[str]] = {}
    for n, (t, default) in enumerate(zip(tasks, defaults)):
        who = id_by_label.get(edited.iloc[n][SEND_TO])
        if who != default or t["id"] in latest:
            latest[t["id"]] = who or ""
        if who:
            mapping.setdefault(who, []).append(t["id"])
    return mapping


def _show_results(results: list[dict]) -> None:
    for r in results:
        text = f"**{r['name']}**: {r['status']}" + (f". {r['message']}" if r["message"] else "")
        {"sent": st.success, "skipped": st.info}.get(r["status"], st.error)(text)


def _panel(meeting: dict) -> None:
    mid, state = meeting["id"], st.session_state
    tasks = [t for t in meeting["tasks"] if t["status"] == "approved"]
    members = api.request("GET", "/members")
    labels = _labels(members)

    key = f"em_members_{mid}"
    if key not in state:  # attendees and task owners are pre-selected
        wanted = [a["id"] for a in meeting["attendees"]]
        wanted += [t["owner_member_id"] for t in tasks]
        state[key] = [i for i in dict.fromkeys(wanted) if i in labels]
    state[key] = [i for i in state[key] if i in labels]
    new_id = state.pop(f"em_new_{mid}", None)  # must happen before the widget is created
    if new_id in labels:
        state[key] = [*state[key], new_id]

    selected = st.multiselect("Who should receive an email?", list(labels),
                              format_func=labels.get, key=key)
    _add_member(mid)
    st.caption("Choose who gets each task. A task set to Skip is not emailed.")
    mapping = _task_table(mid, tasks, selected, labels)

    without = [labels[i] for i in selected if i not in mapping]
    if without:
        st.info("No tasks, so no email for: " + ", ".join(without))
    summary = st.checkbox("Include the meeting summary", key=f"em_summary_{mid}")
    if not mapping:
        st.warning("Assign at least one task to a member.")
        return

    body = {"recipients": [{"member_id": m, "task_ids": ids} for m, ids in mapping.items()],
            "include_summary": summary}
    if st.button("Preview emails", key=f"em_preview_{mid}"):
        state[f"em_shown_{mid}"] = {
            "body": body,
            "messages": api.request("POST", f"/meetings/{mid}/notify/preview",
                                    json=body)["messages"]}
        state.pop(f"em_results_{mid}", None)

    shown = state.get(f"em_shown_{mid}")
    if shown and shown["body"] == body:  # any change needs a new preview
        for m in shown["messages"]:
            note = ("  (notifications off)" if not m["notify_enabled"]
                    else "  (already emailed)" if m["already_sent"] else "")
            with st.expander(f"{m['name']} <{m['email']}>{note}"):
                st.write(f"**Subject:** {m['subject']}")
                st.text(m["body_text"])
        resend = st.checkbox("Send again to people already emailed", key=f"em_resend_{mid}")
        if st.button("Send emails", type="primary", key=f"em_send_{mid}"):
            with st.spinner("Sending..."):
                response = api.request("POST", f"/meetings/{mid}/notify",
                                       json={**body, "resend": resend}, timeout=600)
            state[f"em_results_{mid}"] = response["results"]
            state.pop(f"em_shown_{mid}")
            st.rerun()  # refreshes the history
    elif shown:
        st.caption("You changed something. Preview again before sending.")

    if results := state.get(f"em_results_{mid}"):
        _show_results(results)


def render(meeting: dict) -> None:
    mid, state = meeting["id"], st.session_state
    has_tasks = any(t["status"] == "approved" for t in meeting["tasks"])
    step = f"em_step_{mid}"
    if st.button("Send by email", disabled=not has_tasks, key=f"em_open_{mid}"):
        state[step] = "ask"
    if state.get(step) == "ask":
        st.write("Do you want to inform your colleagues?")
        c1, c2 = st.columns(2)
        if c1.button("Yes, continue", key=f"em_yes_{mid}"):
            state[step] = "compose"
            st.rerun()
        if c2.button("No", key=f"em_no_{mid}"):
            state.pop(step)
            st.rerun()
    elif state.get(step) == "compose":
        try:
            _panel(meeting)
        except api.ApiError as e:
            st.error(str(e))
