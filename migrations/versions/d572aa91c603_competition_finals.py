"""Persist competition standings at the deadline."""

import sqlalchemy as sa
from alembic import op

revision = "d572aa91c603"
down_revision = "c4218b79a201"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "competition_finals",
        sa.Column(
            "competition_id", sa.String(36), sa.ForeignKey("competitions.id"), primary_key=True
        ),
        sa.Column("finalized_at", sa.BigInteger(), nullable=False),
        sa.Column("cutoff", sa.BigInteger(), nullable=False),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("results", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("competition_finals")
