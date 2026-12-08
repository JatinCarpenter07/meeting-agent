from app.domain.schemas import ClarificationQuestion, MemberRef, TaskDraft

VAGUE_VERBS = ("look into", "looking into", "sync up", "sync with", "think about", "explore",
               "follow up", "touch base", "check on", "figure out", "take a look",
               "circle back", "investigate", "discuss")


def build_questions(tasks: list[TaskDraft],
                    attendees: list[MemberRef]) -> list[ClarificationQuestion]:
    names = [a.name for a in attendees]
    questions: list[ClarificationQuestion] = []

    for i, t in enumerate(tasks):
        if t.owner_status == "unassigned":
            questions.append(ClarificationQuestion(
                task_index=i, kind="owner", options=names,
                question=f'Who should own "{t.title}"?'))
        elif t.owner_status == "ambiguous":
            options = t.owner_candidates or names
            questions.append(ClarificationQuestion(
                task_index=i, kind="owner", options=options,
                question=f'Which person did you mean by "{t.owner_name}" for "{t.title}"?'))
        elif t.owner_status == "unknown":
            questions.append(ClarificationQuestion(
                task_index=i, kind="owner", options=names,
                question=f'"{t.owner_name}" is not in the attendee list. '
                         f'Who should own "{t.title}"?'))

        if t.deadline_status == "missing":
            questions.append(ClarificationQuestion(
                task_index=i, kind="deadline",
                question=f'No deadline was mentioned for "{t.title}". By when should it be done?'))
        elif t.deadline_status in ("vague", "unparsed"):
            questions.append(ClarificationQuestion(
                task_index=i, kind="deadline",
                question=f'"{t.deadline_text}" is not a clear date for "{t.title}". '
                         f'What exact date should we use?'))

        if any(v in t.title.lower() for v in VAGUE_VERBS):
            questions.append(ClarificationQuestion(
                task_index=i, kind="vague",
                question=f'"{t.title}" is vague. What concrete result is expected?'))
    return questions