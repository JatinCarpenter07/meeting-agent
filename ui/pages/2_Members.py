import streamlit as st

import api_client as api

st.set_page_config(page_title="Members - Meeting-to-Action Agent", layout="wide")
api.require_login()

st.title("Team members")
st.write("Members are the people you assign tasks to. Aliases (nicknames) help the "
         "agent match names it hears in a meeting, such as 'Pri' for Priya.")

flash = st.session_state.pop("flash", None)
if flash:
    st.success(flash)


def parse_aliases(text: str) -> list[str]:
    return [a.strip() for a in text.split(",") if a.strip()]


with st.expander("Add a member"):
    with st.form("add_member", clear_on_submit=True):
        c1, c2 = st.columns(2)
        name = c1.text_input("Name")
        email = c2.text_input("Email")
        aliases = st.text_input("Aliases (optional, comma separated)",
                                placeholder="Pri, Priya S")
        notify = st.checkbox("Allow email notifications", value=True)
        if st.form_submit_button("Add member", type="primary"):
            try:
                api.request("POST", "/members", json={
                    "name": name, "email": email.strip(),
                    "aliases": parse_aliases(aliases), "notify_enabled": notify})
                st.session_state["flash"] = f"Added {name.strip()}."
                st.rerun()
            except api.ApiError as e:
                st.error(str(e))

try:
    members = api.request("GET", "/members")
except api.ApiError as e:
    st.error(str(e))
    st.stop()

if not members:
    st.info("No members yet. Add your first team member above.")

for m in members:
    with st.expander(f"{m['name']}  ·  {m['email']}"):
        with st.form(f"edit_{m['id']}"):
            c1, c2 = st.columns(2)
            new_name = c1.text_input("Name", value=m["name"])
            new_email = c2.text_input("Email", value=m["email"])
            new_aliases = st.text_input("Aliases (comma separated)",
                                        value=", ".join(m["aliases"]))
            new_notify = st.checkbox("Allow email notifications",
                                     value=m["notify_enabled"])
            if st.form_submit_button("Save changes"):
                try:
                    api.request("PUT", f"/members/{m['id']}", json={
                        "name": new_name, "email": new_email.strip(),
                        "aliases": parse_aliases(new_aliases),
                        "notify_enabled": new_notify})
                    st.session_state["flash"] = f"Updated {new_name.strip()}."
                    st.rerun()
                except api.ApiError as e:
                    st.error(str(e))

        with st.popover("Delete member"):
            st.write(f"Delete **{m['name']}**? This cannot be undone.")
            if st.button("Yes, delete", key=f"del_{m['id']}", type="primary"):
                try:
                    api.request("DELETE", f"/members/{m['id']}")
                    st.session_state["flash"] = f"Deleted {m['name']}."
                    st.rerun()
                except api.ApiError as e:
                    st.error(str(e))