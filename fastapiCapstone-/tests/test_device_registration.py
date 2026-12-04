import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.db.models import DeviceRow


@pytest.fixture
def device_payload() -> dict[str, str]:
	return {
		"device_id": "router-01",
		"name": "Main router",
		"device_type": "router",
		"ip_address": "192.168.1.10",
	}


def test_registration_returns_created_device_and_commits_sqlite_record(
	client: TestClient,
	test_engine: Engine,
	device_payload: dict[str, str],
) -> None:
	response = client.post(
		"/devices",
		json=device_payload,
		headers={"X-Request-ID": "register-device"},
	)

	assert response.status_code == 201
	assert response.headers["X-Request-ID"] == "register-device"
	assert response.json() == {
		**device_payload,
		"status": "online",
	}
	with Session(test_engine) as session:
		row = session.scalar(select(DeviceRow).where(DeviceRow.device_id == "router-01"))
	assert row is not None
	assert (row.name, row.device_type, row.ip_address, row.status) == (
		"Main router", "router", "192.168.1.10", "online",
	)


def test_duplicate_registration_returns_conflict_with_useful_detail(
	client: TestClient,
	device_payload: dict[str, str],
) -> None:
	assert client.post("/devices", json=device_payload).status_code == 201

	response = client.post("/devices", json=device_payload)

	assert response.status_code == 409
	assert response.json() == {"detail": "Device 'router-01' already exists"}


@pytest.mark.parametrize(
	("field", "value"),
	[
		("name", ""),
		("name", "   "),
		("device_type", "firewall"),
		("ip_address", "not-an-ip"),
		("ip_address", "2001:db8::1"),
	],
)
def test_registration_rejects_invalid_name_type_and_ip(
	client: TestClient,
	device_payload: dict[str, str],
	field: str,
	value: str,
) -> None:
	device_payload[field] = value

	response = client.post("/devices", json=device_payload)

	assert response.status_code == 422
	assert any(field in str(error["loc"]) for error in response.json()["detail"])


@pytest.mark.parametrize("field", ["device_id", "name", "device_type", "ip_address"])
def test_registration_requires_device_identity_and_network_fields(
	client: TestClient,
	device_payload: dict[str, str],
	field: str,
) -> None:
	del device_payload[field]

	response = client.post("/devices", json=device_payload)

	assert response.status_code == 422
	assert any(field in str(error["loc"]) for error in response.json()["detail"])


def test_registration_trims_device_name(
	client: TestClient,
	device_payload: dict[str, str],
) -> None:
	device_payload["name"] = "  Main router  "

	response = client.post("/devices", json=device_payload)

	assert response.status_code == 201
	assert response.json()["name"] == "Main router"
