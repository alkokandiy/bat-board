"""A transaction carries the tag it was exported with.

Money Manager's export has a Tag column. The importer read it and threw it
away, because the owner's own export had none in it and a column nobody
fills is a column nobody should carry. He has since asked for it, and a tag
is the one piece of the old record this ledger was still losing on the way
in — which makes a re-import lossy in a way nothing else is.

Nullable, no default, no backfill: every existing row genuinely has no tag,
and inventing an empty string for 416 of them would be writing data to
record the absence of data.

Deliberately NOT a second category. A tag crosses the tree — "work" spans
transport, food and tech — which is exactly what one level of categories
cannot express and why both exist in the app this replaces.

Revision ID: 039
Revises: 038
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "039"
down_revision: Union[str, None] = "038"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("finance_transactions") as batch:
        batch.add_column(sa.Column("tag", sa.String(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("finance_transactions") as batch:
        batch.drop_column("tag")
