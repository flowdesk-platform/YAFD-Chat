import asyncio
import os

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import create_async_engine

from yafd_chat.infrastructure import models  # noqa: F401
from yafd_chat.infrastructure.base import Base

url = os.environ.get("CHAT_DATABASE_URL")
if not url:
    from dotenv import dotenv_values

    url = dotenv_values(".env").get("CHAT_DATABASE_URL")
if not url:
    raise RuntimeError("Set CHAT_DATABASE_URL")


def migrate(connection):
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def online():
    engine = create_async_engine(url, poolclass=pool.NullPool)
    try:
        async with engine.connect() as conn:
            await conn.run_sync(migrate)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    asyncio.run(online())
