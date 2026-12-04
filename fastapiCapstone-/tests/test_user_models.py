from datetime import datetime, timezone

import pytest
from pydantic import ValidationError
from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, create_engine, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.database import Base
from app.db.models import AlertRow, DeviceRow, UserRow
from app.schemas import LoginRequest, TokenResponse, UserResponse


def test_create_all_adds_users_without_replacing_existing_tables(tmp_path) -> None:
	engine = create_engine(f"sqlite:///{tmp_path / 'existing.db'}")
	legacy_metadata = MetaData()
	legacy_devices = Table(
		"devices",
		legacy_metadata,
		Column("device_id", String, primary_key=True),
		Column("name", String, nullable=False),
		Column("device_type", String, nullable=False),
		Column("ip_address", String, nullable=False),
		Column("status", String, nullable=False),
	)
	legacy_alerts = Table(
		"alerts",
		legacy_metadata,
		Column("id", Integer, primary_key=True, autoincrement=True),
		Column("device_id", String, nullable=False),
		Column("message", String, nullable=False),
		Column("timestamp", DateTime(timezone=True), nullable=False),
	)
	legacy_metadata.create_all(bind=engine)
	created_at = datetime(2026, 12, 4, tzinfo=timezone.utc)
	with engine.begin() as connection:
		connection.execute(legacy_devices.insert(), {
			"device_id": "router-01",
			"name": "Router",
			"device_type": "router",
			"ip_address": "192.168.1.1",
			"status": "online",
		})
		connection.execute(legacy_alerts.insert(), {
			"device_id": "router-01",
			"message": "Existing alert",
			"timestamp": created_at,
		})

	try:
		Base.metadata.create_all(bind=engine)
		with Session(engine) as session:
			device = session.get(DeviceRow, "router-01")
			alerts = session.scalars(select(AlertRow)).all()
			assert device is not None and device.name == "Router"
			assert len(alerts) == 1 and alerts[0].message == "Existing alert"
			assert inspect(engine).has_table("users")
	finally:
		engine.dispose()


def test_username_has_unique_index(tmp_path) -> None:
	engine = create_engine(f"sqlite:///{tmp_path / 'users.db'}")
	Base.metadata.create_all(bind=engine)
	try:
		indexes = inspect(engine).get_indexes("users")
		assert any(
			index["unique"] and index["column_names"] == ["username"]
			for index in indexes
		)

		with Session(engine) as session:
			session.add(UserRow(username="viewer", hashed_password="hash-1", role="viewer"))
			session.flush()
			session.add(UserRow(username="viewer", hashed_password="hash-2", role="admin"))
			with pytest.raises(IntegrityError):
				session.flush()
	finally:
		engine.dispose()


def test_created_at_default_is_utc() -> None:
	column = UserRow.__table__.c.created_at
	assert column.type.timezone
	assert column.default is not None
	assert column.default.arg(None).utcoffset().total_seconds() == 0


def test_user_role_is_constrained_by_database(tmp_path) -> None:
	engine = create_engine(f"sqlite:///{tmp_path / 'user-role.db'}")
	Base.metadata.create_all(bind=engine)
	try:
		with Session(engine) as session:
			session.add(UserRow(username="operator", hashed_password="hash", role="owner"))
			with pytest.raises(IntegrityError):
				session.flush()
	finally:
		engine.dispose()


def test_user_response_never_exposes_password_hash() -> None:
	created_at = datetime.now(timezone.utc)
	user = UserRow(
		username="viewer",
		hashed_password="sensitive-password-hash",
		role="viewer",
		is_active=True,
		created_at=created_at,
	)

	response = UserResponse.model_validate(user)

	assert response.model_dump() == {
		"username": "viewer",
		"role": "viewer",
		"is_active": True,
		"created_at": created_at,
	}
	assert "sensitive-password-hash" not in response.model_dump_json()
	assert "hashed_password" not in UserResponse.model_json_schema()["properties"]


def test_login_and_token_schemas_validate_expected_fields() -> None:
	login = LoginRequest(username=" viewer ", password=" test-password ")
	token = TokenResponse(access_token="opaque-token")

	assert login.username == "viewer"
	assert login.password == " test-password "
	assert token.model_dump() == {
		"access_token": "opaque-token",
		"token_type": "bearer",
	}
	with pytest.raises(ValidationError):
		LoginRequest(username=" ", password="password")
