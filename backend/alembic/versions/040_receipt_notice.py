"""When this person was told where their receipt photographs go.

A cheque is the most sensitive image in this app. It can carry a card
number, a name, an address and a signature, and reading one means sending
it to an LLM provider — which, under the user's own key, may be a third
party they have never thought about in connection with their shopping.

That has to be said plainly, before the first one is sent, and in the place
where they are actually handing it over — not buried in a settings page
nobody opens. Said once, because a warning repeated on every receipt is a
warning nobody reads by the third one.

Nullable with no default: NULL means "has never been told", which is the
truth for every existing row, and the only value that makes the first
reading say it.

Revision ID: 040
Revises: 039
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "040"
down_revision: Union[str, None] = "039"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("bat_account") as batch:
        batch.add_column(sa.Column("receipt_notice_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("bat_account") as batch:
        batch.drop_column("receipt_notice_at")
