"""The library: finite things you are working through, and the habit that moves them.

A book, a course, a set of labs, a hundred CTFs. The count of what is left
does not belong on the habit — a habit says you did the thing today, which is
a different question from how much of a particular thing remains.

Progress is NOT stored. It is `opening_milli` plus every habit amount that
says it went toward this material. The attribution is written on the amount
row when it is logged and never changed, which is what makes unlinking lose
nothing and relinking count nothing twice — a date cursor cannot tell
"before the link" from "after it" within a single day.

The link lives on the habit and is UNIQUE, so one material has at most one
habit. Two habits feeding one book would each be shown the whole progress and
neither could say what it had contributed.

Purely additive. A user with no materials is in exactly the state they are in
now, and `material_id` on an existing habit is NULL, which means what it has
always meant: this habit is not working through anything.

Revision ID: 044
Revises: 043
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "044"
down_revision: Union[str, None] = "043"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "bat_materials",
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False, server_default="book"),
        sa.Column("author", sa.String(), nullable=True),
        sa.Column("unit", sa.String(), nullable=False),
        # Thousandths, like the habit amounts this is summed from. NULL is a
        # real answer: a course that keeps adding videos has no total.
        sa.Column("total_milli", sa.Integer(), nullable=True),
        sa.Column("opening_milli", sa.Integer(), nullable=False, server_default="0"),
        # Banked when a habit is deleted, since deleting it takes its amount
        # rows — and their attribution — with it.
        sa.Column("carried_milli", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("archived", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("owner_id", sa.Integer(),
                  sa.ForeignKey("bat_account.id", ondelete="CASCADE"), nullable=False),
    )
    op.create_index("ix_bat_materials_owner_id", "bat_materials", ["owner_id"])

    # Named explicitly: SQLite rewrites the table to drop a constraint, and an
    # auto-generated name is one batch_alter_table cannot find on the way down.
    with op.batch_alter_table("bat_habits") as batch:
        batch.add_column(sa.Column("material_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("material_linked_on", sa.String(), nullable=True))
        batch.create_foreign_key("fk_bat_habits_material_id", "bat_materials",
                                 ["material_id"], ["id"])
        batch.create_unique_constraint("uq_bat_habits_material_id", ["material_id"])
    op.create_index("ix_bat_habits_material_id", "bat_habits", ["material_id"])

    with op.batch_alter_table("attachments") as batch:
        batch.add_column(sa.Column("material_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_attachments_material_id", "bat_materials",
                                 ["material_id"], ["id"], ondelete="CASCADE")
        batch.create_unique_constraint("uq_attachments_material_id", ["material_id"])
    op.create_index("ix_attachments_material_id", "attachments", ["material_id"])

    # Each amount remembers what it went toward. SET NULL rather than CASCADE:
    # deleting a material must never delete the days somebody worked on it —
    # the habit's own record of having read is not the book's to take away.
    with op.batch_alter_table("bat_habit_amounts") as batch:
        batch.add_column(sa.Column("material_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_bat_habit_amounts_material_id", "bat_materials",
                                 ["material_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_bat_habit_amounts_material_id", "bat_habit_amounts",
                    ["material_id"])


def downgrade() -> None:
    op.drop_index("ix_bat_habit_amounts_material_id", table_name="bat_habit_amounts")
    with op.batch_alter_table("bat_habit_amounts") as batch:
        batch.drop_constraint("fk_bat_habit_amounts_material_id", type_="foreignkey")
        batch.drop_column("material_id")

    op.drop_index("ix_attachments_material_id", table_name="attachments")
    with op.batch_alter_table("attachments") as batch:
        batch.drop_constraint("uq_attachments_material_id", type_="unique")
        batch.drop_constraint("fk_attachments_material_id", type_="foreignkey")
        batch.drop_column("material_id")

    op.drop_index("ix_bat_habits_material_id", table_name="bat_habits")
    with op.batch_alter_table("bat_habits") as batch:
        batch.drop_constraint("uq_bat_habits_material_id", type_="unique")
        batch.drop_constraint("fk_bat_habits_material_id", type_="foreignkey")
        batch.drop_column("material_linked_on")
        batch.drop_column("material_id")

    op.drop_index("ix_bat_materials_owner_id", table_name="bat_materials")
    op.drop_table("bat_materials")
