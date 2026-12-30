# LogLens

A small log monitor with alerts.

A Python agent reads server log lines and sends them to the LogLens API.
The API saves the lines, runs rules on them, and opens an alert when it sees
a bad pattern. A web page shows recent lines and open alerts.

## How it works

```
 log file ──► agent.py ──HTTP──► FastAPI (POST /events) ──► SQLite
                                   │
                                   └─► detectors ──► alerts ──► web page
```

## Rules for version 1

| Rule | Fires when | Severity |
|---|---|---|
| `brute_force` | 5 or more `401` on `/login` from one IP within 60 s | high |
| `server_errors` | 10 or more `5xx` from any IP within 60 s | medium |
| `scanner` | 20 or more `404` from one IP within 60 s | low |

## Layout

```
loglens/
├── agent/            reads a log file, sends new lines (Task 3)
├── backend/          FastAPI app, SQLite, detectors, tests
├── frontend/         React + Vite page (Task 5)
└── sample-logs/      fake logs with an attack inside (Task 3)
```

## Status

- [x] Task 1: repo skeleton and `GET /health`
- [ ] Task 2: events table and `POST /events`
- [ ] Task 3: the agent and sample logs
- [ ] Task 4: brute-force rule and tests
- [ ] Task 5: alerts list and live page

## Run the backend

```
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload
```

Then open http://localhost:8000/health. You should see `{"ok":true}`.
API docs are at http://localhost:8000/docs.

## Run the tests

```
cd backend
pytest -q
```
