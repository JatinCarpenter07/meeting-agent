"""'Create in Todoist' panel on a saved meeting. Owners are matched automatically;
the user can change any assignee before creating."""
from urllib.parse import urlencode

import pandas as pd
import streamlit as st

import api_client as api

STATUS_LABELS = {None: "Not exported", "created": "Already created", "failed": "Failed",
                 "pending": "Unfinished", "unknown": "Not confirmed"}
EXPORTED = ("created", "pending", "unknown")  # need a confirmation to create again
UNASSIGNED = "Unassigned"
ASSIGNEE = "Assignee in Todoist"


def assignee_labels(assignees: list[dict]) -> dict[str, str]:
    """id -> label. The email is added only when two collaborators share a name."""
    names = [a["name"] for a in assignees]
    return {a["id"]: (f"{a['name']} ({a['email']})" if names.count(a["name"]) > 1
                      else a["name"]) for a in assignees}


def _connect() -> None:
    st.info("Connect Todoist to create tasks.")
    if st.button("Connect Todoist", key="td_connect"):
        st.session_state["td_url"] = api.request("GET", "/integrations/todoist/connect")["url"]
    if url := st.session_state.get("td_url"):
        st.link_button("Open and approve", url, type="primary")
        st.button("I have approved, check again", key="td_check")


def _show_results(results: list[dict]) -> None:
    created = sum(r["status"] == "created" for r in results)
    if created:
        st.success(f"Created {created} task(s) in Todoist.")
    for r in results:
        if r["warning"]:
            st.warning(f"**{r['title']}**: {r['warning']}")
        if r["status"] == "skipped":
            st.info(f"**{r['title']}**: {r['message']}")
        elif r["status"] in ("failed", "unknown", "not_attempted"):
            st.error(f"**{r['title']}**: {r['message']}")


def _panel(mid: str) -> None:
    items = api.request("GET", "/integrations")
    if not next(i for i in items if i["key"] == "todoist")["connected"]:
        _connect()
        return
    st.session_state.pop("td_url", None)

    data = api.request("GET", "/integrations/todoist/containers")
    projects = {p["id"]: p["name"] for p in data["containers"]}
    if not projects:
        st.info("No Todoist projects were found.")
        return
    ids, default = list(projects), data["default_container_id"]
    project = st.selectbox("Todoist project", ids, format_func=projects.get,
                           index=ids.index(default) if default in ids else 0,
                           key=f"td_project_{mid}")
    remember = st.checkbox("Remember as my default project", value=default is None,
                           key=f"td_remember_{mid}")

    preview = api.request("GET", f"/meetings/{mid}/exports/todoist/preview?"
                          + urlencode({"container_id": project}))
    people = assignee_labels(preview["assignees"])
    id_by_label = {label: i for i, label in people.items()}
    tasks = preview["tasks"]
    # what the user picked at the last export in this session (not stored in the database)
    picked = st.session_state.get(f"td_picked_{mid}_{project}", {})
    rows = [{
        "Include": t["export_status"] not in EXPORTED,
        "Title": t["title"],
        "Owner": t["owner"] or "",
        ASSIGNEE: people.get(picked.get(t["task_id"], t["suggested_assignee_id"]), UNASSIGNED),
        "Deadline": t["deadline"] or "",
        "Priority": t["priority"],
        "Status": STATUS_LABELS.get(t["export_status"], t["export_status"]),
        "Link": t["external_url"],
    } for t in tasks]
    version = st.session_state.get(f"td_version_{mid}", 0)
    edited = st.data_editor(
        pd.DataFrame(rows), hide_index=True, width="stretch",
        key=f"td_table_{mid}_{project}_{version}",
        disabled=[c for c in rows[0] if c not in ("Include", ASSIGNEE)],
        column_config={
            ASSIGNEE: st.column_config.SelectboxColumn(
                ASSIGNEE, options=[UNASSIGNED, *id_by_label], required=True,
                help="Matched automatically. Click to change."),
            "Link": st.column_config.LinkColumn("Link", display_text="Open")})
    if not people:
        st.info("This project has no collaborators. Share it in Todoist to assign tasks.")

    # based on the table as it is now, so fixing a dropdown clears the warning
    unassigned = sorted({row["Owner"] for _, row in edited.iterrows()
                         if row["Include"] and row["Owner"] and row[ASSIGNEE] == UNASSIGNED})
    if unassigned:
        st.warning("No assignee chosen for tasks owned by: " + ", ".join(unassigned)
                   + ". They will be created unassigned, with the owner's name in the "
                     "description. You can pick someone in the table.")
    again = st.checkbox("Create again any ticked task that was already exported",
                        key=f"td_again_{mid}_{version}")

    if st.button("Create tasks", type="primary", key=f"td_create_{mid}"):
        # send exactly what the table shows; None means unassigned
        assignees = {tasks[int(i)]["task_id"]: id_by_label.get(row[ASSIGNEE])
                     for i, row in edited.iterrows() if row["Include"]}
        chosen = list(assignees)
        if not chosen:
            st.error("Tick at least one task.")
            return
        if remember and project != default:
            api.request("PUT", "/integrations/todoist/settings",
                        json={"default_container_id": project})
        with st.spinner("Creating tasks in Todoist..."):
            response = api.request("POST", f"/meetings/{mid}/exports/todoist",
                                   json={"container_id": project, "task_ids": chosen,
                                         "assignees": assignees, "re_export": again},
                                   timeout=300)
        st.session_state[f"td_picked_{mid}_{project}"] = {**picked, **assignees}
        st.session_state[f"td_results_{mid}"] = response["results"]
        st.session_state[f"td_version_{mid}"] = version + 1  # resets the ticks
        st.rerun()

    if results := st.session_state.get(f"td_results_{mid}"):
        _show_results(results)


def render(meeting: dict) -> None:
    mid = meeting["id"]
    has_tasks = any(t["status"] == "approved" for t in meeting["tasks"])
    if st.button("Create in Todoist", disabled=not has_tasks, key=f"td_open_{mid}"):
        st.session_state[f"td_show_{mid}"] = True
    if st.session_state.get(f"td_show_{mid}"):
        try:
            _panel(mid)
        except api.ApiError as e:
            st.error(str(e))
