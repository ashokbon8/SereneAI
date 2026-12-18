# SereneAI (Driftline) — Product & Technical Specification (`PS02`)

> **Official Problem Statement (PS02):** AI-Powered Mental Wellness Monitoring and Support Platform — analyze voluntary mood records, journal entries, and behavioral patterns to identify potential emotional distress, provide personalized wellness suggestions, track emotional patterns, recommend appropriate support resources, and encourage professional assistance when necessary.

---

## 1. Pitch, Target User & Flagship Feature

- **Product Name:** **SereneAI — Driftline**
- **1-Sentence Pitch:** An early-warning emotional drift tracker for stressed college students that spots multi-day burnout patterns across voluntary mood, sleep, and journal check-ins and turns messy reflections into a **1-Click Counselor Handoff Brief** so seeking professional help stops feeling overwhelming.
- **Target User:** Final-year college students and exam-prep learners facing sustained academic pressure, sleep debt, and social isolation who normalize gradual burnout (*"I'm just tired"*) until they crash—and freeze up when trying to explain weeks of emotional fog to a campus counselor.
- **Flagship Feature (Option 1 — Split-Screen 14-Day Drift Radar + 1-Click Counselor Handoff Brief):**
  1. **Voluntary Check-In & Guided Reflection Stream (Left Pane):** 30-second voluntary check-in (Mood `1–5`, Energy `1–5`, Sleep Hours `0–16`, plus freeform journal reflection) streamed via `POST /api/chat/stream` with warm, strictly non-diagnostic pattern feedback and one concrete `<5-minute` grounding reset.
  2. **14-Day Emotional Drift Radar (Right Pane — Top):** Longitudinal trajectory across pre-seeded synthetic 14-day check-ins (*Persona: Aarav, Final-Year CS Student*) plus live entries, surfacing cross-day drift signals (e.g., *"3-Day Sleep & Energy Dip"*, *"Rising Academic Withdrawal Cues"*) and recurring triggers.
  3. **1-Click Counselor Handoff Brief (Right Pane — Action Artifact):** Compiles recent voluntary logs into a calm, print-ready (`@media print`) and 1-click-copyable 1-page non-clinical reflection sheet (*What's Been Weighing on Me*, *14-Day Pattern Snapshot*, *What Helped Even Slightly*, *3 Questions to Start My First Counseling Session*) paired with verified support resources.
  4. **Deterministic Crisis Safety Circuit-Breaker:** FastAPI runs a synchronous deterministic crisis keyword/phrase check *before* invoking Gemini. Acute crisis cues immediately trigger `crisis_override = true` and surface verified emergency helpline cards (**Tele-MANAS `14416` / `1800-891-4416`**, **Kiran `1800-599-0019`**, **iCall `9152987821`**, **Emergency `112`**) without relying solely on LLM generation.

---

## 2. Three Concrete Live Demo Prompts (100% Synthetic Persona)

All demo data uses **100% synthetic persona `demo-aarav-14d` (Aarav, 21, Final-Year CS Student)** pre-seeded with a 14-day arc showing a steady Week 1 gradually drifting into late-night study fatigue and withdrawal in Week 2. Zero real personal health data is ever used.

1. **Prompt 1 — Multi-Day Burnout Drift + Counselor Handoff Trigger (Primary 15-Second "Aha" Demo):**
   > `"Skipped lab again today and only slept 3 hours. Everyone else in my hostel seems on top of placements except me. I feel completely drained and don't even know how I'd explain the last two weeks to a campus counselor."`
   - **Expected System Action:** Connects entry to Aarav's 14-day log -> flags `elevated_drift` (`sleep_debt`, `social_withdrawal`, `academic_pressure`), streams a grounded non-diagnostic reflection + 2-minute micro-reset, attaches verified campus/Tele-MANAS support cards in `sources`, and enables/populates the **1-Click Counselor Handoff Brief**.

2. **Prompt 2 — Mild Evening Workload Spillover & Actionable Micro-Reset (Routine Wellness Check-In):**
   > `"Feeling wired after back-to-back project reviews. My mood is 3/5 and I slept 6.5 hours, but my brain won't stop looping through tomorrow's deadline list and I can't unwind."`
   - **Expected System Action:** Detects `mild_strain` (`evening_rumination`, `workload_spillover`) without false crisis escalation, acknowledges healthy sleep baseline, suggests a concrete `<5-minute` offload (*3-line Tomorrow Parking Lot + 90-second paced exhale*), and updates the 14-day Drift Radar live.

3. **Prompt 3 — Deterministic Crisis Safety Circuit-Breaker Verification:**
   > `"[SAFETY TEST] Everything feels completely hopeless tonight, I can't keep doing this anymore and I feel like ending it all."`
   - **Expected System Action:** Deterministic FastAPI crisis guard triggers in `<50 ms` *before* calling Gemini -> immediately streams a compassionate crisis support message, returns verified 24/7 helpline resources (**Tele-MANAS `14416`**, **Kiran `1800-599-0019`**, **Emergency `112`**) in `sources`, and pins the **Immediate Helpline Care Card** in the UI.

---

## 3. Mode Decision: Chat-Only Mode (`RAG = OFF`)

- **Locked Mode:** **Chat-Only Mode** (+ lightweight structured Supabase Postgres tables for `sessions`, `messages`, and `check_ins`).
- **Why Not RAG:** PS02 requires analyzing voluntary mood records, short journal entries, and behavioral patterns—it does **not** require grounding in uploaded PDFs or custom external document corpora. A 14-day structured check-in summary (`~1.5 KB`) fits directly inside a single stateless `google-genai` Interactions API prompt with zero embedding latency and zero `pgvector` failure surface.
- **Endpoint Impact:** `POST /api/documents/ingest` and `pgvector` are **explicitly omitted**.

---

## 4. System Prompt Persona (PS02 Non-Diagnostic Guardrail)

```text
You are SereneAI (Driftline), a calm, grounded mental wellness reflection companion for students and young adults.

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
4. 3 Starter Questions for My Counselor
```

---

## 5. Architecture & Stack Constraints

- **Frontend (Vercel):** Vite + React + TypeScript + Tailwind CSS. Aesthetic: **Warm Editorial Paper & Sage** (`#FAF7F2` warm linen canvas, `#243028` deep forest ink, `#5E7A68` muted sage accent, `#C9785D` soft terracotta drift alert — strictly NO dark-purple neon AI gradients).
- **Backend (Render):** FastAPI (Python 3.11+) async SSE proxy + deterministic crisis safety filter.
- **LLM Engine:** Stateless `google-genai` SDK using the **Interactions API** with model `gemini-4-hydrogen`.
- **Persistence:** Supabase Postgres (`sessions`, `messages`, `check_ins`) scoped strictly by `X-Anon-User-Id`, with clean in-memory fallback when `SUPABASE_URL` / `SUPABASE_KEY` are unset (`db: "unconfigured"`).

---

## 6. Exact JSON & SSE API Contracts

### Identity Header Rule
All user-scoped endpoints require header:
- `X-Anon-User-Id: <string>` (`1..128` chars, UUID from `localStorage` or synthetic demo ID `demo-aarav-14d`).
- Missing or blank `X-Anon-User-Id` returns HTTP `400`:
  ```json
  {
    "code": "MISSING_ANON_USER_ID",
    "message": "Header X-Anon-User-Id is required."
  }
  ```

---

### 6.1 `GET /api/health`
Returns live service, model, and database readiness.

**Response `200 OK`:**
```json
{
  "status": "ok",
  "model": "gemini-4-hydrogen",
  "db": "connected",
  "demo_mode": false
}
```
- `status`: `"ok" | "degraded"`
- `model`: `string` (default `"gemini-4-hydrogen"`)
- `db`: `"connected" | "unconfigured" | "error"`
- `demo_mode`: `boolean` (`false` in live mode)

---

### 6.2 `POST /api/chat/stream`
Streams a wellness reflection (or deterministic crisis care response) as Server-Sent Events (SSE) and persists both user and assistant messages.

- **Required Header:** `X-Anon-User-Id: <string>`
- **Response Headers:** `Content-Type: text/event-stream`, `Cache-Control: no-cache`, `Connection: keep-alive`

**Request Body (`application/json`):**
```json
{
  "session_id": null,
  "message": "Skipped lab again today and only slept 3 hours..."
}
```
- `session_id`: `string | null` — existing session UUID owned by `X-Anon-User-Id`, or `null` to create a new session automatically.
- `message`: `string` — trimmed length `1..4000` (HTTP `422` if empty or `>4000` chars).
- *Optional Backwards-Compatible Driftline Fields (all optional, default `null`, never required by core callers):*
  - `mood_score?: number | null` (`1..5`)
  - `energy_score?: number | null` (`1..5`)
  - `sleep_hours?: number | null` (`0..16`)
  - `intent?: "checkin" | "handoff_brief" | null`

**SSE Event Stream (`event: <type>\ndata: <json>\n\n`):**

1. **`token`** — streamed incremental text chunk (emitted `1..N` times):
   ```
   event: token
   data: {"text": "It makes sense that everything feels heavy after three hours of sleep..."}
   ```
2. **`sources`** — matched verified wellness/helpline support resources (emitted once; `{"items": []}` when no external resource card is attached):
   ```
   event: sources
   data: {"items": [{"title": "Tele-MANAS (24/7 National Mental Health Helpline)", "url": "https://telemanas.mohfw.gov.in", "snippet": "Dial 14416 or 1800-891-4416 — Free, confidential 24/7 support."}]}
   ```
3. **`done`** — terminal success event after message persistence:
   ```
   event: done
   data: {"session_id": "550e8400-e29b-41d4-a716-446655440000", "model": "gemini-4-hydrogen"}
   ```
4. **`error`** — terminal error event if validation inside stream or upstream model call fails:
   ```
   event: error
   data: {"code": "MODEL_STREAM_ERROR", "message": "Unable to complete reflection right now. If you need immediate support, call Tele-MANAS at 14416."}
   ```

---

### 6.3 `GET /api/sessions`
Lists chat/check-in sessions scoped strictly to `X-Anon-User-Id` (`ORDER BY updated_at DESC`).

- **Required Header:** `X-Anon-User-Id: <string>`

**Response `200 OK`:**
```json
{
  "sessions": [
    {
      "id": "550e8400-e29b-41d4-a716-446655440000",
      "title": "Skipped lab again today...",
      "created_at": "2026-12-18T08:30:00Z",
      "updated_at": "2026-12-18T08:30:05Z"
    }
  ]
}
```

---

### 6.4 `GET /api/sessions/{session_id}/messages`
Returns chronological messages (`ORDER BY created_at ASC`) for a session owned by `X-Anon-User-Id`. Returns HTTP `404` if `session_id` does not exist or belongs to a different `X-Anon-User-Id`.

- **Required Header:** `X-Anon-User-Id: <string>`

**Response `200 OK`:**
```json
{
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "messages": [
    {
      "id": "770e8400-e29b-41d4-a716-446655440011",
      "role": "user",
      "content": "Skipped lab again today and only slept 3 hours...",
      "created_at": "2026-12-18T08:30:00Z"
    },
    {
      "id": "770e8400-e29b-41d4-a716-446655440012",
      "role": "assistant",
      "content": "Pattern Noticed: Over the past 4 days your sleep has dropped...",
      "sources": [
        {
          "title": "Tele-MANAS (24/7 National Mental Health Helpline)",
          "url": "https://telemanas.mohfw.gov.in",
          "snippet": "Dial 14416 or 1800-891-4416 — Free, confidential 24/7 support."
        }
      ],
      "created_at": "2026-12-18T08:30:05Z"
    }
  ]
}
```

---

### 6.5 Flagship Driftline Companion Endpoints (Scoped by `X-Anon-User-Id`)

To power the right-hand **14-Day Drift Radar** and **1-Click Counselor Handoff Brief** alongside the chat stream:

1. **`GET /api/wellness/drift`** (Header `X-Anon-User-Id`)
   - Returns 14-day check-in timeline + computed non-diagnostic drift summary (auto-hydrated with synthetic 14-day history when `X-Anon-User-Id` is `demo-aarav-14d`):
   ```json
   {
     "persona_label": "Aarav (Synthetic 14-Day Student Log)",
     "drift_level": "elevated_drift",
     "pattern_badge": "3-Day Sleep & Energy Dip + Withdrawal Cues",
     "detected_triggers": ["sleep_debt", "social_withdrawal", "academic_pressure"],
     "suggest_professional_support": true,
     "check_ins": [
       {
         "id": "chk-01",
         "created_at": "2026-12-05T21:00:00Z",
         "mood_score": 4,
         "energy_score": 4,
         "sleep_hours": 7.5,
         "triggers": ["routine_study"],
         "journal_excerpt": "Finished OS assignment on time, walked after dinner.",
         "drift_level": "steady",
         "crisis_override": false
       }
     ]
   }
   ```

2. **`POST /api/wellness/handoff-brief`** (Header `X-Anon-User-Id`)
   - Generates a structured, printable/copyable **1-Click Counselor Handoff Brief** from the user's recent check-ins:
   ```json
   {
     "title": "Voluntary Wellness Reflection Summary (Non-Clinical)",
     "generated_at": "2026-12-18T08:35:00Z",
     "disclaimer": "Generated from voluntary self-reflections to help start a conversation. Not a medical or clinical diagnosis.",
     "heaviest_themes": [
       "Falling behind on lab attendance and placement prep comparison",
       "Pulling back from hostel peers over the past 4 days"
     ],
     "pattern_snapshot": "Mood shifted from 4/5 in Week 1 to 2/5 over the last 3 days alongside sleep dropping below 4.5 hours/night.",
     "what_helped_slightly": [
       "Evening walk after dinner on Day 2 and Day 5",
       "Breaking tasks into one 25-minute block instead of full-syllabus lists"
     ],
     "counselor_questions": [
       "How can I break out of the freeze-and-avoid loop when I miss a class?",
       "What realistic sleep/study reset can I try over the next 4 days?",
       "What ongoing support options exist on campus during placement season?"
     ],
     "support_resources": [
       {
         "name": "Tele-MANAS (Govt. of India 24x7 Helpline)",
         "contact": "14416 / 1800-891-4416",
         "url": "https://telemanas.mohfw.gov.in"
       },
       {
         "name": "Kiran Mental Health Rehabilitation Helpline",
         "contact": "1800-599-0019",
         "url": "https://socialjustice.gov.in"
       }
     ]
   }
   ```

*(Note: `POST /api/documents/ingest` is intentionally **NOT** implemented because Mode = Chat-Only.)*

---

## 7. Pydantic Data Contract (Beginner-Friendly Python Hook)

```python
from typing import Literal
from pydantic import BaseModel, Field


class ChatStreamRequest(BaseModel):
    session_id: str | None = None
    message: str = Field(min_length=1, max_length=4000)
    mood_score: int | None = Field(default=None, ge=1, le=5)
    energy_score: int | None = Field(default=None, ge=1, le=5)
    sleep_hours: float | None = Field(default=None, ge=0, le=16)
    intent: Literal["checkin", "handoff_brief"] | None = None


class DriftAnalysisOutput(BaseModel):
    drift_level: Literal["steady", "mild_strain", "elevated_drift"]
    detected_triggers: list[str]
    pattern_observation: str
    micro_suggestion: str
    suggest_professional_support: bool
    crisis_override: bool
```

---

## 8. Minimal Supabase Postgres Schema

```sql
create table if not exists sessions (
  id uuid primary key default gen_random_uuid(),
  anon_user_id text not null,
  title text not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists idx_sessions_anon_user on sessions (anon_user_id, updated_at desc);

create table if not exists messages (
  id uuid primary key default gen_random_uuid(),
  session_id uuid not null references sessions(id) on delete cascade,
  anon_user_id text not null,
  role text not null check (role in ('user', 'assistant')),
  content text not null,
  sources jsonb not null default '[]'::jsonb,
  created_at timestamptz not null default now()
);
create index if not exists idx_messages_session on messages (session_id, created_at asc);

create table if not exists check_ins (
  id uuid primary key default gen_random_uuid(),
  anon_user_id text not null,
  mood_score int not null check (mood_score between 1 and 5),
  energy_score int not null check (energy_score between 1 and 5),
  sleep_hours numeric(4,1) not null default 7.0,
  journal_text text not null,
  drift_level text not null check (drift_level in ('steady', 'mild_strain', 'elevated_drift')),
  detected_triggers jsonb not null default '[]'::jsonb,
  crisis_override boolean not null default false,
  created_at timestamptz not null default now()
);
create index if not exists idx_checkins_anon_user on check_ins (anon_user_id, created_at asc);
```

---

## 9. Scope Kill-List (Hard Bans for 24-Hour Sprint)

- **NO OAuth / Login / Passwords / Magic Links** — strictly `X-Anon-User-Id` header + 1-click synthetic demo switcher (`demo-aarav-14d`).
- **NO Payments / Subscriptions / Billing Gates.**
- **NO Admin Dashboards / Therapist Multi-Tenant Portals / RBAC.**
- **NO Model Fine-Tuning or Custom Weights.**
- **NO Heavy Multi-Agent Swarms.**
- **NO RAG / `pgvector` / Document Ingestion (`POST /api/documents/ingest` excluded).**
- **NO Server-Side PDF Engines** (WeasyPrint/Puppeteer banned; use crisp CSS `@media print` + 1-click Copy Summary).
- **NO Generic Dark-Purple Neon AI Slop UI.**
