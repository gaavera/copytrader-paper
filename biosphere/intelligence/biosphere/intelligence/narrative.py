"""Qué puede decir un texto sobre la instalación, y cómo se comprueba que no se lo inventa.

La especificación es tajante: la IA generativa puede ayudar a explicar los resultados, pero no debe
inventar mediciones ni tomar decisiones de control. Confiar en que no lo haga no es una medida de
seguridad: es una esperanza. Este módulo la convierte en una comprobación.

La idea es separar **qué se dice** de **cómo se dice**:

- Un `Brief` es el conjunto **cerrado** de hechos que se pueden afirmar. Cada hecho lleva su valor,
  su unidad y su procedencia, y sale de una lectura o de un modelo, nunca de la redacción.
- `narrate()` redacta con plantillas a partir de ese conjunto. Es lo que se usa hoy: determinista,
  sin modelo de lenguaje, y por tanto sin nada que inventar.
- `audit()` lee un texto **ya redactado, venga de donde venga**, y señala cada cifra que no esté
  respaldada por un hecho del brief y cada frase que dé una orden. Es lo que permitiría enchufar un
  redactor generativo el día que lo haya: el texto no se publica si no pasa la auditoría.

El orden importa. El verificador se escribe **antes** que el redactor generativo, no después, porque
un verificador escrito para aprobar los textos que ya hay no verifica nada.

**Lo que esto no hace.** No comprueba que el texto sea cierto, sino que sus cifras salgan del brief y
que no mande hacer nada. Un texto puede estar lleno de cifras correctas y aun así decir una tontería:
contra eso están las reglas que arman el brief, no esta auditoría.
"""

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from biosphere.core.provenance import Provenance
from biosphere.core.variables import VARIABLES, Variable

#: Tolerancia relativa al comparar una cifra del texto con la del hecho. Cubre el redondeo de la
#: redacción («21,3 °C» a partir de 21,2947) sin dejar pasar un número distinto.
TOLERANCE = 0.005
#: Cifras que no hace falta respaldar: aparecen en cualquier prosa y no afirman nada de la
#: instalación. Se dejan pasar deliberadamente, y por eso la lista es corta y explícita.
FREE_NUMBERS = frozenset({0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 12.0, 24.0, 100.0})
#: Raíces de los verbos que mandan hacer algo con la instalación. No se buscan en cualquier sitio:
#: en español muchas de estas formas son también adjetivos, sustantivos o preposiciones —«ventilación
#: activa», «la regla se activa», «para evitar»—, y un verificador que se queja de textos correctos
#: acaba desactivado, que es la peor de las protecciones. Medido sobre el texto que la aplicación
#: genera hoy: buscar la palabra suelta marcaba como orden la frase «la regla se activa cuando...».
COMMANDING = (
    "abre", "abra", "cierra", "cierre", "enciende", "encienda", "apaga", "apague",
    "riega", "riegue", "sube", "suba", "baja", "baje", "activa", "active",
    "detén", "deten", "detenga", "arranca", "arranque", "ajusta", "ajuste", "pon", "ponga",
)  # fmt: skip
#: Construcciones de obligación. Un imperativo escondido tras «conviene que» manda igual.
OBLIGING = ("hay que", "conviene que", "debe ", "deberia", "procede a", "es necesario que")
#: Unidades que el sistema maneja, además de las del catálogo de variables. Una cifra seguida de una
#: unidad de esta lista tiene que coincidir con un hecho **en valor y en unidad**: cambiar «L/m²/día»
#: por «mm/h» deja el número intacto y dice otra cosa.
UNITS = frozenset(
    {spec.unit for spec in VARIABLES.values()}
    | {
        "°C",
        "%",
        "ppm",
        "mS/cm",
        "pH",
        "L",
        "L/m²/día",
        "mm/h",
        "mm/día",
        "g/m²",
        "kg/m²",
        "W/m²",
        "MJ/m²",
        "kWh",
        "kW",
        "mg/L",
        "µmol/m²/s",
        "lux",
        "h",
        "min",
        "s",
        "días",
        "día",
    }
)
#: Una cifra es un número que **empieza** donde no hay letra, dígito ni guion delante. Sin esa
#: condición, el código de un sensor —«TA-01»— se lee como el número −1 y la auditoría se queja de
#: su propia redacción. Un identificador no es una afirmación sobre la instalación.
_NUMBER = re.compile(r"(?<![\w\-.,])(-?\d+(?:[.,]\d+)?)\s*([^\s,.;:)]+)?")
_WORD = re.compile(r"[a-záéíóúüñ]+")
_SENTENCE = re.compile(r"[.!?\n;]+")


class NarrativeError(Exception):
    """El brief o el texto no cumplen lo que este módulo exige."""


@dataclass(frozen=True, slots=True)
class Fact:
    """Una afirmación con respaldo: su valor, de dónde sale y con qué procedencia.

    `source` dice de dónde viene el número en términos que el lector entienda («sensor TA-01»,
    «modelo de invernadero»), porque una cifra sin origen no se puede comprobar ni discutir.
    """

    text: str
    value: float
    unit: str
    provenance: Provenance
    source: str
    variable: Variable | None = None

    def __post_init__(self) -> None:
        if not self.text.strip():
            raise NarrativeError("Un hecho sin enunciado no sirve de respaldo")
        if not self.source.strip():
            raise NarrativeError(f"«{self.text}»: un hecho sin origen no se puede comprobar")

    @property
    def shown(self) -> str:
        """El valor como se escribe en español: coma decimal y espacio antes de la unidad."""
        digits = 0 if abs(self.value) >= 100 else (1 if abs(self.value) >= 10 else 2)
        number = f"{self.value:.{digits}f}".replace(".", ",")
        return f"{number} {self.unit}".strip()


@dataclass(frozen=True, slots=True)
class Unsupported:
    """Algo que el texto afirma y el brief no respalda."""

    kind: str  # "cifra" o "orden"
    found: str
    reason: str


@dataclass(frozen=True, slots=True)
class Brief:
    """El conjunto cerrado de lo que se puede afirmar, y el aviso que lo acompaña."""

    title: str
    facts: Sequence[Fact]
    #: Procedencias presentes en los hechos. Se calcula, no se declara: así no se puede mentir.
    note: str = field(default="", compare=False)

    def __post_init__(self) -> None:
        if not self.facts:
            raise NarrativeError("Un brief sin hechos no autoriza a decir nada")

    @property
    def provenances(self) -> frozenset[Provenance]:
        return frozenset(fact.provenance for fact in self.facts)

    @property
    def warning(self) -> str:
        """Aviso obligatorio al pie, según lo que haya dentro. Lo decide el contenido."""
        kinds = self.provenances
        parts = []
        if Provenance.SIMULATED in kinds:
            parts.append("Hay valores de sensores **simulados**: no son medidas de una instalación.")
        if Provenance.PREDICTED in kinds:
            parts.append("Hay valores **previstos** por un modelo: no son lecturas.")
        if Provenance.ESTIMATED in kinds:
            parts.append("Hay valores **estimados** por un modelo a partir de otras lecturas.")
        return " ".join(parts)


def _plain(word: str) -> str:
    """Minúsculas y sin tildes, para comparar «detén» con «deten»."""
    stripped = unicodedata.normalize("NFD", word.lower())
    return "".join(letter for letter in stripped if unicodedata.category(letter) != "Mn")


def numbers_in(text: str) -> list[tuple[float, str | None]]:
    """Las cifras del texto con la unidad que las sigue, si la hay. Coma decimal española."""
    found: list[tuple[float, str | None]] = []
    for match in _NUMBER.finditer(text):
        try:
            value = float(match.group(1).replace(",", "."))
        except ValueError:  # pragma: no cover - la expresión regular ya lo impide
            continue
        trailing = match.group(2)
        unit = trailing if trailing in UNITS else None
        found.append((value, unit))
    return found


def _backed(value: float, unit: str | None, facts: Iterable[Fact]) -> bool:
    """Un valor está respaldado si algún hecho lo tiene; con unidad, el hecho ha de traer la misma.

    Comparar solo el número deja pasar el cambio de unidad, que no toca ni un dígito y dice otra
    cosa: 0,42 L/m²/día es una transpiración razonable y 0,42 mm/h es diez veces esa.
    """
    if unit is None and value in FREE_NUMBERS:
        return True
    for fact in facts:
        margin = max(TOLERANCE * abs(fact.value), 0.05)
        if abs(value - fact.value) <= margin and (unit is None or unit == fact.unit):
            return True
    return False


def audit(text: str, brief: Brief) -> list[Unsupported]:
    """Señala lo que el texto afirma y el brief no respalda. Lista vacía: el texto se puede publicar.

    Dos controles, y ninguno depende de quién haya escrito el texto:

    1. **Cifras.** Cada número tiene que coincidir con el de algún hecho, y si lleva unidad conocida,
       con esa misma unidad. Una media inventada, un dígito distinto o un cambio de unidad —que no
       toca ni una cifra y dice otra cosa— se caen aquí. Quedan fuera las cifras libres de la lista.
    2. **Órdenes.** Una explicación describe; no manda. Un imperativo convierte el texto en una
       instrucción de control, y eso exige autorización y pasa por el supervisor de seguridad, no por
       un párrafo. Se miran la primera palabra de cada oración y las construcciones de obligación,
       no cualquier aparición de la raíz: ver `orders_in`.
    """
    problems = []
    for value, unit in numbers_in(text):
        if _backed(value, unit, brief.facts):
            continue
        shown = f"{value:g}".replace(".", ",") + (f" {unit}" if unit else "")
        same_number = any(
            abs(value - fact.value) <= max(TOLERANCE * abs(fact.value), 0.05) for fact in brief.facts
        )
        reason = (
            f"El brief trae ese valor en otra unidad, no en {unit}"
            if unit and same_number
            else "No coincide con ningún hecho del brief"
        )
        problems.append(Unsupported(kind="cifra", found=shown, reason=reason))
    problems += [
        Unsupported(kind="orden", found=order, reason="Una explicación describe; ordenar exige autorización")
        for order in orders_in(text)
    ]
    return problems


def orders_in(text: str) -> list[str]:
    """Las frases del texto que mandan hacer algo, por su forma y no por una palabra suelta.

    Una orden en español aparece de dos maneras: el imperativo abre la oración («Abre la ventana»),
    o va escondido tras una construcción de obligación («conviene que active la ventilación»). Buscar
    la raíz en cualquier posición marcaría «la regla se activa» y «ventilación activa», que no mandan
    nada, y un verificador con falsos positivos acaba apagado.
    """
    found = []
    for sentence in _SENTENCE.split(text.lower()):
        words = _WORD.findall(sentence)
        if not words:
            continue
        obliged = any(phrase in _plain(sentence) for phrase in OBLIGING)
        for word in words if obliged else words[:1]:
            plain = _plain(word)
            if any(plain == root or plain.startswith(root) for root in COMMANDING):
                found.append(word)
                break
    return found


def narrate(brief: Brief) -> str:
    """Redacción determinista a partir del brief. Sin modelo de lenguaje: no hay nada que inventar."""
    lines = [f"## {brief.title}", ""]
    for fact in brief.facts:
        label = VARIABLES[fact.variable].label if fact.variable else None
        subject = f"{label}: " if label else ""
        lines.append(f"- {subject}{fact.text} ({fact.shown}, {fact.provenance.value}, {fact.source})")
    warning = brief.warning
    if warning:
        lines += ["", f"> {warning}"]
    return "\n".join(lines)


def publish(text: str, brief: Brief) -> str:
    """Devuelve el texto solo si pasa la auditoría. Si no, se niega y dice por qué.

    Es la puerta por la que tendría que pasar un redactor generativo. Que hoy no haya ninguno no la
    hace inútil: la redacción con plantillas también pasa por ella, y así la puerta se ejercita en
    cada ejecución en vez de quedarse como código muerto a la espera del día en que haga falta.
    """
    problems = audit(text, brief)
    if problems:
        detail = "; ".join(f"{problem.kind} «{problem.found}»: {problem.reason}" for problem in problems)
        raise NarrativeError(f"El texto afirma cosas que el brief no respalda: {detail}")
    return text
