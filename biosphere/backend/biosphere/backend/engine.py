"""Motor de control: proceso único que mide, decide, supervisa, actúa y registra.

    python -m biosphere.backend.engine

En modo SIMULATED el tiempo del invernadero es el tiempo real. En el primer arranque se
calcula un histórico; tras una parada, se recalcula el hueco. Todo queda etiquetado como
simulado.
"""

import logging
import random
import signal
import threading
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from biosphere.automation.controller import Controller, Decision, Outside
from biosphere.automation.safety import SafetyContext, supervise
from biosphere.automation.settings import ControlSettings, Setpoints
from biosphere.backend.config import Settings
from biosphere.core.actuators import ACTUATORS, ActuatorType, ControlMode, DeviceMode
from biosphere.core.crops import CropProfile
from biosphere.core.ports import Command, CommandOrigin
from biosphere.core.provenance import Provenance, Quality
from biosphere.core.variables import Variable
from biosphere.database.schema import (
    TIME_SERIES,
    Actuator,
    ActuatorCommand,
    ActuatorState,
    Alert,
    Base,
    CommandStatus,
    Crop,
    CropCycle,
    EngineState,
    Estimate,
    Event,
    Greenhouse,
    ResourceUsage,
    Sensor,
    SensorCalibration,
    SensorReading,
    WeatherObservation,
)
from biosphere.iot.gateway import CommandRefused, GatewayGuard
from biosphere.iot.quality import QualityMonitor
from biosphere.iot.simulated import SimulatedGateway
from biosphere.models.greenhouse import (
    MODEL_VERSION,
    CropParameters,
    Fluxes,
    State,
    Structure,
    initial_state,
)
from biosphere.models.risk import advance_fungal_index
from biosphere.simulation.plant import VirtualGreenhouse, true_values
from biosphere.simulation.scenarios import SALT_G_PER_EC_LITRE
from biosphere.simulation.weather import PROVIDER, SyntheticWeather
from sqlalchemy import Engine, create_engine, func, insert, select, text, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.orm import Session

log = logging.getLogger("biosphere.engine")

TICK_SECONDS = 5.0
CATCH_UP_STEP = 60.0
CATCH_UP_SAMPLING = 300.0
LOCK_KEY = 0x42494F  # un solo motor por base de datos
PROPOSAL_MINUTES = 15
#: Variación mínima para registrar una decisión o proponerla.
SIGNIFICANT = 0.1
#: Segundos mínimos entre dos órdenes distintas al mismo equipo, en tiempo simulado. Protege al
#: equipo; los tiempos de proceso (arranques de refrigeración, iluminación) los pone el supervisor.
DEVICE_DWELL_SECONDS = 5.0
#: Validez de una orden del motor. Si la pasarela no la entrega antes, no se entrega.
COMMAND_TTL_SECONDS = 60

LABELS: dict[Variable, str] = {
    Variable.AIR_TEMPERATURE: "Temperatura",
    Variable.RELATIVE_HUMIDITY: "Humedad relativa",
    Variable.CO2: "CO2",
    Variable.PH: "pH",
    Variable.EC: "Conductividad",
    Variable.SUBSTRATE_MOISTURE: "Humedad del sustrato",
}


class GreenhouseRunner:
    """Un invernadero. Todo su estado cabe en `snapshot()`, que permite reanudar tras una parada."""

    def __init__(self, session: Session, greenhouse: Greenhouse, now: datetime, history_days: int) -> None:
        self.id = greenhouse.id
        self.zone = ZoneInfo(greenhouse.timezone)
        self.area = greenhouse.floor_area_m2
        self.structure = Structure(height=greenhouse.height_m)
        self.device_mode = DeviceMode(greenhouse.device_mode)
        self.weather = SyntheticWeather(greenhouse.latitude, greenhouse.longitude, seed=1)
        self.quality = QualityMonitor()
        self.last_good: dict[Variable, tuple[float, datetime]] = {}
        self.last_sample: dict[str, datetime] = {}
        self.fluxes: Fluxes | None = None
        self.rows: dict[type[Base], list[dict[str, Any]]] = {}
        self.usage: dict[datetime, dict[str, Any]] = {}
        self.breach_since: dict[str, datetime] = {}
        self.calibration_checked: datetime | None = None
        self.calibration_debt: dict[str, str] = {}
        self.last_estimate: datetime | None = None
        self.last_weather: datetime | None = None
        self.levels = dict.fromkeys(ActuatorType, 0.0)
        self.manual = dict.fromkeys(ActuatorType, 0.0)
        self.logged = dict.fromkeys(ActuatorType, 0.0)
        self.notes: dict[ActuatorType, tuple[str, ...]] = {}
        self.irrigated_today, self.day = 0.0, date.min
        #: Segundos de bomba de cada dosificador en el día local, para el tope diario del supervisor.
        self.dosed_today: dict[ActuatorType, float] = {}
        self.fungal = 0.0

        saved = session.get(EngineState, greenhouse.id)
        oldest = now - timedelta(days=history_days)
        self.ts = oldest
        state: State | None = None
        self.cycle_id: int | None = None
        if saved is not None:
            data = saved.data
            self.cycle_id = saved.cycle_id
            state = State(**data["state"])
            self.ts = max(saved.ts, oldest)
            if self.ts > saved.ts:
                self._event(
                    "engine_gap", "warning", "Parada larga: el hueco anterior queda sin datos", self.ts
                )
            self.levels = {ActuatorType(k): v for k, v in data["levels"].items()}
            self.manual = {ActuatorType(k): v for k, v in data["manual"].items()}
            self.logged = dict(self.levels)
            self.fungal, self.irrigated_today = data["fungal"], data["irrigated_today"]
            # Los contadores de dosificación llegaron después que este estado guardado: si el motor
            # se reanuda desde uno antiguo, el día empieza a cero en vez de romperse.
            self.dosed_today = {ActuatorType(k): v for k, v in (data.get("dosed_today") or {}).items()}
            self.day = date.fromisoformat(data["day"])
            light = data["light"]
        else:
            light = 0.0
            self._event("engine_start", "info", "Primer arranque: se calcula el histórico simulado", self.ts)
        # Los equipos arrancan sin restricción de tiempo mínimo en el instante SIMULADO inicial
        self.since = dict.fromkeys(ActuatorType, self.ts - timedelta(days=1))
        # Toda la actuación pasa por la pasarela, también en modo simulado: el camino que se usará
        # con hardware es el único camino, y así está probado desde el primer día.
        self.gateway = SimulatedGateway(self.ts)
        self.link = GatewayGuard(self.gateway, dwell_seconds=DEVICE_DWELL_SECONDS)
        self._load(session, greenhouse, state)
        self.controller.light_integral = light
        if saved is not None:
            self.controller.resume_day(self.day)

    # --- configuración -----------------------------------------------------------------

    def _load(self, session: Session, greenhouse: Greenhouse, state: State | None) -> None:
        self.mode = ControlMode(greenhouse.control_mode)
        self.settings = ControlSettings.model_validate(greenhouse.control_settings)
        cycle = session.execute(
            select(CropCycle, Crop.profile)
            .join(Crop, Crop.id == CropCycle.crop_id)
            .where(CropCycle.greenhouse_id == self.id, CropCycle.ended_on.is_(None))
        ).one_or_none()
        if cycle is None:  # entre ciclos se conserva el último cultivo como referencia climática
            cycle = session.execute(
                select(CropCycle, Crop.profile)
                .join(Crop, Crop.id == CropCycle.crop_id)
                .where(CropCycle.greenhouse_id == self.id)
                .order_by(CropCycle.id.desc())
                .limit(1)
            ).one()
        self.crop = CropProfile.model_validate(cycle.profile)
        parameters = CropParameters.from_profile(self.crop)
        if state is None:
            # Biomasa de partida acorde con la edad: crecimiento lineal de 6 g/m²·d. Hipótesis.
            age = max(0, (self.ts.date() - cycle.CropCycle.planted_on).days)
            state = initial_state(
                parameters, self.structure, biomass=parameters.transplant_biomass + 0.006 * age
            )
        elif self.cycle_id is not None and cycle.CropCycle.id != self.cycle_id:
            fresh = initial_state(parameters, self.structure)
            state = state._replace(biomass=fresh.biomass, water=fresh.water, salt=fresh.salt, ph=fresh.ph)
            self._event("cycle_started", "info", f"Nuevo ciclo de {self.crop.name.lower()}", self.ts)
        self.cycle_id = cycle.CropCycle.id
        self.plant = VirtualGreenhouse(state, parameters, self.structure, random.Random())
        self.plant.apply(self.levels)
        self.setpoints = Setpoints.derive(
            self.crop, self.settings, self.structure.container_capacity, self.structure.wilting_point
        )
        self.controller = Controller(self.setpoints, self.settings)
        self.sensors = session.scalars(select(Sensor).where(Sensor.greenhouse_id == self.id)).all()
        actuators = session.scalars(select(Actuator).where(Actuator.greenhouse_id == self.id)).all()
        self.actuators = {ActuatorType(a.type): a for a in actuators}
        self._signature = self._configuration(session, greenhouse)
        session.expunge_all()

    def _configuration(self, session: Session, greenhouse: Greenhouse) -> tuple[object, ...]:
        cycle = session.scalar(
            select(CropCycle.id).where(CropCycle.greenhouse_id == self.id, CropCycle.ended_on.is_(None))
        )
        sensors = session.execute(select(Sensor.id, Sensor.enabled).where(Sensor.greenhouse_id == self.id))
        actuators = session.execute(
            select(Actuator.id, Actuator.enabled, Actuator.max_level).where(Actuator.greenhouse_id == self.id)
        )
        return (
            greenhouse.control_mode,
            repr(greenhouse.control_settings),
            cycle,
            tuple(sorted(map(tuple, sensors))),
            tuple(sorted(map(tuple, actuators))),
        )

    def refresh(self, session: Session) -> None:
        """Aplica cambios hechos desde la API sin reiniciar el motor."""
        greenhouse = session.get_one(Greenhouse, self.id)
        if self._configuration(session, greenhouse) == self._signature:
            session.expunge_all()
            return
        previous, light = self.mode, self.controller.light_integral
        self._load(session, greenhouse, self.plant.state)
        self.controller.light_integral = light
        self.controller.resume_day(self.day)
        if previous is not self.mode:
            self.manual = dict(self.levels)  # el cambio a manual no mueve nada

    # --- bucle -------------------------------------------------------------------------

    def advance(self, session: Session, until: datetime) -> None:
        """Avanza hasta `until`; con huecos grandes, a pasos de un minuto."""
        while (until - self.ts).total_seconds() > 0.5:
            gap = (until - self.ts).total_seconds()
            catching_up = gap > 2 * CATCH_UP_STEP
            dt = min(CATCH_UP_STEP, gap)
            self.ts += timedelta(seconds=dt)
            self._tick(session, dt, catching_up)
            if sum(map(len, self.rows.values())) > 5000:
                self.flush(session)
        self.flush(session)

    def _tick(self, session: Session, dt: float, catching_up: bool) -> None:
        now, local = self.ts, self.ts.astimezone(self.zone)
        sample = self.weather.current(now)
        self.fluxes = self.plant.advance(sample, dt)
        outside = Outside(
            sample.temperature_c,
            sample.relative_humidity_pct,
            sample.solar_radiation_w_m2,
            sample.wind_speed_m_s,
        )
        truth = true_values(self.plant.state, self.plant.inputs, outside.radiation, self.structure)
        self._measure(truth, now, CATCH_UP_SAMPLING if catching_up else 0.0)
        values = self._fresh_values(now, CATCH_UP_SAMPLING if catching_up else 0.0)
        if self.day != local.date():
            self.day, self.irrigated_today = local.date(), 0.0
            self.dosed_today = {}
        self.irrigated_today += self.fluxes.irrigation * dt
        for dosing in (ActuatorType.NUTRIENT_DOSING, ActuatorType.PH_DOSING):
            if self.levels[dosing] > 0:
                self.dosed_today[dosing] = self.dosed_today.get(dosing, 0.0) + dt
        self._account(now, dt)
        self.fungal = advance_fungal_index(
            self.fungal, truth[Variable.AIR_TEMPERATURE], truth[Variable.RELATIVE_HUMIDITY], dt
        )
        self._estimate(now)
        if self.last_weather is None or (now - self.last_weather).total_seconds() >= 300:
            self.last_weather = now
            self._add(
                WeatherObservation, greenhouse_id=self.id, ts=now, provider=PROVIDER,
                source=sample.source.value, temperature_c=outside.temperature,
                relative_humidity_pct=outside.humidity, solar_radiation_w_m2=outside.radiation,
                wind_speed_m_s=outside.wind,
            )  # fmt: skip

        context = SafetyContext(
            values,
            outside,
            self.setpoints,
            dict(self.levels),
            {k: (now - t).total_seconds() for k, t in self.since.items()},
            self.irrigated_today,
            dict(self.dosed_today),
            frozenset(k for k, a in self.actuators.items() if not a.enabled),
        )
        # El controlador se evalúa siempre: en manual y asistido mantiene al día su estado interno
        decisions = self.controller.decide(local, values, outside, self.levels, dt)
        automatic = self.mode is ControlMode.AUTOMATIC
        desired = {k: d.level for k, d in decisions.items()} if automatic else dict(self.manual)
        requested = {} if catching_up else self._pending(session, now)
        desired |= {k: c.requested_level for k, c in requested.items()}
        verdicts = supervise(desired, context)
        for kind, verdict in verdicts.items():
            level = min(verdict.level, self.actuators[kind].max_level)
            self.notes[kind] = verdict.notes
            if kind in requested:
                origin = CommandOrigin.USER
            elif automatic and kind in decisions:
                origin = decisions[kind].origin
            else:
                origin = CommandOrigin.SAFETY
            # Primero el equipo, después el registro: si la pasarela rechaza la orden, lo que se
            # anota es un rechazo. Al revés se anotaría como aplicado algo que no llegó a moverse.
            refusal = self._set_level(kind, level, now, origin)
            if kind in requested:
                self._resolve(requested[kind], level, verdict.notes, now, refusal)
            if refusal:
                continue
            if kind in requested:
                self.manual[kind] = level
            elif automatic and kind in decisions:
                self._log_decision(kind, decisions[kind], level, verdict.notes, now)
            elif not automatic and level != self.manual[kind]:
                note = "; ".join(verdict.notes) or "Límite de seguridad"
                self._record(kind, CommandOrigin.SAFETY, self.manual[kind], level, note, {}, now)
                self.manual[kind] = level
        # Lo que recibe el invernadero es lo que la pasarela confirmó, no lo que se pidió
        self.plant.apply(self.levels)
        if self.mode is ControlMode.ASSISTED and not catching_up:
            self._propose(session, decisions, context, now)
        self._alerts(session, values, local, now)

    # --- medida ------------------------------------------------------------------------

    def _measure(self, truth: dict[Variable, float], now: datetime, minimum_interval: float) -> None:
        for sensor in self.sensors:
            if not sensor.enabled:
                continue
            interval = max(sensor.sampling_seconds, minimum_interval)
            previous = self.last_sample.get(sensor.id)
            if previous is not None and (now - previous).total_seconds() < interval - 1:
                continue
            self.last_sample[sensor.id] = now
            variable = Variable(sensor.variable)
            value = self.plant.measure(sensor.id, variable, truth[variable], now)
            quality, reason = self.quality.assess(sensor.id, variable, value, now.timestamp())
            if quality is Quality.GOOD and value is not None:
                self.last_good[variable] = (value, now)
            self._add(
                SensorReading, sensor_id=sensor.id, ts=now, value=value, quality=quality.value,
                source=Provenance.SIMULATED.value,
            )  # fmt: skip
            key = f"sensor:{sensor.id}"
            if quality is Quality.GOOD:
                self.breach_since.pop(key, None)
            elif key not in self.breach_since:
                self.breach_since[key] = now
                self._event(
                    "anomaly", "warning", f"{sensor.id}: {reason}", now, {"sensor": sensor.id, "value": value}
                )

    def _fresh_values(self, now: datetime, minimum_interval: float) -> dict[Variable, float | None]:
        """Última lectura buena, si no es más vieja que tres intervalos."""
        limits = {
            Variable(s.variable): 3 * max(s.sampling_seconds, minimum_interval)
            for s in self.sensors
            if s.enabled
        }
        out: dict[Variable, float | None] = dict.fromkeys(Variable)
        for variable, (value, ts) in self.last_good.items():
            if (now - ts).total_seconds() <= limits.get(variable, -1):
                out[variable] = value
        return out

    # --- actuación ---------------------------------------------------------------------

    def _set_level(
        self, kind: ActuatorType, level: float, now: datetime, origin: CommandOrigin = CommandOrigin.RULE
    ) -> str:
        """Lleva un equipo a un nivel **a través de la pasarela**, nunca directamente.

        El nivel solo se da por aplicado cuando la pasarela lo confirma. Si el guardián rechaza la
        orden (enlace caído, parada, tiempo mínimo del equipo), el nivel no cambia y queda constancia
        del motivo: el operador debe poder ver por qué no se movió nada.

        Devuelve el motivo del rechazo, o una cadena vacía si el equipo quedó donde se pedía.
        """
        if level == self.levels[kind]:
            return ""
        actuator = self.actuators[kind]
        order = Command(
            actuator_id=str(actuator.id),
            actuator=kind,
            level=level,
            origin=origin,
            reason=f"Nivel objetivo {level:.0%}",
            issued_at=now,
            expires_at=now + timedelta(seconds=COMMAND_TTL_SECONDS),
        )
        try:
            acknowledgement = self.link.send(order, now)
        except CommandRefused as refused:
            self._event("command_refused", "warning", f"{ACTUATORS[kind].label}: {refused}", now)
            return str(refused)
        if not acknowledgement.accepted:
            detail = acknowledgement.detail or "la pasarela no aceptó la orden"
            self._event("command_refused", "warning", f"{ACTUATORS[kind].label}: {detail}", now)
            return detail

        applied = acknowledgement.level
        if (applied > 0) != (self.levels[kind] > 0):
            self.since[kind] = now
        self.levels[kind] = applied
        self._add(
            ActuatorState,
            actuator_id=actuator.id,
            ts=now,
            level=applied,
            power_w=applied * actuator.rated_power_w,
        )
        return ""

    def _log_decision(
        self, kind: ActuatorType, decision: Decision, level: float, notes: tuple[str, ...], now: datetime
    ) -> None:
        """Registra arranques, paradas y cambios apreciables; no cada ajuste mínimo."""
        previous = self.logged[kind]
        if (level > 0) == (previous > 0) and abs(level - previous) < 2 * SIGNIFICANT:
            return
        self.logged[kind] = level
        limited = notes and level != decision.level
        origin = CommandOrigin.SAFETY if limited else decision.origin
        reason = "; ".join(notes) if limited else decision.reason
        self._record(kind, origin, decision.level, level, reason, {}, now)

    def _record(
        self, kind: ActuatorType, origin: CommandOrigin, requested: float, applied: float, reason: str,
        evidence: dict[str, Any], now: datetime,
    ) -> None:  # fmt: skip
        self._add(
            ActuatorCommand, actuator_id=self.actuators[kind].id, origin=origin.value,
            status=CommandStatus.APPLIED.value, requested_level=requested, applied_level=applied,
            reason=reason,
            evidence=evidence, issued_at=now, expires_at=now + timedelta(minutes=1), resolved_at=now,
        )  # fmt: skip

    def _pending(self, session: Session, now: datetime) -> dict[ActuatorType, ActuatorCommand]:
        ids = [a.id for a in self.actuators.values()]
        session.execute(
            update(ActuatorCommand)
            .where(
                ActuatorCommand.actuator_id.in_(ids),
                ActuatorCommand.status.in_([CommandStatus.PENDING.value, CommandStatus.PROPOSED.value]),
                ActuatorCommand.expires_at <= now,
            )
            .values(status=CommandStatus.EXPIRED.value, resolved_at=now)
        )
        if self.mode is ControlMode.AUTOMATIC:
            return {}
        commands = session.scalars(
            select(ActuatorCommand)
            .where(
                ActuatorCommand.actuator_id.in_(ids), ActuatorCommand.status == CommandStatus.PENDING.value
            )
            .order_by(ActuatorCommand.issued_at)
        ).all()
        kinds = {a.id: k for k, a in self.actuators.items()}
        latest: dict[ActuatorType, ActuatorCommand] = {}
        for command in commands:
            replaced = latest.get(kinds[command.actuator_id])
            if replaced is not None:
                replaced.status, replaced.resolved_at = CommandStatus.REJECTED.value, now
                replaced.evidence = {"notes": ["Sustituida por una orden posterior"]}
            latest[kinds[command.actuator_id]] = command
        return latest

    def _resolve(
        self,
        command: ActuatorCommand,
        level: float,
        notes: tuple[str, ...],
        now: datetime,
        refusal: str = "",
    ) -> None:
        """Cierra una orden del usuario diciendo la verdad: aplicada solo si el equipo se movió."""
        kind = ActuatorType(next(a.type for a in self.actuators.values() if a.id == command.actuator_id))
        blocked = bool(refusal) or (
            bool(notes) and level == self.levels[kind] and level != command.requested_level
        )
        command.status = (CommandStatus.REJECTED if blocked else CommandStatus.APPLIED).value
        command.applied_level = None if blocked else level
        command.resolved_at = now
        command.evidence = command.evidence | {"notes": [*notes, *([refusal] if refusal else [])]}

    def _propose(
        self, session: Session, decisions: dict[ActuatorType, Decision], context: SafetyContext, now: datetime
    ) -> None:
        feasible = supervise(dict(self.manual) | {k: d.level for k, d in decisions.items()}, context)
        ids = [a.id for a in self.actuators.values()]
        open_ids = set(
            session.scalars(
                select(ActuatorCommand.actuator_id).where(
                    ActuatorCommand.actuator_id.in_(ids),
                    (ActuatorCommand.status == CommandStatus.PROPOSED.value)
                    # Tras rechazar una propuesta no se insiste durante su periodo de validez
                    | (
                        (ActuatorCommand.status == CommandStatus.REJECTED.value)
                        & (ActuatorCommand.origin != CommandOrigin.USER.value)
                        & (ActuatorCommand.expires_at > now)
                    ),
                )
            )
        )
        for kind, decision in decisions.items():
            level, actuator = feasible[kind].level, self.actuators[kind]
            if abs(level - self.levels[kind]) < SIGNIFICANT or actuator.id in open_ids:
                continue
            session.add(
                ActuatorCommand(
                    actuator_id=actuator.id, origin=decision.origin.value, 
                    status=CommandStatus.PROPOSED.value,
                    requested_level=level, reason=decision.reason, issued_at=now,
                    expires_at=now + timedelta(minutes=PROPOSAL_MINUTES),
                )
            )  # fmt: skip

    # --- balances, estimaciones y alertas ----------------------------------------------

    def _account(self, now: datetime, dt: float) -> None:
        assert self.fluxes is not None
        f, hour = self.fluxes, now.replace(minute=0, second=0, microsecond=0)
        row = self.usage.setdefault(
            hour,
            {k: 0.0 for k in ("irrigation_l", "cooling_l", "drainage_l", "heat_kwh", "fertiliser_g")}
            | {"electricity_kwh": dict.fromkeys((a.value for a in ActuatorType), 0.0)},
        )
        row["irrigation_l"] += f.irrigation * dt * self.area
        row["cooling_l"] += f.fog * dt * self.area
        row["drainage_l"] += f.drainage * dt * self.area
        row["heat_kwh"] += f.heating * dt * self.area / 3.6e6
        row["fertiliser_g"] += f.nutrients * dt * self.area * SALT_G_PER_EC_LITRE
        for kind, level in self.levels.items():
            row["electricity_kwh"][kind.value] += level * self.actuators[kind].rated_power_w * dt / 3.6e6

    def _estimate(self, now: datetime) -> None:
        if self.last_estimate is not None and (now - self.last_estimate).total_seconds() < 600:
            return
        self.last_estimate = now
        assert self.fluxes is not None
        biomass = self.plant.state.biomass
        quantities = {
            "biomass": 1000 * biomass,
            "leaf_area_index": self.plant.crop.lai(biomass),
            "transpiration": self.fluxes.transpiration * 3600,
            "growth_rate": self.fluxes.growth * 3600 * 1000,
            "water_stress": 1 - self.fluxes.water_stress,
            "fungal_risk": self.fungal,
        }
        for quantity, value in quantities.items():
            self._add(
                Estimate, greenhouse_id=self.id, quantity=quantity, ts=now, value=value,
                source=Provenance.ESTIMATED.value, model_version=MODEL_VERSION,
            )  # fmt: skip

    #: Cada cuánto se consulta el historial de calibraciones. No hace falta más a menudo: una
    #: calibración vencida lo lleva estando horas, y la consulta es a base de datos.
    CALIBRATION_CHECK_HOURS = 6

    def _calibration_debt(self, session: Session, now: datetime) -> dict[str, str]:
        """Sensores cuya calibración ha vencido, con el motivo. Consultado de tanto en tanto.

        Un sensor vencido **sigue midiendo** y su lectura se sigue usando: lo que se pierde no es el
        dato, es la posibilidad de defenderlo. Por eso es aviso y no descarte.

        En modo simulado no hay nada que calibrar: un sensor virtual no deriva ni se ensucia, y
        avisar de que «nunca se ha calibrado» sería un aviso inventado. Calibrar un modelo es otra
        cosa, y no se llama calibración de instrumento.
        """
        if self.device_mode is not DeviceMode.HARDWARE:
            return {}
        checked = self.calibration_checked
        if checked is not None and (now - checked).total_seconds() < self.CALIBRATION_CHECK_HOURS * 3600:
            return self.calibration_debt
        latest = (
            select(SensorCalibration)
            .ext(distinct_on(SensorCalibration.sensor_id))
            .where(SensorCalibration.sensor_id.in_([s.id for s in self.sensors]))
            .order_by(SensorCalibration.sensor_id, SensorCalibration.ts.desc())
        )
        last = {row.sensor_id: (row.ts, row.interval_days) for row in session.scalars(latest)}
        debt: dict[str, str] = {}
        for sensor in self.sensors:
            if sensor.id not in last:
                debt[sensor.id] = "nunca se ha calibrado"
                continue
            when, interval = last[sensor.id]
            days = (now - when).total_seconds() / 86400
            if days > interval:
                debt[sensor.id] = f"{days:.0f} días sin calibrar, con un intervalo de {interval}"
        self.calibration_checked, self.calibration_debt = now, debt
        return debt

    def _conditions(
        self, values: dict[Variable, float | None], local: datetime, calibration: dict[str, str]
    ) -> dict[str, tuple[bool, float, str, str]]:
        """clave → (activa, minutos que debe durar, gravedad, mensaje)."""
        climate, root = self.crop.climate, self.crop.root_zone
        day = 8 <= local.hour < 20
        ranges: dict[Variable, tuple[float, float, float]] = {
            Variable.AIR_TEMPERATURE: (
                climate.temperature_day.min if day else climate.temperature_night.min,
                climate.temperature_day.max if day else climate.temperature_night.max,
                3,
            ),
            Variable.RELATIVE_HUMIDITY: (climate.relative_humidity.min, climate.relative_humidity.max, 12),
            Variable.EC: (root.ec.min, root.ec.max, 0.2),
            Variable.PH: (root.ph.min, root.ph.max, 0.1),
            Variable.SUBSTRATE_MOISTURE: (self.setpoints.moisture_start - 6, 100, 0),
        }
        out: dict[str, tuple[bool, float, str, str]] = {}
        for variable, (low, high, margin) in ranges.items():
            value = values[variable]
            active = value is not None and not low - margin <= value <= high + margin
            side = "por debajo" if value is not None and value < low else "por encima"
            message = f"{LABELS[variable]} {side} del rango del cultivo"
            out[f"range:{variable.value}"] = (active, 30, "warning", message)
        tank = values[Variable.TANK_LEVEL]
        out["tank"] = (tank is not None and tank < 20, 0, "critical", "Depósito de riego por debajo del 20 %")
        out["fungal"] = (self.fungal > 0.7, 0, "warning", "Ambiente muy favorable para hongos")
        for sensor in self.sensors:
            missing = sensor.enabled and values[Variable(sensor.variable)] is None
            name = f"{sensor.id} sin lectura fiable"
            out[f"stale:{sensor.id}"] = (missing, 0, "critical", name)
        for sensor_id, reason in calibration.items():
            out[f"calibration:{sensor_id}"] = (True, 0, "warning", f"{sensor_id}: {reason}")
        return out

    def _alerts(
        self, session: Session, values: dict[Variable, float | None], local: datetime, now: datetime
    ) -> None:
        if not hasattr(self, "open_alerts"):
            self.open_alerts = set(
                session.scalars(
                    select(Alert.key).where(Alert.greenhouse_id == self.id, Alert.closed_at.is_(None))
                )
            )
        conditions = self._conditions(values, local, self._calibration_debt(session, now))
        for key, (active, minutes, severity, message) in conditions.items():
            if not active:
                self.breach_since.pop(key, None)
                if key in self.open_alerts:
                    self._close_alert(session, key, now)
                continue
            since = self.breach_since.setdefault(key, now)
            if key not in self.open_alerts and (now - since).total_seconds() >= minutes * 60:
                self.open_alerts.add(key)
                session.add(
                    Alert(greenhouse_id=self.id, key=key, severity=severity, message=message, opened_at=since)
                )
                session.flush()
        for key in self.open_alerts - conditions.keys():
            self._close_alert(session, key, now)

    def _close_alert(self, session: Session, key: str, now: datetime) -> None:
        self.open_alerts = self.open_alerts - {key}
        session.execute(
            update(Alert)
            .where(Alert.greenhouse_id == self.id, Alert.key == key, Alert.closed_at.is_(None))
            .values(closed_at=now)
        )

    # --- persistencia ------------------------------------------------------------------

    def _add(self, table: type[Base], **row: Any) -> None:
        self.rows.setdefault(table, []).append(row)

    def _event(
        self, kind: str, severity: str, message: str, ts: datetime, data: dict[str, Any] | None = None
    ) -> None:
        self._add(
            Event,
            ts=ts,
            greenhouse_id=self.id,
            kind=kind,
            severity=severity,
            message=message,
            data=data or {},
        )

    def snapshot(self) -> dict[str, Any]:
        return {
            "state": self.plant.state._asdict(),
            "levels": {k.value: v for k, v in self.levels.items()},
            "manual": {k.value: v for k, v in self.manual.items()},
            "notes": {k.value: list(v) for k, v in self.notes.items()},
            "fungal": self.fungal,
            "irrigated_today": self.irrigated_today,
            "dosed_today": {k.value: v for k, v in self.dosed_today.items()},
            "day": self.day.isoformat(),
            "light": self.controller.light_integral,
        }

    def flush(self, session: Session) -> None:
        for table, rows in self.rows.items():
            statement = insert(table)
            if table.__tablename__ in TIME_SERIES:
                # Recalcular un tramo ya escrito no debe fallar: el modelo es determinista
                statement = upsert(table).on_conflict_do_nothing()
            session.execute(statement, rows)
        self.rows.clear()
        for hour, row in self.usage.items():
            statement = upsert(ResourceUsage).values(greenhouse_id=self.id, hour=hour, **row)
            # Suma por actuador en SQL: varias escrituras de la misma hora se acumulan
            merged = func.jsonb_build_object(
                *(
                    part
                    for a in ActuatorType
                    for part in (
                        text(f"'{a.value}'"),
                        text(
                            f"(resource_usage.electricity_kwh->>'{a.value}')::float"
                            f" + (excluded.electricity_kwh->>'{a.value}')::float"
                        ),
                    )
                )
            )
            totals = {
                k: getattr(ResourceUsage, k) + statement.excluded[k] for k in row if k != "electricity_kwh"
            }
            session.execute(
                statement.on_conflict_do_update(
                    index_elements=["greenhouse_id", "hour"], set_=totals | {"electricity_kwh": merged}
                )
            )
        self.usage.clear()
        state = {"ts": self.ts, "cycle_id": self.cycle_id, "data": self.snapshot()}
        session.execute(
            upsert(EngineState)
            .values(greenhouse_id=self.id, **state)
            .on_conflict_do_update(index_elements=["greenhouse_id"], set_=state)
        )


def run_once(engine: Engine, runners: dict[int, GreenhouseRunner], now: datetime, history_days: int) -> None:
    with Session(engine) as session:
        ids = session.scalars(select(Greenhouse.id).order_by(Greenhouse.id)).all()
    for greenhouse_id in ids:
        with Session(engine, expire_on_commit=False) as session, session.begin():
            runner = runners.get(greenhouse_id)
            if runner is None:
                greenhouse = session.get_one(Greenhouse, greenhouse_id)
                runner = GreenhouseRunner(session, greenhouse, now, history_days)
            else:
                runner.refresh(session)
            runner.advance(session, now)
        # Solo se conserva tras confirmar: si algo falla, se reconstruye desde la base de datos
        runners[greenhouse_id] = runner


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = Settings()
    engine = create_engine(str(settings.database_url), pool_pre_ping=True)
    stop = threading.Event()
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: stop.set())
    with engine.connect() as lock:
        if not lock.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": LOCK_KEY}):
            raise SystemExit("Ya hay otro motor activo sobre esta base de datos")
        lock.commit()
        log.info("Motor iniciado en modo %s", settings.device_mode.value)
        runners: dict[int, GreenhouseRunner] = {}
        while not stop.is_set():
            try:
                lock.execute(text("SELECT 1"))  # si se pierde esta conexión, se pierde el bloqueo
                lock.commit()
                run_once(engine, runners, datetime.now(UTC), settings.history_days)
            except Exception:
                log.exception("Fallo en el ciclo: se reanuda desde el último estado guardado")
                runners.clear()
                if lock.closed or lock.invalidated:
                    raise SystemExit("Conexión de bloqueo perdida") from None
            stop.wait(TICK_SECONDS)
    log.info("Motor detenido")


if __name__ == "__main__":
    main()
