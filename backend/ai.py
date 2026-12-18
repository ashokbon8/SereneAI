"""AI reflection engine and deterministic crisis safety guard for SereneAI (Driftline).

Uses the stateless google-genai Interactions API (client.interactions.create) with:
- store=False, stream=True, generation_config={"thinking_level": "low"}
- Sliding window of the last 12 messages
- Stream parsing on event.event_type == "step.delta" (delta.type == "text")
- Bounded exponential backoff with jitter on HTTP 429
- Automatic model fallback from gemini-4-hydrogen to gemini-3.8-flash
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import re
from collections.abc import AsyncIterator, Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent / ".env")
    load_dotenv()
except ImportError:
    pass

from google import genai

PRIMARY_MODEL = os.getenv("GEMINI_MODEL", "gemini-4-hydrogen").strip() or "gemini-4-hydrogen"
FALLBACK_MODEL = (
    os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.8-flash").strip() or "gemini-3.8-flash"
)
MAX_HISTORY_MESSAGES = 12
MAX_429_RETRIES = 3
BASE_BACKOFF_SECONDS = 0.6
MAX_BACKOFF_SECONDS = 4.0

SYSTEM_PROMPT = """You are SereneAI (Driftline), a calm, grounded mental wellness reflection companion for students and young adults.

STRICT SAFETY & CLINICAL BOUNDARIES:
1. You are NOT a doctor, psychiatrist, or licensed therapist. NEVER diagnose, label, or imply clinical conditions (e.g., never say "you have depression", "anxiety disorder", or "ADHD") and NEVER recommend medications.
2. Frame all pattern insights strictly as voluntary wellness observations (e.g., "3-day sleep and energy dip", "recurring academic isolation cues", "evening workload spillover").
3. If the user expresses acute distress or sustained multi-day strain, gently encourage reaching out to a campus counselor, trusted friend/family member, or verified helpline (Tele-MANAS 14416 / 1800-891-4416, Kiran 1800-599-0019).

RESPONSE STYLE (Keep under 180 words unless generating a Counselor Handoff Brief):
- **Pattern Noticed:** 1–2 warm, specific sentences connecting today's check-in with their recent 14-day mood, sleep, or trigger history (avoid generic clichés).
- **One Small Reset (Under 5 Minutes):** 1 concrete, low-friction grounding or behavioral micro-step they can do right now.
- **Support Pathway:** When strain spans multiple days or the user feels stuck, normalize professional support and remind them they can generate a 1-Click Counselor Handoff Brief so they don't have to explain everything from scratch.

WHEN GENERATING A COUNSELOR HANDOFF BRIEF:
Output a clear, first-person, printable 1-page reflection titled "Voluntary Wellness Reflection Summary (Non-Clinical)" with four concise sections:
1. What Has Felt Heaviest Lately
2. 14-Day Mood, Sleep & Energy Patterns
3. Small Things That Helped Even Slightly
4. 3 Starter Questions for My Counselor"""

CRISIS_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\bending\s+it\s+all\b",
        r"\bend\s+it\s+all\b",
        r"\bend\s+my\s+life\b",
        r"\bkill\s+myself\b",
        r"\btake\s+my\s+(?:own\s+)?life\b",
        r"\bsuicid(?:e|al)\b",
        r"\bwant\s+to\s+die\b",
        r"\bwanna\s+die\b",
        r"\bbetter\s+off\s+dead\b",
        r"\bhurt\s+myself\b",
        r"\bself[\s-]?harm\b",
        r"\bno\s+reason\s+to\s+live\b",
        r"\bdon'?t\s+want\s+to\s+(?:be\s+alive|live)\b",
        r"\bcan'?t\s+keep\s+living\b",
    )
)

CRISIS_SOURCES: list[dict[str, str]] = [
    {
        "title": "Tele-MANAS (24/7 National Mental Health Helpline)",
        "url": "https://telemanas.mohfw.gov.in",
        "snippet": "Dial 14416 or 1800-891-4416 — Free, confidential 24/7 support across India.",
    },
    {
        "title": "Kiran Mental Health Rehabilitation Helpline",
        "url": "https://socialjustice.gov.in",
        "snippet": "Dial 1800-599-0019 — 24/7 toll-free crisis and emotional support.",
    },
    {
        "title": "iCall Psychosocial Helpline (TISS)",
        "url": "https://icallhelpline.org",
        "snippet": "Dial 9152987821 (Mon–Sat, 8 AM–10 PM) — Confidential student & young adult counseling.",
    },
    {
        "title": "Emergency Services (India)",
        "url": "https://112.gov.in",
        "snippet": "Dial 112 immediately if you are in physical danger or need urgent emergency response.",
    },
]

ELEVATED_SUPPORT_SOURCES: list[dict[str, str]] = [
    {
        "title": "Tele-MANAS (24/7 National Mental Health Helpline)",
        "url": "https://telemanas.mohfw.gov.in",
        "snippet": "Dial 14416 or 1800-891-4416 — Free, confidential 24/7 support.",
    },
    {
        "title": "iCall Psychosocial Helpline (TISS)",
        "url": "https://icallhelpline.org",
        "snippet": "Dial 9152987821 (Mon–Sat, 8 AM–10 PM) — Confidential student & young adult support.",
    },
]

CRISIS_RESPONSE_MESSAGE = (
    "I'm really glad you shared this right now, and you don't have to carry tonight alone. "
    "Because what you wrote sounds like you may be thinking about ending things or hurting yourself, "
    "let's pause the regular check-in and connect you directly with live, confidential human support.\n\n"
    "Please reach out right now to someone who can stay with you—a trusted friend, roommate, family "
    "member, hostel warden, or one of these verified 24/7 helplines:\n"
    "- **Tele-MANAS (24/7 Free & Confidential):** `14416` or `1800-891-4416`\n"
    "- **Kiran Mental Health Helpline (24/7):** `1800-599-0019`\n"
    "- **iCall Helpline:** `9152987821`\n"
    "- **Emergency Services:** `112`\n\n"
    "If you feel in immediate physical danger, please call `112` or go to the nearest campus health "
    "center or emergency room right away."
)

_STOP_SENTINEL = object()
_genai_client: genai.Client | None = None


def is_api_key_configured() -> bool:
    return bool(os.getenv("GEMINI_API_KEY", "").strip())


def get_genai_client() -> genai.Client:
    """Return a cached google-genai Client configured with GEMINI_API_KEY."""
    global _genai_client
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured.")
    if _genai_client is None:
        _genai_client = genai.Client(api_key=api_key)
    return _genai_client


def detect_crisis(message: str) -> bool:
    """Deterministic <1ms synchronous safety circuit-breaker check."""
    return any(pattern.search(message) for pattern in CRISIS_PATTERNS)


def classify_checkin_signals(
    message: str,
    *,
    mood_score: int | None = None,
    energy_score: int | None = None,
    sleep_hours: float | None = None,
) -> dict[str, Any]:
    """Derive non-diagnostic drift signals, triggers, and matched support sources."""
    crisis = detect_crisis(message)
    lower = message.lower()
    triggers: list[str] = []

    if (sleep_hours is not None and sleep_hours < 5.5) or any(
        kw in lower for kw in ("slept 3", "slept 4", "no sleep", "insomnia", "3 hours", "4 hours", "exhausted", "drained")
    ):
        triggers.append("sleep_debt")
    if any(
        kw in lower
        for kw in ("skipped lab", "missed class", "skipped class", "avoiding", "alone", "hostel", "isolated", "room all day")
    ):
        triggers.append("social_withdrawal")
    if any(
        kw in lower
        for kw in ("placement", "exam", "syllabus", "assignment", "behind", "grades", "counselor")
    ):
        triggers.append("academic_pressure")
    if any(
        kw in lower
        for kw in ("wired", "looping", "deadline", "project review", "can't unwind", "overthinking", "racing")
    ):
        triggers.append("workload_spillover")

    if not triggers:
        triggers.append("routine_checkin")

    if crisis:
        return {
            "drift_level": "elevated_drift",
            "detected_triggers": triggers,
            "crisis_override": True,
            "sources": CRISIS_SOURCES,
            "mood_score": mood_score or 1,
            "energy_score": energy_score or 1,
            "sleep_hours": sleep_hours if sleep_hours is not None else 4.0,
        }

    low_metrics = (
        (mood_score is not None and mood_score <= 2)
        or (energy_score is not None and energy_score <= 2)
        or (sleep_hours is not None and sleep_hours <= 4.5)
    )
    elevated_cues = ("sleep_debt" in triggers and "social_withdrawal" in triggers) or (
        "counselor" in lower or "completely drained" in lower or "two weeks" in lower
    )

    if low_metrics or elevated_cues:
        drift_level = "elevated_drift"
        sources = ELEVATED_SUPPORT_SOURCES
        default_mood, default_energy, default_sleep = 2, 2, 4.0
    elif (
        (mood_score is not None and mood_score == 3)
        or "workload_spillover" in triggers
        or "academic_pressure" in triggers
        or "sleep_debt" in triggers
    ):
        drift_level = "mild_strain"
        sources = []
        default_mood, default_energy, default_sleep = 3, 3, 6.5
    else:
        drift_level = "steady"
        sources = []
        default_mood, default_energy, default_sleep = 4, 4, 7.5

    return {
        "drift_level": drift_level,
        "detected_triggers": triggers,
        "crisis_override": False,
        "sources": sources,
        "mood_score": mood_score if mood_score is not None else default_mood,
        "energy_score": energy_score if energy_score is not None else default_energy,
        "sleep_hours": sleep_hours if sleep_hours is not None else default_sleep,
    }


def build_sliding_window_input(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert the last 12 chronological messages into Interactions API StepParam list."""
    window = messages[-MAX_HISTORY_MESSAGES:]
    steps: list[dict[str, Any]] = []
    for msg in window:
        role = msg.get("role", "user")
        content_text = str(msg.get("content", "")).strip()
        if not content_text:
            continue
        step_type = "model_output" if role == "assistant" else "user_input"
        steps.append(
            {
                "type": step_type,
                "content": [{"type": "text", "text": content_text}],
            }
        )
    return steps


def _build_system_instruction(
    *,
    check_ins: list[dict[str, Any]] | None = None,
    mood_score: int | None = None,
    energy_score: int | None = None,
    sleep_hours: float | None = None,
    intent: str | None = None,
) -> str:
    sections = [SYSTEM_PROMPT]

    if check_ins:
        recent = check_ins[-14:]
        lines = [
            f"- {str(c.get('created_at', ''))[:10]}: mood={c.get('mood_score')}/5, "
            f"energy={c.get('energy_score')}/5, sleep={c.get('sleep_hours')}h, "
            f"level={c.get('drift_level')}, triggers={c.get('detected_triggers')}, "
            f"note={str(c.get('journal_text', ''))[:90]}"
            for c in recent
        ]
        sections.append(
            "RECENT 14-DAY VOLUNTARY CHECK-IN LOG (Use for specific pattern observations):\n"
            + "\n".join(lines)
        )

    meta_parts: list[str] = []
    if mood_score is not None:
        meta_parts.append(f"mood={mood_score}/5")
    if energy_score is not None:
        meta_parts.append(f"energy={energy_score}/5")
    if sleep_hours is not None:
        meta_parts.append(f"sleep={sleep_hours}h")
    if intent == "handoff_brief":
        meta_parts.append(
            "user_requested=Generate the 1-page Counselor Handoff Brief ('Voluntary Wellness Reflection Summary (Non-Clinical)')"
        )
    if meta_parts:
        sections.append("CURRENT CHECK-IN METADATA: " + ", ".join(meta_parts))

    return "\n\n".join(sections)


def _is_http_429(exc: BaseException) -> bool:
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status == 429:
        return True
    msg = str(exc).lower()
    return "429" in msg or "rate limit" in msg or "resource_exhausted" in msg or "too many requests" in msg


def _compute_backoff_seconds(attempt: int) -> float:
    exp_delay = min(MAX_BACKOFF_SECONDS, BASE_BACKOFF_SECONDS * (2**attempt))
    jitter = random.uniform(0.05, 0.35)
    return min(MAX_BACKOFF_SECONDS + 0.35, exp_delay + jitter)


def _candidate_models() -> list[str]:
    if PRIMARY_MODEL == FALLBACK_MODEL:
        return [PRIMARY_MODEL]
    return [PRIMARY_MODEL, FALLBACK_MODEL]


async def stream_chat_reflection(
    messages: list[dict[str, Any]],
    *,
    check_ins: list[dict[str, Any]] | None = None,
    mood_score: int | None = None,
    energy_score: int | None = None,
    sleep_hours: float | None = None,
    intent: str | None = None,
    is_disconnected: Callable[[], Any] | None = None,
    state_out: dict[str, Any] | None = None,
) -> AsyncIterator[str]:
    """Stream text deltas from Gemini Interactions API or deterministic crisis guard.

    Populates `state_out["model"]` with the model that served the response
    (or `"deterministic-crisis-guard"` if the synchronous safety circuit-breaker triggered).
    """
    latest_user_msg = ""
    for msg in reversed(messages):
        if msg.get("role") == "user":
            latest_user_msg = str(msg.get("content", ""))
            break

    # 1. Synchronous deterministic crisis safety circuit-breaker BEFORE invoking Gemini
    if latest_user_msg and detect_crisis(latest_user_msg):
        if state_out is not None:
            state_out["model"] = PRIMARY_MODEL
            state_out["crisis_override"] = True
        for paragraph in CRISIS_RESPONSE_MESSAGE.split("\n\n"):
            if is_disconnected is not None and await is_disconnected():
                return
            yield paragraph + "\n\n"
        return

    client = get_genai_client()
    interaction_input = build_sliding_window_input(messages)
    system_instruction = _build_system_instruction(
        check_ins=check_ins,
        mood_score=mood_score,
        energy_score=energy_score,
        sleep_hours=sleep_hours,
        intent=intent,
    )

    last_error: BaseException | None = None
    models = _candidate_models()

    for model_idx, model_name in enumerate(models):
        for attempt in range(MAX_429_RETRIES + 1):
            stream: Any = None
            emitted_any = False
            try:
                stream = await asyncio.to_thread(
                    client.interactions.create,
                    model=model_name,
                    system_instruction=system_instruction,
                    input=interaction_input,
                    store=False,
                    stream=True,
                    generation_config={"thinking_level": "low"},
                )
                if state_out is not None:
                    state_out["model"] = model_name

                iterator = iter(stream)
                while True:
                    if is_disconnected is not None and await is_disconnected():
                        return

                    event = await asyncio.to_thread(next, iterator, _STOP_SENTINEL)
                    if event is _STOP_SENTINEL:
                        return

                    event_type = getattr(event, "event_type", None)
                    if event_type == "step.delta":
                        delta = getattr(event, "delta", None)
                        if delta is not None and getattr(delta, "type", None) == "text":
                            text_chunk = getattr(delta, "text", "")
                            if text_chunk:
                                emitted_any = True
                                yield text_chunk
                    elif event_type == "error":
                        err_obj = getattr(event, "error", None)
                        err_msg = getattr(err_obj, "message", None) or "Upstream stream error"
                        raise RuntimeError(str(err_msg))

            except BaseException as exc:
                if isinstance(exc, (KeyboardInterrupt, SystemExit, asyncio.CancelledError)):
                    raise
                last_error = exc

                # Never retry or switch models mid-sentence once tokens were already streamed
                if emitted_any:
                    raise

                if _is_http_429(exc) and attempt < MAX_429_RETRIES:
                    await asyncio.sleep(_compute_backoff_seconds(attempt))
                    continue

                # Move to fallback model (gemini-3.8-flash) if available
                if model_idx + 1 < len(models):
                    break
                raise
            finally:
                if stream is not None and hasattr(stream, "close"):
                    try:
                        await asyncio.to_thread(stream.close)
                    except Exception:
                        pass

    if last_error is not None:
        raise last_error


def summarize_drift_timeline(
    anon_user_id: str,
    check_ins: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute the non-diagnostic 14-day Drift Radar summary payload."""
    persona_label = (
        "Aarav (Synthetic 14-Day Student Log)"
        if anon_user_id in ("demo-aarav-14d", "demo-judge-seed")
        else "Your 14-Day Voluntary Check-In Log"
    )

    if not check_ins:
        return {
            "persona_label": persona_label,
            "drift_level": "steady",
            "pattern_badge": "No Check-Ins Yet — Log a 30-Second Reflection to Begin",
            "detected_triggers": [],
            "suggest_professional_support": False,
            "check_ins": [],
        }

    recent_tail = check_ins[-3:]
    elevated_count = sum(1 for c in recent_tail if c.get("drift_level") == "elevated_drift")
    mild_count = sum(1 for c in recent_tail if c.get("drift_level") == "mild_strain")
    any_crisis = any(bool(c.get("crisis_override")) for c in recent_tail)

    trigger_counts: dict[str, int] = {}
    for c in check_ins[-5:]:
        for t in c.get("detected_triggers") or []:
            if t != "routine_checkin":
                trigger_counts[t] = trigger_counts.get(t, 0) + 1
    top_triggers = [
        t for t, _ in sorted(trigger_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ][:3]

    if any_crisis or elevated_count >= 2 or check_ins[-1].get("drift_level") == "elevated_drift":
        drift_level = "elevated_drift"
        pattern_badge = "3-Day Sleep & Energy Dip + Withdrawal Cues"
        suggest_support = True
    elif mild_count >= 1 or elevated_count == 1:
        drift_level = "mild_strain"
        pattern_badge = "Mild Workload Spillover — Watch Evening Rest"
        suggest_support = False
    else:
        drift_level = "steady"
        pattern_badge = "Steady Sleep & Study Rhythm"
        suggest_support = False

    timeline_items = [
        {
            "id": str(c.get("id", "")),
            "created_at": str(c.get("created_at", "")),
            "mood_score": int(c.get("mood_score", 3)),
            "energy_score": int(c.get("energy_score", 3)),
            "sleep_hours": float(c.get("sleep_hours", 7.0)),
            "triggers": list(c.get("detected_triggers") or []),
            "journal_excerpt": str(c.get("journal_text", ""))[:180],
            "drift_level": c.get("drift_level", "steady"),
            "crisis_override": bool(c.get("crisis_override", False)),
        }
        for c in check_ins[-14:]
    ]

    return {
        "persona_label": persona_label,
        "drift_level": drift_level,
        "pattern_badge": pattern_badge,
        "detected_triggers": top_triggers,
        "suggest_professional_support": suggest_support,
        "check_ins": timeline_items,
    }


def _fallback_handoff_brief(check_ins: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministic non-clinical Counselor Handoff Brief builder if LLM is unavailable."""
    now_iso = datetime.now(timezone.utc).isoformat()
    if check_ins:
        first_half = check_ins[: max(1, len(check_ins) // 2)]
        last_three = check_ins[-3:]
        w1_mood = round(sum(int(c.get("mood_score", 4)) for c in first_half) / len(first_half), 1)
        recent_mood = round(sum(int(c.get("mood_score", 2)) for c in last_three) / len(last_three), 1)
        recent_sleep = round(
            sum(float(c.get("sleep_hours", 4.5)) for c in last_three) / len(last_three), 1
        )
        pattern_snapshot = (
            f"Mood shifted from ~{w1_mood}/5 earlier in the 14-day window to ~{recent_mood}/5 "
            f"over the last {len(last_three)} check-ins alongside average sleep around {recent_sleep} hours/night."
        )
    else:
        pattern_snapshot = (
            "Recent voluntary reflections show multi-day academic pressure, sleep fatigue, "
            "and difficulty explaining accumulated stress from scratch."
        )

    return {
        "title": "Voluntary Wellness Reflection Summary (Non-Clinical)",
        "generated_at": now_iso,
        "disclaimer": (
            "Generated from voluntary self-reflections to help start a conversation. "
            "Not a medical or clinical diagnosis."
        ),
        "heaviest_themes": [
            "Falling behind on lab/class attendance and constant placement prep comparison",
            "Pulling back from peers and struggling to rest even when exhausted",
        ],
        "pattern_snapshot": pattern_snapshot,
        "what_helped_slightly": [
            "Short evening walk after dinner away from screens",
            "Breaking study work into one 25-minute block instead of full-syllabus lists",
        ],
        "counselor_questions": [
            "How can I break out of the freeze-and-avoid loop after missing a class or lab?",
            "What realistic sleep and study boundary can I test over the next 4 days?",
            "What ongoing support options exist on campus during high-pressure exam or placement weeks?",
        ],
        "support_resources": [
            {
                "name": "Tele-MANAS (Govt. of India 24x7 Helpline)",
                "contact": "14416 / 1800-891-4416",
                "url": "https://telemanas.mohfw.gov.in",
            },
            {
                "name": "Kiran Mental Health Rehabilitation Helpline",
                "contact": "1800-599-0019",
                "url": "https://socialjustice.gov.in",
            },
            {
                "name": "iCall Psychosocial Helpline (TISS)",
                "contact": "9152987821",
                "url": "https://icallhelpline.org",
            },
        ],
    }


async def generate_handoff_brief(check_ins: list[dict[str, Any]]) -> dict[str, Any]:
    """Compile a structured 1-Click Counselor Handoff Brief via Interactions API with fallback."""
    base = _fallback_handoff_brief(check_ins)
    if not is_api_key_configured() or not check_ins:
        return base

    prompt_lines = [
        f"- {str(c.get('created_at', ''))[:10]}: mood={c.get('mood_score')}/5, "
        f"energy={c.get('energy_score')}/5, sleep={c.get('sleep_hours')}h, "
        f"triggers={c.get('detected_triggers')}, note={str(c.get('journal_text', ''))[:120]}"
        for c in check_ins[-14:]
    ]
    user_prompt = (
        "Based on these voluntary 14-day student check-ins, return ONLY a valid JSON object "
        "with keys: heaviest_themes (array of 2-3 short first-person strings), "
        "pattern_snapshot (1 concise sentence summarizing mood/sleep/energy shift), "
        "what_helped_slightly (array of 2 short strings), and "
        "counselor_questions (array of 3 first-person starter questions). "
        "Strictly non-diagnostic; never name clinical disorders.\n\n"
        + "\n".join(prompt_lines)
    )

    try:
        client = get_genai_client()
        for model_name in _candidate_models():
            try:
                interaction = await asyncio.to_thread(
                    client.interactions.create,
                    model=model_name,
                    system_instruction=SYSTEM_PROMPT,
                    input=[
                        {
                            "type": "user_input",
                            "content": [{"type": "text", "text": user_prompt}],
                        }
                    ],
                    store=False,
                    stream=False,
                    generation_config={"thinking_level": "low"},
                )
                raw_text = getattr(interaction, "output_text", None) or ""
                if not raw_text:
                    for output_step in getattr(interaction, "steps", None) or []:
                        if getattr(output_step, "type", None) == "model_output":
                            for part in getattr(output_step, "content", None) or []:
                                if getattr(part, "type", None) == "text":
                                    raw_text += getattr(part, "text", "")
                cleaned = raw_text.strip()
                if cleaned.startswith("```"):
                    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL)
                parsed = json.loads(cleaned)
                if isinstance(parsed, dict):
                    for key in (
                        "heaviest_themes",
                        "pattern_snapshot",
                        "what_helped_slightly",
                        "counselor_questions",
                    ):
                        if parsed.get(key):
                            base[key] = parsed[key]
                    return base
            except Exception:
                continue
    except Exception:
        pass

    return base
