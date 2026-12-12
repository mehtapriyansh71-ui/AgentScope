# AgentScope — Agent Run Monitor & Evaluation Dashboard

AgentScope is a web-based AI-agent observability and evaluation platform built with **React 19 + Vite**, **FastAPI**, **SQLAlchemy**, and **SQLite**. It provides a shared execution, trace-monitoring, and rubric evaluation pipeline for built-in and user-configured agents.

---

## Key Features

- **Built-in Agent Profiles (`DEMO` mode by default):** **GPT Agent**, **Claude Agent**, and **Gemini Agent** execute locally using deterministic handlers, a safe AST arithmetic parser (`backend/app/utils/calculator.py`), and topic-specific local knowledge routing (`knowledge_lookup`, `incident_kb`), clearly labelled `DEMO`.
- **Extensible Agent Registry (`Add Agent`):** Add, edit, test, enable/disable, or archive custom Demo or Live agents (`OpenAI`, `Anthropic`, `Google Gemini`, or `Custom OpenAI-compatible`). Archiving preserves all historical runs and traces.
- **Execution Lifecycle, Snapshots & Trace Events:**
  - Captures non-secret agent configuration, evaluation profile, and test-case snapshots at run creation so later edits never rewrite historical run semantics.
  - Uses atomic `QUEUED → RUNNING → SUCCESS | FAILED | CANCELLED` state transitions, measured elapsed durations (`time.perf_counter()`), paired `span_id` tracking on tool start/end events, and startup recovery (`WORKER_INTERRUPTED`) for any interrupted in-process runs.
  - Never fabricates token counts (`null` / `Not reported` in DEMO mode).
- **Evaluation Lab (`Standard Agent Quality v1`):**
  - Weighted rubric across **Correctness (40%)**, **Relevance (20%, heuristic)**, **Task completion (20%, structured checks)**, **Tool usage (10%, verified from persisted successful trace events)**, and **Response quality (10%, formatting/non-leakage heuristic)**.
  - Boundary- and negation-aware fact matching separates matched, missing, and contradicted facts.
  - Automatic `N/A` weight renormalisation, `evaluation_mode` (`Reference-based` vs `Needs review`) enforcement, and manual human rubric review with preserved evaluation history (`is_latest`).
- **Multi-Agent Comparison & Analytics:** Run 2–5 independent agents on a shared task/test case under one `comparison_id` and common evaluation profile, with `null`-safe charts (pending/unavailable values are never plotted as `0`).

---

## Prerequisites

- **Python** 3.11+ (tested on Python 3.13)
- **Node.js** 20+ and **npm** (tested on Node v24 / npm 11)

---

## Setup & Startup

### 1. Environment Variables (Optional for Demo Mode)

Copy `.env.example` to `.env` only if configuring optional Live provider credentials or custom endpoint settings:

```powershell
copy .env.example .env
```

Available environment variables:
- `APP_ENV` — `development` (default) or `production`
- `DATABASE_URL` — defaults to `sqlite:///./agentscope.db`
- `CORS_ORIGINS` — explicit comma-separated origins (defaults to `http://localhost:5173,http://127.0.0.1:5173`)
- `ALLOW_LOCAL_CUSTOM_ENDPOINTS` — `false` by default; set `true` only if testing a trusted local OpenAI-compatible server on localhost/LAN
- `AGENTSCOPE_ENCRYPTION_KEY` — optional Fernet key for encrypting per-agent API keys saved via the UI
- `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GOOGLE_API_KEY`, `CUSTOM_LLM_API_KEY` — optional backend-only provider credentials

> **Security note:** Never commit `.env`, API keys, or SQLite `.db` / `-wal` / `-shm` files. Secrets are never returned by GET endpoints or stored in browser storage. Custom OpenAI-compatible URLs are validated against SSRF and embedded-credential risks.

### 2. Start the Backend (FastAPI)

On startup, `init_db_and_seed()` automatically creates missing tables, runs idempotent SQLite column migrations (`backend/app/database/migrations.py`) without deleting existing data, seeds defaults if missing, and marks any interrupted `QUEUED`/`RUNNING` rows as `WORKER_INTERRUPTED`.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

- API base URL: `http://127.0.0.1:8000/api`
- Interactive Swagger docs: `http://127.0.0.1:8000/docs`

### 3. Start the Frontend (React + Vite)

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

- Dashboard URL: `http://localhost:5173` (Vite proxies `/api` requests to `http://127.0.0.1:8000`).

---

## Demo vs Live Mode & Known MVP Limitations

- **DEMO mode:** Uses deterministic local handlers (`backend/app/agents/demo.py`), safe AST arithmetic (`backend/app/utils/calculator.py`), and topic-specific local knowledge (`return_policy`, `api_outage_runbook`, `database_outage_runbook`, `observability_guide`). Outputs are always tagged `DEMO`, timings reflect local demo execution (not LLM inference latency), and token counts remain `null` (`Not reported`). Include `[simulate-error]` (or click **Insert Error Test** on the Run Agent page) to demonstrate failed-run error trace preservation.
- **LIVE mode:** Optional. Sends requests to `openai`, `anthropic`, `google`, or a trusted `custom` OpenAI-compatible endpoint using the exact `model_id` and backend credential. Missing credentials fail transparently (`MISSING_CREDENTIALS`) and never fall back to Demo mode.
- **Single-process execution queue:** Background task execution uses FastAPI `BackgroundTasks` in-process. This is intended for single-process college/local demonstrations, not a durable distributed worker queue; interrupted runs after a hard shutdown are automatically reconciled as `WORKER_INTERRUPTED` on next startup.

---

## Running Tests & Quality Checks

### Backend (Ruff + Pytest)

```powershell
cd backend
.\.venv\Scripts\python.exe -m ruff check app tests
.\.venv\Scripts\python.exe -m pytest -v
```

### Frontend (Oxlint + Vite Build)

```powershell
cd frontend
npm run lint
npm run build
```
