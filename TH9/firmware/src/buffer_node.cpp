// TH09 (buffer_node): Node đo có bộ đệm RAM hữu hạn (64 mẫu), LWT offline và gửi bù sau mất mạng 120s.
// Giữ nguyên định danh (device_id, boot_id, seq) để đối chiếu mất/trùng với TH5/ingest_service.py.
#include <Arduino.h>
#include <ArduinoJson.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <esp_random.h>
#include <math.h>
#include <time.h>

#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

#ifdef TH9_UNO_SENSOR
#include <Wire.h>
#include "../../../common/uno_i2c.h"
#else
#include <DHT.h>
#endif

namespace {

constexpr char kDeviceId[] = "node02";
constexpr char kTeleTopic[] = "sv23110186/node02/telemetry";
constexpr char kStatusTopic[] = "sv23110186/node02/status";
constexpr char kClientId[] = "sv23110186-th9-node02";
constexpr char kLwtPayload[] = R"({"online":false,"reason":"lwt"})";
constexpr uint32_t kSamplePeriodMs = 3000;
constexpr uint32_t kOutageMs = 120000;
constexpr size_t kBufferCap = 64;

struct Sample {
  uint32_t seq;
  uint32_t uptimeMs;
  float temp;
  float hum;
};

WiFiClientSecure net;
PubSubClient mqtt(net);
#ifdef TH9_UNO_SENSOR
bool busReady = false;
#else
DHT dht(14, DHT11);
#endif

Sample ring[kBufferCap];
size_t head = 0, used = 0;
uint32_t seqNo = 0, lastSampleMs = 0, lastTryMs = 0, netStartedMs = 0, outageStartMs = 0;
bool forcedOffline = false;
char bootId[17] = {};

void takeSample(uint32_t now) {
  Sample s{++seqNo, now, NAN, NAN};
#ifdef TH9_UNO_SENSOR
  if (!busReady) busReady = uno_dht::begin();
  if (busReady) {
    const auto r = uno_dht::read();
    if (r.status == uno_dht::Status::Ok) {
      s.temp = r.temperatureTenths / 10.0f;
      s.hum = r.humidityTenths / 10.0f;
    }
  }
#else
  s.temp = dht.readTemperature();
  s.hum = dht.readHumidity();
#endif
  // Chính sách khi đầy: bỏ mẫu mới, giữ nguyên các mẫu cũ theo đúng thứ tự FIFO.
  const bool queued = (used < kBufferCap);
  if (queued) {
    ring[(head + used) % kBufferCap] = s;
    ++used;
  }
  Serial.printf("TH9 {\"event\":\"sample\",\"device_id\":\"%s\",\"boot_id\":\"%s\","
                "\"seq\":%lu,\"uptime_ms\":%lu,\"buffered\":%s}\n",
                kDeviceId, bootId, static_cast<unsigned long>(s.seq),
                static_cast<unsigned long>(now), queued ? "true" : "false");
}

void checkOutageCommand(uint32_t now) {
  while (Serial.available() > 0) {
    if (Serial.read() == 'o' && !forcedOffline && mqtt.connected()) {
      outageStartMs = millis();
      forcedOffline = true;
      // Ngắt đột ngột không gửi gói MQTT DISCONNECT để broker phát hiện qua keepalive và bắn LWT.
      net.stop();
      WiFi.disconnect(true, false);
      Serial.printf("TH9 {\"event\":\"outage_start\",\"device_id\":\"%s\",\"boot_id\":\"%s\","
                    "\"uptime_ms\":%lu,\"first_seq\":%lu}\n",
                    kDeviceId, bootId, static_cast<unsigned long>(outageStartMs),
                    static_cast<unsigned long>(seqNo + 1));
      return;
    }
  }
  if (forcedOffline && uint32_t(now - outageStartMs) >= kOutageMs) {
    Serial.printf("TH9 {\"event\":\"outage_end\",\"device_id\":\"%s\",\"boot_id\":\"%s\","
                  "\"uptime_ms\":%lu,\"last_seq\":%lu}\n",
                  kDeviceId, bootId, static_cast<unsigned long>(now),
                  static_cast<unsigned long>(seqNo));
    forcedOffline = false;
    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    netStartedMs = millis();
    lastTryMs = 0;
  }
}

void maintainMqtt(uint32_t now) {
  if (forcedOffline || WiFi.status() != WL_CONNECTED || time(nullptr) < 1700000000) return;
  if (!mqtt.connected()) {
    if (lastTryMs && uint32_t(now - lastTryMs) < 2000u) return;
    lastTryMs = now;
    if (mqtt.connect(kClientId, MQTT_USERNAME, MQTT_PASSWORD, kStatusTopic, 1, true, kLwtPayload)) {
      mqtt.publish(kStatusTopic, R"({"online":true})", true);
      Serial.printf("TH9 {\"event\":\"online\",\"boot_id\":\"%s\",\"reconnect_ms\":%lu}\n",
                    bootId, static_cast<unsigned long>(millis() - netStartedMs));
    }
    return;
  }
  mqtt.loop();

  // Gửi tối đa 5 bản ghi từ đầu hàng đợi mỗi vòng lặp để xả bộ đệm tuần tự.
  for (int i = 0; i < 5 && used > 0; ++i) {
    const Sample &s = ring[head];
    JsonDocument doc;
    doc["device_id"] = kDeviceId;
    doc["boot_id"] = bootId;
    doc["seq"] = s.seq;
    doc["uptime"] = s.uptimeMs / 1000;
    doc["temp_unit"] = "C";
    doc["hum_unit"] = "%";
    const bool tOk = isfinite(s.temp), hOk = isfinite(s.hum);
    doc["temp_valid"] = tOk;
    doc["hum_valid"] = hOk;
    if (tOk) doc["temp"] = s.temp; else doc["temp"] = nullptr;
    if (hOk) doc["hum"] = s.hum; else doc["hum"] = nullptr;

    char buf[320];
    const size_t n = serializeJson(doc, buf, sizeof(buf));
    if (!mqtt.publish(kTeleTopic, reinterpret_cast<const uint8_t *>(buf), n, false)) break;
    Serial.printf("TH9 {\"event\":\"puback\",\"boot_id\":\"%s\",\"seq\":%lu}\n",
                  bootId, static_cast<unsigned long>(s.seq));
    head = (head + 1) % kBufferCap;
    --used;
  }
}

}  // namespace

void setup() {
  digitalWrite(17, HIGH);
  digitalWrite(15, LOW);
  pinMode(17, OUTPUT);
  pinMode(15, OUTPUT);
  Serial.begin(115200);
  if (MQTT_HOST[0] == '\0' || MQTT_PASSWORD[0] == '\0' || MQTT_CA_CERT[0] == '\0') {
    Serial.println("Configure WIFI/MQTT/CA in secrets.h before running.");
    return;
  }
#ifdef TH9_UNO_SENSOR
  busReady = uno_dht::begin();
#else
  dht.begin();
#endif
  snprintf(bootId, sizeof(bootId), "%08lx%08lx",
           static_cast<unsigned long>(esp_random()), static_cast<unsigned long>(esp_random()));

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  netStartedMs = millis();
  configTime(0, 0, TH9_NTP_SERVER, "time.cloudflare.com", "pool.ntp.org");

  net.setCACert(MQTT_CA_CERT);
  net.setTimeout(3);
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setKeepAlive(15);
  mqtt.setBufferSize(512);
  Serial.println("TH9: send 'o' over Serial once online to test 120s Wi-Fi outage.");
}

void loop() {
  const uint32_t now = millis();
  checkOutageCommand(now);
  if (uint32_t(now - lastSampleMs) >= kSamplePeriodMs) {
    lastSampleMs = now;
    takeSample(now);
  }
  maintainMqtt(now);
  delay(10);
}
