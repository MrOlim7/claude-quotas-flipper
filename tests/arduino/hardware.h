/* Ports, LED and constants, the same with simulated or real framework libraries. */
#pragma once
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <deque>
#include <string>

constexpr int SERIAL_8N1 = 0;
class SerialPort {
public:
    std::deque<char> input;
    std::string output;
    void begin(int, int = 0, int = 0, int = 0) {}
    void setRxBufferSize(size_t) {}
    int available() { return (int)input.size(); }
    int read() {
        const char byte = input.front();
        input.pop_front();
        return byte;
    }
    void write(const uint8_t* data, size_t size) { output.append((const char*)data, size); }
    void println(const char* text) { output += std::string(text) + "\r\n"; }
    void __attribute__((format(printf, 2, 3))) printf(const char* format, ...) {
        char text[512];
        va_list arguments;
        va_start(arguments, format);
        vsnprintf(text, sizeof(text), format, arguments);
        va_end(arguments);
        output += text;
    }
};
extern SerialPort Serial, Serial1;

/* Status LED. */
constexpr int HIGH = 1, OUTPUT = 1, ESP_OK = 0, portMAX_DELAY = 0;
typedef void* SemaphoreHandle_t;
inline SemaphoreHandle_t xSemaphoreCreateMutex() { return nullptr; }
inline void xSemaphoreTake(SemaphoreHandle_t, int) {}
inline void xSemaphoreGive(SemaphoreHandle_t) {}
inline void digitalWrite(int, int) {}
inline void pinMode(int, int) {}
inline int ledcSetup(int, int, int) { return 1; }
inline void ledcWrite(int, int) {}
inline void ledcAttachPin(int, int) {}

/* Wi-Fi events. */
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
