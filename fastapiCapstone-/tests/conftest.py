from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

import app.security as security
import app.main as main
from app.db.database import Base, get_session
from app.db.models import UserRow
from app.security import create_access_token


@pytest.fixture
def test_engine(tmp_path, monkeypatch: pytest.MonkeyPatch) -> Generator[Engine, None, None]:
    monkeypatch.setattr(security, "JWT_SECRET_KEY", "test-secret-key-for-netpulse-tests-only")
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}",
        connect_args={"check_same_thread": False},
    )
    monkeypatch.setattr(main, "engine", engine)
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_session() -> Generator[Session, None, None]:
        session = factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    main.app.dependency_overrides[get_session] = override_get_session
    try:
        yield engine
    finally:
        main.app.dependency_overrides.clear()
        engine.dispose()


@pytest.fixture
def client(test_engine: Engine) -> Generator[TestClient, None, None]:
    with TestClient(
        main.app,
        raise_server_exceptions=False,
    ) as test_client:
        with Session(test_engine) as session:
            session.add(UserRow(
                username="test-admin",
                hashed_password="test-hash-not-used-for-token-authentication",
                role="admin",
            ))
            session.commit()
        test_client.headers["Authorization"] = f"Bearer {create_access_token('test-admin')}"
        yield test_client
