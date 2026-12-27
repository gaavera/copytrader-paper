"""Controlador automático. El método de cada lazo se justifica en ARCHITECTURE.md, apartado 7."""

import math
from collections.abc import Mapping
from datetime import date, datetime
from typing import NamedTuple

from biosphere.automation.settings import ControlSettings, Setpoints
from biosphere.core.actuators import ACTUATORS
from biosphere.core.actuators import ActuatorType as A
from biosphere.core.ports import CommandOrigin
from biosphere.core.psychrometrics import vapour_density
from biosphere.core.variables import Variable as V

Values = Mapping[V, float | None]  # None: sin lectura fiable


class Outside(NamedTuple):
    temperature: float
    humidity: float
    radiation: float
    wind: float


class Decision(NamedTuple):
    level: float
    origin: CommandOrigin
    reason: str


def _clip(x: float) -> float:
    return max(0.0, min(1.0, x))


def _num(x: float, digits: int = 1) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


class Controller:
    GAIN = 0.25  # por °C
    INTEGRAL_SECONDS = 1800.0
    STEP = 0.05  # resolución de los actuadores modulantes
    #: Cuánto vapor de más tiene que haber fuera, en kg/m³, para renunciar a ventilar. Es un margen
    #: a favor de abrir, y el sesgo es deliberado: dejar la humedad alta alimenta el hongo, mientras
    #: que meter unas décimas de gramo por metro cúbico no le hace nada al cultivo. Solo se cierra
    #: cuando fuera está **claramente** más húmedo, no cuando la diferencia cabe en el error de la
    #: sonda, que con ±3 % a 25 °C son 0,69 g/m³. El margen también evita que la ventana se abra y
    #: se cierre en cada paso cuando el vapor de dentro y el de fuera se cruzan.
    DRYING_MARGIN = 0.0005  # kg/m³
    #: Eficacia de las lámparas, en µmol de PAR por julio eléctrico. Valor típico de un LED
    #: hortícola. Con ella, su aportación se deduce de la potencia declarada en la ficha del equipo
    #: en vez de ir escrita a mano: antes había un 150 suelto que cuadraba con los 60 W/m² de esa
    #: ficha, y habría quedado desfasado en silencio en cuanto alguien cambiara las lámparas.
    LAMP_EFFICACY = 2.5  # µmol/J

    def __init__(self, setpoints: Setpoints, settings: ControlSettings) -> None:
        self.setpoints, self.settings = setpoints, settings
        self._integral = 0.0
        self._cooling = self._irrigating = self._lighting = self._drying = False
        self._venting_dry = True  # ante la duda se ventila; solo se renuncia con prueba en contra
        self._day: int | None = None
        self.light_integral = 0.0  # mol/m² acumulados hoy
        self._acid_seconds = 0.0
        self._acid_rest = 0.0

    def resume_day(self, day: date) -> None:
        """Continúa la integral de luz de `day` tras recrear el controlador."""
        self._day = day.toordinal()

    def _smooth(self, target: float, current: float) -> float:
        """Banda muerta: no se mueve el actuador por cambios menores que su resolución."""
        rounded = round(_clip(target) / self.STEP) * self.STEP
        if rounded in (0.0, 1.0) or abs(target - current) > 0.75 * self.STEP:
            return round(rounded, 2)
        return current

    def decide(
        self, now: datetime, values: Values, outside: Outside, levels: Mapping[A, float], dt: float
    ) -> dict[A, Decision]:
        """`now` en hora local del invernadero. Sin lectura fiable no se decide sobre ese lazo:
        el supervisor lleva el actuador a su posición segura."""
        par = values[V.PAR]
        if self._day != now.toordinal():
            self._day, self.light_integral = now.toordinal(), 0.0
        if par is not None:
            self.light_integral += par * dt / 1e6
        out: dict[A, Decision] = {}
        day = outside.radiation > 20
        t = values[V.AIR_TEMPERATURE]
        if t is not None:
            self._climate(out, t, values[V.RELATIVE_HUMIDITY], outside, levels, day, dt)
        self._irrigation(out, values, day)
        self._acid(out, values[V.PH], dt, levels[A.PH_DOSING] > 0)
        self._lights(out, now, par, levels[A.LIGHTING] > 0)
        return out

    def _climate(
        self,
        out: dict[A, Decision],
        t: float,
        humidity: float | None,
        outside: Outside,
        levels: Mapping[A, float],
        day: bool,
        dt: float,
    ) -> None:
        sp, on = self.setpoints, self.settings
        target = sp.heating_day if day else sp.heating_night
        error = target - t
        raw = self.GAIN * error + self._integral
        # Antisaturación por recorte del propio término integral. Antes se **congelaba** la
        # integración siempre que la salida estaba saturada y el error empujaba en esa misma
        # dirección, que es la regla de libro; con la integral recortada a [0, 1] eso dejaba un
        # efecto perverso: un día caluroso la dejaba clavada en 1,0 sin forma de descargarla, y al
        # volver la temperatura a la consigna el error valía cero pero la orden salía al 100 %.
        # Recortar la integral al mismo intervalo que el actuador ya impide que se desborde, y
        # además la deja bajar. Verificado en lazo cerrado sobre el modelo: sin sobrepaso.
        self._integral = _clip(self._integral + self.GAIN * error * dt / self.INTEGRAL_SECONDS)
        heat = self._smooth(raw, levels[A.HEATING]) if on.heating_enabled else 0.0
        out[A.HEATING] = Decision(
            heat, CommandOrigin.PID, f"PI: {_num(t)} °C frente a la consigna de {_num(target)} °C"
        )

        vent_at = sp.ventilation_day if day else sp.ventilation_night
        useful = t > outside.temperature + 0.3
        window = _clip((t - vent_at) / 4) if useful else 0.0
        reason = f"{_num(t)} °C; se ventila a partir de {_num(vent_at)} °C"
        # Histéresis: sin ella la ventana se abre y se cierra cada pocos minutos al rondar el límite
        if humidity is not None:
            self._drying = humidity > sp.humidity_max + 4 or (self._drying and humidity > sp.humidity_max)
        else:
            self._drying = False
        if self._drying and humidity is not None:
            # Ventilar solo deshumidifica si fuera hay **menos vapor en términos absolutos**. La
            # humedad relativa no sirve para decidirlo: con 25 °C y 88 % dentro hay 20,2 g/m³, y
            # fuera, a 30 °C y 80 %, hay 24,2. Abrir ahí mete cuatro gramos por metro cúbico en vez
            # de sacarlos. Antes se miraba solo la humedad de dentro y se abría igual.
            inside = vapour_density(t, humidity)
            outdoors = vapour_density(outside.temperature, outside.humidity)
            # Con histéresis, como todo lo demás: se renuncia cuando fuera tiene claramente más
            # vapor, y se vuelve a abrir en cuanto deja de tenerlo.
            self._venting_dry = (
                outdoors < inside + self.DRYING_MARGIN if self._venting_dry else outdoors < inside
            )
            if self._venting_dry:
                # Apertura mínima del 10 %: por debajo, el actuador no se movería y volvería a cerrarse
                drying = max(0.1, 0.25 * _clip((humidity - sp.humidity_max) / 10))
                if drying > window:
                    window, reason = drying, f"Deshumidificar: {_num(humidity, 0)} % de humedad"
            elif window == 0.0:
                reason = "Fuera hay tanto vapor como dentro: ventilar no seca"
        if not useful and t > vent_at:
            reason = "Fuera hace tanto calor como dentro: ventilar no enfría"
        fan = _clip((t - vent_at - 2.5) / 4) if useful else 0.0
        if not on.ventilation_enabled:
            window = fan = 0.0
        out[A.WINDOW] = Decision(self._smooth(window, levels[A.WINDOW]), CommandOrigin.RULE, reason)

        self._cooling = t > vent_at + 4 or (self._cooling and t > vent_at + 2)
        cool = self._cooling and on.cooling_enabled and (humidity is None or humidity < 85)
        # La nebulización necesita renovar aire para no saturarlo
        fan = max(fan, 0.3) if cool and on.ventilation_enabled else fan
        out[A.FAN] = Decision(self._smooth(fan, levels[A.FAN]), CommandOrigin.RULE, reason)
        level = self._smooth(_clip((t - vent_at) / 6), levels[A.COOLING]) if cool else 0.0
        out[A.COOLING] = Decision(
            level,
            CommandOrigin.RULE,
            f"{_num(t)} °C; histéresis entre {_num(vent_at + 2)} y {_num(vent_at + 4)} °C",
        )

    def _irrigation(self, out: dict[A, Decision], values: Values, day: bool) -> None:
        moisture, ec, sp = values[V.SUBSTRATE_MOISTURE], values[V.EC], self.setpoints
        if moisture is None:
            self._irrigating = False
            return
        salty = ec is not None and ec > sp.ec[1]
        # Con exceso de sales se riega de más para provocar drenaje y lavarlas
        stop = sp.moisture_stop + (4 if salty else 0.5)
        start = sp.moisture_start + (3 if salty else 0)
        needed = moisture < start and (day or moisture < start - 5)
        self._irrigating = needed or (self._irrigating and moisture < stop)
        irrigate = self._irrigating and self.settings.irrigation_enabled
        reason = (
            f"Sustrato al {_num(moisture)} %; se riega por debajo de {_num(start)} % y hasta {_num(stop)} %"
        )
        out[A.IRRIGATION] = Decision(float(irrigate), CommandOrigin.RULE, reason)
        if ec is not None:
            dose = irrigate and self.settings.dosing_enabled and ec < sp.ec[1]
            why = "por encima" if ec >= sp.ec[1] else "por debajo"
            out[A.NUTRIENT_DOSING] = Decision(
                float(dose),
                CommandOrigin.RULE,
                f"EC de {_num(ec, 2)} mS/cm, {why} del máximo de {_num(sp.ec[1])}",
            )

    def _acid(self, out: dict[A, Decision], ph: float | None, dt: float, dosing: bool) -> None:
        """Pulsos de hasta 5 min separados 30 min para que la solución se mezcle.

        El pulso se mide por lo que **se aplicó**, no por lo que se pidió: `dosing` dice si la bomba
        estuvo en marcha de verdad en el paso anterior. El supervisor puede cortar la orden —sin
        riego no se dosifica, y hay tope diario—, y contando lo pedido el controlador se iba a
        descansar media hora creyendo haber corregido un pH que seguía alto. Medido: con el sustrato
        empapado pedía cinco minutos de ácido, no se aplicaba ninguno y descansaba igual.
        """
        self._acid_rest = max(0.0, self._acid_rest - dt)
        if ph is None:
            self._acid_seconds = 0.0
            return
        high = self.setpoints.ph[1] - 0.1
        dose = ph > high and self._acid_rest <= 0 and self.settings.dosing_enabled
        self._acid_seconds = self._acid_seconds + dt if dose and dosing else 0.0
        if self._acid_seconds >= min(300.0, 60 + 600 * (ph - high)):
            self._acid_seconds, self._acid_rest = 0.0, 1800.0
        out[A.PH_DOSING] = Decision(
            float(dose), CommandOrigin.RULE, f"pH {_num(ph, 2)}; se corrige por encima de {_num(high, 2)}"
        )

    def _lights(self, out: dict[A, Decision], now: datetime, par: float | None, lit: bool) -> None:
        """`lit` dice si las lámparas estaban encendidas **de verdad** en el paso anterior.

        Hace falta para descontar su aportación de la lectura y quedarse con la luz natural. Con lo
        que el controlador decidió en vez de con lo aplicado, un corte del supervisor —el equipo
        desactivado, o los diez minutos mínimos entre arranques— le hacía restar una luz que no
        estaba ahí y creer que el día era más oscuro de lo que era.
        """
        if par is None:
            self._lighting = False
            return
        hour = now.hour + now.minute / 60
        # Fracción de la luz diaria que debería haberse recibido a esta hora (media senoide 6-20 h)
        due = self.setpoints.dli * (1 - math.cos(math.pi * _clip((hour - 6) / 14))) / 2
        behind = due - self.light_integral
        lamps = ACTUATORS[A.LIGHTING].electric_w_m2 * self.LAMP_EFFICACY
        natural = par - (lamps if lit else 0)
        window = 6 <= hour < 20 and self.settings.lighting_enabled
        self._lighting = window and natural < 350 and (behind > 1.0 or (self._lighting and behind > 0))
        out[A.LIGHTING] = Decision(
            float(self._lighting),
            CommandOrigin.RULE,
            f"Luz acumulada {_num(self.light_integral)} de {_num(self.setpoints.dli, 0)} mol/m² previstos",
        )
