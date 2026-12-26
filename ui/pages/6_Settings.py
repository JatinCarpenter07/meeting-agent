import streamlit as st

import api_client as api

st.set_page_config(page_title="Settings - Meeting-to-Action Agent")
api.require_login()
st.title("Settings")

try:
    items = api.request("GET", "/integrations")
except api.ApiError as e:
    st.error(str(e))
    st.stop()

for item in items:
    st.subheader(item["name"])
    key = item["key"]
    if "oauth" not in item["capabilities"]:
        st.write("Ready to use.")
    elif item["connected"]:
        st.session_state.pop(f"url_{key}", None)
        st.success("Connected")
        if st.button("Disconnect", key=f"off_{key}"):
            try:
                api.request("DELETE", f"/integrations/{key}")
                st.rerun()
            except api.ApiError as e:
                st.error(str(e))
    else:
        if st.button(f"Connect {item['name']}", key=f"on_{key}"):
            try:
                st.session_state[f"url_{key}"] = api.request(
                    "GET", f"/integrations/{key}/connect")["url"]
            except api.ApiError as e:
                st.error(str(e))
        if url := st.session_state.get(f"url_{key}"):
            st.link_button("Open and approve", url, type="primary")
            st.button("I have approved, check again", key=f"check_{key}")