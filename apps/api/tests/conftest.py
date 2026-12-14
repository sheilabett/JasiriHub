import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.db import Base, get_db, get_engine
from app.main import app
from app.ratelimit import enquiry_limiter


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    yield session
    session.close()


@pytest.fixture()
def client(db_session):
    enquiry_limiter.reset()
    app.dependency_overrides[get_db] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()
    enquiry_limiter.reset()


@pytest.fixture(autouse=True)
def isolate_from_real_database(monkeypatch):
    """Tests must never touch a real database, whatever .env or the shell provides."""
    monkeypatch.setattr(settings, "database_url", "")
    monkeypatch.setattr(settings, "migration_database_url", "")
    get_engine.cache_clear()
    yield
    get_engine.cache_clear()
