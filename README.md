# Testing Checklist Chatbot

[![CI](https://github.com/MatusSL/Bachelors-Project/actions/workflows/ci.yml/badge.svg)](https://github.com/MatusSL/Bachelors-Project/actions/workflows/ci.yml)

A chatbot that interviews you about a software project and turns the answers into a prioritized testing checklist (HIGH / MEDIUM / LOW) that you can export to Excel. It has built-in question sets for web, mobile, desktop and API projects, and generates a new one on the fly for anything else (CLI tools, data pipelines, games, LLM bots, …).

Built as my bachelor's thesis. It runs entirely on local models through LM Studio, or on any OpenAI-compatible API.

<!-- Add a short demo here: docs/demo.gif -->

## How it works

Each user message goes through a small pipeline of LLM agents. The classifiers and the answer extractor return JSON that is validated against a schema; the user-facing reply is streamed token by token.

```mermaid
flowchart TD
    U[User message] --> K{Project type known?}
    K -- no --> R[Router agent]
    R -- web / mobile / desktop / api --> S[Load the built-in question schema]
    R -- anything else --> G[Specialist generator: schema, hints and domain rules]
    K -- yes --> V
    S --> V[Validation agent: extract answers into the schema]
    G --> V
    V --> M{Unanswered fields left?}
    M -- yes --> I{Intent detector: does the user want the checklist now?}
    I -- no --> C[Conversation agent asks the next two questions]
    I -- yes --> L
    M -- no --> L[Checklist generator: risk rules and priorities]
    C --> B[Streamed to the browser]
    L --> B
```

- **Schemas** (`backend/project-checklist-schemas/`) describe what to ask for each project type. Fields are asked block by block, and some only once a parent answer makes them relevant.
- **Specialists** (`backend/src/backend/agents/specialist/`) hold the hints, domain rules and risk rules for each type. Risk rules map answers to checklist risks and priorities, so the checklist is grounded in what the user actually said.
- **Generated specialists** for unknown project types are stored with the session, so each conversation keeps its own rules.

## Features

- Conversational interview with answer extraction and confidence filtering
- Prioritized checklist, exportable to `.xlsx`
- "Just give me the checklist" at any point, with unknown fields flagged
- Replies streamed over server-sent events
- Email/password accounts with short-lived access tokens and rotating refresh tokens
- One-command Docker setup, CI and an evaluation suite

## Tech stack

**Backend:** Python 3.12, FastAPI, LangChain, SQLModel, PostgreSQL, Alembic, PyJWT + argon2, slowapi, `uv`

**Frontend:** React 19, Vite, Tailwind CSS

**Models:** Qwen2.5 7B Instruct (routing, conversation) and gpt-oss 20B (extraction, intent, checklist) via LM Studio. Developed on a MacBook Pro M4 Pro with 24 GB RAM; the models need similar hardware.

## Quick start (Docker)

1. Install [LM Studio](https://lmstudio.ai), download the two models and start the server:

   ```bash
   lms get https://huggingface.co/lmstudio-community/Qwen2.5-7B-Instruct-GGUF
   lms get openai/gpt-oss-20b
   lms server start
   ```

   Check the model names with `lms ls`. If they differ from the defaults, set `LLM_FAST_MODEL` and `LLM_REASONING_MODEL` in `.env`.

2. Configure and start the stack:

   ```bash
   cp .env.example .env    # then set JWT_SECRET
   docker compose up --build
   ```

3. Open <http://localhost:8080> and create an account.

The backend applies database migrations on start and reaches LM Studio on the host through `host.docker.internal`.

## Using a hosted model instead

The backend talks to the model server through the OpenAI API, so any compatible provider works. Set these in `.env`:

```env
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=sk-...
LLM_FAST_MODEL=gpt-4.1-mini
LLM_REASONING_MODEL=gpt-4.1
```

The structured outputs are sent as JSON-schema response formats, which OpenAI and most compatible servers (LM Studio, vLLM, llama.cpp server) support.

## Local development

```bash
docker compose up -d db

cd backend
uv sync
cat > .env <<EOF
DATABASE_URL=postgresql://chatbot:chatbot@localhost:5432/chatbot
JWT_SECRET=$(python3 -c "import secrets; print(secrets.token_urlsafe(48))")
EOF
uv run alembic upgrade head
uv run uvicorn main:app --reload        # http://localhost:8000/docs

cd ../frontend
npm install
npm run dev                              # http://localhost:5173, proxies /api to the backend
```

All settings live in `backend/src/backend/config.py`. Optional ones: `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_FAST_MODEL`, `LLM_REASONING_MODEL`, `ACCESS_TOKEN_MINUTES`, `REFRESH_TOKEN_DAYS`, `COOKIE_SECURE`, `CORS_ORIGINS`, `LOG_LEVEL`.

## Tests

```bash
cd backend
uv run ruff check
uv run pytest                    # unit + integration tests
uv run pytest -m "not integration"
```

Integration tests run against a real PostgreSQL. They start a throwaway container with Docker, or use `TEST_DATABASE_URL` if it is set. **Point `TEST_DATABASE_URL` at a dedicated test database**, because the tests reset the schema.

CI runs the backend tests (with a Postgres service), lints and builds the frontend, and builds the Docker images.

## Evaluation

`backend/evals/` contains 20 cases across all project types. Each case has a project description, the facts a user would give, the field values those facts should produce, and checklist items that must appear at a given priority.

A simulated user answers exactly the fields the bot asks about in each turn, from the case's facts, and says "No." to everything else. That keeps runs comparable and makes extraction mistakes visible, including fields the model fills in without being told.

```bash
cd backend
uv run python -m evals.run_eval                    # all cases
uv run python -m evals.run_eval --cases "web-*"    # a subset
```

The report goes to `backend/evals/results/<timestamp>.md` with:

- router accuracy
- field extraction precision and recall
- fields set to true without evidence
- checklist coverage and priority accuracy
- interview length

Transcripts are saved next to it.

<!-- Paste the summary table from the latest report here. -->

## Project structure

```
backend/
  main.py                       FastAPI app, routers under /api
  alembic/                      database migrations
  evals/                        evaluation cases, harness and reports
  project-checklist-schemas/    question schemas per project type
  src/backend/
    agents/                     router, validation, intent, conversation, checklist and generator agents
    core/                       orchestrator, auth, repositories, model factory
    routes/                     auth, chat (incl. streaming) and session endpoints
    schemas/                    database models, API models, protocols
  tests/                        unit tests; tests/integration runs against PostgreSQL
frontend/
  src/                          React app (auth context, chat hook, components)
  nginx.conf                    serves the build and proxies /api in Docker
docker-compose.yml
```

## Design decisions

- **Structured output instead of parsing text.** The router, intent detector, answer extractor and hints generator return JSON validated against Pydantic models. Invalid output becomes a clear error instead of being silently dropped.
- **Streaming only the final reply.** Classification and extraction run first; only the conversation or checklist text is streamed. Model calls are retried only before the first token is sent, so a reply is never duplicated.
- **Own authentication.**
  - Passwords are hashed with argon2.
  - Access tokens are short-lived HS256 JWTs.
  - The refresh token lives in an httpOnly cookie and is rotated on every use; reusing an old one revokes every session of that user.
  - Login, registration and chat are rate-limited.
- **Same-origin API.** The frontend calls `/api` through the Vite proxy in development and nginx in Docker, so the refresh cookie stays first-party and CORS isn't needed.
- **Ownership checks in the data layer.** Session queries always filter by the signed-in user; another user's session returns 404.
