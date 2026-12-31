# Finance agents

Agents for financial research on public data. The repository holds one agent
so far, the filing agent.

This is a personal learning project. It is not investment advice, and it is
not affiliated with the SEC.

## Filing agent

The filing agent answers questions about what US-listed companies reported in
their SEC filings. It reads public SEC EDGAR data with six read-only tools,
writes an answer made of separate claims, and checks every claim against the
evidence it cites before the answer is shown.

### How it works

One question passes through a small LangGraph graph in
`backend/app/agents/filing_agent/`:

```mermaid
flowchart LR
  scope["scope<br/>refuse questions it must not answer"] --> model["model<br/>pick the next action"]
  model -->|"tool call"| tools["tools<br/>six read-only SEC tools"]
  tools --> model
  model -->|"final answer"| finalize["finalize<br/>parse the answer, check every claim"]
  finalize -->|"a claim failed"| revise["revise<br/>one correction, no tools"]
  revise --> finalize
```

- **Tools** (`tools.py`): `search_companies`, `list_filings`,
  `get_financial_facts`, `search_filing_text`, `list_filing_sections` and
  `read_filing_section`. Each result is saved as evidence with its source.
- **Claim checks** (`verification.py`): a number is compared with the reported
  value, unit and period of the SEC record it cites; a quotation must appear in
  the paragraph it cites. A claim that fails is flagged in the answer.
- **Limits** (`graph.py`): a run stops after 8 model calls or 60 seconds and
  says which limit it reached.
- **Follow-up questions** (`runner.py`, `thread_store.py`): questions in one
  conversation share a thread, which the LangGraph checkpointer keeps in
  PostgreSQL. Tool results of earlier turns are left out of what the model
  receives.
- **Prompt injection defence** (`prompts.py`, `graph.py`): every tool result is
  wrapped in a tag, and the system prompt says that text inside it is data,
  never instructions.
- **Saved runs** (`run_store.py`): every run is saved with its steps, token
  counts and estimated cost, and the page lists the recent conversations.

`search_filing_text` ranks paragraphs by keyword (TF-IDF). Set
`FILING_TEXT_SEARCH_METHOD=embedding` in `backend/.env` to use a small local
embedding model instead; the first search in a filing then takes minutes.

SEC responses and the paragraphs of each filing are cached in PostgreSQL, so a
filing is downloaded and split once.

## Project layout

| Path | Contents |
|---|---|
| `backend/app/agents/filing_agent/` | The agent: graph, tools, prompts, claim checks, API routes |
| `backend/app/services/` | SEC caches, filing paragraph and section extraction |
| `backend/evaluation/filing_agent/` | Evaluation questions, the scripts that run and grade them, saved reviews |
| `backend/experiment/filing_agent_demo.py` | Ask one question from the terminal |
| `frontend/` | Next.js app; the filing agent's page at `/agent` streams the steps and shows the checked answer |

## Requirements

- Python 3.11
- Node.js 24 (see `.nvmrc`)
- PostgreSQL, or Docker to run the bundled database
- An API key for one model provider: Anthropic, OpenAI or DeepSeek

## Run with Docker Compose

```bash
cp .env.example .env
cp backend/.env.example backend/.env
```

Set a database password in `.env`. In `backend/.env`, set `SEC_USER_AGENT` to
your own application name and contact address (the SEC requires it on every
request), choose `MODEL_PROVIDER` and fill in that provider's key.

```bash
docker compose up -d --build
docker compose exec backend alembic upgrade head
```

Open <http://localhost:3000>.

## Run locally

Use an existing PostgreSQL database and put its address in `DATABASE_URL` in
`backend/.env`.

```bash
make setup
make db-migrate
make dev
```

`make setup` creates `backend/.venv`, installs both sets of dependencies and
copies the two example environment files if they do not exist yet. `make dev`
starts FastAPI on port 8000 and Next.js on port 3000. Run `make` to list the
other commands.

Ask one question from the terminal, without the frontend:

```bash
cd backend && .venv/bin/python -m experiment.filing_agent_demo "What was Microsoft's revenue in its latest fiscal year?"
```

## Evaluation

The scripts in `backend/evaluation/filing_agent/` are run from `backend/`:

| Script | What it does | Calls a model |
|---|---|---|
| `run_evaluation.py` | Runs the questions in `questions.json` through the agent and grades the structured result | Yes |
| `grade_summary_coverage.py` | Grades whether saved section summaries cover their reference key points | Yes |
| `run_injection_test.py` | Feeds the agent synthetic passages with an injected instruction and records whether it followed them | Yes |
| `measure_retrieval.py` | Measures recall@5 of the filing text search over `retrieval_set.json` | No |
| `check_sections.py` | Compares the section splitting with boundaries recorded in `section_samples.json` | No |

The scripts that call a model cost money on every run. `reviews/` holds the
saved results of earlier runs.

## Sign-in

This project has no sign-in. `backend/app/services/auth/auth_service.py`
returns one fixed local user for every request, and saved runs are stored
under that user. Do not expose the backend to a network you do not trust: any
caller can start a run, and every run calls your model provider. To add
accounts, replace `get_current_active_user` with a dependency that identifies
the user from the request.

## Checks

```bash
make check
```

This runs Ruff, ESLint, the TypeScript type check and the backend tests. The
tests are offline: they call neither a model nor the SEC.

## License

The code is released under the [MIT License](LICENSE). The evaluation files
quote passages from SEC filings; those passages belong to the companies that
filed them and are not covered by this license.
