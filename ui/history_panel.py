"""What was already sent out for a meeting."""
import pandas as pd
import streamlit as st

import api_client as api


def render(meeting: dict) -> None:
    try:
        data = api.request("GET", f"/history/{meeting['id']}")
    except api.ApiError as e:
        st.error(str(e))
        return
    with st.expander("Export and email history"):
        if not data["exports"] and not data["emails"]:
            st.write("Nothing has been exported or emailed yet.")
        if data["exports"]:
            st.write("**Todoist**")
            st.dataframe(pd.DataFrame(data["exports"]), hide_index=True, width="stretch",
                         column_config={"url": st.column_config.LinkColumn(
                             "url", display_text="Open")})
        if data["emails"]:
            st.write("**Email**")
            st.dataframe(pd.DataFrame(data["emails"]), hide_index=True, width="stretch")
