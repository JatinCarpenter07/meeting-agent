import time

import pandas as pd
import streamlit as st

import api_client as api
import export_panel
import email_panel
import history_panel
import security_notice

st.set_page_config(page_title="Meeting - Meeting-to-Action Agent", layout="wide")
api.require_login()

meeting_id = st.session_state.get("meeting_id")
if not meeting_id:
    st.info("Open a meeting from the dashboard, or create a new one.")
    st.page_link("pages/4_New_Meeting.py", label="New meeting")
    st.stop()

flash = st.session_state.pop("flash", None)
if flash:
    st.success(flash)

st.page_link("pages/3_Dashboard.py", label="Back to dashboard")

try:
    meeting = api.request("GET", f"/meetings/{meeting_id}")
except api.ApiError as e:
    if e.status == 404:
        st.session_state.pop("meeting_id", None)
        st.error("This meeting no longer exists.")
    else:
        st.error(str(e))
    st.stop()

st.title(meeting["title"])
st.caption(f"Meeting date: {meeting['meeting_date']}")
status = meeting["status"]


def member_labels(members: list[dict]) -> dict[str, str]:
    """id -> label. The email is added only when two members share a name."""
    counts: dict[str, int] = {}
    for m in members:
        counts[m["name"]] = counts.get(m["name"], 0) + 1
    return {m["id"]: (f"{m['name']} ({m['email']})" if counts[m["name"]] > 1 else m["name"])
            for m in members}


def show_processing() -> None:
    st.info("The agent is reading the meeting. This can take a minute or two.")
    changed = False
    with st.spinner("Processing..."):
        end = time.time() + 300
        while time.time() < end:
            time.sleep(2)
            if api.request("GET", f"/meetings/{meeting_id}/status")["status"] != "processing":
                changed = True
                break
    if changed:
        st.rerun()
    st.warning("Still processing. If the server was restarted while this meeting was "
               "running, delete it and try again.")
    st.button("Refresh")


def show_failed() -> None:
    st.error("This meeting could not be processed. The language model may have been "
             "unavailable. Please delete it and try again.")
    if st.button("Delete this meeting"):
        try:
            api.request("DELETE", f"/meetings/{meeting_id}")
            st.session_state.pop("meeting_id", None)
            st.switch_page("pages/4_New_Meeting.py")
        except api.ApiError as e:
            st.error(str(e))


def show_questions() -> None:
    s = api.request("GET", f"/meetings/{meeting_id}/status")
    questions, tasks = s["questions"], s["tasks"]
    st.subheader("A few questions")
    st.write("Answer what you can and skip the rest. You can still edit everything "
             "on the next screen.")
    with st.form("answers_form"):
        collected = []
        for n, q in enumerate(questions):
            st.markdown(f"**{q['question']}**")
            if 0 <= q["task_index"] < len(tasks):
                st.caption(f"Task: {tasks[q['task_index']]['title']}")
            choice = ""
            if q["options"]:
                choice = st.selectbox("Pick an option", [""] + q["options"],
                                      format_func=lambda o: o or "Skip",
                                      key=f"opt_{meeting_id}_{n}",
                                      label_visibility="collapsed")
            typed = st.text_input("Or type your own answer" if q["options"] else "Your answer",
                                  key=f"txt_{meeting_id}_{n}")
            collected.append((q, typed.strip() or choice))
            st.divider()
        submitted = st.form_submit_button("Continue to review", type="primary")
    if submitted:
        answers = [{"task_index": q["task_index"], "kind": q["kind"], "answer": a}
                   for q, a in collected if a]
        try:
            with st.spinner("Applying your answers and writing the summary..."):
                api.request("POST", f"/meetings/{meeting_id}/answers",
                            json={"answers": answers}, timeout=180)
            st.rerun()
        except api.ApiError as e:
            st.error(str(e))


def show_review() -> None:
    s = api.request("GET", f"/meetings/{meeting_id}/status")
    members = api.request("GET", "/members")
    labels = member_labels(members)
    by_label = {labels[m["id"]]: m for m in members}
    tasks = s["tasks"]

    st.subheader("Review tasks")
    security_notice.show(s)
    if s["summary"]:
        with st.expander("Meeting summary", expanded=True):
            st.write(s["summary"])

    def original_label(t: dict) -> str:
        if t.get("owner_member_id") in labels:
            return labels[t["owner_member_id"]]
        return t.get("owner_member") or t.get("owner_name") or ""

    edited = None
    if not tasks:
        st.info("No action items were found in this transcript.")
    else:
        extras = sorted({original_label(t) for t in tasks} - set(by_label) - {""})
        rows = [{
            "Include": not t.get("flagged", False),
            "Title": t["title"],
            "Owner": original_label(t),
            "Owner source": ("inferred" if t["owner_inferred"]
                             else ("stated" if original_label(t) else "")),
            "Deadline": pd.to_datetime(t["deadline"]) if t["deadline"] else pd.NaT,
            "Said": t["deadline_text"] or "",
            "Priority": t["priority"],
            "Description": t["description"] or "",
            "Source quote": t["source_quote"],
        } for t in tasks]
        df = pd.DataFrame(rows)
        df["Deadline"] = pd.to_datetime(df["Deadline"])
        edited = st.data_editor(
            df, key=f"review_{meeting_id}", hide_index=True, width="stretch",
            disabled=["Owner source", "Said", "Source quote"],
            column_config={
                "Include": st.column_config.CheckboxColumn("Include"),
                "Owner": st.column_config.SelectboxColumn(
                    "Owner", options=[""] + list(by_label) + extras),
                "Deadline": st.column_config.DateColumn("Deadline"),
                "Said": st.column_config.TextColumn("Deadline (as said)"),
                "Priority": st.column_config.SelectboxColumn(
                    "Priority", options=["high", "medium", "low"]),
            })
        st.caption("Unticked tasks are stored as rejected. Nothing is exported or "
                   "emailed until you choose to do that later.")

    if s["rejected"]:
        with st.expander(f"Rejected by guardrails ({len(s['rejected'])})"):
            for rj in s["rejected"]:
                st.write(f"**{rj['title']}**: {rj['reason']}")

    if st.button("Approve and save meeting", type="primary"):
        payload = []
        if edited is not None:
            for i, row in edited.iterrows():
                original = tasks[int(i)]
                t = dict(original)
                include = bool(row["Include"])
                title = str(row["Title"] or "").strip()
                if include and not title:
                    st.error(f"Row {int(i) + 1} has an empty title.")
                    return
                t["title"] = title or original["title"]
                t["priority"] = row["Priority"]
                t["description"] = str(row["Description"] or "").strip() or None
                if pd.isna(row["Deadline"]):
                    t["deadline"] = None
                else:
                    t["deadline"] = row["Deadline"].date().isoformat()
                    t["deadline_status"] = "resolved"
                label = row["Owner"] or ""
                if label != original_label(original):  # the user changed the owner
                    m = by_label.get(label)
                    if m:
                        t.update(owner_member_id=m["id"], owner_member=m["name"],
                                 owner_name=m["name"], owner_status="resolved")
                    elif label:
                        t.update(owner_member_id=None, owner_member=None,
                                 owner_name=label, owner_status="unknown")
                    else:
                        t.update(owner_member_id=None, owner_member=None,
                                 owner_name=None, owner_status="unassigned")
                    t["owner_inferred"] = False
                    t["owner_candidates"] = []
                t["approved"] = include
                payload.append(t)
        try:
            api.request("POST", f"/meetings/{meeting_id}/approve", json={"tasks": payload})
            st.session_state["flash"] = "Meeting saved."
            st.rerun()
        except api.ApiError as e:
            st.error(str(e))


def show_saved(m: dict) -> None:
    members = api.request("GET", "/members")
    names = {x["id"]: x["name"] for x in members}

    if m["summary"]:
        with st.expander("Summary", expanded=True):
            st.write(m["summary"])

    approved = [t for t in m["tasks"] if t["status"] == "approved"]
    st.subheader(f"Tasks ({len(approved)})")
    if approved:
        st.dataframe(pd.DataFrame([{
            "Title": t["title"],
            "Owner": names.get(t["owner_member_id"]) or t["owner_name_raw"] or "",
            "Deadline": t["deadline"] or "",
            "Priority": t["priority"],
        } for t in approved]), hide_index=True, width="stretch")
    else:
        st.info("No approved tasks.")

    rejected = [t for t in m["tasks"] if t["status"] == "rejected"]
    if rejected:
        with st.expander(f"Rejected tasks ({len(rejected)})"):
            for t in rejected:
                st.write(f"- {t['title']}")

    if m["attendees"]:
        st.write("**Attendees:** " + ", ".join(a["name"] for a in m["attendees"]))
    if m["references"]:
        st.write("**References:** " + ", ".join(
            f"{r['title']} ({r['meeting_date']})" for r in m["references"]))
    if m["clarifications"]:
        with st.expander("Questions you answered"):
            for c in m["clarifications"]:
                st.write(f"**{c['question']}**  \n{c['answer'] or '(skipped)'}")
    with st.expander("Transcript"):
        st.text(m["transcript_text"])

    st.divider()
    st.subheader("Output actions")
    export_panel.render(m)
    email_panel.render(m)
    history_panel.render(m)
    st.divider()
    a1, a2 = st.columns(2)
    if a1.button("Use as reference in a new meeting"):
        st.session_state["reference_ids"] = [m["id"]]
        st.switch_page("pages/4_New_Meeting.py")
    with a2.popover("Delete meeting"):
        st.write("Delete this meeting, its tasks and its saved state? This cannot be undone.")
        if st.button("Yes, delete this meeting", key="delete_meeting", type="primary"):
            try:
                api.request("DELETE", f"/meetings/{m['id']}")
                st.session_state.pop("meeting_id", None)
                st.session_state["flash"] = "Meeting deleted."
                st.switch_page("pages/3_Dashboard.py")
            except api.ApiError as e:
                st.error(str(e))

if status == "processing":
    show_processing()
elif status == "failed":
    show_failed()
elif status == "awaiting_clarification":
    show_questions()
elif status == "awaiting_review":
    show_review()
else:
    show_saved(meeting)