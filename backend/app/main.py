
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware

from app.agents import graph
from app.api import (auth, exports, guest, history, integrations, meetings, members,
                     notify)
from app.core.config import get_settings
from app.core import tracing

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await run_in_threadpool(graph.get_graph)  # open the checkpoint pool once, at startup
    yield

    if client := tracing.get_client():
        client.shutdown()


app = FastAPI(title="Meeting-to-Action Agent", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[settings.ui_url],
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(auth.router)
app.include_router(members.router)
app.include_router(meetings.router)
app.include_router(guest.router)
app.include_router(integrations.router)
app.include_router(exports.router)
app.include_router(notify.router)
app.include_router(history.router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model": settings.llm_model}
