from datetime import datetime, timezone

from sqlalchemy import Boolean, CheckConstraint, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class DeviceRow(Base):
	__tablename__ = "devices"

	device_id: Mapped[str] = mapped_column(String, primary_key=True)
	name: Mapped[str] = mapped_column(String, nullable=False)
	device_type: Mapped[str] = mapped_column(String, nullable=False)
	ip_address: Mapped[str] = mapped_column(String, nullable=False)
	status: Mapped[str] = mapped_column(String, nullable=False)


class AlertRow(Base):
	__tablename__ = "alerts"

	id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
	device_id: Mapped[str] = mapped_column(String, nullable=False)
	message: Mapped[str] = mapped_column(String, nullable=False)
	timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class UserRow(Base):
	__tablename__ = "users"
	__table_args__ = (
		CheckConstraint("role IN ('admin', 'viewer')", name="ck_users_role"),
	)

	id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
	username: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
	hashed_password: Mapped[str] = mapped_column(String, nullable=False)
	role: Mapped[str] = mapped_column(String, nullable=False)
	is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
	created_at: Mapped[datetime] = mapped_column(
		DateTime(timezone=True),
		nullable=False,
		default=lambda _context: datetime.now(timezone.utc),
	)