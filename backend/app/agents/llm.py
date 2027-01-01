import json
import logging
import re
import time
from typing import TypeVar

from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from app.core.config import get_settings
from app.core import tracing

T = TypeVar("T", bound=BaseModel)
log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    pass


def get_llm() -> ChatOpenAI:
    s = get_settings()
    return ChatOpenAI(model=s.llm_model, base_url=s.llm_base_url, api_key=s.llm_api_key,
                      temperature=0, max_tokens=s.llm_max_tokens, timeout=90, max_retries=2)


def _extract_json(text: str) -> str:
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fenced:
        text = fenced.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if start != -1 and end > start else text


def structured_call(schema: type[T], system: str, user: str, retries: int | None = None) -> T:
    s = get_settings()
    retries = s.llm_max_retries if retries is None else retries
    llm = get_llm()
    traced = {"callbacks": tracing.llm_callbacks()}
    last_error: Exception | None = None

    for attempt in range(retries + 1):
        # 1) native structured output, same method as smoke_test.py (function_calling)
        try:
            result = llm.with_structured_output(
                schema, method=s.llm_structured_method).invoke(
                [("system", system), ("user", user)], config=traced)
            return schema.model_validate(result)
        except Exception as e:  # noqa: BLE001
            last_error = e
            log.warning("structured output failed (attempt %s): %s", attempt + 1, e)

        # 2) fallback: ask for JSON in the prompt, validate ourselves (no response_format,
        #    because JSON mode gave a 400 error with this model on Day 0)
        try:
            hint = ("\n\nReturn ONLY a JSON object that matches this JSON schema, "
                    "with no other text:\n" + json.dumps(schema.model_json_schema()))
            reply = llm.invoke([("system", system + hint), ("user", user)], config=traced)
            return schema.model_validate_json(_extract_json(str(reply.content)))
        except Exception as e:  # noqa: BLE001
            last_error = e
            log.warning("fallback parse failed (attempt %s): %s", attempt + 1, e)

        time.sleep(1.5 * (attempt + 1))

    raise LLMError(f"LLM call failed after {retries + 1} attempts: {last_error}")