import pytest
from fastapi.testclient import TestClient

from app.services.device_service import DEFAULT_PAGE_SIZE


def test_filters_search_order_and_pagination(client: TestClient) -> None:
	devices = [
		{"device_id": "z", "name": "Core Router", "device_type": "router", "ip_address": "192.168.1.1", "status": "online"},
		{"device_id": "a", "name": "Branch Router", "device_type": "router", "ip_address": "192.168.1.2", "status": "offline"},
		{"device_id": "m", "name": "Core Switch", "device_type": "switch", "ip_address": "10.0.0.1", "status": "online"},
	]
	for device in devices:
		assert client.post("/devices", json=device).status_code == 201

	response = client.get("/devices", headers={"X-Request-ID": "listing"})
	assert response.headers["X-Request-ID"] == "listing"
	assert [device["device_id"] for device in response.json()] == ["a", "m", "z"]
	assert [device["device_id"] for device in client.get(
		"/devices", params={"status": "online"}
	).json()] == ["m", "z"]
	assert [device["device_id"] for device in client.get(
		"/devices", params={"status": "offline"}
	).json()] == ["a"]
	assert [device["device_id"] for device in client.get(
		"/devices", params={"device_type": "router"}
	).json()] == ["a", "z"]
	assert [device["device_id"] for device in client.get(
		"/devices", params={"device_type": "switch"}
	).json()] == ["m"]
	assert client.get("/devices", params={"device_type": "server"}).json() == []
	assert [device["device_id"] for device in client.get(
		"/devices", params={"status": "online", "device_type": "router", "search": "CORE"}
	).json()] == ["z"]
	assert [device["device_id"] for device in client.get(
		"/devices", params={"search": "192.168.1"}
	).json()] == ["a", "z"]
	assert [device["device_id"] for device in client.get(
		"/devices", params={"search": "core", "limit": 1, "offset": 1}
	).json()] == ["z"]
	assert client.get("/devices", params={"status": "offline", "device_type": "switch"}).json() == []


def test_offset_without_limit_uses_default_and_no_pagination_returns_all(client: TestClient) -> None:
	for index in reversed(range(DEFAULT_PAGE_SIZE + 5)):
		assert client.post("/devices", json={
			"device_id": f"device-{index:02}", "name": "Device",
			"device_type": "server", "ip_address": "10.0.0.1",
		}).status_code == 201

	all_devices = client.get("/devices").json()
	page = client.get("/devices", params={"offset": 2}).json()
	assert len(all_devices) == DEFAULT_PAGE_SIZE + 5
	assert [device["device_id"] for device in all_devices] == [
		f"device-{index:02}" for index in range(DEFAULT_PAGE_SIZE + 5)
	]
	assert page == all_devices[2:2 + DEFAULT_PAGE_SIZE]
	assert client.get("/devices", params={"offset": 0}).json() == all_devices[:DEFAULT_PAGE_SIZE]
	assert client.get("/devices", params={"limit": 2}).json() == all_devices[:2]


@pytest.mark.parametrize("params", [
	{"limit": 0}, {"limit": 101}, {"offset": -1},
	{"status": "unknown"}, {"device_type": "unknown"},
])
def test_invalid_parameters_return_422(client: TestClient, params: dict) -> None:
	response = client.get("/devices", params=params, headers={"X-Request-ID": "invalid"})
	assert response.status_code == 422
	assert response.headers["X-Request-ID"] == "invalid"
