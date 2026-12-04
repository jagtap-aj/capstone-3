import os

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import DEMO_ADMIN_PASSWORD, DEMO_VIEWER_PASSWORD
from app.db.database import Base, SessionLocal, engine
from app.db.models import UserRow
from app.security import hash_password


logger = structlog.get_logger(__name__)
MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 1024
DEMO_USERS = (
	("admin", "admin", "DEMO_ADMIN_PASSWORD"),
	("viewer", "viewer", "DEMO_VIEWER_PASSWORD"),
)


def _validated_passwords() -> dict[str, str]:
	passwords = {
		"admin": DEMO_ADMIN_PASSWORD or os.environ.get("DEMO_ADMIN_PASSWORD"),
		"viewer": DEMO_VIEWER_PASSWORD or os.environ.get("DEMO_VIEWER_PASSWORD"),
	}
	missing = [role for role, password in passwords.items() if not password]
	if missing:
		missing_names = ", ".join(
			"DEMO_ADMIN_PASSWORD" if role == "admin" else "DEMO_VIEWER_PASSWORD"
			for role in missing
		)
		raise ValueError(
			f"Set {missing_names} in the local ignored .env file before seeding."
		)

	for role, password in passwords.items():
		assert password is not None
		if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
			raise ValueError(
				f"{role.capitalize()} password must be between "
				f"{MIN_PASSWORD_LENGTH} and {MAX_PASSWORD_LENGTH} characters."
			)
		if password in {"SET_LOCALLY", "change-me"}:
			raise ValueError(
				f"Replace the {role} password placeholder in the local .env file."
			)
	return {role: password for role, password in passwords.items() if password is not None}


def seed_users(
	session: Session,
	passwords: dict[str, str],
) -> tuple[int, int]:
	inserted = skipped = 0
	for username, role, _ in DEMO_USERS:
		existing = session.scalar(
			select(UserRow).where(UserRow.username == username)
		)
		if existing is not None:
			skipped += 1
			continue
		session.add(UserRow(
			username=username,
			hashed_password=hash_password(passwords[role]),
			role=role,
			is_active=True,
		))
		inserted += 1
	session.flush()
	return inserted, skipped


def main() -> None:
	passwords = _validated_passwords()
	Base.metadata.create_all(bind=engine)
	with SessionLocal.begin() as session:
		inserted, skipped = seed_users(session, passwords)
	logger.info("demo_users_seeded", inserted=inserted, skipped=skipped)
	print(f"Inserted: {inserted}; skipped: {skipped}")


if __name__ == "__main__":
	main()
