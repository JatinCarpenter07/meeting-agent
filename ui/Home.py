from datetime import date

import pandas as pd
import streamlit as st

import api_client as api
import security_notice

st.set_page_config(page_title="Meeting-to-Action Agent", page_icon="✅", layout="wide")
api.render_sidebar()
st.title("Meeting-to-Action Agent")
st.write("Paste a meeting transcript and get clear action items: task, owner, deadline and "
         "priority. No account needed.")

with st.form("convert_form"):
    c1, c2 = st.columns(2)
    title = c1.text_input("Meeting title", "Weekly sync")
    meeting_date = c2.date_input("Meeting date", value=date.today())
    attendees = st.text_input("Attendees (optional, comma separated)",
                              placeholder="Rahul Sharma, Rahul Verma, Priya Nair")
    transcript = st.text_area("Transcript", height=300)
    st.caption("Transcripts are processed by an AI model. Please do not paste sensitive "
               "personal data.")
    submitted = st.form_submit_button("Convert to tasks", type="primary")

if submitted:
    if not transcript.strip():
        st.error("Please paste a transcript first.")
    else:
        payload = {"title": title, "meeting_date": meeting_date.isoformat(),
                   "transcript": transcript,
                   "attendees": [a.strip() for a in attendees.split(",") if a.strip()]}
        try:
            with st.spinner("Reading the meeting..."):
                st.session_state["guest"] = api.request(
                    "POST", "/guest/convert", json=payload, auth=False, timeout=180)
            st.session_state["meta"] = {"title": title, "date": meeting_date.isoformat()}
        except api.ApiError as e:
            st.error(str(e))

guest = st.session_state.get("guest")


def show_questions(g: dict) -> None:
    sid, questions, tasks = g["session_id"], g["questions"], g["tasks"]
    st.subheader("A few questions")
    st.write("Answer what you can and skip the rest. You can still edit everything "
             "on the next screen.")
    with st.form("guest_answers"):
        collected = []
        for n, q in enumerate(questions):
            st.markdown(f"**{q['question']}**")
            if 0 <= q["task_index"] < len(tasks):
                st.caption(f"Task: {tasks[q['task_index']]['title']}")
            choice = ""
            if q["options"]:
                choice = st.selectbox("Pick an option", [""] + q["options"],
                                      format_func=lambda o: o or "Skip",
                                      key=f"g_opt_{sid}_{n}", label_visibility="collapsed")
            typed = st.text_input("Or type your own answer" if q["options"] else "Your answer",
                                  key=f"g_txt_{sid}_{n}")
            collected.append((q, typed.strip() or choice))
            st.divider()
        go = st.form_submit_button("Continue to review", type="primary")
    if go:
        answers = [{"task_index": q["task_index"], "kind": q["kind"], "answer": a}
                   for q, a in collected if a]
        try:
            with st.spinner("Applying your answers and writing the summary..."):
                st.session_state["guest"] = api.request(
                    "POST", f"/guest/{sid}/answers", json={"answers": answers},
                    auth=False, timeout=180)
            st.rerun()
        except api.ApiError as e:
            if e.status == 404:
                st.session_state.pop("guest", None)
            st.error(str(e))


def show_review(g: dict) -> None:
    meta = st.session_state.get("meta", {"title": "Meeting", "date": ""})
    tasks = g["tasks"]
    st.subheader("Review tasks")
    security_notice.show(g)
    if g.get("summary"):
        with st.expander("Meeting summary", expanded=True):
            st.write(g["summary"])

    if not tasks:
        st.info("No action items were found in this transcript.")
    else:
        rows = []
        for t in tasks:
            owner = t["owner_member"] or t["owner_name"] or ""
            rows.append({
                "Include": not t.get("flagged", False),
                "Title": t["title"],
                "Owner": owner,
                "Owner source": "inferred" if t["owner_inferred"] else ("stated" if owner else ""),
                "Deadline": t["deadline"] or t["deadline_text"] or "",
                "Priority": t["priority"],
                "Source quote": t["source_quote"],
            })
        edited = st.data_editor(
            pd.DataFrame(rows), key=f"review_{g['session_id']}", hide_index=True,
            width="stretch", disabled=["Owner source", "Source quote"],
            column_config={
                "Include": st.column_config.CheckboxColumn("Include"),
                "Priority": st.column_config.SelectboxColumn(
                    "Priority", options=["high", "medium", "low"]),
            })

        chosen = edited[edited["Include"]]
        lines = [f"# {meta['title']} ({meta['date']})", ""]
        for _, row in chosen.iterrows():
            extra = ", ".join(x for x in [f"owner: {row['Owner']}" if row["Owner"] else "",
                                          f"due: {row['Deadline']}" if row["Deadline"] else "",
                                          f"priority: {row['Priority']}"] if x)
            lines.append(f"- [ ] **{row['Title']}** ({extra})")
        markdown = "\n".join(lines)

        st.markdown("**Copy or download**")
        st.code(markdown, language="markdown")  # the copy icon is built in
        st.download_button("Download as Markdown", markdown, file_name="tasks.md",
                           mime="text/markdown")

    if g["rejected"]:
        with st.expander(f"Rejected by guardrails ({len(g['rejected'])})"):
            for rj in g["rejected"]:
                st.write(f"**{rj['title']}**: {rj['reason']}")


if guest:
    if guest["status"] == "awaiting_clarification":
        show_questions(guest)
    else:
        show_review(guest)

st.divider()
st.subheader("More actions")
b1, b2, b3 = st.columns(3)
b1.button("Connect Todoist", disabled=True)
b2.button("Send by email", disabled=True)
b3.button("Save meeting", disabled=True)
st.caption("Sign in to connect Todoist, email your team and save meetings.")