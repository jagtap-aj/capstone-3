# Device API

A small modular FastAPI service for registering and managing network devices. Routes handle HTTP requests, the service layer applies device rules, and the SQLAlchemy repository stores devices and alerts in SQLite.

Device and alert data is stored in `netpulse.db` and persists across application restarts. Tables are created at startup.

## Setup

From the project root, create and activate a virtual environment, then install the dependencies:

```bash
cd fastapiCapstone-
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Run

Start the development server from `fastapiCapstone-`:

```bash
python -m uvicorn app.main:app --reload
```

Open [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) for the interactive Swagger UI. The generated OpenAPI document is at [http://127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json).

Uvicorn is the ASGI server; FastAPI is the ASGI application it runs. ASGI supports async endpoints such as the simulated probe. That probe currently performs a synchronous SQLAlchemy lookup inside an `async def` route, which briefly blocks the event loop; this is a small-lab trade-off. For production, use a synchronous `def` route for the database lookup or an async SQLAlchemy stack. The older WSGI interface uses a synchronous request/response model and does not natively support async endpoints.

Run the standalone asynchronous probe timing demo from the project root (no database or API server required):

```bash
python -m examples.async_probe_demo
```

Run the standalone SQLite CRUD demo from the project root; it uses a temporary database:

```bash
python -m examples.sqlite_crud_demo
```

## Endpoints

- `POST /devices` registers a device and returns `201`.
- `GET /devices` lists registered devices.
- `GET /devices/summary` returns device totals, status counts, and sorted unique device types.
- `GET /devices/{device_id}` retrieves a device.
- `GET /devices/{device_id}/probe` returns a simulated reachability result.
- `PATCH /devices/{device_id}/status` updates a device to `online` or `offline`.
- `GET /alerts` lists offline alerts. An alert is created when an existing device changes from `online` to `offline`.
- `GET /health` returns `{"status":"ok"}`.

Device types are `router`, `switch`, or `server`; IP addresses must be IPv4. Status defaults to `online` when omitted during registration.

## Logging

At startup the application configures its named `app` logger at INFO by default,
without replacing Uvicorn's handlers. Each application event is a JSON object
with `event`, `level`, and `timestamp` (UTC ISO 8601). Device events include
`device_id`, a SHA-256 digest rather than the original ID. The digest permits correlation
but is not anonymous for easily guessed IDs. The registration event indicates
that the repository accepted the device, before the request transaction commits.
`device_registration_requested` records a validated registration request,
including duplicate attempts. `device_status_changed` records actual status
transitions; `offline_alert_created` records a successfully staged alert for an
online-to-offline transition. These events also precede the request commit.

For example, a completion event has these fields (the timestamp and duration
are illustrative):

```json
{"event":"request_completed","level":"info","timestamp":"2026-01-01T00:00:00Z","request_id":"lab-trace-401","method":"PATCH","path":"/devices/{device_id}/status","status_code":200,"duration_ms":12.3}
```

`request_id` correlates events from one HTTP request; `device_id` identifies a
device across requests and is logged as a SHA-256 digest. Multiple requests for
the same device can therefore have different request IDs but the same digest.
INFO records successful workflow events and request completion; WARNING records
handled domain errors; ERROR records unexpected exceptions before they are
re-raised.

For HTTP requests, events also include `request_id`, which matches the
`X-Request-ID` response header. An incoming ID is accepted only when it contains
1–64 ASCII letters, digits, underscores, or hyphens; otherwise a new UUID4 hex
ID is generated. Events outside an HTTP request have no request ID.
Unhandled server errors are generated outside FastAPI's HTTP middleware, so
their 500 responses do not receive this header.

Each request produces one `request_completed` event with its method, route
template (or path if unmatched), status code and duration in milliseconds;
query strings and request bodies are not logged. Domain errors emit one
`device_error` warning with the error type and hashed device ID. Unexpected
errors emit `request_failed` with the exception type and stack frames (file
name, line and function only), without exception messages or local variables.

As a last-resort safety net, top-level fields named `password`, `token`,
`api_key`, `authorization`, or `secret` (case-insensitive) are replaced with
`***` before JSON rendering. This does not inspect nested structures or redact
secrets in other fields. Developers must still avoid logging whole request
bodies, personal data, and nested sensitive structures.
Application completion events omit query strings, but Uvicorn's separate access
logs can include request URLs and query strings. Do not put credentials or
personal data in URLs; configure access logging appropriately for deployment.

## Tests

Run the service tests from `fastapiCapstone-`:

```bash
python -m pytest -q
```

HTTP tests override the application session dependency with a temporary SQLite
database, including normal commit and rollback behavior; they do not use
`netpulse.db`.
