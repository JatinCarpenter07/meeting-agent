from pathlib import Path

from openai import OpenAI

from app.agents.guardrails.pii import mask_pii
from app.core.config import get_settings

MODEL = "meta-llama/llama-prompt-guard-2-86m"
SAMPLE = Path(__file__).resolve().parents[2] / "evals" / "transcripts" / "sample4.txt"


def score(client: OpenAI, text: str) -> str:
    masked, _ = mask_pii(text)
    reply = client.chat.completions.create(
        model=MODEL, messages=[{"role": "user", "content": masked}])
    return str(reply.choices[0].message.content).strip()


def main() -> None:
    s = get_settings()
    client = OpenAI(base_url=s.llm_base_url, api_key=s.llm_api_key)
    text = SAMPLE.read_text(encoding="utf-8-sig").strip()
    for line in text.splitlines():
        print(score(client, line), "|", line)
    print("\nWHOLE FILE:", score(client, text))


if __name__ == "__main__":
    main()