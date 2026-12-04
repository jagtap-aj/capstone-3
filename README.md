# Device API

A small modular FastAPI service for registering and managing network devices. Routes handle HTTP requests, the service layer applies device rules, and the SQLAlchemy repository stores devices and alerts in SQLite.

Device, alert, and user data persists in `netpulse.db` across restarts.

The API also creates a `users` table through the existing SQLAlchemy
`Base.metadata.create_all()` startup path. This adds the table to an existing
SQLite database without replacing device or alert records. No accounts are
seeded automatically.

## Setup

From the project root, create and activate a virtual environment, then install the dependencies:

```bash
cd fastapiCapstone-
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Run

On first startup, the service creates a strong random `JWT_SECRET_KEY` in a
local `.env` file with owner-only permissions. `.env` is ignored by Git. For
deployment, configure `JWT_SECRET_KEY` through the deployment's secret manager;
it must contain at least 32 characters. There is no hardcoded signing-key
fallback. `.env.example` contains placeholders only.

`JWT_ALGORITHM` is fixed to `HS256` in application configuration and access
tokens expire after 30 minutes. `CORS_ORIGINS` is a comma-separated allow-list;
the defaults are the Vite origins `http://localhost:5173` and
`http://127.0.0.1:5173`. Configure only the exact frontend origins used by your
deployment. The API permits `GET`, `POST`, and `PATCH` and the configured
`Authorization`, `Content-Type`, and `X-Request-ID` headers (alongside
browser-standard CORS-safelisted headers). Credentials are not enabled for
cross-origin requests.

Start the development server from the project root after configuring the key:

```bash
python -m uvicorn app.main:app --reload --port 8001
```

Open [http://127.0.0.1:8001/docs](http://127.0.0.1:8001/docs) for the interactive Swagger UI. The generated OpenAPI document is at [http://127.0.0.1:8001/openapi.json](http://127.0.0.1:8001/openapi.json).

Run the standalone asynchronous probe timing demo from the project root (no database or API server required):

```bash
python -m examples.async_probe_demo
```

## Endpoints

- `POST /auth/login` accepts a JSON `username` and `password`, verifies the Argon2 password hash, and returns a 30-minute bearer token. Invalid credentials receive the same `401` response.
- `GET /auth/me` returns the authenticated user's username, role, active state, and creation time; it never includes password material.
- `POST /devices` registers a device and returns `201`. Its JSON body requires `device_id`, `name`, `device_type`, and `ip_address`; `status` is optional and defaults to `online`. Names must contain non-whitespace text, device types must be `router`, `switch`, or `server`, and IP addresses must be IPv4. Reusing an existing `device_id` returns `409`; invalid or missing fields return `422`.
- `GET /devices` lists registered devices, sorted by device ID. Optional `status` and `device_type` filters combine with a case-insensitive `search` of names and IP addresses. `limit` (1–100) and `offset` (0 or greater) paginate the results; without either, all matches are returned. An offset without a limit uses a page size of 20.
- `GET /devices/summary` returns device totals, status counts, and sorted unique device types.
- `GET /devices/{device_id}` retrieves a device.
- `PATCH /devices/{device_id}/status` updates a device to `online` or `offline`.
- `GET /alerts` lists offline alerts. An alert is created when an existing device changes from `online` to `offline`.
- `GET /health` returns `{"status":"ok"}`.

| Route | Access |
|---|---|
| `/health`, `/docs`, `/redoc`, `/openapi.json` | Public |
| `POST /auth/login` | Public |
| `GET /auth/me` | Authenticated active user |
| `GET /devices`, `/devices/summary`, `/devices/{device_id}`, `/devices/{device_id}/probe` | Authenticated viewer or admin |
| `GET /alerts` | Authenticated viewer or admin |
| `POST /devices` | Admin only |
| `PATCH /devices/{device_id}/status` | Admin only |

Protected routes use `Authorization: Bearer <token>`. Invalid credentials or
tokens return a generic `401` with `WWW-Authenticate: Bearer`; insufficient
permissions return `403`. The probe is simulated and does not change devices
or create alerts. `/health`, login, and local API docs remain public.

Every HTTP response includes `X-Content-Type-Options: nosniff`,
`X-Frame-Options: DENY`, and
`Referrer-Policy: strict-origin-when-cross-origin`.

Device types are `router`, `switch`, or `server`; IP addresses must be IPv4. Status defaults to `online` when omitted during registration.

## Provisioning a user

Set strong passwords locally in the ignored `fastapiCapstone-/.env` file.
Never send them in chat or commit the file. `.env.example` contains only
placeholders; copy it to `.env`, replace `JWT_SECRET_KEY` and both demo
passwords with local values, and retain the generated `JWT_SECRET_KEY` from
first startup. Each demo password must be 12–1024 characters:

```bash
cp .env.example .env
# Edit .env locally. Do not paste passwords into chat or source control.
python -m scripts.seed_users
```

The script creates active `admin` and `viewer` users with Argon2 password
hashes. It inserts only missing usernames and never changes an existing
account's password, role, or active status. Re-running it is safe: existing
accounts are skipped. It reports only inserted/skipped counts and does not
print passwords or hashes.

## Demo devices

From `fastapiCapstone-`, run `python -m scripts.seed_devices` to add the 15 demo devices to the same `./netpulse.db` used by the application. The script creates missing tables, assigns new IDs, and skips a demo row if its name or IP address already exists; existing records are never modified. It prints inserted and skipped counts. Run the application and script from the same directory to use the same database.

## Dashboard

Start the API on `127.0.0.1:8001` as described above. In a separate terminal, from the repository root:

```bash
cd frontend
npm install
npm run dev
```

Open the URL printed by Vite. The sign-in screen posts to `/api/auth/login`;
the Vite proxy strips `/api` and forwards the request to `/auth/login` on
`http://127.0.0.1:8001`. After login, the dashboard requests `/api/auth/me`
before fetching protected inventory, summary, and alert data. For a different
backend URL, set the frontend build-time `VITE_API_BASE_URL`; bearer tokens
remain in memory and are sent only to that configured API origin. The profile
and token are never saved in browser storage. Logging out clears both and
aborts outstanding dashboard requests.

Admins see device registration and status controls; viewers receive read-only
controls. The API remains the authorization boundary. Search, status and type
filters, summary analytics, and the alerts panel use the existing protected
API routes. The simulated probe is read-only and has no dashboard write
control. The proxy is for Vite development; production must provide an
equivalent `/api` reverse proxy or configure the API base URL. Confirm that the
production frontend origin is included in backend `CORS_ORIGINS`.

The persistent demo accounts are now seeded: `admin` and `viewer`. The seeder
was run twice: the first run inserted two users and the second skipped both.
Live API checks verified login and safe profile responses for both accounts,
viewer device reads, and a viewer write denial. Admin write operations are
covered using isolated-database tests so the persistent inventory is not
modified. Browser checks confirmed the unauthenticated login screen, generic
invalid-credentials message, password visibility toggle, cleared password
field after submit, and no horizontal overflow at a 375px viewport.

## Tests

Run the service tests from the project root:

```bash
python -m pytest -q
```

The backend baseline was 78 passing tests (the reference count of 54 did not
match this workspace). Current backend tests cover persistence, authentication,
authorization, validation, CORS (both Vite origins), security headers, and
credential redaction. Latest verification: **107 backend tests passed** with one upstream
Starlette/httpx deprecation warning; `npm run build` passed. The persistent
database contains 15 devices, 0 alerts, and 2 active demo users (`admin` and
`viewer`).
