# Testing Checklist Chatbot

A bachelor's thesis project. An LLM-powered chatbot that conversationally collects information about a software project and generates a prioritized testing checklist (HIGH / MEDIUM / LOW) exportable to Excel. Supports web, mobile, desktop, and API application types, and dynamically generates specialist rules for novel types.

Developed and tested on a MacBook Pro M4 Pro with 24 GB RAM. Local LM Studio models (Qwen2.5 7B Instruct, gpt-oss 20B) require comparable hardware.

---

## Tech stack

**Backend** — Python 3.12+, FastAPI, LangChain + LM Studio (OpenAI-compatible API), SQLModel + PostgreSQL (Supabase), `uv`

**Frontend** — React 19, Vite 8, Tailwind CSS 4, Supabase JS

---

## Prerequisites

- Python 3.12+
- Node.js 20+
- [`uv`](https://docs.astral.sh/uv/) package manager
- [LM Studio](https://lmstudio.ai) with the required models downloaded and the local server running:
  ```bash
  lms get qwen2.5-7b-instruct
  lms get openai/gpt-oss-20b
  lms server start
  ```
  Run `lms ls` to see the model identifiers; if they differ from the defaults, set `LMSTUDIO_QWEN_MODEL` / `LMSTUDIO_GPT_MODEL` in `backend/.env`.
- A [Supabase](https://supabase.com) project — used for authentication and as the PostgreSQL database

---

## Backend setup

```bash
cd backend
uv sync
```

Create the database tables by running [`backend/db/schema.sql`](backend/db/schema.sql) in the Supabase SQL editor.

Create `backend/.env`:

```env
# Supabase dashboard → Connect → Session pooler connection string
DATABASE_URL=postgresql://postgres.<project-ref>:<password>@<region>.pooler.supabase.com:5432/postgres
# Used to verify login tokens against the project's public signing keys (JWKS)
SUPABASE_URL=https://<your-project>.supabase.co
LOG_LEVEL=INFO          # optional, defaults to DEBUG
# optional LM Studio overrides (defaults shown)
LMSTUDIO_BASE_URL=http://localhost:1234/v1
LMSTUDIO_QWEN_MODEL=qwen2.5-7b-instruct
LMSTUDIO_GPT_MODEL=openai/gpt-oss-20b
```

The backend verifies Supabase access tokens locally with the project's asymmetric JWT signing keys (the default for new projects; older projects can migrate under *Project Settings → JWT Keys*).

Start the server (port 8000):

```bash
uv run uvicorn main:app --reload
```

---

## Frontend setup

```bash
cd frontend
npm install
```

Create `frontend/.env`:

```env
VITE_API_URL=http://localhost:8000
VITE_SUPABASE_URL=https://<your-project>.supabase.co
VITE_SUPABASE_ANON_KEY=<your-anon-key>
```

Start the dev server (port 5173 — required, hardcoded in backend CORS):

```bash
npm run dev
```

---

## Tests & linting

```bash
# from backend/
uv run pytest
uv run ruff check
```
