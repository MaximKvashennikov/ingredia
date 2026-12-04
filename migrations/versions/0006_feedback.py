"""Сохранить пользовательские обращения и устойчивый режим их ввода."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Создать обращения с уникальной доставкой и режим ввода с ограниченным сроком."""
    op.create_table(
        "feedback_messages",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("accounts.id"), nullable=False),
        sa.Column("event_key", sa.String(100), nullable=False, unique=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("length(text) BETWEEN 1 AND 3000", name="feedback_text_length"),
    )
    op.create_index("ix_feedback_messages_created_at", "feedback_messages", ["created_at"])
    op.create_index(
        "ix_feedback_messages_owner_created", "feedback_messages", ["owner_id", "created_at"]
    )
    op.create_table(
        "feedback_sessions",
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("accounts.id"), primary_key=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    """Удалить обращения и режимы ввода при явном откате миграции."""
    op.drop_table("feedback_sessions")
    op.drop_table("feedback_messages")
