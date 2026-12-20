#pragma once

// Copy this file to secrets.h and replace the placeholders before uploading.
#define WIFI_SSID "YOUR_WIFI_SSID"
#define WIFI_PASSWORD "YOUR_WIFI_PASSWORD"
#define MQTT_HOST "YOUR_BROKER_IP"
#define MQTT_USER "YOUR_MQTT_USERNAME"
#define MQTT_PASSWORD "YOUR_MQTT_PASSWORD"

// If wired, choose the GPIO connected to the rain module's 3.3 V digital output.
// Dry is published as 0, wet as 1. Without a configured pin, rain is null.
// #define TH4_RAIN_PIN 19
// #define TH4_RAIN_ACTIVE_LOW 1
