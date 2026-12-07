# Testing Checklist Chatbot

A bachelor's thesis project. An LLM-powered chatbot that conversationally collects information about a software project and generates a prioritized testing checklist (HIGH / MEDIUM / LOW) exportable to Excel. Supports web, mobile, desktop, and API application types, and dynamically generates specialist rules for novel types.

Developed and tested on a MacBook Pro M4 Pro with 24 GB RAM. Local LM Studio models (Qwen2.5 7B Instruct, gpt-oss 20B) require comparable hardware.

---

## Tech stack

**Backend** — Python 3.12+, FastAPI, LangChain + LM Studio (OpenAI-compatible API), SQLModel + PostgreSQL, Alembic, JWT auth, `uv`

**Frontend** — React 19, Vite 8, Tailwind CSS 4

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
  Run `lms ls` to see the model identifiers; if they differ from the defaults, set `LLM_FAST_MODEL` / `LLM_REASONING_MODEL` in `backend/.env`.
- Docker (for PostgreSQL)

---

## Backend setup

```bash
cd backend
uv sync
```

Start Postgres and create the tables:

```bash
docker compose up -d db
uv run alembic upgrade head
```

Create `backend/.env`:

```env
DATABASE_URL=postgresql://chatbot:chatbot@localhost:5432/chatbot
# at least 32 characters, e.g. python -c "import secrets; print(secrets.token_urlsafe(48))"
JWT_SECRET=<random-secret>
LOG_LEVEL=INFO          # optional, defaults to INFO
# optional model server overrides (defaults shown)
LLM_BASE_URL=http://localhost:1234/v1
LLM_FAST_MODEL=qwen2.5-7b-instruct
LLM_REASONING_MODEL=openai/gpt-oss-20b
```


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

Start the dev server (it proxies `/api` to the backend on port 8000):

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
