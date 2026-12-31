#pragma once
#include <Arduino.h>
#include <algorithm>
enum { WL_CONNECTED = 3, WL_DISCONNECTED = 6 };
enum { WIFI_OFF, WIFI_STA };
enum {
    WIFI_REASON_AUTH_EXPIRE = 2,
    WIFI_REASON_ASSOC_LEAVE = 8,
    WIFI_REASON_MIC_FAILURE = 14,
    WIFI_REASON_4WAY_HANDSHAKE_TIMEOUT = 15,
    WIFI_REASON_NO_AP_FOUND = 201,
    WIFI_REASON_AUTH_FAIL = 202,
    WIFI_REASON_HANDSHAKE_TIMEOUT = 204,
};
enum arduino_event_id_t { ARDUINO_EVENT_WIFI_STA_DISCONNECTED };
struct arduino_event_info_t {
    struct { uint8_t reason; } wifi_sta_disconnected;
};

class IPAddress {
public:
    IPAddress() {}
    explicit IPAddress(const uint8_t* bytes) { memcpy(bytes_, bytes, 4); }
    String toString() const {
        char text[16];
        snprintf(text, sizeof(text), "%u.%u.%u.%u", bytes_[0], bytes_[1], bytes_[2], bytes_[3]);
        return String(text);
    }

private:
    uint8_t bytes_[4] = {10, 0, 0, 7};
};

class SimulatedWifi {
public:
    void persistent(bool) {}
    void setSleep(bool) {}
    void mode(int mode) { world.radio = mode == WIFI_STA; }
    void onEvent(std::function<void(arduino_event_id_t, arduino_event_info_t)> event, int) {
        event_ = event;
    }
    void begin(const char* ssid, const char* password) {
        world.joinedSsid = ssid;
        world.joinedPassword = password;
        world.joinAt = world.now + 2000;
        const auto network = world.networks.find(ssid);
        if (network == world.networks.end()) left(WIFI_REASON_NO_AP_FOUND);
        else if (network->second != password) left(WIFI_REASON_4WAY_HANDSHAKE_TIMEOUT);
    }
    void disconnect(bool = false) {
        if (world.joinAt) left(WIFI_REASON_ASSOC_LEAVE);
        world.joinAt = 0;
    }
    int status() {
        const auto network = world.networks.find(world.joinedSsid);
        return world.radio && world.joinAt && world.now >= world.joinAt &&
                       network != world.networks.end() && network->second == world.joinedPassword ?
                   WL_CONNECTED : WL_DISCONNECTED;
    }
    int hostByName(const char* host, IPAddress&) {
        const auto& names = world.names;
        if (std::find(names.begin(), names.end(), host) != names.end()) return 1;
        world.now += 14000;
        return 0;
    }
    IPAddress localIP() { return IPAddress(); }
    int RSSI() { return -60; }

private:
    void left(uint8_t reason) {
        arduino_event_info_t info;
        info.wifi_sta_disconnected.reason = reason;
        if (event_) event_(ARDUINO_EVENT_WIFI_STA_DISCONNECTED, info);
    }
    std::function<void(arduino_event_id_t, arduino_event_info_t)> event_;
};
extern SimulatedWifi WiFi;
