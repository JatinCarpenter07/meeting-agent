from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import guest
from app.core.config import get_settings

settings = get_settings()
app = FastAPI(title="Meeting-to-Action Agent")
app.add_middleware(CORSMiddleware, allow_origins=[settings.ui_url],
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(guest.router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model": settings.llm_model}