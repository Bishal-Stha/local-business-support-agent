"""FastAPI server for the grounded local business support agent.

Privacy posture:
- Stateless chat endpoint (no conversation database, no customer phone/name logging).
- Never logs raw customer messages containing potential personal info.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.agent import SupportAgent, build_whatsapp_link

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("support_agent")

_DEFAULT_PROFILE_PATH = Path(__file__).resolve().parent.parent / "profile" / "business.yaml"
_env_profile = os.getenv("PROFILE_PATH")
PROFILE_PATH = Path(_env_profile) if _env_profile else (
    Path("profile/business.yaml") if Path("profile/business.yaml").exists() else _DEFAULT_PROFILE_PATH
)
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if origin.strip()
]

agent = SupportAgent(profile_path=PROFILE_PATH)

app = FastAPI(
    title="Local Business Support Agent (Sample Demo)",
    description=(
        "Grounded AI support assistant with price/number hallucination post-check "
        "and WhatsApp escalation. Uses a fictional sample business profile."
    ),
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    message: str = Field(..., max_length=2000, description="Customer question text")


class SourceItem(BaseModel):
    id: str
    title: str
    category: str
    score: float


class ChatResponse(BaseModel):
    reply: str
    escalated: bool
    escalation_reason: str | None
    whatsapp_url: str
    sources: list[SourceItem]
    confidence: float
    guard_triggered: bool
    responder_mode: str
    is_sample: bool


router = APIRouter()


@router.get("/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "business": agent.profile.name,
        "is_sample": agent.profile.is_sample,
        "entries_loaded": len(agent.profile.entries),
        "similarity_threshold": agent.similarity_threshold,
        "responder_mode": agent.backend.name,
    }


@router.get("/business")
def get_business() -> dict[str, object]:
    p = agent.profile
    services = [
        {
            "id": e.entry_id,
            "name": e.title,
            "price_npr": e.metadata.get("price_npr"),
            "unit": e.metadata.get("unit"),
            "turnaround": e.metadata.get("turnaround"),
        }
        for e in p.entries
        if e.category == "service"
    ]
    return {
        "name": p.name,
        "is_sample": p.is_sample,
        "tagline": p.tagline,
        "city": p.city,
        "address": p.address,
        "landmark": p.landmark,
        "note": p.note,
        "whatsapp_number_masked": "placeholder-demo-number" if p.whatsapp_number == "9779800000000" else "configured",
        "whatsapp_url": build_whatsapp_link(
            p.whatsapp_number,
            f"Hi {p.name}, I would like to ask about your services.",
        ),
        "hours": p.raw.get("hours", {}).get("schedule", ""),
        "services_count": len(services),
        "services": services,
        "entries_loaded": len(p.entries),
        "responder_mode": agent.backend.name,
    }


@router.post("/chat", response_model=ChatResponse)
def chat(payload: ChatRequest) -> ChatResponse:
    res = agent.answer(payload.message)
    # Minimal privacy-safe log: outcome metadata only, never message text or PII
    logger.info(
        "chat_handled escalated=%s reason=%s guard=%s confidence=%.3f mode=%s",
        res.escalated,
        res.escalation_reason,
        res.guard_triggered,
        res.confidence,
        res.responder_mode,
    )
    return ChatResponse(
        reply=res.reply,
        escalated=res.escalated,
        escalation_reason=res.escalation_reason,
        whatsapp_url=res.whatsapp_url,
        sources=[SourceItem(**s) for s in res.sources],
        confidence=res.confidence,
        guard_triggered=res.guard_triggered,
        responder_mode=res.responder_mode,
        is_sample=agent.profile.is_sample,
    )


@router.post("/reload-profile")
def reload_profile() -> dict[str, object]:
    count = agent.reload_profile()
    logger.info("profile_reloaded entries=%d", count)
    return {
        "status": "reloaded",
        "business": agent.profile.name,
        "entries_loaded": count,
    }


app.include_router(router)
app.include_router(router, prefix="/api")
