# HabitLens

[![CI](https://github.com/nimeslug/habitlens/actions/workflows/ci.yml/badge.svg)](https://github.com/nimeslug/habitlens/actions/workflows/ci.yml)

A multimodal system that reads paper habit-tracker sheets from photos,
analyzes them statistically, and makes them queryable through an AI agent.

## Getting started

Requirements: Python 3.11+, Docker Desktop.

```powershell
# 1. Virtual environment and dependencies
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pre-commit install

# 2. Configuration
copy .env.example .env   # then set your own password in .env

# 3. Database (PostgreSQL 17 + pgvector)
docker compose up -d

# 4. Database schema
alembic upgrade head

# 5. Reference data: copy the example to data/private/ and edit it for your own habits
python -m habitlens.seed examples/habits.example.yaml

# 6. Tests
pytest                       # all tests (needs the database)
pytest -m "not integration"  # unit tests only


## Run the API with Docker

The API can run in a container next to the database:

```powershell
docker compose up -d --build
```

On start the API container applies the migrations and views, then serves the API.
Interactive docs: http://localhost:8000/docs
```


## Web UI

```powershell
cd web
npm install
npm run dev   # http://localhost:5173, needs the API on port 8000
```
