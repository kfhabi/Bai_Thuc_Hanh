// TH09 (deep_sleep_node): Node CHỈ ĐO (node02), chu kỳ thức -> đọc -> gửi MQTT TLS -> ngủ sâu 20s.
// Node giữ cơ cấu điều khiển an toàn (node01) luôn thức; chỉ node chỉ đo mới được phép ngủ sâu.
#include <Arduino.h>
#include <ArduinoJson.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <driver/gpio.h>
#include <esp_random.h>
#include <esp_sleep.h>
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
constexpr uint64_t kSleepSeconds = 20;

// Bộ nhớ RTC giữ nguyên giá trị qua giấc ngủ sâu; biến RAM thường luôn về 0 sau mỗi lần thức.
RTC_DATA_ATTR uint32_t rtcCycle = 0;
RTC_DATA_ATTR uint32_t rtcSeq = 0;
RTC_DATA_ATTR char rtcBootId[17] = {};
uint32_t ramSeq = 0;

#ifndef TH9_UNO_SENSOR
DHT dht(14, DHT11);
#endif

const char *wakeReasonText(esp_sleep_wakeup_cause_t cause) {
  if (cause == ESP_SLEEP_WAKEUP_TIMER) return "timer";
  if (cause == ESP_SLEEP_WAKEUP_EXT0) return "ext0_gpio0";
  if (cause == ESP_SLEEP_WAKEUP_UNDEFINED) return "boot";
  return "other";
}

void enterDeepSleep(uint32_t startedMs, bool sentOk) {
  Serial.printf("TH9 {\"event\":\"sleep\",\"boot_id\":\"%s\",\"rtc_cycle\":%lu,"
                "\"awake_ms\":%lu,\"next_sleep_s\":%lu,\"sent\":%s}\n",
                rtcBootId, static_cast<unsigned long>(rtcCycle),
                static_cast<unsigned long>(millis() - startedMs),
                static_cast<unsigned long>(kSleepSeconds), sentOk ? "true" : "false");
  Serial.flush();
  digitalWrite(17, HIGH);
  digitalWrite(15, LOW);
  gpio_hold_en(GPIO_NUM_17);
  gpio_hold_en(GPIO_NUM_15);
  gpio_deep_sleep_hold_en();
  esp_sleep_enable_timer_wakeup(kSleepSeconds * 1000000ULL);
  esp_sleep_enable_ext0_wakeup(GPIO_NUM_0, 0);  // Cho phép đánh thức sớm bằng nút BOOT
  esp_deep_sleep_start();
}

}  // namespace

void setup() {
  digitalWrite(17, HIGH);
  digitalWrite(15, LOW);
  pinMode(17, OUTPUT);
  pinMode(15, OUTPUT);
  gpio_hold_dis(GPIO_NUM_17);
  gpio_hold_dis(GPIO_NUM_15);
  gpio_deep_sleep_hold_dis();
  const uint32_t t0 = millis();
  Serial.begin(115200);
  if (MQTT_HOST[0] == '\0' || MQTT_PASSWORD[0] == '\0' || MQTT_CA_CERT[0] == '\0') {
    Serial.println("Configure WIFI/MQTT/CA in secrets.h before running.");
    return;
  }

  const auto cause = esp_sleep_get_wakeup_cause();
  if (cause == ESP_SLEEP_WAKEUP_UNDEFINED || rtcBootId[0] == '\0') {
    rtcCycle = 0;
    rtcSeq = 0;
    snprintf(rtcBootId, sizeof(rtcBootId), "%08lx%08lx",
             static_cast<unsigned long>(esp_random()), static_cast<unsigned long>(esp_random()));
  }
  ++rtcCycle;
  const uint32_t seq = ++rtcSeq;

  Serial.printf("TH9 {\"event\":\"wake\",\"boot_id\":\"%s\",\"rtc_cycle\":%lu,"
                "\"wake_reason\":\"%s\",\"rtc_seq\":%lu,\"ram_seq\":%lu}\n",
                rtcBootId, static_cast<unsigned long>(rtcCycle),
                wakeReasonText(cause), static_cast<unsigned long>(seq),
                static_cast<unsigned long>(ramSeq));
  ++ramSeq;  // Sẽ mất và quay lại 0 ở chu kỳ thức tiếp theo.

#ifdef TH9_UNO_SENSOR
  bool busReady = uno_dht::begin();
#else
  dht.begin();
#endif
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED && uint32_t(millis() - t0) < 10000u) delay(50);
  if (WiFi.status() != WL_CONNECTED) enterDeepSleep(t0, false);

  configTime(0, 0, TH9_NTP_SERVER, "time.cloudflare.com", "pool.ntp.org");
  while (time(nullptr) < 1700000000 && uint32_t(millis() - t0) < 15000u) delay(100);
  float hum = NAN, temp = NAN;
#ifdef TH9_UNO_SENSOR
  if (!busReady) busReady = uno_dht::begin();
  if (busReady) {
    for (int attempt = 0; attempt < 3; ++attempt) {
      const auto r = uno_dht::read();
      if (r.status == uno_dht::Status::Ok) {
        temp = r.temperatureTenths / 10.0f;
        hum = r.humidityTenths / 10.0f;
        break;
      }
      delay(100);
    }
  }
#else
  hum = dht.readHumidity();
  temp = dht.readTemperature();
#endif

  WiFiClientSecure net;
  net.setCACert(MQTT_CA_CERT);
  net.setTimeout(3);
  PubSubClient mqtt(net);
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setBufferSize(512);

  bool sent = false;
  if (mqtt.connect("sv23110186-th9-sleep", MQTT_USERNAME, MQTT_PASSWORD)) {
    Serial.printf("TH9 {\"event\":\"online\",\"boot_id\":\"%s\",\"reconnect_ms\":%lu}\n",
                  rtcBootId, static_cast<unsigned long>(millis() - t0));
    JsonDocument doc;
    doc["device_id"] = kDeviceId;
    doc["boot_id"] = rtcBootId;
    doc["seq"] = seq;
    doc["uptime"] = millis() / 1000;
    doc["temp_unit"] = "C";
    doc["hum_unit"] = "%";
    const bool tOk = isfinite(temp), hOk = isfinite(hum);
    doc["temp_valid"] = tOk;
    doc["hum_valid"] = hOk;
    if (tOk) doc["temp"] = temp; else doc["temp"] = nullptr;
    if (hOk) doc["hum"] = hum; else doc["hum"] = nullptr;

    char buf[320];
    const size_t n = serializeJson(doc, buf, sizeof(buf));
    sent = mqtt.publish(kTeleTopic, reinterpret_cast<const uint8_t *>(buf), n, false);
    mqtt.publish(kStatusTopic, R"({"online":false,"reason":"sleep"})", true);
    mqtt.loop();
    delay(100);
    mqtt.disconnect();
  }
  enterDeepSleep(t0, sent);
}

void loop() {}
