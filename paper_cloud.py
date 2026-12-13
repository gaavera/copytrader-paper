"""Copytrader en PAPER para GitHub Actions (una pasada por ejecución).

Cada ejecución:
  1. Lee el estado guardado (state.json).
  2. Mira las posiciones actuales de cada wallet en Hyperliquid.
  3. Copia los cambios en papel: proporcional xMULT, sin stop de precio,
     y deja de copiar a una wallet si su trader cae más de STOP_TRADER desde su máximo.
  4. Guarda estado, historial y docs/data.json para la página.

No usa claves ni envía órdenes: solo lee la API pública.
"""
import json
import os
import time
from datetime import datetime, timezone

import requests

WALLETS = {
    "0x5661a070eb13c7c55ac3210b2447d4bea426cbf5": "0x5661",
    "0xaf6f7a06f7bfb3bdf7bcd2c751564f4990d1efc7": "0xaf6f",
    "0x58ca77986fe30d06840a4066236ced1e93d0a713": "0x58ca",
}
CAPITAL = 2000.0
MULT = 3.0               # proporcional x3
STOP_TRADER = 0.30       # deja de copiar si el trader cae un 30 % desde su máximo
TAKER_FEE = 0.00045
SLIPPAGE_BPS = 2.0
RETRASO_BPS = 3.0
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


def cargar():
    if os.path.exists(ESTADO):
        with open(ESTADO, encoding="utf-8") as f:
            return json.load(f)
    return {"inicio": ahora_ms(), "wallets": {}, "historial": [], "operaciones": []}


def nueva_parte():
    return {"cap0": CAPITAL / len(WALLETS), "cash": CAPITAL / len(WALLETS), "pos": {},
            "entrada": {}, "ignorar": [], "lider": {}, "parado": False, "motivo": "",
            "ops": 0, "saltadas": 0, "comisiones": 0.0, "funding": 0.0,
            "ultimo_funding": ahora_ms()}


def equity(p, mids):
    u = sum(q * (mids.get(c, p["entrada"][c]) - p["entrada"][c]) for c, q in p["pos"].items() if q)
    return p["cash"] + u


def ejecutar(p, coin, delta, mid, estado, nombre, motivo):
    lado = 1 if delta > 0 else -1
    px = mid * (1 + lado * (SLIPPAGE_BPS + RETRASO_BPS) / 1e4)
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
        pnl = cerrado * (px - p["entrada"][coin]) * (1 if q0 > 0 else -1)
        p["cash"] += pnl
        if q0 * q1 < 0:
            p["entrada"][coin] = px
    if abs(q1) < 1e-12:
        p["pos"].pop(coin, None)
        p["entrada"].pop(coin, None)
    else:
        p["pos"][coin] = q1
    p["ops"] += 1
    estado["operaciones"].append({"t": ahora_ms(), "wallet": nombre, "coin": coin,
                                  "lado": "compra" if delta > 0 else "venta",
                                  "tam": abs(delta), "px": px, "nocional": abs(delta) * px,
                                  "motivo": motivo})
    estado["operaciones"] = estado["operaciones"][-500:]


def caida_trader(addr):
    pf = {k: v for k, v in info({"type": "portfolio", "user": addr})}
    pnl = [(int(t), float(v)) for t, v in pf.get("allTime", {}).get("pnlHistory", [])]
    av = [(int(t), float(v)) for t, v in pf.get("allTime", {}).get("accountValueHistory", [])]
    if len(pnl) < 2 or not av:
        return 0.0
    pico_t, pico = max(pnl, key=lambda x: x[1])
    av_pico = next((v for t, v in reversed(av) if t <= pico_t), av[0][1])
    return (pico - pnl[-1][1]) / max(av_pico, 1.0)


def pasada():
    estado = cargar()
    mids = {k: float(v) for k, v in info({"type": "allMids"}).items()}
    t = ahora_ms()
    por_wallet = {}
    for addr, nombre in WALLETS.items():
        p = estado["wallets"].get(addr)
        st = info({"type": "clearinghouseState", "user": addr})
        av = float(st["marginSummary"]["accountValue"])
        pos = {x["position"]["coin"]: float(x["position"]["szi"]) for x in st.get("assetPositions", [])}
        if p is None:  # primera vez: no entramos en lo que ya tenía abierto
            p = nueva_parte()
            p["ignorar"] = sorted(c for c, q in pos.items() if q)
            p["lider"] = pos
            estado["wallets"][addr] = p
            por_wallet[nombre] = equity(p, mids)
            continue

        # Funding de lo que tenemos abierto, a partir de lo que pagó/cobró el trader
        fund = info({"type": "userFunding", "user": addr, "startTime": p["ultimo_funding"], "endTime": t}) or []
        for e in fund:
            d = e["delta"]
            szi = float(d.get("szi", 0))
            mia = p["pos"].get(d["coin"], 0.0)
            if szi and mia:
                pago = float(d["usdc"]) / szi * mia
                p["cash"] += pago
                p["funding"] += pago
        p["ultimo_funding"] = t

        if not p["parado"] and caida_trader(addr) > STOP_TRADER:
            for c, q in list(p["pos"].items()):
                if c in mids:
                    ejecutar(p, c, -q, mids[c], estado, nombre, "trader cae >30 %")
            p["parado"], p["motivo"] = True, f"el trader cayó más de un {STOP_TRADER:.0%}"

        if not p["parado"]:
            for c in sorted(set(pos) | set(p["lider"]) | set(p["pos"])):
                antes, despues = p["lider"].get(c, 0.0), pos.get(c, 0.0)
                if c in p["ignorar"]:
                    if abs(despues) < 1e-12 or antes * despues < 0:
                        p["ignorar"].remove(c)  # cerró la vieja: desde ahora se copia
                    if c in p["ignorar"] or abs(despues) < 1e-12:
                        continue
                if c not in mids or abs(despues - antes) < 1e-12:
                    continue  # solo se actúa cuando el trader cambia su posición
                objetivo = despues * p["cap0"] / max(av, 1.0) * MULT
                tope = MAX_APAL * max(equity(p, mids), 0) / mids[c]
                objetivo = max(-tope, min(tope, objetivo))
                delta = objetivo - p["pos"].get(c, 0.0)
                if abs(delta) * mids[c] < ORDEN_MIN:
                    if abs(objetivo) < 1e-12 and p["pos"].get(c):
                        delta = -p["pos"][c]
                    else:
                        if abs(despues - antes) > 1e-12:
                            p["saltadas"] += 1
                        continue
                if abs(delta) > 1e-12:
                    ejecutar(p, c, delta, mids[c], estado, nombre, "copia")
        p["lider"] = pos
        por_wallet[nombre] = equity(p, mids)

    total = sum(por_wallet.values())
    estado["historial"].append([t, round(total, 2)] + [round(por_wallet.get(n, 0), 2) for n in WALLETS.values()])
    estado["historial"] = estado["historial"][-MAX_HIST:]
    with open(ESTADO, "w", encoding="utf-8") as f:
        json.dump(estado, f)

    resumen = {
        "actualizado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "inicio": estado["inicio"], "capital": CAPITAL, "mult": MULT, "stop_trader": STOP_TRADER,
        "equity": round(total, 2), "nombres": list(WALLETS.values()),
        "wallets": [{"nombre": WALLETS[a], "addr": a, "equity": round(equity(p, mids), 2),
                     "cap0": p["cap0"], "ops": p["ops"], "saltadas": p["saltadas"],
                     "comisiones": round(p["comisiones"], 2), "funding": round(p["funding"], 2),
                     "parado": p["parado"], "motivo": p["motivo"], "ignorando": p["ignorar"],
                     "posiciones": [{"coin": c, "tam": q, "entrada": p["entrada"][c],
                                     "nocional": abs(q) * mids.get(c, p["entrada"][c]),
                                     "pnl": q * (mids.get(c, p["entrada"][c]) - p["entrada"][c])}
                                    for c, q in p["pos"].items()]}
                    for a, p in estado["wallets"].items()],
        "historial": estado["historial"][::max(1, len(estado["historial"]) // 1500)],
        "operaciones": estado["operaciones"][-60:][::-1],
    }
    with open(DATOS_WEB, "w", encoding="utf-8") as f:
        json.dump(resumen, f)
    print(f"{resumen['actualizado']}  equity {total:,.2f} $  ({total / CAPITAL - 1:+.2%})")


if __name__ == "__main__":
    pasada()
