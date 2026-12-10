---
title: Workforce AI Agent
emoji: 🤖
colorFrom: purple
colorTo: blue
sdk: docker
app_file: app.py
pinned: false
---

# 🤖 Workforce AI Agent

A ReAct agent that answers workforce questions over a local SQLite database, DuckDuckGo web search, and a calculator.

Built with **Python · LangChain · LangGraph · Groq · SQLite · DuckDuckGo · Streamlit · HuggingFace Spaces**.

---

## 💡 Example Query

> "How many contractors in the Engineering department earn above $80k, and what percentage is that of total headcount?"

The agent can:
1. Query the local SQLite workforce database
2. Read the `employees` schema when it needs the column names
3. Use the calculator for the percentage
4. Return an answer, with the tool trace for that turn shown in the chat UI

---

## 🏗️ Architecture

```
User → Streamlit Chat UI → LangGraph create_react_agent (ReAct)
                                    ↕
                         ┌───────────────────────────┐
                         │  web_search (DuckDuckGo)  │
                         │  sql_query (workforce.db) │
                         │  get_db_schema            │
                         │  calculator (numexpr)     │
                         └───────────────────────────┘
                         LLM: Groq openai/gpt-oss-120b (GROQ_MODEL)
```

`agent.py` builds the agent with LangGraph `create_react_agent` and a `MemorySaver` checkpointer (one thread id per conversation). LangChain supplies the tools and the Groq chat model.

The sidebar toggle can turn web search off. That mode keeps `sql_query`, `get_db_schema`, and `calculator`.

---

## 🚀 Quick Start

### 1. Clone the repo
```bash
git clone https://github.com/sanjana231100/workforce-ai-agent.git
cd workforce-ai-agent
```

### 2. Create and activate virtual environment
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies
```bash
pip install -r requirements.txt
```

### 4. Set up environment variables
```bash
cp .env.example .env
# Edit .env and set GROQ_API_KEY
```

`agent.py` loads `.env` with `python-dotenv` and passes `GROQ_API_KEY` to `ChatGroq`. `GROQ_MODEL` is optional. When it is unset, the model is `openai/gpt-oss-120b`.

### 5. Seed the database
```bash
python seed_db.py
```

This writes `workforce.db`: 200 synthetic employees from Faker (fixed seed). It is not real workforce data. A copy of the database is already in the repo; run the script again to regenerate it.

### 6. Run the app
```bash
streamlit run app.py
```

Open [http://localhost:8501](http://localhost:8501) in your browser.

---

## 📁 Project Structure

```
workforce-ai-agent/
├── app.py              # Streamlit chat UI
├── agent.py            # LangGraph ReAct agent (Groq)
├── tools.py            # web search, SQL, schema, calculator
├── seed_db.py          # Faker script that writes workforce.db
├── workforce.db        # SQLite database (200 Faker-generated employees)
├── utils/
│   ├── db_utils.py     # Database connection helper
│   └── formatting.py   # Result formatting helpers
├── .streamlit/
│   └── config.toml     # Streamlit theme and local port
├── .env.example        # GROQ_API_KEY and GROQ_MODEL placeholders
├── tests/
│   └── test_groq_model.py  # offline check that GROQ_MODEL is read
├── requirements.txt
├── .gitignore
└── Dockerfile          # HuggingFace Spaces (port 7860)
```

---

## 🛠️ Tech Stack

| Layer | Technology |
|-------|-----------|
| UI | Streamlit |
| Agent | LangGraph `create_react_agent` with LangChain tools |
| LLM | Groq `openai/gpt-oss-120b` (`GROQ_MODEL` overrides it) |
| Web search | DuckDuckGo (no API key) |
| Database | SQLite, 200 Faker-generated employees |
| Calculator | numexpr |
| Deployment | HuggingFace Spaces (Docker) |

`employees` columns: `id`, `name`, `department`, `role`, `employment_type`, `salary`, `location`, `years_experience`, `hire_date`, `performance_rating`.

`employment_type` is `full-time` or `contractor`. `performance_rating` is `Exceeds Expectations`, `Meets Expectations`, `Below Expectations`, or `Outstanding`. Departments in the seed script: Engineering, Finance, Human Resources, Sales, Marketing, Operations, Legal, IT.

`sql_query` blocks `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, and `CREATE`.

---

## 🌐 Live Demo

Deployed on HuggingFace Spaces: https://huggingface.co/spaces/sanjana231100/workforce-ai-agent

---

## 👩‍💻 Author

**Sanjana** · [github.com/sanjana231100](https://github.com/sanjana231100)
