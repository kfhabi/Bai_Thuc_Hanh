// TH04: ESP32 đọc cảm biến qua Uno I2C 0x08, tách 3 task FreeRTOS + 4 queue giới hạn gửi MQTT.
// - SensorTask (core 1, prio 1, chu kỳ 3s): đọc cảm biến -> ghi đè latestSensorQueue & đẩy FIFO telemetryQueue (10 mẫu).
// - SafetyTask (core 1, prio 2, chu kỳ 20ms): chạy FSM Bài 3 độc lập mạng, nhận STOP qua Task Notification.
// - MqttTask   (core 0, prio 1): kết nối Wi-Fi/MQTT, gửi mẫu từ telemetryQueue và nhận lệnh từ topic cmd.
#include <Arduino.h>
#include <ArduinoJson.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <Wire.h>
#include <esp_random.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/task.h>
#include <string.h>

#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif
#include "../../../common/fsm_safety.h"
#include "../../../common/uno_i2c.h"

#ifndef TH4_ACTUATOR_PIN
#define TH4_ACTUATOR_PIN 13  // Dải LED J11 qua MOSFET Q10 30N06 trên mô hình nhà kính
#endif
#ifndef TH4_RAIN_PIN
#define TH4_RAIN_PIN -1
#endif
#ifndef TH4_RAIN_ACTIVE_LOW
#define TH4_RAIN_ACTIVE_LOW 1
#endif
#ifndef TH4_QUEUE_STRESS
#define TH4_QUEUE_STRESS 0
#endif

namespace {

constexpr int kActuatorPin = TH4_ACTUATOR_PIN;
constexpr int kLedRedPin = 26;
constexpr int kStartPin = 4;
constexpr int kStopPin = 25;
constexpr uint32_t kStopBit = 1u << 0;

struct SensorSample {
  uint32_t seq;
  uint32_t uptimeMs;
  float temp;
  float hum;
  bool dhtValid;
  bool raining;
  bool rainValid;
};

struct SafetyStatus {
  th3::State state;
  bool running;
  uint32_t uptimeMs;
  uint32_t checks;
  uint32_t maxGapMs;
  uint32_t lateCount;
  char reason[24];
};

enum class ControlCommand : uint8_t { Start, Reset };

WiFiClient espClient;
PubSubClient mqtt(espClient);
QueueHandle_t telemetryQueue = nullptr;
QueueHandle_t commandQueue = nullptr;
QueueHandle_t latestSensorQueue = nullptr;
QueueHandle_t statusQueue = nullptr;
TaskHandle_t safetyTaskHandle = nullptr;

void writeOutputs(bool running) {
  digitalWrite(kActuatorPin, running ? HIGH : LOW);
  if (kActuatorPin == 13) digitalWrite(12, running ? HIGH : LOW);
  if (kActuatorPin != kLedRedPin) digitalWrite(kLedRedPin, running ? HIGH : LOW);
}

void onMqttMessage(char *, byte *payload, unsigned int length) {
  JsonDocument doc;
  if (deserializeJson(doc, payload, length) || !doc["cmd"].is<const char *>() || !safetyTaskHandle) return;
  const char *action = doc["cmd"];
  if (strcmp(action, "STOP") == 0) {
    xTaskNotify(safetyTaskHandle, kStopBit, eSetBits);
    return;
  }
  ControlCommand cmd;
  if (strcmp(action, "START") == 0) cmd = ControlCommand::Start;
  else if (strcmp(action, "RESET") == 0) cmd = ControlCommand::Reset;
  else return;

  if (xQueueSend(commandQueue, &cmd, 0) != pdPASS) {
    Serial.println("CMD rejected: queue full");
  }
}

void sensorTask(void *) {
  TickType_t lastWake = xTaskGetTickCount();
  bool busReady = uno_dht::begin();
  uint32_t seq = 0, dropped = 0;

  while (true) {
    vTaskDelayUntil(&lastWake, pdMS_TO_TICKS(3000));
    if (!busReady) busReady = uno_dht::begin();

    SensorSample s{};
    s.seq = ++seq;
    s.uptimeMs = millis();
    if (busReady) {
      const auto r = uno_dht::read();
      s.dhtValid = (r.status == uno_dht::Status::Ok);
      s.temp = r.temperatureTenths / 10.0f;
      s.hum = r.humidityTenths / 10.0f;
    }
    s.rainValid = (TH4_RAIN_PIN >= 0);
    if (s.rainValid) {
      s.raining = (digitalRead(TH4_RAIN_PIN) == (TH4_RAIN_ACTIVE_LOW ? LOW : HIGH));
    }

    xQueueOverwrite(latestSensorQueue, &s);
    if (xQueueSend(telemetryQueue, &s, 0) != pdPASS) ++dropped;

    Serial.printf("SENSOR seq=%lu queue=%u dropped=%lu\n",
                  static_cast<unsigned long>(s.seq),
                  static_cast<unsigned>(uxQueueMessagesWaiting(telemetryQueue)),
                  static_cast<unsigned long>(dropped));
  }
}

struct Debounce {
  bool raw, stable;
  uint32_t changedMs;
  bool pressed(bool down, uint32_t now) {
    if (down != raw) { raw = down; changedMs = now; }
    if (raw != stable && uint32_t(now - changedMs) >= 35u) { stable = raw; return stable; }
    return false;
  }
};

void safetyTask(void *) {
  th3::Controller controller(5000);
  const uint32_t beganMs = millis();
  uint32_t lastCheckMs = beganMs, checks = 0, maxGapMs = 0, lateCount = 0;
  Debounce startBtn{digitalRead(kStartPin) == LOW, digitalRead(kStartPin) == LOW, beganMs};
  Debounce stopBtn{digitalRead(kStopPin) == LOW, digitalRead(kStopPin) == LOW, beganMs};
  TickType_t lastWake = xTaskGetTickCount();
  writeOutputs(false);

  while (true) {
    SensorSample s{};
    const bool haveSample = (xQueuePeek(latestSensorQueue, &s, 0) == pdPASS);
    const uint32_t now = millis();
    const uint32_t gap = now - lastCheckMs;
    lastCheckMs = now;
    if (gap > maxGapMs) maxGapMs = gap;
    if (checks != 0 && gap > 20u) ++lateCount;
    ++checks;

    const bool rawStop = (digitalRead(kStopPin) == LOW);
    bool start = startBtn.pressed(digitalRead(kStartPin) == LOW, now);
    const bool stopEdge = stopBtn.pressed(rawStop, now);
    bool stop = rawStop, reset = false;

    ControlCommand cmd;
    for (unsigned i = 0; i < 8; ++i) {
      if (xQueueReceive(commandQueue, &cmd, 0) != pdPASS) break;
      if (cmd == ControlCommand::Start) start = true;
      else reset = true;
    }

    uint32_t notified = 0;
    xTaskNotifyWait(0, kStopBit, &notified, 0);
    if (notified & kStopBit) stop = true;
    if (stop) { start = false; xQueueReset(commandQueue); }
    if (stopEdge && controller.state() == th3::State::Fault) reset = true;

    const bool freshValid = haveSample && s.dhtValid && uint32_t(now - s.uptimeMs) <= 7000u;
    const bool grace = !haveSample && uint32_t(now - beganMs) < 7000u;
    controller.update(now, start && freshValid, stop, freshValid || grace, reset);
    writeOutputs(controller.running());

    SafetyStatus st{controller.state(), controller.running(), now, checks, maxGapMs, lateCount, {}};
    snprintf(st.reason, sizeof(st.reason), "%s", controller.reason());
    xQueueOverwrite(statusQueue, &st);
    vTaskDelayUntil(&lastWake, pdMS_TO_TICKS(20));
  }
}

void publishQueuedSample(const char *bootId) {
  SensorSample s{};
  if (xQueuePeek(telemetryQueue, &s, 0) != pdPASS) return;

  JsonDocument doc;
  doc["device_id"] = "node01";
  doc["boot_id"] = bootId;
  doc["seq"] = s.seq;
  doc["uptime"] = s.uptimeMs / 1000;
  doc["uptime_unit"] = "s";
  doc["temp_unit"] = "C";
  doc["hum_unit"] = "%";
  if (s.dhtValid) {
    doc["temp"] = s.temp;
    doc["hum"] = s.hum;
  } else {
    doc["temp"] = nullptr;
    doc["hum"] = nullptr;
  }
  doc["temp_valid"] = s.dhtValid;
  doc["hum_valid"] = s.dhtValid;
  if (s.rainValid) {
    doc["rain"] = s.raining ? 1 : 0;
    doc["rain_unit"] = "binary";
    doc["rain_valid"] = true;
  }
  doc["rssi"] = WiFi.RSSI();

  SafetyStatus st{};
  if (xQueuePeek(statusQueue, &st, 0) == pdPASS) {
    doc["ledR"] = st.running ? 1 : 0;
    doc["state"] = th3::stateName(st.state);
    doc["safety_checks"] = st.checks;
  }

  char buf[512];
  serializeJson(doc, buf);
  if (mqtt.publish("sv23110186/node01/telemetry", buf)) {
    xQueueReceive(telemetryQueue, &s, 0);
  } else {
    Serial.printf("MQTT publish_failed seq=%lu\n", static_cast<unsigned long>(s.seq));
    vTaskDelay(pdMS_TO_TICKS(500));
  }
}

void mqttTask(void *) {
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  espClient.setTimeout(2);
  mqtt.setServer(MQTT_HOST, 1883);
  mqtt.setBufferSize(512);
  mqtt.setSocketTimeout(2);
  mqtt.setCallback(onMqttMessage);

  char bootId[17]{};
  snprintf(bootId, sizeof(bootId), "%08lx%08lx",
           static_cast<unsigned long>(esp_random()), static_cast<unsigned long>(esp_random()));

  const bool stress = (TH4_QUEUE_STRESS != 0);
  uint32_t lastAttempt = 0, lastPublish = 0;
  Serial.printf("QUEUE_STRESS=%d\n", stress ? 1 : 0);

  while (true) {
    if (WiFi.status() != WL_CONNECTED) {
      vTaskDelay(pdMS_TO_TICKS(100));
      continue;
    }
    if (!mqtt.connected()) {
      if (uint32_t(millis() - lastAttempt) >= 2000u) {
        lastAttempt = millis();
        if (mqtt.connect("sv23110186-node01", MQTT_USER, MQTT_PASSWORD)) {
          Serial.println("MQTT connected");
          mqtt.subscribe("sv23110186/node01/cmd");
        } else {
          Serial.printf("MQTT connect failed: %d\n", mqtt.state());
        }
      }
      vTaskDelay(pdMS_TO_TICKS(100));
      continue;
    }
    if (mqtt.loop() && (!stress || uint32_t(millis() - lastPublish) >= 8000u)) {
      lastPublish = millis();
      publishQueuedSample(bootId);
    }
    vTaskDelay(pdMS_TO_TICKS(10));
  }
}

}  // namespace

void setup() {
  uno_dht::safePumpOff();
  Serial.begin(115200);
  pinMode(kActuatorPin, OUTPUT);
  if (kActuatorPin == 13) pinMode(12, OUTPUT);
  if (kActuatorPin != kLedRedPin) pinMode(kLedRedPin, OUTPUT);
  writeOutputs(false);
  pinMode(kStartPin, INPUT_PULLUP);
  pinMode(kStopPin, INPUT_PULLUP);
  if (TH4_RAIN_PIN >= 0) pinMode(TH4_RAIN_PIN, INPUT);

  telemetryQueue = xQueueCreate(10, sizeof(SensorSample));
  commandQueue = xQueueCreate(8, sizeof(ControlCommand));
  latestSensorQueue = xQueueCreate(1, sizeof(SensorSample));
  statusQueue = xQueueCreate(1, sizeof(SafetyStatus));
  if (!telemetryQueue || !commandQueue || !latestSensorQueue || !statusQueue) {
    Serial.println("ERROR: Cannot create TH4 queues");
    return;
  }
  Serial.println("Queue ready: 10 samples");

  xTaskCreatePinnedToCore(safetyTask, "SafetyTask", 4096, nullptr, 2, &safetyTaskHandle, 1);
  xTaskCreatePinnedToCore(sensorTask, "SensorTask", 4096, nullptr, 1, nullptr, 1);
  xTaskCreatePinnedToCore(mqttTask, "MqttTask", 6144, nullptr, 1, nullptr, 0);
}

void loop() {
  SafetyStatus st{};
  if (xQueuePeek(statusQueue, &st, 0) == pdPASS) {
    Serial.printf("SAFETY t_ms=%lu state=%s checks=%lu max_gap_ms=%lu late=%lu reason=%s\n",
                  static_cast<unsigned long>(st.uptimeMs), th3::stateName(st.state),
                  static_cast<unsigned long>(st.checks), static_cast<unsigned long>(st.maxGapMs),
                  static_cast<unsigned long>(st.lateCount), st.reason);
  }
  vTaskDelay(pdMS_TO_TICKS(1000));
}
