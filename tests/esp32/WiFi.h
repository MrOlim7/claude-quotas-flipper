/* A network that is always there: the one of this computer. */
#pragma once
#include <Arduino.h>
#include <WiFiClient.h>
class WiFiGenericClass {
public:
    static int hostByName(const char* host, IPAddress& address);
};
class SimulatedWifi : public WiFiGenericClass {
public:
    void persistent(bool) {}
    void setSleep(bool) {}
    void mode(int) {}
    template <class Event> void onEvent(Event, int) {}
    void begin(const char*, const char*) { status_ = WL_CONNECTED; }
    void disconnect(bool = false) { status_ = WL_DISCONNECTED; }
    int status() { return status_; }
    IPAddress localIP() { return IPAddress(127, 0, 0, 1); }
    int RSSI() { return -60; }

private:
    int status_ = WL_DISCONNECTED;
};
extern SimulatedWifi WiFi;
