import asyncio
import json
import logging
from hashlib import sha256
from types import SimpleNamespace

import pytest
from fastapi import Request
from fastapi.responses import Response
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

import app.main as main
from app.db.models import AlertRow, DeviceRow
from app.logging_config import configure_logging
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository


@pytest.fixture
def events(caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch):
    logger = logging.getLogger("app")
    monkeypatch.setattr(logger, "handlers", [caplog.handler])
    caplog.set_level(logging.INFO, logger="app")
    configure_logging()
    return caplog


def read_events(caplog: pytest.LogCaptureFixture) -> list[dict]:
    return [json.loads(r.getMessage()) for r in caplog.records if r.name.startswith("app.")]


def test_completions_domain_warnings_and_privacy(client: TestClient, events) -> None:
    payload = {
        "device_id": "router-01",
        "name": "private-body-value",
        "device_type": "router",
        "ip_address": "192.168.1.1",
    }
    responses = [
        client.post("/devices?token=private-query", json=payload, headers={"X-Request-ID": "one"}),
        client.post("/devices?token=private-query", json=payload, headers={"X-Request-ID": "two"}),
        client.get("/devices/absent?token=private-query", headers={"X-Request-ID": "three"}),
        client.get("/unmatched?token=private-query", headers={"X-Request-ID": "four"}),
        client.post("/devices?token=private-query", json={}, headers={"X-Request-ID": "five"}),
    ]
    assert [r.status_code for r in responses] == [201, 409, 404, 404, 422]
    assert responses[1].json() == {"detail": "Device 'router-01' already exists"}
    assert responses[2].json() == {"detail": "Device 'absent' was not found"}

    logged = read_events(events)
    completions = [e for e in logged if e["event"] == "request_completed"]
    assert [(e["request_id"], e["method"], e["path"], e["status_code"]) for e in completions] == [
        ("one", "POST", "/devices", 201),
        ("two", "POST", "/devices", 409),
        ("three", "GET", "/devices/{device_id}", 404),
        ("four", "GET", "/unmatched", 404),
        ("five", "POST", "/devices", 422),
    ]
    assert all(e["level"] == "info" and isinstance(e["duration_ms"], (int, float))
               and e["duration_ms"] >= 0 for e in completions)
    warnings = [e for e in logged if e["level"] == "warning"]
    assert [(e["request_id"], e["error_type"], e["device_id"]) for e in warnings] == [
        ("two", "DeviceAlreadyExistsError", sha256(b"router-01").hexdigest()),
        ("three", "DeviceNotFoundError", sha256(b"absent").hexdigest()),
    ]
    assert all(set(e) == {"event", "level", "timestamp", "request_id", "error_type", "device_id"}
               for e in warnings)
    assert "private-query" not in str(logged)
    assert "private-body-value" not in str(logged)


def test_unexpected_error_is_reraised_with_sanitized_trace_and_single_completion(
    client: TestClient, events, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken_get_device(self, device_id):
        raise RuntimeError("sensitive-password database://user:token@host")

    monkeypatch.setattr(SQLAlchemyDeviceRepository, "get_device", broken_get_device)
    response = client.get("/devices/router-01?token=hidden", headers={"X-Request-ID": "failure"})
    assert response.status_code == 500
    logged = read_events(events)
    failures = [e for e in logged if e["event"] == "request_failed"]
    completed = [e for e in logged if e["event"] == "request_completed"]
    assert len(failures) == len(completed) == 1
    assert failures[0]["level"] == "error"
    assert failures[0]["request_id"] == "failure"
    assert failures[0]["error_type"] == "RuntimeError"
    assert failures[0]["stack_trace"]
    assert any(frame["function"] == "broken_get_device" for frame in failures[0]["stack_trace"])
    assert all(set(frame) == {"file", "line", "function"} for frame in failures[0]["stack_trace"])
    assert completed[0]["status_code"] == 500
    assert completed[0]["path"] == "/devices/{device_id}"
    assert completed[0]["request_id"] == "failure"
    assert "sensitive-password" not in str(logged)
    assert "database://" not in str(logged)
    assert "token=hidden" not in str(logged)


def test_duration_uses_perf_counter_milliseconds(
    events, monkeypatch: pytest.MonkeyPatch
) -> None:
    ticks = iter([100.0, 100.125])
    monkeypatch.setattr(main, "time", SimpleNamespace(perf_counter=lambda: next(ticks)))
    request = Request({
        "type": "http",
        "method": "GET",
        "path": "/unknown",
        "query_string": b"token=hidden",
        "headers": [(b"x-request-id", b"timed")],
    })

    async def call_next(_: Request) -> Response:
        return Response(status_code=204)

    response = asyncio.run(main.request_id_middleware(request, call_next))
    assert response.status_code == 204
    completions = [e for e in read_events(events) if e["event"] == "request_completed"]
    assert len(completions) == 1
    assert completions[0]["duration_ms"] == 125.0
    assert completions[0]["path"] == "/unknown"
    assert completions[0]["request_id"] == "timed"


def test_failed_alert_creation_rolls_back_sqlite_transaction(
    client: TestClient, test_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = {
        "device_id": "router-rollback",
        "name": "Router",
        "device_type": "router",
        "ip_address": "192.168.1.1",
    }
    assert client.post("/devices", json=payload).status_code == 201

    def broken_save_alert(self, alert):
        raise RuntimeError("injected alert failure")

    monkeypatch.setattr(SQLAlchemyDeviceRepository, "save_alert", broken_save_alert)
    response = client.patch("/devices/router-rollback/status", json={"status": "offline"})
    assert response.status_code == 500
    with Session(test_engine) as session:
        device = session.get(DeviceRow, "router-rollback")
        assert device is not None and device.status == "online"
        assert session.scalars(select(AlertRow)).all() == []


def test_login_failures_never_log_credentials(client: TestClient, events) -> None:
	response = client.post(
        "/auth/login",
        json={"username": "sensitive-user", "password": "sensitive-password"},
        headers={"X-Request-ID": "login-redaction"},
	)

	assert response.status_code == 401
	logged = read_events(events)
	assert "sensitive-user" not in str(logged)
	assert "sensitive-password" not in str(logged)
	assert any(event["event"] == "login_rejected" for event in logged)
