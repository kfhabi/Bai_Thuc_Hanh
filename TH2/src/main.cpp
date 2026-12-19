// TH02: Đọc DHT11 trên mô hình nhà kính (qua Uno I2C 0x08), biến trở ADC GPIO39 và LCD I2C 0x27.
// So sánh 2 bản lập lịch khác nhau duy nhất ở cách chờ: millis() (không chặn) vs delay(2000) (chặn).
#include <Arduino.h>
#include <Wire.h>
#include <esp_system.h>
#include <hd44780.h>
#include <hd44780ioClass/hd44780_I2Cexp.h>

#include "th2_core.h"
#include "uno_dht_i2c.h"

namespace {

constexpr uint8_t kAdcPin = 39;       // Biến trở RV1 -> ADC_IN -> GPIO39 (Farm House sheet 4)
constexpr uint8_t kButtonPin = 0;     // Nút BOOT trên ESP32 (nhấn = LOW)
constexpr uint32_t kPeriodMs = 2000;  // Chu kỳ lấy mẫu 2000 ms (>= 1000 ms theo datasheet DHT11)
constexpr uint32_t kDebounceMs = 35;
constexpr uint32_t kMaxSamples = 300;

#ifdef TH2_USE_DELAY
constexpr const char *kMode = "delay";
#else
constexpr const char *kMode = "millis";
#endif

hd44780_I2Cexp lcd;
th2::MovingAverage5 tempMa5, humMa5;
th2::DebouncedButton button(kDebounceMs);

char bootId[12] = {};
char sessionId[16] = {};
uint32_t seqNo = 0, validCount = 0, errorCount = 0, eventId = 1;
uint32_t lastSampleMs = 0, nextDueMs = 0;
bool recording = true, lcdReady = false, showFilteredLcd = false;

String fmtFloat(float v) { return isfinite(v) ? String(v, 2) : String(); }

void logEvent(const char *type, const String &detail) {
  String safe = detail;
  safe.replace("\"", "\"\"");
  Serial.printf("#EVENT,%s,%s,%s,%lu,%lu,\"%s\",\"%s\"\n",
                bootId, sessionId, kMode,
                static_cast<unsigned long>(eventId++),
                static_cast<unsigned long>(millis()),
                type, safe.c_str());
}

void writeLcdLine(uint8_t row, const String &text) {
  if (!lcdReady) return;
  lcd.setCursor(0, row);
  for (uint8_t i = 0; i < 16; ++i) lcd.write(i < text.length() ? text[i] : ' ');
}

void initI2cAndLcd() {
  if (!uno_dht::begin()) {
    logEvent("i2c_scan", "bus_init_failed");
    return;
  }
  String found;
  for (uint8_t addr = 0x08; addr <= 0x77; ++addr) {
    Wire.beginTransmission(addr);
    if (Wire.endTransmission() == 0) {
      char hex[6];
      snprintf(hex, sizeof(hex), "0x%02X", addr);
      if (found.length()) found += ' ';
      found += hex;
      Serial.printf("#I2C,%s,ACK\n", hex);
    }
  }
  logEvent("i2c_scan", "SDA=33 SCL=32 addresses=" + (found.length() ? found : String("none")));

  if (found.indexOf("0x27") >= 0 || found.indexOf("0x3F") >= 0) {
    lcdReady = (lcd.begin(16, 2) == 0);
    if (lcdReady) {
      lcd.backlight();
      writeLcdLine(0, String("TH02 ") + kMode);
      writeLcdLine(1, "Waiting DHT11...");
    }
  }
}

// Khác biệt duy nhất giữa 2 bản: delay() đứng yên chờ 2000 ms, còn millis() kiểm tra mốc thời gian.
bool sampleReady(uint32_t now) {
#ifdef TH2_USE_DELAY
  (void)now;
  delay(kPeriodMs);
  return true;
#else
  if (uint32_t(now - nextDueMs) < kPeriodMs) return false;
  nextDueMs += kPeriodMs;
  if (uint32_t(now - nextDueMs) >= kPeriodMs) nextDueMs = now;
  return true;
#endif
}

void serviceInputs() {
  if (button.update(digitalRead(kButtonPin) == LOW, millis())) {
    showFilteredLcd = !showFilteredLcd;
    logEvent("button", String("lcd_page=") + (showFilteredLcd ? "ma5" : "raw"));
  }
  while (Serial.available() > 0) {
    if (Serial.read() == '?') {
      Serial.printf("#PONG,%lu\n", static_cast<unsigned long>(millis()));
    }
  }
}

void takeSample() {
  const uint32_t started = millis();
  const uint32_t dtMs = seqNo ? uint32_t(started - lastSampleMs) : 0;
  lastSampleMs = started;
  ++seqNo;

  const uint16_t adcRaw = analogRead(kAdcPin);
  const float adcPct = adcRaw * 100.0f / 4095.0f;
  const uint32_t adcMv = analogReadMilliVolts(kAdcPin);

  const uno_dht::Reading dht = uno_dht::read();
  const bool valid = (dht.status == uno_dht::Status::Ok);
  float temp = NAN, hum = NAN, tMa5 = NAN, hMa5 = NAN;
  const char *err = "";

  if (valid) {
    ++validCount;
    temp = dht.temperatureTenths / 10.0f;
    hum = dht.humidityTenths / 10.0f;
    tempMa5.add(temp);
    humMa5.add(hum);
    tMa5 = tempMa5.value();
    hMa5 = humMa5.value();
  } else {
    ++errorCount;
    err = uno_dht::statusName(dht.status);
    logEvent("sensor_error", "seq=" + String(seqNo) + " " + err);
  }

  const uint32_t readMs = millis() - started;
  Serial.printf("%s,%s,%s,%lu,%lu,%lu,%s,%s,%d,%s,%u,%.2f,%lu,%s,%s,%lu\n",
                bootId, sessionId, kMode,
                static_cast<unsigned long>(seqNo),
                static_cast<unsigned long>(started),
                static_cast<unsigned long>(dtMs),
                fmtFloat(temp).c_str(), fmtFloat(hum).c_str(),
                valid ? 1 : 0, err,
                adcRaw, adcPct, static_cast<unsigned long>(adcMv),
                fmtFloat(tMa5).c_str(), fmtFloat(hMa5).c_str(),
                static_cast<unsigned long>(readMs));

  if (lcdReady) {
    if (!valid) {
      writeLcdLine(0, "DHT11 ERR: " + String(err));
      writeLcdLine(1, "ADC:" + String(adcRaw) + " #" + String(seqNo));
    } else if (!showFilteredLcd) {
      writeLcdLine(0, "T:" + String(temp, 1) + "C H:" + String(hum, 0) + "%");
      writeLcdLine(1, "ADC:" + String(adcRaw) + " #" + String(seqNo));
    } else {
      writeLcdLine(0, "MA5 T:" + (isfinite(tMa5) ? String(tMa5, 1) + "C" : String("--")));
      writeLcdLine(1, "H:" + (isfinite(hMa5) ? String(hMa5, 1) + "%" : String("--")) +
                          " A:" + String(adcPct, 0) + "%");
    }
  }

  if (seqNo >= kMaxSamples) {
    logEvent("finished", "samples=" + String(seqNo) + " valid=" + String(validCount) +
                             " errors=" + String(errorCount));
    recording = false;
  }
}

}  // namespace

void setup() {
  uno_dht::safePumpOff();
  Serial.begin(115200);
  pinMode(kAdcPin, INPUT);
  analogReadResolution(12);
  analogSetPinAttenuation(kAdcPin, ADC_11db);
  pinMode(kButtonPin, INPUT_PULLUP);

  snprintf(bootId, sizeof(bootId), "%08lx", static_cast<unsigned long>(esp_random()));
  snprintf(sessionId, sizeof(sessionId), "%s-1", bootId);

  Serial.println("boot_id,session_id,mode,seq,t_ms,dt_ms,temp_c,rh_pct,valid,error,"
                 "adc_raw,adc_percent,adc_mv,temp_ma5,rh_ma5,read_ms");
  logEvent("session", String("TH02 greenhouse; Uno=0x08; ADC=GPIO39; mode=") + kMode);
  initI2cAndLcd();
  Serial.printf("#READY,TH02,%s,period_ms=%lu,max_samples=%lu\n",
                kMode, static_cast<unsigned long>(kPeriodMs),
                static_cast<unsigned long>(kMaxSamples));
  nextDueMs = millis();
}

void loop() {
  serviceInputs();
  if (recording && sampleReady(millis())) {
    takeSample();
  }
}
