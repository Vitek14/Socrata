# Socrata

A local-first study companion. Upload a PDF (a book chapter, a paper, lecture
notes), and Socrata will:

1. **Parse** it — text, structure/headings and images via [Docling](https://github.com/docling-project/docling) (with a PyMuPDF fallback).
2. **Plan** it — an LLM turns the table of contents into an ordered learning plan
   of sessions. The planner never reads the chapter bodies.
3. **Question** you — after each chapter a Socratic dialogue streams over SSE,
   probing your understanding instead of lecturing you.
4. **Remember** what you didn't get — every revealed gap lands in a per-project
   *knowledge gaps* space.

The LLM is reached through a provider-agnostic, OpenAI-compatible client, so the
same code runs against a local **llama.cpp** server or the **OpenRouter** cloud.

---

## Quick start (Docker)

```bash
git clone <this-repo> socrata
cd socrata
cp .env.example .env        # edit LLM settings if needed
docker compose up --build
```

Then open **http://localhost:3000** (the API is on http://localhost:8000, docs at
http://localhost:8000/docs).

> Windows reserves the TCP range 2970–3069, which includes port 3000. If the
> frontend will not start, set another host port in `.env`:
> `FRONTEND_PORT=5173`.

`.env.example` defaults point the backend at a llama.cpp server running on the
host at `http://host.docker.internal:8080/v1`, with `LLM_MODEL=qwen2.5:7b`.

### Check the stack

```bash
docker compose ps
curl http://localhost:8000/api/health
curl http://localhost:8000/api/llm/config   # what the backend is using
curl http://localhost:8000/api/llm/ping    # one-token round trip
```

`/api/llm/ping` is the fastest way to confirm the container can reach your
provider — it fails with a readable message if it cannot.

### Pointing at OpenRouter instead

```env
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_API_KEY=sk-or-...
LLM_MODEL=meta-llama/llama-3.1-8b-instruct
OPENROUTER_SITE_URL=https://your.site
OPENROUTER_SITE_NAME=Socrata
```

`HTTP-Referer` / `X-Title` headers are only sent when those two variables are set.
No provider-specific logic exists anywhere else in the codebase.

### Running a local llama.cpp server

Any llama.cpp build that speaks the OpenAI API works. A helper script is
included:

```powershell
# Windows
.\scripts\start-llama-server.ps1 -Model "G:\models\qwen2.5-7b-instruct-q4_k_m.gguf"
```

```bash
# Linux / macOS
./scripts/start-llama-server.sh /path/to/model.gguf
```

Or run it directly:

```bash
llama-server -m ./models/qwen2.5-7b-instruct-q4_k_m.gguf --port 8080 --host 0.0.0.0
```

Verify:

```bash
curl http://localhost:8080/v1/models
```

Inside Docker, `host.docker.internal` is wired to the host's gateway
(`extra_hosts: host.docker.internal:host-gateway`), so the default
`LLM_BASE_URL` reaches a host-run server with no extra configuration.

> `LLM_API_KEY` may be left empty for llama.cpp — the backend sends a
> placeholder. `LLM_MODEL` is only a label for local servers (llama-server
> serves one model regardless); set it to the real id for cloud providers.

**Check the wiring at any time:**

```bash
curl http://localhost:8000/api/llm/config   # what the backend is using
curl http://localhost:8000/api/llm/models  # models the provider exposes
curl http://localhost:8000/api/llm/ping    # one-token round trip
```

> The `ollama` service in `docker-compose.yml` is present but commented out.
> Uncomment it (or use `docker compose --profile ollama up -d`), pull a model
> with `docker compose exec ollama ollama pull qwen2.5:7b`, then set
> `LLM_BASE_URL=http://ollama:11434/v1` and `LLM_MODEL=qwen2.5:7b`.

---

## The MVP walkthrough

1. **Upload** — on the home page, pick a PDF and press *Upload and parse*. The
   response returns immediately with a project id; parsing continues in a
   background task and the card flips from *Parsing…* to *Ready*.
2. **Plan** — open the project, choose a chunk size (small / medium / large),
   optionally a pace, and press *Generate plan*. You get a list of sessions with
   page ranges, estimated minutes and learning objectives.
3. **Read** — press *Start* on a session. The reading view shows the chapter
   text, the extracted figures and the objectives for that chapter.
4. **Dialogue** — press *I finished this chapter*. The tutor's first question
   streams in. Answer in your own words; it asks one probing question at a time
   and closes on its own once the objectives are covered (or after the turn
   budget runs out).
5. **Gaps** — anything you admitted to not understanding is captured
   automatically in the *Gaps* space, grouped by chapter. You can also add gaps
   by hand.

---

## Running without Docker

### Backend

```bash
cd backend
python3.12 -m venv .venv
source .venv/Scripts/activate        # Windows
pip install -r requirements.txt
cp ../.env.example .env              # then edit DATABASE_URL / LLM_* / LLM_MODEL
uvicorn app.main:app --reload --port 8000
```

For a quick start with no database server, set:

```env
DATABASE_URL=sqlite:///./socrata.db
```

Tables are created automatically at startup (SQLModel `create_all`). Alembic
config is included for teams who prefer versioned migrations:

```bash
alembic revision --autogenerate -m "init"
alembic upgrade head
```

### Frontend

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173, proxies /api and /media to :8000
```

`npm run build` produces `dist/`, which the Nginx image serves in Docker.

---

## API overview

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Liveness + configured LLM target |
| `GET` | `/api/llm/config` | The LLM settings the backend is using (key masked) |
| `GET` | `/api/llm/models` | Models the configured provider exposes |
| `GET` | `/api/llm/ping` | One-token round trip to verify the provider answers |
| `POST` | `/api/projects` | Upload a PDF (multipart). Returns the project immediately; parsing runs in the background |
| `GET` | `/api/projects` | List projects |
| `GET` | `/api/projects/{id}` | Full project detail (chapters, images, plan, sessions, gaps) |
| `DELETE` | `/api/projects/{id}` | Delete a project and its stored files |
| `POST` | `/api/projects/{id}/plan` | Generate a learning plan — body `{"chunk_size": "small\|medium\|large", "pace": "..."}` |
| `GET` | `/api/projects/{id}/gaps` | List knowledge gaps |
| `POST` | `/api/projects/{id}/gaps` | Add a gap manually |
| `PATCH` | `/api/projects/{id}/gaps/{gap_id}` | Resolve / reopen / edit a gap |
| `DELETE` | `/api/projects/{id}/gaps/{gap_id}` | Delete a gap |
| `POST` | `/api/sessions/project/{project_id}` | Start a reading session for a plan item |
| `GET` | `/api/sessions/{session_id}` | Session with its chapter |
| `GET` | `/api/sessions/{session_id}/messages` | Dialogue transcript |
| `POST` | `/api/sessions/{session_id}/socratic/start` | Open the dialogue — **SSE** stream |
| `POST` | `/api/sessions/{session_id}/socratic/reply` | Send an answer — **SSE** stream |
| `POST` | `/api/sessions/{session_id}/complete` | Close a session without a dialogue |

The SSE stream emits `meta`, `delta`, `turn`, `done` and `error` events. Each
`delta` carries a text fragment; `turn` carries the parsed turn result
(covered objectives, remaining objectives, newly detected gaps).

---

## How the dialogue terminates

* **Objectives.** A chapter's learning objectives come from the plan when the
  LLM supplied them, otherwise they are generated once from the chapter's
  headings and persisted on the chapter. They are the stopping criterion.
* **Coverage.** The tutor emits `[[COVERED:0,2]]` when the student demonstrates
  an objective. Every objective covered closes the dialogue.
* **Turn budget.** `SOCRATIC_MAX_TURNS` (default 6) caps the number of
  questions. When the budget is exhausted the dialogue closes with a summary.
* **Explicit close.** The tutor may close early with `[[STATUS:close]]`.

---

## Layout

```
socrata/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI entrypoint, CORS, static media mount
│   │   ├── api/routes/          # projects.py, sessions.py
│   │   ├── core/                # config.py, db.py
│   │   ├── models/entities.py   # SQLModel tables
│   │   ├── schemas/             # Pydantic request/response models
│   │   ├── services/            # parser, planner, socratic, llm_client, ingest
│   │   └── crud/                # DB queries
│   ├── alembic/                 # optional migrations
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── pages/               # Library, Project, Reading, Socratic, Gaps
│   │   ├── components/          # Layout + shadcn/ui primitives
│   │   ├── api/                 # typed client + SSE helper
│   │   └── stores/              # Zustand stores
│   ├── package.json
│   ├── vite.config.ts
│   └── Dockerfile
├── docker-compose.yml
├── .env.example
└── README.md
```

---

## Tests

```bash
cd backend
.venv/Scripts/python.exe tests/test_app_boot.py          # app boots, all routes exist
.venv/Scripts/python.exe tests/test_socratic_markers.py  # marker protocol, no LLM needed
.venv/Scripts/python.exe tests/test_api_flow.py           # full flow against a stub LLM
.venv/Scripts/python.exe tests/test_api_flow_real_llm.py # full flow against a real LLM
```

See `backend/tests/README.md` for details.

---

## Known limitations (MVP)

* **Context window.** The Socratic step sends the chapter text truncated to
  `SOCRATIC_CONTEXT_CHARS` (default 12 000 characters) — roughly 3 000 tokens.
  A chapter longer than that is cut off, so the tutor sees only its beginning
  (the objectives still cover the whole chapter). For long books, split the
  PDF into smaller files before uploading.
* **No vector search.** The MVP passes chapter text directly to the LLM instead
  of using embeddings. A Chroma-backed retrieval layer can be added inside
  `services/` later without changing the API.
* **Chapter detection is heuristic.** Docling headings are used when present;
  otherwise the document is split into even page ranges. Fine for papers and
  short chapters.
* **Single user.** No authentication; the app assumes a single local user.
* **No Tauri.** The frontend is a pure SPA talking to the backend over
  HTTP/SSE, so it can be wrapped in a Tauri webview later without backend
  changes.
* **Reasoning models.** Models such as Nemotron or DeepSeek-R1 emit a chain of
  thought in a separate `reasoning_content` field. The client keeps that
  separate from the answer, so the tutor's reasoning never reaches the
  student.

## Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./socrata.db` | SQLAlchemy URL (PostgreSQL in Docker) |
| `LLM_BASE_URL` | `http://localhost:8080/v1` | OpenAI-compatible base URL |
| `LLM_API_KEY` | *(empty)* | API key; optional for local servers |
| `LLM_MODEL` | *(empty)* | Model id sent to the provider — never hardcoded |
| `OPENROUTER_SITE_URL` | *(empty)* | Optional `HTTP-Referer` header |
| `OPENROUTER_SITE_NAME` | *(empty)* | Optional `X-Title` header |
| `SOCRATIC_MAX_TURNS` | `6` | Maximum questions per dialogue |
| `SOCRATIC_CONTEXT_CHARS` | `12000` | Chapter text budget for the dialogue |
| `CORS_ORIGINS` | `*` | Comma-separated allowed origins |
| `FRONTEND_PORT` | `3000` | Host port for the frontend (Nginx) |
| `DEBUG` | `false` | Verbose logging |
