"""A habit can ask for an amount, not just a tick.

Four nullable columns on the habit and one new table. A NULL goal is a
plain done/not-done habit, which is every habit that exists today and what
most should stay — so nothing is backfilled and no existing row changes
meaning.

The amounts live in their own table rather than as a column on
habit_completion_logs. A completion row means one KEPT occasion everywhere
in this codebase; a half-done row sitting in that table would be counted as
a kept day by adherence, the run, the calendar and the history, and the fix
would be a filter in each of them that somebody eventually forgets. Partial
progress is first-class in the record and worth nothing in the score, and
two tables is what makes that true by construction.

Thousandths of a unit, not floats: a month of floats summed for a total
reads 46.99999999999999.

Revision ID: 041
Revises: 040
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "041"
down_revision: Union[str, None] = "040"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("bat_habits") as batch:
        batch.add_column(sa.Column("goal_milli", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("step_milli", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("unit", sa.String(), nullable=True))
        batch.add_column(sa.Column("entry_mode", sa.String(), nullable=True))

    op.create_table(
        "bat_habit_amounts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("habit_id", sa.Integer(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("local_date", sa.String(), nullable=False),
        sa.Column("amount_milli", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["habit_id"], ["bat_habits.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_id"], ["bat_account.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_bat_habit_amounts_id", "bat_habit_amounts", ["id"])
    op.create_index("ix_bat_habit_amounts_habit_id", "bat_habit_amounts", ["habit_id"])
    op.create_index("ix_bat_habit_amounts_owner_id", "bat_habit_amounts", ["owner_id"])
    op.create_index("ix_bat_habit_amounts_local_date", "bat_habit_amounts", ["local_date"])


def downgrade() -> None:
    op.drop_index("ix_bat_habit_amounts_local_date", table_name="bat_habit_amounts")
    op.drop_index("ix_bat_habit_amounts_owner_id", table_name="bat_habit_amounts")
    op.drop_index("ix_bat_habit_amounts_habit_id", table_name="bat_habit_amounts")
    op.drop_index("ix_bat_habit_amounts_id", table_name="bat_habit_amounts")
    op.drop_table("bat_habit_amounts")

    with op.batch_alter_table("bat_habits") as batch:
        batch.drop_column("entry_mode")
        batch.drop_column("unit")
        batch.drop_column("step_milli")
        batch.drop_column("goal_milli")
