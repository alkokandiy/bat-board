"""Per-user form of address for Alfred (bat_account.alfred_address).

Alfred's prompt used to address every user by one hard-coded name, from
when this was a single-person app. The column is what replaced it: each
account chooses its own form of address in Profile, and NULL means "use
the username".

This migration originally backfilled that one hard-coded name onto the
single legacy account. The backfill was removed once it had served its
purpose — it had already run on the only installation that needed it, it
is a no-op on any new database, and a personal name does not belong in a
public repository. Anyone upgrading from before this column simply gets
NULL and is addressed by their username until they choose otherwise.

Idempotent — safe to re-run.

Revision ID: 012
Revises: 011
Create Date: 2026-10-01 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '012'
down_revision: Union[str, None] = '011'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

def upgrade() -> None:
    bind = op.get_bind()
    if "alfred_address" in {c["name"] for c in sa.inspect(bind).get_columns("bat_account")}:
        return
    op.add_column("bat_account", sa.Column("alfred_address", sa.String(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    if "alfred_address" in {c["name"] for c in sa.inspect(bind).get_columns("bat_account")}:
        with op.batch_alter_table("bat_account") as batch:
            batch.drop_column("alfred_address")
