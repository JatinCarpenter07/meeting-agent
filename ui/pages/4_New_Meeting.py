from datetime import date

import streamlit as st

import api_client as api

st.set_page_config(page_title="New meeting - Meeting-to-Action Agent", layout="wide")
api.require_login()
st.title("New meeting")

try:
    members = api.request("GET", "/members")
    meetings = api.request("GET", "/meetings")
except api.ApiError as e:
    st.error(str(e))
    st.stop()

member_names = {m["id"]: f"{m['name']} ({m['email']})" for m in members}
saved = {m["id"]: m for m in meetings if m["status"] == "saved"}

# Keep only ids that still exist, and select a member that was just added inline.
# This must happen BEFORE the multiselect widgets are created.
st.session_state["attendee_ids"] = [
    i for i in st.session_state.get("attendee_ids", []) if i in member_names]
new_id = st.session_state.pop("_new_attendee", None)
if new_id in member_names:
    st.session_state["attendee_ids"].append(new_id)
st.session_state["reference_ids"] = [
    i for i in st.session_state.get("reference_ids", []) if i in saved]

tab_text, tab_audio = st.tabs(["Text transcript", "Audio (coming soon)"])

with tab_audio:
    st.info("Audio upload with speech-to-text is planned for a later version.")

with tab_text:
    c1, c2 = st.columns(2)
    title = c1.text_input("Meeting title", "Weekly sync", key="nm_title")
    meeting_date = c2.date_input("Meeting date", value=date.today(), key="nm_date",
                                 help="Relative dates such as 'Friday' are resolved "
                                      "against this date.")

    st.multiselect("Attendees", options=list(member_names),
                   format_func=member_names.get, key="attendee_ids",
                   help="Attendees help the agent match spoken names to real people.")

    with st.expander("Add a new member"):
        with st.form("inline_member", clear_on_submit=True):
            a1, a2 = st.columns(2)
            new_name = a1.text_input("Name")
            new_email = a2.text_input("Email")
            new_aliases = st.text_input("Aliases (optional, comma separated)",
                                        placeholder="Pri, Priya S")
            if st.form_submit_button("Add and select"):
                try:
                    created = api.request("POST", "/members", json={
                        "name": new_name, "email": new_email.strip(),
                        "aliases": [a.strip() for a in new_aliases.split(",") if a.strip()],
                        "notify_enabled": True})
                    st.session_state["_new_attendee"] = created["id"]
                    st.rerun()
                except api.ApiError as e:
                    st.error(str(e))

    st.multiselect(
        "Reference meetings (optional, up to 3)", options=list(saved),
        format_func=lambda i: f"{saved[i]['title']} ({saved[i]['meeting_date']})",
        max_selections=3, key="reference_ids",
        help="The agent reads each one's summary and approved tasks, not the full transcript.")
    if not saved:
        st.caption("You have no saved meetings yet, so there is nothing to reference.")

    transcript = st.text_area("Transcript", height=300, key="nm_transcript")
    st.caption("Transcripts are processed by an AI model. Please do not paste sensitive "
               "personal data.")

    if st.button("Process meeting", type="primary"):
        if not transcript.strip():
            st.error("Please paste a transcript first.")
        else:
            try:
                created = api.request("POST", "/meetings", json={
                    "title": title.strip() or "Untitled meeting",
                    "meeting_date": meeting_date.isoformat(),
                    "transcript": transcript,
                    "attendee_ids": st.session_state["attendee_ids"],
                    "reference_ids": st.session_state["reference_ids"]})
            except api.ApiError as e:
                st.error(str(e))
            else:
                api.open_meeting(created["id"])