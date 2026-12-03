# AI Pulse Agent

AI Pulse Agent is a human-in-the-loop assistant for turning AI news, job listings, and scam advisories into LinkedIn-ready content. It collects source material, drafts a post with an LLM, can generate a supporting meme, and pauses for a person to review or request revisions before publishing.

> **Important:** Approval in this application publishes the post to LinkedIn. Review the generated content and source before approving. The model output can be inaccurate; verify claims and links yourself.

## What it does

- Previews AI news, AI jobs, and scam-advisory items from the configured collectors.
- Runs a LangGraph workflow to select source material, summarize it, retrieve style examples, and draft a LinkedIn post.
- Supports the `ai_news`, `ai_jobs`, `ai_scam`, and `tech_meme` workflow categories.
- Pauses generated content for human review. Reviewers can send revision instructions or approve and publish.
- Creates meme images using local templates and optionally an image-generation provider; meme templates can be edited in the UI.
- Uses PostgreSQL with pgvector for persistent workflow/content data and style embeddings, and Redis for pending-draft cache, rate limiting, and Celery jobs.
- Supports LinkedIn OAuth and API publishing when credentials and the required LinkedIn permissions are configured.
- Schedules a morning batch of drafts for review (AI news, scam advisory, and tech meme) at 08:00 Asia/Kolkata.

## Architecture

```mermaid
flowchart LR
    U[React dashboard] -->|REST / JSON| API[FastAPI]
    API --> G[LangGraph workflow]
    G --> C[Collectors: news / jobs / scams]
    G --> L[Groq or Gemini LLM]
    G --> V[Style retrieval / pgvector]
    G --> H[Human review interrupt]
    H -->|revise| G
    H -->|approve| LI[LinkedIn publishing]
    API --> PG[(PostgreSQL + pgvector)]
    API --> R[(Redis)]
    W[Celery worker + Beat] --> R
    W --> G
```

### Main components

| Component | Location | Responsibility |
| --- | --- | --- |
| Frontend | `frontend/` | React 19 + Vite interface, draft queue, LinkedIn preview, feedback, and meme-template editor |
| API | `backend/main.py` | FastAPI health, system stats, OAuth, scraper preview, workflow, and meme-template endpoints |
| Workflow | `backend/agents/` | LangGraph state, LLM calls, content drafting, meme generation, revision, review, and publishing |
| Collectors | `backend/mcp_servers/` | News, job, scam, and LinkedIn integration helpers |
| Data/cache | `backend/db/`, `backend/cache/` | SQLAlchemy persistence, pgvector style retrieval, and Redis cache/rate limiter |
| Background work | `backend/services/scheduler.py` | Celery worker and 08:00 Asia/Kolkata draft schedule |
| Local services | `docker-compose.yml` | PostgreSQL/pgvector, Redis, API, worker, scheduler, and frontend |

## Requirements

For the Docker setup:

- Docker Engine or Docker Desktop with the Compose plugin.
- API keys for at least one configured LLM provider (Groq and/or Google Gemini) to generate drafts.
- LinkedIn developer app credentials only if you want to connect/publish through LinkedIn.

For running services directly on your machine, use Python 3.11+, Node.js 20+, PostgreSQL with the pgvector extension, and Redis.

## Quick start with Docker Compose

1. Clone the repository and enter its directory.
2. Create a local environment file:

   ```powershell
   Copy-Item .env.example .env
   ```

3. Edit `.env` and add the credentials you intend to use. At minimum, configure a working LLM key for drafting. Do not commit `.env`.
4. Start the complete stack:

   ```powershell
   docker compose up --build
   ```

5. Open the frontend at [http://localhost:3000](http://localhost:3000). The API is available at [http://localhost:8000](http://localhost:8000), with interactive OpenAPI docs at [http://localhost:8000/docs](http://localhost:8000/docs).

Stop the stack with `Ctrl+C`, or run `docker compose down` in another terminal. Persistent PostgreSQL and Redis data are held in named Docker volumes. To remove those volumes and their data, use `docker compose down -v`.

### Services and ports

| Service | Local address/port | Notes |
| --- | --- | --- |
| Frontend | `http://localhost:3000` | Nginx-served production build |
| FastAPI | `http://localhost:8000` | API and OpenAPI docs |
| PostgreSQL | `localhost:5432` | pgvector image; initialization SQL mounted from `backend/db/init` |
| Redis | `localhost:6379` | Cache, rate limiting, and Celery broker/backend |
| Celery worker | — | Executes scheduled workflow tasks |
| Celery Beat | — | Enqueues the morning batch at 08:00 Asia/Kolkata |

## Local development

The backend settings load `backend/.env` when running directly, while Docker Compose injects the root `.env` into backend services. For a local backend run, copy the example file into the backend directory and update it:

```powershell
Copy-Item .env.example backend/.env
```

Ensure PostgreSQL (with pgvector) and Redis are running. Set the database host and Redis URL to match your local services. From the repository root:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

In a separate terminal, install and run the frontend:

```powershell
cd frontend
npm ci
npm run dev
```

Vite serves the development UI on [http://localhost:5173](http://localhost:5173). The API CORS configuration allows that origin. Run the API from `backend/` so its relative static asset paths resolve as expected.

To run the background scheduler locally, with backend dependencies installed and backend configuration available:

```powershell
cd backend
celery -A services.scheduler worker --loglevel=info --concurrency=1
```

Run Celery Beat in another backend terminal:

```powershell
celery -A services.scheduler beat --loglevel=info
```

Do not run the local worker/beat at the same time as the Compose worker/beat unless you intentionally want multiple schedulers.

## Configuration

Use `.env.example` as the configuration template. The application reads settings from environment variables; backend Pydantic settings also checks `backend/.env` for direct local runs. Set `LOG_LEVEL` to `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL` to control backend log verbosity; the default is `INFO`. API request logs include a request ID, HTTP method, path, status code, and duration, but omit query strings and credentials. The response includes the `X-Request-ID` value for correlating client reports with backend logs.

| Variable | Purpose |
| --- | --- |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | PostgreSQL credentials and database name |
| `POSTGRES_HOST`, `POSTGRES_PORT` | Database connection host and port |
| `DATABASE_URL` | Optional SQLAlchemy connection URL override |
| `LANGGRAPH_CHECKPOINT_DB_URL` | Optional LangGraph checkpoint connection URL |
| `REDIS_HOST`, `REDIS_PORT`, `REDIS_URL` | Redis host/port and connection URL |
| `GROQ_API_KEY`, `GOOGLE_API_KEY` | LLM provider credentials |
| `GROQ_MODEL`, `GEMINI_MODEL` | Provider model names |
| `GROQ_RPM_LIMIT`, `GEMINI_RPM_LIMIT` | Redis-backed provider request-rate limits |
| `LOG_LEVEL` | Backend log verbosity (`DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL`; defaults to `INFO`) |
| `EMBEDDING_MODEL`, `EMBEDDING_DIM` | Embedding model and vector dimension |
| `LINKEDIN_CLIENT_ID`, `LINKEDIN_CLIENT_SECRET` | LinkedIn OAuth application credentials |
| `LINKEDIN_REDIRECT_URI` | Must match the callback registered in the LinkedIn developer app |
| `LINKEDIN_ACCESS_TOKEN`, `LINKEDIN_AUTHOR_URN` | LinkedIn publishing identity/token configuration |
| `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USER_AGENT` | Optional Reddit collector credentials/configuration |
| `IMGFLIP_USERNAME`, `IMGFLIP_PASSWORD` | Optional Imgflip integration credentials |

Never add real credentials to the README, source control, screenshots, or logs. Rotate any credential that has been exposed.

## API overview

Interactive, authoritative API schemas are served by FastAPI at `/docs` and `/openapi.json`. Authenticated API routes require a valid Google sign-in session; `/health` and the Google OAuth login, callback, and session routes are public. API responses include an `X-Request-ID` header, and backend logs record request method, path, status, and duration for troubleshooting.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Basic API liveness response |
| `GET` | `/api/v1/system/stats` | PostgreSQL/pgvector, Redis, and rate-limit status |
| `GET` | `/api/v1/mcp/preview/{category}` | Preview collected items for `ai_news`, `ai_jobs`, or `ai_scam`; accepts `force_refresh` |
| `POST` | `/api/workflows/trigger` | Start a workflow for `ai_news`, `ai_jobs`, `ai_scam`, or `tech_meme` |
| `GET` | `/api/workflows/pending` | List drafts paused for review |
| `POST` | `/api/workflows/{thread_id}/feedback` | Resume a pending workflow with revision instructions |
| `POST` | `/api/workflows/{thread_id}/approve` | Approve a draft and publish it to LinkedIn |
| `POST` | `/api/memes/templates` | Save meme-template text-box coordinates |
| `GET` | `/auth/linkedin/login` | Begin LinkedIn OAuth |
| `GET` | `/auth/linkedin/callback` | OAuth callback and credential save |
| `GET` | `/static/memes/...` | Serve generated/template meme assets |

### Example: check service status

```powershell
Invoke-RestMethod http://localhost:8000/health
Invoke-RestMethod http://localhost:8000/api/v1/system/stats
```

### Example: preview sources and start a draft

```powershell
Invoke-RestMethod http://localhost:8000/api/v1/mcp/preview/ai_news
```

```powershell
$body = @{ category = "ai_news" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/workflows/trigger -ContentType "application/json" -Body $body
```

The trigger response includes a `thread_id`. The resulting draft is placed in the pending-review queue. You can also retrieve the queue using `GET /api/workflows/pending`. Feedback requests use JSON `{"feedback":"..."}`; approval accepts optional `{"manual_text":"..."}` to publish a final edited version.

## Frontend commands

Run these from `frontend/`:

| Command | Description |
| --- | --- |
| `npm ci` | Install the lockfile-pinned dependencies |
| `npm run dev` | Start the Vite development server |
| `npm run build` | Build production assets into `frontend/dist/` |
| `npm run preview` | Preview the production build locally |
| `npm run lint` | Run ESLint |

## Data and generated files

- PostgreSQL and Redis persist in Compose-managed volumes.
- Generated meme assets are written under `backend/assets/memes/generated/` and served under `/static/memes/generated/`.
- The Compose backend mounts `backend/assets` into the container so generated/template assets persist on the host.
- Local secrets belong in `.env` (Compose) or `backend/.env` (direct backend run), not in tracked files.
- The API initializes its database on startup. Database initialization SQL is mounted from `backend/db/init` in Compose.

## Troubleshooting

- **API reports database or Redis unavailable:** Check `docker compose ps` and `docker compose logs postgres redis backend`; confirm configured ports are free.
- **LLM draft generation fails:** Check the configured provider key/model and inspect backend logs. At least one supported provider must be configured.
- **Frontend cannot reach the API in dev:** Ensure the API is running on port 8000 and the browser uses the Vite origin `localhost:5173` or `127.0.0.1:5173`.
- **LinkedIn authorization/publishing fails:** Verify the redirect URI exactly matches the LinkedIn app configuration and that the app has the required OAuth scopes and publishing access.
- **Meme assets are missing:** Check that the backend process has write access to `backend/assets/memes` and that the assets volume is mounted in Compose.

## Limitations and safety

- LLM-generated text may contain unsupported or outdated claims. Inspect the cited source and revise as needed.
- Scam assessments and scraped listings are informational, not definitive. Verify with primary sources and never share credentials or payment details based only on an automated assessment.
- LinkedIn publishing is an external side effect. The approval endpoint proceeds to publishing; use it only after reviewing the content.
- Collector results depend on upstream websites, feeds, credentials, and network availability.
- The morning Celery schedule creates drafts for human review; it does not itself approve them.
- This project is under active development. Roadmap notes describe intended work and may not exactly reflect current implementation.

## Project roadmap

See [roadmap.md](roadmap.md) for the broader project plan and milestones.

## License

No license file is currently included. Unless a license is added, the project is not explicitly licensed for reuse or redistribution.
 
