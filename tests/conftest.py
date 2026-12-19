import os
import secrets
import time
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

from yafd_chat.infrastructure.config import Settings
from yafd_chat.main import create_app


@pytest.fixture
def database():
    url = os.getenv("CHAT_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set CHAT_TEST_DATABASE_URL to a migrated disposable database")
    if not (make_url(url).database or "").endswith("_test"):
        pytest.fail("Test database name must end in _test")
    return url


@pytest.fixture
def cfg():
    return Settings(
        database_url="postgresql+asyncpg://unused/unused",
        service_secret=secrets.token_hex(32),
        recheck_seconds=0.1,
        _env_file=None,
    )


@pytest.fixture
def claims():
    return {
        "sub": str(uuid4()),
        "identity_version": 1,
        "role": "user",
        "iat": int(time.time()),
        "exp": int(time.time()) + 600,
        "scope": "tickets:create tickets:read categories:read chat:read chat:write",
    }


@pytest.fixture
def client(cfg):
    with TestClient(create_app(cfg)) as api:
        yield api


@pytest.fixture
def live(cfg, database, claims):
    settings = cfg.model_copy(update={"database_url": database})
    with TestClient(create_app(settings)) as api:
        rt = api.app.state.runtime
        rt.verifier.verify = AsyncMock(return_value=claims)
        rt.http.get = AsyncMock(
            return_value=httpx.Response(
                200,
                request=httpx.Request("GET", "http://auth/auth/me"),
                json={"id": claims["sub"], "role": claims["role"], "is_active": True},
            )
        )
        api.headers["Authorization"] = "Bearer integration"
        yield api
