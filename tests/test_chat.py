import time
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from starlette.websockets import WebSocketDisconnect
from yafd_security.jwt import KeyUnavailable

from yafd_chat.api.schemas import TicketChatMessageCreateSchema
from yafd_chat.application.manager import Rooms
from yafd_chat.infrastructure.models import TicketChatMessage


def test_local_schema_and_room_isolation():
    assert not TicketChatMessage.__table__.foreign_keys
    rooms = Rooms()
    first, second = uuid4(), uuid4()
    one = rooms.join(first)
    two = rooms.join(second)
    for i in range(65):
        rooms.broadcast(first, {"i": i})
    assert one.overflow.is_set()
    assert two.queue.empty()
    rooms.leave(first, one)
    rooms.leave(first, one)
    assert first not in rooms.active


@pytest.mark.parametrize("content", ["", "abc\x00", "\ud800", " " * 3, "a" * 5001, None, 42])
def test_bad_text(content):
    with pytest.raises(ValueError):
        TicketChatMessageCreateSchema(content=content)


def access(client, claims, ticket, **changes):
    rt = client.app.state.runtime
    rt.verifier.verify = AsyncMock(return_value=claims)
    decision = {
        "allowed": True,
        "archived": False,
        "ticket_id": str(ticket),
        "user_id": claims["sub"],
        "identity_version": 1,
        **changes,
    }
    rt.http.post = AsyncMock(
        return_value=httpx.Response(
            200, json=decision, request=httpx.Request("POST", "http://tickets/internal")
        )
    )
    client.headers["authorization"] = "Bearer signed"
    return rt


def test_authentication_boundary(client, claims):
    url = f"/tickets/{uuid4()}/messages"
    assert client.get(url, headers={"X-User-Id": claims["sub"]}).status_code == 401
    assert client.get(url + "?token=forged").status_code == 401
    client.headers["Authorization"] = "Bearer invalid"
    rt = client.app.state.runtime
    rt.verifier.verify = AsyncMock(side_effect=KeyUnavailable())
    assert client.get(url).status_code == 503
    rt.verifier.verify = AsyncMock(return_value={**claims, "scope": "tickets:read"})
    assert client.get(url).status_code == 403


@pytest.mark.parametrize(
    ("http_status", "expected"), [(403, 403), (404, 404), (401, 401), (503, 503), (500, 503)]
)
def test_access_denials(client, claims, http_status, expected):
    ticket = uuid4()
    rt = access(client, claims, ticket)
    rt.http.post.return_value = httpx.Response(
        http_status, request=httpx.Request("POST", "http://tickets")
    )
    assert client.get(f"/tickets/{ticket}/messages").status_code == expected
    rt.http.post.side_effect = httpx.ConnectError("offline")
    assert client.get(f"/tickets/{ticket}/messages").status_code == 503


@pytest.mark.parametrize(
    "change",
    [
        {"ticket_id": str(uuid4())},
        {"user_id": str(uuid4())},
        {"identity_version": 0},
        {"allowed": "true"},
    ],
)
def test_mismatched_decision_fails_closed(client, claims, change):
    ticket = uuid4()
    access(client, claims, ticket, **change)
    assert client.get(f"/tickets/{ticket}/messages").status_code == 503


def test_ws_bad_messages_and_lost_access(client, claims):
    ticket = uuid4()
    rt = access(client, claims, ticket)
    with client.websocket_connect(f"/tickets/{ticket}/ws") as ws:
        ws.send_text("not json")
        assert ws.receive_json()["detail"] == "Invalid JSON"
        ws.send_json({"content": "  "})
        assert ws.receive_json()["event"] == "error"
        rt.http.post.return_value = httpx.Response(403)
        with pytest.raises(WebSocketDisconnect) as error:
            ws.receive_json()
        assert error.value.code == 1008


def test_ws_loses_dependency(client, claims):
    ticket = uuid4()
    rt = access(client, claims, ticket)
    with client.websocket_connect(f"/tickets/{ticket}/ws") as ws:
        rt.http.post.side_effect = httpx.ConnectError("offline")
        with pytest.raises(WebSocketDisconnect) as error:
            ws.send_json({"content": "Do not persist"})
            ws.receive_json()
        assert error.value.code == 1013


def test_ws_expiry(client, claims):
    ticket = uuid4()
    access(client, {**claims, "exp": int(time.time()) + 2}, ticket)
    with client.websocket_connect(f"/tickets/{ticket}/ws") as ws:
        with pytest.raises(WebSocketDisconnect) as error:
            ws.receive_json()
        assert error.value.code == 1008


@pytest.mark.integration
def test_two_peers_and_archived_history(live, claims):
    ticket = uuid4()
    path = f"/tickets/{ticket}"
    rt = access(live, claims, ticket)
    with (
        live.websocket_connect(path + "/ws") as first,
        live.websocket_connect(path + "/ws") as second,
    ):
        first.send_json({"content": " Hi ", "author_id": str(uuid4())})
        event = first.receive_json()
        assert second.receive_json() == event
        assert event["event"] == "new_message"
        assert event["content"] == "Hi" and event["author_id"] == claims["sub"]
        second.send_json({"content": "Next"})
        assert second.receive_json()["content"] == "Next"
        assert first.receive_json()["content"] == "Next"
    assert rt.http.post.call_args.kwargs["json"] == {"action": "write"}
    access(live, claims, ticket, archived=True)
    event.pop("event")
    assert live.get(path + "/messages?limit=1").json() == [event]
    assert len(live.get(path + "/messages").json()) == 2
    assert live.get(path + "/messages?skip=1&limit=1").json()[0]["content"] == "Next"
    assert live.get(path + "/messages?skip=2").json() == []
    assert live.get(path + "/messages?skip=-1").status_code == 422
    assert live.get(path + "/messages?limit=101").status_code == 422
    assert rt.http.post.call_args.kwargs["json"] == {"action": "read"}
