# Firmware

Lo que corre en la placa, no en el servidor.

## Estado real, sin adornos

| Pieza | Estado |
|---|---|
| Protocolo (temas, QoS, retenido, testamento, caducidad) | **Probado** contra un intermediario MQTT real, desde Python |
| Interbloqueos locales (máximo del equipo, marcha continua, perro guardián) | **Probados** en el agente de Python (`tests/test_device.py`) |
| `esp32-actuador/esp32-actuador.ino` | **Escrito, sin compilar y sin probar.** No hay placa |

El firmware de ESP32 es el mismo programa que
[`iot/device.py`](../iot/biosphere/iot/device.py), traducido a C++. Que el protocolo esté probado no
significa que el firmware funcione: no se ha compilado ni cargado en ninguna placa, y hasta que eso
ocurra sigue siendo una propuesta, no un componente.

**Qué falta para darlo por bueno**, en este orden:

1. Compilarlo (`arduino-cli compile --fqbn esp32:esp32:esp32`), que exige las bibliotecas
   `PubSubClient` y `ArduinoJson`.
2. Cargarlo en una placa con un LED en lugar de un relé, y comprobar los tres interbloqueos:
   recorte al máximo, cierre por marcha continua y posición segura al cortar el WiFi.
3. Sustituir el LED por el relé solo después de lo anterior, y solo con la parada de emergencia
   física ya instalada en serie con la alimentación de los equipos.

## Por qué el agente está en Python además de en C++

Para poder probarlo. El agente de Python habla exactamente el mismo protocolo, y contra él se
comprueban las reglas que importan antes de que exista hardware: que una orden caducada no se
obedece, que el máximo lo pone la placa y no quien manda, que una válvula se cierra sola y que el
equipo se pone seguro cuando el supervisor calla. Esas pruebas valen igual para la placa, porque el
protocolo es el mismo; lo que no valen es para dar por bueno el C++.

Un Raspberry Pi puede ejecutar el agente de Python directamente. Un ESP32 no, y por eso existe el
`.ino`.

## Hora y caducidad

Las órdenes llevan fecha de caducidad y el equipo la comprueba. Eso obliga a que la placa sepa qué
hora es: el firmware sincroniza por NTP y, mientras no tenga hora, **no obedece ninguna orden**. Una
orden que no se puede comprobar no se ejecuta; fallar hacia el lado seguro es no moverse.
