"""Alfred can be given work, and do it while nobody is watching.

Two new tables and one nullable switch. Nothing that exists is touched, and
nobody is switched on: NULL means he does not work overnight.

Revision ID: 046
Revises: 045
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "046"
down_revision: Union[str, None] = "045"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("bat_account") as batch:
        batch.add_column(sa.Column("alfred_overnight", sa.Boolean(), nullable=True))
    op.create_table(
        "bat_alfred_standing",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("brief", sa.Text(), nullable=False),
        sa.Column("weekdays", sa.String(), nullable=True),
        sa.Column("send_time", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("owner_id", sa.Integer(),
                  sa.ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False),
    )
    op.create_index("ix_bat_alfred_standing_id", "bat_alfred_standing", ["id"])
    op.create_index("ix_bat_alfred_standing_owner_id", "bat_alfred_standing", ["owner_id"])
    op.create_table(
        "bat_alfred_jobs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("brief", sa.Text(), nullable=False),
        sa.Column("origin", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("once_key", sa.String(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("run_after", sa.DateTime(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("delivered_at", sa.DateTime(), nullable=True),
        sa.Column("seen_at", sa.DateTime(), nullable=True),
        sa.Column("mission_id", sa.Integer(),
                  sa.ForeignKey("bat_missions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("note_id", sa.Integer(),
                  sa.ForeignKey("bat_notes.id", ondelete="SET NULL"), nullable=True),
        sa.Column("owner_id", sa.Integer(),
                  sa.ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False),
        sa.UniqueConstraint("once_key", name="uq_bat_alfred_jobs_once_key"),
    )
    op.create_index("ix_bat_alfred_jobs_id", "bat_alfred_jobs", ["id"])
    op.create_index("ix_bat_alfred_jobs_owner_id", "bat_alfred_jobs", ["owner_id"])
    op.create_index("ix_bat_alfred_jobs_status", "bat_alfred_jobs", ["status"])


def downgrade() -> None:
    op.drop_table("bat_alfred_jobs")
    op.drop_table("bat_alfred_standing")
    with op.batch_alter_table("bat_account") as batch:
        batch.drop_column("alfred_overnight")
