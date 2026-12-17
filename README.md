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
            model from GROQ_MODEL,         +-- web_search       DuckDuckGoSearchRun
            else openai/gpt-oss-120b       +-- sql_query        utils/db_utils.run_query
            temperature 0                   +-- get_db_schema    utils/db_utils.get_schema
                                            +-- calculator       numexpr
                                                       |
                                                       v
                                                 workforce.db
                                                 table employees
```

`create_agent(web_search_enabled=True)` is the default and passes `tools` from `tools.py`: `web_search`, `sql_query`, `get_db_schema`, `calculator`. The sidebar toggle rebuilds the agent with `db_only_tools`: `sql_query`, `get_db_schema`, and `calculator`.

`run_agent` invokes the graph with one `HumanMessage` and `config = {"configurable": {"thread_id": thread_id}}`. The text shown as the answer is `result["messages"][-1].content`. The trace list is every returned message except `HumanMessage` and `AIMessage`. The UI expands a trace entry only when its class name is `ToolMessage`, and the expander body is that message's content. The trace is drawn for the latest reply. Earlier chat rows stay as plain text.

The same `thread_id` keeps the checkpointer history for that process. Streamlit stores a `uuid4` on the session. Clearing the chat, or flipping the web-search toggle, calls `reset_agent`, which builds a new agent and a new thread id.

## Tools

| Tool | Defined in | Behavior |
| --- | --- | --- |
| `web_search` | `tools.py` | `DuckDuckGoSearchRun().run(query)`. No API key in this repo. Failures return `Search error: ...`. Omitted when web search is off. |
| `sql_query` | `tools.py` | If the uppercased query contains `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, or `CREATE`, returns `Error: Only SELECT queries are allowed.` Otherwise calls `run_query`. |
| `get_db_schema` | `tools.py` | Returns `Table: employees` plus the `CREATE TABLE` text from `sqlite_master`. |
| `calculator` | `tools.py` | `numexpr.evaluate(expression)`. Floats are rounded to 2 decimals. If numexpr raises, the same string is passed to `eval` with `__builtins__` disabled. |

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

## Tests

```bash
python -m unittest discover -s tests -v
```

`tests/test_groq_model.py` checks the default model id, a `GROQ_MODEL` override, and that `create_agent` passes the override into `ChatGroq`. The test patches `ChatGroq`, `create_react_agent`, and `MemorySaver`, so it does not call Groq.

The repo has no pytest config, no linter config, and no `.github/workflows` directory.

## Layout

```
app.py                 Streamlit UI
agent.py               ChatGroq, create_react_agent, MemorySaver, CLI
tools.py               web_search, sql_query, get_db_schema, calculator
utils/db_utils.py      SQLite path, run_query, get_schema
utils/formatting.py    currency, percent, and truncate helpers (nothing imports them)
seed_db.py             builds workforce.db
workforce.db           committed synthetic database
tests/test_groq_model.py
requirements.txt
.env.example           GROQ_API_KEY, GROQ_MODEL
.streamlit/config.toml dark theme, port 8501, headless, usage stats off
Dockerfile             Hugging Face Spaces, port 7860
```

`requirements.txt` installs `langchain`, `langchain-core`, `langchain-community`, `langchain-groq`, `langgraph`, `langchain-openai`, `ddgs`, `numexpr`, `faker`, `streamlit`, and `python-dotenv`. Repo code imports `langchain`, `langchain_core`, `langchain_community`, `langchain_groq`, `langgraph`, `numexpr`, `faker`, `streamlit`, and `dotenv`. Nothing in the repo imports `langchain_openai` or `ddgs`. `web_search` calls `DuckDuckGoSearchRun` from `langchain_community`.

## Limits

- Memory is the in-process `MemorySaver`. It ends when the process exits, and the UI drops it on clear or when the web-search toggle changes.
- The SQL guard is a case-insensitive substring check for those six words. Any other query text is executed as written. Large selects come back in full.
- The calculator's fallback is `eval` with empty builtins. The `sum([...])` example in the tool docstring fails: numexpr raises `ValueError` (`forbidden control characters` on the square brackets), then the fallback raises `NameError` because `sum` is missing.
- `utils/formatting.py` is unused.
- Anyone who can open the Streamlit or Docker port can query the local file.

## Hugging Face Space

https://huggingface.co/spaces/sanjana231100/workforce-ai-agent

The front matter above sets `sdk: docker` and `app_file: app.py`. `GROQ_API_KEY` still has to be present in the environment. It is not copied into the image.

## Author

Sanjana · [github.com/sanjana231100](https://github.com/sanjana231100)
