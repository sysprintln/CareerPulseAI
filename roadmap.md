# AI Pulse Agent --- 6-Week Portfolio Roadmap

**Target role:** Agentic AI Engineer\
**Stack:** React + TypeScript, FastAPI, Python 3.11+, LangGraph,
LangChain, Groq, PostgreSQL + pgvector, SQLAlchemy, Alembic, Docker,
GitHub Actions, LangSmith.

**Time budget:** 1.5--2 hours on weekdays and 4--5 hours across the
weekend (approximately 14--15 hours per week).

**Project outcome:** A deployed, human-in-the-loop AI content assistant
that collects AI news, job-related updates and scam advisories;
researches and drafts LinkedIn content; evaluates drafts; and provides a
public Scam Checker demo.

------------------------------------------------------------------------

## 1. Product scope and success criteria

### Core user journeys

1.  A user opens the dashboard and sees collection and drafting
    activity.
2.  The system collects articles from configured RSS feeds and trusted
    advisory sources.
3.  The agent deduplicates, ranks and classifies articles into `news`,
    `job` or `scam`.
4.  The user selects an item or asks the agent to prepare a draft.
5.  LangGraph researches the source, writes a draft and runs a critic
    evaluation.
6.  The user reviews, edits, regenerates, approves or rejects the draft
    in React.
7.  The system stores article, draft, version, evaluation and approval
    history in PostgreSQL.
8.  A user pastes a recruiter/job message into Scam Checker and receives
    a structured risk assessment with evidence and safe next steps.

### Definition of done by the end of Week 6

-   React + TypeScript frontend with dashboard, content studio, scam
    checker and execution history.
-   FastAPI backend with documented REST endpoints.
-   LangGraph workflow with routing, writer, critic and bounded retry
    loop.
-   PostgreSQL persistence, migrations and pgvector-based voice
    examples.
-   Human approval flow; no automatic LinkedIn publishing.
-   Scam Checker with a documented test set and measured results.
-   Tests, evaluation examples, Docker setup and GitHub Actions.
-   Deployed demo, polished README, architecture diagram and six public
    progress posts.

### Non-goals for this six-week build

-   Do not build a complex multi-tenant SaaS billing system.
-   Do not auto-post to LinkedIn.
-   Do not build a large custom crawler before RSS-based collection
    works.
-   Do not add Spring Boot as a second backend until the Python product
    is working.
-   Do not claim the Scam Checker can prove a message is legitimate or
    fraudulent.

------------------------------------------------------------------------

## 2. Architecture

``` text
React + TypeScript + Tailwind
        |
        | HTTPS / REST / JSON
        v
FastAPI application
  |-- Authentication and API routes
  |-- Article and draft services
  |-- Scam-check service
  |-- LangGraph orchestration
  |     |-- collector
  |     |-- ranker
  |     |-- router
  |     |-- researcher
  |     |-- writer
  |     |-- critic
  |     `-- human approval interrupt
  |
  v
PostgreSQL
  |-- users
  |-- articles
  |-- drafts and versions
  |-- approvals
  |-- executions and evaluations
  |-- scam checks
  `-- voice examples + pgvector

External services: RSS feeds, Groq API, LangSmith (optional tracing)
Deployment: Docker + hosted frontend/API/database
```

### Technology choices

  -----------------------------------------------------------------------
  Area                    Choice                  Why
  ----------------------- ----------------------- -----------------------
  Frontend                React + TypeScript +    Modern, maintainable UI
                          Vite                    and strong portfolio
                                                  signal

  UI styling              Tailwind CSS +          Fast, consistent
                          shadcn/ui               interface

  API                     FastAPI                 Typed Python API and
                                                  OpenAPI docs

  Agent orchestration     LangGraph               Explicit state,
                                                  routing, retries and
                                                  human approval

  LLM                     Groq                    Fast model inference;
                                                  keep model name
                                                  configurable

  Database                PostgreSQL              Durable relational
                                                  storage

  Vector search           pgvector                Store and retrieve
                                                  writing-style examples
                                                  in the same database

  ORM/migrations          SQLAlchemy + Alembic    Maintainable data
                                                  access and schema
                                                  evolution

  Tests                   Pytest + Vitest/React   Backend and frontend
                          Testing Library         confidence

  Observability           Python logging +        Debug workflow
                          LangSmith               execution and evaluate
                                                  agent behavior

  Packaging               Docker Compose          Reproducible local
                                                  development

  CI                      GitHub Actions          Run lint and tests on
                                                  each push
  -----------------------------------------------------------------------

### Repository structure

``` text
ai-pulse-agent/
├── frontend/
│   ├── src/
│   │   ├── app/
│   │   ├── components/
│   │   ├── features/
│   │   │   ├── dashboard/
│   │   │   ├── articles/
│   │   │   ├── drafts/
│   │   │   ├── scam-checker/
│   │   │   └── executions/
│   │   ├── hooks/
│   │   ├── lib/
│   │   ├── services/
│   │   └── types/
│   ├── package.json
│   └── vite.config.ts
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   └── routes/
│   │   ├── agents/
│   │   ├── collectors/
│   │   ├── graph/
│   │   ├── prompts/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── services/
│   │   ├── db/
│   │   ├── core/
│   │   └── main.py
│   ├── migrations/
│   ├── tests/
│   └── pyproject.toml
├── docs/
│   ├── architecture.md
│   ├── api-examples.md
│   └── evaluation-results.md
├── scripts/
├── docker-compose.yml
├── .env.example
├── .gitignore
└── README.md
```

Keep the first implementation simple. Create additional modules only
when they have a clear responsibility.

------------------------------------------------------------------------

# Week 1 --- Foundation and AI News Collector

**Weekly goal:** A working Python CLI that collects articles, normalizes
them, summarizes the best items and produces one LinkedIn draft.

**Public deliverable:** A short demo showing `python -m app` (or your
chosen CLI command) producing a draft with a source link.

## Day 1 --- Repository and development environment (1.5--2 hours)

-   [ ] Create a public or initially private GitHub repository named
    `ai-pulse-agent`.
-   [ ] Add the folder structure shown above, starting only with folders
    needed this week.
-   [ ] Install Python 3.11 or newer and confirm `python --version`.
-   [ ] Create a virtual environment: `python -m venv .venv`.
-   [ ] Activate it and upgrade pip.
-   [ ] Create `pyproject.toml` or `requirements.txt`.
-   [ ] Install initial dependencies: `langchain`, `langgraph`,
    `langchain-groq`, `feedparser`, `pydantic`, `python-dotenv`, `httpx`
    and `pytest`.
-   [ ] Add `.gitignore` entries for `.venv/`, `.env`, `__pycache__/`,
    `.pytest_cache/`, local database files and generated artifacts.
-   [ ] Create `.env.example` with placeholder variable names only.
-   [ ] Create a basic `README.md` describing the problem and project
    goal.
-   [ ] Make the first commit:
    `chore: initialize AI Pulse Agent project`.

**Acceptance check:** A fresh clone can be set up using documented
commands. No secret key is committed.

## Day 2 --- Groq connection and configuration (1.5--2 hours)

-   [ ] Create a Groq API key in the provider dashboard.
-   [ ] Put it only in your local `.env` file.
-   [ ] Add a configuration module that reads environment variables and
    validates required settings.
-   [ ] Keep the model name in configuration rather than hardcoding it
    throughout the code.
-   [ ] Write a small script that sends one prompt to Groq and prints
    the response.
-   [ ] Add timeout and exception handling for API failures.
-   [ ] Log useful error messages without printing the API key or
    sensitive request headers.
-   [ ] Add a test for missing configuration.

**Acceptance check:** A single command makes a test model call and fails
with a helpful message if the key is missing.

## Day 3 --- RSS collector (1.5--2 hours)

-   [ ] Choose 5--6 feeds. Prefer official company blogs and reputable
    technology publications.
-   [ ] Store feed URLs in a configuration file, not scattered through
    the code.
-   [ ] Implement a collector that reads each feed and extracts title,
    link, publication date, summary and source name.
-   [ ] Handle missing descriptions, missing dates and malformed feed
    entries.
-   [ ] Add request timeouts and avoid fetching feeds repeatedly in
    tight loops.
-   [ ] Record the source URL for every article.
-   [ ] Print collection counts per feed.
-   [ ] Save a small sanitized sample fixture for tests.

**Acceptance check:** The collector returns normalized records from
multiple feeds and continues when one feed fails.

## Day 4 --- Pydantic model and normalization (1.5--2 hours)

-   [ ] Define an `Article` Pydantic model with fields such as `id`,
    `title`, `url`, `published_at`, `summary`, `source`, `category` and
    `content_hash`.
-   [ ] Decide which fields are required and which can be null.
-   [ ] Normalize dates to timezone-aware UTC values.
-   [ ] Normalize whitespace and remove obvious HTML markup from
    summaries.
-   [ ] Validate URLs and reject empty titles or invalid links.
-   [ ] Generate a stable content hash using normalized title and URL.
-   [ ] Add unit tests for valid records and malformed records.

**Acceptance check:** All collector output passes model validation and
has a stable deduplication key.

## Day 5 --- Article summarizer (1.5--2 hours)

-   [ ] Create a summarization prompt that asks for exactly three
    concise bullets.
-   [ ] Require the model to distinguish source facts from
    interpretation.
-   [ ] Use structured output or validate the response with a Pydantic
    schema.
-   [ ] Include the article title and source summary as context.
-   [ ] Do not ask the model to invent facts missing from the source.
-   [ ] Handle empty or low-quality source text by returning a clear
    status rather than fabricating details.
-   [ ] Add tests using saved example articles; mock the LLM in unit
    tests.

**Acceptance check:** An article can be converted into a validated
three-bullet summary, with failures handled cleanly.

## Weekend --- First LinkedIn writer and end-to-end CLI (4--5 hours total)

-   [ ] Write a prompt for a professional, natural LinkedIn post.
-   [ ] Include a clear hook, useful insight, short body and restrained
    call to action.
-   [ ] Tell the model not to claim personal experience it was not
    given.
-   [ ] Include the original article URL in the final output.
-   [ ] Implement a simple pipeline: collect → normalize → select top
    article → summarize → write.
-   [ ] Add a CLI entry point such as `python -m app`.
-   [ ] Add a `--limit` option and a `--dry-run` option if time allows.
-   [ ] Run the pipeline end to end at least three times.
-   [ ] Save one generated draft as a sample output, clearly label it as
    AI-generated.
-   [ ] Update README with setup, environment variables, usage and a
    sample run.
-   [ ] Record a short screen capture or terminal GIF.
-   [ ] Publish LinkedIn post #1: explain the problem, goal and six-week
    build plan.

**Week 1 deliverable:** A working CLI that prints a LinkedIn draft and
source URL.

**Week 1 review questions:** - Can I run the project from a clean
environment? - Are API keys protected? - Can I trace every generated
claim to a source? - What happens if a feed or model call fails?

------------------------------------------------------------------------

# Week 2 --- LangGraph Workflow and Three Content Pillars

**Weekly goal:** Replace the linear script with an explicit LangGraph
workflow that supports news, job and scam content, plus a bounded
writer/critic loop.

**Public deliverable:** A graph/architecture diagram and a CLI command
that produces a draft with a critic score.

## Day 1 --- Define graph state and workflow contract (1.5--2 hours)

-   [ ] Read the LangGraph concepts for state, nodes, edges, conditional
    edges and graph compilation.
-   [ ] Define a typed state containing articles, selected article,
    pillar, research notes, draft, critique, score, iteration count,
    errors and execution ID.
-   [ ] Decide which state fields are required and which are optional.
-   [ ] Keep node inputs and outputs small and explicit.
-   [ ] Draw the intended flow: collector → ranker → router → researcher
    → writer → critic.
-   [ ] Decide how a run behaves when no suitable article is found.
-   [ ] Add a graph smoke test with mocked node functions.

**Acceptance check:** The graph compiles and runs with mocked nodes
without calling an LLM.

## Day 2 --- Implement collector and ranker nodes (1.5--2 hours)

-   [ ] Move the Week 1 collector into a graph node.
-   [ ] Implement a ranker using recency, relevance, source quality and
    novelty signals.
-   [ ] Start with explainable weighted rules rather than another LLM
    call.
-   [ ] Keep the score components available for debugging.
-   [ ] Ensure ranking does not discard source URLs or publication
    dates.
-   [ ] Add tests for ordering, missing dates and duplicate items.

**Acceptance check:** The graph can collect articles and select a top
candidate deterministically from test data.

## Day 3 --- Pillar router (1.5--2 hours)

-   [ ] Define the three allowed labels: `news`, `job`, `scam`.
-   [ ] Create a Pydantic output schema with label, confidence and short
    rationale.
-   [ ] Ask Groq to classify the article using title, source and
    summary.
-   [ ] Add a fallback path for low confidence or malformed output.
-   [ ] Keep routing rules explicit; do not let arbitrary model text
    become a graph destination.
-   [ ] Test at least 15 representative examples across the three
    classes.

**Acceptance check:** The router returns one of the allowed labels and
safely handles uncertain results.

## Day 4 --- Pillar-specific prompts and researcher (1.5--2 hours)

-   [ ] Create separate prompt files for `news`, `job` and `scam`.
-   [ ] News prompt: explain what happened, why it matters and what
    readers should watch.
-   [ ] Job prompt: focus on practical skills, hiring signals and
    actionable career advice.
-   [ ] Scam prompt: use the structure scam → how it works → red flags →
    what to do → where to report.
-   [ ] Implement a researcher node that extracts facts and evidence
    from available source material.
-   [ ] Require the writer to use only supplied evidence and clearly
    qualify uncertain claims.
-   [ ] Keep prompts versioned in source control.

**Acceptance check:** Each pillar produces a structurally appropriate
draft from a fixture article.

## Day 5 --- Critic and bounded retry loop (1.5--2 hours)

-   [ ] Define a critic schema with factual support, relevance, clarity,
    length, tone, source alignment and overall score.
-   [ ] Ask the critic to identify unsupported claims and quote or point
    to the relevant source evidence.
-   [ ] Set an initial pass threshold, for example 80/100; treat it as a
    tunable project setting, not a universal quality measure.
-   [ ] Add a conditional edge: pass → finish; fail and retries remain →
    writer; retry limit reached → return draft with warning.
-   [ ] Limit retries to two or three.
-   [ ] Preserve each critique and draft version for later comparison.
-   [ ] Add tests for pass, retry and max-retry behavior.

**Acceptance check:** The graph cannot loop indefinitely and exposes its
final score and critique.

## Weekend --- Add sources, run experiments and document (4--5 hours total)

-   [ ] Add job-related feeds and hiring-trend sources.
-   [ ] Add official scam/cybersecurity advisory sources such as
    CERT-In, the Indian cybercrime reporting portal and FTC consumer
    alerts where relevant.
-   [ ] Treat official advisories as source material; do not imply that
    every item is an active scam alert.
-   [ ] Run at least 10 end-to-end tests across all pillars.
-   [ ] Record failures: wrong route, weak evidence, repetitive writing,
    invalid schema, excessive retries.
-   [ ] Fix the two most common failure types.
-   [ ] Add a Mermaid architecture diagram to `docs/architecture.md`.
-   [ ] Publish LinkedIn post #2 explaining the graph, state and reason
    for using LangGraph.

**Week 2 deliverable:** One command generates a draft for any of the
three pillars and reports its critic score.

**Week 2 review questions:** - Is the routing constrained to known
labels? - Can I explain why an item received its rank? - Does the critic
detect unsupported claims? - Is the retry limit enforced?

------------------------------------------------------------------------

# Week 3 --- PostgreSQL, FastAPI, React and Human Approval

**Weekly goal:** Turn the agent into a usable full-stack application
with durable storage and a human approval workflow.

**Public deliverable:** A locally runnable React application where a
user can review, edit, regenerate, approve and reject drafts.

## Day 1 --- PostgreSQL and schema design (1.5--2 hours)

-   [ ] Run PostgreSQL locally, preferably through Docker Compose.
-   [ ] Enable the pgvector extension if your local PostgreSQL image
    supports it.
-   [ ] Configure database URL through environment variables.
-   [ ] Define initial tables: `users`, `articles`, `drafts`,
    `draft_versions`, `approvals`, `agent_executions`,
    `critic_evaluations`, `scam_checks` and `voice_examples`.
-   [ ] Use UUID primary keys or another consistent ID strategy.
-   [ ] Add created/updated timestamps and appropriate foreign keys.
-   [ ] Add unique constraints for article content hash and source URL
    where appropriate.
-   [ ] Decide draft statuses: `pending_review`, `approved`, `rejected`,
    `needs_revision`.
-   [ ] Create the first Alembic migration.

**Acceptance check:** Database starts locally and migrations create the
schema from an empty database.

## Day 2 --- SQLAlchemy repositories and persistence (1.5--2 hours)

-   [ ] Create SQLAlchemy models for articles, drafts and executions
    first.
-   [ ] Implement repository/service functions for create, get, list and
    update.
-   [ ] Persist collected articles and prevent duplicate inserts.
-   [ ] Persist draft text, pillar, source article, critic score and
    status.
-   [ ] Store each regeneration as a new `draft_versions` row rather
    than overwriting history.
-   [ ] Add transaction handling and clear rollback behavior.
-   [ ] Write repository tests using a dedicated test database.

**Acceptance check:** Running the collector twice does not create
duplicate article records; drafts survive application restarts.

## Day 3 --- FastAPI routes and API contract (1.5--2 hours)

-   [ ] Create the FastAPI application and health endpoint.
-   [ ] Add Pydantic request/response schemas separately from SQLAlchemy
    models.
-   [ ] Implement endpoints such as:
    -   `GET /health`
    -   `GET /api/articles`
    -   `POST /api/agent/runs`
    -   `GET /api/drafts`
    -   `GET /api/drafts/{draft_id}`
    -   `PATCH /api/drafts/{draft_id}`
    -   `POST /api/drafts/{draft_id}/approve`
    -   `POST /api/drafts/{draft_id}/reject`
    -   `POST /api/drafts/{draft_id}/regenerate`
-   [ ] Validate inputs and return appropriate HTTP status codes.
-   [ ] Add pagination to list endpoints.
-   [ ] Use FastAPI's generated OpenAPI docs to inspect the contract.
-   [ ] Add API tests with mocked agent services.

**Acceptance check:** API docs load and the main endpoints work with
predictable request and response schemas.

## Day 4 --- React foundation and dashboard (1.5--2 hours)

-   [ ] Create a Vite React TypeScript application in `frontend/`.
-   [ ] Install Tailwind CSS and shadcn/ui following their current setup
    instructions.
-   [ ] Configure a shared API client and environment variable for the
    backend base URL.
-   [ ] Create application layout, navigation and responsive page shell.
-   [ ] Build dashboard cards for articles collected, drafts awaiting
    review, approved posts and recent executions.
-   [ ] Add loading, empty and error states.
-   [ ] Use mock data only until the real API integration is ready; keep
    mock data clearly separated.

**Acceptance check:** React app runs locally and the dashboard layout
works on desktop and mobile widths.

## Day 5 --- Content Studio and approval actions (1.5--2 hours)

-   [ ] Build an article/draft list with pillar, date, status and critic
    score.
-   [ ] Build a draft detail view showing source link, source summary,
    draft text and critic feedback.
-   [ ] Add edit controls and save changes through the API.
-   [ ] Add approve and reject actions with confirmation where
    appropriate.
-   [ ] Add regenerate action and display the new version separately.
-   [ ] Show a clear status after each successful API action.
-   [ ] Handle API errors without losing unsaved user edits.
-   [ ] Ensure approval is an explicit human action.

**Acceptance check:** A user can review and change a draft through
React, with the changes persisted in PostgreSQL.

## Weekend --- LangGraph checkpointing and voice examples (4--5 hours total)

-   [ ] Review LangGraph persistence/checkpointer concepts.
-   [ ] Add a checkpointer suitable for the development setup; use a
    PostgreSQL-backed option for durable deployment when configured.
-   [ ] Add a stable thread/execution ID so a paused graph can be
    resumed.
-   [ ] Add a human approval interrupt before final approval/publishing
    status changes.
-   [ ] Ensure the graph cannot mark a draft approved without the
    explicit approval action.
-   [ ] Add 10--20 writing examples that you own or have permission to
    use.
-   [ ] Enable pgvector and store embeddings for voice examples.
-   [ ] Retrieve a few relevant examples and pass them to the writer as
    style guidance, not factual evidence.
-   [ ] Add a setting to disable style retrieval if it degrades output.
-   [ ] Test pause, resume, edit and approve behavior.
-   [ ] Publish LinkedIn post #3 on human-in-the-loop design and why the
    agent does not auto-post.

**Week 3 deliverable:** Full-stack local app with PostgreSQL persistence
and human review.

**Week 3 review questions:** - Are draft versions preserved? - Can the
user safely resume a paused execution? - Is approval always explicit? -
Are style examples kept separate from source evidence?

------------------------------------------------------------------------

# Week 4 --- Scam Checker: Standout Public Demo

**Weekly goal:** Build a separate, useful Scam Checker experience that
analyzes pasted recruiter/job messages and explains its findings.

**Public deliverable:** A deployed public demo with a disclaimer, basic
abuse protection and a documented test set.

## Day 1 --- Define the scam assessment contract (1.5--2 hours)

-   [ ] Define a structured output schema with `risk_level`,
    `risk_score`, `red_flags`, `positive_signals`, `explanation`,
    `recommended_actions`, `reporting_resources` and `limitations`.
-   [ ] Use risk bands such as low, medium and high; explain that the
    numeric score is an estimate, not a probability.
-   [ ] Define each red flag with evidence from the submitted message.
-   [ ] Add a rule that missing information must be reported as unknown,
    not assumed safe.
-   [ ] Write the user-facing disclaimer: this is guidance, not a
    guarantee or a substitute for official verification.
-   [ ] Define safe handling for personal information in pasted
    messages.

**Acceptance check:** The response schema is documented and validates
sample outputs.

## Day 2 --- Rules engine and LLM assessment (1.5--2 hours)

-   [ ] Implement transparent rules for requests for money, deposits,
    training fees or equipment payments.
-   [ ] Detect pressure tactics, unrealistic guarantees and requests to
    move to private messaging only.
-   [ ] Flag suspicious or mismatched email domains as signals, not
    proof.
-   [ ] Detect requests for OTPs, passwords, bank credentials or
    identity documents.
-   [ ] Add an LLM assessment that reviews context and explains
    ambiguity.
-   [ ] Combine rule evidence and model judgment without allowing the
    model to erase deterministic high-risk signals.
-   [ ] Return the exact evidence that triggered each flag.
-   [ ] Add timeouts and graceful fallback if the LLM is unavailable.

**Acceptance check:** A test message produces structured output with
evidence-backed flags and sensible next steps.

## Day 3 --- Test dataset and evaluation (1.5--2 hours)

-   [ ] Create 20--30 synthetic or carefully anonymized examples.
-   [ ] Include clearly suspicious messages, legitimate messages and
    ambiguous messages.
-   [ ] Label each example with expected category and rationale.
-   [ ] Avoid publishing real people's phone numbers, email addresses or
    private conversations.
-   [ ] Measure precision, recall and confusion matrix for the chosen
    high-risk label.
-   [ ] Track false positives and false negatives separately.
-   [ ] Review mistakes and refine rules/prompts.
-   [ ] Keep a record of dataset limitations; a small test set does not
    establish real-world accuracy.

**Acceptance check:** You can explain how the checker was evaluated and
show actual test results without overstating them.

## Day 4 --- Scam Checker React page and API (1.5--2 hours)

-   [ ] Add `POST /api/scam-checks` with request size limits and
    validation.
-   [ ] Add a React page with a large text area and clear submit action.
-   [ ] Show a risk label, score, red flags, positive signals and
    recommended actions.
-   [ ] Make each red flag expandable to show the matching evidence.
-   [ ] Add a copy-results action that excludes unnecessary personal
    data.
-   [ ] Show the disclaimer before and after analysis.
-   [ ] Add loading, error and retry states.
-   [ ] Do not render untrusted submitted text as HTML.

**Acceptance check:** A user can paste a message and see a structured
explanation in the UI.

## Day 5 and weekend --- Deployment and safety checks (4--5 hours total)

-   [ ] Choose a hosting setup that can run the FastAPI backend and
    React frontend.
-   [ ] Configure PostgreSQL using a managed database or a properly
    secured hosted instance.
-   [ ] Store API keys as deployment secrets, never frontend variables.
-   [ ] Configure CORS for only the deployed frontend origin.
-   [ ] Add basic rate limiting and request size limits.
-   [ ] Avoid storing raw submitted messages by default; if storage is
    necessary, explain retention and provide deletion controls.
-   [ ] Add abuse monitoring and safe error responses.
-   [ ] Run tests against the deployed application.
-   [ ] Verify no secret is present in built frontend assets, Git
    history or logs.
-   [ ] Add a clear privacy note and limitation statement.
-   [ ] Record a short demo video.
-   [ ] Publish LinkedIn post #4 with the live demo and a concise
    explanation.

**Week 4 deliverable:** Public Scam Checker demo with documented
limitations and test results.

**Week 4 review questions:** - Does the checker show evidence for every
red flag? - Does it avoid calling a message safe merely because no rule
matched? - Are secrets kept on the server? - Is user-submitted data
handled responsibly?

------------------------------------------------------------------------

# Week 5 --- Engineering Depth: Evals, MCP, Docker and CI

**Weekly goal:** Demonstrate that the application is engineered, tested
and observable---not just a collection of prompts.

**Public deliverable:** Repository with automated tests, evaluation
artifacts, MCP tool support, Docker and CI.

## Day 1 --- LangSmith tracing (1.5--2 hours)

-   [ ] Create a LangSmith account/project if using the hosted service.
-   [ ] Configure tracing only through backend environment variables.
-   [ ] Add run metadata such as pillar, execution ID, model name and
    prompt version.
-   [ ] Inspect traces for collector, router, writer and critic.
-   [ ] Avoid logging secrets or unnecessary personal message content.
-   [ ] Document how to disable tracing.
-   [ ] Capture one successful run and one failure trace for debugging.

**Acceptance check:** You can follow a graph execution and identify
where time or failures occur.

## Day 2 --- Evaluation dataset and regression tests (1.5--2 hours)

-   [ ] Create a small dataset for routing, draft quality and scam
    assessment.
-   [ ] Define measurable checks: correct route, schema validity, source
    support, length, critic score and scam classification metrics.
-   [ ] Separate deterministic assertions from subjective LLM-as-judge
    scores.
-   [ ] Run a baseline evaluation and save results.
-   [ ] Change one prompt or rule at a time.
-   [ ] Re-run the same dataset and compare results.
-   [ ] Record model name, prompt version, date and dataset version.
-   [ ] Do not treat an LLM judge as ground truth.

**Acceptance check:** A change can be compared against a baseline using
repeatable test inputs.

## Day 3 --- MCP server (1.5--2 hours)

-   [ ] Read the current MCP specification and Python SDK documentation.
-   [ ] Decide which safe, bounded capabilities to expose.
-   [ ] Implement an MCP tool to list recent articles.
-   [ ] Implement an MCP tool to create a draft from a selected article.
-   [ ] Validate tool inputs and return structured outputs.
-   [ ] Keep approval as a separate human action; do not expose an
    unrestricted auto-publish tool.
-   [ ] Add error handling and tool descriptions.
-   [ ] Test with a compatible MCP client and document setup.

**Acceptance check:** An MCP client can call the article and draft tools
successfully.

## Day 4 --- Docker and local developer experience (1.5--2 hours)

-   [ ] Write a Dockerfile for the backend.
-   [ ] Write a Dockerfile for the frontend if serving it as a
    container.
-   [ ] Add PostgreSQL with pgvector to Docker Compose.
-   [ ] Add health checks and persistent database volume.
-   [ ] Pass configuration through environment variables.
-   [ ] Ensure `.env` is not copied into images.
-   [ ] Document startup, shutdown and migration commands.
-   [ ] Test the full application from a clean Docker environment.

**Acceptance check:** A developer can start the application and database
with one documented Compose command.

## Day 5 --- CI, linting and security hygiene (1.5--2 hours)

-   [ ] Add GitHub Actions workflow for backend tests and lint.
-   [ ] Add frontend lint, type-check and tests.
-   [ ] Add dependency installation caching if useful.
-   [ ] Run migrations in an appropriate test setup.
-   [ ] Add formatting/lint tools such as Ruff and a frontend
    formatter/linter.
-   [ ] Add secret scanning or repository secret checks.
-   [ ] Add a pull request template with test checklist.
-   [ ] Fix failing checks rather than bypassing them.

**Acceptance check:** A pull request runs automated checks and reports
pass/fail status.

## Weekend --- Optional Spring Boot gateway and portfolio post (4--5 hours total)

-   [ ] Decide whether a Spring Boot gateway adds a clear story to the
    project.
-   [ ] If time allows, build a thin Java service that calls selected
    FastAPI endpoints.
-   [ ] Keep business logic and LangGraph orchestration in Python.
-   [ ] Add one integration test for the gateway.
-   [ ] If time is limited, skip Spring Boot and improve the Python API,
    tests or deployment instead.
-   [ ] Update architecture documentation with MCP and deployment
    details.
-   [ ] Publish LinkedIn post #5 explaining evaluation methodology and
    actual measured results.

**Week 5 deliverable:** Tests, evals, MCP server, Docker and CI;
optional Java gateway.

**Week 5 review questions:** - Can I reproduce the evaluation? - Can I
inspect a failed execution? - Are MCP tools narrowly scoped? - Can a new
developer start the system from the README?

------------------------------------------------------------------------

# Week 6 --- Polish, Documentation and Launch

**Weekly goal:** Make the product easy to understand, try, inspect and
discuss in interviews.

**Public deliverable:** A polished GitHub repository, live demo,
architecture documentation and launch post.

## Day 1 --- README and quick start (1.5--2 hours)

-   [ ] Write a concise problem statement and target user.
-   [ ] Add screenshots or a short demo GIF.
-   [ ] Add architecture diagram and explain each component.
-   [ ] Document prerequisites and exact local setup commands.
-   [ ] Document environment variables using `.env.example`.
-   [ ] Explain how to run database migrations.
-   [ ] Explain how to run backend, frontend and tests.
-   [ ] Add sample API calls and expected responses.
-   [ ] Document known limitations and safety boundaries.
-   [ ] Add roadmap and contribution notes.

**Acceptance check:** A developer unfamiliar with the project can run
the happy path by following the README.

## Day 2 --- UI and product polish (1.5--2 hours)

-   [ ] Review dashboard layout and responsive behavior.
-   [ ] Ensure navigation, buttons and forms have clear labels.
-   [ ] Add loading, empty, error and success states consistently.
-   [ ] Improve draft comparison and source visibility.
-   [ ] Ensure scam risk explanations are readable and not alarmist.
-   [ ] Add accessible labels, keyboard focus and sensible contrast.
-   [ ] Remove placeholder data from production screens.
-   [ ] Test on at least one desktop and one mobile viewport.

**Acceptance check:** The main flows feel coherent and no primary action
is inert.

## Day 3 --- Reliability, security and final test pass (1.5--2 hours)

-   [ ] Run all backend and frontend tests.
-   [ ] Run the evaluation dataset and save final results.
-   [ ] Test no-feed, no-article, model-timeout and malformed-output
    cases.
-   [ ] Test database restart and migration behavior.
-   [ ] Verify CORS, rate limits, request limits and secret handling.
-   [ ] Review logs for accidental personal data or API keys.
-   [ ] Verify approval cannot happen without an explicit user action.
-   [ ] Add known limitations to the README.

**Acceptance check:** The documented test suite passes and known failure
modes are described.

## Day 4 --- GitHub and professional profile (1.5--2 hours)

-   [ ] Pin the repository on GitHub.
-   [ ] Update GitHub profile README with a concise project summary.
-   [ ] Add repository topics such as `langgraph`, `agentic-ai`,
    `fastapi`, `react`, `postgresql` and `mcp`.
-   [ ] Add screenshots, architecture and demo link to the repository.
-   [ ] Update LinkedIn headline and About section to reflect
    demonstrated skills accurately.
-   [ ] Add the project to LinkedIn Featured and Projects.
-   [ ] Add only skills you can explain and demonstrate in an interview.

**Acceptance check:** A recruiter can find the repository, demo and
project explanation quickly.

## Day 5 --- Portfolio page (optional, 1.5--2 hours)

-   [ ] Build a simple one-page portfolio using React or a static site
    tool.
-   [ ] Include a short introduction, technical strengths and project
    cards.
-   [ ] Link the GitHub repository and live demo.
-   [ ] Include architecture, key engineering decisions and evaluation
    results.
-   [ ] Add contact links you are comfortable sharing.
-   [ ] Keep the page fast, accessible and mobile-friendly.

**Acceptance check:** Portfolio page works and links to the correct live
resources.

## Weekend --- Final launch (4--5 hours total)

-   [ ] Run a final clean deployment from the main branch.
-   [ ] Verify frontend, backend and database connectivity.
-   [ ] Test the core user journey from collection to approved draft.
-   [ ] Test the public Scam Checker with synthetic examples.
-   [ ] Check that demo data contains no private information.
-   [ ] Record a 2--3 minute walkthrough: problem → architecture → agent
    run → human review → scam check.
-   [ ] Add the final demo video and screenshots to README.
-   [ ] Publish LinkedIn post #6 with repository, demo and lessons
    learned.
-   [ ] Ask a few peers to try the app and report confusing behavior.
-   [ ] Create GitHub release `v1.0.0` if the project is stable.

**Week 6 deliverable:** A complete portfolio project that can be shared
in applications and discussed in technical interviews.

------------------------------------------------------------------------

# 3. Suggested database design

Start with a practical relational model. Adjust fields as the
application evolves.

  -----------------------------------------------------------------------
  Table                   Purpose                 Important fields
  ----------------------- ----------------------- -----------------------
  `users`                 Application users       `id`, `email`,
                                                  `password_hash`,
                                                  `created_at`

  `articles`              Normalized collected    `id`, `title`, `url`,
                          sources                 `source`,
                                                  `published_at`,
                                                  `summary`,
                                                  `content_hash`,
                                                  `pillar`

  `drafts`                Current draft record    `id`, `article_id`,
                                                  `pillar`, `status`,
                                                  `current_version`,
                                                  `critic_score`,
                                                  `created_at`

  `draft_versions`        Immutable draft history `id`, `draft_id`,
                                                  `version_number`,
                                                  `content`, `critique`,
                                                  `created_at`

  `approvals`             Human decisions         `id`, `draft_id`,
                                                  `user_id`, `decision`,
                                                  `comment`, `created_at`

  `agent_executions`      Workflow runs           `id`, `thread_id`,
                                                  `status`, `started_at`,
                                                  `finished_at`,
                                                  `error_summary`

  `critic_evaluations`    Quality evaluation      `id`,
                          history                 `draft_version_id`,
                                                  `score`,
                                                  `criteria_json`,
                                                  `feedback`

  `scam_checks`           Scam assessment         `id`, `risk_level`,
                          metadata                `risk_score`,
                                                  `result_json`,
                                                  `created_at`

  `voice_examples`        Style references        `id`, `content`,
                                                  `embedding`,
                                                  `created_at`
  -----------------------------------------------------------------------

### Database guidelines

-   Store timestamps in UTC.
-   Use foreign keys and indexes for common lookup paths.
-   Add a unique index for article deduplication.
-   Keep draft versions immutable.
-   Store structured model outputs as JSONB where appropriate, while
    keeping frequently queried fields as normal columns.
-   Do not store raw scam messages unless there is a clear product need
    and a documented retention policy.
-   Never store passwords in plaintext; use a suitable password hashing
    library if implementing authentication.
-   Use Alembic migrations rather than manually changing production
    tables.
-   Add pgvector only after basic relational persistence is working.

------------------------------------------------------------------------

# 4. API contract checklist

The following is a suggested initial API. Keep the request and response
schemas documented in FastAPI.

  Method    Endpoint                        Purpose
  --------- ------------------------------- ----------------------------
  `GET`     `/health`                       Service health
  `GET`     `/api/articles`                 List collected articles
  `GET`     `/api/articles/{id}`            Article details
  `POST`    `/api/agent/runs`               Start a graph execution
  `GET`     `/api/agent/runs/{id}`          Execution status
  `GET`     `/api/drafts`                   List drafts
  `GET`     `/api/drafts/{id}`              Draft details and versions
  `PATCH`   `/api/drafts/{id}`              Save user edits
  `POST`    `/api/drafts/{id}/regenerate`   Request another version
  `POST`    `/api/drafts/{id}/approve`      Record human approval
  `POST`    `/api/drafts/{id}/reject`       Record rejection
  `POST`    `/api/scam-checks`              Analyze submitted message
  `GET`     `/api/agent/runs/{id}/events`   Optional execution updates

For long-running graph executions, return an execution ID promptly and
expose status/results separately. Add server-sent events or WebSockets
only if polling is insufficient for the first version.

------------------------------------------------------------------------

# 5. Weekly LinkedIn content plan

  -----------------------------------------------------------------------
  Week                    Post theme              Evidence to include
  ----------------------- ----------------------- -----------------------
  1                       I'm building an AI      CLI output and source
                          agent that helps draft  link
                          my LinkedIn posts       

  2                       Why I chose LangGraph   Architecture diagram
                          for a multi-step agent  and graph nodes

  3                       Why human approval      Content Studio
                          belongs in AI workflows screenshot and approval
                                                  flow

  4                       Paste a recruiter       Live demo and short
                          message into my Scam    walkthrough
                          Checker                 

  5                       How I evaluated my      Dataset size, metrics,
                          agent                   baseline and changes

  6                       Launch: what I built in Repository, demo,
                          six weeks               architecture and
                                                  lessons
  -----------------------------------------------------------------------

Be transparent that the project is a personal portfolio build. Share
actual results rather than inflated performance claims.

------------------------------------------------------------------------

# 6. Daily work routine

Use this lightweight routine to stay consistent:

1.  **First 10 minutes:** Read yesterday's notes and choose one small
    outcome.
2.  **Next 60--80 minutes:** Implement the feature without switching
    tasks.
3.  **Next 15--20 minutes:** Write or update tests.
4.  **Final 10 minutes:** Commit working code and note blockers.
5.  **Weekend:** Integrate, test end to end, update documentation and
    record a demo.

### End-of-day notes template

``` text
Date:
Planned task:
Completed:
Files changed:
Tests run:
Commit:
Blocker:
Next action:
```

### Definition of a productive day

A day is complete when at least one small, verifiable outcome exists: a
passing test, working endpoint, UI screen, migration, documented
decision or reproducible demo. Avoid measuring progress only by hours
spent.

------------------------------------------------------------------------

# 7. Project quality checklist

## Product

-   [ ] Dashboard shows real persisted data.
-   [ ] User can inspect source material.
-   [ ] Draft editing and version history work.
-   [ ] Approval and rejection are explicit.
-   [ ] Scam Checker explains evidence and limitations.

## AI engineering

-   [ ] LangGraph state and nodes are understandable.
-   [ ] Router output is schema-validated.
-   [ ] Writer uses source evidence.
-   [ ] Critic has measurable criteria.
-   [ ] Retry count is bounded.
-   [ ] Human approval is part of the workflow.
-   [ ] Evaluation data and results are reproducible.
-   [ ] Voice retrieval is style guidance, not factual evidence.

## Backend and database

-   [ ] API schemas are validated.
-   [ ] Database migrations are versioned.
-   [ ] Duplicate articles are prevented.
-   [ ] Errors and timeouts are handled.
-   [ ] Secrets are not committed.
-   [ ] Sensitive input retention is minimized.

## Frontend

-   [ ] Loading, error and empty states exist.
-   [ ] Forms are validated.
-   [ ] Primary actions work.
-   [ ] Layout is responsive.
-   [ ] Accessibility basics are covered.

## Delivery

-   [ ] Docker Compose works.
-   [ ] CI runs tests and lint.
-   [ ] README has a clean quick start.
-   [ ] Demo is deployed and verified.
-   [ ] Screenshots and walkthrough are available.
-   [ ] Limitations are documented.

------------------------------------------------------------------------

# 8. Scope control: what to cut if you fall behind

Prioritize the core product in this order:

1.  Working collector and one reliable news draft.
2.  LangGraph routing, writer, critic and bounded retries.
3.  PostgreSQL persistence and FastAPI endpoints.
4.  React content review and explicit approval.
5.  Scam Checker with transparent rules and clear limitations.
6.  Tests, Docker, deployment and README.
7.  pgvector voice retrieval, MCP, LangSmith refinements and Spring Boot
    gateway.

If you lose a few days, reduce the number of feeds, simplify
authentication, postpone the portfolio site and skip the Spring Boot
gateway. Do not sacrifice secret management, source attribution, human
approval or basic tests.

**Final principle:** Ship a small, reliable vertical slice each week. A
working product with clear engineering decisions is more valuable than a
large feature list that is only partially implemented.
