from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

import app.security as security
from app.config import JWT_ALGORITHM
from app.db.models import AlertRow, DeviceRow, UserRow
from app.security import create_access_token, hash_password
from scripts.seed_users import seed_users


def create_user(
	engine: Engine,
	username: str,
	role: str = "viewer",
	password: str = "test-password",
	active: bool = True,
) -> str:
	with Session(engine) as session:
		session.add(UserRow(
			username=username,
			hashed_password=hash_password(password),
			role=role,
			is_active=active,
		))
		session.commit()
	return password


def auth_headers(token: str) -> dict[str, str]:
	return {"Authorization": f"Bearer {token}"}


def test_login_returns_token_and_get_me_never_exposes_hash(
	client: TestClient,
	test_engine: Engine,
) -> None:
	password = create_user(test_engine, "profile-viewer")
	response = client.post(
		"/auth/login",
		json={"username": "profile-viewer", "password": password},
	)

	assert response.status_code == 200
	token = response.json()["access_token"]
	claims = jwt.decode(
		token,
		security.JWT_SECRET_KEY,
		algorithms=[JWT_ALGORITHM],
		options={"require": ["sub", "iat", "exp"]},
	)
	assert timedelta(seconds=1790) <= (
		datetime.fromtimestamp(claims["exp"], timezone.utc)
		- datetime.fromtimestamp(claims["iat"], timezone.utc)
	) <= timedelta(seconds=1810)

	profile = client.get("/auth/me", headers=auth_headers(token))

	assert profile.status_code == 200
	assert profile.json()["username"] == "profile-viewer"
	assert profile.json()["role"] == "viewer"
	assert profile.json()["is_active"] is True
	assert "password" not in profile.json()
	assert "hashed_password" not in profile.json()


def test_invalid_unknown_inactive_and_malformed_password_hashes_are_generic_401(
	client: TestClient,
	test_engine: Engine,
) -> None:
	create_user(test_engine, "inactive-viewer", active=False)
	with Session(test_engine) as session:
		session.add(UserRow(
			username="malformed-hash-user",
			hashed_password="not-a-valid-password-hash",
			role="viewer",
		))
		session.commit()
	responses = [
		client.post(
			"/auth/login",
			json={"username": "missing-user", "password": "irrelevant"},
		),
		client.post(
			"/auth/login",
			json={"username": "inactive-viewer", "password": "test-password"},
		),
		client.post(
			"/auth/login",
			json={"username": "malformed-hash-user", "password": "test-password"},
		),
		client.post(
			"/auth/login",
			json={"username": "test-admin", "password": "wrong-password"},
		),
	]

	assert [response.status_code for response in responses] == [401] * 4
	assert {response.json()["detail"] for response in responses} == {
		"Invalid authentication credentials",
	}
	assert all(response.headers["www-authenticate"] == "Bearer" for response in responses)


def test_missing_expired_tampered_and_incomplete_tokens_return_generic_401(
	client: TestClient,
) -> None:
	now = datetime.now(timezone.utc)
	expired_token = jwt.encode(
		{
			"sub": "test-admin",
			"iat": now - timedelta(minutes=60),
			"exp": now - timedelta(minutes=30),
		},
		security.JWT_SECRET_KEY,
		algorithm=JWT_ALGORITHM,
	)
	incomplete_token = jwt.encode(
		{"sub": "test-admin", "exp": now + timedelta(minutes=5)},
		security.JWT_SECRET_KEY,
		algorithm=JWT_ALGORITHM,
	)
	valid_token = create_access_token("test-admin")
	segments = valid_token.split(".")
	signature = segments[-1]
	segments[-1] = ("A" if signature[0] != "A" else "B") + signature[1:]
	tampered_token = ".".join(segments)
	responses = [
		client.get("/devices", headers={"Authorization": ""}),
		client.get("/devices", headers=auth_headers(expired_token)),
		client.get("/devices", headers=auth_headers(tampered_token)),
		client.get("/devices", headers=auth_headers(incomplete_token)),
	]

	assert [response.status_code for response in responses] == [401] * 4
	assert {response.json()["detail"] for response in responses} == {
		"Invalid authentication credentials",
	}
	assert all(response.headers["www-authenticate"] == "Bearer" for response in responses)


def test_user_deletion_and_deactivation_revoke_existing_tokens(
	client: TestClient,
	test_engine: Engine,
) -> None:
	create_user(test_engine, "revoked-user")
	token = create_access_token("revoked-user")
	with Session(test_engine) as session:
		user = session.scalar(select(UserRow).where(UserRow.username == "revoked-user"))
		assert user is not None
		user.is_active = False
		session.commit()

	deactivated = client.get("/auth/me", headers=auth_headers(token))
	assert deactivated.status_code == 401
	with Session(test_engine) as session:
		user = session.scalar(select(UserRow).where(UserRow.username == "revoked-user"))
		assert user is not None
		session.delete(user)
		session.commit()
	deleted = client.get("/auth/me", headers=auth_headers(token))
	assert deleted.status_code == 401


def test_viewer_reads_and_probes_without_side_effects_but_cannot_write(
	client: TestClient,
	test_engine: Engine,
) -> None:
	create_user(test_engine, "test-viewer")
	with Session(test_engine) as session:
		session.add(DeviceRow(
			device_id="viewer-device",
			name="Viewer test device",
			device_type="router",
			ip_address="192.168.1.1",
			status="online",
		))
		session.commit()
	viewer_token = create_access_token("test-viewer")
	viewer_headers = auth_headers(viewer_token)
	before = client.get("/devices/viewer-device", headers=viewer_headers)
	assert before.status_code == 200
	assert client.get("/devices", headers=viewer_headers).status_code == 200
	assert client.get("/devices/summary", headers=viewer_headers).status_code == 200
	assert client.get("/alerts", headers=viewer_headers).status_code == 200

	probe = client.get("/devices/viewer-device/probe", headers=viewer_headers)
	assert probe.status_code == 200
	assert probe.json()["simulated"] is True
	assert client.post(
		"/devices",
		json={
			"device_id": "viewer-write",
			"name": "Not allowed",
			"device_type": "router",
			"ip_address": "192.168.1.2",
		},
		headers=viewer_headers,
	).status_code == 403
	assert client.patch(
		"/devices/viewer-device/status",
		json={"status": "offline"},
		headers=viewer_headers,
	).status_code == 403

	with Session(test_engine) as session:
		device = session.get(DeviceRow, "viewer-device")
		alerts = session.scalars(select(AlertRow)).all()
		assert device is not None and device.status == "online"
		assert alerts == []
	after = client.get("/devices/viewer-device", headers=viewer_headers)
	assert after.json() == before.json()


def test_admin_writes_and_database_role_is_rechecked(
	client: TestClient,
	test_engine: Engine,
) -> None:
	payload = {
		"device_id": "admin-device",
		"name": "Admin device",
		"device_type": "router",
		"ip_address": "192.168.1.3",
	}
	created = client.post("/devices", json=payload)
	assert created.status_code == 201
	updated = client.patch(
		"/devices/admin-device/status",
		json={"status": "offline"},
	)
	assert updated.status_code == 200
	assert updated.json()["status"] == "offline"

	admin_token = client.headers["Authorization"].removeprefix("Bearer ")
	with Session(test_engine) as session:
		admin = session.scalar(select(UserRow).where(UserRow.username == "test-admin"))
		assert admin is not None
		admin.role = "viewer"
		session.commit()
	demoted_write = client.post("/devices", json={
		**payload,
		"device_id": "after-demotion",
	})
	assert demoted_write.status_code == 403
	assert client.patch(
		"/devices/admin-device/status",
		json={"status": "online"},
		headers=auth_headers(admin_token),
	).status_code == 403


def test_seeded_user_logins_and_role_permissions(
	client: TestClient,
	test_engine: Engine,
) -> None:
	admin_password = "admin-seed-test-password"
	viewer_password = "viewer-seed-test-password"
	with Session(test_engine) as session, session.begin():
		assert seed_users(
			session,
			{"admin": admin_password, "viewer": viewer_password},
		) == (2, 0)

	admin_login = client.post(
		"/auth/login",
		json={"username": "admin", "password": admin_password},
	)
	viewer_login = client.post(
		"/auth/login",
		json={"username": "viewer", "password": viewer_password},
	)
	assert admin_login.status_code == viewer_login.status_code == 200
	admin_headers = auth_headers(admin_login.json()["access_token"])
	viewer_headers = auth_headers(viewer_login.json()["access_token"])
	assert client.get("/auth/me", headers=admin_headers).json()["role"] == "admin"
	assert client.get("/auth/me", headers=viewer_headers).json()["role"] == "viewer"

	payload = {
		"device_id": "seeded-admin-device",
		"name": "Seeded admin device",
		"device_type": "router",
		"ip_address": "192.168.1.4",
	}
	assert client.post("/devices", json=payload, headers=admin_headers).status_code == 201
	assert client.patch(
		"/devices/seeded-admin-device/status",
		json={"status": "offline"},
		headers=admin_headers,
	).status_code == 200
	assert client.get("/devices", headers=viewer_headers).status_code == 200
	assert client.post(
		"/devices",
		json={**payload, "device_id": "seeded-viewer-device"},
		headers=viewer_headers,
	).status_code == 403
	assert client.patch(
		"/devices/seeded-admin-device/status",
		json={"status": "online"},
		headers=viewer_headers,
	).status_code == 403
	assert client.get("/devices", headers={"Authorization": ""}).status_code == 401
	assert client.get("/devices", headers=auth_headers("invalid-token")).status_code == 401


def test_health_docs_and_login_remain_public(client: TestClient) -> None:
	client.headers.pop("Authorization", None)
	assert client.get("/health").status_code == 200
	assert client.get("/docs").status_code == 200
	assert client.get("/openapi.json").status_code == 200
	assert client.post(
		"/auth/login",
		json={"username": "missing-user", "password": "irrelevant"},
	).status_code == 401


@pytest.mark.parametrize(
	"origin",
	["http://localhost:5173", "http://127.0.0.1:5173"],
)
def test_configured_cors_allows_frontend_and_denies_unknown_origin(
	client: TestClient,
	origin: str,
) -> None:
	headers = {
		"Origin": origin,
		"Access-Control-Request-Method": "GET",
		"Access-Control-Request-Headers": "authorization,x-request-id",
	}
	allowed = client.options("/devices", headers=headers)
	assert allowed.status_code == 200
	assert allowed.headers["access-control-allow-origin"] == origin
	assert {
		method.strip()
		for method in allowed.headers["access-control-allow-methods"].split(",")
	} == {"GET", "POST", "PATCH"}
	assert {
		header.strip().lower()
		for header in allowed.headers["access-control-allow-headers"].split(",")
	} == {
		"accept",
		"accept-language",
		"authorization",
		"content-language",
		"content-type",
		"x-request-id",
	}

	denied = client.options(
		"/devices",
		headers={**headers, "Origin": "https://untrusted.example"},
	)
	assert denied.status_code == 400
	assert "access-control-allow-origin" not in denied.headers
	denied_method = client.options(
		"/devices",
		headers={**headers, "Access-Control-Request-Method": "DELETE"},
	)
	assert denied_method.status_code == 400


def test_security_headers_are_present_on_success_errors_and_preflight(
	client: TestClient,
) -> None:
	responses = [
		client.get("/health"),
		client.get("/devices", headers={"Authorization": ""}),
		client.options(
			"/devices",
			headers={
				"Origin": "http://localhost:5173",
				"Access-Control-Request-Method": "GET",
			},
		),
	]
	for response in responses:
		assert response.headers["x-content-type-options"] == "nosniff"
		assert response.headers["x-frame-options"] == "DENY"
		assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_device_and_search_length_validation(client: TestClient) -> None:
	payload = {
		"device_id": "d" * 256,
		"name": "Router",
		"device_type": "router",
		"ip_address": "192.168.1.10",
	}
	assert client.post("/devices", json=payload).status_code == 422
	assert client.get("/devices", params={"search": "x" * 256}).status_code == 422
	assert client.get(f"/devices/{'x' * 256}").status_code == 422


def test_local_secret_generation_is_strong_private_and_reused(tmp_path) -> None:
	from app.config import _get_or_create_secret

	env_file = tmp_path / ".env"
	environment: dict[str, str] = {}
	first_secret = _get_or_create_secret(env_file, environment)
	assert len(first_secret) >= 64
	assert environment["JWT_SECRET_KEY"] == first_secret
	assert env_file.stat().st_mode & 0o777 == 0o600

	second_environment: dict[str, str] = {}
	assert _get_or_create_secret(env_file, second_environment) == first_secret


def test_environment_secret_is_not_replaced_or_written_to_file(tmp_path) -> None:
	from app.config import _get_or_create_secret

	env_file = tmp_path / ".env"
	environment = {"JWT_SECRET_KEY": "user-supplied-secret-value-with-32chars"}

	assert _get_or_create_secret(env_file, environment) == environment["JWT_SECRET_KEY"]
	assert not env_file.exists()


def test_short_configured_secret_is_rejected(tmp_path) -> None:
	from app.config import _get_or_create_secret

	with pytest.raises(ValueError, match="at least 32 characters"):
		_get_or_create_secret(tmp_path / ".env", {"JWT_SECRET_KEY": "too-short"})
