"""esquema inicial"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "crop",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("slug", sa.String(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("profile", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_crop")),
        sa.UniqueConstraint("slug", "version", name=op.f("uq_crop_slug")),
    )
    op.create_table(
        "greenhouse",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("latitude", sa.Double(), nullable=False),
        sa.Column("longitude", sa.Double(), nullable=False),
        sa.Column("timezone", sa.String(), nullable=False),
        sa.Column("floor_area_m2", sa.Double(), nullable=False),
        sa.Column("height_m", sa.Double(), nullable=False),
        sa.Column("control_mode", sa.String(), server_default="manual", nullable=False),
        sa.Column("device_mode", sa.String(), server_default="simulated", nullable=False),
        sa.CheckConstraint(
            "control_mode IN ('assisted', 'automatic', 'manual')", name=op.f("ck_greenhouse_control_mode")
        ),
        sa.CheckConstraint(
            "device_mode IN ('hardware', 'simulated')", name=op.f("ck_greenhouse_device_mode")
        ),
        sa.CheckConstraint("floor_area_m2 > 0 AND height_m > 0", name=op.f("ck_greenhouse_positive_size")),
        sa.CheckConstraint(
            "latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180",
            name=op.f("ck_greenhouse_position"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_greenhouse")),
        sa.UniqueConstraint("name", name=op.f("uq_greenhouse_name")),
    )
    op.create_table(
        "actuator",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("greenhouse_id", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(), nullable=False),
        sa.Column("location", sa.String(), nullable=False),
        sa.Column("rated_power_w", sa.Double(), nullable=False),
        sa.Column("max_level", sa.Double(), server_default=sa.text("1"), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.CheckConstraint(
            "type IN ('cooling', 'fan', 'heating', 'irrigation', 'lighting', 'nutrient_dosing', 'ph_dosing', 'window')",
            name=op.f("ck_actuator_type"),
        ),
        sa.CheckConstraint("max_level > 0 AND max_level <= 1", name=op.f("ck_actuator_max_level")),
        sa.ForeignKeyConstraint(
            ["greenhouse_id"], ["greenhouse.id"], name=op.f("fk_actuator_greenhouse_id_greenhouse")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_actuator")),
    )
    op.create_table(
        "crop_cycle",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("greenhouse_id", sa.Integer(), nullable=False),
        sa.Column("crop_id", sa.Integer(), nullable=False),
        sa.Column("planted_on", sa.Date(), nullable=False),
        sa.Column("ended_on", sa.Date(), nullable=True),
        sa.Column("plants_per_m2", sa.Double(), nullable=False),
        sa.Column("measured_yield_kg_m2", sa.Double(), nullable=True),
        sa.CheckConstraint("ended_on IS NULL OR ended_on >= planted_on", name=op.f("ck_crop_cycle_dates")),
        sa.ForeignKeyConstraint(["crop_id"], ["crop.id"], name=op.f("fk_crop_cycle_crop_id_crop")),
        sa.ForeignKeyConstraint(
            ["greenhouse_id"], ["greenhouse.id"], name=op.f("fk_crop_cycle_greenhouse_id_greenhouse")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_crop_cycle")),
    )
    op.create_index(
        "uq_crop_cycle_active",
        "crop_cycle",
        ["greenhouse_id"],
        unique=True,
        postgresql_where=sa.text("ended_on IS NULL"),
    )
    op.create_table(
        "event",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("greenhouse_id", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("severity", sa.String(), nullable=False),
        sa.Column("message", sa.String(), nullable=False),
        sa.Column(
            "data",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.CheckConstraint("severity IN ('info', 'warning', 'critical')", name=op.f("ck_event_severity")),
        sa.ForeignKeyConstraint(
            ["greenhouse_id"], ["greenhouse.id"], name=op.f("fk_event_greenhouse_id_greenhouse")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_event")),
    )
    op.create_index(op.f("ix_event_ts"), "event", ["ts"], unique=False)
    op.create_table(
        "sensor",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("greenhouse_id", sa.Integer(), nullable=False),
        sa.Column("variable", sa.String(), nullable=False),
        sa.Column("unit", sa.String(), nullable=False),
        sa.Column("location", sa.String(), nullable=False),
        sa.Column("sampling_seconds", sa.Integer(), nullable=False),
        sa.Column("operating_min", sa.Double(), nullable=False),
        sa.Column("operating_max", sa.Double(), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.CheckConstraint(
            "variable IN ('air_temperature', 'co2', 'ec', 'illuminance', 'par', 'ph', 'relative_humidity', 'root_temperature', 'substrate_moisture', 'tank_level')",
            name=op.f("ck_sensor_variable"),
        ),
        sa.CheckConstraint("operating_min < operating_max", name=op.f("ck_sensor_operating_range")),
        sa.CheckConstraint("sampling_seconds > 0", name=op.f("ck_sensor_sampling")),
        sa.ForeignKeyConstraint(
            ["greenhouse_id"], ["greenhouse.id"], name=op.f("fk_sensor_greenhouse_id_greenhouse")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sensor")),
    )
    op.create_table(
        "weather_observation",
        sa.Column("greenhouse_id", sa.Integer(), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("temperature_c", sa.Double(), nullable=False),
        sa.Column("relative_humidity_pct", sa.Double(), nullable=False),
        sa.Column("solar_radiation_w_m2", sa.Double(), nullable=False),
        sa.Column("wind_speed_m_s", sa.Double(), nullable=False),
        sa.CheckConstraint(
            "source IN ('measured', 'simulated')", name=op.f("ck_weather_observation_observational")
        ),
        sa.ForeignKeyConstraint(
            ["greenhouse_id"], ["greenhouse.id"], name=op.f("fk_weather_observation_greenhouse_id_greenhouse")
        ),
        sa.PrimaryKeyConstraint("greenhouse_id", "ts", "provider", name=op.f("pk_weather_observation")),
    )
    op.create_table(
        "actuator_command",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("actuator_id", sa.String(), nullable=False),
        sa.Column("origin", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("requested_level", sa.Double(), nullable=False),
        sa.Column("applied_level", sa.Double(), nullable=True),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column(
            "evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(status = 'applied') = (applied_level IS NOT NULL)",
            name=op.f("ck_actuator_command_applied_has_level"),
        ),
        sa.CheckConstraint(
            "origin IN ('optimizer', 'pid', 'rule', 'safety', 'user')",
            name=op.f("ck_actuator_command_origin"),
        ),
        sa.CheckConstraint(
            "status IN ('applied', 'expired', 'pending', 'proposed', 'rejected')",
            name=op.f("ck_actuator_command_status"),
        ),
        sa.CheckConstraint("applied_level BETWEEN 0 AND 1", name=op.f("ck_actuator_command_applied_level")),
        sa.CheckConstraint("expires_at > issued_at", name=op.f("ck_actuator_command_expiry")),
        sa.CheckConstraint(
            "requested_level BETWEEN 0 AND 1", name=op.f("ck_actuator_command_requested_level")
        ),
        sa.ForeignKeyConstraint(
            ["actuator_id"], ["actuator.id"], name=op.f("fk_actuator_command_actuator_id_actuator")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_actuator_command")),
    )
    op.create_index(
        op.f("ix_actuator_command_actuator_id"), "actuator_command", ["actuator_id"], unique=False
    )
    op.create_index(
        "ix_actuator_command_queue",
        "actuator_command",
        ["issued_at"],
        unique=False,
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_table(
        "actuator_state",
        sa.Column("actuator_id", sa.String(), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("level", sa.Double(), nullable=False),
        sa.Column("power_w", sa.Double(), nullable=False),
        sa.Column("fault", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.CheckConstraint("level BETWEEN 0 AND 1", name=op.f("ck_actuator_state_level")),
        sa.ForeignKeyConstraint(
            ["actuator_id"], ["actuator.id"], name=op.f("fk_actuator_state_actuator_id_actuator")
        ),
        sa.PrimaryKeyConstraint("actuator_id", "ts", name=op.f("pk_actuator_state")),
    )
    op.create_table(
        "sensor_reading",
        sa.Column("sensor_id", sa.String(), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("value", sa.Double(), nullable=True),
        sa.Column("quality", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.CheckConstraint("quality IN ('bad', 'good', 'suspect')", name=op.f("ck_sensor_reading_quality")),
        sa.CheckConstraint(
            "source IN ('measured', 'simulated')", name=op.f("ck_sensor_reading_observational")
        ),
        sa.CheckConstraint(
            "value > '-Infinity' AND value < 'Infinity'", name=op.f("ck_sensor_reading_finite")
        ),
        sa.CheckConstraint(
            "value IS NOT NULL OR quality = 'bad'", name=op.f("ck_sensor_reading_missing_is_bad")
        ),
        sa.ForeignKeyConstraint(
            ["sensor_id"], ["sensor.id"], name=op.f("fk_sensor_reading_sensor_id_sensor")
        ),
        sa.PrimaryKeyConstraint("sensor_id", "ts", name=op.f("pk_sensor_reading")),
    )
    # TimescaleDB es opcional: sin la extensión, las series quedan como tablas normales.
    connection = op.get_bind()
    if connection.scalar(sa.text("SELECT count(*) FROM pg_available_extensions WHERE name = 'timescaledb'")):
        op.execute("CREATE EXTENSION IF NOT EXISTS timescaledb")
        for table in ("sensor_reading", "actuator_state", "weather_observation"):
            # La clave primaria (id, ts) ya cubre las consultas por sensor y rango temporal.
            op.execute(f"SELECT create_hypertable('{table}', 'ts', create_default_indexes => FALSE)")


def downgrade() -> None:
    op.drop_table("sensor_reading")
    op.drop_table("actuator_state")
    op.drop_index(
        "ix_actuator_command_queue",
        table_name="actuator_command",
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.drop_index(op.f("ix_actuator_command_actuator_id"), table_name="actuator_command")
    op.drop_table("actuator_command")
    op.drop_table("weather_observation")
    op.drop_table("sensor")
    op.drop_index(op.f("ix_event_ts"), table_name="event")
    op.drop_table("event")
    op.drop_index(
        "uq_crop_cycle_active", table_name="crop_cycle", postgresql_where=sa.text("ended_on IS NULL")
    )
    op.drop_table("crop_cycle")
    op.drop_table("actuator")
    op.drop_table("greenhouse")
    op.drop_table("crop")
