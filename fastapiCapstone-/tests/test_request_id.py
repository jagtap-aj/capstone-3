import asyncio
import json
import logging
import re
from datetime import datetime
from uuid import UUID

import pytest
import structlog
from fastapi import Request
from fastapi.responses import Response
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

import app.main as main
from app.db.models import AlertRow, DeviceRow


@pytest.mark.parametrize("request_id", ["a", "A0_-z", "x" * 64])
def test_valid_request_ids_are_returned(client: TestClient, request_id: str) -> None:
    response = client.get("/health", headers={"X-Request-ID": request_id})
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["X-Request-ID"] == request_id


@pytest.mark.parametrize("request_id", [None, "", "x" * 65, "abc.def", "bad value"])
def test_invalid_or_missing_request_ids_are_replaced(
    client: TestClient, request_id: str | None
) -> None:
    headers = {} if request_id is None else {"X-Request-ID": request_id}
    response = client.get("/health", headers=headers)
    generated = response.headers["X-Request-ID"]
    assert response.status_code == 200
    assert re.fullmatch(r"[0-9a-f]{32}", generated)
    assert UUID(hex=generated).version == 4
    assert generated != request_id


@pytest.mark.parametrize("incoming", [None, "supplied-id", "invalid.id"])
def test_rendered_logs_include_matching_request_id(
    client: TestClient, incoming: str | None,
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture,
) -> None:
    logger = logging.getLogger("app")
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    monkeypatch.setattr(logger, "handlers", [handler])
    headers = {} if incoming is None else {"X-Request-ID": incoming}
    try:
        response = client.get("/devices/absent", headers=headers)
    finally:
        handler.close()
    assert response.status_code == 404
    request_id = response.headers["X-Request-ID"]
    if incoming == "supplied-id":
        assert request_id == incoming
    else:
        assert re.fullmatch(r"[0-9a-f]{32}", request_id)
        assert UUID(hex=request_id).version == 4
        assert request_id != incoming
    logs = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    assert [entry["event"] for entry in logs] == ["device_error", "request_completed"]
    assert [entry["level"] for entry in logs] == ["warning", "info"]
    for entry in logs:
        assert entry["request_id"] == request_id
        assert datetime.fromisoformat(entry["timestamp"]).utcoffset().total_seconds() == 0


def test_request_id_matches_logs_on_success_and_error(
    client: TestClient, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    logger = logging.getLogger("app")
    monkeypatch.setattr(logger, "handlers", [caplog.handler])
    caplog.set_level(logging.INFO, logger=logger.name)
    created = client.post(
        "/devices",
        headers={"X-Request-ID": "request-123"},
        json={
            "device_id": "router-01",
            "name": "Router",
            "device_type": "router",
            "ip_address": "192.168.1.1",
        },
    )
    missing = client.get("/devices/absent", headers={"X-Request-ID": "bad.value"})
    invalid = client.post("/devices", json={})

    assert created.status_code == 201
    assert created.headers["X-Request-ID"] == "request-123"
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Device 'absent' was not found"}
    assert invalid.status_code == 422
    assert re.fullmatch(r"[0-9a-f]{32}", invalid.headers["X-Request-ID"])
    events = [json.loads(record.getMessage()) for record in caplog.records if record.name.startswith("app.")]
    events = [e for e in events if e["event"] in ("device_registered", "device_error")]
    assert [event["event"] for event in events] == ["device_registered", "device_error"]
    assert events[0]["request_id"] == created.headers["X-Request-ID"]
    assert events[1]["request_id"] == missing.headers["X-Request-ID"]
    assert events[1]["request_id"] != "bad.value"


def test_workflow_events_share_request_context_without_duplicates(
    client: TestClient, test_engine: Engine,
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    logger = logging.getLogger("app")
    monkeypatch.setattr(logger, "handlers", [caplog.handler])
    caplog.set_level(logging.INFO, logger="app")
    payload = {
        "device_id": "router-01",
        "name": "private name",
        "device_type": "router",
        "ip_address": "192.168.1.1",
    }

    created = client.post("/devices", json=payload, headers={"X-Request-ID": "register"})
    assert created.status_code == 201
    duplicate = client.post("/devices", json=payload, headers={"X-Request-ID": "duplicate"})
    assert duplicate.status_code == 409
    offline = client.patch(
        "/devices/router-01/status", json={"status": "offline"},
        headers={"X-Request-ID": "offline"},
    )
    assert offline.status_code == 200 and offline.json()["status"] == "offline"
    repeated = client.patch(
        "/devices/router-01/status", json={"status": "offline"},
        headers={"X-Request-ID": "repeated"},
    )
    assert repeated.status_code == 200
    online = client.patch(
        "/devices/router-01/status", json={"status": "online"},
        headers={"X-Request-ID": "online"},
    )
    assert online.status_code == 200 and online.json()["status"] == "online"
    alerts = client.get("/alerts")
    assert alerts.status_code == 200 and len(alerts.json()) == 1
    with Session(test_engine) as session:
        persisted_alerts = session.scalars(select(AlertRow)).all()
        persisted_device = session.get(DeviceRow, "router-01")
        assert len(persisted_alerts) == 1
        assert persisted_alerts[0].device_id == "router-01"
        assert persisted_device is not None and persisted_device.status == "online"

    records = [
        r for r in caplog.records
        if r.name in ("app.routes.devices", "app.services.device_service")
    ]
    events = [json.loads(r.getMessage()) for r in records]
    assert [(e["event"], e["request_id"]) for e in events] == [
        ("device_registration_requested", "register"),
        ("device_registered", "register"),
        ("device_registration_requested", "duplicate"),
        ("device_status_changed", "offline"),
        ("offline_alert_created", "offline"),
        ("device_status_changed", "online"),
    ]
    assert [r.name for r in records] == [
        "app.routes.devices",
        "app.services.device_service",
        "app.routes.devices",
        "app.services.device_service",
        "app.services.device_service",
        "app.services.device_service",
    ]
    assert all(e["level"] == "info" and set(e) == {
        "event", "level", "timestamp", "device_id", "request_id"
    } for e in events)
    assert all(e["device_id"] != payload["device_id"] for e in events)


def test_context_cleared_before_and_after_success_and_exception() -> None:
    async def run() -> None:
        request = Request({
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": [(b"x-request-id", b"test-id")],
        })

        async def success(_: Request) -> Response:
            assert structlog.contextvars.get_contextvars() == {"request_id": "test-id"}
            return Response()

        async def fail(_: Request) -> Response:
            assert structlog.contextvars.get_contextvars() == {"request_id": "test-id"}
            raise RuntimeError("failure")

        for callback in (success, fail):
            structlog.contextvars.bind_contextvars(stale="previous-request")
            if callback is success:
                response = await main.request_id_middleware(request, callback)
                assert response.headers["X-Request-ID"] == "test-id"
            else:
                with pytest.raises(RuntimeError, match="failure"):
                    await main.request_id_middleware(request, callback)
            assert structlog.contextvars.get_contextvars() == {}

    asyncio.run(run())


def test_concurrent_requests_have_isolated_context() -> None:
    async def run() -> None:
        ready = asyncio.Event()
        seen = []

        async def request_with_id(request_id: str) -> None:
            request = Request({
                "type": "http",
                "method": "GET",
                "path": "/",
                "headers": [(b"x-request-id", request_id.encode())],
            })

            async def handle(_: Request) -> Response:
                seen.append(structlog.contextvars.get_contextvars()["request_id"])
                if len(seen) == 2:
                    ready.set()
                await ready.wait()
                assert structlog.contextvars.get_contextvars()["request_id"] == request_id
                return Response()

            response = await main.request_id_middleware(request, handle)
            assert response.headers["X-Request-ID"] == request_id
            assert structlog.contextvars.get_contextvars() == {}

        await asyncio.gather(request_with_id("first"), request_with_id("second"))
        assert sorted(seen) == ["first", "second"]

    asyncio.run(run())
