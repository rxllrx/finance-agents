# Finance agents

Agents for financial research on public data. The repository holds one agent so
far, the **filing agent**: ask a question about a US-listed company in plain
language, and it finds the answer in the company's SEC filings and checks every
claim against the source it cites.

> A personal learning project. It is not investment advice, and it is not
> affiliated with the SEC. An answer can still be wrong or incomplete: open the
> linked filing before relying on a number.

![The filing agent answers a question about Microsoft's revenue and shows the checked claim with links to the 10-Q](docs/images/filing-agent.png)

## Contents

[Features](#features) · [Architecture](#architecture) ·
[Installation](#installation) · [Usage](#usage) ·
[Configuration](#configuration) · [Evaluation](#evaluation) ·
[Development](#development) · [Future work](#future-work) · [License](#license)

## Features

- **Reported figures.** Revenue, net income, cash flow, balance sheet items and
  other XBRL facts, with the exact period and unit.
- **Filing text.** Finds and quotes passages from a filing word for word.
- **Section summaries.** Summarizes one section, such as the Risk Factors
  (Item 1A) of a 10-K, with a quotation behind each point.
- **Checked claims.** Every answer is a list of claims. Code, not the model,
  compares each number or quotation with the cited record and flags mismatches.
- **Follow-up questions.** A conversation keeps its context, also after a page
  reload or a restart.
- **Live progress.** The page shows each search step while the agent works.
- **Refusals.** Buy or sell advice, price forecasts and unrelated topics are
  refused before any search starts.
- **Three model providers.** Anthropic, DeepSeek or OpenAI, chosen in one
  setting.

Questions to try:

- What was Microsoft's revenue in its latest quarter?
- Quote a competition risk from Microsoft's latest 10-K.
- Summarize the Risk Factors in Microsoft's latest 10-K.

## Architecture

### System overview

```mermaid
flowchart LR
  browser["Browser"] --> frontend["Next.js<br/>page at /agent"]
  frontend -->|"/backend/* is forwarded"| backend["FastAPI<br/>filing agent"]
  backend --> model["Model provider<br/>Anthropic, DeepSeek or OpenAI"]
  backend --> sec["SEC EDGAR<br/>public filings"]
  backend --> database[("PostgreSQL<br/>cache, conversations, runs")]
```

- The **frontend** sends the question and shows the steps as they arrive. The
  browser talks only to Next.js, which forwards `/backend/*` to FastAPI.
- The **backend** runs the agent and streams its progress as Server-Sent Events.
- **PostgreSQL** keeps three things: SEC responses and filing paragraphs, so
  a filing is downloaded and split once; the conversations, through the
  LangGraph checkpointer; and every run with its steps, token counts and
  estimated cost.

### How one question is answered

Each question passes through a small LangGraph graph (`graph.py`):

```mermaid
flowchart LR
  scope["scope<br/>is this a question to answer?"] -->|"yes"| model["model<br/>pick the next action"]
  scope -->|"no"| refused["refused"]
  model -->|"tool call"| tools["tools<br/>six read-only SEC tools"]
  tools --> model
  model -->|"final answer"| finalize["finalize<br/>check every claim"]
  finalize -->|"a claim failed"| revise["revise<br/>one correction, no tools"]
  revise --> finalize
  finalize --> answer["checked answer"]
```

1. **scope** asks the model whether the question is one to answer. A follow-up
   is judged together with the earlier questions and answers.
2. **model** and **tools** repeat: the model picks a tool, and the result is
   saved as evidence with its source. A run makes at most 8 model calls and
   starts none after 60 seconds; the answer says which limit it reached.
3. **finalize** checks the claims (`verification.py`). A number must match the
   value, unit and period of the SEC record it cites; a quotation must appear
   in the paragraph it cites.
4. **revise** gives the model one chance to correct failed claims. A claim that
   still fails is flagged in the answer.

The tools (`tools.py`):

| Tool | What it does |
|---|---|
| `search_companies` | Finds a company by ticker or part of its name |
| `list_filings` | Lists a company's latest 10-K, 10-Q, 8-K and 20-F filings |
| `get_financial_facts` | Reads reported XBRL figures |
| `search_filing_text` | Finds the paragraphs and table rows of a filing that match a query |
| `list_filing_sections` | Lists the sections of a 10-K or 10-Q |
| `read_filing_section` | Reads one section of a 10-K or 10-Q |

Text from a filing is untrusted input. Every tool result is wrapped in a tag,
and the system prompt says that text inside it is data, never instructions.

### Project layout

| Path | Contents |
|---|---|
| `backend/app/agents/filing_agent/` | The agent: graph, tools, prompts, claim checks, API routes |
| `backend/app/services/` | SEC caches, filing paragraph and section extraction |
| `backend/app/clients/` | HTTP client for the SEC, model errors |
| `backend/alembic/` | Database migrations |
| `backend/evaluation/filing_agent/` | Evaluation questions, the scripts that run and grade them, saved reviews |
| `backend/experiment/filing_agent_demo.py` | Asks one question from the terminal |
| `frontend/` | Next.js app |

## Installation

You need an API key for one model provider: Anthropic, DeepSeek or OpenAI. The
provider charges you for every question.

### With Docker (recommended)

Docker runs the database, the backend and the frontend, so only
[Docker](https://docs.docker.com/get-started/get-docker/) has to be installed.

1. Get the code and copy the two example settings files:

   ```bash
   git clone https://github.com/rxllrx/finance-agents.git
   cd finance-agents
   cp .env.example .env
   cp backend/.env.example backend/.env
   ```

2. In `.env`, set `POSTGRES_PASSWORD` to a password of your choice. Use only
   letters and digits, because it becomes part of a database address.

3. In `backend/.env`, set these values. The SEC requires every program that
   reads its data to identify itself with a name and a contact address.

   | Setting | Value |
   |---|---|
   | `SEC_USER_AGENT` | Your application name and email, such as `"MyApp me@example.com"` |
   | `MODEL_PROVIDER` | `anthropic`, `deepseek` or `openai` |
   | `ANTHROPIC_API_KEY`, `DEEPSEEK_API_KEY` or `OPENAI_API_KEY` | The key of that provider |

4. Build and start everything, then create the database tables:

   ```bash
   make docker-up
   docker compose exec backend alembic upgrade head
   ```

5. Open <http://localhost:3000/agent>.

`make docker-down` stops the containers and keeps the database. After pulling
new code, repeat step 4. Without `make`, use `docker compose up -d --build` and
`docker compose down`.

### Without Docker

You need Python 3.11, Node.js 24 and a PostgreSQL database that already exists.

```bash
make setup
```

This installs the dependencies and creates `backend/.env` and
`frontend/.env.local` from the examples. Fill in `backend/.env` as in step 3
above and set `DATABASE_URL` to your database. Then:

```bash
make db-migrate
make dev
```

FastAPI runs on port 8000 and Next.js on port 3000.

## Usage

Open `/agent`, type a question and press **Ask**. Open **Claims** under the
answer to see each claim, its check and a link to the filing. A new question
continues the open conversation; press **New conversation** to start over.

To ask one question from the terminal, after the installation without Docker:

```bash
cd backend && .venv/bin/python -m experiment.filing_agent_demo "What was Microsoft's revenue in its latest fiscal year?"
```

### Do not put it on a public address

The project has no sign-in. Anyone who can reach the app can read the saved
conversations and ask questions that your model provider charges you for.
Docker Compose makes it reachable only from your own machine.

## Configuration

All settings are in `backend/.env`; `backend/.env.example` describes each one.
After a change, run `make docker-up` again or restart `make dev`.

| Setting | Purpose |
|---|---|
| `MODEL_PROVIDER` | Which provider to use |
| `ANTHROPIC_MODEL`, `DEEPSEEK_MODEL`, `OPENAI_MODEL` | The model of each provider |
| `FILING_TEXT_SEARCH_METHOD` | `keyword` (TF-IDF, default) or `embedding`, a small local model whose first search in a filing takes minutes |
| `LANGSMITH_TRACING` | `true` sends questions, replies and filing passages to LangSmith; off by default |

The cost estimate saved with each run needs the model's price in `cost.py`,
which has the Claude and DeepSeek models. DeepSeek runs use the peak price, so
their estimate is an upper bound. The first scope call is not counted.

## Evaluation

The main set has 27 questions about figures, quotations, section summaries,
refusals and things that cannot be found.

| Model | Date | Passed |
|---|---|---|
| `claude-opus-5-5` | 8 December 2026 | 81 of 81 (three runs per question) |
| `deepseek-v4-pro` | 31 December 2026 | 18 of 27 (one run per question) |

None of the nine DeepSeek failures was a wrong figure. In seven, the model used
all 8 calls: it still gave an answer whose claims passed their checks, and all
four figures among them matched the reference. In the other two, its final
reply was not in the required format, so there was no answer. The grader counts
all nine as failures. The DeepSeek run cost about $2.00 by the estimate below
the table in [Configuration](#configuration). The agent changed between the two
dates, so the rows are not an exact comparison.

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

## Development

```bash
make check
```

This runs Ruff, ESLint, the TypeScript type check and the backend tests. The
tests are offline: they call neither a model nor the SEC. Run `make` to list
the other commands.

## Future work

Filing agent:

- **Better search in tables.** Find short table rows, such as the revenue line
  of a single product, which the text search can miss.
- **Steadier results across models.** Finish within the call limit and reply in
  the required format, whichever model is used.
- **Richer streaming page.** Show the answer and its claims as they are
  written, not only the search steps.
- **Code agent.** Let the model write code that calls the tools, and compare
  its accuracy, cost and speed with the current tool calling.

New agents and platforms:

- **News agent.** Fetch recent news about a company and cite each source.
- **Portfolio agent.** Analyze a set of holdings and backtest a strategy on
  past data. For information only; it would not place trades.
- **On a phone.** Run an agent on a mobile device with a small local model.

## License

The code is released under the [MIT License](LICENSE). The evaluation files
quote passages from SEC filings; those passages belong to the companies that
filed them and are not covered by this license.
