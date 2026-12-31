"""Alfred can act, and everything he does can be taken back.

`alfred_acts` is nullable and stays NULL for everybody: it means "ask first",
which is what he has always done. The journal is a new table. Nothing that
exists is touched.

Revision ID: 045
Revises: 044
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "045"
down_revision: Union[str, None] = "044"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("bat_account") as batch:
        batch.add_column(sa.Column("alfred_acts", sa.Boolean(), nullable=True))
    op.create_table(
        "bat_alfred_actions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("batch", sa.String(), nullable=False),
        sa.Column("origin", sa.String(), nullable=False),
        sa.Column("verb", sa.String(), nullable=False),
        sa.Column("target_kind", sa.String(), nullable=False),
        sa.Column("target_id", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("before", sa.String(), nullable=False),
        sa.Column("after", sa.String(), nullable=False),
        sa.Column("keyboard_row", sa.String(), nullable=True),
        sa.Column("local_date", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("undone_at", sa.DateTime(), nullable=True),
        sa.Column("owner_id", sa.Integer(),
                  sa.ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False),
    )
    op.create_index("ix_bat_alfred_actions_id", "bat_alfred_actions", ["id"])
    op.create_index("ix_bat_alfred_actions_batch", "bat_alfred_actions", ["batch"])
    op.create_index("ix_bat_alfred_actions_owner_id", "bat_alfred_actions", ["owner_id"])


def downgrade() -> None:
    op.drop_table("bat_alfred_actions")
    with op.batch_alter_table("bat_account") as batch:
        batch.drop_column("alfred_acts")
