// TH06 (dùng chung cho TH07, TH08 TLS và TH10 node01):
// - Vòng lệnh có xác nhận (cmd_id -> FSM Bài 3 -> ack), nhớ 16 cmd_id gần nhất chống thực thi trùng.
// - Tách 3 task FreeRTOS (Sensor + LCD, Safety + Buzzer, MQTT); hỗ trợ TLS cổng 8883 qua TH6_MQTT_TLS.
// - Sơ đồ chân chuẩn theo mô hình nhà kính của giảng viên (sodo.md / config.h):
//   + PIN_LED_ARRAY = 12 (dải LED đơn sắc: chỉ sáng ở trạng thái RUNNING)
//   + PIN_LED_G     = 27 (LED xanh báo RUNNING)
//   + PIN_LED_R     = 26 (LED đỏ báo khóa an toàn FAULT)
//   + PIN_BUZZER    = 21 (Buzzer phát bíp / nhạc không chặn qua LEDC kênh 0)
//   + Uno DHT11 0x08 & LCD 16x2 0x27 chung bus I2C SDA=33, SCL=32.
#include <Arduino.h>
#include <ArduinoJson.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <Wire.h>
#include <ctype.h>
#include <esp_random.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <freertos/task.h>
#include <math.h>
#include <string.h>
#include <time.h>

#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

#include "../../../common/fsm_safety.h"
#include "../../../common/greenhouse_peripherals.h"
#include "../../../common/uno_i2c.h"
#include "start_failure_alarm.h"

#ifdef TH6_MQTT_TLS
#include <WiFiClientSecure.h>
#ifdef TH10_DISCOVER_BROKER
#include "greenhouse_broker.h"
GreenhouseBrokerClient transport;
#else
WiFiClientSecure transport;
#endif
#ifndef MQTT_PORT
#define MQTT_PORT 8883
#endif
#else
WiFiClient transport;
#ifndef MQTT_PORT
#define MQTT_PORT 1883
#endif
#endif

#ifndef TH6_ACTUATOR_PIN
#define TH6_ACTUATOR_PIN 12  // Dải LED đơn sắc trên mô hình nhà kính (PIN_LED_ARRAY = 12)
#endif
#ifndef MQTT_NTP_HOST
#define MQTT_NTP_HOST "time.google.com"
#endif

namespace {

constexpr char kDeviceId[] = "node01";
constexpr char kCmdTopic[] = "sv23110186/node01/cmd";
constexpr char kAckTopic[] = "sv23110186/node01/ack";
constexpr char kTeleTopic[] = "sv23110186/node01/telemetry";
constexpr int kLedArrayPin = 12;                // PIN_LED_ARRAY = 12: dải LED chiếu sáng riêng (0=tắt, 1=bật, 2=nháy 500ms)
constexpr int kAuxStripPin = 13;                // Giữ LOW
constexpr int kLedRedPin = 26;                  // PIN_LED_R = 26: đèn Đỏ báo khóa lỗi FAULT của FSM
constexpr int kLedGreenPin = 27;                // PIN_LED_G = 27: đèn Xanh cơ cấu chấp hành theo FSM (RUNNING)
constexpr int kStopPin = 0;                     // Nút BOOT trên ESP32 (INPUT_PULLUP)
constexpr uint32_t kBlinkMs = 500;
constexpr uint32_t kMaxSensorAgeMs = 7000;
constexpr uint32_t kMaxRunMs = 15000;
constexpr size_t kDedupSlots = 16;
constexpr uint8_t kStartFailureAlarmThreshold = 2;

enum class Action : uint8_t {
  Start,
  Stop,
  Reset,
  SetLimit,
  SetDuty,
  SetRest,
  StripOff,
  StripOn,
  StripBlink,
  Buzzer,
  Melody,
  BuzzerOff
};

struct Sample {
  uint32_t seq;
  uint32_t measuredMs;
  float temp;
  float hum;
  bool valid;
  int16_t rainAdc;
  uint8_t rainPct;
  bool rainValid;
  bool raining;
  const char *sensorStatus;
};

struct Command {
  char id[41];
  Action action;
  uint32_t runLimitMs;
  uint32_t restMs;
  uint8_t dutyPct;
};

struct Ack {
  char id[41];
  bool executed;
  bool duplicate;
  const char *reason;
  th3::State state;
};

PubSubClient mqtt(transport);
QueueHandle_t latestSample = nullptr;
QueueHandle_t latestState = nullptr;
QueueHandle_t cmdQueue = nullptr;
QueueHandle_t ackQueue = nullptr;
volatile bool mqttOnline = false;
volatile bool simFault = false;
volatile uint8_t ledArrayMode = 0;  // 0: tắt, 1: bật sáng, 2: nháy 500ms (độc lập FSM như code giảng viên)
char bootId[17] = {};

// Đầu ra FSM điều khiển máy bơm tưới (GPIO17/15, mồi 300ms + công suất đặt trước) kèm cặp đèn báo trên mạch
// (LED Xanh GPIO27 = đang bơm RUNNING, LED Đỏ GPIO26 = khóa lỗi FAULT); Dải LED (GPIO12) điều khiển độc lập.
void writeFsmOutputs(th3::State state, uint32_t now) {
  const bool isRunning = (state == th3::State::Running);
  const bool isFault = (state == th3::State::Fault);
  gh_pump::update(isRunning, now);
  digitalWrite(kLedGreenPin, isRunning ? HIGH : LOW);
  digitalWrite(kLedRedPin, isFault ? HIGH : LOW);
  digitalWrite(kAuxStripPin, LOW);
  if (ledArrayMode == 0) {
    digitalWrite(kLedArrayPin, LOW);
  } else if (ledArrayMode == 1) {
    digitalWrite(kLedArrayPin, HIGH);
  } else {
    digitalWrite(kLedArrayPin, ((now / kBlinkMs) % 2u == 0u) ? HIGH : LOW);
  }
}

bool safeCmdId(const char *id) {
  if (!id || !id[0]) return false;
  size_t len = strlen(id);
  if (len > 40) return false;
  for (size_t i = 0; i < len; ++i) {
    const char c = id[i];
    if (!(isalnum(static_cast<unsigned char>(c)) || c == '-' || c == '_' || c == '.')) return false;
  }
  return true;
}

void onMqttCommand(char *topic, byte *payload, unsigned int length) {
  if (strcmp(topic, kCmdTopic) != 0) return;
  JsonDocument doc;
  if (deserializeJson(doc, payload, length) || !doc.is<JsonObject>()) return;

  const char *dev = doc["device_id"].as<const char *>();
  const char *id = doc["cmd_id"].as<const char *>();
  const char *act = doc["cmd"].as<const char *>();
  if ((dev && strcmp(dev, kDeviceId) != 0) || !safeCmdId(id) || !act) return;

  Command cmd{};
  strncpy(cmd.id, id, sizeof(cmd.id) - 1);
  if (doc["run_limit_sec"].is<float>() || doc["run_limit_sec"].is<int>()) {
    const float sec = doc["run_limit_sec"].as<float>();
    if (isfinite(sec) && sec >= 3.0f && sec <= 300.0f) {
      cmd.runLimitMs = static_cast<uint32_t>(lroundf(sec * 1000.0f));
    }
  }
  if (doc["duty_pct"].is<float>() || doc["duty_pct"].is<int>()) {
    const int d = static_cast<int>(lroundf(doc["duty_pct"].as<float>()));
    if (d >= 10 && d <= 100) {
      cmd.dutyPct = static_cast<uint8_t>(d);
    }
  }
  if (doc["rest_sec"].is<float>() || doc["rest_sec"].is<int>()) {
    const float sec = doc["rest_sec"].as<float>();
    if (isfinite(sec) && sec >= 0.0f && sec <= 300.0f) {
      cmd.restMs = static_cast<uint32_t>(lroundf(sec * 1000.0f));
    }
  }
  if (strcmp(act, "STOP") == 0 || strcmp(act, "PUMP_OFF") == 0) cmd.action = Action::Stop;
  else if (strcmp(act, "START") == 0 || strcmp(act, "PUMP_ON") == 0) cmd.action = Action::Start;
  else if (strcmp(act, "RESET") == 0) cmd.action = Action::Reset;
  else if (strcmp(act, "SET_LIMIT") == 0) cmd.action = Action::SetLimit;
  else if (strcmp(act, "SET_DUTY") == 0) cmd.action = Action::SetDuty;
  else if (strcmp(act, "SET_REST") == 0) cmd.action = Action::SetRest;
  else if (strcmp(act, "STRIP_OFF") == 0) cmd.action = Action::StripOff;
  else if (strcmp(act, "STRIP_ON") == 0) cmd.action = Action::StripOn;
  else if (strcmp(act, "STRIP_BLINK") == 0) cmd.action = Action::StripBlink;
  else if (strcmp(act, "BUZZER") == 0) cmd.action = Action::Buzzer;
  else if (strcmp(act, "MELODY") == 0) cmd.action = Action::Melody;
  else if (strcmp(act, "BUZZER_OFF") == 0) cmd.action = Action::BuzzerOff;
  else return;

  if (xQueueSend(cmdQueue, &cmd, 0) != pdPASS) {
    th3::State st = th3::State::Stopped;
    xQueuePeek(latestState, &st, 0);
    Ack fullAck{};
    strncpy(fullAck.id, cmd.id, sizeof(fullAck.id) - 1);
    fullAck.executed = false;
    fullAck.reason = "queue_full";
    fullAck.state = st;
    xQueueSend(ackQueue, &fullAck, 0);
  }
}

// sensorTask giữ độc quyền bus I2C (SDA=33, SCL=32) để vừa đọc Uno 0x08 mỗi 3s vừa cập nhật LCD 0x27 mỗi 500ms.
void sensorTask(void *) {
  uint32_t seq = 0;
  bool busReady = uno_dht::begin();
  bool lcdReady = false;
  char shown0[17] = "";
  char shown1[17] = "";
  if (busReady) {
    lcdReady = gh_lcd::begin();
    if (lcdReady) {
      gh_lcd::line(0, "TH10 Nha Kinh   ");
      gh_lcd::line(1, "Dang khoi dong..");
      Serial.printf("LCD_READY addr=0x%02X\n", gh_lcd::addr);
    }
  }

  Sample lastRead{};
  uint32_t tickCount = 6;  // đọc mẫu đầu tiên ngay ở vòng lặp đầu
  TickType_t wake = xTaskGetTickCount();

  while (true) {
    if (!busReady) {
      busReady = uno_dht::begin();
      if (busReady && !lcdReady) lcdReady = gh_lcd::begin();
    }

    if (tickCount >= 6) {  // 6 * 500ms = 3000ms
      tickCount = 0;
      Sample s{};
      s.seq = ++seq;
      s.measuredMs = millis();
      s.sensorStatus = "bus_init_failed";
      s.rainAdc = -1;
      if (busReady) {
        const auto r = uno_dht::read();
        s.sensorStatus = uno_dht::statusName(r.status);
        s.valid = (r.status == uno_dht::Status::Ok);
        s.rainAdc = r.rainAdc;
        s.rainPct = r.rainPercent;
        s.rainValid = r.rainValid;
        s.raining = r.raining;
        if (s.valid) {
          s.temp = r.temperatureTenths / 10.0f;
          s.hum = r.humidityTenths / 10.0f;
        }
      }
      lastRead = s;
      xQueueOverwrite(latestSample, &s);
    }
    ++tickCount;

    if (busReady && !lcdReady && (seq % 5 == 0)) {
      lcdReady = gh_lcd::begin();
    }
    if (lcdReady) {
      th3::State st = th3::State::Stopped;
      xQueuePeek(latestState, &st, 0);
      char l0[17];
      char l1[17];
      char stBuf[5];
      if (st == th3::State::Running) {
        snprintf(stBuf, sizeof(stBuf), "%3d%%", gh_pump::targetDutyPct);
      } else if (st == th3::State::Fault) {
        snprintf(stBuf, sizeof(stBuf), "LOI!");
      } else if (st == th3::State::Resting) {
        snprintf(stBuf, sizeof(stBuf), "NGHI");
      } else {
        snprintf(stBuf, sizeof(stBuf), "DUNG");
      }
#ifdef TH6_MQTT_TLS
      const char *netShort = mqttOnline ? "TLS:OK" : "TLS:--";
#else
      const char *netShort = mqttOnline ? "MQTT:OK" : "MQTT:--";
#endif
      snprintf(l0, sizeof(l0), "BOM:%-4s %7s", stBuf, netShort);
      if (simFault) {
        snprintf(l1, sizeof(l1), "Cam bien:SIM_LOI");
      } else if (lastRead.valid && !isnan(lastRead.temp)) {
        if (lastRead.rainValid) {
          snprintf(l1, sizeof(l1), "T:%.1f H:%.0f %s", lastRead.temp, lastRead.hum,
                   lastRead.raining ? "MUA!" : "M:KO");
        } else {
          snprintf(l1, sizeof(l1), "T:%.1fC  H:%.0f%%", lastRead.temp, lastRead.hum);
        }
      } else {
        snprintf(l1, sizeof(l1), "Cam bien: LOI!  ");
      }
      if (strcmp(l0, shown0) != 0) {
        gh_lcd::line(0, l0);
        strncpy(shown0, l0, sizeof(shown0) - 1);
      }
      if (strcmp(l1, shown1) != 0) {
        gh_lcd::line(1, l1);
        strncpy(shown1, l1, sizeof(shown1) - 1);
      }
    }

    vTaskDelayUntil(&wake, pdMS_TO_TICKS(500));
  }
}

void safetyTask(void *) {
  th3::Controller controller(kMaxRunMs, 6000);
  const uint32_t bootMs = millis();
  bool seenValid = false;
  th6::StartFailureAlarm startFailureAlarm(kStartFailureAlarmThreshold);
  Ack seen[kDedupSlots]{};
  size_t seenIdx = 0;
  th3::State prevState = th3::State::Stopped;
  TickType_t wake = xTaskGetTickCount();
  writeFsmOutputs(th3::State::Stopped, bootMs);
  gh_buzzer::playBeep();  // Bíp ngắn báo khởi động xong giống code mẫu giảng viên

  while (true) {
    Sample s{};
    const bool haveSample = (xQueuePeek(latestSample, &s, 0) == pdPASS);
    const uint32_t now = millis();
    const bool sampleValid = !simFault && haveSample && s.valid && uint32_t(now - s.measuredMs) <= kMaxSensorAgeMs;
    seenValid = seenValid || sampleValid;
    const bool grace = !simFault && !seenValid && uint32_t(now - bootMs) < kMaxSensorAgeMs;
    const bool hwStop = (digitalRead(kStopPin) == LOW);

    // Cập nhật định kỳ FSM (tự dừng khi hết giờ 5s hoặc lỗi cảm biến kể cả khi mất mạng).
    controller.update(now, false, hwStop, sampleValid || grace, false, mqttOnline, false);
    if (hwStop) gh_buzzer::stop();

    Command cmd{};
    while (xQueueReceive(cmdQueue, &cmd, 0) == pdPASS) {
      // Kiểm tra cmd_id trùng: không thực thi lại, không đặt lại bộ đếm thời gian chạy an toàn.
      const Ack *dup = nullptr;
      for (const auto &entry : seen) {
        if (entry.id[0] && strcmp(entry.id, cmd.id) == 0) {
          dup = &entry;
          break;
        }
      }
      if (dup) {
        Ack reply = *dup;
        reply.duplicate = true;
        xQueueSend(ackQueue, &reply, 0);
        continue;
      }

      const char *rej = nullptr;
      const char *okReason = nullptr;
      if (cmd.action == Action::StripOff) {
        ledArrayMode = 0;
        okReason = "strip_off";
      } else if (cmd.action == Action::StripOn) {
        ledArrayMode = 1;
        okReason = "strip_on";
      } else if (cmd.action == Action::StripBlink) {
        ledArrayMode = 2;
        okReason = "strip_blink";
      } else if (cmd.action == Action::Buzzer) {
        gh_buzzer::playBeep();
        okReason = "buzzer_beep";
      } else if (cmd.action == Action::Melody) {
        gh_buzzer::playMelody();
        okReason = "buzzer_melody";
      } else if (cmd.action == Action::BuzzerOff) {
        gh_buzzer::stop();
        okReason = "buzzer_off";
      } else if (cmd.action == Action::SetLimit) {
        if (cmd.runLimitMs < 3000 || cmd.runLimitMs > 300000) {
          rej = "invalid_limit";
        } else {
          controller.setTimeoutMs(cmd.runLimitMs);
          okReason = "limit_updated";
        }
      } else if (cmd.action == Action::SetDuty) {
        if (cmd.dutyPct < 10 || cmd.dutyPct > 100) {
          rej = "invalid_duty";
        } else {
          gh_pump::setDutyPct(cmd.dutyPct);
          okReason = "duty_updated";
        }
      } else if (cmd.action == Action::SetRest) {
        if (cmd.restMs > 300000) {
          rej = "invalid_rest";
        } else {
          controller.setRestMs(cmd.restMs);
          okReason = "rest_updated";
        }
      } else if (cmd.action == Action::Stop) {
        gh_buzzer::stop();
        controller.update(now, false, true, sampleValid || grace, false, mqttOnline, false);
        startFailureAlarm.reset();
      } else if (hwStop) {
        rej = "stop_button_held";
      } else if (cmd.action == Action::Reset) {
        if (!sampleValid) rej = "sensor_invalid";
        else if (controller.state() != th3::State::Fault) rej = "not_in_fault";
        else {
          gh_buzzer::stop();
          controller.update(now, false, false, true, true, mqttOnline, false);
          startFailureAlarm.reset();
        }
      } else {  // Action::Start
        bool eligibleStart = false;
        if (controller.state() == th3::State::Fault) {
          rej = "fault_locked";
        } else if (controller.state() == th3::State::Resting) {
          rej = "pump_resting";
        } else if (!sampleValid) {
          rej = "sensor_invalid";
        } else if (controller.running()) {
          rej = "already_running";
        } else {
          eligibleStart = true;
          if (cmd.runLimitMs >= 3000 && cmd.runLimitMs <= 300000) {
            controller.setTimeoutMs(cmd.runLimitMs);
          }
          if (cmd.dutyPct >= 10 && cmd.dutyPct <= 100) {
            gh_pump::setDutyPct(cmd.dutyPct);
          }
          controller.update(now, true, false, true, false, mqttOnline, false);
          if (!controller.running()) {
            const char *reason = controller.reason();
            rej = reason && reason[0] ? reason : "start_not_running";
          }
        }
        if (startFailureAlarm.observeStart(eligibleStart, controller.running())) {
          gh_buzzer::playFault();
        }
      }

      writeFsmOutputs(controller.state(), now);
      Ack ack{};
      strncpy(ack.id, cmd.id, sizeof(ack.id) - 1);
      ack.executed = (rej == nullptr);
      ack.duplicate = false;
      ack.reason = rej ? rej : (okReason ? okReason : controller.reason());
      ack.state = controller.state();

      seen[seenIdx] = ack;
      seenIdx = (seenIdx + 1) % kDedupSlots;
      xQueueSend(ackQueue, &ack, 0);
    }

    const th3::State st = controller.state();
    if (st == th3::State::Fault && prevState != th3::State::Fault) {
      gh_buzzer::playFault();  // Cảnh báo âm thanh ngắn khi vừa rơi vào trạng thái khóa lỗi FAULT
    }
    prevState = st;
    writeFsmOutputs(st, now);
    gh_buzzer::update(now);
    xQueueOverwrite(latestState, &st);
    vTaskDelayUntil(&wake, pdMS_TO_TICKS(20));
  }
}

void publishPendingAck() {
  Ack ack{};
  if (xQueuePeek(ackQueue, &ack, 0) != pdPASS) return;
  JsonDocument doc;
  doc["device_id"] = kDeviceId;
  doc["cmd_id"] = ack.id;
  doc["result"] = ack.executed ? "executed" : "rejected";
  doc["duplicate"] = ack.duplicate;
  doc["reason"] = ack.reason;
  doc["state"] = th3::stateName(ack.state);
  char buf[256];
  const size_t n = serializeJson(doc, buf, sizeof(buf));
  if (mqtt.publish(kAckTopic, reinterpret_cast<const uint8_t *>(buf), n, false)) {
    Serial.printf("ACK %.*s\n", static_cast<int>(n), buf);
    xQueueReceive(ackQueue, &ack, 0);
  }
}

void publishSample(uint32_t &lastSeq) {
  Sample s{};
  th3::State st = th3::State::Stopped;
  if (xQueuePeek(latestSample, &s, 0) != pdPASS || s.seq == lastSeq) return;
  xQueuePeek(latestState, &st, 0);

  const uint32_t age = millis() - s.measuredMs;
  const bool valid = !simFault && s.valid && (age <= kMaxSensorAgeMs);
  JsonDocument doc;
  doc["device_id"] = kDeviceId;
  doc["boot_id"] = bootId;
  doc["seq"] = s.seq;
  doc["uptime"] = s.measuredMs / 1000;
  doc["uptime_unit"] = "s";
  doc["sample_age_ms"] = age;
  doc["sensor_status"] = simFault ? "sim_fault" : ((age <= kMaxSensorAgeMs) ? s.sensorStatus : "stale");
  doc["temp_unit"] = "C";
  doc["hum_unit"] = "%";
  if (valid) {
    doc["temp"] = s.temp;
    doc["hum"] = s.hum;
  } else {
    doc["temp"] = nullptr;
    doc["hum"] = nullptr;
  }
  doc["temp_valid"] = valid;
  doc["hum_valid"] = valid;
  const bool rainOk = !simFault && s.rainValid && (age <= kMaxSensorAgeMs);
  doc["rain_unit"] = "binary";
  if (rainOk) {
    doc["rain"] = s.raining ? 1 : 0;
    doc["rain_valid"] = true;
    doc["rain_pct"] = s.rainPct;
    doc["rain_adc"] = s.rainAdc;
  } else {
    doc["rain"] = nullptr;
    doc["rain_valid"] = false;
  }
  doc["state"] = th3::stateName(st);
  doc["pump"] = (st == th3::State::Running) ? 1 : 0;
  doc["pump_duty"] = gh_pump::currentPct;
  doc["pump_target_duty"] = gh_pump::targetDutyPct;
  doc["ledArray"] = ledArrayMode;
  doc["ledG"] = (st == th3::State::Running) ? 1 : 0;
  doc["ledR"] = (st == th3::State::Fault) ? 1 : 0;
  doc["buzzer"] = gh_buzzer::active() ? 1 : 0;
  doc["lcd"] = gh_lcd::addr ? 1 : 0;
  doc["rssi"] = WiFi.RSSI();

  char buf[512];
  const size_t n = serializeJson(doc, buf, sizeof(buf));
  if (mqtt.publish(kTeleTopic, reinterpret_cast<const uint8_t *>(buf), n, false)) {
    lastSeq = s.seq;
  }
}

void mqttTask(void *) {
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  configTime(0, 0, MQTT_NTP_HOST, "time.cloudflare.com", "pool.ntp.org");
#ifdef TH6_MQTT_TLS
  transport.setCACert(MQTT_CA_CERT);
#endif
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setSocketTimeout(2);
  mqtt.setKeepAlive(15);
  mqtt.setBufferSize(768);
  mqtt.setCallback(onMqttCommand);

  uint32_t lastAttempt = millis() - 2000u;
  uint32_t lastPublishedSeq = 0;
  while (true) {
    if (WiFi.status() != WL_CONNECTED) {
      mqttOnline = false;
      vTaskDelay(pdMS_TO_TICKS(100));
      continue;
    }
#ifdef TH6_MQTT_TLS
    if (time(nullptr) < 1700000000) {
      vTaskDelay(pdMS_TO_TICKS(200));
      continue;
    }
#endif
    if (!mqtt.connected()) {
      mqttOnline = false;
      if (uint32_t(millis() - lastAttempt) >= 2000u) {
        lastAttempt = millis();
        if (mqtt.connect("sv23110186-node01", MQTT_USER, MQTT_PASSWORD)) {
          mqtt.subscribe(kCmdTopic);
          mqttOnline = true;
          Serial.println("MQTT_CONNECTED");
        } else {
          Serial.printf("MQTT_CONNECT_FAILED state=%d\n", mqtt.state());
        }
      }
    } else if (mqtt.loop()) {
      publishPendingAck();
      publishSample(lastPublishedSeq);
    } else {
      mqttOnline = false;
    }
    vTaskDelay(pdMS_TO_TICKS(20));
  }
}

}  // namespace

void setup() {
  uno_dht::safePumpOff();
  gh_pump::init();
  Serial.begin(115200);
  pinMode(kLedArrayPin, OUTPUT);
  if (kLedArrayPin != kAuxStripPin) pinMode(kAuxStripPin, OUTPUT);
  pinMode(kLedRedPin, OUTPUT);
  pinMode(kLedGreenPin, OUTPUT);
  writeFsmOutputs(th3::State::Stopped, 0);
  pinMode(kStopPin, INPUT_PULLUP);
  gh_buzzer::init();

  snprintf(bootId, sizeof(bootId), "%08lx%08lx",
           static_cast<unsigned long>(esp_random()), static_cast<unsigned long>(esp_random()));

  latestSample = xQueueCreate(1, sizeof(Sample));
  latestState = xQueueCreate(1, sizeof(th3::State));
  cmdQueue = xQueueCreate(8, sizeof(Command));
  ackQueue = xQueueCreate(16, sizeof(Ack));
  if (!latestSample || !latestState || !cmdQueue || !ackQueue) {
    Serial.println("ERROR: queue allocation failed");
    return;
  }

  xTaskCreatePinnedToCore(safetyTask, "Safety", 4096, nullptr, 2, nullptr, 1);
  xTaskCreatePinnedToCore(sensorTask, "Sensor", 4096, nullptr, 1, nullptr, 1);
  xTaskCreatePinnedToCore(mqttTask, "MQTT", 6144, nullptr, 1, nullptr, 0);
}

void loop() {
  static String line;
  while (Serial.available() > 0) {
    const char c = static_cast<char>(Serial.read());
    if (c == '\n' || c == '\r') {
      line.trim();
      line.toUpperCase();
      if (line == "FAULT ON") { simFault = true; Serial.println("SIM_FAULT=1"); }
      else if (line == "FAULT OFF") { simFault = false; Serial.println("SIM_FAULT=0"); }
      line = "";
    } else if (line.length() < 32) {
      line += c;
    }
  }
  vTaskDelay(pdMS_TO_TICKS(50));
}
