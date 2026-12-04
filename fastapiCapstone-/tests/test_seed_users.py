import pytest
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import UserRow
from app.security import verify_password
from scripts import seed_users


ADMIN_PASSWORD = "admin-password-test-only"
VIEWER_PASSWORD = "viewer-password-test-only"
PASSWORDS = {"admin": ADMIN_PASSWORD, "viewer": VIEWER_PASSWORD}


def test_seed_users_inserts_active_hashed_roles_and_is_idempotent(
	test_engine: Engine,
	capsys: pytest.CaptureFixture[str],
) -> None:
	with Session(test_engine) as session, session.begin():
		assert seed_users.seed_users(session, PASSWORDS) == (2, 0)
	assert capsys.readouterr().out.strip() == ""

	with Session(test_engine) as session:
		admin = session.scalar(select(UserRow).where(UserRow.username == "admin"))
		viewer = session.scalar(select(UserRow).where(UserRow.username == "viewer"))
		assert admin is not None and admin.role == "admin" and admin.is_active
		assert viewer is not None and viewer.role == "viewer" and viewer.is_active
		assert admin.hashed_password != ADMIN_PASSWORD
		assert viewer.hashed_password != VIEWER_PASSWORD
		assert verify_password(ADMIN_PASSWORD, admin.hashed_password)
		assert verify_password(VIEWER_PASSWORD, viewer.hashed_password)

	with Session(test_engine) as session, session.begin():
		assert seed_users.seed_users(session, PASSWORDS) == (0, 2)

	with Session(test_engine) as session:
		admin = session.scalar(select(UserRow).where(UserRow.username == "admin"))
		viewer = session.scalar(select(UserRow).where(UserRow.username == "viewer"))
		assert admin is not None and verify_password(ADMIN_PASSWORD, admin.hashed_password)
		assert viewer is not None and verify_password(VIEWER_PASSWORD, viewer.hashed_password)


def test_seed_existing_accounts_does_not_overwrite(
	test_engine: Engine,
) -> None:
	with Session(test_engine) as session, session.begin():
		session.add(UserRow(
			username="admin",
			hashed_password="existing-hash",
			role="viewer",
			is_active=False,
		))
		session.flush()
		assert seed_users.seed_users(session, PASSWORDS) == (1, 1)

	with Session(test_engine) as session:
		admin = session.scalar(select(UserRow).where(UserRow.username == "admin"))
		assert admin is not None
		assert admin.hashed_password == "existing-hash"
		assert admin.role == "viewer"
		assert admin.is_active is False


@pytest.mark.parametrize(
	"passwords",
	[
		{},
		{"admin": "a" * 11, "viewer": VIEWER_PASSWORD},
		{"admin": ADMIN_PASSWORD, "viewer": "v" * 1025},
		{"admin": "SET_LOCALLY", "viewer": VIEWER_PASSWORD},
	],
)
def test_seed_rejects_missing_or_weak_passwords_without_echoing_them(
	passwords: dict[str, str],
	monkeypatch: pytest.MonkeyPatch,
	capsys: pytest.CaptureFixture[str],
) -> None:
	monkeypatch.setattr(seed_users, "DEMO_ADMIN_PASSWORD", passwords.get("admin"))
	monkeypatch.setattr(seed_users, "DEMO_VIEWER_PASSWORD", passwords.get("viewer"))
	monkeypatch.delenv("DEMO_ADMIN_PASSWORD", raising=False)
	monkeypatch.delenv("DEMO_VIEWER_PASSWORD", raising=False)

	with pytest.raises(ValueError) as error:
		seed_users._validated_passwords()

	assert ADMIN_PASSWORD not in str(error.value)
	assert VIEWER_PASSWORD not in str(error.value)
	assert capsys.readouterr().out == ""


def test_seed_entrypoint_does_not_print_hashes_or_passwords(
	test_engine: Engine,
	monkeypatch: pytest.MonkeyPatch,
	capsys: pytest.CaptureFixture[str],
) -> None:
	monkeypatch.setattr(seed_users, "engine", test_engine)
	monkeypatch.setattr(seed_users, "DEMO_ADMIN_PASSWORD", ADMIN_PASSWORD)
	monkeypatch.setattr(seed_users, "DEMO_VIEWER_PASSWORD", VIEWER_PASSWORD)
	monkeypatch.setattr(
		seed_users,
		"SessionLocal",
		sessionmaker(bind=test_engine, autoflush=False, autocommit=False),
	)

	seed_users.main()
	first_capture = capsys.readouterr()
	seed_users.main()
	second_capture = capsys.readouterr()

	assert first_capture.out.strip().endswith("Inserted: 2; skipped: 0")
	assert second_capture.out.strip().endswith("Inserted: 0; skipped: 2")
	for output in (
		first_capture.out + first_capture.err,
		second_capture.out + second_capture.err,
	):
		assert ADMIN_PASSWORD not in output
		assert VIEWER_PASSWORD not in output
