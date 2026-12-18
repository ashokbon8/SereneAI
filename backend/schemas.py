"""Pydantic request/response contracts for SereneAI (Driftline)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class ChatStreamRequest(BaseModel):
    session_id: str | None = None
    message: str = Field(..., min_length=1, max_length=4000)
    mood_score: int | None = Field(default=None, ge=1, le=5)
    energy_score: int | None = Field(default=None, ge=1, le=5)
    sleep_hours: float | None = Field(default=None, ge=0, le=16)
    intent: Literal["checkin", "handoff_brief"] | None = None

    @field_validator("message")
    @classmethod
    def validate_trimmed_message(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Message must not be empty or whitespace only.")
        if len(trimmed) > 4000:
            raise ValueError("Trimmed message must be at most 4000 characters.")
        return trimmed


class SourceItem(BaseModel):
    title: str
    url: str
    snippet: str


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    model: str
    db: Literal["connected", "unconfigured", "error"]
    demo_mode: bool = False


class SessionItem(BaseModel):
    id: str
    title: str
    created_at: str
    updated_at: str


class SessionsListResponse(BaseModel):
    sessions: list[SessionItem]


class MessageItem(BaseModel):
    id: str
    role: Literal["user", "assistant"]
    content: str
    sources: list[SourceItem] = Field(default_factory=list)
    created_at: str


class SessionMessagesResponse(BaseModel):
    session_id: str
    messages: list[MessageItem]


class DriftAnalysisOutput(BaseModel):
    drift_level: Literal["steady", "mild_strain", "elevated_drift"]
    detected_triggers: list[str]
    pattern_observation: str
    micro_suggestion: str
    suggest_professional_support: bool
    crisis_override: bool


class CheckInTimelineItem(BaseModel):
    id: str
    created_at: str
    mood_score: int
    energy_score: int
    sleep_hours: float
    triggers: list[str]
    journal_excerpt: str
    drift_level: Literal["steady", "mild_strain", "elevated_drift"]
    crisis_override: bool


class DriftTimelineResponse(BaseModel):
    persona_label: str
    drift_level: Literal["steady", "mild_strain", "elevated_drift"]
    pattern_badge: str
    detected_triggers: list[str]
    suggest_professional_support: bool
    check_ins: list[CheckInTimelineItem]


class SupportResourceItem(BaseModel):
    name: str
    contact: str
    url: str


class HandoffBriefResponse(BaseModel):
    title: str
    generated_at: str
    disclaimer: str
    heaviest_themes: list[str]
    pattern_snapshot: str
    what_helped_slightly: list[str]
    counselor_questions: list[str]
    support_resources: list[SupportResourceItem]
