// BIOSPHERE - Agente de actuadores para ESP32.
//
// Es el mismo programa que iot/biosphere/iot/device.py, en C++. Habla los temas ya definidos:
//
//   biosphere/<instalacion>/actuador/<id>/orden     entra
//   biosphere/<instalacion>/actuador/<id>/estado    sale, retenido
//   biosphere/<instalacion>/supervisor              entra: latido del lazo de control
//   biosphere/<instalacion>/estado                  disponibilidad, retenida, con testamento
//
// NO ESTA PROBADO CONTRA HARDWARE. No se ha compilado ni cargado en una placa: no hay placa. Lo que
// si esta probado es el protocolo, contra un intermediario real, desde el agente de Python
// (tests/test_device.py). Ver firmware/README.md.
//
// Los interbloqueos locales son los mismos y por la misma razon: son los unicos que siguen
// funcionando cuando el supervisor ha dejado de existir.

#include <ArduinoJson.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <time.h>

static const char *WIFI_SSID = "";      // se rellena en la instalacion
static const char *WIFI_PASSWORD = "";  //
static const char *BROKER_HOST = "";    //
static const uint16_t BROKER_PORT = 1883;
static const char *INSTALLATION = "invernadero-1";

// Cada canal: el pin, su maximo y su marcha continua maxima. Una electrovalvula tiene limite de
// tiempo; un ventilador no (0 significa sin limite).
struct Channel {
  const char *id;
  uint8_t pin;
  float maximum;
  uint32_t max_run_seconds;
  float level;
  uint32_t running_since_ms;
};

static Channel channels[] = {
    {"VT-01", 25, 1.0f, 0, 0.0f, 0},
    {"EV-01", 26, 1.0f, 900, 0.0f, 0},  // riego: 15 minutos como mucho, pase lo que pase
};
static const size_t CHANNEL_COUNT = sizeof(channels) / sizeof(channels[0]);

static const uint32_t WATCHDOG_MS = 120000;  // sin señal del supervisor, posicion segura
static uint32_t last_contact_ms = 0;
static char tripped[96] = "";

static WiFiClient network;
static PubSubClient mqtt(network);

static void topic_state(const Channel &channel, char *out, size_t size) {
  snprintf(out, size, "biosphere/%s/actuador/%s/estado", INSTALLATION, channel.id);
}

static void publish_state(const Channel &channel, const char *note) {
  char topic[96];
  char payload[192];
  topic_state(channel, topic, sizeof(topic));
  snprintf(payload, sizeof(payload), "{\"level\":%.3f,\"note\":\"%s\"}", channel.level, note);
  mqtt.publish(topic, payload, true);  // retenido: quien arranque sabra donde esta esto
}

// Mueve el equipo. El nivel llega ya recortado: aqui no se decide nada.
static void drive(Channel &channel, float level) {
  if (level != channel.level) {
    analogWrite(channel.pin, (int)(level * 255.0f));
    channel.level = level;
  }
  if (level > 0.0f) {
    if (channel.running_since_ms == 0) channel.running_since_ms = millis();
  } else {
    channel.running_since_ms = 0;  // parado: el contador de marcha continua vuelve a cero
  }
}

static void safe_state(const char *reason) {
  snprintf(tripped, sizeof(tripped), "%s", reason);
  for (size_t i = 0; i < CHANNEL_COUNT; i++) {
    drive(channels[i], 0.0f);  // SAFE_LEVEL: apagado, igual que en el contrato
    publish_state(channels[i], reason);
  }
}

static void on_message(char *topic, byte *payload, unsigned int length) {
  last_contact_ms = millis();  // cualquier mensaje del supervisor cuenta como señal de vida
  tripped[0] = '\0';
  StaticJsonDocument<512> order;
  if (deserializeJson(order, payload, length) != DeserializationError::Ok) return;  // latido vacio
  if (!order["level"].is<float>()) return;
  float wanted = order["level"];
  if (!isfinite(wanted)) return;

  // Ir a la posicion segura no caduca: se obedece aunque llegue tarde o no haya hora.
  // Para lo demas, sin hora no se puede comprobar si la orden ha caducado, y una orden que no se puede comprobar
  // no se obedece. Fallar hacia el lado seguro es no moverse.
  if (wanted != 0.0f) {
    time_t now = time(nullptr);
    if (now < 1700000000) return;
    struct tm expires = {};
    const char *expires_at = order["expires_at"] | "";
    if (strptime(expires_at, "%Y-%m-%dT%H:%M:%S", &expires) == nullptr) return;
    if (mktime(&expires) <= now) return;  // llego tarde: actuar seria usar informacion vieja
  }

  for (size_t i = 0; i < CHANNEL_COUNT; i++) {
    char expected[96];
    snprintf(expected, sizeof(expected), "biosphere/%s/actuador/%s/orden", INSTALLATION, channels[i].id);
    if (strcmp(topic, expected) != 0) continue;
    if (wanted < 0.0f) wanted = 0.0f;
    if (wanted > channels[i].maximum) wanted = channels[i].maximum;  // el maximo lo pone la placa
    drive(channels[i], wanted);
    publish_state(channels[i], "");
    return;
  }
}

static void reconnect() {
  char availability[64];
  snprintf(availability, sizeof(availability), "biosphere/%s/estado", INSTALLATION);
  char client_id[64];
  snprintf(client_id, sizeof(client_id), "equipo-%s", INSTALLATION);
  // El testamento: si la placa se va sin despedirse, el intermediario avisa por ella.
  if (!mqtt.connect(client_id, nullptr, nullptr, availability, 1, true, "desconectado")) return;
  char orders[96];
  snprintf(orders, sizeof(orders), "biosphere/%s/actuador/+/orden", INSTALLATION);
  mqtt.subscribe(orders, 1);
  char heartbeat[64];
  snprintf(heartbeat, sizeof(heartbeat), "biosphere/%s/supervisor", INSTALLATION);
  mqtt.subscribe(heartbeat, 0);
  mqtt.publish(availability, "conectado", true);
  // last_contact_ms no se toca: que vuelva el intermediario no significa que haya supervisor.
  for (size_t i = 0; i < CHANNEL_COUNT; i++) publish_state(channels[i], "");
}

void setup() {
  for (size_t i = 0; i < CHANNEL_COUNT; i++) {
    pinMode(channels[i].pin, OUTPUT);
    analogWrite(channels[i].pin, 0);  // se arranca en posicion segura, siempre
  }
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  // Desfase cero a proposito: asi mktime() trabaja en UTC, que es como viajan las fechas.
  configTime(0, 0, "pool.ntp.org");  // sin hora no se comprueba la caducidad
  mqtt.setServer(BROKER_HOST, BROKER_PORT);
  mqtt.setCallback(on_message);
  mqtt.setBufferSize(1024);  // por omision son 256 bytes y una orden mas larga se pierde en silencio
}

void loop() {
  if (!mqtt.connected()) reconnect();
  mqtt.loop();

  uint32_t now_ms = millis();
  for (size_t i = 0; i < CHANNEL_COUNT; i++) {
    Channel &channel = channels[i];
    if (channel.max_run_seconds == 0 || channel.running_since_ms == 0) continue;
    if ((now_ms - channel.running_since_ms) / 1000 > channel.max_run_seconds) {
      drive(channel, 0.0f);
      publish_state(channel, "marcha continua maxima superada");
    }
  }
  if (now_ms - last_contact_ms > WATCHDOG_MS && tripped[0] == '\0') {
    safe_state("sin señal del supervisor");
  }
  delay(50);
}
