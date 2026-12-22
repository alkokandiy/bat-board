"""Things you are saving for.

A goal is a target and the accounts that count toward it. It holds no balance
of its own: saving toward a goal is the ordinary act of having more in an
account, so there is no second ledger here and no way for the two to drift
apart.

Two tables rather than one, because the relationship is many-to-many in both
directions — one account can serve the car and the wedding at once, and one
goal can draw on cash and savings together. The link rows cascade from both
sides, so deleting an account stops it counting instead of leaving a stale id
behind.

Purely additive: nothing existing is touched, and a user with no goals is in
exactly the state they are in now.

Revision ID: 043
Revises: 042
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "043"
down_revision: Union[str, None] = "042"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "finance_goals",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        # BigInteger for the same reason accounts use it: a car priced in som
        # overflows a 32-bit column before anyone has saved anything.
        sa.Column("target_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(), nullable=False),
        sa.Column("target_date", sa.Date(), nullable=True),
        sa.Column("archived", sa.Boolean(), server_default="0", nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["bat_account.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_finance_goals_id", "finance_goals", ["id"])
    op.create_index("ix_finance_goals_owner_id", "finance_goals", ["owner_id"])

    op.create_table(
        "finance_goal_accounts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("goal_id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["goal_id"], ["finance_goals.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["account_id"], ["finance_accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("goal_id", "account_id", name="uq_finance_goal_account"),
    )
    op.create_index("ix_finance_goal_accounts_id", "finance_goal_accounts", ["id"])
    op.create_index("ix_finance_goal_accounts_goal_id", "finance_goal_accounts", ["goal_id"])
    op.create_index("ix_finance_goal_accounts_account_id", "finance_goal_accounts", ["account_id"])


def downgrade() -> None:
    op.drop_index("ix_finance_goal_accounts_account_id", table_name="finance_goal_accounts")
    op.drop_index("ix_finance_goal_accounts_goal_id", table_name="finance_goal_accounts")
    op.drop_index("ix_finance_goal_accounts_id", table_name="finance_goal_accounts")
    op.drop_table("finance_goal_accounts")
    op.drop_index("ix_finance_goals_owner_id", table_name="finance_goals")
    op.drop_index("ix_finance_goals_id", table_name="finance_goals")
    op.drop_table("finance_goals")
