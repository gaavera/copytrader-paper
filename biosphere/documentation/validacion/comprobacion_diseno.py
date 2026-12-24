"""Comprobación numérica del diseño de los modelos (Fase 1).

NO es el motor de simulación: es un prototipo de una sola pieza que comprueba, antes de
implementar nada, que las ecuaciones de 02-modelos-matematicos.md cierran sus balances,
convergen con el paso elegido y dan órdenes de magnitud plausibles. La Fase 2 lo sustituye
por los paquetes `biosphere.models` y `biosphere.simulation`.

Uso:  python documentation/validacion/comprobacion_diseno.py
Todo por m² de suelo y en SI. Los parámetros son de DEMOSTRACIÓN salvo cita.
"""

import math
import time
from dataclasses import dataclass, field, replace

RHO, CP, LV, PSY, RV = 1.2, 1005.0, 2.45e6, 0.0665, 461.5  # γ en kPa/K a ~100 kPa
CO2_PPM = 1.83e-6  # kg/m³ por ppm a ~20 °C


def es(t: float) -> float:
    """Presión de vapor de saturación, kPa (FAO-56, ec. 11)."""
    return 0.6108 * math.exp(17.27 * t / (t + 237.3))


def sat_density(t: float) -> float:
    return es(t) * 1000 / (RV * (t + 273.15))


@dataclass(frozen=True)
class Params:
    height: float = 4.0
    c_th: float = 3.0e4  # J/m²K: aire + estructura + dosel
    c_sub: float = 4.5e4
    u_cover: float = 6.0
    cover_ratio: float = 1.6
    tau: float = 0.60
    absorbed: float = 0.80
    h_sub: float = 8.0
    ach_leak: float = 0.5
    ach_vent_per_wind: float = 10.0  # renov/h por m/s con ventana al 100 %
    ach_fan: float = 40.0
    q_heat_max: float = 150.0
    fog_max: float = 250.0 / LV  # kg/m²s
    v_sub: float = 15.0  # L sustrato/m²
    th_cc: float = 0.60
    th_wp: float = 0.15
    p_depl: float = 0.40  # tomate, FAO-56 tabla 22
    drain_tau: float = 900.0
    drip: float = 6.0 / 3600  # L/m²s
    ec_feed: float = 2.5
    ec_uptake: float = 2.0
    latent: bool = True


@dataclass(frozen=True)
class Weather:
    t_mean: float
    t_amp: float
    rad_max: float
    day_h: float
    rh_mean: float
    wind: float

    def at(self, s: float) -> tuple[float, float, float]:
        h = s / 3600 % 24
        t = self.t_mean + self.t_amp * math.cos(2 * math.pi * (h - 15) / 24)
        x = (h - 12) / self.day_h
        rad = self.rad_max * math.cos(math.pi * x) if abs(x) < 0.5 else 0.0
        vap = min(self.rh_mean * sat_density(self.t_mean), 0.98 * sat_density(t))
        return t, rad, vap


@dataclass
class Acc:
    """Integrales de flujo, para comprobar el cierre de balances."""

    f: dict[str, float] = field(default_factory=dict)


# estado: T, vapor, CO2, Tsustrato, agua(L/m²), sales(mS/cm·L/m²), biomasa(kg MS/m²)
State = tuple[float, ...]


def fluxes(x: State, w, u, p: Params) -> dict[str, float]:
    t, vap, co2, ts, water, salt, dm = x
    to, rad, vo = w
    heat, window, fan, fog, irrig, wind = u
    lai = min(3.0, 20.0 * 0.7 * dm)
    ic = 1 - math.exp(-0.7 * lai)
    rs = p.tau * rad
    vpd = max(0.0, es(t) - vap * RV * (t + 273.15) / 1000)
    th = water / p.v_sub
    ks = max(0.0, min(1.0, (th - p.th_wp) / ((1 - p.p_depl) * (p.th_cc - p.th_wp))))
    f = {}
    # Penman-Monteith «big leaf»
    slope = 4098 * es(t) / (t + 237.3) ** 2
    ra = 200 / (2 * lai)
    rc = (100 + 1400 * math.exp(-rs / 60)) / lai / max(ks, 0.02)
    f["le"] = (slope * 0.8 * ic * rs + RHO * CP * vpd / ra) / (slope + PSY * (1 + rc / ra))
    f["et"] = f["le"] / LV
    ach = p.ach_leak + window * p.ach_vent_per_wind * wind + fan * p.ach_fan
    g = ach * p.height / 3600  # m³/m²s
    rh = vap / sat_density(t)
    f["fog"] = fog * p.fog_max * max(0.0, min(1.0, (0.95 - rh) / 0.15))
    f["solar"], f["heat"] = p.absorbed * rs, heat * p.q_heat_max
    f["vent"] = g * RHO * CP * (t - to)
    f["loss"] = p.u_cover * p.cover_ratio * (t - to)
    f["cool"] = f["fog"] * LV
    f["sub"] = p.h_sub * (t - ts)
    tc = (t + 2 * to) / 3
    f["cond"] = 0.003 * p.cover_ratio * max(0.0, vap - sat_density(tc))
    f["vap_vent"] = g * (vap - vo)
    # fotosíntesis de dosel, forma de Van Henten (luz × CO2, hipérbola rectangular)
    par = 0.5 * rs
    li = 12.8e-9 * par
    cf = max(0.0, -5.11e-6 * t * t + 2.30e-4 * t - 6.29e-4) * max(0.0, co2 - 5.2e-5)
    f["phot"] = ks * ic * li * cf / (li + cf) if li + cf > 0 else 0.0
    f["resp"] = 2.65e-7 * dm * 2 ** ((t - 25) / 10)  # kg MS/m²s
    f["co2_vent"] = g * (co2 - 420 * CO2_PPM)
    f["irr"] = irrig * p.drip
    f["drain"] = max(0.0, water - p.th_cc * p.v_sub) / p.drain_tau
    f["ec"] = salt / max(water, 1e-6)
    f["dm"] = 0.544 * f["phot"] - f["resp"]
    return f


def deriv(x: State, w, u, p: Params) -> tuple[State, dict[str, float]]:
    f = fluxes(x, w, u, p)
    le = f["le"] if p.latent else 0.0
    dt = (f["solar"] + f["heat"] - f["cool"] - f["vent"] - f["loss"] - f["sub"] - le) / p.c_th
    dv = (f["et"] + f["fog"] - f["cond"] - f["vap_vent"]) / p.height
    dc = (f["resp"] * 44 / 30 - f["phot"] - f["co2_vent"]) / p.height
    dw = f["irr"] - f["et"] - f["drain"]
    ds = f["irr"] * p.ec_feed - f["et"] * p.ec_uptake - f["drain"] * f["ec"]
    return (dt, dv, dc, f["sub"] / p.c_sub, dw, ds, f["dm"]), f


def rk4(x: State, w3, u, p: Params, h: float) -> tuple[State, dict[str, float]]:
    def ax(k, s):
        return tuple(a + s * b for a, b in zip(x, k, strict=True))

    k1, f1 = deriv(x, w3[0], u, p)
    k2, f2 = deriv(ax(k1, h / 2), w3[1], u, p)
    k3, f3 = deriv(ax(k2, h / 2), w3[1], u, p)
    k4, f4 = deriv(ax(k3, h), w3[2], u, p)

    def mix(a, b, c, d):
        return (a + 2 * b + 2 * c + d) / 6

    nx = tuple(a + h * mix(*k) for a, k in zip(x, zip(k1, k2, k3, k4, strict=True), strict=True))
    return nx, {k: mix(f1[k], f2[k], f3[k], f4[k]) for k in f1}


def run(wx: Weather, p: Params, days: float, h: float = 60.0, control: bool = True, dm0=0.25):
    """Control mínimo cada 60 s (retención de orden cero), independiente del paso `h`."""
    x: State = (
        wx.t_mean,
        0.8 * sat_density(wx.t_mean),
        420 * CO2_PPM,
        wx.t_mean,
        p.v_sub * 0.55,
        p.v_sub * 0.55 * 2.5,
        dm0,
    )
    x0, acc, trace, irrig = x, Acc(), [], 0.0
    sub = round(60 / h)
    for i in range(int(days * 1440)):
        t, th = x[0], x[4] / p.v_sub
        rh = x[1] / sat_density(t)
        if control:
            irrig = 1.0 if th < 0.52 else 0.0 if th > 0.60 else irrig
            u = (
                min(1.0, max(0.0, (17 - t) / 2)),
                min(1.0, max(0.0, (t - 23) / 4, (rh - 0.88) / 0.1 if t > 16 else 0.0)),
                min(1.0, max(0.0, (t - 27) / 3)),
                min(1.0, max(0.0, (t - 28) / 3)),
                irrig,
                wx.wind,
            )
        else:
            u = (0.0, 0.3, 0.0, 0.0, 0.0, wx.wind)
        for j in range(sub):
            s = i * 60 + j * h
            x, f = rk4(x, (wx.at(s), wx.at(s + h / 2), wx.at(s + h)), u, p, h)
            for k, v in f.items():
                acc.f[k] = acc.f.get(k, 0.0) + v * h
        trace.append((*x, rh, f["le"], f["solar"]))
    return x0, x, acc.f, trace


SUMMER = Weather(27, 6, 950, 14.5, 0.60, 3.0)
WINTER = Weather(9, 5, 450, 9.5, 0.75, 2.0)


def main() -> None:
    p, ok = Params(), True

    def check(name: str, cond: bool, detail: str) -> None:
        nonlocal ok
        ok &= cond
        print(f"[{'OK ' if cond else 'MAL'}] {name}: {detail}")

    for name, wx in (("verano", SUMMER), ("invierno", WINTER)):
        x0, x, f, tr = run(wx, p, 7)
        gain = f["solar"] + f["heat"]
        res = gain - f["cool"] - f["vent"] - f["loss"] - f["sub"] - f["le"] - p.c_th * (x[0] - x0[0])
        check(f"{name}: cierre de energía", abs(res) < 1e-6 * gain, f"{res / gain:.1e} relativo")
        wres = f["irr"] - f["et"] - f["drain"] - (x[4] - x0[4])
        check(f"{name}: cierre de agua", abs(wres) < 1e-6 * f["et"], f"{wres:.1e} L/m²")
        # El primer día es transitorio: el aire arranca a la temperatura media exterior.
        ts, rhs = [r[0] for r in tr[1440:]], [r[7] for r in tr[1440:]]
        et, dm = f["et"] / 7, f["dm"] / 7 * 1000
        lo, hi = (2.0, 8.0) if name == "verano" else (0.3, 3.0)
        check(f"{name}: ET plausible", lo < et < hi, f"{et:.2f} L/m²·d")
        check(f"{name}: T interior", min(ts) > 12 and max(ts) < 38, f"{min(ts):.1f} a {max(ts):.1f} °C")
        check(f"{name}: HR física", min(rhs) > 0 and max(rhs) < 1.02, f"{min(rhs):.0%} a {max(rhs):.0%}")
        check(f"{name}: crecimiento", 0 < dm < 35, f"{dm:.1f} g MS/m²·d")
        print(
            f"      EC final {x[5] / x[4]:.2f} mS/cm; calor {f['heat'] / 3.6e6 / 7:.2f} kWh/m²·d; "
            f"riego {f['irr'] / 7:.2f} L/m²·d; latente/solar {f['le'] / f['solar']:.0%}"
        )

    ref = run(SUMMER, p, 2, 7.5)[1]
    err = {h: abs(run(SUMMER, p, 2, h)[1][0] - ref[0]) for h in (60.0, 30.0)}
    check("convergencia temporal (dt=60 s)", err[60.0] < 0.01, f"|ΔT| = {err[60.0]:.1e} °C frente a dt=7,5 s")

    hot = [max(r[0] for r in run(SUMMER, replace(p, latent=v), 2, control=False)[3]) for v in (True, False)]
    check(
        "el término latente importa",
        hot[1] - hot[0] > 2,
        f"T máx. sin control: {hot[0]:.1f} °C con transpiración, {hot[1]:.1f} °C sin ella",
    )

    t0 = time.perf_counter()
    run(SUMMER, p, 30)
    print(f"Coste: 30 días a dt=60 s en {time.perf_counter() - t0:.2f} s (Python puro)")
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
