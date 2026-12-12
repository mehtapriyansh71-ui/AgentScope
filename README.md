# AgentScope — Agent Run Monitor & Evaluation Dashboard

AgentScope is a web-based AI-agent observability and evaluation platform built with **React 19 + Vite**, **FastAPI**, **SQLAlchemy**, and **SQLite**. It provides a shared execution, trace-monitoring, and rubric evaluation pipeline for built-in and user-configured agents.

---

## Key Features

- **Built-in Agent Profiles (`DEMO` mode by default):** **GPT Agent**, **Claude Agent**, and **Gemini Agent** execute locally using deterministic handlers and internal demo tools (`knowledge_lookup`, `calculator`, `incident_kb`), clearly labelled `DEMO`.
- **Extensible Agent Registry (`Add Agent`):** Add, edit, test, enable/disable, or archive custom Demo or Live agents (`OpenAI`, `Anthropic`, `Google Gemini`, or `Custom OpenAI-compatible`). Archiving preserves all historical runs and traces.
- **Execution Lifecycle & Trace Viewer:** Asynchronous background execution (single-process FastAPI `BackgroundTasks` prototype) with unique Run IDs, ordered `trace_steps` spans (`INPUT_RECEIVED`, `AGENT_START`, `TOOL_START`, `TOOL_END`, `RETRIEVAL`, `MODEL_REQUEST`, `MODEL_RESPONSE`, `RESPONSE_GENERATION`, `EVALUATION`, `ERROR`, `RUN_COMPLETED`), duration measurement, and truthful token accounting (`Not reported` when unavailable).
- **Evaluation Lab (`Standard Agent Quality v1`):** Weighted rubric across **Correctness (40%)**, **Relevance (20%, heuristic)**, **Task completion (20%)**, **Tool usage (10%, verified from trace events)**, and **Response quality (10%, heuristic)** with automatic `N/A` weight renormalisation, `NEEDS_REVIEW` fallback for unreferenced runs, and manual human review support.
- **Multi-Agent Comparison & Analytics:** Run 2+ independent agents on a shared task/test case under a single `comparison_id` and inspect side-by-side scores, latency, and database-derived dashboard trends.

---

## Prerequisites

- **Python** 3.11+ (tested on Python 3.13)
- **Node.js** 20+ and **npm** (tested on Node v24 / npm 11)

---

## Setup & Startup

### 1. Environment Variables (Optional for Demo Mode)

Copy `.env.example` to `.env` if you want to configure live provider credentials or a Fernet key for direct encrypted per-agent keys:

```powershell
copy .env.example .env
```

Available environment variables:
- `DATABASE_URL` — defaults to `sqlite:///./agentscope.db`
- `CORS_ORIGINS` — defaults to `http://localhost:5173,http://127.0.0.1:5173`
- `AGENTSCOPE_ENCRYPTION_KEY` — optional Fernet key for encrypting per-agent API keys saved via the UI
- `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GOOGLE_API_KEY`, `CUSTOM_LLM_API_KEY` — optional backend-only provider credentials

> **Security note:** Never commit `.env` or API keys. Secrets are never returned by GET endpoints or stored in browser storage.

### 2. Start the Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

- API base URL: `http://localhost:8000/api`
- Interactive Swagger docs: `http://localhost:8000/docs`

### 3. Start the Frontend (React + Vite)

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

- Dashboard URL: `http://localhost:5173` (Vite proxies `/api` requests to `http://127.0.0.1:8000`).

---

## Demo vs Live Mode

- **DEMO mode:** Uses deterministic local handlers (`backend/app/agents/demo.py`) and local demo tools. Outputs are always tagged `DEMO`, and token counts are stored as `null` and shown as `Not reported`. To demonstrate error trace capture deterministically, include `[simulate-error]` in the task prompt (or click **Insert Error Test** on the Run Agent page).
- **LIVE mode:** Sends requests to the configured external provider (`openai`, `anthropic`, `google`, or `custom` OpenAI-compatible) using the exact user-specified `model_id` and backend credential. Missing credentials fail explicitly with `MISSING_CREDENTIALS` and never silently fall back to Demo mode.

---

## Architecture & Data Flow

```text
React Dashboard (Vite + Recharts)
        |  REST + 1.2s polling while active
        v
FastAPI Application (backend/app/main.py)
  ├── Agent Registry & Adapters (demo, openai, anthropic, gemini, custom)
  ├── Execution Service (in-process BackgroundTasks prototype)
  ├── Monitoring Service (ordered TraceStep span persistence)
  ├── Evaluation Service (Standard Agent Quality v1 + N/A renormalisation)
  └── Analytics Service (SQL-backed aggregations & time series)
        |
        v
SQLAlchemy + SQLite (agentscope.db)
```

### Database Tables

- `agents` — built-in and custom agent configurations (secrets stored only as env-var refs or Fernet-encrypted values)
- `agent_runs` — run records, snapshotted mode/provider/model, durations, reported tokens, errors
- `trace_steps` — ordered execution spans with unique `(run_id, sequence_number)` constraint
- `evaluation_profiles` — rubric definitions (`Standard Agent Quality v1` seeded)
- `evaluation_test_cases` — repeatable test cases with expected facts, concepts, and required tools
- `evaluations` — criterion scores, overall score, matched/missing facts, explanation
- `comparisons` — multi-agent comparison groups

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

---

## Demonstration Script

1. **Overview (`/`):** Confirm fresh installation shows 3 active agents (`GPT Agent`, `Claude Agent`, `Gemini Agent`) and 0 runs (`—` rates, `Not reported` tokens).
2. **Add Custom Agent (`/agents/new`):** Create a custom `DEMO` agent (e.g., `Support Helper`), save it, and verify it inherits `Standard Agent Quality v1`.
3. **Execute & Trace (`/execute`):** Run the custom agent against `Return Policy & Refund Window`. Open **Run Details** to inspect the ordered `knowledge_lookup` tool span, matched facts, and weighted score.
4. **Failure & Needs Review (`/execute`):** Use **Insert Error Test** (`[simulate-error]`) to show preserved `ERROR` trace steps, and run an ad-hoc prompt without a test case to verify `Needs Review`.
5. **Compare Agents (`/compare`):** Compare `GPT Agent` and `Gemini Agent` on `Agent Observability Best Practices` (no tools required — observe `Tool usage: N/A` and 90% weight renormalisation).
6. **Analytics & Persistence (`/analytics`, `/runs`):** Refresh the browser or restart the backend to confirm all runs, traces, and evaluations persist in SQLite.
