"""Roles, scoped accounts, conditional orders, competitions and historical replay."""

import sqlalchemy as sa
from alembic import op

revision = "c4218b79a201"
down_revision = "9a55c4930379"
branch_labels = depends_on = None


def upgrade():
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("is_admin", sa.Boolean(), server_default="0", nullable=False))
        batch.add_column(sa.Column("is_active", sa.Boolean(), server_default="1", nullable=False))
    uniques = sa.inspect(op.get_bind()).get_unique_constraints("accounts")
    with op.batch_alter_table(
        "accounts", naming_convention={"uq": "uq_%(table_name)s_%(column_0_name)s"}
    ) as batch:
        batch.add_column(
            sa.Column("scope", sa.String(80), server_default="personal", nullable=False)
        )
        for constraint in uniques:
            if constraint["column_names"] == ["user_id"]:
                batch.drop_constraint(constraint["name"] or "uq_accounts_user_id", type_="unique")
        batch.create_unique_constraint("account_user_scope_unique", ["user_id", "scope"])
        batch.create_index("ix_accounts_user_id", ["user_id"])
    with op.batch_alter_table("orders") as batch:
        batch.drop_constraint("order_status_valid", type_="check")
        batch.alter_column("status", existing_type=sa.String(8), type_=sa.String(10))
        batch.add_column(
            sa.Column("order_type", sa.String(10), server_default="MARKET", nullable=False)
        )
        batch.add_column(sa.Column("trigger_price", sa.BigInteger(), nullable=True))
        batch.add_column(
            sa.Column("provider", sa.String(20), server_default="demo", nullable=False)
        )
        batch.create_check_constraint(
            "order_status_valid", "status IN ('OPEN', 'FILLED', 'REJECTED', 'CANCELLED')"
        )
        batch.create_check_constraint(
            "order_trigger_valid",
            "(order_type = 'MARKET' AND trigger_price IS NULL) OR "
            "(order_type = 'LIMIT' AND trigger_price IS NOT NULL AND trigger_price > 0) OR "
            "(order_type = 'STOP' AND side = 'SELL' "
            "AND trigger_price IS NOT NULL AND trigger_price > 0)",
        )
    op.create_table(
        "competitions",
        sa.CheckConstraint(
            "initial_cash > 0 AND ends_at > starts_at", name="competition_rules_valid"
        ),
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("initial_cash", sa.BigInteger(), nullable=False),
        sa.Column("allowed_symbols", sa.String(2000), nullable=False),
        sa.Column("starts_at", sa.BigInteger(), nullable=False),
        sa.Column("ends_at", sa.BigInteger(), nullable=False),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
    )
    op.create_table(
        "replay_datasets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("source", sa.String(300), nullable=False),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
    )
    op.create_table(
        "replay_points",
        sa.CheckConstraint("price > 0 AND timestamp > 0", name="replay_point_valid"),
        sa.Column(
            "dataset_id", sa.String(36), sa.ForeignKey("replay_datasets.id"), primary_key=True
        ),
        sa.Column("symbol", sa.String(10), primary_key=True),
        sa.Column("timestamp", sa.BigInteger(), primary_key=True),
        sa.Column("price", sa.BigInteger(), nullable=False),
    )
    op.create_table(
        "replay_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "account_id", sa.String(36), sa.ForeignKey("accounts.id"), nullable=False, unique=True
        ),
        sa.Column("dataset_id", sa.String(36), sa.ForeignKey("replay_datasets.id"), nullable=False),
        sa.Column("clock", sa.BigInteger(), nullable=False),
    )
    op.create_table(
        "admin_audit",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("actor_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("target", sa.String(100), nullable=False),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
    )


def downgrade():
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT COUNT(*) FROM accounts WHERE scope != 'personal'")).scalar():
        raise RuntimeError("Export scoped accounts before downgrading; no automatic data deletion.")
    if bind.execute(sa.text("SELECT COUNT(*) FROM orders WHERE order_type != 'MARKET'")).scalar():
        raise RuntimeError(
            "Conditional order history requires the new schema; restore a backup instead."
        )
    for name in ["admin_audit", "replay_runs", "replay_points", "replay_datasets", "competitions"]:
        op.drop_table(name)
    with op.batch_alter_table("orders") as batch:
        batch.drop_constraint("order_status_valid", type_="check")
        batch.drop_constraint("order_trigger_valid", type_="check")
        for name in ["order_type", "trigger_price", "provider"]:
            batch.drop_column(name)
        batch.alter_column("status", existing_type=sa.String(10), type_=sa.String(8))
        batch.create_check_constraint("order_status_valid", "status IN ('FILLED', 'REJECTED')")
    with op.batch_alter_table("accounts") as batch:
        batch.drop_constraint("account_user_scope_unique", type_="unique")
        batch.drop_index("ix_accounts_user_id")
        batch.drop_column("scope")
        batch.create_unique_constraint("accounts_user_id_key", ["user_id"])
    with op.batch_alter_table("users") as batch:
        batch.drop_column("is_active")
        batch.drop_column("is_admin")
