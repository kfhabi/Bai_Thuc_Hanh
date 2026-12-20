#pragma once

// Sao chep thanh secrets.h trong cung thu muc include/node02/ truoc khi nap.
// Dung dung DNS hostname/IP da ghi trong SAN khi chay TH10/broker/provision.py.
#define WIFI_SSID ""
#define WIFI_PASSWORD ""
#define MQTT_HOST ""
#define MQTT_PORT 8883
#define MQTT_USERNAME "node02"
#define MQTT_PASSWORD ""
// Dan toan bo noi dung TH10/broker/private/ca.crt vao ben trong R"PEM(...)PEM"
static const char MQTT_CA_CERT[] = R"PEM()PEM";
#define TH9_NTP_SERVER "time.google.com"
