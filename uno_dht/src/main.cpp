// Arduino Uno đọc DHT11 (chân D8) + Cảm biến mưa YL-83 (chân A2 / ADC-U1 trên J15)
// và làm I2C slave tại 0x08 (A4 = SDA, A5 = SCL -> nối sang ESP32 GPIO33, GPIO32).
// Khung trả về 6 byte Big-Endian: nhiệt độ x10 (int16), độ ẩm x10 (int16), ADC mưa 0..1023 (int16); lỗi = 0x7FFF.
#include <Arduino.h>
#include <DHT.h>
#include <Wire.h>

#ifndef PIN_DHT
#define PIN_DHT 8
#endif
#ifndef PIN_RAIN
#define PIN_RAIN A2  // J15 (YL-83 RAIN SENSOR) -> R78 -> ADC-U1 -> Arduino Uno A2
#endif
#define UNO_I2C_ADDR 0x08

DHT dht(PIN_DHT, DHT11);
volatile int16_t tempTenths = 0x7FFF;
volatile int16_t humTenths = 0x7FFF;
volatile int16_t rainAdc = 0x7FFF;

int16_t sampleRainAdc() {
  (void)analogRead(PIN_RAIN);  // bỏ mẫu đầu sau chuyển kênh mux ADC
  long sum = 0;
  for (uint8_t i = 0; i < 4; ++i) {
    sum += analogRead(PIN_RAIN);
  }
  return static_cast<int16_t>((sum + 2) / 4);
}

void onI2cRequest() {
  const int16_t t = tempTenths;
  const int16_t h = humTenths;
  const int16_t r = rainAdc;
  const uint8_t frame[6] = {
      static_cast<uint8_t>(static_cast<uint16_t>(t) >> 8),
      static_cast<uint8_t>(t & 0xFF),
      static_cast<uint8_t>(static_cast<uint16_t>(h) >> 8),
      static_cast<uint8_t>(h & 0xFF),
      static_cast<uint8_t>(static_cast<uint16_t>(r) >> 8),
      static_cast<uint8_t>(r & 0xFF),
  };
  Wire.write(frame, sizeof(frame));
}

void setup() {
  Serial.begin(9600);
  pinMode(PIN_RAIN, INPUT);
  dht.begin();
  rainAdc = sampleRainAdc();
  Wire.begin(UNO_I2C_ADDR);
  Wire.onRequest(onI2cRequest);
}

void loop() {
  delay(2000);
  const int16_t rAdc = sampleRainAdc();
  const float h = dht.readHumidity();
  const float t = dht.readTemperature();
  if (isnan(t) || isnan(h)) {
    noInterrupts();
    tempTenths = 0x7FFF;
    humTenths = 0x7FFF;
    rainAdc = rAdc;
    interrupts();
    Serial.print(F("DHT_ERR,RAIN_ADC:"));
    Serial.println(rAdc);
    return;
  }
  const int16_t t10 = static_cast<int16_t>(round(t * 10.0f));
  const int16_t h10 = static_cast<int16_t>(round(h * 10.0f));
  noInterrupts();
  tempTenths = t10;
  humTenths = h10;
  rainAdc = rAdc;
  interrupts();

  const int wetPct = (rAdc >= 995) ? 0 : static_cast<int>((1023L - rAdc) * 100L / 1023L);
  Serial.print(F("T:"));
  Serial.print(t, 1);
  Serial.print(F(",H:"));
  Serial.print(h, 0);
  Serial.print(F(",RAIN_ADC:"));
  Serial.print(rAdc);
  Serial.print(F(",WET:"));
  Serial.print(wetPct);
  Serial.println(F("%"));
}
