from urllib.parse import urlencode

import streamlit as st

import api_client as api

st.set_page_config(page_title="Dashboard - Meeting-to-Action Agent", layout="wide")
api.require_login()
st.title("Dashboard")

STATUS_LABELS = {
    "saved": "Saved",
    "processing": "Processing...",
    "awaiting_clarification": "Needs your answers",
    "awaiting_review": "Needs review",
    "failed": "Failed",
}

flash = st.session_state.pop("flash", None)
if flash:
    st.success(flash)

c1, c2, c3 = st.columns([3, 1, 1])
q = c1.text_input("Search by title", key="dash_q")
sort = c2.selectbox("Sort by date", ["newest", "oldest"], key="dash_sort")
with c3:
    st.write("")  # lines the link up with the inputs
    st.page_link("pages/4_New_Meeting.py", label="New meeting")

params = {"sort": sort}
if q.strip():
    params["q"] = q.strip()
try:
    meetings = api.request("GET", "/meetings?" + urlencode(params))
    history = api.request("GET", "/history")
except api.ApiError as e:
    st.error(str(e))
    st.stop()

if not meetings:
    if q.strip():
        st.info("No meetings match your search.")
    else:
        st.info("No meetings yet. Create your first one with **New meeting**.")
    st.stop()

widths = [3, 2, 2, 1, 1, 3, 1]
header = st.columns(widths)
for col, text in zip(header, ["Title", "Date", "Status", "Tasks", "Todoist", "Emailed to", ""]):
    col.markdown(f"**{text}**")
st.divider()

for m in meetings:
    done = history.get(m["id"], {})
    row = st.columns(widths)
    row[0].write(m["title"])
    row[1].write(m["meeting_date"])
    row[2].write(STATUS_LABELS.get(m["status"], m["status"]))
    row[3].write(m["task_count"] if m["status"] == "saved" else "-")
    row[4].write(done.get("todoist") or "-")
    row[5].write(", ".join(done.get("emailed_to", [])) or "-")
    if row[6].button("Open", key=f"open_{m['id']}"):
        api.open_meeting(m["id"])
