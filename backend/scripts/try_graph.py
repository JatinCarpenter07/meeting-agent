import sys
import uuid
from datetime import date

from app.agents import graph
from app.domain.schemas import MemberRef, Transcript

TEXT = """Priya: Rahul, please send the revised budget to finance by Friday.
Rahul: Sure, I will send it by Friday.
Priya: Someone should look into the vendor pricing problem.
Amit: Let's see who has time for that."""

ATTENDEES = [
    MemberRef(id="m1", name="Priya Nair", aliases=["Priya"]),
    MemberRef(id="m2", name="Rahul Sharma", aliases=["Rahul"]),
    MemberRef(id="m3", name="Amit Verma", aliases=["Amit"]),
]


def auto_answers(questions: list[dict]) -> list[dict]:
    out = []
    for q in questions:
        if q["kind"] == "owner":
            answer = q["options"][0] if q["options"] else "Amit Verma"
        elif q["kind"] == "deadline":
            answer = "Friday"
        else:
            answer = "Collect vendor quotes and share a short comparison."
        out.append({"task_index": q["task_index"], "kind": q["kind"], "answer": answer})
    return out


def show(result: dict) -> None:
    print("STATUS:", result["status"])
    payload = result["payload"]
    if payload and payload["type"] == "clarification":
        for q in payload["questions"]:
            print(f"  question [{q['kind']}] task {q['task_index']}: {q['question']}")
    if payload and payload["type"] == "review":
        print("  summary:", (payload.get("summary") or "(empty)").replace("\n", " | "))
        for t in payload["tasks"]:
            print(f"  task: {t['title']} | owner={t['owner_member'] or t['owner_name']} "
                  f"| due={t['deadline'] or t['deadline_text']}")


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "start"
    if cmd == "start":
        thread_id = str(uuid.uuid4())
        transcript = Transcript(text=TEXT, title="Graph test", meeting_date=date(2026, 12, 8),
                                attendees=ATTENDEES)
        result = graph.start(thread_id, transcript)
        print("THREAD:", thread_id)
        show(result)
        if result["status"] == "awaiting_review":
            print("No questions were needed. Run: python -m scripts.try_graph review", thread_id)
    elif cmd == "resume":
        thread_id = sys.argv[2]
        status = graph.get_status(thread_id)
        print("Found a saved pause:", status["status"])
        result = graph.submit_answers(thread_id, auto_answers(status["payload"]["questions"]))
        show(result)
        final = graph.submit_review(thread_id, result["payload"]["tasks"])  # approve all
        print("FINAL:", final["status"])
        for t in final["values"]["approved_tasks"]:
            print(f"  approved: {t['title']} | {t['owner_member']} | {t['deadline']}")
    elif cmd == "review":
        thread_id = sys.argv[2]
        result = graph.get_status(thread_id)
        final = graph.submit_review(thread_id, result["payload"]["tasks"])
        print("FINAL:", final["status"])


if __name__ == "__main__":
    main()