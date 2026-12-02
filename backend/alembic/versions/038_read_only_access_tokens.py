"""Personal access tokens grow a scope, so one can be read-only.

`bat_pats` existed already but was Telegram's alone: it was looked up by
`telegram_chat_id` and had no notion of what a token may do. A desktop client
needs a token it can send as `Authorization: Bearer`, that lasts longer than a
login, and that cannot change anything.

Three columns:

- `scope` — "telegram" for every existing row, "read" for the new kind. Server
  default "telegram" so rows written before this migration keep behaving
  exactly as they did; nothing is backfilled and nothing changes meaning.
- `token_prefix` — the first few characters, kept so a list of tokens can show
  *which* token is which without storing the secret. The hash remains the only
  copy of anything sensitive.
- `expires_at` — nullable. A token with no expiry is the common case and is
  fine; a token with one is better, and there was no way to ask for it.

Worth stating because it is the actual security boundary: a read token is
refused everywhere by construction, not by a list of blocked routes. Every
authenticated endpoint resolves its user through `get_current_user`, which
decodes a JWT — a `bbpat_` string is not one, so it fails there before any
route code runs. Only the one endpoint that opts into the read dependency
accepts it. A new write route is therefore safe by default rather than safe if
somebody remembers.

Revision ID: 038
Revises: 037
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "038"
down_revision: Union[str, None] = "037"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("bat_pats") as batch:
        batch.add_column(sa.Column("scope", sa.String(), nullable=False,
                                   server_default="telegram"))
        batch.add_column(sa.Column("token_prefix", sa.String(), nullable=True))
        batch.add_column(sa.Column("expires_at", sa.DateTime(), nullable=True))
    op.create_index("ix_bat_pats_scope", "bat_pats", ["scope"])


def downgrade() -> None:
    op.drop_index("ix_bat_pats_scope", table_name="bat_pats")
    with op.batch_alter_table("bat_pats") as batch:
        batch.drop_column("expires_at")
        batch.drop_column("token_prefix")
        batch.drop_column("scope")
