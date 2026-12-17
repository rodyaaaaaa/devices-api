from collections.abc import AsyncIterator
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.auth import get_current_user
from app.database import get_db_session
from app.main import app
from app.models import Base
from app.modules.auth.models import User
from app.modules.inventory.models import AccountBalance


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with session_factory() as session:
        session.add_all(
            [
                User(id=1, email="test@example.com"),
                AccountBalance(id=1, amount=Decimal("0.00")),
            ]
        )
        await session.commit()

    async def override_session():
        async with session_factory() as session:
            yield session

    async def authenticated_test_user() -> User:
        return User(id=1, email="test@example.com")

    app.dependency_overrides[get_db_session] = override_session
    app.dependency_overrides[get_current_user] = authenticated_test_user
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    await engine.dispose()
