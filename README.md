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
- [x] Task 2: events table and `POST /events`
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

Copy `backend/.env.example` to `backend/.env` and set `LOGLENS_API_KEY` to a
long random string. Export it before you start the server:

```
export LOGLENS_API_KEY=your-key
uvicorn app.main:app --reload
```

Then open http://localhost:8000/health. You should see `{"ok":true}`.
API docs are at http://localhost:8000/docs.

The database file is `backend/loglens.db` by default. Set `LOGLENS_DB` to use
another path.

## API (Task 2)

`POST /events` saves one event or a list. It needs the `X-API-Key` header.
Without it you get `401`.

```
curl -X POST http://localhost:8000/events \
  -H "X-API-Key: $LOGLLENS_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"ts":"2026-12-29T10:15:02Z","source":"web-1","ip":"203.0.113.7","method":"POST","path":"/login","status":401,"message":"Failed login for admin","raw":"…"}'
```

The reply is `{"saved":1}`.

`GET /events?limit=50` returns the newest events first:
`{"count":1,"events":[...]}`. `limit` must be 1 to 500.

## Run the tests

```
cd backend
pytest -q
```
