#pragma once

#include <Arduino.h>
#include <Wire.h>
#include <stdint.h>

namespace uno_dht {

constexpr uint8_t kAddress = 0x08;
constexpr int kSdaPin = 33;
constexpr int kSclPin = 32;

enum class ByteOrder { BigEndian };
enum class Status { Ok, NoResponse, SensorError, OutOfRange };

struct Reading {
  Status status;
  int16_t temperatureTenths;
  int16_t humidityTenths;
  int16_t rainAdc;
  uint8_t rainPercent;
  bool rainValid;
  bool raining;
};

inline const char* statusName(Status status) {
  switch (status) {
    case Status::Ok: return "ok";
    case Status::NoResponse: return "no_response";
    case Status::SensorError: return "sensor_error";
    case Status::OutOfRange: return "out_of_range";
  }
  return "unknown";
}

// Khóa tắt máy bơm trên mô hình nhà kính ngay khi cấp nguồn (GPIO17 kích mức thấp: HIGH = tắt).
inline void safePumpOff() {
  digitalWrite(17, HIGH);
  digitalWrite(15, LOW);
  pinMode(17, OUTPUT);
  pinMode(15, OUTPUT);
}

inline bool begin() {
  if (!Wire.begin(kSdaPin, kSclPin, 100000)) return false;
  Wire.setTimeOut(50);
  return true;
}

inline void end() {
  Wire.end();
  pinMode(kSdaPin, INPUT);
  pinMode(kSclPin, INPUT);
}

inline Reading read(ByteOrder = ByteOrder::BigEndian) {
  const size_t got = Wire.requestFrom(kAddress, static_cast<size_t>(6), true);
  if (got < 4) {
    while (Wire.available()) (void)Wire.read();
    return {Status::NoResponse, 0x7FFF, 0x7FFF, -1, 0, false, false};
  }
  uint8_t b[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
  for (size_t i = 0; i < got && i < 6; ++i) {
    b[i] = static_cast<uint8_t>(Wire.read());
  }
  while (Wire.available()) (void)Wire.read();

  const int16_t t10 = static_cast<int16_t>((static_cast<uint16_t>(b[0]) << 8) | b[1]);
  const int16_t h10 = static_cast<int16_t>((static_cast<uint16_t>(b[2]) << 8) | b[3]);
  const int16_t rawRain = static_cast<int16_t>((static_cast<uint16_t>(b[4]) << 8) | b[5]);

  int16_t rAdc = -1;
  uint8_t rPct = 0;
  bool rValid = false;
  bool isRain = false;
  if (got >= 6 && rawRain >= 0 && rawRain <= 1023) {
    rValid = true;
    rAdc = rawRain;
    if (rawRain < 995) {
      int pct = static_cast<int>((1023L - rawRain) * 100L / 1023L);
      if (pct < 0) pct = 0;
      if (pct > 100) pct = 100;
      rPct = static_cast<uint8_t>(pct);
    }
    isRain = (rawRain <= 750);  // bề mặt tấm YL-83 có nước dẫn điện (độ ướt >= ~27%)
  }

  if (t10 == 0x7FFF || h10 == 0x7FFF) {
    return {Status::SensorError, 0x7FFF, 0x7FFF, rAdc, rPct, rValid, isRain};
  }
  if (t10 < -400 || t10 > 800 || h10 < 0 || h10 > 1000) {
    return {Status::OutOfRange, t10, h10, rAdc, rPct, rValid, isRain};
  }
  return {Status::Ok, t10, h10, rAdc, rPct, rValid, isRain};
}

}  // namespace uno_dht
