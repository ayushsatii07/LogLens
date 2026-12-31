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
├── agent/            reads a log file, sends new lines
├── backend/          FastAPI app, SQLite, detectors, tests
├── frontend/         React + Vite page (Task 5)
└── sample-logs/      fake logs with an attack inside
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
- [ ] Task 10: deploy and demo replay script (replay script and Render blueprint are in the repo; live deploy pending)

## Run the backend

```
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload
```

Copy `backend/.env.example` to `backend/.env` and fill in real values. Export
them before you start the server:

```
export LOGLENS_API_KEY=your-key
export LOGLENS_USER=admin
export LOGLENS_PASSWORD=your-password
uvicorn app.main:app --reload
```

`LOGLENS_SESSION_SECRET` is optional. It signs the session cookie. If it is
empty, the key is made from `LOGLENS_PASSWORD`. Set a long random string in
production.

Then open http://localhost:8000/health. You should see `{"ok":true}`.
API docs are at http://localhost:8000/docs.

The database file is `backend/loglens.db` by default. Set `LOGLENS_DB` to use
another path.

## API (Task 2)

`POST /events` saves one event or a list. It needs the `X-API-Key` header.
Without it you get `401`.

```
curl -X POST http://localhost:8000/events \
  -H "X-API-Key: $LOGLENS_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"ts":"2026-12-29T10:15:02Z","source":"web-1","ip":"203.0.113.7","method":"POST","path":"/login","status":401,"message":"Failed login for admin","raw":"…"}'
```

The reply is `{"saved":1}`.

After saving, `POST /events` runs the three detectors on the new events:

- `brute_force` (high): 5 or more `401` on `/login` from one IP within 60 s.
- `server_errors` (medium): 10 or more `5xx` from any IP within 60 s. The
alert has no IP.
- `scanner` (low): 20 or more `404` from one IP within 60 s.

Alerts are saved in the `alerts` table. If the same rule and IP already has an
open alert, the new lines add to its `count` and update `last_seen`; no second
alert is made.

`GET /events?limit=50` returns the newest events first:
`{"count":1,"events":[...]}`. `limit` must be 1 to 500. Add `ip=203.0.113`
to get only events whose IP contains that text.

`GET /alerts?limit=50` returns the open alerts, newest activity first:
`{"count":1,"alerts":[...]}`. Alerts with status `ack` are not in the list.
Add `severity=high`, `medium` or `low` to get only alerts with that severity.

`GET /stats/events-per-minute?minutes=30` counts events per UTC minute. It
returns the newest `minutes` minutes that have data, oldest first, for the
chart on the live page:
`{"count":2,"events":15,"buckets":[{"minute":"2026-12-29T10:15","count":3}, ...]}`.
`minutes` must be 1 to 120.

`POST /alerts/{id}/ack` marks one alert as read: its status changes from
`open` to `ack`, and it leaves the open list. The reply is the alert. You can
call it again without an error. A missing id gives `404`.

## Login (Task 9)

The dashboard has one user. Set `LOGLENS_USER` and `LOGLENS_PASSWORD` on the
server. The login page calls `POST /auth/login` with `{"username": ...,
"password": ...}`. The reply sets an HTTP-only cookie `loglens_session`, and
it lasts 12 hours.

- `GET /auth/me` returns `{"user": "admin"}` when the cookie is good, else `401`.
- `POST /auth/logout` clears the cookie.
- Without a good cookie, `GET /events`, `GET /alerts`,
  `POST /alerts/{id}/ack` and `GET /stats/events-per-minute` give `401`.
- `POST /events` still uses the `X-API-Key` header for the agent. `GET /health`
  is open.

A wrong user or password gives `401`. If login is not set up (no user, no
password, or password `change-me`), login gives `503`.

```
curl -c cookies.txt -X POST http://localhost:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"your-password"}'
curl -b cookies.txt http://localhost:8000/alerts
```

## Run the agent (Task 3)

The agent reads `sample-logs/auth.log` (app auth log) and `sample-logs/web.log`
(nginx access log). Every 5 s it sends new lines to `POST /events`.

```
export LOGLENS_API_KEY=your-key
python3 agent/agent.py
```

The agent uses `agent/config.toml` if it exists. If not, it uses
`agent/config.example.toml`: `api_url = "http://localhost:8000"`,
`poll_seconds = 5`, and the two sample logs. Copy the example to
`config.toml` to change these values. `LOGLENS_API_KEY` overrides `api_key`.

File positions are saved in `agent/state.json`. Stop and start the agent:
it continues from the saved position and does not send old lines again.
If the API is down or the key is wrong, the agent keeps the old position and
tries the same lines on the next poll.

To try it, start the backend, start the agent, and then run
`curl localhost:8000/events?limit=5`. The newest lines appear first.

Sample log lines:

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

## Run the frontend (Task 5)

Start the backend on port 8000 and the agent first. Then:

```
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. First you see the sign-in page. Log in with
`LOGLENS_USER` and `LOGLENS_PASSWORD`. Use "Sign out" to leave.

![Login page](docs/screenshots/login.png)

After login, the page shows two lists: open alerts and recent events. It calls
`GET /events` and `GET /alerts` every 3 s. In dev, Vite sends `/auth`,
`/events`, `/alerts` and `/stats` to the backend on port 8000. Each alert has a
"Mark as read" button. It calls `POST /alerts/{id}/ack`, and the alert leaves
the open list. When the cookie is gone or old, the page goes back to the
sign-in form.

The alerts panel has a severity filter (All, High, Medium, Low). The events
panel has an IP search box. A small bar chart at the top shows events per
minute for the newest 30 minutes with data. Hover over a bar to see the exact
count.

![Live page](docs/screenshots/live.png)

## Demo mode: replay the sample logs (Task 10)

`agent/replay.py` sends the sample logs to the API fast, so the dashboard fills
in about 10 seconds. It moves and shrinks the event times so the whole log fits
in the newest 20 minutes. Then it sends the 200 lines in batches placed at the
quiet gaps of the log, so a burst of lines stays in one batch and the rules
fire. The three alerts (brute_force, server_errors, scanner) and the chart then
appear.

```
export LOGLENS_API_KEY=your-key
python3 agent/replay.py

# Against a deployed backend, again and again:
python3 agent/replay.py --api-url https://loglens-api.onrender.com --loop
```

Options: `--api-url` and `--api-key` (default: the agent config and
`LOGLENS_API_KEY`), `--logs-dir`, `--seconds` (default 10), `--span-minutes`
(default 20), `--loop`, `--pause` (default 5) and `--config`.

## Deploy (Task 10)

`render.yaml` is a Render blueprint with two free services:

- `loglens-api`: the FastAPI backend from `backend/`, start command
  `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, health check `/health`.
- `loglens-web`: the static frontend from `frontend/`, built with
  `npm ci && npm run build` and served from `dist`.

Steps:

1. Open https://render.com/deploy?repo=https://github.com/ayushsatii07/LogLens
   and sign in with GitHub.
2. Type a value for `LOGLENS_API_KEY` (any long random text; the agent and the
   replay script use it) and `LOGLENS_PASSWORD` (the dashboard password).
   `LOGLENS_USER` is `admin`.
3. Click "Deploy Blueprint" and wait for both services.
4. If Render gives the services other names, change the two URLs in the
   blueprint and deploy again: `LOGLENS_CORS_ORIGINS` on the backend is the
   frontend URL, and `VITE_API_BASE` on the frontend is the backend URL.
5. Fill the demo data: `LOGLENS_API_KEY=... python3 agent/replay.py
   --api-url https://<backend>`. Open the frontend URL, sign in as `admin`, and
   the alerts show up in about 10 seconds.

Settings for a frontend on another origin:

- `LOGLENS_CORS_ORIGINS` (backend): comma-separated origins that may call the
  API, for example `https://loglens-web.onrender.com`. Empty means no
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

Any static host works for the frontend (Render, Vercel, Netlify, GitHub Pages):
set `VITE_API_BASE` to the backend URL at build time, and add the site origin
to `LOGLENS_CORS_ORIGINS` on the backend.

## Run the tests

```
cd backend
pytest -q
```

The tests also cover the agent (`app/tests/test_agent.py`), the replay script
(`app/tests/test_replay.py`), the sample logs, the detectors
(`app/tests/test_detectors.py`), the login (`app/tests/test_auth.py`) and the
CORS and cookie settings for deploy (`app/tests/test_deploy.py`).
