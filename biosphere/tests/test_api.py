"""API: sesión, permisos, órdenes y coherencia de lo que se publica."""

from datetime import UTC, datetime, timedelta

import pytest
from biosphere.backend.app import create_app
from biosphere.backend.config import Settings
from biosphere.backend.engine import GreenhouseRunner
from biosphere.core.actuators import ActuatorType
from biosphere.core.provenance import Provenance
from biosphere.database.passwords import hash_password
from biosphere.database.schema import Actuator, Greenhouse, User
from biosphere.database.seed import seed
from conftest import ROOT
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session

pytestmark = pytest.mark.db
NOW = datetime.now(UTC)
PASSWORD = "contrasena-de-prueba"


@pytest.fixture(scope="module")
def prepared(engine: Engine) -> int:
    with Session(engine) as session, session.begin():
        seed(session, ROOT / "datasets/crops")
        session.execute(delete(User))
        for role in ("viewer", "operator", "admin"):
            session.add(User(username=role, password_hash=hash_password(PASSWORD), role=role))
        greenhouse_id = session.scalar(select(func.min(Greenhouse.id)))
    with Session(engine, expire_on_commit=False) as session, session.begin():
        runner = GreenhouseRunner(session, session.get_one(Greenhouse, greenhouse_id), NOW, history_days=1)
        runner.advance(session, NOW)
    assert greenhouse_id is not None
    return int(greenhouse_id)


@pytest.fixture(scope="module")
def client(engine: Engine, prepared: int):  # type: ignore[no-untyped-def]
    settings = Settings(
        database_url=engine.url.render_as_string(hide_password=False),  # type: ignore[arg-type]
        secret_key="clave-de-prueba-de-al-menos-32-caracteres",
    )
    with TestClient(create_app(settings)) as client:
        yield client


def _login(client: TestClient, role: str) -> None:
    client.cookies.clear()
    assert client.post("/api/v1/auth/login", json={"username": role, "password": PASSWORD}).status_code == 200


def test_catalog_matches_the_sensors_installed(client: TestClient, prepared: int) -> None:
    _login(client, "viewer")
    variables = client.get("/api/v1/catalog/variables").json()
    actuators = client.get("/api/v1/catalog/actuators").json()
    snapshot = client.get(f"/api/v1/greenhouses/{prepared}/snapshot").json()
    assert {v["id"] for v in variables} == {s["variable"] for s in snapshot["sensors"]}
    assert {a["id"] for a in actuators} == {a["type"] for a in snapshot["actuators"]}


def test_api_requires_a_session(client: TestClient, prepared: int) -> None:
    client.cookies.clear()
    assert client.get("/health").status_code == 200  # sondas abiertas
    assert client.get("/ready").status_code == 200
    for path in ("/api/v1/greenhouses", f"/api/v1/greenhouses/{prepared}/snapshot", "/api/v1/crops"):
        assert client.get(path).status_code == 401, path
    assert client.post("/api/v1/commands", json={"actuator_id": "x", "level": 1}).status_code == 401


def test_login_rejects_a_wrong_password(client: TestClient) -> None:
    client.cookies.clear()
    response = client.post("/api/v1/auth/login", json={"username": "viewer", "password": "incorrecta"})
    assert response.status_code == 401
    assert "contraseña" in response.json()["detail"]
    assert not client.cookies


def test_session_cookie_is_not_readable_by_scripts(client: TestClient) -> None:
    client.cookies.clear()
    response = client.post("/api/v1/auth/login", json={"username": "viewer", "password": PASSWORD})
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert client.get("/api/v1/auth/me").json() == {"username": "viewer", "role": "viewer"}


def test_viewer_cannot_command_or_manage_users(client: TestClient, engine: Engine, prepared: int) -> None:
    _login(client, "viewer")
    with Session(engine) as session:
        actuator = session.scalar(select(Actuator.id).where(Actuator.greenhouse_id == prepared))
    forbidden = [
        client.post("/api/v1/commands", json={"actuator_id": actuator, "level": 1.0}),
        client.put(f"/api/v1/greenhouses/{prepared}/control/mode", json={"mode": "manual"}),
        client.get("/api/v1/users"),
        client.patch(f"/api/v1/sensors/{actuator}", json={"enabled": False}),
    ]
    assert [r.status_code for r in forbidden] == [403, 403, 403, 403]


def test_snapshot_describes_the_greenhouse(client: TestClient, prepared: int) -> None:
    _login(client, "viewer")
    body = client.get(f"/api/v1/greenhouses/{prepared}/snapshot").json()
    assert len(body["sensors"]) == 10
    assert len(body["actuators"]) == 8
    assert body["cycle"]["day"] >= 0
    assert body["model_version"]
    measured = [s for s in body["sensors"] if s["value"] is not None]
    assert measured and all(s["source"] == "simulated" for s in measured)
    assert body["estimates"]["biomass"] > 0
    assert body["weather"]["provider"] == "sintético"


def test_series_and_estimates_are_separated(client: TestClient, prepared: int) -> None:
    _login(client, "viewer")
    measurements = client.get(
        f"/api/v1/greenhouses/{prepared}/series", params={"variable": "air_temperature", "hours": 24}
    ).json()
    estimates = client.get(
        f"/api/v1/greenhouses/{prepared}/estimates", params={"quantity": "biomass", "hours": 24}
    ).json()
    assert measurements["source"] == "simulated" and measurements["points"]
    assert estimates["source"] == "estimated" and estimates["points"]
    assert (
        client.get(f"/api/v1/greenhouses/{prepared}/estimates", params={"quantity": "magia"}).status_code
        == 404
    )


def test_manual_command_is_refused_in_automatic_mode(
    client: TestClient, engine: Engine, prepared: int
) -> None:
    _login(client, "operator")
    client.put(f"/api/v1/greenhouses/{prepared}/control/mode", json={"mode": "automatic"})
    with Session(engine) as session:
        actuator = session.scalar(select(Actuator.id).where(Actuator.greenhouse_id == prepared))
    response = client.post("/api/v1/commands", json={"actuator_id": actuator, "level": 1.0})
    assert response.status_code == 409
    assert "automático" in response.json()["detail"]


def test_manual_command_is_queued_for_the_engine(client: TestClient, engine: Engine, prepared: int) -> None:
    _login(client, "operator")
    client.put(f"/api/v1/greenhouses/{prepared}/control/mode", json={"mode": "manual"})
    with Session(engine) as session:
        actuator = session.scalar(
            select(Actuator.id).where(
                Actuator.greenhouse_id == prepared, Actuator.type == ActuatorType.FAN.value
            )
        )
    created = client.post("/api/v1/commands", json={"actuator_id": actuator, "level": 0.5})
    assert created.status_code == 202
    body = created.json()
    # La API no actúa: deja la orden pendiente y es el motor quien la ejecuta
    assert body["status"] == "pending" and body["applied_level"] is None
    assert body["username"] == "operator"
    assert client.get(f"/api/v1/commands/{body['id']}").json()["status"] == "pending"
    client.put(f"/api/v1/greenhouses/{prepared}/control/mode", json={"mode": "automatic"})


def test_control_settings_are_validated(client: TestClient, prepared: int) -> None:
    _login(client, "operator")
    settings = client.get(f"/api/v1/greenhouses/{prepared}/control").json()["settings"]
    assert client.put(f"/api/v1/greenhouses/{prepared}/control/settings", json=settings).status_code == 200
    bad = client.put(
        f"/api/v1/greenhouses/{prepared}/control/settings", json=settings | {"heating_offset": 50}
    )
    assert bad.status_code == 422


def test_unknown_greenhouse_is_not_found(client: TestClient) -> None:
    _login(client, "viewer")
    assert client.get("/api/v1/greenhouses/999/snapshot").status_code == 404


def test_recommendations_carry_their_evidence(client: TestClient, prepared: int) -> None:
    _login(client, "viewer")
    for item in client.get(f"/api/v1/greenhouses/{prepared}/recommendations").json():
        assert item["evidence"] and item["action"] and item["impact"]
        assert item["priority"] in {"high", "medium", "low"}
        assert item["confidence_reason"]


def test_the_explanation_only_says_what_it_can_back(client: TestClient, prepared: int) -> None:
    """El texto del estado pasa por la auditoría antes de salir, así que no puede traer inventos."""
    from biosphere.intelligence.narrative import Brief, Fact, audit

    _login(client, "viewer")
    body = client.get(f"/api/v1/greenhouses/{prepared}/explanation").json()
    if not body["available"]:
        pytest.skip("con el motor parado no hay hechos, y entonces no se dice nada")
    assert body["text"] and body["facts"]
    for fact in body["facts"]:
        assert fact["source"], "un hecho sin origen no se puede comprobar"
        assert fact["provenance"] in {"measured", "simulated", "estimated", "predicted"}
    # Y la comprobación de verdad: el texto servido no afirma nada fuera de los hechos servidos
    brief = Brief(
        title="servido",
        facts=[
            Fact(f["text"], f["value"], f["unit"], Provenance(f["provenance"]), f["source"])
            for f in body["facts"]
        ],
    )
    assert audit(body["text"], brief) == []


def test_simulated_sensors_make_the_explanation_say_so(client: TestClient, prepared: int) -> None:
    """La regla de la especificación: una predicción o una simulación nunca pasa por medición."""
    _login(client, "viewer")
    body = client.get(f"/api/v1/greenhouses/{prepared}/explanation").json()
    if not body["available"]:
        pytest.skip("con el motor parado no hay hechos")
    kinds = {fact["provenance"] for fact in body["facts"]}
    if "simulated" in kinds:
        assert "simulados" in body["warning"]
    if "estimated" in kinds:
        assert "estimados" in body["warning"]


def test_models_declare_what_is_pending(client: TestClient) -> None:
    _login(client, "viewer")
    cards = client.get("/api/v1/models").json()
    assert {c["status"] for c in cards} == {"active", "pending"}
    for card in cards:
        assert (card["version"] is None) == (card["status"] == "pending")
        assert card["validation"] and card["limitations"]


def test_projection_is_labelled_as_a_prediction(client: TestClient, prepared: int) -> None:
    _login(client, "viewer")
    body = client.get(f"/api/v1/greenhouses/{prepared}/projection").json()
    assert body["source"] == "predicted"
    assert body["limitations"]
    assert body["biomass"][0]["low"] <= body["biomass"][0]["median"] <= body["biomass"][0]["high"]
    assert datetime.fromisoformat(body["harvest_on"]) > datetime.fromisoformat(body["issued_at"])
    # La cosecha del invernadero de prueba queda a más de dos semanas, y a ese plazo extrapolar el
    # crecimiento de una semana no significa nada: no hay cifra, hay motivo. Antes sí salía cifra.
    if body["fresh_yield"] is None:
        assert "error medido" in body["fresh_yield_note"]
    else:
        assert body["fresh_yield"]["median"] > 0
        assert body["fresh_yield_note"] == ""


def test_twin_compares_two_scenarios(client: TestClient) -> None:
    _login(client, "viewer")
    scenarios = [
        {"strategy": "conventional", "outdoor_temperature": 28},
        {"strategy": "automatic", "outdoor_temperature": 28},
    ]
    body = client.post("/api/v1/twin", json={"crop": "lettuce", "days": 1, "scenarios": scenarios}).json()
    assert len(body) == 2
    assert all(run["points"] for run in body)
    conventional, automatic = body
    # No se da por supuesto que el control automático gane: eso depende del clima y se compara
    # en el gemelo. Aquí solo se comprueba que ambos escenarios son simulaciones completas.
    assert automatic["totals"] != conventional["totals"]
    assert automatic["totals"]["growth_g"] > 0
    assert all(run["cost"] > 0 and run["min_temperature"] <= run["max_temperature"] for run in body)
    assert (
        client.post("/api/v1/twin", json={"crop": "lettuce", "days": 3, "scenarios": scenarios}).status_code
        == 422
    )  # solo 1, 7 o 30 días


def test_optimisation_explains_its_ranking(client: TestClient, prepared: int) -> None:
    _login(client, "operator")
    strategies = client.post(f"/api/v1/greenhouses/{prepared}/optimise", json={}).json()
    assert len(strategies) >= 6
    assert strategies == sorted(strategies, key=lambda s: s["objective"])
    for strategy in strategies:
        assert strategy["explanation"] and strategy["name"]
        assert strategy["objective"] == pytest.approx(
            strategy["cost"] + strategy["stress_penalty"] + strategy["growth_penalty"]
        )


def test_cycle_can_be_closed_with_a_measured_yield(client: TestClient, engine: Engine) -> None:
    _login(client, "operator")
    with Session(engine) as session:
        greenhouse = session.scalar(select(func.max(Greenhouse.id)))
    closed = client.post(f"/api/v1/greenhouses/{greenhouse}/cycles/close", json={"measured_yield_kg_m2": 4.2})
    assert closed.status_code == 200
    assert closed.json()["measured_yield_kg_m2"] == 4.2
    assert client.post(f"/api/v1/greenhouses/{greenhouse}/cycles/close", json={}).status_code == 409
    started = client.post(
        f"/api/v1/greenhouses/{greenhouse}/cycles", json={"crop": "lettuce", "plants_per_m2": 16}
    )
    assert started.status_code == 201 and started.json()["day"] == 0


def test_admin_manages_users_and_devices(client: TestClient, engine: Engine, prepared: int) -> None:
    _login(client, "admin")
    with Session(engine) as session:
        sensor = session.scalar(select(Actuator.id).where(Actuator.greenhouse_id == prepared))
    assert client.patch(f"/api/v1/actuators/{sensor}", json={"enabled": False}).status_code == 204
    assert client.patch(f"/api/v1/actuators/{sensor}", json={"enabled": True}).status_code == 204
    created = client.post(
        "/api/v1/users", json={"username": "nuevo", "password": "una-clave-larga", "role": "viewer"}
    )
    assert created.status_code == 201
    assert (
        client.post(
            "/api/v1/users", json={"username": "nuevo", "password": "una-clave-larga", "role": "viewer"}
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/v1/users", json={"username": "corto", "password": "corta", "role": "viewer"}
        ).status_code
        == 422
    )
    assert client.delete("/api/v1/users/admin").status_code == 409  # no se puede borrar a sí mismo
    assert client.delete("/api/v1/users/nuevo").status_code == 204


def test_csv_export_declares_provenance(client: TestClient, prepared: int) -> None:
    _login(client, "viewer")
    response = client.get(f"/api/v1/greenhouses/{prepared}/export.csv", params={"days": 1})
    lines = response.text.splitlines()
    assert response.headers["content-type"].startswith("text/csv")
    assert lines[0].split(",")[-1] == "procedencia"
    assert len(lines) > 100
    assert all(line.endswith("simulated") for line in lines[1:10])


def test_logout_closes_the_session(client: TestClient) -> None:
    _login(client, "viewer")
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401


def test_a_sensor_without_calibrations_is_declared_overdue(client: TestClient, prepared: int) -> None:
    """Nunca calibrado no es «al día»: es vencido, y la aplicación lo dice."""
    _login(client, "viewer")
    rows = client.get(f"/api/v1/greenhouses/{prepared}/calibration").json()
    assert rows, "todos los sensores instalados aparecen, incluidos los que no se han calibrado nunca"
    for row in rows:
        assert row["applies"] is False  # el invernadero es simulado: no hay instrumento que calibrar
        assert row["overdue"] is True
        assert row["calibrations"] == 0
        assert row["last"] is None and row["offset"] is None and row["drift_per_day"] is None


def test_a_calibration_needs_an_operator_and_leaves_rastro(client: TestClient, prepared: int) -> None:
    sensor = client.get(f"/api/v1/greenhouses/{prepared}/snapshot").json()["sensors"][0]["id"]
    body = {
        "ts": (NOW - timedelta(days=10)).isoformat(),
        "reference": 20.0,
        "measured": 20.4,
        "standard": "patrón de prueba",
        "interval_days": 90,
    }
    _login(client, "viewer")
    assert client.post(f"/api/v1/sensors/{sensor}/calibrations", json=body).status_code == 403
    _login(client, "operator")
    created = client.post(f"/api/v1/sensors/{sensor}/calibrations", json=body)
    assert created.status_code == 201
    assert created.json()["operator"] == "operator"  # quién la hizo queda escrito
    assert created.json()["standard"] == "patrón de prueba"
    activity = client.get(f"/api/v1/greenhouses/{prepared}/activity").json()
    assert any("Calibración de" in a["title"] and sensor in a["title"] for a in activity)


def test_the_calibration_status_reports_the_zero_and_not_a_gain(client: TestClient, prepared: int) -> None:
    """Con un solo patrón se publica la corrección del cero y la ganancia se deja en nulo."""
    _login(client, "operator")
    sensor = client.get(f"/api/v1/greenhouses/{prepared}/snapshot").json()["sensors"][0]["id"]
    rows = client.get(f"/api/v1/greenhouses/{prepared}/calibration").json()
    row = next(r for r in rows if r["sensor_id"] == sensor)
    assert row["calibrations"] == 1
    assert row["offset"] == pytest.approx(0.4)
    assert row["gain"] is None  # un punto no da ganancia, y aquí no se inventa
    assert row["overdue"] is False
    assert row["due_in_days"] == pytest.approx(80, abs=0.1)
    assert row["drift_per_day"] is None  # hace falta una segunda calibración


def test_two_calibrations_give_a_drift_and_an_expected_error(client: TestClient, prepared: int) -> None:
    _login(client, "operator")
    sensor = client.get(f"/api/v1/greenhouses/{prepared}/snapshot").json()["sensors"][1]["id"]
    for days, measured in ((70, 20.0), (10, 20.6)):
        answer = client.post(
            f"/api/v1/sensors/{sensor}/calibrations",
            json={
                "ts": (NOW - timedelta(days=days)).isoformat(),
                "reference": 20.0,
                "measured": measured,
                "standard": "patrón de prueba",
            },
        )
        assert answer.status_code == 201
    row = next(
        r
        for r in client.get(f"/api/v1/greenhouses/{prepared}/calibration").json()
        if r["sensor_id"] == sensor
    )
    assert row["calibrations"] == 2
    assert row["drift_per_day"] == pytest.approx(0.6 / 60, abs=1e-4)
    assert row["expected_error"] == pytest.approx(0.1, abs=0.01)  # 10 días a 0,01/día
    assert len(client.get(f"/api/v1/sensors/{sensor}/calibrations").json()) == 2


def test_an_impossible_calibration_is_refused(client: TestClient, prepared: int) -> None:
    _login(client, "operator")
    sensor = client.get(f"/api/v1/greenhouses/{prepared}/snapshot").json()["sensors"][0]["id"]
    future = {
        "ts": (NOW + timedelta(days=1)).isoformat(),
        "reference": 20.0,
        "measured": 20.0,
        "standard": "patrón",
    }
    assert client.post(f"/api/v1/sensors/{sensor}/calibrations", json=future).status_code == 422
    sin_patron = {**future, "ts": NOW.isoformat(), "standard": ""}
    assert client.post(f"/api/v1/sensors/{sensor}/calibrations", json=sin_patron).status_code == 422
    assert (
        client.post(
            "/api/v1/sensors/NO-EXISTE/calibrations", json={**future, "ts": NOW.isoformat()}
        ).status_code
        == 404
    )
    assert client.get("/api/v1/sensors/NO-EXISTE/calibrations").status_code == 404
