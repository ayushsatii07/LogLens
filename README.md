# LogLens

A small log monitor with alerts.

Live demo: https://loglens-web-7vkb.onrender.com (sign in as `admin`).
The free service sleeps when it is idle, so the first visit can take about a
minute.

A Python agent reads server log lines and sends them to the LogLens API. The API
saves the lines, runs three rules on them, and opens an alert when it sees a
bad pattern. A React page shows the alerts, the recent lines and a chart of
events per minute, behind a login.

```
 log file ──► agent.py ──HTTP──► FastAPI (POST /events) ──► SQLite
                                   │
                                   └─► detectors ──► alerts ──► web page
```

## How it works

```mermaid
flowchart LR
    A["auth.log, web.log"] --> B["agent.py<br/>new lines every 5 s"]
    R["replay.py<br/>demo: all lines in 10 s"] --> C
    B -->|"POST /events + X-API-Key"| C["FastAPI backend"]
    C --> D[("SQLite<br/>events, alerts")]
    C --> E["detectors<br/>brute_force, server_errors, scanner"]
    E --> D
    F["React dashboard<br/>login, chart, alerts, events"] -->|"login, session cookie"| C
    F -->|"GET /events, /alerts, /stats"| C
```

1. The agent reads `sample-logs/auth.log` and `sample-logs/web.log`, parses new
   lines into events, and sends them to `POST /events` with the `X-API-Key`
   header. It remembers the file position, so a restart does not resend lines.
2. The API saves the events in SQLite and runs the three rules on the new
   lines. If a rule fires, it saves an alert. An open alert for the same rule
   and IP gets more lines added; no second alert is made.
3. The React page logs in with the user and password, then calls
   `GET /events`, `GET /alerts` and `GET /stats/events-per-minute` every 3 s.

## Rules for version 1

| Rule | Fires when | Severity |
|---|---|---|
| `brute_force` | 5 or more `401` on `/login` from one IP within 60 s | high |
| `server_errors` | 10 or more `5xx` from any IP within 60 s | medium |
| `scanner` | 20 or more `404` from one IP within 60 s | low |

The detectors are pure functions in `backend/app/detectors/`. They take a list
of events and return a list of alerts, with no database and no network, so
they are easy to test.

## Stack

- **Backend:** Python 3.12, FastAPI, SQLite with plain SQL, pytest.
- **Agent:** Python and `httpx`, no framework.
- **Frontend:** React 19, Vite, TypeScript. The bar chart is a small flex box
  chart, with no chart library.
- **CI:** GitHub Actions runs `pytest` on each push.
- **Deploy:** a Render blueprint with a web service and a static site.

## Screenshots

![Login page](docs/screenshots/login.png)

The sign-in page. The dashboard needs a session cookie, so this form comes
first.

![Live page](docs/screenshots/live.png)

The live page after the agent sends the sample logs: the events-per-minute
chart, three open alerts (`brute_force`, `server_errors`, `scanner`) and the
recent events. Each alert has a "Mark as read" button.

![Live deploy](docs/screenshots/live-render.png)

The live demo on Render after `agent/replay.py`: 200 events in 21 minutes and
three open alerts (`scanner` 22, `server_errors` 12, `brute_force` 7).

![Filtered view](docs/screenshots/filtered.png)

The same page after the demo replay script: the alert filter is set to High
and the event search is set to `203.0.113.7`. Only the brute-force alert and
its 7 failed logins are shown. The chart has 200 events in 21 minutes.

## Setup steps

You need Python 3.12 and Node 20.19 or newer (Vite 7 needs it). Run the
commands from the repo root.

### 1. Backend

```
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
export LOGLENS_API_KEY=your-key
export LOGLENS_USER=admin
export LOGLENS_PASSWORD=your-password
uvicorn app.main:app --reload
```

Open http://localhost:8000/health. You should see `{"ok":true}`. API docs are
at http://localhost:8000/docs.

`backend/.env.example` lists all the settings. The database file is
`backend/loglens.db` by default; set `LOGLENS_DB` to use another path.
`LOGLENS_SESSION_SECRET` is optional. It signs the session cookie. If it is
empty, the key is made from `LOGLENS_PASSWORD`. Set a long random string in
production.

### 2. Send log lines

Option A: the agent reads new lines every 5 s and sends them.

```
export LOGLENS_API_KEY=your-key
python3 agent/agent.py
```

The agent uses `agent/config.toml` if it exists. If not, it uses
`agent/config.example.toml`: `api_url = "http://localhost:8000"`,
`poll_seconds = 5`, and the two sample logs. Copy the example to `config.toml`
to change these values. `LOGLENS_API_KEY` overrides `api_key`. File positions
are saved in `agent/state.json`. If the API is down or the key is wrong, the
agent keeps the old position and tries the same lines on the next poll.

Option B: the demo replay script sends all 200 sample lines in about 10 s.

```
export LOGLENS_API_KEY=your-key
python3 agent/replay.py
python3 agent/replay.py --loop        # again and again
```

`agent/replay.py` moves and shrinks the event times so the whole log fits in
the newest 20 minutes. It splits the lines into batches at the quiet gaps of
the log, so a burst stays in one batch and the rules fire. Options: `--api-url`
and `--api-key`, `--logs-dir`, `--seconds` (default 10), `--span-minutes`
(default 20), `--loop`, `--pause` (default 5) and `--config`.

The sample logs:

```
# auth.log
2026-12-29T10:15:02Z auth-1 203.0.113.7 POST /login 401 Failed login for admin
2026-12-29T10:17:30Z auth-1 198.51.100.20 Session opened for ayush

# web.log
203.0.113.5 - - [29/Dec/2026:10:16:00 +0000] "GET /pricing HTTP/1.1" 200 512 "-" "curl/8.5.0"
```

`auth.log` has 7 failed logins from `203.0.113.7` in 40 s (the brute-force
burst). `web.log` has 12 `500` errors in 44 s and 22 `404`s from one IP in
42 s. The sample logs make three alerts: `brute_force`, `server_errors` and
`scanner`.

### 3. Frontend

```
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. First you see the sign-in page. Log in with
`LOGLENS_USER` and `LOGLENS_PASSWORD`. In dev, Vite sends `/auth`, `/events`,
`/alerts`, `/stats` and `/health` to the backend on port 8000.

After login, the page shows the chart, the open alerts and the recent events,
and refreshes every 3 s. The alerts panel has a severity filter (All, High,
Medium, Low). Each alert has a "Mark as read" button that calls
`POST /alerts/{id}/ack`; the alert then leaves the open list. The events panel
has an IP search box. Hover over a chart bar to see the exact count. Use
"Sign out" to leave. When the cookie is gone or old, the page goes back to the
sign-in form.

### 4. Tests

```
cd backend
pytest -q
```

83 tests cover ingest, the detectors, the sample logs, the agent, the replay
script, alerts, stats, login, CORS and the cookie flags. The frontend build
runs `tsc --noEmit && vite build`:

```
cd frontend
npm run build
```

## API

`POST /events` saves one event or a list. It needs the `X-API-Key` header.
Without it you get `401`. The reply is `{"saved":1}`. After saving, it runs
the three detectors on the new events and saves or updates the alerts.

```
curl -X POST http://localhost:8000/events \
  -H "X-API-Key: $LOGLENS_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"ts":"2026-12-29T10:15:02Z","source":"web-1","ip":"203.0.113.7","method":"POST","path":"/login","status":401,"message":"Failed login for admin","raw":"…"}'
```

| Route | Needs | Result |
|---|---|---|
| `GET /health` | nothing | `{"ok":true}` |
| `POST /events` | `X-API-Key` | `{"saved":1}` |
| `GET /events?limit=50&ip=203.0.113` | cookie | newest events first; `ip` matches part of the IP |
| `GET /alerts?limit=50&severity=high` | cookie | open alerts, newest activity first |
| `POST /alerts/{id}/ack` | cookie | marks an alert as read; `404` if missing |
| `GET /stats/events-per-minute?minutes=30` | cookie | events per UTC minute for the chart |
| `POST /auth/login`, `POST /auth/logout` | nothing | sets or clears the session cookie |
| `GET /auth/me` | cookie | `{"user":"admin"}` |

`limit` is 1 to 500. `severity` is `high`, `medium` or `low`; another value
gives `422`. `minutes` is 1 to 120. The stats route counts the newest minutes
that have data, oldest first:
`{"count":2,"events":15,"buckets":[{"minute":"2026-12-29T10:15","count":3}, ...]}`.
`POST /alerts/{id}/ack` is idempotent: you can call it again without an error.

## Login

The dashboard has one user. Set `LOGLENS_USER` and `LOGLENS_PASSWORD` on the
server. `POST /auth/login` checks them and sets an HTTP-only cookie
`loglens_session` that lasts 12 hours. Without a good cookie, `GET /events`,
`GET /alerts`, `POST /alerts/{id}/ack` and `GET /stats/events-per-minute` give
`401`. A wrong user or password gives `401`. If login is not set up (no user,
no password, or password `change-me`), login gives `503`.

```
curl -c cookies.txt -X POST http://localhost:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"your-password"}'
curl -b cookies.txt http://localhost:8000/alerts
```

## Deploy

`render.yaml` is a Render blueprint with two free services:

- `loglens-api`: the FastAPI backend from `backend/`, start command
  `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, health check `/health`.
  Live at https://loglens-api-97dr.onrender.com.
- `loglens-web`: the static frontend from `frontend/`, built with
  `npm ci && npm run build` and served from `dist`.
  Live at https://loglens-web-7vkb.onrender.com.

Render added a short suffix to both service names, so the two URLs in
`render.yaml` use the live names. Render deploys a service on each push to
`main` that changes its folder (`backend/` or `frontend/`).

Steps:

1. Open https://render.com/deploy?repo=https://github.com/ayushsatii07/LogLens
   and sign in with GitHub.
2. Type a value for `LOGLENS_API_KEY` (any long random text; the agent and the
   replay script use it) and `LOGLENS_PASSWORD` (the dashboard password).
   `LOGLENS_USER` is `admin`.
3. Click "Deploy Blueprint" and wait for both services.
4. If Render gives the services other names, change the two URLs in the
   blueprint and push: `LOGLENS_CORS_ORIGINS` on the backend is the
   frontend URL, and `VITE_API_BASE` on the frontend is the backend URL.
5. Fill the demo data: `LOGLENS_API_KEY=... python3 agent/replay.py
   --api-url https://<backend>`. Open the frontend URL, sign in as `admin`, and
   the alerts show up in about 10 seconds.

Settings for a frontend on another origin:

- `LOGLENS_CORS_ORIGINS` (backend): comma-separated origins that may call the
  API, for example `https://loglens-web-7vkb.onrender.com`. Empty means no
  cross-origin calls. The middleware reads it on each request.
- `LOGLENS_COOKIE_SAMESITE` (backend): `none` for a page on another site. The
  cookie then gets the `Secure` flag and needs HTTPS. `lax` (default) is for
  the same origin or the same site. `LOGLENS_COOKIE_SECURE=1` forces `Secure`
  with `lax`.
- `VITE_API_BASE` (frontend, at build time): the API URL. Empty means the same
  origin (the Vite dev proxy). The page sends cookies with `credentials:
  include`.

The free Render services sleep after 15 minutes without traffic, so the first
visit can take about a minute. The disk is temporary: the SQLite data can be
lost on a restart or a deploy. Run the replay script again to fill the demo.

Render puts Cloudflare in front of the API. Cloudflare returns `403` for a
request body with a path-traversal string like `..%2f..%2fetc/passwd`, so the
sample logs use other `404` probes for the scanner burst. A real agent on
Render must drop or change such lines too.

Any static host works for the frontend (Render, Vercel, Netlify, GitHub Pages):
set `VITE_API_BASE` to the backend URL at build time, and add the site origin
to `LOGLENS_CORS_ORIGINS` on the backend.

## One hard bug

After the first version of the API, the tests passed, but the running server
sometimes answered `500` on `GET /events`, and the next call worked again. The
log said: `sqlite3.ProgrammingError: SQLite objects created in a thread can
only be used in that same thread`. FastAPI ran the dependency that opened the
SQLite connection and the route function in different worker threads, and
Python's `sqlite3` refuses that by default. The fix is in `backend/app/db.py`:
open the connection with `check_same_thread=False` and give each request its
own connection in the `get_conn` dependency, which closes it at the end. No
connection is shared between requests, so the flag is safe. The intermittent
`500`s stopped.

## Layout

```
loglens/
├── agent/
│   ├── agent.py              reads log files, sends new lines
│   ├── replay.py             demo: sends the sample logs in about 10 s
│   └── config.example.toml
├── backend/
│   ├── pyproject.toml
│   ├── .env.example
│   └── app/
│       ├── main.py           FastAPI app + routes
│       ├── db.py             SQLite connection and tables
│       ├── models.py         data shapes (Pydantic)
│       ├── auth.py           API key for agents, login for the dashboard
│       ├── cors.py           cross-origin settings for the deploy
│       ├── ingest.py         POST /events, GET /events
│       ├── alerts.py         GET /alerts, POST /alerts/{id}/ack
│       ├── stats.py          GET /stats/events-per-minute
│       ├── detectors/        brute_force, server_errors, scanner
│       └── tests/            83 pytest tests
├── frontend/
│   ├── index.html, package.json, vite.config.ts
│   └── src/                  App, Login, Live, EventsChart, lib/api.ts
├── sample-logs/              fake logs with the three attacks inside
├── docs/screenshots/         login.png, live.png, live-render.png, filtered.png
├── render.yaml               Render blueprint (API + static page)
└── .github/workflows/ci.yml  runs pytest on each push
```

## Status

- [x] Task 1: repo skeleton and `GET /health`
- [x] Task 2: events table and `POST /events`
- [x] Task 3: the agent and sample logs
- [x] Task 4: brute-force rule and tests
- [x] Task 5: alerts list and live page
- [x] Task 6: `server_errors` and `scanner` rules
- [x] Task 7: `POST /alerts/{id}/ack` and the "Mark as read" button
- [x] Task 8: severity filter, IP search and events-per-minute chart
- [x] Task 9: dashboard login with a session cookie
- [x] Task 10: deploy on Render and demo replay script (live at
  https://loglens-web-7vkb.onrender.com; replay fills the demo in 10 s)
- [x] Task 11: README with diagram, 3 screenshots, setup steps and the hard bug
- [x] Task 12: CI with GitHub Actions runs `pytest` on each push
