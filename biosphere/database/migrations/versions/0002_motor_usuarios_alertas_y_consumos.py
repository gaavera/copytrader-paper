"""Motor de control: usuarios, alertas, estimaciones y consumos."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "app_user",
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("password_hash", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.CheckConstraint("role IN ('viewer', 'operator', 'admin')", name=op.f("ck_app_user_role")),
        sa.PrimaryKeyConstraint("username", name=op.f("pk_app_user")),
    )
    op.create_table(
        "alert",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("greenhouse_id", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("severity", sa.String(), nullable=False),
        sa.Column("message", sa.String(), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_by", sa.String(), nullable=True),
        sa.CheckConstraint("severity IN ('info', 'warning', 'critical')", name=op.f("ck_alert_severity")),
        sa.ForeignKeyConstraint(
            ["greenhouse_id"], ["greenhouse.id"], name=op.f("fk_alert_greenhouse_id_greenhouse")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_alert")),
    )
    op.create_index(
        "uq_alert_open",
        "alert",
        ["greenhouse_id", "key"],
        unique=True,
        postgresql_where=sa.text("closed_at IS NULL"),
    )
    op.create_table(
        "engine_state",
        sa.Column("greenhouse_id", sa.Integer(), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cycle_id", sa.Integer(), nullable=True),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(
            ["greenhouse_id"], ["greenhouse.id"], name=op.f("fk_engine_state_greenhouse_id_greenhouse")
        ),
        sa.PrimaryKeyConstraint("greenhouse_id", name=op.f("pk_engine_state")),
    )
    op.create_table(
        "estimate",
        sa.Column("greenhouse_id", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.String(), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("value", sa.Double(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("model_version", sa.String(), nullable=False),
        sa.CheckConstraint("source IN ('estimated', 'predicted')", name=op.f("ck_estimate_model_output")),
        sa.ForeignKeyConstraint(
            ["greenhouse_id"], ["greenhouse.id"], name=op.f("fk_estimate_greenhouse_id_greenhouse")
        ),
        sa.PrimaryKeyConstraint("greenhouse_id", "quantity", "ts", name=op.f("pk_estimate")),
    )
    op.create_table(
        "resource_usage",
        sa.Column("greenhouse_id", sa.Integer(), nullable=False),
        sa.Column("hour", sa.DateTime(timezone=True), nullable=False),
        sa.Column("irrigation_l", sa.Double(), nullable=False),
        sa.Column("cooling_l", sa.Double(), nullable=False),
        sa.Column("drainage_l", sa.Double(), nullable=False),
        sa.Column("heat_kwh", sa.Double(), nullable=False),
        sa.Column("fertiliser_g", sa.Double(), nullable=False),
        sa.Column("electricity_kwh", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(
            ["greenhouse_id"], ["greenhouse.id"], name=op.f("fk_resource_usage_greenhouse_id_greenhouse")
        ),
        sa.PrimaryKeyConstraint("greenhouse_id", "hour", name=op.f("pk_resource_usage")),
    )
    op.add_column("actuator_command", sa.Column("username", sa.String(), nullable=True))
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM pg_extension WHERE extname = 'timescaledb'")):
        op.execute("SELECT create_hypertable('estimate', 'ts', create_default_indexes => FALSE)")
    op.add_column(
        "greenhouse",
        sa.Column(
            "control_settings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("greenhouse", "control_settings")
    op.drop_column("actuator_command", "username")
    op.drop_table("resource_usage")
    op.drop_table("estimate")
    op.drop_table("engine_state")
    op.drop_index("uq_alert_open", table_name="alert", postgresql_where=sa.text("closed_at IS NULL"))
    op.drop_table("alert")
    op.drop_table("app_user")
