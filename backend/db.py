"""Database persistence layer for SereneAI (Driftline).

Uses Supabase Postgres when SUPABASE_URL and SUPABASE_KEY (or SUPABASE_SERVICE_ROLE_KEY)
are configured, with a clean in-memory fallback when unconfigured or unreachable.
All operations are strictly scoped by anon_user_id.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent / ".env")
    load_dotenv()
except ImportError:
    pass

_client: Any = None
_client_checked = False

# In-memory fallback stores scoped by anon_user_id
_mem_sessions: dict[str, list[dict[str, Any]]] = {}
_mem_messages: dict[str, list[dict[str, Any]]] = {}
_mem_check_ins: dict[str, list[dict[str, Any]]] = {}

SYNTHETIC_DEMO_USERS = frozenset({"demo-aarav-14d", "demo-judge-seed"})


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_supabase_credentials() -> tuple[str, str]:
    url = os.getenv("SUPABASE_URL", "").strip()
    key = (
        os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
        or os.getenv("SUPABASE_KEY", "").strip()
    )
    return url, key


def get_supabase_client() -> Any | None:
    """Return a cached Supabase client if configured, else None."""
    global _client, _client_checked
    if _client_checked:
        return _client

    _client_checked = True
    url, key = _get_supabase_credentials()
    if not url or not key:
        _client = None
        return None

    try:
        from supabase import create_client

        _client = create_client(url, key)
    except Exception:
        _client = None
    return _client


def get_db_status() -> str:
    """Return 'connected', 'unconfigured', or 'error' without touching Gemini."""
    url, key = _get_supabase_credentials()
    if not url or not key:
        return "unconfigured"
    client = get_supabase_client()
    if client is None:
        return "error"
    try:
        client.table("sessions").select("id").limit(1).execute()
        return "connected"
    except Exception:
        return "error"


def list_sessions(anon_user_id: str) -> list[dict[str, Any]]:
    """List sessions strictly scoped to anon_user_id ordered by updated_at DESC."""
    client = get_supabase_client()
    if client is not None:
        try:
            res = (
                client.table("sessions")
                .select("id, anon_user_id, title, created_at, updated_at")
                .eq("anon_user_id", anon_user_id)
                .order("updated_at", desc=True)
                .execute()
            )
            return res.data or []
        except Exception:
            pass

    rows = list(_mem_sessions.get(anon_user_id, []))
    rows.sort(key=lambda r: r["updated_at"], reverse=True)
    return rows


def get_session(anon_user_id: str, session_id: str) -> dict[str, Any] | None:
    """Fetch a single session only if owned by anon_user_id."""
    client = get_supabase_client()
    if client is not None:
        try:
            res = (
                client.table("sessions")
                .select("id, anon_user_id, title, created_at, updated_at")
                .eq("id", session_id)
                .eq("anon_user_id", anon_user_id)
                .limit(1)
                .execute()
            )
            data = res.data or []
            return data[0] if data else None
        except Exception:
            pass

    for row in _mem_sessions.get(anon_user_id, []):
        if row["id"] == session_id:
            return row
    return None


def create_session(
    anon_user_id: str,
    title: str,
    *,
    session_id: str | None = None,
    created_at: str | None = None,
    updated_at: str | None = None,
) -> dict[str, Any]:
    """Create and return a new session scoped strictly to anon_user_id."""
    now = _now_iso()
    row = {
        "id": session_id or str(uuid.uuid4()),
        "anon_user_id": anon_user_id,
        "title": title,
        "created_at": created_at or now,
        "updated_at": updated_at or created_at or now,
    }
    client = get_supabase_client()
    if client is not None:
        try:
            res = client.table("sessions").insert(row).execute()
            return (res.data or [row])[0]
        except Exception:
            pass

    _mem_sessions.setdefault(anon_user_id, []).append(row)
    return row


def touch_session(
    anon_user_id: str,
    session_id: str,
    *,
    updated_at: str | None = None,
) -> None:
    """Update updated_at for a session owned by anon_user_id."""
    ts = updated_at or _now_iso()
    client = get_supabase_client()
    if client is not None:
        try:
            (
                client.table("sessions")
                .update({"updated_at": ts})
                .eq("id", session_id)
                .eq("anon_user_id", anon_user_id)
                .execute()
            )
            return
        except Exception:
            pass

    for row in _mem_sessions.get(anon_user_id, []):
        if row["id"] == session_id:
            row["updated_at"] = ts
            break


def list_messages(anon_user_id: str, session_id: str) -> list[dict[str, Any]] | None:
    """List chronological messages for a session owned by anon_user_id, or None if not found."""
    if get_session(anon_user_id, session_id) is None:
        return None

    client = get_supabase_client()
    if client is not None:
        try:
            res = (
                client.table("messages")
                .select("id, session_id, anon_user_id, role, content, sources, created_at")
                .eq("session_id", session_id)
                .eq("anon_user_id", anon_user_id)
                .order("created_at", desc=False)
                .execute()
            )
            return res.data or []
        except Exception:
            pass

    rows = [
        r
        for r in _mem_messages.get(session_id, [])
        if r["anon_user_id"] == anon_user_id
    ]
    rows.sort(key=lambda r: r["created_at"])
    return rows


def add_message(
    anon_user_id: str,
    session_id: str,
    role: str,
    content: str,
    *,
    sources: list[dict[str, Any]] | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    """Insert a message into a session owned by anon_user_id and bump updated_at."""
    ts = created_at or _now_iso()
    row = {
        "id": str(uuid.uuid4()),
        "session_id": session_id,
        "anon_user_id": anon_user_id,
        "role": role,
        "content": content,
        "sources": sources or [],
        "created_at": ts,
    }
    client = get_supabase_client()
    if client is not None:
        try:
            res = client.table("messages").insert(row).execute()
            touch_session(anon_user_id, session_id, updated_at=ts)
            return (res.data or [row])[0]
        except Exception:
            pass

    _mem_messages.setdefault(session_id, []).append(row)
    touch_session(anon_user_id, session_id, updated_at=ts)
    return row


def list_check_ins(anon_user_id: str) -> list[dict[str, Any]]:
    """List check-ins strictly scoped to anon_user_id ordered by created_at ASC."""
    client = get_supabase_client()
    if client is not None:
        try:
            res = (
                client.table("check_ins")
                .select(
                    "id, anon_user_id, mood_score, energy_score, sleep_hours, "
                    "journal_text, drift_level, detected_triggers, crisis_override, created_at"
                )
                .eq("anon_user_id", anon_user_id)
                .order("created_at", desc=False)
                .execute()
            )
            return res.data or []
        except Exception:
            pass

    rows = list(_mem_check_ins.get(anon_user_id, []))
    rows.sort(key=lambda r: r["created_at"])
    return rows


def add_check_in(
    anon_user_id: str,
    mood_score: int,
    energy_score: int,
    sleep_hours: float,
    journal_text: str,
    drift_level: str,
    *,
    detected_triggers: list[str] | None = None,
    crisis_override: bool = False,
    created_at: str | None = None,
) -> dict[str, Any]:
    """Insert a voluntary wellness check-in scoped strictly to anon_user_id."""
    row = {
        "id": str(uuid.uuid4()),
        "anon_user_id": anon_user_id,
        "mood_score": mood_score,
        "energy_score": energy_score,
        "sleep_hours": float(sleep_hours),
        "journal_text": journal_text,
        "drift_level": drift_level,
        "detected_triggers": detected_triggers or [],
        "crisis_override": crisis_override,
        "created_at": created_at or _now_iso(),
    }
    client = get_supabase_client()
    if client is not None:
        try:
            res = client.table("check_ins").insert(row).execute()
            return (res.data or [row])[0]
        except Exception:
            pass

    _mem_check_ins.setdefault(anon_user_id, []).append(row)
    return row


def build_synthetic_aarav_14d(anon_user_id: str) -> list[dict[str, Any]]:
    """Generate the 100% synthetic 14-day student arc for Aarav (Final-Year CS Student)."""
    now = datetime.now(timezone.utc)
    arc = [
        (13, 4, 4, 7.5, ["routine_study"], "steady", "Finished OS assignment on time, walked after dinner."),
        (12, 4, 4, 7.5, ["evening_walk"], "steady", "evening walk with hostel mates helped clear my head."),
        (11, 4, 3, 7.0, ["project_review"], "steady", "Compiler lab went fine; broke study into 25-minute blocks."),
        (10, 4, 4, 7.5, ["routine_study"], "steady", "Steady Sunday catch-up and called home."),
        (9, 4, 3, 6.5, ["evening_walk"], "steady", "Short walk after dinner kept placement nerves manageable."),
        (8, 3, 3, 6.5, ["workload_spillover"], "mild_strain", "Mock test results came out; looped on syllabus topics late."),
        (7, 3, 3, 6.0, ["academic_pressure"], "mild_strain", "Placement shortlist dropped; stayed up revising DSA."),
        (6, 3, 3, 5.5, ["evening_rumination"], "mild_strain", "Hard to switch off after back-to-back project reviews."),
        (5, 3, 2, 5.0, ["sleep_debt", "academic_pressure"], "mild_strain", "Skipped dinner in mess to finish coding test prep."),
        (4, 2, 2, 4.5, ["sleep_debt", "social_withdrawal"], "elevated_drift", "Stayed in room all day; avoided hostel common room."),
        (3, 2, 2, 4.5, ["social_withdrawal", "academic_pressure"], "elevated_drift", "Everyone seems ahead on placements; muted study group."),
        (2, 2, 2, 4.0, ["sleep_debt", "social_withdrawal"], "elevated_drift", "Missed morning lecture after sleeping at 4 AM."),
        (1, 2, 1, 3.5, ["sleep_debt", "social_withdrawal", "academic_pressure"], "elevated_drift", "Skipped lab and couldn't focus on a single problem."),
        (0, 2, 1, 3.5, ["sleep_debt", "social_withdrawal", "academic_pressure"], "elevated_drift", "Running on fumes; unsure how to explain these two weeks to a counselor."),
    ]
    items: list[dict[str, Any]] = []
    for idx, (days_ago, mood, energy, sleep_h, triggers, level, excerpt) in enumerate(arc, start=1):
        ts = (now - timedelta(days=days_ago)).replace(hour=21, minute=0, second=0, microsecond=0)
        items.append(
            {
                "id": f"chk-{idx:02d}",
                "anon_user_id": anon_user_id,
                "mood_score": mood,
                "energy_score": energy,
                "sleep_hours": sleep_h,
                "journal_text": excerpt,
                "drift_level": level,
                "detected_triggers": triggers,
                "crisis_override": False,
                "created_at": ts.isoformat(),
            }
        )
    return items


def get_check_ins_with_demo_hydration(anon_user_id: str) -> list[dict[str, Any]]:
    """Return user's check-ins, auto-hydrating synthetic 14-day history for demo personas."""
    rows = list_check_ins(anon_user_id)
    if anon_user_id in SYNTHETIC_DEMO_USERS:
        synthetic = build_synthetic_aarav_14d(anon_user_id)
        if not rows:
            return synthetic
        merged = synthetic + rows
        return merged[-14:]
    return rows[-14:]
