import os
from pathlib import Path
import subprocess
import sys

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.database import Base
from app.db.models import AlertRow, DeviceRow
from scripts import seed_devices


EXPECTED = {
	("Cisco-Core-Router-01", "router", "192.168.60.11", "online"),
	("Branch-Router-02", "router", "192.168.60.12", "offline"),
	("Office-Router-03", "router", "192.168.60.13", "online"),
	("Edge-Router-04", "router", "192.168.60.14", "online"),
	("Lab-Router-05", "router", "192.168.60.15", "offline"),
	("Cisco-Edge-Switch-01", "switch", "10.20.60.21", "online"),
	("Floor-Switch-02", "switch", "10.20.60.22", "online"),
	("Branch-Switch-03", "switch", "10.20.60.23", "offline"),
	("Lab-Switch-04", "switch", "10.20.60.24", "online"),
	("Access-Switch-05", "switch", "10.20.60.25", "online"),
	("App-Server-01", "server", "172.16.60.31", "online"),
	("Database-Server-02", "server", "172.16.60.32", "online"),
	("Backup-Server-03", "server", "172.16.60.33", "offline"),
	("File-Server-04", "server", "172.16.60.34", "online"),
	("Monitoring-Server-05", "server", "172.16.60.35", "online"),
}


def test_main_seeds_exact_dataset_and_is_idempotent(tmp_path, monkeypatch, capsys) -> None:
	engine = create_engine(f"sqlite:///{tmp_path / 'seed.db'}")
	monkeypatch.setattr(seed_devices, "engine", engine)
	monkeypatch.setattr(seed_devices, "SessionLocal", sessionmaker(bind=engine, autoflush=False))

	seed_devices.main()
	assert "Inserted: 15; skipped: 0" in capsys.readouterr().out
	with Session(engine) as session:
		rows = session.scalars(select(DeviceRow)).all()
		assert {(row.name, row.device_type, row.ip_address, row.status) for row in rows} == EXPECTED
		ids = {row.name: row.device_id for row in rows}
		assert len(set(ids.values())) == 15
		assert session.scalars(select(AlertRow)).all() == []

	seed_devices.main()
	assert "Inserted: 0; skipped: 15" in capsys.readouterr().out
	with Session(engine) as session:
		rows = session.scalars(select(DeviceRow)).all()
		assert {row.name: row.device_id for row in rows} == ids
		assert {(row.name, row.device_type, row.ip_address, row.status) for row in rows} == EXPECTED
	engine.dispose()


def test_seed_preserves_existing_name_and_ip_collisions(tmp_path) -> None:
	engine = create_engine(f"sqlite:///{tmp_path / 'existing.db'}")
	Base.metadata.create_all(engine)
	with Session(engine) as session, session.begin():
		session.add_all([
			DeviceRow(device_id="existing-name", name="Cisco-Core-Router-01", device_type="server", ip_address="10.1.1.1", status="offline"),
			DeviceRow(device_id="existing-ip", name="Unrelated", device_type="switch", ip_address="192.168.60.12", status="online"),
		])

	with Session(engine) as session, session.begin():
		assert seed_devices.seed_devices(session) == (13, 2)

	with Session(engine) as session:
		rows = session.scalars(select(DeviceRow)).all()
		assert len(rows) == 15
		assert (session.get(DeviceRow, "existing-name").ip_address, session.get(DeviceRow, "existing-name").status) == ("10.1.1.1", "offline")
		assert (session.get(DeviceRow, "existing-ip").name, session.get(DeviceRow, "existing-ip").status) == ("Unrelated", "online")
		assert seed_devices.seed_devices(session) == (0, 15)
	engine.dispose()


def test_module_cli_persists_to_current_directory(tmp_path) -> None:
	project_dir = Path(__file__).resolve().parents[1]
	env = os.environ.copy()
	env["PYTHONPATH"] = str(project_dir)
	command = [sys.executable, "-m", "scripts.seed_devices"]
	first = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, check=True)
	second = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, check=True)
	assert "Inserted: 15; skipped: 0" in first.stdout
	assert "Inserted: 0; skipped: 15" in second.stdout
	engine = create_engine(f"sqlite:///{tmp_path / 'netpulse.db'}")
	with Session(engine) as session:
		rows = session.scalars(select(DeviceRow)).all()
		assert {(row.name, row.device_type, row.ip_address, row.status) for row in rows} == EXPECTED
	engine.dispose()
