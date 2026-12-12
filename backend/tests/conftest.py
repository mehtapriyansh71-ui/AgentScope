import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.database.seed import seed_database
from app.database.session import Base, get_db
import app.services.execution_service as execution_service
from app.main import app


@pytest.fixture()
def test_db_session(tmp_path):
    db_file = tmp_path / "test_agentscope.db"
    test_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(test_engine, "connect")
    def set_pragma(dbapi_connection, _record):
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA foreign_keys=ON;")
        cur.close()

    TestingSessionLocal = sessionmaker(
        bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    Base.metadata.create_all(bind=test_engine)

    db = TestingSessionLocal()
    seed_database(db)
    db.close()

    yield TestingSessionLocal

    test_engine.dispose()


@pytest.fixture()
def client(test_db_session, monkeypatch):
    def override_get_db():
        db = test_db_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(execution_service, "SessionLocal", test_db_session)

    with TestClient(app) as c:
        yield c

    app.dependency_overrides.clear()
