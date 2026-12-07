import os
from urllib.parse import urlparse
from dotenv import load_dotenv
from pydantic import BaseModel
from openai import OpenAI
from langchain_openai import ChatOpenAI

load_dotenv()

base_url = os.getenv("LLM_BASE_URL")
api_key = os.getenv("LLM_API_KEY")
model = os.getenv("LLM_MODEL")

if not (base_url and api_key and model):
    raise SystemExit("Missing LLM_BASE_URL, LLM_API_KEY or LLM_MODEL in .env")

print("Domain:       ", urlparse(base_url).netloc)
print("Endpoint:     ", base_url)
print("Model (.env): ", model)


class Ok(BaseModel):
    ok: bool


# Part 1: structured output through LangChain
llm = ChatOpenAI(
    base_url=base_url,
    api_key=api_key,
    model=model,
    temperature=0,
    max_tokens=500,
)
structured = llm.with_structured_output(Ok, method="function_calling", include_raw=True)
out = structured.invoke("Return ok = true.")

raw_msg = out["raw"]
usage = raw_msg.usage_metadata or {}
meta = raw_msg.response_metadata or {}

print("Model (server):", meta.get("model_name", "n/a"))
print("Parsed:       ", out["parsed"])
if out["parsing_error"]:
    print("Parse error:  ", out["parsing_error"])
print("Reply:        ", raw_msg.content or raw_msg.tool_calls)
print(
    "Tokens:       ",
    usage.get("total_tokens", "n/a"),
    "(in:", usage.get("input_tokens", "n/a"),
    "out:", usage.get("output_tokens", "n/a"), ")",
)

# Part 2: rate-limit headers (needs the raw HTTP response)
client = OpenAI(base_url=base_url, api_key=api_key)
raw = client.chat.completions.with_raw_response.create(
    model=model,
    messages=[{"role": "user", "content": "Say hi in one word."}],
    max_tokens=200,
)
for h in ("x-ratelimit-limit-requests", "x-ratelimit-remaining-requests",
          "x-ratelimit-limit-tokens", "x-ratelimit-remaining-tokens"):
    if h in raw.headers:
        print(f"{h}: {raw.headers[h]}")
