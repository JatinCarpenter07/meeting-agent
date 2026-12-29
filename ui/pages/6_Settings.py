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


def default_project(key: str) -> None:
    try:
        data = api.request("GET", f"/integrations/{key}/containers")
        projects = {p["id"]: p["name"] for p in data["containers"]}
        if not projects:
            st.info("No projects were found.")
            return
        ids, current = list(projects), data["default_container_id"]
        chosen = st.selectbox("Default project", ids, format_func=projects.get,
                              index=ids.index(current) if current in ids else None,
                              placeholder="Choose a project", key=f"default_{key}")
        if st.button("Save default project", key=f"save_{key}", disabled=chosen is None):
            api.request("PUT", f"/integrations/{key}/settings",
                        json={"default_container_id": chosen})
            st.success("Default project saved.")
    except api.ApiError as e:
        st.error(str(e))


for item in items:
    st.subheader(item["name"])
    key = item["key"]
    if "oauth" not in item["capabilities"]:
        st.write("Ready to use.")
    elif item["connected"]:
        st.session_state.pop(f"url_{key}", None)
        st.success("Connected")
        if "containers" in item["capabilities"]:
            default_project(key)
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
