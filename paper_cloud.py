"""Copytrader en PAPER para GitHub Actions: varias estrategias a la vez (una pasada por ejecución).

Cada estrategia tiene su propio capital simulado y copia a sus wallets:
  - "prop": tu posición = la del trader x (tu capital / su cuenta) x MULT
  - "todo": todo tu capital dentro, repartido como lo reparte el trader, a APAL
Todas: sin stop de precio; dejan de copiar una wallet si su trader cae STOP_TRADER desde su máximo.
Solo copian posiciones abiertas después de empezar. No usa claves ni envía órdenes.
"""
import json
import os
import time
from datetime import datetime, timezone

import requests

NOMBRES = {
    "0x5661a070eb13c7c55ac3210b2447d4bea426cbf5": "0x5661",
    "0xaf6f7a06f7bfb3bdf7bcd2c751564f4990d1efc7": "0xaf6f",
    "0x58ca77986fe30d06840a4066236ced1e93d0a713": "0x58ca",
}
TRES = list(NOMBRES)
ESTRATEGIAS = [
    {"id": "x3", "nombre": "Proporcional ×3", "wallets": TRES, "modo": "prop", "valor": 3.0, "principal": True},
    {"id": "x1", "nombre": "Proporcional ×1", "wallets": TRES, "modo": "prop", "valor": 1.0},
    {"id": "t1", "nombre": "Todo el capital 1x", "wallets": TRES, "modo": "todo", "valor": 1.0},
    {"id": "t2", "nombre": "Todo el capital 2x", "wallets": TRES, "modo": "todo", "valor": 2.0},
    {"id": "af", "nombre": "Solo 0xaf6f · todo 2x", "wallets": [TRES[1]], "modo": "todo", "valor": 2.0},
]
CAPITAL = 2000.0
STOP_TRADER = 0.30
TAKER_FEE = 0.00045
COSTE_BPS = 5.0          # slippage + retraso
ORDEN_MIN = 10.0
MAX_APAL = 10.0
MAX_HIST = 20000

API = "https://api.hyperliquid.xyz/info"
ESTADO = "state.json"
DATOS_WEB = "data.json"


def info(payload):
    for intento in range(4):
        try:
            r = requests.post(API, json=payload, timeout=20)
            if r.status_code == 429:
                time.sleep(2 ** intento)
                continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException:
            time.sleep(2 ** intento)
    raise RuntimeError(f"Hyperliquid no responde ({payload['type']})")


def ahora_ms():
    return int(time.time() * 1000)


def nueva_parte(cap):
    return {"cap0": cap, "cash": cap, "pos": {}, "entrada": {}, "ignorar": [], "lider": {},
            "parado": False, "motivo": "", "ops": 0, "saltadas": 0, "comisiones": 0.0, "funding": 0.0}


def cargar():
    if os.path.exists(ESTADO):
        with open(ESTADO, encoding="utf-8") as f:
            e = json.load(f)
        if "estrategias" in e:
            return e
    return {"inicio": ahora_ms(), "ultimo_funding": ahora_ms(), "estrategias": {}, "operaciones": []}


def equity(p, mids):
    return p["cash"] + sum(q * (mids.get(c, p["entrada"][c]) - p["entrada"][c]) for c, q in p["pos"].items() if q)


def ejecutar(p, coin, delta, mid, estado, est, nombre, motivo):
    lado = 1 if delta > 0 else -1
    px = mid * (1 + lado * COSTE_BPS / 1e4)
    fee = abs(delta) * px * TAKER_FEE
    p["cash"] -= fee
    p["comisiones"] += fee
    q0 = p["pos"].get(coin, 0.0)
    q1 = q0 + delta
    if q0 == 0 or q0 * delta > 0:
        e0 = p["entrada"].get(coin, px)
        p["entrada"][coin] = (e0 * abs(q0) + px * abs(delta)) / abs(q1)
    else:
        cerrado = min(abs(delta), abs(q0))
        p["cash"] += cerrado * (px - p["entrada"][coin]) * (1 if q0 > 0 else -1)
        if q0 * q1 < 0:
            p["entrada"][coin] = px
    if abs(q1) < 1e-12:
        p["pos"].pop(coin, None)
        p["entrada"].pop(coin, None)
    else:
        p["pos"][coin] = q1
    p["ops"] += 1
    estado["operaciones"].append({"t": ahora_ms(), "est": est, "wallet": nombre, "coin": coin,
                                  "lado": "compra" if delta > 0 else "venta",
                                  "nocional": round(abs(delta) * px, 2), "motivo": motivo})
    estado["operaciones"] = estado["operaciones"][-800:]


def caida_trader(addr):
    pf = {k: v for k, v in info({"type": "portfolio", "user": addr})}
    pnl = [(int(t), float(v)) for t, v in pf.get("allTime", {}).get("pnlHistory", [])]
    av = [(int(t), float(v)) for t, v in pf.get("allTime", {}).get("accountValueHistory", [])]
    if len(pnl) < 2 or not av:
        return 0.0
    pico_t, pico = max(pnl, key=lambda x: x[1])
    av_pico = next((v for t, v in reversed(av) if t <= pico_t), av[0][1])
    return (pico - pnl[-1][1]) / max(av_pico, 1.0)


def objetivo(p, modo, valor, coin, despues, av, mids):
    eq = max(equity(p, mids), 0)
    if modo == "prop":
        obj = despues * p["cap0"] / max(av, 1.0) * valor
    else:
        noc = {c: abs(q) * mids.get(c, 0) for c, q in p["lider"].items()
               if abs(q) > 1e-12 and c not in p["ignorar"]}
        tot = sum(noc.values())
        obj = 0.0 if tot <= 0 or abs(despues) < 1e-12 or coin not in noc else \
            (1 if despues > 0 else -1) * noc[coin] / tot * eq * valor / mids[coin]
    tope = MAX_APAL * eq / mids[coin]
    return max(-tope, min(tope, obj))


def pasada():
    estado = cargar()
    mids = {k: float(v) for k, v in info({"type": "allMids"}).items()}
    t = ahora_ms()
    # Una sola consulta por wallet, compartida por todas las estrategias
    datos = {}
    for addr in TRES:
        st = info({"type": "clearinghouseState", "user": addr})
        datos[addr] = {
            "av": float(st["marginSummary"]["accountValue"]),
            "pos": {x["position"]["coin"]: float(x["position"]["szi"]) for x in st.get("assetPositions", [])},
            "funding": info({"type": "userFunding", "user": addr,
                             "startTime": estado["ultimo_funding"], "endTime": t}) or [],
            "caida": caida_trader(addr),
        }
    estado["ultimo_funding"] = t

    for E in ESTRATEGIAS:
        S = estado["estrategias"].setdefault(E["id"], {"partes": {}, "historial": []})
        cap = CAPITAL / len(E["wallets"])
        for addr in E["wallets"]:
            d, nombre = datos[addr], NOMBRES[addr]
            p = S["partes"].get(addr)
            if p is None:  # primera vez: no entramos en lo que ya tenía abierto
                p = nueva_parte(cap)
                p["ignorar"] = sorted(c for c, q in d["pos"].items() if q)
                p["lider"] = d["pos"]
                S["partes"][addr] = p
                continue
            for e in d["funding"]:
                dl = e["delta"]
                szi, mia = float(dl.get("szi", 0)), p["pos"].get(dl["coin"], 0.0)
                if szi and mia:
                    pago = float(dl["usdc"]) / szi * mia
                    p["cash"] += pago
                    p["funding"] += pago
            if not p["parado"] and d["caida"] > STOP_TRADER:
                for c, q in list(p["pos"].items()):
                    if c in mids:
                        ejecutar(p, c, -q, mids[c], estado, E["id"], nombre, "trader cae >30 %")
                p["parado"], p["motivo"] = True, f"el trader cayó más de un {STOP_TRADER:.0%}"
            antes_lider = p["lider"]
            p["lider"] = d["pos"]
            if p["parado"]:
                continue
            for c in sorted(set(d["pos"]) | set(antes_lider)):
                antes, despues = antes_lider.get(c, 0.0), d["pos"].get(c, 0.0)
                if c in p["ignorar"]:
                    if abs(despues) < 1e-12 or antes * despues < 0:
                        p["ignorar"].remove(c)
                    if c in p["ignorar"] or abs(despues) < 1e-12:
                        continue
                if c not in mids or abs(despues - antes) < 1e-12:
                    continue
                obj = objetivo(p, E["modo"], E["valor"], c, despues, d["av"], mids)
                delta = obj - p["pos"].get(c, 0.0)
                if abs(delta) * mids[c] < ORDEN_MIN:
                    if abs(obj) < 1e-12 and p["pos"].get(c):
                        delta = -p["pos"][c]
                    else:
                        p["saltadas"] += 1
                        continue
                if abs(delta) > 1e-12:
                    ejecutar(p, c, delta, mids[c], estado, E["id"], nombre, "copia")
        total = sum(equity(p, mids) for p in S["partes"].values())
        S["historial"].append([t, round(total, 2)] + [round(equity(S["partes"][a], mids), 2) for a in E["wallets"]])
        S["historial"] = S["historial"][-MAX_HIST:]

    with open(ESTADO, "w", encoding="utf-8") as f:
        json.dump(estado, f)

    salida = {"actualizado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "inicio": estado["inicio"], "capital": CAPITAL, "stop_trader": STOP_TRADER,
              "estrategias": [], "operaciones": estado["operaciones"][-150:][::-1]}
    for E in ESTRATEGIAS:
        S = estado["estrategias"][E["id"]]
        h = S["historial"]
        salida["estrategias"].append({
            "id": E["id"], "nombre": E["nombre"], "principal": E.get("principal", False),
            "modo": E["modo"], "valor": E["valor"],
            "equity": h[-1][1] if h else CAPITAL,
            "historial": h[::max(1, len(h) // 1200)] + (h[-1:] if h else []),
            "wallets": [{"nombre": NOMBRES[a], "addr": a, "equity": round(equity(p, mids), 2),
                         "cap0": p["cap0"], "ops": p["ops"], "saltadas": p["saltadas"],
                         "comisiones": round(p["comisiones"], 2), "funding": round(p["funding"], 2),
                         "parado": p["parado"], "motivo": p["motivo"], "ignorando": p["ignorar"],
                         "posiciones": [{"coin": c, "tam": q, "entrada": p["entrada"][c],
                                         "nocional": abs(q) * mids.get(c, p["entrada"][c]),
                                         "pnl": q * (mids.get(c, p["entrada"][c]) - p["entrada"][c])}
                                        for c, q in p["pos"].items()]}
                        for a, p in ((a, S["partes"][a]) for a in E["wallets"] if a in S["partes"])],
        })
    with open(DATOS_WEB, "w", encoding="utf-8") as f:
        json.dump(salida, f)
    print(salida["actualizado"], " | ".join(f"{e['id']} {e['equity']:,.2f}" for e in salida["estrategias"]))


if __name__ == "__main__":
    pasada()
