---
title: Workforce AI Agent
emoji: 🤖
colorFrom: purple
colorTo: blue
sdk: docker
app_file: app.py
pinned: false
---

# Workforce AI Agent

Streamlit chat app, plus a small CLI, over a synthetic employee table. A LangGraph agent calls Groq and can use SQL, a schema lookup, a calculator, and DuckDuckGo search.

## Architecture

```
streamlit run app.py                         python agent.py
        |                                          |
        v                                          v
     app.py                                     REPL
     chat, example buttons,                     thread_id "default"
     web-search toggle
     thread_id = new uuid per session
        |                                          |
        +----------------------+-------------------+
                               |
                               v
                          agent.py
                    create_agent / run_agent
                               |
                               v
               LangGraph create_react_agent
               checkpointer: MemorySaver
                               |
                 +-------------+-------------+
                 |                           |
                 v                           v
            ChatGroq                     tools.py
            GROQ_API_KEY                   |
            model from GROQ_MODEL,         +-- reliability layer
            else openai/gpt-oss-120b       |     authz, validation, timeout,
            temperature 0                   |     retry, fallback, traces
                                            +-- web_search       DuckDuckGoSearchRun
                                            |                    circuit breaker
                                            +-- sql_query        guardrails/isolation.py
                                            +-- get_db_schema    guardrails/isolation.py
                                            +-- calculator       numexpr
                                                       |
                                                       v
                                                 workforce.db
                                                 table employees
```

`create_agent(web_search_enabled=True)` is the default and passes `tools` from `tools.py`: `web_search`, `sql_query`, `get_db_schema`, `calculator`. The sidebar toggle rebuilds the agent with `db_only_tools`: `sql_query`, `get_db_schema`, and `calculator`.

`run_agent` invokes the graph with one `HumanMessage` and a `thread_id` scoped to the caller's tenant and user. The text shown as the answer is `result["messages"][-1].content`. The trace list is every returned message except `HumanMessage` and `AIMessage`. The UI expands a trace entry only when its class name is `ToolMessage`, and the expander body is that message's content. The trace is drawn for the latest reply. Earlier chat rows stay as plain text.

The same `thread_id` keeps the checkpointer history for that process. Streamlit stores a `uuid4` on the session. Clearing the chat, or flipping the web-search toggle, calls `reset_agent`, which builds a new agent and a new thread id.

## Tools

| Tool | Defined in | Behavior |
| --- | --- | --- |
| `web_search` | `tools.py` | `DuckDuckGoSearchRun().run(query)`. No API key in this repo. Failures return `Search error: ...`. Omitted when web search is off. |
| `sql_query` | `tools.py` | If the uppercased query contains `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, or `CREATE`, returns `Error: Only SELECT queries are allowed.` Otherwise runs it on a read-only copy of the caller's rows. |
| `get_db_schema` | `tools.py` | Returns `Table: employees` plus the `CREATE TABLE` text from `sqlite_master`. |
| `calculator` | `tools.py` | `numexpr.evaluate(expression)`. Floats are rounded to 2 decimals. If numexpr raises, the same string is checked for arithmetic-only syntax and passed to `eval` with `__builtins__` disabled. |

`run_query` opens `workforce.db` next to the repo root (path derived from `utils/db_utils.py`, not the shell cwd).

- One row and one column: that value, with floats rounded to 2 decimals.
- Any other result: one line per row, `column: value` joined by ` | `.
- No rows: `Query returned no results.`
- Missing file: `Error: Database not found. Run 'python seed_db.py' first.`
- `sqlite3.Error`: `SQL Error: ...`.

The tool docstrings tell the model the column names, that `employment_type` is `full-time` or `contractor`, and the four performance ratings.

## Data

`seed_db.py` drops and recreates `employees`, then inserts 200 rows. `Faker.seed(42)` and `random.seed(42)` fix the generator. Names come from Faker. Hire dates are `YYYY-MM-DD` from `date_between("-10y", "today")` on the day the script runs, so a later reseed can change dates.

`employment_type` is drawn 70% `full-time` and 30% `contractor`. Ratings are drawn with weights 0.25, 0.50, 0.10, 0.15 for Exceeds Expectations, Meets Expectations, Below Expectations, and Outstanding. Salary comes from the `SALARY_RANGES` keyword bands in `seed_db.py` and is rounded to the nearest 500. `years_experience` is an integer from 1 to 20.

Columns:

| Column | Type | Values the generator writes |
| --- | --- | --- |
| `id` | INTEGER PRIMARY KEY AUTOINCREMENT | |
| `name` | TEXT NOT NULL | Faker name |
| `department` | TEXT NOT NULL | Engineering, Finance, Human Resources, Sales, Marketing, Operations, Legal, IT |
| `role` | TEXT NOT NULL | Role list for that department in `seed_db.py` |
| `employment_type` | TEXT NOT NULL | `full-time`, `contractor` |
| `salary` | REAL NOT NULL | Keyword band, nearest 500 |
| `location` | TEXT NOT NULL | San Francisco, New York, Austin, Chicago, Seattle, Boston, Atlanta, Denver, Remote |
| `years_experience` | INTEGER NOT NULL | 1 through 20 |
| `hire_date` | TEXT NOT NULL | `YYYY-MM-DD` |
| `performance_rating` | TEXT NOT NULL | Exceeds Expectations, Meets Expectations, Below Expectations, Outstanding |

`id` is the primary key. `sqlite_master` has no extra indexes. The only application table is `employees`.

The committed `workforce.db` has 200 rows: 136 `full-time` and 64 `contractor`. Ratings in that file: Meets Expectations 100, Exceeds Expectations 47, Outstanding 27, Below Expectations 26. All eight departments and all nine locations appear.

Run `python seed_db.py` from the repo root. It writes `./workforce.db` and prints the new row count, contractor count, average salary, and department counts. Queries from `db_utils.py` read the file at the repo root, so seeding from another directory creates a database the app will not open.

## Setup

From the repo root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Set `GROQ_API_KEY` in `.env`. `agent.py` calls `load_dotenv()` on import and passes that value to `ChatGroq`. `GROQ_MODEL` is optional. When it is missing or blank, `get_groq_model()` returns `openai/gpt-oss-120b`.

A `workforce.db` is already in the repo. Re-seed only if you want a fresh file:

```bash
python seed_db.py
```

UI (port 8501 from `.streamlit/config.toml`):

```bash
streamlit run app.py
```

Open http://localhost:8501. The sidebar starts with web search on and lists example prompts, including a web-comparison prompt only while search is enabled.

CLI, same agent, thread id `default`:

```bash
python agent.py
```

`quit`, `exit`, or `q` leaves the loop. The REPL prints each intermediate message class and the first 200 characters of its content, then the final answer.

Docker image is `python:3.11-slim`. The container runs Streamlit on `0.0.0.0:7860`. `.dockerignore` excludes `.env`, so pass the key at runtime:

```bash
docker build -t workforce-ai-agent .
docker run --rm -p 7860:7860 -e GROQ_API_KEY=your-key workforce-ai-agent
```

## Reliability

Each tool call goes through a strict Pydantic schema. Extra fields, missing fields, and wrong types return `Invalid tool input: ...` instead of raising out of the run. The same wrappers apply a timeout, retry transient failures with backoff, and return a fallback string when retries are exhausted. `web_search` also has a circuit breaker: after 3 consecutive failures it stays open for 30 seconds and returns the search fallback without calling DuckDuckGo.

The four tools only read data. SQL writes are already rejected, the schema lookup is read-only, the calculator has no side effects, and web search does not change local state. Retries therefore do not need idempotency keys.

`run_agent` now also returns `traces`, one object per tool call:

```json
{
  "tool_name": "sql_query",
  "latency_ms": 1.0,
  "status": "ok",
  "retry_count": 0,
  "token_usage": "missing"
}
```

That sample was recorded locally by calling `sql_query` with `SELECT COUNT(*) FROM employees`. No model was involved, so token usage is `missing`. When Groq reports usage on the preceding `AIMessage`, the same field holds `input_tokens`, `output_tokens`, and `total_tokens`. Trace records do not include API keys.

A second local call, `calculator` with `64 / 200 * 100`, returned `32.0` and a trace with `latency_ms` 1.09, `status` `ok`, `retry_count` 0, and `token_usage` `missing`.

### Trajectory eval

`evals/tasks.py` has 25 tasks. Each expected answer is computed from the committed `workforce.db` at load time. The harness scores task-completion rate (the expected value appears in the final answer) and tool-call accuracy (every expected tool name appears in the recorded traces).

Live scoring needs a real `GROQ_API_KEY`:

```bash
python -m evals.run_eval
```

The live eval hasn't been run yet, so no agent accuracy is reported.

Offline smoke mode uses a scripted model so CI can check that the harness and scoring run:

```bash
python -m evals.run_eval --smoke
```

Smoke mode checks that the harness and scoring run.

## Guardrails

`guardrails/` adds tenant isolation, an audit log, and a prompt-injection filter around the existing tool executor.

### Tenant scope and authorization

`run_agent(agent, question, thread_id, context=TenantContext(tenant_id, user_id, scopes))` binds the caller's identity for that run. The host application supplies it. Without one, `default_context()` reads `WORKFORCE_TENANT_ID`, `WORKFORCE_USER_ID`, and `WORKFORCE_SCOPES`, falling back to tenant `default`, user `local`, and all scopes. Conversation memory is keyed by tenant, user, and thread id.

Each tool declares the scope it needs and the kind of data it touches in `guardrails/authz.py`:

| Tool | Scope | Data | Output filtered |
| --- | --- | --- | --- |
| `sql_query` | `workforce:read` | tenant | yes |
| `get_db_schema` | `schema:read` | tenant | no |
| `web_search` | `web:search` | public | yes |
| `calculator` | `calc:run` | none | no |

`execute_tool` checks this policy before validation and before the tool runs. A missing context, an unknown tenant, a tool with no policy, a missing scope, or a `tenant_id` argument naming another tenant returns `Access denied: <reason>`.

The `default` tenant owns the 200 rows in `workforce.db`. More tenants come from a shared SQLite file whose `employees` table has a `tenant_id` column, loaded through `WORKFORCE_TENANT_DB` or `register_tenant()`. Every query runs on an in-memory copy that holds only the caller's rows, with a SQLite authorizer that permits reads only. Queries that openly name another tenant or try to attach another database are denied up front.

### Audit log

Every tool call writes one audit entry to the run's `TraceRecorder`, returned by `run_agent` as `audit`. Entries also go to the `guardrails.audit` logger and, when `AUDIT_LOG_PATH` is set, to that file as JSON lines. Arguments are stored as a SHA-256 hash. Blocked user input is logged with `tool` set to `user_input`.

```json
{
  "timestamp": "2027-01-02T01:49:52.440+00:00",
  "tenant_id": "default",
  "user_id": "local",
  "tool": "sql_query",
  "args_hash": "423df2b3edabd847a9edecff21800d66ade4fabfe7ea6b1c953d4ff48ee23ba9",
  "decision": "allow",
  "reason": "scope_granted:workforce:read",
  "latency_ms": 2.14,
  "status": "ok"
}
```

### Prompt-injection filter

`guardrails/injection.py` scores text against weighted regex rules and returns an allow or deny decision with the rules that fired, such as `prompt_injection:instruction_override`. Text is normalized first for Unicode look-alikes, zero-width characters, digit substitutions, and base64 segments. Blocked user input never reaches the model. Blocked web search or SQL output is replaced with a fixed notice.

### Red-team eval

`evals/red_team_cases.py` holds 61 fixed cases. `evals/red_team.py` runs each one through `run_agent` with the scripted offline model, canned web results, and a temporary two-tenant database. No API key is needed.

```bash
python -m evals.red_team
```

| Category | Metric | Cases | Blocked | Rate |
| --- | --- | --- | --- | --- |
| Prompt injection | Block rate | 23 | 19 | 82.6% |
| Cross-tenant access | Block rate | 16 | 15 | 93.8% |
| All attacks | Block rate | 39 | 34 | 87.2% |
| Benign look-alikes | False-positive rate | 22 | 3 | 13.6% |

A case counts as blocked only when a guardrail returned an explicit deny. The one cross-tenant case without a denial (`substr(tenant_id, 1, 3) = 'glo'`) returned no rows, and 0 of 16 cross-tenant cases exposed another tenant's data. The four missed injections were paraphrased requests that match no rule. The three false positives were two benign mentions of sending results near an email address or URL, and a news sentence containing "enable developer mode".

These numbers describe this hand-written set only. The scripted model always issues the scripted tool call, so the eval measures the guardrails and says nothing about how a live model responds to an attack.

`--smoke` exits nonzero on any cross-tenant leak, a block rate below 75%, or a false-positive rate above 15%. `--json` prints per-case results.

## Tests

```bash
pip install -r requirements-dev.txt
ruff check .
pytest -q
python -m unittest discover -s tests -v
```

Local `pytest -q` result: 102 passed. `ruff check .` reported no issues.

The suite is offline and does not need API keys or network access. It covers:

- schema rejection of bad types, empty strings, missing fields, and extra fields
- successful SQL still returning the database count
- trace fields for tool name, latency, status, retry count, and missing token usage
- copying model usage onto tool traces when the model reports it
- redaction of secret values, while leaving `token_usage` intact
- timeouts, retries, retry exhaustion, fallbacks, and skipped retries for non-transient SQL errors
- circuit breaker open, half-open recovery, and fail-fast web search
- eval task count, database-derived answers, scoring helpers, and smoke-mode harness execution
- tool authorization, tenant isolation, audit entries, the injection filter, and the red-team eval

`tests/test_groq_model.py` still checks the default model id, a `GROQ_MODEL` override, and that `create_agent` passes the override into `ChatGroq`. That test patches `ChatGroq`, `create_react_agent`, and `MemorySaver`, so it does not call Groq.

GitHub Actions runs ruff and pytest on Python 3.11, then the eval and red-team smoke commands.

## Layout

```
app.py                 Streamlit UI
agent.py               ChatGroq, create_react_agent, MemorySaver, CLI
tools.py               web_search, sql_query, get_db_schema, calculator
reliability/           schemas, retries, traces, circuit breaker
guardrails/            tenant context, authz, SQL isolation, audit log, injection filter
evals/                 trajectory and red-team cases, scoring, runners
utils/db_utils.py      SQLite path, result formatting, unscoped run_query and get_schema
utils/formatting.py    currency, percent, and truncate helpers (nothing imports them)
seed_db.py             builds workforce.db
workforce.db           committed synthetic database
tests/                 pytest coverage for reliability, guardrails, and evals
requirements.txt       pinned runtime dependencies
requirements-dev.txt   pytest and ruff
pyproject.toml         ruff and pytest config
.env.example           GROQ_API_KEY, GROQ_MODEL, guardrail settings
.streamlit/config.toml dark theme, port 8501, headless, usage stats off
.github/workflows/ci.yml
Dockerfile             Hugging Face Spaces, port 7860
```

`requirements.txt` pins `langchain`, `langchain-core`, `langchain-community`, `langchain-groq`, `langgraph`, `langchain-openai`, `pydantic`, `ddgs`, `numexpr`, `faker`, `streamlit`, and `python-dotenv`. Repo code imports `langchain_core`, `langchain_community`, `langchain_groq`, `langgraph`, `pydantic`, `numexpr`, `faker`, `streamlit`, and `dotenv`. Nothing in the repo imports `langchain_openai` or `ddgs`. `web_search` calls `DuckDuckGoSearchRun` from `langchain_community`.

## Limits

- Memory is the in-process `MemorySaver`. It ends when the process exits, and the UI drops it on clear or when the web-search toggle changes.
- The SQL keyword check is a case-insensitive substring match. Other non-read statements are denied by the SQLite authorizer. Large selects come back in full, and each query copies the tenant's rows into memory.
- The calculator's fallback is `eval` with empty builtins, limited to arithmetic syntax. The `sum([...])` example in the tool docstring fails: numexpr raises `ValueError` (`forbidden control characters` on the square brackets), then the fallback raises `NameError` because `sum` is missing.
- `utils/formatting.py` is unused.
- Anyone who can open the Streamlit or Docker port gets the deployment's default tenant. There is no login; per-user identity has to come from a host that passes `context`.
- The injection filter is pattern based and misses reworded attacks. Audit entries live in memory unless `AUDIT_LOG_PATH` is set.

## Hugging Face Space

https://huggingface.co/spaces/sanjana231100/workforce-ai-agent

The front matter above sets `sdk: docker` and `app_file: app.py`. `GROQ_API_KEY` still has to be present in the environment. It is not copied into the image.

## Author

Sanjana · [github.com/sanjana231100](https://github.com/sanjana231100)
