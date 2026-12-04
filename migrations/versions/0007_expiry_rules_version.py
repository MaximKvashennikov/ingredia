"""Повторять отсутствующие оценки при обновлении справочника без сдвига существующих дат."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Сохранить версию последней попытки расчёта для существующих и новых партий."""
    op.add_column(
        "batches",
        sa.Column("expiry_rules_version", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    """Убрать версию расчёта, сохранив продукты и назначенные даты."""
    op.drop_column("batches", "expiry_rules_version")
