"""Attachments: a file kept beside a record.

Receipts first, but the table is not called `receipts` — the thing being
modelled is "a file that belongs to one of this person's rows", and the first
mission attachment should not need a second table that means the same thing.

Additive only. No existing column is touched, so an older deploy keeps
working against this schema and nothing already recorded can be lost.

Revision ID: 038
Revises: 037
"""

from alembic import op
import sqlalchemy as sa

revision = "038"
down_revision = "037"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "attachments",
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        # Where the bytes actually live. Opaque on purpose: nothing but the
        # object store may interpret it, so the store can be swapped.
        sa.Column("object_key", sa.String(), nullable=False),
        sa.Column("content_type", sa.String(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        # What the person called it. Shown back to them; never used to build
        # the object key, because a filename is user input.
        sa.Column("original_name", sa.String(), nullable=True),
        sa.Column("caption", sa.String(), nullable=True),
        # What it is attached to. Nullable with a CASCADE: deleting the
        # transaction takes its receipts' rows with it.
        sa.Column("transaction_id", sa.Integer(),
                  sa.ForeignKey("finance_transactions.id", ondelete="CASCADE"),
                  nullable=True, index=True),
        sa.Column("owner_id", sa.Integer(),
                  sa.ForeignKey("bat_account.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("created_at", sa.DateTime(), nullable=False,
                  server_default=sa.func.now()),
    )


def downgrade():
    op.drop_table("attachments")
