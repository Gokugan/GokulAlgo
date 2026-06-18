"""Shared pytest setup for backend tests — loads .env and ensures Motor
client uses a single session-scoped event loop (otherwise tests fail with
'Future attached to a different loop')."""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

BACKEND_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_ROOT / ".env")
sys.path.insert(0, str(BACKEND_ROOT))

import asyncio
import pytest
import pytest_asyncio  # noqa: F401


@pytest.fixture(scope="session")
def event_loop():
    """Provide a single event loop for the whole test session so the cached
    Motor client stays bound to a valid loop across async tests."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(autouse=True)
async def _reset_db_client():
    """Force database._client to be (re)created against the active loop."""
    import database
    database._client = None
    database._db = None
    database.init_db()
    yield
