from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db.database import Base
from app.db.models import DeviceRow


def main() -> None:
	with TemporaryDirectory() as temporary_directory:
		database_path = Path(temporary_directory) / "crud-demo.db"
		engine = create_engine(
			f"sqlite:///{database_path}",
			connect_args={"check_same_thread": False},
		)
		Base.metadata.create_all(bind=engine)

		try:
			with Session(engine) as session:
				device = DeviceRow(
					device_id="demo-router",
					name="CRUD demo router",
					device_type="router",
					ip_address="192.168.1.99",
					status="online",
				)
				session.add(device)
				session.commit()
				print("Create: added the sample device with session.add().")

				device = session.scalar(
					select(DeviceRow).where(DeviceRow.device_id == "demo-router")
				)
				assert device is not None
				print(f"Read: selected {device.device_id} from the temporary database.")

				device.status = "offline"
				session.commit()
				print("Update: changed the sample device status to offline.")

				session.delete(device)
				session.commit()
				deleted_device = session.scalar(
					select(DeviceRow).where(DeviceRow.device_id == "demo-router")
				)
				assert deleted_device is None
				print("Delete: removed the sample device with session.delete().")
		finally:
			engine.dispose()


if __name__ == "__main__":
	main()