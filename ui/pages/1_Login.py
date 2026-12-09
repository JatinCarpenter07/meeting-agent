import streamlit as st

import api_client as api

st.set_page_config(page_title="Login - Meeting-to-Action Agent")
api.render_sidebar()
st.title("Login")

if api.is_logged_in():
    st.success("You are signed in.")
    st.page_link("pages/3_Dashboard.py", label="Go to your dashboard")
    st.stop()

login_tab, register_tab = st.tabs(["Log in", "Create account"])

with login_tab:
    with st.form("login_form"):
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        if st.form_submit_button("Log in", type="primary"):
            try:
                api.login(email.strip(), password)
                st.switch_page("pages/3_Dashboard.py")
            except api.ApiError as e:
                st.error(str(e))

with register_tab:
    with st.form("register_form"):
        name = st.text_input("Name")
        reg_email = st.text_input("Email", key="reg_email")
        reg_password = st.text_input("Password (at least 8 characters)",
                                     type="password", key="reg_password")
        if st.form_submit_button("Create account", type="primary"):
            try:
                api.register(name.strip(), reg_email.strip(), reg_password)
                api.login(reg_email.strip(), reg_password)
                st.switch_page("pages/3_Dashboard.py")
            except api.ApiError as e:
                st.error(str(e))