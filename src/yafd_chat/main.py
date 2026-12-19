import asyncio
import json
import time
from contextlib import suppress
from uuid import UUID

import anyio
from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from yafd_chat.api.schemas import TicketChatMessageCreateSchema, TicketChatMessageSchema
from yafd_chat.application.access import authorize
from yafd_chat.application.manager import Peer, Rooms
from yafd_chat.infrastructure.config import Settings
from yafd_chat.infrastructure.repository import history, save
from yafd_chat.infrastructure.runtime import Runtime, application


async def receive(
    ws: WebSocket, rt: Runtime, ticket: UUID, header: str, rooms: Rooms, peer: Peer
) -> int:
    while True:
        frame = await ws.receive()
        if frame["type"] == "websocket.disconnect":
            return 1000
        text = frame.get("text")
        if not isinstance(text, str):
            return 1003
        if len(text.encode()) > 1024 * 1024:
            return 1009
        try:
            data = TicketChatMessageCreateSchema.model_validate(json.loads(text))
        except (json.JSONDecodeError, RecursionError):
            peer.offer({"event": "error", "detail": "Invalid JSON"})
            continue
        except ValidationError as error:
            peer.offer(
                {
                    "event": "error",
                    "detail": "Invalid message",
                    "errors": error.errors(
                        include_context=False, include_url=False, include_input=False
                    ),
                }
            )
            continue
        user, _ = await authorize(rt, ticket, header, "write")
        message = await save(rt, ticket, user, data.content)
        rooms.broadcast(ticket, {"event": "new_message", **message.model_dump(mode="json")})


async def send(ws: WebSocket, rt: Runtime, ticket: UUID, header: str, peer: Peer) -> int:
    while True:
        event = await peer.queue.get()
        if event["event"] == "new_message":
            await authorize(rt, ticket, header, "write")
        await asyncio.wait_for(ws.send_json(event), timeout=3)


async def monitor(rt: Runtime, ticket: UUID, header: str) -> int:
    while True:
        await asyncio.sleep(rt.settings.recheck_seconds)
        await authorize(rt, ticket, header, "write")


async def connected(
    ws: WebSocket, rt: Runtime, ticket: UUID, header: str, rooms: Rooms, exp: int
) -> None:
    await ws.accept()
    peer = rooms.join(ticket)
    tasks = [
        asyncio.create_task(receive(ws, rt, ticket, header, rooms, peer)),
        asyncio.create_task(send(ws, rt, ticket, header, peer)),
        asyncio.create_task(monitor(rt, ticket, header)),
        asyncio.create_task(asyncio.sleep(max(0, exp - time.time()), result=1008)),
    ]
    overflow = asyncio.create_task(peer.overflow.wait())
    code = 1001
    try:
        done, _ = await asyncio.wait([*tasks, overflow], return_when=asyncio.FIRST_COMPLETED)
        code = 1013 if overflow in done else next(task.result() for task in tasks if task in done)
    except HTTPException as error:
        code = 1013 if error.status_code >= 500 else 1008
    except WebSocketDisconnect:
        code = 1000
    except (SQLAlchemyError, OSError):
        code = 1013
    finally:
        rooms.leave(ticket, peer)
        for task in [*tasks, overflow]:
            task.cancel()
        # A simultaneous disconnect must not interrupt cleanup of peer tasks.
        with anyio.move_on_after(4, shield=True):
            await asyncio.gather(*tasks, overflow, return_exceptions=True)
            with suppress(RuntimeError, OSError, WebSocketDisconnect):
                await ws.close(code)


def create_app(settings: Settings | None = None) -> FastAPI:
    app = application(settings or Settings())
    rooms = Rooms()

    @app.get("/tickets/{ticket_id}/messages")
    async def messages(
        request: Request,
        ticket_id: UUID,
        limit: int = Query(30, ge=1, le=100),
        skip: int = Query(0, ge=0),
    ) -> list[TicketChatMessageSchema]:
        rt: Runtime = request.app.state.runtime
        await authorize(rt, ticket_id, request.headers.get("authorization", ""), "read")
        return await history(rt, ticket_id, limit, skip)

    @app.websocket("/tickets/{ticket_id}/ws")
    async def chat(ws: WebSocket, ticket_id: UUID) -> None:
        rt: Runtime = ws.app.state.runtime
        header = ws.headers.get("authorization", "")
        try:
            _, exp = await authorize(rt, ticket_id, header, "write")
        except HTTPException as error:
            if "websocket.http.response" in ws.scope.get("extensions", {}):
                await ws.send_denial_response(
                    JSONResponse({"detail": error.detail}, error.status_code)
                )
            else:
                await ws.close(1013 if error.status_code >= 500 else 1008)
            return
        await connected(ws, rt, ticket_id, header, rooms, exp)

    return app
