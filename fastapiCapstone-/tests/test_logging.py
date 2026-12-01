import json
import logging
from datetime import datetime
from hashlib import sha256

import pytest
import structlog
from fastapi.testclient import TestClient
from app.logging_config import configure_logging, redact_sensitive_fields
from app.models import DeviceCreate
from app.repositories.device_repository import InMemoryDeviceRepository
from app.services.device_service import DeviceNotFoundError, DeviceService


def digest(device_id: str) -> str:
    return sha256(device_id.encode("utf-8")).hexdigest()


@pytest.fixture
def capture_events(caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch):
    configure_logging()
    logger = logging.getLogger("app.services.device_service")
    monkeypatch.setattr(logger, "propagate", False)
    logger.addHandler(caplog.handler)
    try:
        yield
    finally:
        logger.removeHandler(caplog.handler)


def event_records(caplog: pytest.LogCaptureFixture) -> list[dict]:
    records = [r for r in caplog.records if r.name == "app.services.device_service"]
    events = [json.loads(r.getMessage()) for r in records]
    for record, event in zip(records, events):
        assert {"event", "level", "timestamp", "device_id"} <= set(event)
        assert set(event) <= {"event", "level", "timestamp", "device_id", "request_id"}
        assert event["level"] == record.levelname.lower()
        assert datetime.fromisoformat(event["timestamp"]).utcoffset().total_seconds() == 0
    return events


def test_logging_configuration_is_idempotent_and_preserves_uvicorn_handlers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_logger = logging.getLogger("app")
    uvicorn_logger = logging.getLogger("uvicorn")
    uvicorn_handlers = list(uvicorn_logger.handlers)
    root_handlers = list(logging.getLogger().handlers)
    monkeypatch.setattr(app_logger, "handlers", [])
    monkeypatch.setattr(app_logger, "level", logging.NOTSET)
    monkeypatch.setattr(app_logger, "propagate", False)

    configure_logging()
    handlers = list(app_logger.handlers)
    configure_logging()

    assert app_logger.level == logging.INFO
    assert len(handlers) == 1
    assert app_logger.handlers == handlers
    assert uvicorn_logger.handlers == uvicorn_handlers
    assert logging.getLogger().handlers == root_handlers
    handlers[0].close()


def test_logging_configuration_respects_existing_logger_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_logger = logging.getLogger("app")
    handler = logging.NullHandler()
    monkeypatch.setattr(app_logger, "handlers", [handler])
    monkeypatch.setattr(app_logger, "level", logging.DEBUG)

    configure_logging()

    assert app_logger.level == logging.DEBUG
    assert app_logger.handlers == [handler]


def test_json_output_is_one_line_and_filters_context(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    app_logger = logging.getLogger("app")
    service_logger = logging.getLogger("app.services.device_service")
    monkeypatch.setattr(app_logger, "handlers", [])
    monkeypatch.setattr(app_logger, "level", logging.NOTSET)
    monkeypatch.setattr(app_logger, "propagate", True)
    monkeypatch.setattr(service_logger, "handlers", [])
    monkeypatch.setattr(service_logger, "level", logging.NOTSET)
    monkeypatch.setattr(service_logger, "propagate", True)
    configure_logging()
    configure_logging()
    structlog.contextvars.bind_contextvars(password="private", token="private")
    try:
        service = DeviceService(InMemoryDeviceRepository())
        service.register(
            DeviceCreate(
                device_id="router-01",
                name="private name",
                device_type="router",
                ip_address="192.168.1.1",
            )
        )
        with pytest.raises(DeviceNotFoundError):
            service.get_device("missing-device")
    finally:
        structlog.contextvars.unbind_contextvars("password", "token")
        for handler in app_logger.handlers:
            handler.close()

    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 1
    events = [json.loads(line) for line in lines]
    assert [(e["event"], e["level"], e["device_id"]) for e in events] == [
        ("device_registered", "info", digest("router-01")),
    ]
    for event in events:
        assert set(event) == {"event", "level", "timestamp", "device_id", "password", "token"}
        assert event["password"] == event["token"] == "***"
        assert datetime.fromisoformat(event["timestamp"]).utcoffset().total_seconds() == 0


def test_fake_token_is_redacted_in_json_output(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    app_logger = logging.getLogger("app")
    monkeypatch.setattr(app_logger, "handlers", [])
    monkeypatch.setattr(app_logger, "level", logging.NOTSET)
    configure_logging()
    try:
        structlog.get_logger("app.redaction_test").info(
            "redaction_demo", token="DEMO-DO-NOT-USE", device_id="RTR-TEST"
        )
    finally:
        for handler in app_logger.handlers:
            handler.close()

    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 1
    event = json.loads(lines[0])
    assert event["token"] == "***"
    assert event["device_id"] == "RTR-TEST"
    assert "DEMO-DO-NOT-USE" not in lines[0]


@pytest.mark.parametrize("key", [
    "password", "PASSWORD", "token", "ToKeN", "api_key",
    "API_KEY", "authorization", "Authorization", "secret", "SECRET",
])
def test_sensitive_field_matching_is_case_insensitive_and_exact(key: str) -> None:
    event = {
        key: "fake-value",
        "device_id": "RTR-TEST",
        "token_hint": "safe-value",
    }
    logger = logging.getLogger("app.redaction_test")
    result = redact_sensitive_fields(logger, "info", event)
    assert result[key] == "***"
    assert result["device_id"] == "RTR-TEST"
    assert result["token_hint"] == "safe-value"


def test_http_events_and_exception_responses(
    client: TestClient, caplog: pytest.LogCaptureFixture, capture_events
) -> None:
    caplog.set_level(logging.INFO, logger="app.services.device_service")
    device_id = "password=secret-token\nforged"
    payload = {
        "device_id": device_id,
        "name": "private-password",
        "device_type": "router",
        "ip_address": "192.168.1.10",
        "status": "online",
    }

    response = client.post("/devices", json=payload)
    assert response.status_code == 201
    assert response.json() == payload
    duplicate = client.post("/devices", json=payload)
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": f"Device '{device_id}' already exists"}
    for path, method in [
        ("/devices/missing-device", "get"),
        ("/devices/missing-device/probe", "get"),
        ("/devices/missing-device/status", "patch"),
    ]:
        kwargs = {"json": {"status": "offline"}} if method == "patch" else {}
        missing = getattr(client, method)(path, **kwargs)
        assert missing.status_code == 404
        assert missing.json() == {"detail": "Device 'missing-device' was not found"}

    events = event_records(caplog)
    assert [(e["event"], e["level"], e["device_id"]) for e in events] == [
        ("device_registered", "info", digest(device_id)),
    ]
    assert all("secret" not in str(e) and "password" not in str(e) for e in events)


def test_missing_device_after_status_lookup_raises_without_service_warning(
    caplog: pytest.LogCaptureFixture, capture_events
) -> None:
    class DisappearingRepository(InMemoryDeviceRepository):
        def update_status(self, device_id, status):
            return None

    caplog.set_level(logging.WARNING, logger="app.services.device_service")
    service = DeviceService(DisappearingRepository())
    service.register(
        DeviceCreate(
            device_id="router-01",
            name="Router",
            device_type="router",
            ip_address="192.168.1.1",
        )
    )
    with pytest.raises(DeviceNotFoundError, match="was not found"):
        service.update_status("router-01", "offline")
    events = event_records(caplog)
    assert events == []


def test_untrusted_missing_id_is_not_logged_verbatim(
    caplog: pytest.LogCaptureFixture, capture_events
) -> None:
    service = DeviceService(InMemoryDeviceRepository())
    device_id = "password=secret-token\nforged"
    caplog.set_level(logging.WARNING, logger="app.services.device_service")

    with pytest.raises(DeviceNotFoundError):
        service.get_device(device_id)

    events = event_records(caplog)
    assert events == []


def test_failed_registration_does_not_log_success(
    caplog: pytest.LogCaptureFixture, capture_events
) -> None:
    class FailingRepository(InMemoryDeviceRepository):
        def add_device(self, device):
            raise RuntimeError("repository failure")

    service = DeviceService(FailingRepository())
    caplog.set_level(logging.INFO, logger="app.services.device_service")
    device = DeviceCreate(
        device_id="router-01",
        name="Router",
        device_type="router",
        ip_address="192.168.1.1",
    )

    with pytest.raises(RuntimeError, match="repository failure"):
        service.register(device)

    assert not [r for r in caplog.records if r.name == "app.services.device_service"]


def test_failed_alert_creation_does_not_log_alert_created(
    caplog: pytest.LogCaptureFixture, capture_events
) -> None:
    class FailingAlertRepository(InMemoryDeviceRepository):
        def save_alert(self, alert):
            raise RuntimeError("alert failure")

    service = DeviceService(FailingAlertRepository())
    service.register(
        DeviceCreate(
            device_id="router-01",
            name="Router",
            device_type="router",
            ip_address="192.168.1.1",
        )
    )
    caplog.clear()
    caplog.set_level(logging.INFO, logger="app.services.device_service")

    with pytest.raises(RuntimeError, match="alert failure"):
        service.update_status("router-01", "offline")

    assert [event["event"] for event in event_records(caplog)] == ["device_status_changed"]
