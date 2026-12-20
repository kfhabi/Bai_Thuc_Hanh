#pragma once
// Ngoại vi mô hình nhà kính (kế thừa từ code mẫu giảng viên):
// - LCD 16x2 I2C PCF8574 (0x27 / 0x3F) dùng chung Wire đã khởi tạo trên SDA=33, SCL=32 (không chạm GPIO21).
// - Buzzer thụ động/chủ động trên GPIO21 dùng LEDC kênh 0 phát bíp và giai điệu không chặn (millis()).

#include <Arduino.h>
#include <Wire.h>
#include <stdint.h>

namespace gh_lcd {

inline uint8_t addr = 0;
constexpr uint8_t kBl = 0x08;
constexpr uint8_t kEn = 0x04;
constexpr uint8_t kRs = 0x01;

inline void out(uint8_t v) {
  if (!addr) return;
  Wire.beginTransmission(addr);
  Wire.write(v | kBl);
  Wire.endTransmission();
}

inline void nibble(uint8_t v) {
  out(v | kEn);
  delayMicroseconds(2);
  out(v & ~kEn);
  delayMicroseconds(50);
}

inline void send(uint8_t b, uint8_t mode) {
  nibble((b & 0xF0) | mode);
  nibble(static_cast<uint8_t>((b << 4) & 0xF0) | mode);
}

inline void cmd(uint8_t c) {
  send(c, 0);
  if (c <= 2) delay(2);
}

inline void line(uint8_t row, const char *s) {
  if (!addr) return;
  cmd(0x80 | (row ? 0x40 : 0x00));
  for (int i = 0; i < 16; ++i) {
    send(*s ? static_cast<uint8_t>(*s++) : static_cast<uint8_t>(' '), kRs);
  }
}

inline bool begin() {
  const uint8_t candidates[] = {
      0x27, 0x3F, 0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26,
      0x38, 0x39, 0x3A, 0x3B, 0x3C, 0x3D, 0x3E,
  };
  addr = 0;
  for (uint8_t a : candidates) {
    Wire.beginTransmission(a);
    if (Wire.endTransmission() == 0) {
      addr = a;
      break;
    }
  }
  if (!addr) return false;
  delay(40);
  nibble(0x30);
  delay(5);
  nibble(0x30);
  delayMicroseconds(150);
  nibble(0x30);
  nibble(0x20);
  cmd(0x28);  // 4-bit, 2 dòng, font 5x8
  cmd(0x0C);  // bật hiển thị, tắt con trỏ
  cmd(0x06);  // tự dịch phải
  cmd(0x01);  // xóa màn hình
  return true;
}

}  // namespace gh_lcd

namespace gh_buzzer {

constexpr int kPin = 21;
constexpr uint8_t kChannel = 0;

struct Note {
  uint16_t freq;
  uint16_t ms;
};

constexpr Note kBeep[] = {{523, 120}, {0, 60}, {784, 180}};
constexpr Note kFaultAlarm[] = {{880, 150}, {0, 80}, {880, 150}, {0, 80}, {659, 220}};
constexpr Note kJingleBells[] = {
    {659, 220}, {659, 220}, {659, 440},
    {659, 220}, {659, 220}, {659, 440},
    {659, 220}, {784, 220}, {523, 330}, {587, 110}, {659, 700},
};

inline const Note *currentSong = nullptr;
inline int currentLen = 0;
inline int currentIdx = 0;
inline uint32_t noteEndMs = 0;
inline bool inGap = false;

inline void init() {
  ledcSetup(kChannel, 2000, 8);
  ledcAttachPin(kPin, kChannel);
  ledcWriteTone(kChannel, 0);
}

inline void stop() {
  currentSong = nullptr;
  currentLen = 0;
  currentIdx = 0;
  ledcWriteTone(kChannel, 0);
}

inline void play(const Note *notes, int len) {
  currentSong = notes;
  currentLen = len;
  currentIdx = 0;
  noteEndMs = 0;
  inGap = true;
}

inline void playBeep() { play(kBeep, sizeof(kBeep) / sizeof(kBeep[0])); }
inline void playFault() { play(kFaultAlarm, sizeof(kFaultAlarm) / sizeof(kFaultAlarm[0])); }
inline void playMelody() { play(kJingleBells, sizeof(kJingleBells) / sizeof(kJingleBells[0])); }
inline bool active() { return currentSong != nullptr; }

inline void update(uint32_t now) {
  if (!currentSong || int32_t(now - noteEndMs) < 0) return;
  if (!inGap) {
    ledcWriteTone(kChannel, 0);
    inGap = true;
    noteEndMs = now + (currentSong[currentIdx].ms / 8u + 15u);
    ++currentIdx;
    return;
  }
  if (currentIdx >= currentLen) {
    stop();
    return;
  }
  const uint16_t f = currentSong[currentIdx].freq;
  if (f > 0) ledcWriteTone(kChannel, f);
  else ledcWriteTone(kChannel, 0);
  noteEndMs = now + currentSong[currentIdx].ms;
  inGap = false;
}

}  // namespace gh_buzzer

namespace gh_pump {

// Kế thừa chuẩn từ code mẫu giảng viên (config.h / main.cpp):
// PIN_PUMP_A = 15 (giữ LOW), PIN_PUMP_B = 17 (kích mức thấp: HIGH = tắt hẳn, PWM đảo = chạy).
// Dùng kênh LEDC 2 (Timer 1 riêng biệt với kênh 0 của Buzzer).
constexpr int kPinA = 15;
constexpr int kPinB = 17;
constexpr uint8_t kChannel = 2;
constexpr uint32_t kPwmHz = 100;
constexpr uint8_t kPwmBits = 10;
constexpr uint32_t kKickMs = 300;

inline bool pwmAttached = false;
inline int targetDutyPct = 75;
inline int currentPct = 0;
inline uint32_t kickUntilMs = 0;

inline void setDutyPct(int pct) {
  if (pct >= 10 && pct <= 100) targetDutyPct = pct;
}

inline void writePct(int pct) {
  digitalWrite(kPinA, LOW);
  if (pct <= 0) {
    if (pwmAttached) {
      ledcDetachPin(kPinB);
      pwmAttached = false;
    }
    pinMode(kPinB, OUTPUT);
    digitalWrite(kPinB, HIGH);
    currentPct = 0;
    return;
  }
  if (pct > 100) pct = 100;
  const uint32_t top = (1u << kPwmBits) - 1u;
  ledcWrite(kChannel, top - (top * static_cast<uint32_t>(pct)) / 100u);
  if (!pwmAttached) {
    ledcAttachPin(kPinB, kChannel);
    pwmAttached = true;
  }
  currentPct = pct;
}

inline void init() {
  digitalWrite(kPinB, HIGH);
  digitalWrite(kPinA, LOW);
  pinMode(kPinB, OUTPUT);
  pinMode(kPinA, OUTPUT);
  ledcSetup(kChannel, kPwmHz, kPwmBits);
  writePct(0);
}

inline void update(bool shouldRun, uint32_t now) {
  if (!shouldRun) {
    if (currentPct != 0) writePct(0);
    return;
  }
  if (currentPct == 0) {
    kickUntilMs = now + kKickMs;  // Mồi 100% trong 300ms đầu để thắng ma sát tĩnh của bơm DC
  }
  const int target = (int32_t(kickUntilMs - now) > 0) ? 100 : targetDutyPct;
  if (target != currentPct) writePct(target);
}

}  // namespace gh_pump
