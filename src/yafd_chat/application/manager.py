import asyncio
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID


@dataclass(eq=False, slots=True)
class Peer:
    queue: asyncio.Queue[dict[str, Any]] = field(default_factory=lambda: asyncio.Queue(64))
    overflow: asyncio.Event = field(default_factory=asyncio.Event)

    def offer(self, event: dict[str, Any]) -> None:
        try:
            self.queue.put_nowait(event)
        except asyncio.QueueFull:
            self.overflow.set()


class Rooms:
    """One event loop per Chat deployment. Each peer has a single ordered writer."""

    def __init__(self) -> None:
        self.active: dict[UUID, set[Peer]] = {}

    def join(self, ticket: UUID) -> Peer:
        peer = Peer()
        self.active.setdefault(ticket, set()).add(peer)
        return peer

    def leave(self, ticket: UUID, peer: Peer) -> None:
        peers = self.active.get(ticket)
        if peers:
            peers.discard(peer)
            if not peers:
                self.active.pop(ticket)

    def broadcast(self, ticket: UUID, event: dict[str, Any]) -> None:
        for peer in self.active.get(ticket, ()):
            peer.offer(event)
