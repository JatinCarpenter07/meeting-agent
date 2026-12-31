"""Shows what the prompt-injection check found, on any review screen."""
import streamlit as st


def show(result: dict) -> None:
    if result.get("scan_notice"):
        st.info(result["scan_notice"])
    lines = result.get("flagged_lines") or []
    if lines:
        st.warning("Some lines look like instructions to the AI. Tasks quoting them are "
                   "unticked. Check them before you include them.")
        for line in lines:
            st.text(line)  # plain text: transcript content is never rendered as Markdown
