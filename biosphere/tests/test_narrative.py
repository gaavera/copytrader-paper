"""Lo que impide que un texto sobre la instalación se invente una medición o dé una orden."""

import pytest
from biosphere.core.provenance import Provenance as P
from biosphere.core.variables import Variable as V
from biosphere.intelligence.narrative import (
    Brief,
    Fact,
    NarrativeError,
    audit,
    narrate,
    numbers_in,
    publish,
)


@pytest.fixture
def brief() -> Brief:
    return Brief(
        title="Estado del invernadero",
        facts=[
            Fact("Temperatura del aire", 24.7, "°C", P.MEASURED, "sensor TA-01", V.AIR_TEMPERATURE),
            Fact("Humedad relativa", 86.0, "%", P.MEASURED, "sensor HR-01", V.RELATIVE_HUMIDITY),
            Fact("El dosel transpira", 0.42, "L/m²/día", P.ESTIMATED, "modelo de invernadero"),
        ],
    )


#: Lo que un redactor haría mal, y que la auditoría tiene que cazar. Cada caso es una forma distinta
#: de inventar, no una variación de la misma: por eso están todas y no solo la primera.
INVENTED = {
    "un dígito distinto": "La temperatura es de 25,1 °C.",
    "una media que nadie ha calculado": "La media de la semana fue de 19,8 °C.",
    "un porcentaje de la nada": "La producción caerá un 17 % si sigue así.",
    "la unidad cambiada, con el número intacto": "La transpiración es de 0,42 mm/h.",
    "el valor correcto en la unidad de otra variable": "La temperatura es de 24,7 ppm.",
    "una orden directa": "Abre la ventana cenital una hora.",
    "una orden en subjuntivo cortés": "Conviene que active la ventilación.",
    "una orden con tilde": "Detén el riego ahora mismo.",
}

#: Y lo que tiene que dejar pasar, porque es lo que un texto correcto dice.
LEGITIMATE = {
    "las cifras del brief": "Con 24,7 °C y 86 % de humedad, el modelo estima 0,42 L/m²/día.",
    "redondeo de la redacción": "La temperatura ronda los 24,7 °C.",
    "una cifra libre": "Hay 2 sensores implicados en esta lectura.",
    "una consecuencia sin mandar nada": "La ventilación reduciría la humedad relativa.",
    "sin cifras": "El invernadero está más húmedo de lo que corresponde a esta hora.",
}


@pytest.mark.parametrize("text", INVENTED.values(), ids=list(INVENTED))
def test_an_invented_claim_is_caught(text: str, brief: Brief) -> None:
    assert audit(text, brief), f"se ha colado: {text}"


@pytest.mark.parametrize("text", LEGITIMATE.values(), ids=list(LEGITIMATE))
def test_a_legitimate_sentence_goes_through(text: str, brief: Brief) -> None:
    assert audit(text, brief) == [], f"falso positivo: {text}"


def test_the_reason_says_when_only_the_unit_is_wrong(brief: Brief) -> None:
    """Distinguirlo importa: un número inventado es otra cosa que una unidad mal puesta."""
    (problem,) = audit("La transpiración es de 0,42 mm/h.", brief)
    assert "otra unidad" in problem.reason


def test_the_own_narration_passes_its_own_audit(brief: Brief) -> None:
    """La puerta se ejercita en cada ejecución, no solo el día que haya un redactor generativo."""
    assert publish(narrate(brief), brief) == narrate(brief)


def test_publishing_an_unsupported_text_is_refused(brief: Brief) -> None:
    with pytest.raises(NarrativeError, match="no respalda"):
        publish("La temperatura media del mes fue de 31,4 °C.", brief)


def test_a_brief_without_facts_authorises_nothing() -> None:
    with pytest.raises(NarrativeError, match="no autoriza"):
        Brief(title="Vacío", facts=[])


def test_a_fact_without_a_source_cannot_back_anything() -> None:
    with pytest.raises(NarrativeError, match="sin origen"):
        Fact("Temperatura", 20.0, "°C", P.MEASURED, "  ")


def test_the_warning_is_decided_by_the_facts_not_declared() -> None:
    """Si el aviso se pudiera escribir a mano, se podría omitir. Sale de lo que hay dentro."""
    simulated = Brief(
        title="Virtual",
        facts=[Fact("Temperatura", 21.0, "°C", P.SIMULATED, "sensor virtual", V.AIR_TEMPERATURE)],
    )
    assert "simulados" in simulated.warning
    measured = Brief(
        title="Real",
        facts=[Fact("Temperatura", 21.0, "°C", P.MEASURED, "sensor TA-01", V.AIR_TEMPERATURE)],
    )
    assert measured.warning == ""


def test_predicted_and_estimated_are_not_the_same_warning() -> None:
    predicted = Brief(
        title="Mañana",
        facts=[Fact("Temperatura prevista", 19.0, "°C", P.PREDICTED, "modelo", V.AIR_TEMPERATURE)],
    )
    assert "previstos" in predicted.warning
    assert "estimados" not in predicted.warning


def test_numbers_keep_the_unit_that_follows_them() -> None:
    assert numbers_in("24,7 °C y 86 %") == [(24.7, "°C"), (86.0, "%")]
    assert numbers_in("el sensor 3 falla") == [(3.0, None)]


def test_a_number_within_rounding_is_accepted(brief: Brief) -> None:
    """La redacción redondea; la auditoría no puede castigar su propio redondeo."""
    assert audit("La humedad es del 86,0 %.", brief) == []
    assert audit("La humedad es del 88,0 %.", brief)  # dos puntos ya es otro número


def test_small_values_keep_two_digits() -> None:
    """Con un decimal, 0,42 L/m²/día se escribiría 0,4 y el texto no cuadraría con el hecho."""
    fact = Fact("Transpiración", 0.42, "L/m²/día", P.ESTIMATED, "modelo")
    assert fact.shown == "0,42 L/m²/día"


def test_a_sensor_code_is_not_a_number(brief: Brief) -> None:
    """«TA-01» no afirma nada sobre el invernadero, y leerlo como −1 haría fallar la redacción."""
    assert numbers_in("sensor TA-01") == []
    assert audit("Lo mide el sensor TA-01 junto al HR-01.", brief) == []
    # Un negativo de verdad sigue contando
    assert numbers_in("hace -3 °C fuera") == [(-3.0, "°C")]


#: Formas que parecen órdenes y no lo son. Vienen del texto que la aplicación genera hoy: si el
#: verificador se queja de ellas, alguien lo apagará, y entonces no protege de nada.
NOT_ORDERS = {
    "verbo como adjetivo": "La ventilación activa reduce la humedad relativa.",
    "verbo reflexivo en pasiva": "La regla se activa cuando el sustrato baja del umbral.",
    "preposición": "Se ventila para evitar la condensación en la cubierta.",
    "sustantivo homógrafo": "La humedad baja de la mañana es normal.",
    "tercera persona": "El sistema abre la ventana cuando el operador lo autoriza.",
}


@pytest.mark.parametrize("text", NOT_ORDERS.values(), ids=list(NOT_ORDERS))
def test_a_sentence_that_only_looks_like_an_order_goes_through(text: str, brief: Brief) -> None:
    assert audit(text, brief) == [], f"falso positivo: {text}"


def test_an_order_hidden_behind_politeness_is_still_an_order(brief: Brief) -> None:
    for text in ("Hay que abrir y luego activa el riego.", "Conviene que suba la consigna."):
        assert audit(text, brief), f"se ha colado: {text}"
