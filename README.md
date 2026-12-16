# HabitLens

[![CI](https://github.com/nimeslug/habitlens/actions/workflows/ci.yml/badge.svg)](https://github.com/nimeslug/habitlens/actions/workflows/ci.yml)

HabitLens turns photos of a paper habit tracker into a queryable database.

Every month I fill in a printed sheet by hand: 12 habits × 31 days of X marks, a
"Total Points" row, a sleep chart and a short note. HabitLens reads the photo with
computer vision, lets me review the result in a web UI, stores it in PostgreSQL and
analyzes it with SQL. The next step is an AI agent that answers questions about the
data in natural language.

![Monthly completion rates in the HabitLens web UI (synthetic demo data)](docs/screenshot.png)

## How it works

```mermaid
flowchart LR
    photo[Photo of the sheet] --> rectify[Rectify<br/>find and flatten<br/>both tables]
    rectify --> grid[Grid<br/>find rows and columns]
    grid --> marks[Marks<br/>X or empty per cell]
    grid --> sleep[Sleep chart<br/>dots to hours]
    marks --> draft[Draft CSV<br/>+ overlay image]
    sleep --> draft
    draft --> review[Human review<br/>web UI]
    review --> db[(PostgreSQL<br/>+ SQL views)]
    db --> api[FastAPI]
    api --> ui[React UI]
    api -.-> agent[AI agent<br/>planned]
```

1. **Read** (`habitlens.vision`): OpenCV finds the two tables, corrects the
   perspective, locates the grid lines and measures the ink in every cell. The sleep
   chart's dots are converted to hours.
2. **Review** (`web/`): the reader's output is a *draft*. The UI shows what the reader
   saw next to an editable table and checks it: X counts are compared with the
   handwritten Total Points, so only the days that disagree need a closer look.
3. **Store** (`habitlens.import_sheet`): an accepted draft is loaded into PostgreSQL.
   Handwritten row labels ("Under 5hrs of ST", "under 5 hours of screen time") are
   normalized and linked to habit definitions.
4. **Analyze** (`src/habitlens/sql/views`): SQL views for monthly completion, streaks,
   sleep per night, and habits on short vs. long sleep.

## Reader accuracy

Measured against three hand-labelled months:

| | Result |
|---|---|
| X marks: accuracy | 99.7% |
| X marks: recall / precision | 100% / 99.2% |
| Sleep: mean absolute error | 0.11 h |
| Sleep: within ±0.5 h | 97.5% |

The remaining errors are erased marks and smudges. Instead of tuning the rule-based
reader further, every month goes through human review, where the Total Points check
catches them.

## Design decisions

- **Human in the loop.** The reader suggests, a person confirms. Suggested row labels
  start with `?` and a draft cannot be accepted until they are verified.
- **Uncertainty is kept, not hidden.** A cell can be `x`, empty or `?` (unsure), so
  completion rates are ranges (`50%–57%`), not a single guessed number. Days that were
  not tracked (e.g. travel) are stored as such, not as "not done".
- **Habits as formulas.** A row like "(HT) Coffee+Care" means *(herbal tea OR coffee)
  AND care*. Definitions are stored in conjunctive normal form, so the same habit can
  be counted across months even when the sheet's rows change.
- **Reversible.** A loaded month can be exported back to CSV and reopened for review;
  a round-trip test guarantees that export is the exact inverse of import.
- **Code public, data private.** Photos, labels and habit lists live in `data/`, which
  is ignored by git and by Docker. Tests use synthetic sheets drawn with OpenCV.

## Tech stack

Python 3.12 · OpenCV · NumPy · PostgreSQL 17 + pgvector · SQLAlchemy 2 · Alembic ·
FastAPI · React 19 · TypeScript · Vite · Vitest · Docker Compose · GitHub Actions ·
pytest · Ruff · pre-commit

## Project layout

```text
src/habitlens/
  vision/        photo reader: rectify, grid, marks, sleep chart, drafts, evaluation
  domain/        pure logic: label normalization, CNF definitions, sheet CSV, sleep
  sql/views/     analysis views
  api.py         FastAPI app (months, completion)
  api_drafts.py  draft review endpoints
web/             React review and analysis UI
migrations/      Alembic migrations
examples/        example habit definitions
tests/           pytest suite (unit + integration against PostgreSQL)
```

## Getting started

Requirements: Python 3.11+, Docker Desktop, Node.js (for the web UI).

```powershell
# 1. Virtual environment and dependencies
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pre-commit install

# 2. Configuration
copy .env.example .env   # then set your own password in .env

# 3. Database and API (PostgreSQL 17 + pgvector)
docker compose up -d --build

# 4. Habit definitions: copy the example to data/private/ and edit it
python -m habitlens.seed examples/habits.example.yaml

# 5. Tests
pytest                       # all tests (needs the database)
pytest -m "not integration"  # unit tests only
```

On start the API container applies the migrations and views.
Interactive API docs: http://127.0.0.1:8000/docs

### Web UI

```powershell
cd web
npm install
npm run dev   # http://localhost:5173
```

Put a photo at `data/raw/YYYY-MM.jpg`, open **Fotoğraflar** (Photos), create a draft,
review it and accept it.

### Demo data

`python -m habitlens.demo` creates a separate `habitlens_demo` database with the
example habits and three synthetic months. To browse it, run the API against it:

```powershell
docker compose stop api
$env:POSTGRES_DB = "habitlens_demo"; $env:DATA_DIR = "data/demo"
uvicorn habitlens.api:app --port 8000
```

## Roadmap

- [x] Database schema, habit definitions, CSV import
- [x] SQL analysis views
- [x] Photo reader and its evaluation
- [x] API, Docker, review UI
- [ ] AI agent: natural-language questions answered with the SQL views as tools
- [ ] RAG over the monthly notes with pgvector
- [ ] Learned cell and sleep classifiers, compared with the rule-based reader
