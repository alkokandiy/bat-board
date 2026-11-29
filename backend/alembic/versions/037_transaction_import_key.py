"""A transaction remembers where it was imported from.

Importing a ledger twice must not double it. The export being imported has no
row ids of its own, so identity has to come from the content: the instant, the
kind, the amount, the account, the category and the note — plus which
occurrence it is, because a person really can buy the same coffee twice in the
same minute and both are real.

Stored as a hash rather than the fields themselves: it is only ever compared,
never read, and a ledger should not carry a second copy of every note.

Unique per owner, not globally: two people importing the same shop on the same
day at the same price is a coincidence, not a duplicate. A NULL means the row
was typed in rather than imported, and NULLs do not collide in a unique index
on either Postgres or SQLite, so hand-entered rows are unaffected.

Revision ID: 037
Revises: 036
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "037"
down_revision: Union[str, None] = "036"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("finance_transactions") as batch:
        batch.add_column(sa.Column("import_key", sa.String(), nullable=True))
    op.create_index("ix_finance_txn_import_key", "finance_transactions",
                    ["owner_id", "import_key"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_finance_txn_import_key", table_name="finance_transactions")
    with op.batch_alter_table("finance_transactions") as batch:
        batch.drop_column("import_key")
