import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx
import jwt
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from yafd_security.jwt import JWKSVerifier, KeyUnavailable

from yafd_chat.infrastructure.config import Settings


@dataclass(slots=True)
class Runtime:
    settings: Settings
    sessions: async_sessionmaker[AsyncSession]
    http: httpx.AsyncClient
    verifier: JWKSVerifier

    async def verify(self, authorization: str) -> dict[str, Any]:
        scheme, _, token = authorization.partition(" ")
        try:
            if scheme.lower() != "bearer" or not token:
                raise ValueError
            claims = await self.verifier.verify(token)
            if type(claims["identity_version"]) is not int or claims["identity_version"] < 1:
                raise ValueError
            if type(claims["exp"]) is not int or type(claims["iat"]) is not int:
                raise ValueError
            UUID(claims["sub"])
            return claims
        except KeyUnavailable:
            raise HTTPException(503, "Identity keys unavailable") from None
        except (jwt.PyJWTError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
            raise HTTPException(
                401, "Invalid access token", headers={"WWW-Authenticate": "Bearer"}
            ) from None


def application(settings: Settings) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_async_engine(
            settings.database_url,
            pool_pre_ping=True,
            pool_timeout=3,
            connect_args={"timeout": 3, "command_timeout": 5},
        )
        verifier = JWKSVerifier(settings.jwks_url, settings.issuer, "yafd-chat")
        try:
            async with httpx.AsyncClient(
                base_url=settings.upstream_url, timeout=3, trust_env=False
            ) as http:
                app.state.runtime = Runtime(
                    settings, async_sessionmaker(engine, expire_on_commit=False), http, verifier
                )
                yield
        finally:
            await verifier.close()
            await engine.dispose()

    app = FastAPI(title="YAFD Chat", lifespan=lifespan)

    @app.exception_handler(SQLAlchemyError)
    @app.exception_handler(OSError)
    async def unavailable(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": "Database unavailable"}, status_code=503)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    async def ready() -> dict[str, str]:
        rt: Runtime = app.state.runtime
        try:
            async with rt.sessions() as db:
                await db.execute(text("SELECT 1 FROM ticket_messages LIMIT 1"))
            await rt.verifier.refresh()
            if (
                not rt.verifier.keys
                or time.monotonic() - rt.verifier.loaded_at > rt.verifier.stale_seconds
            ):
                raise HTTPException(503, "Identity keys unavailable")
            (await rt.http.get("/ready")).raise_for_status()
        except (httpx.HTTPError, SQLAlchemyError, OSError):
            raise HTTPException(503, "Dependency unavailable") from None
        return {"status": "ok"}

    return app
