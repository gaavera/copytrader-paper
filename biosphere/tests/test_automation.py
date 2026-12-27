"""Controlador, supervisor de seguridad, calidad de lecturas y recomendaciones."""

from datetime import UTC, datetime

import pytest
from biosphere.automation.advice import Recommendation, recommend
from biosphere.automation.controller import Controller, Outside
from biosphere.automation.safety import (
    CRITICAL_VENT,
    MAX_DAILY_DOSING,
    MAX_DAILY_IRRIGATION,
    SafetyContext,
    supervise,
)
from biosphere.automation.settings import ControlSettings, Setpoints
from biosphere.core.actuators import ActuatorType as A
from biosphere.core.crops import CropProfile
from biosphere.core.provenance import Quality
from biosphere.core.variables import Variable as V
from biosphere.iot.quality import QualityMonitor
from biosphere.models.greenhouse import Structure
from conftest import ROOT
from yaml import safe_load

STRUCTURE = Structure()
NOON = datetime(2026, 6, 1, 13, 0, tzinfo=UTC)
NIGHT = datetime(2026, 6, 1, 3, 0, tzinfo=UTC)
SUNNY = Outside(temperature=22.0, humidity=55.0, radiation=600.0, wind=2.0)
IDLE = dict.fromkeys(A, 0.0)


@pytest.fixture(scope="module")
def tomato() -> CropProfile:
    return CropProfile.model_validate(safe_load((ROOT / "datasets/crops/tomato.yaml").read_text("utf-8")))


@pytest.fixture
def setpoints(tomato: CropProfile) -> Setpoints:
    return Setpoints.derive(tomato, ControlSettings(), STRUCTURE.container_capacity, STRUCTURE.wilting_point)


def _values(**changes: float | None) -> dict[V, float | None]:
    base: dict[V, float | None] = {
        V.AIR_TEMPERATURE: 22.0, V.RELATIVE_HUMIDITY: 65.0, V.ROOT_TEMPERATURE: 20.0, V.CO2: 420.0,
        V.PAR: 400.0, V.ILLUMINANCE: 20000.0, V.SUBSTRATE_MOISTURE: 60.0, V.EC: 3.0, V.PH: 6.0,
        V.TANK_LEVEL: 80.0,
    }  # fmt: skip
    return base | {V[name]: value for name, value in changes.items()}


def _context(setpoints: Setpoints, values: dict[V, float | None], **changes: object) -> SafetyContext:
    defaults: dict[str, object] = {
        "values": values, "outside": SUNNY, "setpoints": setpoints, "current": IDLE,
        "seconds_in_state": dict.fromkeys(A, 86400.0), "irrigated_today": 0.0,
    }  # fmt: skip
    return SafetyContext(**(defaults | changes))  # type: ignore[arg-type]


# --- controlador ---------------------------------------------------------------------------


def test_cold_greenhouse_is_heated(setpoints: Setpoints) -> None:
    controller = Controller(setpoints, ControlSettings())
    decisions = controller.decide(NIGHT, _values(AIR_TEMPERATURE=10.0), SUNNY, IDLE, 60)
    assert decisions[A.HEATING].level > 0
    assert decisions[A.WINDOW].level == 0


def test_hot_greenhouse_is_ventilated_only_when_outside_is_cooler(setpoints: Setpoints) -> None:
    values = _values(AIR_TEMPERATURE=30.0)
    cool = Controller(setpoints, ControlSettings()).decide(NOON, values, SUNNY, IDLE, 60)
    hot_outside = Outside(temperature=34.0, humidity=30.0, radiation=800.0, wind=2.0)
    warm = Controller(setpoints, ControlSettings()).decide(NOON, values, hot_outside, IDLE, 60)
    assert cool[A.WINDOW].level > 0
    assert warm[A.WINDOW].level == 0
    assert "no enfría" in warm[A.WINDOW].reason


def test_irrigation_has_hysteresis(setpoints: Setpoints) -> None:
    controller = Controller(setpoints, ControlSettings())
    dry = _values(SUBSTRATE_MOISTURE=setpoints.moisture_start - 2)
    assert controller.decide(NOON, dry, SUNNY, IDLE, 60)[A.IRRIGATION].level == 1
    middle = _values(SUBSTRATE_MOISTURE=(setpoints.moisture_start + setpoints.moisture_stop) / 2)
    assert controller.decide(NOON, middle, SUNNY, IDLE, 60)[A.IRRIGATION].level == 1
    wet = _values(SUBSTRATE_MOISTURE=setpoints.moisture_stop + 1)
    assert controller.decide(NOON, wet, SUNNY, IDLE, 60)[A.IRRIGATION].level == 0


def test_humid_night_opens_window_without_chattering(setpoints: Setpoints) -> None:
    """Al rondar el límite de humedad la ventana no debe abrirse y cerrarse cada paso."""
    controller = Controller(setpoints, ControlSettings())
    levels, switches = dict(IDLE), 0
    for i in range(40):
        humidity = setpoints.humidity_max + (5 if i % 2 else 1)
        decision = controller.decide(
            NIGHT, _values(AIR_TEMPERATURE=15.0, RELATIVE_HUMIDITY=humidity), SUNNY, levels, 60
        )
        if (decision[A.WINDOW].level > 0) != (levels[A.WINDOW] > 0):
            switches += 1
        levels = {k: d.level for k, d in decision.items()}
    assert levels[A.WINDOW] > 0
    assert switches == 1


def test_unreadable_variable_leaves_its_loop_undecided(setpoints: Setpoints) -> None:
    decisions = Controller(setpoints, ControlSettings()).decide(
        NOON, _values(AIR_TEMPERATURE=None, SUBSTRATE_MOISTURE=None, PH=None, PAR=None), SUNNY, IDLE, 60
    )
    assert not {A.HEATING, A.WINDOW, A.COOLING, A.IRRIGATION, A.PH_DOSING, A.LIGHTING} & decisions.keys()


def test_disabled_subsystem_is_never_commanded(setpoints: Setpoints) -> None:
    settings = ControlSettings(heating_enabled=False, irrigation_enabled=False)
    decisions = Controller(setpoints, settings).decide(
        NIGHT, _values(AIR_TEMPERATURE=8.0, SUBSTRATE_MOISTURE=30.0), SUNNY, IDLE, 60
    )
    assert decisions[A.HEATING].level == 0
    assert decisions[A.IRRIGATION].level == 0


def test_lighting_stops_once_the_daily_light_is_reached(setpoints: Setpoints) -> None:
    controller = Controller(setpoints, ControlSettings())
    dim = _values(PAR=50.0)
    assert controller.decide(NOON, dim, SUNNY, IDLE, 60)[A.LIGHTING].level == 1
    controller.light_integral = setpoints.dli + 5
    assert controller.decide(NOON, dim, SUNNY, IDLE, 60)[A.LIGHTING].level == 0


# --- seguridad -----------------------------------------------------------------------------


def test_heating_and_cooling_are_interlocked(setpoints: Setpoints) -> None:
    verdicts = supervise({A.HEATING: 1.0, A.COOLING: 1.0}, _context(setpoints, _values()))
    assert verdicts[A.COOLING].level == 0
    assert verdicts[A.COOLING].notes


def test_window_closes_with_strong_wind(setpoints: Setpoints) -> None:
    gale = SUNNY._replace(wind=18.0)
    verdict = supervise({A.WINDOW: 1.0}, _context(setpoints, _values(), outside=gale))[A.WINDOW]
    assert verdict.level == pytest.approx(0.1)
    assert "15 m/s" in verdict.notes[0]


def test_missing_temperature_stops_climate_and_opens_a_minimum(setpoints: Setpoints) -> None:
    verdicts = supervise(
        {A.HEATING: 1.0, A.COOLING: 1.0, A.WINDOW: 0.0},
        _context(setpoints, _values(AIR_TEMPERATURE=None)),
    )
    assert verdicts[A.HEATING].level == 0
    assert verdicts[A.COOLING].level == 0
    assert verdicts[A.WINDOW].level == pytest.approx(0.2)


@pytest.mark.parametrize(
    ("desired", "values", "extra", "kind"),
    [
        ({A.IRRIGATION: 1.0}, {"TANK_LEVEL": 5.0}, {}, A.IRRIGATION),
        ({A.IRRIGATION: 1.0}, {"TANK_LEVEL": None}, {}, A.IRRIGATION),
        ({A.IRRIGATION: 1.0}, {"SUBSTRATE_MOISTURE": None}, {}, A.IRRIGATION),
        ({A.IRRIGATION: 1.0}, {}, {"irrigated_today": MAX_DAILY_IRRIGATION}, A.IRRIGATION),
        ({A.NUTRIENT_DOSING: 1.0}, {}, {}, A.NUTRIENT_DOSING),  # sin riego no se dosifica
        ({A.NUTRIENT_DOSING: 1.0, A.IRRIGATION: 1.0}, {"EC": None}, {}, A.NUTRIENT_DOSING),
        ({A.PH_DOSING: 1.0}, {"PH": 4.0}, {}, A.PH_DOSING),
        ({A.PH_DOSING: 1.0}, {"PH": None}, {}, A.PH_DOSING),
        ({A.HEATING: 1.0}, {"AIR_TEMPERATURE": 36.0}, {}, A.HEATING),
        ({A.COOLING: 1.0}, {"AIR_TEMPERATURE": 7.0}, {}, A.COOLING),
    ],
)
def test_interlocks_block_dangerous_orders(
    setpoints: Setpoints,
    desired: dict[A, float],
    values: dict[str, float | None],
    extra: dict[str, object],
    kind: A,
) -> None:
    verdict = supervise(desired, _context(setpoints, _values(**values), **extra))[kind]
    assert verdict.level == 0
    assert verdict.notes


def test_acid_and_nutrients_are_not_dosed_together(setpoints: Setpoints) -> None:
    verdicts = supervise(
        {A.IRRIGATION: 1.0, A.NUTRIENT_DOSING: 1.0, A.PH_DOSING: 1.0},
        _context(setpoints, _values(PH=7.0)),
    )
    assert verdicts[A.NUTRIENT_DOSING].level == 1
    assert verdicts[A.PH_DOSING].level == 0


def test_minimum_dwell_time_prevents_fast_cycling(setpoints: Setpoints) -> None:
    context = _context(
        setpoints, _values(), current=IDLE | {A.LIGHTING: 1.0}, seconds_in_state=dict.fromkeys(A, 60.0)
    )
    verdict = supervise({A.LIGHTING: 0.0}, context)[A.LIGHTING]
    assert verdict.level == 1
    assert "arranques" in verdict.notes[0]


def test_disabled_device_is_forced_off(setpoints: Setpoints) -> None:
    context = _context(setpoints, _values(), disabled=frozenset({A.HEATING}))
    assert supervise({A.HEATING: 1.0}, context)[A.HEATING].level == 0


def test_non_modulating_actuators_are_rounded(setpoints: Setpoints) -> None:
    verdicts = supervise(
        {A.IRRIGATION: 0.4, A.NUTRIENT_DOSING: 0.6, A.IRRIGATION: 0.4}, _context(setpoints, _values())
    )
    assert (verdicts[A.IRRIGATION].level, verdicts[A.NUTRIENT_DOSING].level) == (0.0, 0.0)
    both = supervise({A.IRRIGATION: 0.6, A.NUTRIENT_DOSING: 0.6}, _context(setpoints, _values()))
    assert (both[A.IRRIGATION].level, both[A.NUTRIENT_DOSING].level) == (1.0, 1.0)


def test_every_actuator_is_always_decided(setpoints: Setpoints) -> None:
    assert supervise({}, _context(setpoints, _values())).keys() == set(A)


# --- calidad de las lecturas ------------------------------------------------------------


def test_quality_monitor_flags_faults() -> None:
    monitor = QualityMonitor()
    assert monitor.assess("s", V.AIR_TEMPERATURE, 20.0, 0)[0] is Quality.GOOD
    assert monitor.assess("s", V.AIR_TEMPERATURE, None, 60)[0] is Quality.BAD
    out_of_range = monitor.assess("s", V.AIR_TEMPERATURE, 120.0, 120)
    assert out_of_range[0] is Quality.BAD and "rango" in out_of_range[1]
    jump = monitor.assess("s", V.AIR_TEMPERATURE, 45.0, 180)
    assert jump[0] is Quality.SUSPECT and "rápido" in jump[1]


def test_quality_monitor_detects_frozen_sensor() -> None:
    monitor, verdict = QualityMonitor(), (Quality.GOOD, "")
    for minute in range(70):
        verdict = monitor.assess("s", V.AIR_TEMPERATURE, 21.0, minute * 60)
    assert verdict[0] is Quality.SUSPECT
    assert "congelado" in verdict[1]


# --- recomendaciones ----------------------------------------------------------------------


def _recommend(
    tomato: CropProfile, setpoints: Setpoints, values: dict[V, float | None], **extra: object
) -> list[Recommendation]:
    defaults: dict[str, object] = {"fungal_index": 0.0, "water_stress": 0.0, "area_m2": 200.0, "is_day": True}
    return recommend(values, SUNNY, IDLE, tomato, setpoints, **(defaults | extra))  # type: ignore[arg-type]


def test_dry_substrate_is_recommended_for_irrigation(tomato: CropProfile, setpoints: Setpoints) -> None:
    out = _recommend(tomato, setpoints, _values(SUBSTRATE_MOISTURE=30.0))
    irrigate = next(r for r in out if r.key == "irrigate")
    assert "30,0 %" in irrigate.evidence
    assert irrigate.priority in {"high", "medium"}


def test_lamps_with_sunlight_report_the_saving(tomato: CropProfile, setpoints: Setpoints) -> None:
    out = recommend(
        _values(), SUNNY, IDLE | {A.LIGHTING: 1.0}, tomato, setpoints,
        fungal_index=0.0, water_stress=0.0, area_m2=200.0, is_day=True,
    )  # fmt: skip
    lamps = next(r for r in out if r.key == "lamps")
    assert lamps.saving is not None and "kWh" in lamps.saving
    assert lamps.level == 0


def test_missing_readings_are_reported(tomato: CropProfile, setpoints: Setpoints) -> None:
    out = _recommend(tomato, setpoints, _values(PH=None))
    assert any(r.key == "sensors" and r.priority == "high" for r in out)


def test_comfortable_greenhouse_needs_no_action(tomato: CropProfile, setpoints: Setpoints) -> None:
    assert _recommend(tomato, setpoints, _values(EC=3.0, PH=6.0)) == []


def test_la_integral_del_pi_se_descarga(setpoints: Setpoints) -> None:
    """Un PI no puede dejar error estacionario, y la regla de libro aquí lo dejaba.

    Congelar la integración siempre que la salida está saturada y el error empuja en esa misma
    dirección deja la integral clavada en 1,0 después de un día caluroso: con la integral recortada
    a [0, 1] no hay forma de descargarla. Con el invernadero justo en la consigna el error vale
    cero pero la orden sale al 100 %, y el invernadero se estabiliza un grado por encima.
    """
    controller = Controller(setpoints, ControlSettings())
    controller._integral = 1.0
    outside = Outside(temperature=5.0, humidity=80.0, radiation=0.0, wind=1.0)
    levels = dict.fromkeys(A, 0.0)
    warm = {v: None for v in V} | {V.AIR_TEMPERATURE: setpoints.heating_night + 6, V.PAR: 0.0}
    for _ in range(30):
        controller.decide(datetime(2026, 1, 10, 3, tzinfo=UTC), warm, outside, levels, 60.0)
    assert controller._integral < 0.1  # media hora de sobra para descargarla

    # Y en la consigna, con la integral ya descargada, no se pide calor a tope
    at_target = {v: None for v in V} | {V.AIR_TEMPERATURE: setpoints.heating_night, V.PAR: 0.0}
    decision = controller.decide(datetime(2026, 1, 10, 3, tzinfo=UTC), at_target, outside, levels, 60.0)
    assert decision[A.HEATING].level < 0.2


def test_acid_is_only_dosed_while_irrigating(setpoints: Setpoints) -> None:
    """El ácido va atado al riego, como los nutrientes.

    Sin circulación se dosifica a ciegas: lo que mide la sonda no es lo que hay donde cae el ácido.
    Los nutrientes ya estaban atados; el ácido no, y ese era el hueco.
    """
    context = _context(setpoints, _values(PH=8.5))
    assert supervise({A.PH_DOSING: 1.0, A.IRRIGATION: 0.0}, context)[A.PH_DOSING].level == 0
    assert supervise({A.PH_DOSING: 1.0, A.IRRIGATION: 1.0}, context)[A.PH_DOSING].level == 1


@pytest.mark.parametrize("pump", [A.PH_DOSING, A.NUTRIENT_DOSING])
def test_dosing_has_a_daily_ceiling_like_irrigation(setpoints: Setpoints, pump: A) -> None:
    """Un sensor averiado en un valor alto pero creíble no puede dejar una bomba trabajando sin fin.

    Un pH de 8,5 en agua dura no llama la atención, y mirando solo la lectura el supervisor no tiene
    forma de distinguir una sonda atascada de un agua que de verdad hay que corregir. Lo que sí puede
    es contar cuánto lleva dosificando.
    """
    values = _values(PH=8.5)
    fresh = _context(setpoints, values, dosed_today={pump: MAX_DAILY_DOSING - 60})
    spent = _context(setpoints, values, dosed_today={pump: MAX_DAILY_DOSING})
    order = {pump: 1.0, A.IRRIGATION: 1.0}
    assert supervise(order, fresh)[pump].level == 1
    verdict = supervise(order, spent)[pump]
    assert verdict.level == 0
    assert any("Máximo diario de dosificación" in note for note in verdict.notes)


def test_a_missing_dosing_counter_does_not_authorise_dosing(setpoints: Setpoints) -> None:
    """Sin contador no se supone nada: se comprueba el tope sobre lo que haya, que es cero."""
    context = _context(setpoints, _values(PH=8.5), dosed_today={})
    assert supervise({A.PH_DOSING: 1.0, A.IRRIGATION: 1.0}, context)[A.PH_DOSING].level == 1


def test_extreme_heat_forces_a_minimum_opening(setpoints: Setpoints) -> None:
    """Lo que el supervisor ya hacía sin lectura y no hacía con una lectura extrema.

    Por encima de 40 °C el cultivo se pierde en horas. Negarse a abrir sabiendo la temperatura,
    cuando se abre justamente por no saberla, era la incoherencia.
    """
    warm = _context(setpoints, _values(AIR_TEMPERATURE=35.0))
    assert supervise({A.WINDOW: 0.0}, warm)[A.WINDOW].level == 0
    verdict = supervise({A.WINDOW: 0.0}, _context(setpoints, _values(AIR_TEMPERATURE=45.0)))[A.WINDOW]
    assert verdict.level == pytest.approx(CRITICAL_VENT)
    assert any("Ventilación forzada" in note for note in verdict.notes)


def test_wind_still_wins_over_the_forced_opening(setpoints: Setpoints) -> None:
    """Una racha fuerte con la ventana abierta rompe la estructura, y eso también es una pérdida."""
    gale = Outside(temperature=30.0, humidity=40.0, radiation=800.0, wind=18.0)
    verdict = supervise({A.WINDOW: 0.0}, _context(setpoints, _values(AIR_TEMPERATURE=45.0), outside=gale))[
        A.WINDOW
    ]
    assert verdict.level == pytest.approx(0.1)
    assert any("Viento" in note for note in verdict.notes)


def test_the_daily_irrigation_ceiling_only_stops_the_next_order(setpoints: Setpoints) -> None:
    """El tope no recorta el riego en curso: impide empezar otro. Lo que se pasa está acotado.

    Queda medido para que no crezca sin que nadie se entere: con el paso de 60 s del motor y el
    caudal nominal de goteo, el exceso máximo es 0,1 L/m², el 0,7 % del tope.
    """
    almost = _context(setpoints, _values(), irrigated_today=MAX_DAILY_IRRIGATION - 0.1)
    assert supervise({A.IRRIGATION: 1.0}, almost)[A.IRRIGATION].level == 1
    spent = _context(setpoints, _values(), irrigated_today=MAX_DAILY_IRRIGATION)
    assert supervise({A.IRRIGATION: 1.0}, spent)[A.IRRIGATION].level == 0
    overshoot = (6.0 / 3600) * 60
    assert overshoot / MAX_DAILY_IRRIGATION < 0.01


def test_an_incomplete_context_refuses_to_decide(setpoints: Setpoints) -> None:
    """Mejor romper que inventar el estado de un equipo.

    Si al contexto le falta el estado actual de un actuador, el supervisor no puede saber si está
    conmutando ni respetar su tiempo mínimo entre arranques. Suponer que está parado sería decidir
    con un dato inventado, así que levanta la excepción y que la trate quien le llamó.
    """
    with pytest.raises(KeyError):
        supervise({A.HEATING: 1.0}, _context(setpoints, _values(), current={A.HEATING: 0.0}))


def test_ventilation_does_not_dry_when_the_air_outside_is_wetter(setpoints: Setpoints) -> None:
    """Deshumidificar por ventilación depende del vapor absoluto, no de la humedad relativa.

    Con 25 °C y 88 % dentro hay 20,2 g/m³ de vapor; fuera, a 30 °C y 80 %, hay 24,2. Abrir ahí mete
    cuatro gramos por metro cúbico en vez de sacarlos. El controlador miraba solo la humedad de
    dentro, que es relativa, y abría igual.
    """
    inside = _values(AIR_TEMPERATURE=25.0, RELATIVE_HUMIDITY=88.0)
    muggy = Outside(temperature=30.0, humidity=80.0, radiation=500.0, wind=2.0)
    dry = Outside(temperature=12.0, humidity=70.0, radiation=500.0, wind=2.0)

    opened = Controller(setpoints, ControlSettings()).decide(NOON, inside, dry, IDLE, 60.0)
    assert opened[A.WINDOW].level > 0, "con la noche fría y seca sí hay que abrir"

    shut = Controller(setpoints, ControlSettings()).decide(NOON, inside, muggy, IDLE, 60.0)
    assert shut[A.WINDOW].level == 0, "abrir con el aire de fuera más húmedo moja más"
    assert shut[A.WINDOW].reason != "", "un cierre sin motivo no se puede auditar"


def test_the_acid_pulse_counts_what_was_dosed_not_what_was_asked(setpoints: Setpoints) -> None:
    """El supervisor puede cortar la dosificación, y el controlador tiene que enterarse.

    Sin riego no se dosifica ácido, y hay tope diario. Contando lo pedido en vez de lo aplicado, el
    controlador agotaba su pulso de cinco minutos y se iba a descansar media hora creyendo haber
    corregido un pH que seguía alto. Medido antes del arreglo: cuarenta minutos, diez órdenes, cero
    dosificaciones y treinta minutos de descanso.
    """
    high = _values(PH=setpoints.ph[1] + 0.7, SUBSTRATE_MOISTURE=90.0)
    levels = dict(IDLE)  # la bomba nunca llega a moverse: el supervisor la corta

    controller = Controller(setpoints, ControlSettings())
    asked = sum(controller.decide(NOON, high, SUNNY, levels, 60.0)[A.PH_DOSING].level for _ in range(40))
    assert asked == 40, "si el pH sigue alto y nada se dosifica, hay que seguir pidiéndolo"

    # Y cuando la bomba sí se mueve, el pulso se agota y viene el descanso.
    moving = Controller(setpoints, ControlSettings())
    levels_on = dict(IDLE)
    pulses = []
    for _ in range(12):
        level = moving.decide(NOON, high, SUNNY, levels_on, 60.0)[A.PH_DOSING].level
        pulses.append(level)
        levels_on[A.PH_DOSING] = level
    assert sum(pulses) < 12, "con la bomba funcionando el pulso tiene que acabarse"


def test_lamps_are_discounted_only_when_they_were_really_on(setpoints: Setpoints) -> None:
    """Para saber cuánta luz natural hay se resta la de las lámparas, si estaban encendidas.

    Con lo que el controlador decidió en vez de con lo aplicado, un corte del supervisor le hacía
    restar una luz que no estaba ahí: creía el día más oscuro de lo que era y mantenía la orden de
    encender. El patrón es el mismo que en el pulso de ácido.

    La lectura de 480 µmol/m²/s está elegida a propósito en la frontera: entera pasa del umbral de
    350 y no hacen falta lámparas; descontando los 150 que aportan, queda en 330 y sí hacen falta.
    Así la decisión depende solo de si se descuenta o no, que es lo que se quiere comprobar.
    """
    bright = _values(PAR=480.0)

    dark = Controller(setpoints, ControlSettings())
    dark.resume_day(NOON.date())
    with_lamps = dark.decide(NOON, bright, SUNNY, dict(IDLE) | {A.LIGHTING: 1.0}, 60.0)
    assert with_lamps[A.LIGHTING].level == 1, "480 menos los 150 de las lámparas son 330: falta luz"

    unlit = Controller(setpoints, ControlSettings())
    unlit.resume_day(NOON.date())
    without = unlit.decide(NOON, bright, SUNNY, dict(IDLE), 60.0)
    assert without[A.LIGHTING].level == 0, "si estaban apagadas, los 480 son sol y no hay que encender"


def test_the_lamp_contribution_follows_the_equipment_sheet(setpoints: Setpoints) -> None:
    """El descuento sale de la potencia declarada, no de un número escrito a mano.

    Si alguien cambia las lámparas en la ficha del equipo, la estimación de luz natural tiene que
    moverse con ellas en vez de quedarse desfasada en silencio.
    """
    from biosphere.core.actuators import ACTUATORS

    assert ACTUATORS[A.LIGHTING].electric_w_m2 * Controller.LAMP_EFFICACY == pytest.approx(150.0)
