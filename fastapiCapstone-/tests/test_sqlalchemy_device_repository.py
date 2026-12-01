from collections.abc import Generator
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

import app.db.database as database
from app.db.database import Base
from app.db.models import AlertRow, DeviceRow
from app.models import AlertResponse, DeviceCreate, DeviceResponse
from app.repositories.sqlalchemy_device_repository import SQLAlchemyDeviceRepository
from app.services.device_service import (
	DeviceAlreadyExistsError,
	DeviceNotFoundError,
	DeviceService,
)


@pytest.fixture
def session(tmp_path: Path) -> Generator[Session, None, None]:
	engine = create_engine(
		f"sqlite:///{tmp_path / 'repository.db'}",
		connect_args={"check_same_thread": False},
	)
	Base.metadata.create_all(bind=engine)
	try:
		with Session(engine) as database_session:
			yield database_session
	finally:
		engine.dispose()


@pytest.fixture
def repository(session: Session) -> SQLAlchemyDeviceRepository:
	return SQLAlchemyDeviceRepository(session)


@pytest.fixture
def temporary_session_factory(
	tmp_path: Path,
	monkeypatch: pytest.MonkeyPatch,
) -> Generator[sessionmaker[Session], None, None]:
	engine = create_engine(
		f"sqlite:///{tmp_path / 'unit-of-work.db'}",
		connect_args={"check_same_thread": False},
	)
	Base.metadata.create_all(bind=engine)
	factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
	monkeypatch.setattr(database, "SessionLocal", factory)
	yield factory
	engine.dispose()


def make_device(device_id: str = "router-01") -> DeviceResponse:
	return DeviceResponse(
		device_id=device_id,
		name="Main router",
		device_type="router",
		ip_address="192.168.1.10",
		status="online",
	)


def make_device_create(
	device_id: str = "router-01",
	device_type: str = "router",
	status: str = "online",
) -> DeviceCreate:
	return DeviceCreate(
		device_id=device_id,
		name=f"{device_id} device",
		device_type=device_type,
		ip_address="192.168.1.10",
		status=status,
	)


def test_device_methods_round_trip_domain_models(
	repository: SQLAlchemyDeviceRepository,
) -> None:
	device = make_device()

	assert repository.add_device(device) == device
	assert repository.get_device("router-01") == device
	assert repository.list_devices() == [device]

	updated = repository.update_status("router-01", "offline")
	assert updated is not None
	assert updated.status == "offline"
	assert repository.update_status("missing-device", "offline") is None


def test_service_summary_counts_statuses_and_sorts_device_types(
	repository: SQLAlchemyDeviceRepository,
) -> None:
	service = DeviceService(repository)
	service.register(make_device_create("router-01", "router", "online"))
	service.register(make_device_create("switch-01", "switch", "offline"))
	service.register(make_device_create("router-02", "router", "offline"))

	summary = service.get_device_summary()

	assert summary.total_devices == 3
	assert summary.online_count == 1
	assert summary.offline_count == 2
	assert summary.device_types == ["router", "switch"]


def test_service_duplicate_and_missing_errors(
	repository: SQLAlchemyDeviceRepository,
) -> None:
	service = DeviceService(repository)
	service.register(make_device_create())

	with pytest.raises(DeviceAlreadyExistsError):
		service.register(make_device_create())
	with pytest.raises(DeviceNotFoundError):
		service.get_device("missing-device")
	with pytest.raises(DeviceNotFoundError):
		service.update_status("missing-device", "offline")


def test_alert_methods_preserve_alert_response_fields(
	repository: SQLAlchemyDeviceRepository,
	session: Session,
) -> None:
	alert = AlertResponse(
		device_id="router-01",
		message="Device router-01 went offline.",
		timestamp=datetime.now(timezone.utc),
	)

	assert repository.save_alert(alert) == alert
	session.commit()
	session.expire_all()

	assert repository.list_alerts() == [alert]


def test_service_creates_alert_for_online_to_offline_transition(
	repository: SQLAlchemyDeviceRepository,
) -> None:
	service = DeviceService(repository)
	service.register(make_device_create())

	service.update_status("router-01", "offline")
	service.update_status("router-01", "offline")

	alerts = repository.list_alerts()
	assert len(alerts) == 1
	assert alerts[0].device_id == "router-01"
	assert "went offline" in alerts[0].message
	assert alerts[0].timestamp.utcoffset().total_seconds() == 0


def test_unit_of_work_commits_status_and_alert_together(
	temporary_session_factory: sessionmaker[Session],
	monkeypatch: pytest.MonkeyPatch,
) -> None:
	with temporary_session_factory() as seed_session:
		SQLAlchemyDeviceRepository(seed_session).add_device(make_device())
		seed_session.commit()

	unit_of_work = database.get_session()
	session = next(unit_of_work)
	commit_calls: list[None] = []
	original_commit = session.commit

	def tracked_commit() -> None:
		commit_calls.append(None)
		original_commit()

	monkeypatch.setattr(session, "commit", tracked_commit)
	service = DeviceService(SQLAlchemyDeviceRepository(session))
	service.update_status("router-01", "offline")

	staged_device = session.get(DeviceRow, "router-01")
	staged_alerts = session.scalars(select(AlertRow)).all()
	assert staged_device is not None and staged_device.status == "offline"
	assert len(staged_alerts) == 1
	with pytest.raises(StopIteration):
		next(unit_of_work)
	assert len(commit_calls) == 1

	with temporary_session_factory() as verify_session:
		committed_device = verify_session.get(DeviceRow, "router-01")
		committed_alerts = verify_session.scalars(select(AlertRow)).all()
		assert committed_device is not None and committed_device.status == "offline"
		assert len(committed_alerts) == 1


def test_unit_of_work_rolls_back_status_and_alert_on_exception(
	temporary_session_factory: sessionmaker[Session],
	monkeypatch: pytest.MonkeyPatch,
) -> None:
	with temporary_session_factory() as seed_session:
		SQLAlchemyDeviceRepository(seed_session).add_device(make_device())
		seed_session.commit()

	unit_of_work = database.get_session()
	session = next(unit_of_work)
	commit_calls: list[None] = []
	rollback_calls: list[None] = []
	original_commit = session.commit
	original_rollback = session.rollback

	def tracked_commit() -> None:
		commit_calls.append(None)
		original_commit()

	def tracked_rollback() -> None:
		rollback_calls.append(None)
		original_rollback()

	monkeypatch.setattr(session, "commit", tracked_commit)
	monkeypatch.setattr(session, "rollback", tracked_rollback)
	service = DeviceService(SQLAlchemyDeviceRepository(session))
	service.update_status("router-01", "offline")

	staged_device = session.get(DeviceRow, "router-01")
	staged_alerts = session.scalars(select(AlertRow)).all()
	assert staged_device is not None and staged_device.status == "offline"
	assert len(staged_alerts) == 1
	with pytest.raises(RuntimeError, match="injected failure"):
		unit_of_work.throw(RuntimeError("injected failure"))

	assert commit_calls == []
	assert len(rollback_calls) == 1
	with temporary_session_factory() as verify_session:
		persisted_device = verify_session.get(DeviceRow, "router-01")
		persisted_alerts = verify_session.scalars(select(AlertRow)).all()
		assert persisted_device is not None and persisted_device.status == "online"
		assert persisted_alerts == []