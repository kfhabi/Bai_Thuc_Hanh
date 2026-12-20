// TH03: Điều khiển cơ cấu an toàn trên mô hình nhà kính (FSM DỪNG/CHẠY/LỖI, PWM, ngắt ngoài, timer phần cứng).
// - Cơ cấu chấp hành: GPIO13 (dải LED J11 qua MOSFET Q10 30N06) hoặc GPIO26 (LED đỏ D3 qua Q6 MMBT3904).
// - Cảm biến đầu vào: DHT11 đọc từ Uno I2C 0x08 mỗi 2 giây + biến trở ADC GPIO39.
// - Ngắt ngoài: Nút BOOT (GPIO0, INPUT_PULLUP), ISR chỉ tăng biến đếm volatile, chống dội 35 ms ở loop().
// - Timer phần cứng: 100 ms (80 MHz / 80 = 1 MHz, 100000 tick) đối chiếu với mốc millis() 100 ms.
#include <Arduino.h>
#include <Wire.h>
#include <stdlib.h>

#include "../../common/uno_i2c.h"
#include "../include/th3_core.h"

#ifndef TH3_ACTUATOR_PIN
#define TH3_ACTUATOR_PIN 13
#endif
#ifndef TH3_RUN_TIMEOUT_MS
#define TH3_RUN_TIMEOUT_MS 10000
#endif

namespace {

constexpr uint8_t kActuatorPin = TH3_ACTUATOR_PIN;
constexpr uint8_t kStatusLedPin = 26;  // LED_R báo trạng thái đồng thời khi điều khiển GPIO13
constexpr uint8_t kButtonPin = 0;      // Nút BOOT trên ESP32
constexpr uint8_t kAdcPin = 39;        // Biến trở RV1 trên mô hình
constexpr uint8_t kPwmChannel = 0;
constexpr uint8_t kPwmBits = 8;
constexpr uint32_t kPwmHz = 1000;
constexpr uint32_t kDebounceMs = 35;
constexpr uint32_t kSensorPollMs = 2000;
constexpr uint32_t kSensorStaleMs = 6000;
constexpr uint32_t kTimerPeriodUs = 100000;  // 100 ms

th3::Controller controller(TH3_RUN_TIMEOUT_MS);
hw_timer_t *hwTimer = nullptr;

// ISR chỉ tăng biến đếm volatile (không in Serial, không delay trong ISR).
volatile uint32_t timerTicks = 0;
volatile uint32_t rawButtonEdges = 0;

uint32_t seenTimerTicks = 0, timerHandledUs = 0, millisHandledUs = 0, lastMillisTick = 0;
uint32_t debouncedPresses = 0, btnChangedAt = 0;
bool btnRaw = false, btnStable = false;

bool pwmReady = false, timerReady = false;
bool unoDetected = false, sensorValid = true, simFault = false;
uint32_t lastSensorPollMs = 0, lastValidSensorMs = 0, lastAdcMs = 0;
bool reqStart = false, reqStop = false, reqReset = false;
bool timingLogEnabled = false, stressLoad = false;

uint8_t selectedDuty = 128;  // Mặc định 50%
int appliedDuty = -1;
String serialBuf;

void IRAM_ATTR onTimerIsr() { timerTicks = timerTicks + 1; }
void IRAM_ATTR onButtonIsr() { rawButtonEdges = rawButtonEdges + 1; }

void logEvent(const char *type, String detail) {
  detail.replace("\"", "\"\"");
  Serial.printf("%lu,%s,\"%s\"\n", static_cast<unsigned long>(millis()), type, detail.c_str());
}

void writeOutput(uint8_t duty) {
  if (pwmReady) ledcWrite(kPwmChannel, duty);
  else digitalWrite(kActuatorPin, LOW);
  if (kActuatorPin != kStatusLedPin) {
    digitalWrite(kStatusLedPin, duty > 0 ? HIGH : LOW);
  }
  if (appliedDuty != static_cast<int>(duty)) {
    appliedDuty = duty;
    logEvent("output", "duty=" + String(duty));
  }
}

void pollSensor(uint32_t now) {
  if (uint32_t(now - lastSensorPollMs) < kSensorPollMs) return;
  lastSensorPollMs = now;
  const uno_dht::Reading r = uno_dht::read();
  if (r.status == uno_dht::Status::Ok) {
    const bool wasInvalid = !unoDetected || !sensorValid;
    unoDetected = true;
    sensorValid = true;
    lastValidSensorMs = now;
    if (wasInvalid) {
      logEvent("sensor", "status=ok temp_c=" + String(r.temperatureTenths / 10.0f, 1) +
                             " rh_pct=" + String(r.humidityTenths / 10.0f, 1));
    }
  } else if (unoDetected) {
    if (sensorValid) logEvent("sensor", String("status=") + uno_dht::statusName(r.status));
    sensorValid = false;
  }
}

void serviceButton(uint32_t now) {
  const bool down = (digitalRead(kButtonPin) == LOW);
  if (down != btnRaw) {
    btnRaw = down;
    btnChangedAt = now;
  }
  if (btnStable != btnRaw && uint32_t(now - btnChangedAt) >= kDebounceMs) {
    btnStable = btnRaw;
    if (btnStable) {
      ++debouncedPresses;
      logEvent("button", "boot_gpio0_debounced_presses=" + String(debouncedPresses) +
                             " raw_falling_edges=" + String(rawButtonEdges));
    }
  }
}

void updateFsm(uint32_t now) {
  const th3::State prev = controller.state();
  const bool freshSensor = !unoDetected || (sensorValid && uint32_t(now - lastValidSensorMs) <= kSensorStaleMs);
  const bool valid = !simFault && freshSensor && pwmReady && timerReady;

  controller.update(now, reqStart && valid, reqStop, valid, reqReset && valid);
  if (reqStart && !controller.running()) {
    logEvent("start_rejected", controller.reason());
  }
  reqStart = reqStop = reqReset = false;

  writeOutput(controller.running() ? selectedDuty : 0);
  if (prev != controller.state()) {
    logEvent("state", String(th3::stateName(prev)) + "->" +
                          th3::stateName(controller.state()) + " reason=" + controller.reason());
  }
}

void printStatus() {
  logEvent("status", String("state=") + th3::stateName(controller.state()) +
                         " reason=" + controller.reason() +
                         " pin=" + String(kActuatorPin) +
                         " duty=" + String(appliedDuty) +
                         " selected=" + String(selectedDuty) +
                         " uno_detected=" + String(unoDetected) +
                         " sensor_valid=" + String(sensorValid && !simFault) +
                         " boot_falling_edges=" + String(rawButtonEdges) +
                         " boot_debounced_presses=" + String(debouncedPresses) +
                         " timer_ticks=" + String(timerTicks) +
                         " load=" + String(stressLoad) +
                         " timeout_ms=" + String(TH3_RUN_TIMEOUT_MS));
}

// Thí nghiệm CPU bận 5s đọc I2C liên tục khi tải đang DỪNG: kiểm chứng ISR ngắt ngoài vẫn đếm được nút nhấn.
void runCpuBusyTest() {
  if (controller.running()) {
    logEvent("busy_test", "skipped_while_running");
    return;
  }
  const uint32_t edgesBefore = rawButtonEdges;
  const uint32_t t0 = millis();
  uint32_t reads = 0;
  while (uint32_t(millis() - t0) < 5000u) {
    (void)uno_dht::read();
    ++reads;
  }
  logEvent("busy_test", "duration_ms=5000 i2c_reads=" + String(reads) +
                            " raw_edges_captured=" + String(rawButtonEdges - edgesBefore));
}

void handleCommand(String line) {
  line.trim();
  line.toUpperCase();
  if (!line.length()) return;

  if (line == "HELP") {
    logEvent("help", "STATUS | START | STOP | RESET | PWM 0..100 | FAULT ON|OFF | LOAD OFF|ON | TIMER OFF | BUSY");
  } else if (line == "STATUS") {
    printStatus();
  } else if (line == "START") {
    reqStart = true;
  } else if (line == "STOP") {
    writeOutput(0);
    reqStop = true;
  } else if (line == "RESET") {
    reqReset = true;
  } else if (line == "FAULT ON") {
    writeOutput(0);
    simFault = true;
    logEvent("input", "invalid simulated_fault");
  } else if (line == "FAULT OFF") {
    simFault = false;
    logEvent("input", "valid reset_required");
  } else if (line.startsWith("PWM ")) {
    char *end = nullptr;
    const char *num = line.c_str() + 4;
    const unsigned long pct = strtoul(num, &end, 10);
    if (*num < '0' || *num > '9' || *end != '\0' || pct > 100) {
      if (controller.running()) { simFault = true; writeOutput(0); }
      logEvent("command", "invalid_pwm_percent");
    } else {
      selectedDuty = static_cast<uint8_t>((pct * 255 + 50) / 100);
      logEvent("pwm", "selected_duty=" + String(selectedDuty) + " selected_percent=" + String(pct));
    }
  } else if (line == "LOAD OFF" || line == "LOAD ON") {
    stressLoad = (line == "LOAD ON");
    timingLogEnabled = true;
    seenTimerTicks = timerTicks;
    timerHandledUs = millisHandledUs = micros();
    lastMillisTick = millis();
    logEvent("load", stressLoad ? "on bounded_busy_work_us=3000_per_loop" : "off");
  } else if (line == "TIMER OFF") {
    timingLogEnabled = false;
    stressLoad = false;
    logEvent("timer_log", "off");
  } else if (line == "BUSY") {
    runCpuBusyTest();
  } else {
    // Đề TH03 Ca 3: lệnh sai định dạng khi đang CHẠY phải đưa về LỖI và tắt tải ngay.
    if (controller.running()) {
      simFault = true;
      writeOutput(0);
      logEvent("input", "invalid malformed_command");
    }
    logEvent("command", "unknown_use_HELP");
  }
  updateFsm(millis());
}

void serviceSerial() {
  while (Serial.available() > 0) {
    const char ch = static_cast<char>(Serial.read());
    if (ch == '\n' || ch == '\r') {
      if (serialBuf.length()) handleCommand(serialBuf);
      serialBuf = "";
    } else if (serialBuf.length() < 64) {
      serialBuf += ch;
    }
  }
}

void serviceTimingAndLoad(uint32_t now) {
  if (timingLogEnabled) {
    const uint32_t ticks = timerTicks;
    if (ticks != seenTimerTicks) {
      const uint32_t nowUs = micros();
      const uint32_t pending = ticks - seenTimerTicks;
      logEvent("timer", "ticks=" + String(ticks) + " pending=" + String(pending) +
                            " loop_dt_us=" + String(uint32_t(nowUs - timerHandledUs)) +
                            " nominal_tick_us=" + String(kTimerPeriodUs) +
                            " load=" + String(stressLoad));
      seenTimerTicks = ticks;
      timerHandledUs = nowUs;
    }
    if (uint32_t(now - lastMillisTick) >= 100u) {
      const uint32_t nowUs = micros();
      logEvent("millis", "loop_dt_us=" + String(uint32_t(nowUs - millisHandledUs)) +
                             " target_us=100000 load=" + String(stressLoad));
      lastMillisTick = now;
      millisHandledUs = nowUs;
    }
  }
  if (stressLoad) {
    if (uint32_t(now - lastAdcMs) >= 2000u) {
      lastAdcMs = now;
      const int raw = analogRead(kAdcPin);
      logEvent("adc", "gpio=39 adc_raw=" + String(raw) +
                          " adc_percent=" + String(raw * 100.0f / 4095.0f, 2));
    }
    const uint32_t t0 = micros();
    while (uint32_t(micros() - t0) < 3000u) { asm volatile("nop"); }
  }
}

}  // namespace

void setup() {
  // Đưa đầu ra và máy bơm nhà kính về trạng thái an toàn (tắt) ngay khi cấp nguồn.
  uno_dht::safePumpOff();
  pinMode(kActuatorPin, OUTPUT);
  digitalWrite(kActuatorPin, LOW);
  if (kActuatorPin == 13) {
    pinMode(12, OUTPUT);
    digitalWrite(12, LOW);
  }
  if (kActuatorPin != kStatusLedPin) {
    pinMode(kStatusLedPin, OUTPUT);
    digitalWrite(kStatusLedPin, LOW);
  }
  pwmReady = ledcSetup(kPwmChannel, kPwmHz, kPwmBits) > 0;
  if (pwmReady) {
    ledcWrite(kPwmChannel, 0);
    ledcAttachPin(kActuatorPin, kPwmChannel);
    if (kActuatorPin == 13) ledcAttachPin(12, kPwmChannel);
  }

  Serial.begin(115200);
  Serial.println("t_ms,type,detail");
  writeOutput(0);

  pinMode(kButtonPin, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(kButtonPin), onButtonIsr, FALLING);
  pinMode(kAdcPin, INPUT);
  analogReadResolution(12);
  analogSetPinAttenuation(kAdcPin, ADC_11db);

  if (uno_dht::begin()) {
    Wire.beginTransmission(uno_dht::kAddress);
    unoDetected = (Wire.endTransmission() == 0);
    if (unoDetected) {
      const uno_dht::Reading r = uno_dht::read();
      sensorValid = (r.status == uno_dht::Status::Ok);
      if (sensorValid) lastValidSensorMs = millis();
    }
  }

  logEvent("boot", String("TH03 greenhouse; actuator_gpio=") + String(kActuatorPin) +
                       " uno_0x08=" + (unoDetected ? "online" : "bench_mode") +
                       " state=STOPPED");

  hwTimer = timerBegin(0, 80, true);
  if (hwTimer) {
    timerAttachInterrupt(hwTimer, &onTimerIsr, true);
    timerAlarmWrite(hwTimer, kTimerPeriodUs, true);
    timerAlarmEnable(hwTimer);
    timerReady = true;
    logEvent("timer_config", "apb_hz=" + String(getApbFrequency()) +
                                 " divider=80 alarm_ticks=100000 nominal_us=100000");
  } else {
    logEvent("timer_config", "failed start_locked");
  }

  updateFsm(millis());
  printStatus();
}

void loop() {
  const uint32_t now = millis();
  pollSensor(now);
  serviceButton(now);
  serviceSerial();
  updateFsm(millis());
  serviceTimingAndLoad(millis());
}
