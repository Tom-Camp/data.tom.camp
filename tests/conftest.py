import os

# ── 1. Pin every setting BEFORE anything imports app.utils.config ────────────
# Settings() is built at import time and reads .env, so without this the suite
# depends on the developer's local config (e.g. HASH_ALGORITHM, LOG_NAME). Real
# environment variables take precedence over .env, and every Settings field is set
# here, so .env has no effect. Assignment, not setdefault: the shell must not leak
# in either. The values are placeholders; tests reach no outside service.
TEST_SETTINGS = {
    "ADMIN_SECRET_KEY": "test-admin-secret",
    "APP_NAME": "Tom.Camp.Api.Test",
    "CORS_ORIGINS": "[]",
    "ENVIRONMENT": "test",
    "HASH_ALGORITHM": "blake2b",
    "HASH_SALT": "test-hash-salt",
    "LOG_JSON_FORMAT": "false",
    "LOG_LEVEL": "WARNING",
    "LOG_NAME": "",  # no file sink: don't write logs/app.log
    "POSTGRES_DB": "test",
    "POSTGRES_HOST": "localhost",
    "POSTGRES_PASS": "test",
    "POSTGRES_PORT": "5432",
    "POSTGRES_USER": "test",
}
os.environ.update(TEST_SETTINGS)

from datetime import UTC, datetime, timedelta  # noqa: E402

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import event  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool  # noqa: E402
from sqlmodel import SQLModel  # noqa: E402

from app.models.device import Device, DeviceData  # noqa: E402

# ── 2. Patch the engine BEFORE importing app.main ────────────────────────────
from app.utils import database  # noqa: E402
from app.utils.config import Settings, settings  # noqa: E402

# Fail loudly if a new setting is added without a test value, as it would
# otherwise be read from .env again.
_unpinned = set(Settings.model_fields) - set(TEST_SETTINGS)
assert not _unpinned, f"Add these settings to TEST_SETTINGS: {sorted(_unpinned)}"

TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"  # async SQLite in-memory

test_engine = create_async_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
    echo=False,
)
TestingSessionLocal = async_sessionmaker(
    bind=test_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


@event.listens_for(test_engine.sync_engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
    """SQLite ignores foreign keys unless asked; enforce them like Postgres does."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


database.engine = test_engine
database.AsyncSessionFactory = TestingSessionLocal


from app.main import app  # noqa: E402 - import after patching the engine
from app.utils.database import (  # noqa: E402 - import after patching the engine
    get_session as get_db,
)


async def override_get_db():
    async with TestingSessionLocal() as session:
        yield session


@pytest_asyncio.fixture(loop_scope="function", scope="function", autouse=True)
async def create_test_tables():
    """Drop and recreate all tables before each test for clean isolation."""
    async with test_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
        await conn.run_sync(SQLModel.metadata.create_all)
    yield


@pytest_asyncio.fixture(loop_scope="function", scope="function")
async def client(create_test_tables):
    """Fresh TestClient per test with DB dependency overridden."""
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture(scope="function")
def admin_headers():
    """Headers with a valid admin secret for authenticated endpoints."""
    return {"X-Admin-Secret": settings.ADMIN_SECRET_KEY.get_secret_value()}


@pytest_asyncio.fixture(loop_scope="function", scope="function")
async def db_session():
    """Provides a database session for direct DB operations in tests."""
    async with TestingSessionLocal() as session:
        yield session


@pytest_asyncio.fixture(loop_scope="function", scope="function")
async def default_devices(db_session: AsyncSession):
    """Create default devices for testing."""

    devices = [
        Device(
            name="Test Device 1",
            description="First test device",
            notes={"location": "lab", "status": "active"},
        ),
        Device(
            name="Test Device 2",
            description="Second test device",
            notes={"location": "office", "status": "inactive"},
        ),
        Device(name="Test Device 3", description="Third test device", notes={}),
    ]

    for device in devices:
        db_session.add(device)

    await db_session.commit()

    for device in devices:
        await db_session.refresh(device)

    yield devices


@pytest_asyncio.fixture(loop_scope="function", scope="function")
async def device_with_data(db_session: AsyncSession):
    device = Device(
        name="Device with Data",
        description="A device that has associated data entries",
        notes={"location": "lab", "status": "active"},
    )
    db_session.add(device)
    await db_session.commit()
    await db_session.refresh(device)

    # Explicit, distinct timestamps (oldest first) so ordering can be asserted.
    base = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    data_entry = [
        DeviceData(
            device_id=device.id,
            data={"temperature": 22.5, "humidity": 60},
            created_date=base,
        ),
        DeviceData(
            device_id=device.id,
            data={"temperature": 30.1, "humidity": 70},
            created_date=base + timedelta(minutes=1),
        ),
        DeviceData(
            device_id=device.id,
            data={"temperature": 20.1, "humidity": 80},
            created_date=base + timedelta(minutes=2),
        ),
    ]
    for data in data_entry:
        db_session.add(data)
    await db_session.commit()
    for data in data_entry:
        await db_session.refresh(data)
    await db_session.refresh(device)

    yield device


@pytest.fixture(scope="function")
def device_key_headers(
    client: TestClient, admin_headers: dict, default_devices: list[Device]
) -> dict[str, str]:
    """Create an API key for the first default device and return its auth headers."""
    response = client.post(
        f"/api/v1/keys/{default_devices[0].id}", headers=admin_headers
    )
    assert response.status_code == 201
    return {
        "X-API-Key": response.json()["api_key"],
        "X-Device-Id": str(default_devices[0].id),
    }
