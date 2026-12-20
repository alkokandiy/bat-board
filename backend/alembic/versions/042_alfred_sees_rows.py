"""Whether Alfred may read individual transactions, or only totals.

A merchant-by-merchant list of somebody's spending is the most private thing
on this board, and reading one sends it to an LLM provider that may be a third
party under the user's own key. The finance report's recommendation was that
aggregates should be the default and rows the opt-in.

It ships the other way round, and the reason is rule 3. `list_transactions`
has been live since the ledger existed; someone who corrects a row by telling
Alfred about it would find that quietly stopped working, having asked for
nothing. So NULL resolves to "rows allowed", which is exactly today's
behaviour, and the setting takes it away for anyone who would rather it did.
The default is the one thing here that is a product decision rather than a
finding, and it is recorded as such.

Nullable with no default so every existing row keeps behaving as it does.

Revision ID: 042
Revises: 041
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "042"
down_revision: Union[str, None] = "041"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("bat_account") as batch:
        batch.add_column(sa.Column("alfred_sees_rows", sa.Boolean(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("bat_account") as batch:
        batch.drop_column("alfred_sees_rows")
