from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> repo root is 3 levels up from this folder
ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT_DIR / ".env", extra="ignore")

    database_url: str
    jwt_secret: str
    fernet_key: str
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480  # 8 hours, a longer session for demos

    # Day 0 change: any OpenAI-compatible provider (Groq now)
    llm_base_url: str
    llm_api_key: str
    llm_model: str = "openai/gpt-oss-20b"
    llm_max_retries: int = 2
    llm_max_tokens: int = 4096
    llm_structured_method: str = "function_calling"

    base_url: str = "http://localhost:8000"
    ui_url: str = "http://localhost:8501"
    guest_max_chars: int = 20000
    meeting_max_chars: int = 60000   # logged-in users get a larger limit than guests
    guest_session_hours: int = 24    # FR-5
    todoist_mcp_url: str = "http://localhost:8001/mcp"
    email_mcp_url: str = "http://localhost:8002/mcp"
    mcp_shared_secret: str = ""
    todoist_client_id: str = ""
    todoist_client_secret: str = ""
    todoist_redirect_uri: str = "http://localhost:8000/integrations/todoist/callback"
    oauth_state_minutes: int = 10
    injection_model: str = "meta-llama/llama-prompt-guard-2-86m"
    injection_threshold: float = 0.5
    injection_rules_mode: str = "fallback"  # or "always"
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"
    tracing_capture_text: bool = True  # False = numbers only


@lru_cache
def get_settings() -> Settings:
    return Settings()