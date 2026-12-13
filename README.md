# Copytrader en paper (funciona solo, sin tu ordenador)

Copia en papel a 3 wallets de Hyperliquid (0x5661, 0xaf6f, 0x58ca):

- Capital: 2.000 $, repartidos a partes iguales.
- Tamaño: proporcional ×3.
- Sin stop de precio.
- Deja de copiar una wallet si su trader cae un 30 % desde su máximo.

Funciona en los servidores gratuitos de GitHub cada ~10 minutos. No usa claves ni toca dinero real.

## Ponerlo en marcha (10 minutos, una sola vez)

1. **Crea un repositorio:** en github.com pulsa **New repository**.
   - Nombre: `copytrader-paper`.
   - Márcalo como **Public**: así los minutos de GitHub son ilimitados y gratis.
   - Pulsa **Create repository**.
2. **Sube los archivos:** en el repo, pulsa **uploading an existing file**. Arrastra **todo** lo que hay dentro de esta carpeta, incluida la carpeta `.github`, y pulsa **Commit changes**.
3. **Dale permiso para guardar:** ve a **Settings → Actions → General → Workflow permissions**, marca **Read and write permissions** y pulsa **Save**.
4. **Arráncalo:** ve a la pestaña **Actions**. Si te lo pide, pulsa el botón para activar los workflows. Luego entra en **Copytrader paper → Run workflow**.
5. **Activa la página para verlo desde el móvil:** ve a **Settings → Pages**.
   - En **Source** elige **Deploy from a branch**.
   - Branch: `main`, carpeta: `/ (root)`.
   - Pulsa **Save**.
   - En 1 o 2 minutos tendrás la página en `https://TU-USUARIO.github.io/copytrader-paper/`.

A partir de ahí se ejecuta solo cada ~10 minutos, aunque tengas todo apagado.

## Estrategias que corren a la vez

Todas con 2.000 $ y empezando el mismo día:

- Proporcional ×3 (la principal).
- Proporcional ×1.
- Todo el capital 1x.
- Todo el capital 2x.
- Solo 0xaf6f a todo el capital 2x.

La web también muestra la simulación del último año de cada una, guardada en `backtest.json`.

## Cómo funciona

- En la primera pasada apunta lo que cada trader ya tenía abierto y **no lo copia**. Solo copia lo que abran a partir de ahora.
- Cada pasada compara las posiciones de los traders con las de la pasada anterior y copia los cambios. Cobra comisión taker (0,045 %) y 5 pb de slippage y retraso, y aplica el funding.
- El estado se guarda en `state.json` y la página lee `data.json`.

## Cambiar la configuración

Al principio de `paper_cloud.py`:

- `WALLETS`: a quién copias.
- `CAPITAL`: capital inicial.
- `MULT`: tamaño (×1, ×2, ×3…).
- `STOP_TRADER`: con cuánta caída del trader dejas de copiarle.

Si cambias wallets o capital, borra `state.json` para empezar de cero.

## Pararlo

Ve a **Actions → Copytrader paper → ⋯ → Disable workflow**.
