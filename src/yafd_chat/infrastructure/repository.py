from uuid import UUID

from sqlalchemy import select

from yafd_chat.api.schemas import TicketChatMessageSchema
from yafd_chat.infrastructure.models import TicketChatMessage
from yafd_chat.infrastructure.runtime import Runtime


async def history(
    rt: Runtime, ticket: UUID, limit: int, skip: int = 0
) -> list[TicketChatMessageSchema]:
    model = TicketChatMessage
    stmt = (
        select(model)
        .where(model.ticket_id == ticket)
        .order_by(model.created_at, model.id)
        .offset(skip)
        .limit(limit)
    )
    async with rt.sessions() as db:
        return [TicketChatMessageSchema.model_validate(row) for row in await db.scalars(stmt)]


async def save(rt: Runtime, ticket: UUID, user: UUID, content: str) -> TicketChatMessageSchema:
    message = TicketChatMessage(ticket_id=ticket, author_id=user, text=content)
    async with rt.sessions() as db, db.begin():
        db.add(message)
        await db.flush()
        result = TicketChatMessageSchema.model_validate(message)
    return result
