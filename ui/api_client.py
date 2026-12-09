import os

import httpx
import streamlit as st

API_URL = os.getenv("API_URL", "http://localhost:8000")


class ApiError(Exception):
    """An error from the API, with a message that is safe to show to the user."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def is_logged_in() -> bool:
    return bool(st.session_state.get("token"))


def logout() -> None:
    for key in ("token", "user"):
        st.session_state.pop(key, None)


def _error_text(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail", response.text)
    except ValueError:
        return response.text
    if isinstance(detail, list):  # FastAPI validation errors (422)
        return "; ".join(str(d.get("msg", "Invalid input")) for d in detail)
    return str(detail)


def request(method: str, path: str, json: dict | None = None,
            auth: bool = True, timeout: float = 30):
    """Call the API. Returns parsed JSON, or None for 204. Raises ApiError."""
    headers = {}
    if auth:
        token = st.session_state.get("token")
        if not token:
            raise ApiError("Please log in first.", 401)
        headers["Authorization"] = f"Bearer {token}"
    try:
        r = httpx.request(method, f"{API_URL}{path}", json=json,
                          headers=headers, timeout=timeout)
    except httpx.HTTPError as e:
        raise ApiError(f"Could not reach the API at {API_URL}: {e}") from e
    if r.status_code == 401 and auth:
        logout()
        raise ApiError("Your session expired. Please log in again.", 401)
    if r.status_code >= 400:
        raise ApiError(_error_text(r), r.status_code)
    return None if r.status_code == 204 else r.json()


def login(email: str, password: str) -> None:
    data = request("POST", "/auth/login",
                   json={"email": email, "password": password}, auth=False)
    st.session_state["token"] = data["access_token"]
    st.session_state["user"] = request("GET", "/auth/me")


def register(name: str, email: str, password: str) -> None:
    request("POST", "/auth/register",
            json={"name": name, "email": email, "password": password}, auth=False)


def render_sidebar() -> None:
    with st.sidebar:
        if is_logged_in():
            user = st.session_state.get("user") or {}
            st.write(f"Signed in as **{user.get('name', 'user')}**")
            st.caption(user.get("email", ""))
            if st.button("Log out"):
                logout()
                st.rerun()
        else:
            st.caption("Not signed in (guest mode)")


def require_login() -> None:
    """Call at the top of any page that needs an account."""
    render_sidebar()
    if not is_logged_in():
        st.warning("Please log in to use this page.")
        st.page_link("pages/1_Login.py", label="Go to Login")
        st.stop()


def open_meeting(meeting_id: str) -> None:
    """Remember which meeting to show, then jump to the Meeting page."""
    st.session_state["meeting_id"] = str(meeting_id)
    st.switch_page("pages/5_Meeting.py")