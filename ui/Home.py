import os
from datetime import date

import httpx
import pandas as pd
import streamlit as st
import api_client as api

API_URL = os.getenv("API_URL", "http://localhost:8000")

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
                r = httpx.post(f"{API_URL}/guest/convert", json=payload, timeout=180)
            r.raise_for_status()
            st.session_state["result"] = r.json()
            st.session_state["meta"] = {"title": title, "date": meeting_date.isoformat()}
        except httpx.HTTPStatusError as e:
            try:
                detail = e.response.json().get("detail", e.response.text)
            except ValueError:
                detail = e.response.text
            st.error(detail)
        except httpx.HTTPError as e:
            st.error(f"Could not reach the API at {API_URL}: {e}")

result = st.session_state.get("result")
if result:
    meta = st.session_state["meta"]
    tasks = result["tasks"]
    st.subheader("Review tasks")

    if not tasks:
        st.info("No action items were found in this transcript.")
    else:
        rows = []
        for t in tasks:
            owner = t["owner_member"] or t["owner_name"] or ""
            rows.append({
                "Include": True,
                "Title": t["title"],
                "Owner": owner,
                "Owner source": "inferred" if t["owner_inferred"] else ("stated" if owner else ""),
                "Deadline": t["deadline"] or t["deadline_text"] or "",
                "Priority": t["priority"],
                "Source quote": t["source_quote"],
            })
        edited = st.data_editor(
            pd.DataFrame(rows), key="review_table", hide_index=True, width="stretch",
            disabled=["Owner source", "Source quote"],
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

    if result["questions"]:
        st.warning("The agent would ask these questions (answering them arrives on Day 2):")
        for q in result["questions"]:
            st.write(f"- {q['question']}")

    if result["rejected"]:
        with st.expander(f"Rejected by guardrails ({len(result['rejected'])})"):
            for rj in result["rejected"]:
                st.write(f"**{rj['title']}**: {rj['reason']}")

st.divider()
st.subheader("More actions")
b1, b2, b3 = st.columns(3)
b1.button("Connect Todoist", disabled=True)
b2.button("Send by email", disabled=True)
b3.button("Save meeting", disabled=True)
st.caption("Sign in to connect Todoist, email your team and save meetings. "
           "Accounts arrive on Day 2.")