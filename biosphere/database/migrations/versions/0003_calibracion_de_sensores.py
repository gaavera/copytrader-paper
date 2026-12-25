"""Historial de calibración de sensores."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sensor_calibration",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("sensor_id", sa.String(), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reference", sa.Float(), nullable=False),
        sa.Column("measured", sa.Float(), nullable=False),
        sa.Column("standard", sa.String(), nullable=False),
        sa.Column("operator", sa.String(), nullable=False),
        sa.Column("interval_days", sa.Integer(), server_default=sa.text("90"), nullable=False),
        sa.Column("note", sa.String(), nullable=True),
        sa.CheckConstraint("interval_days > 0", name=op.f("ck_sensor_calibration_interval_days")),
        sa.ForeignKeyConstraint(
            ["sensor_id"], ["sensor.id"], name=op.f("fk_sensor_calibration_sensor_id_sensor")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sensor_calibration")),
    )
    op.create_index("ix_sensor_calibration_sensor", "sensor_calibration", ["sensor_id", "ts"])


def downgrade() -> None:
    op.drop_index("ix_sensor_calibration_sensor", table_name="sensor_calibration")
    op.drop_table("sensor_calibration")
