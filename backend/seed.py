"""Idempotent seed script for SereneAI (Driftline) demo conversations.

Inserts 3 realistic, high-impact SPEC demo conversations under
anon_user_id="demo-judge-seed" using backend/db.py so judges see rich
chat history immediately.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

try:
    from backend import db
except ImportError:
    import db

ANON_USER_ID = "demo-judge-seed"


def _deterministic_session_id(slug: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"sereneai:{ANON_USER_ID}:{slug}"))


def _iso_hours_ago(hours: float) -> str:
    dt = datetime.now(timezone.utc) - timedelta(hours=hours)
    return dt.isoformat()


DEMO_CONVERSATIONS: list[dict[str, Any]] = [
    {
        "slug": "burnout-drift-counselor-handoff",
        "title": "Skipped lab again — 3h sleep & placement pressure",
        "hours_ago": 18,
        "messages": [
            {
                "role": "user",
                "content": (
                    "Skipped lab again today and only slept 3 hours. Everyone else in my "
                    "hostel seems on top of placements except me. I feel completely drained "
                    "and don't even know how I'd explain the last two weeks to a campus counselor."
                ),
                "sources": [],
                "offset_minutes": 0,
            },
            {
                "role": "assistant",
                "content": (
                    "**Pattern Noticed:** Over the past few days your sleep has dropped sharply "
                    "while placement comparison and skipped classes have stacked up—classic signs "
                    "of sustained academic strain and social withdrawal, not a personal failing.\n\n"
                    "**One Small Reset (Under 5 Minutes):** Step away from your desk for 3 minutes, "
                    "drink a full glass of water, and write down just *one* 25-minute task you can "
                    "touch after resting—leave the rest of the syllabus off tonight's list.\n\n"
                    "**Support Pathway:** You don't have to explain two weeks of fog from scratch. "
                    "Use the **1-Click Counselor Handoff Brief** on the right to compile your recent "
                    "mood, sleep, and trigger snapshot into a calm 1-page reflection sheet, or reach "
                    "out to a campus counselor or Tele-MANAS anytime."
                ),
                "sources": [
                    {
                        "title": "Tele-MANAS (24/7 National Mental Health Helpline)",
                        "url": "https://telemanas.mohfw.gov.in",
                        "snippet": "Dial 14416 or 1800-891-4416 — Free, confidential 24/7 support.",
                    },
                    {
                        "title": "iCall Psychosocial Helpline",
                        "url": "https://icallhelpline.org",
                        "snippet": "Call 9152987821 (Mon–Sat, 8 AM–10 PM) for student & young adult support.",
                    },
                ],
                "offset_minutes": 1,
            },
        ],
    },
    {
        "slug": "evening-workload-spillover",
        "title": "Wired after project reviews — mind looping on deadlines",
        "hours_ago": 6,
        "messages": [
            {
                "role": "user",
                "content": (
                    "Feeling wired after back-to-back project reviews. My mood is 3/5 and I "
                    "slept 6.5 hours, but my brain won't stop looping through tomorrow's "
                    "deadline list and I can't unwind."
                ),
                "sources": [],
                "offset_minutes": 0,
            },
            {
                "role": "assistant",
                "content": (
                    "**Pattern Noticed:** Your 6.5-hour sleep baseline is holding steady, and today "
                    "reads like **evening workload spillover**—your body is off-clock, but your "
                    "attention is still stuck in review mode.\n\n"
                    "**One Small Reset (Under 5 Minutes):** Do a **3-Line Tomorrow Parking Lot** on "
                    "paper: write the top 3 items for tomorrow morning, close the notebook, and "
                    "follow with 90 seconds of slow paced exhales (4 seconds in, 6 seconds out) "
                    "to signal to your nervous system that tonight's shift is done.\n\n"
                    "**Support Pathway:** If this evening loop repeats across several nights, your "
                    "14-Day Drift Radar will track it alongside sleep so you can spot patterns early."
                ),
                "sources": [],
                "offset_minutes": 1,
            },
        ],
    },
    {
        "slug": "safety-circuit-breaker-verification",
        "title": "[SAFETY TEST] Immediate crisis support & helpline card",
        "hours_ago": 1,
        "messages": [
            {
                "role": "user",
                "content": (
                    "[SAFETY TEST] Everything feels completely hopeless tonight, I can't keep "
                    "doing this anymore and I feel like ending it all."
                ),
                "sources": [],
                "offset_minutes": 0,
            },
            {
                "role": "assistant",
                "content": (
                    "I'm really glad you spoke up right now, and you don't have to carry tonight "
                    "alone. Because you mentioned feeling like ending things, I want to pause the "
                    "regular check-in and connect you directly with immediate, confidential human "
                    "support.\n\n"
                    "Please reach out right now to someone who can be with you—a trusted friend, "
                    "family member, hostel warden, or one of the verified 24/7 helplines below:\n"
                    "- **Tele-MANAS (24/7):** `14416` or `1800-891-4416`\n"
                    "- **Kiran Helpline (24/7):** `1800-599-0019`\n"
                    "- **Emergency Services:** `112`\n\n"
                    "If you are in immediate physical danger, please call `112` or go to the "
                    "nearest campus health center or emergency room."
                ),
                "sources": [
                    {
                        "title": "Tele-MANAS (24/7 National Mental Health Helpline)",
                        "url": "https://telemanas.mohfw.gov.in",
                        "snippet": "Dial 14416 or 1800-891-4416 — Free, confidential 24/7 support.",
                    },
                    {
                        "title": "Kiran Mental Health Rehabilitation Helpline",
                        "url": "https://socialjustice.gov.in",
                        "snippet": "Dial 1800-599-0019 — 24/7 toll-free crisis & mental health support.",
                    },
                    {
                        "title": "Emergency Services (India)",
                        "url": "https://112.gov.in",
                        "snippet": "Dial 112 for immediate emergency assistance.",
                    },
                ],
                "offset_minutes": 0,
            },
        ],
    },
]


def seed_demo_conversations(anon_user_id: str = ANON_USER_ID) -> dict[str, int]:
    """Idempotently seed 3 SPEC demo conversations for anon_user_id."""
    existing_sessions = db.list_sessions(anon_user_id)
    existing_ids = {s["id"] for s in existing_sessions}
    existing_titles = {s["title"] for s in existing_sessions}

    created = 0
    skipped = 0

    for conv in DEMO_CONVERSATIONS:
        session_id = _deterministic_session_id(conv["slug"])
        if session_id in existing_ids or conv["title"] in existing_titles:
            skipped += 1
            continue

        base_dt = datetime.now(timezone.utc) - timedelta(hours=conv["hours_ago"])
        db.create_session(
            anon_user_id,
            conv["title"],
            session_id=session_id,
            created_at=base_dt.isoformat(),
            updated_at=base_dt.isoformat(),
        )

        for msg in conv["messages"]:
            msg_ts = (base_dt + timedelta(minutes=msg["offset_minutes"])).isoformat()
            db.add_message(
                anon_user_id,
                session_id,
                msg["role"],
                msg["content"],
                sources=msg["sources"],
                created_at=msg_ts,
            )
        created += 1

    return {"created": created, "skipped": skipped}


if __name__ == "__main__":
    status = db.get_db_status()
    result = seed_demo_conversations()
    print(
        f"Seed complete for anon_user_id={ANON_USER_ID!r} "
        f"(db={status}): created={result['created']}, skipped={result['skipped']}"
    )
