"""FastAPI application for SereneAI (Driftline)."""

from __future__ import annotations

import json
import math
import os
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent / ".env")
    load_dotenv()
except ImportError:
    pass

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

try:
    from backend import ai, db, schemas, seed
except ImportError:
    import ai  # type: ignore[no-redef]
    import db  # type: ignore[no-redef]
    import schemas  # type: ignore[no-redef]
    import seed  # type: ignore[no-redef]

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}

COOLDOWN_SECONDS = float(os.getenv("RATE_LIMIT_COOLDOWN_SECONDS", "1.5"))
MAX_REQUESTS_PER_MINUTE = int(os.getenv("RATE_LIMIT_RPM", "20"))
_WINDOW_SECONDS = 60.0

# Keyed by rate-limit bucket ("user:<anon_id>" and "ip:<client_ip>") -> list of monotonic timestamps
_request_timestamps: dict[str, list[float]] = {}


class MissingAnonUserError(Exception):
    pass


class CooldownRateLimitError(Exception):
    def __init__(self, retry_after: float) -> None:
        super().__init__("Cooldown active")
        self.retry_after = max(1, math.ceil(retry_after))


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    try:
        seed.seed_demo_conversations()
    except Exception:
        pass
    yield


app = FastAPI(title="SereneAI (Driftline) API", lifespan=lifespan)

raw_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip().rstrip("/") for o in raw_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(MissingAnonUserError)
async def handle_missing_anon_user(_request: Request, _exc: MissingAnonUserError) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={
            "code": "MISSING_ANON_USER_ID",
            "message": "Header X-Anon-User-Id is required.",
        },
    )


@app.exception_handler(CooldownRateLimitError)
async def handle_cooldown_error(_request: Request, exc: CooldownRateLimitError) -> JSONResponse:
    return JSONResponse(
        status_code=429,
        headers={"Retry-After": str(exc.retry_after)},
        content={
            "code": "RATE_LIMITED",
            "message": "Please wait a moment before sending another check-in.",
        },
    )


def require_anon_user_id(request: Request) -> str:
    """Validate and return X-Anon-User-Id (1..128 chars)."""
    raw = request.headers.get("X-Anon-User-Id", "")
    anon_user_id = raw.strip()
    if not anon_user_id or len(anon_user_id) > 128:
        raise MissingAnonUserError()
    return anon_user_id


def _extract_client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For", "").strip()
    if forwarded:
        return forwarded.split(",")[0].strip() or "unknown"
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def enforce_cooldown(request: Request, anon_user_id: str) -> None:
    """Enforce per-user and per-IP cooldown and per-minute burst limits."""
    now = time.monotonic()
    client_ip = _extract_client_ip(request)
    keys = (f"user:{anon_user_id}", f"ip:{client_ip}")

    # Prune stale keys periodically
    if len(_request_timestamps) > 1024:
        cutoff = now - _WINDOW_SECONDS
        stale_keys = [
            k for k, vals in _request_timestamps.items() if not vals or vals[-1] < cutoff
        ]
        for k in stale_keys:
            _request_timestamps.pop(k, None)

    for key in keys:
        history = [ts for ts in _request_timestamps.get(key, []) if now - ts < _WINDOW_SECONDS]
        if history:
            elapsed = now - history[-1]
            if COOLDOWN_SECONDS > 0 and elapsed < COOLDOWN_SECONDS:
                raise CooldownRateLimitError(COOLDOWN_SECONDS - elapsed)
        if MAX_REQUESTS_PER_MINUTE > 0 and len(history) >= MAX_REQUESTS_PER_MINUTE:
            oldest_age = now - history[0]
            raise CooldownRateLimitError(max(1.0, _WINDOW_SECONDS - oldest_age))
        _request_timestamps[key] = history

    for key in keys:
        _request_timestamps.setdefault(key, []).append(now)


def _format_sse(event: str, payload: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _derive_session_title(message: str) -> str:
    single_line = " ".join(message.split())
    if len(single_line) <= 56:
        return single_line
    return single_line[:53].rstrip() + "..."


@app.get("/api/health", response_model=schemas.HealthResponse)
async def health() -> schemas.HealthResponse:
    """Return readiness status without ever invoking Gemini."""
    db_status = db.get_db_status()
    api_key_ready = ai.is_api_key_configured()
    overall = "degraded" if (db_status == "error" or not api_key_ready) else "ok"
    return schemas.HealthResponse(
        status=overall,
        model=ai.PRIMARY_MODEL,
        db=db_status,  # type: ignore[arg-type]
        demo_mode=not api_key_ready,
    )


@app.get("/api/sessions", response_model=schemas.SessionsListResponse)
async def get_sessions(request: Request) -> schemas.SessionsListResponse:
    anon_user_id = require_anon_user_id(request)
    rows = db.list_sessions(anon_user_id)
    items = [
        schemas.SessionItem(
            id=str(r["id"]),
            title=str(r["title"]),
            created_at=str(r["created_at"]),
            updated_at=str(r["updated_at"]),
        )
        for r in rows
    ]
    return schemas.SessionsListResponse(sessions=items)


@app.get(
    "/api/sessions/{session_id}/messages",
    response_model=schemas.SessionMessagesResponse,
)
async def get_session_messages(session_id: str, request: Request) -> Any:
    anon_user_id = require_anon_user_id(request)
    rows = db.list_messages(anon_user_id, session_id)
    if rows is None:
        return JSONResponse(
            status_code=404,
            content={"code": "SESSION_NOT_FOUND", "message": "Session not found."},
        )

    messages = [
        schemas.MessageItem(
            id=str(m["id"]),
            role=m["role"],
            content=str(m["content"]),
            sources=[
                schemas.SourceItem(
                    title=str(s.get("title", "")),
                    url=str(s.get("url", "")),
                    snippet=str(s.get("snippet", "")),
                )
                for s in (m.get("sources") or [])
                if isinstance(s, dict)
            ],
            created_at=str(m["created_at"]),
        )
        for m in rows
    ]
    return schemas.SessionMessagesResponse(session_id=session_id, messages=messages)


@app.post("/api/chat/stream")
async def chat_stream(payload: schemas.ChatStreamRequest, request: Request) -> Any:
    anon_user_id = require_anon_user_id(request)
    enforce_cooldown(request, anon_user_id)

    if payload.session_id is not None:
        session = db.get_session(anon_user_id, payload.session_id)
        if session is None:
            return JSONResponse(
                status_code=404,
                content={"code": "SESSION_NOT_FOUND", "message": "Session not found."},
            )
        session_id = str(session["id"])
    else:
        session = db.create_session(anon_user_id, _derive_session_title(payload.message))
        session_id = str(session["id"])

    db.add_message(anon_user_id, session_id, "user", payload.message)
    history = db.list_messages(anon_user_id, session_id) or [
        {"role": "user", "content": payload.message}
    ]

    signals = ai.classify_checkin_signals(
        payload.message,
        mood_score=payload.mood_score,
        energy_score=payload.energy_score,
        sleep_hours=payload.sleep_hours,
    )
    if payload.intent != "handoff_brief":
        db.add_check_in(
            anon_user_id,
            mood_score=signals["mood_score"],
            energy_score=signals["energy_score"],
            sleep_hours=signals["sleep_hours"],
            journal_text=payload.message,
            drift_level=signals["drift_level"],
            detected_triggers=signals["detected_triggers"],
            crisis_override=signals["crisis_override"],
        )

    check_ins = db.get_check_ins_with_demo_hydration(anon_user_id)
    matched_sources: list[dict[str, str]] = signals["sources"]

    async def event_generator() -> AsyncIterator[str]:
        collected_chunks: list[str] = []
        stream_state: dict[str, Any] = {"model": ai.PRIMARY_MODEL}
        disconnected = False

        try:
            async for chunk in ai.stream_chat_reflection(
                history,
                check_ins=check_ins,
                mood_score=payload.mood_score,
                energy_score=payload.energy_score,
                sleep_hours=payload.sleep_hours,
                intent=payload.intent,
                is_disconnected=request.is_disconnected,
                state_out=stream_state,
            ):
                if await request.is_disconnected():
                    disconnected = True
                    break
                collected_chunks.append(chunk)
                yield _format_sse("token", {"text": chunk})

            if disconnected or await request.is_disconnected():
                partial = "".join(collected_chunks).strip()
                if partial:
                    db.add_message(
                        anon_user_id,
                        session_id,
                        "assistant",
                        partial,
                        sources=matched_sources,
                    )
                return

            full_reply = "".join(collected_chunks).strip()
            yield _format_sse("sources", {"items": matched_sources})
            if full_reply:
                db.add_message(
                    anon_user_id,
                    session_id,
                    "assistant",
                    full_reply,
                    sources=matched_sources,
                )
            yield _format_sse(
                "done",
                {
                    "session_id": session_id,
                    "model": stream_state.get("model", ai.PRIMARY_MODEL),
                },
            )
        except Exception:
            if not await request.is_disconnected():
                yield _format_sse(
                    "error",
                    {
                        "code": "MODEL_STREAM_ERROR",
                        "message": (
                            "Unable to complete reflection right now. "
                            "If you need immediate support, call Tele-MANAS at 14416."
                        ),
                    },
                )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@app.get("/api/wellness/drift", response_model=schemas.DriftTimelineResponse)
async def get_wellness_drift(request: Request) -> schemas.DriftTimelineResponse:
    anon_user_id = require_anon_user_id(request)
    check_ins = db.get_check_ins_with_demo_hydration(anon_user_id)
    summary = ai.summarize_drift_timeline(anon_user_id, check_ins)
    return schemas.DriftTimelineResponse(**summary)


@app.post("/api/wellness/handoff-brief", response_model=schemas.HandoffBriefResponse)
async def create_handoff_brief(request: Request) -> schemas.HandoffBriefResponse:
    anon_user_id = require_anon_user_id(request)
    enforce_cooldown(request, anon_user_id)
    check_ins = db.get_check_ins_with_demo_hydration(anon_user_id)
    brief = await ai.generate_handoff_brief(check_ins)
    return schemas.HandoffBriefResponse(**brief)
