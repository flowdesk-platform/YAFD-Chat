"""Initial chat schema, independent of Core."""

import sqlalchemy as sa
from alembic import op

revision = "chat_0001"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "ticket_messages",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("text", sa.String(), nullable=False),
        sa.Column("ticket_id", sa.UUID(), nullable=False),
        sa.Column("author_id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ticket_messages")),
    )
    op.create_index(
        op.f("ix_ticket_messages_created_at"), "ticket_messages", ["created_at"], unique=False
    )
    op.create_index(
        op.f("ix_ticket_messages_updated_at"), "ticket_messages", ["updated_at"], unique=False
    )
    op.create_index(
        "ix_ticket_messages_ticket_created_id", "ticket_messages", ["ticket_id", "created_at", "id"]
    )


def downgrade() -> None:
    op.drop_table("ticket_messages")
