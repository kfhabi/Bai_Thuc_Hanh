#pragma once

#include <ESPmDNS.h>
#include <WiFiClientSecure.h>

class GreenhouseBrokerClient : public WiFiClientSecure {
 public:
  using WiFiClientSecure::connect;

  int connect(const char *certificateHost, uint16_t port) override {
    if (!mdnsReady) mdnsReady = MDNS.begin("th10-node01-23110186");
    if (mdnsReady) {
      const IPAddress address = MDNS.queryHost("th10-broker-23110186", 1000);
      // Discovery supplies only the network address. TLS still authenticates
      // the original broker name against the CA provisioned on this board.
      if (address != IPAddress() &&
          WiFiClientSecure::connect(address, port, certificateHost, MQTT_CA_CERT, nullptr, nullptr)) {
        return 1;
      }
    }
    return WiFiClientSecure::connect(certificateHost, port);
  }

 private:
  bool mdnsReady = false;
};
