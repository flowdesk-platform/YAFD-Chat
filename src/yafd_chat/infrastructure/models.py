import uuid

from sqlalchemy import Index
from sqlalchemy.orm import Mapped, mapped_column

from yafd_chat.infrastructure.base import Base


class TicketChatMessage(Base):
    __tablename__ = "ticket_messages"
    __table_args__ = (
        Index("ix_ticket_messages_ticket_created_id", "ticket_id", "created_at", "id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    ticket_id: Mapped[uuid.UUID]
    author_id: Mapped[uuid.UUID]
    text: Mapped[str]
