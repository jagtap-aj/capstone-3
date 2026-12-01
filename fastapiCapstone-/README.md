# Device API

A small modular FastAPI service for registering and managing network devices. Routes handle HTTP requests, the service layer applies device rules, and the SQLAlchemy repository stores devices and alerts in SQLite.

Device and alert data is stored in `netpulse.db` and persists across application restarts. Tables are created at startup.

## Setup

From the project root, create and activate a virtual environment, then install the dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Run

Start the development server from the project root:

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
- `PATCH /devices/{device_id}/status` updates a device to `online` or `offline`.
- `GET /alerts` lists offline alerts. An alert is created when an existing device changes from `online` to `offline`.
- `GET /health` returns `{"status":"ok"}`.

Device types are `router`, `switch`, or `server`; IP addresses must be IPv4. Status defaults to `online` when omitted during registration.

## Tests

Run the service tests from the project root:

```bash
python -m pytest -q
```
