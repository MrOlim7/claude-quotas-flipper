/* The part of Arduino and ESP-IDF used by devboard/src/main.cpp, simulated on a computer. */
#pragma once
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <deque>
#include <functional>
#include <map>
#include <string>
#include <time.h>
#include <vector>

/* The world around the board. The tests change it and look at it. */
struct World {
    uint32_t now = 1000;
    bool clockSet = false;
    bool radio = false;
    std::string joinedSsid;      // Given to the last WiFi.begin().
    std::string joinedPassword;
    uint32_t joinAt = 0;
    std::map<std::string, std::string> networks;  // Name -> password.
    std::vector<std::string> names{"quota.home.arpa"};  // Known by the DNS server.
    int connectResult = 0;       // What the TLS client reports, 0 when connected.
    uint32_t certificateFlags = 0;
    uint32_t connectDelay = 0;
    int status = 200;
    std::string body;
    int requests = 0;
    std::string url;
    std::string host;
    std::map<std::string, std::string> headers;
    std::map<std::string, std::string> storage;
};
extern World world;

inline uint32_t millis() { return world.now; }
inline void delay(uint32_t ms) { world.now += ms; }
inline time_t simulatedTime() { return world.clockSet ? 1767225600 : 0; }
#define time(result) simulatedTime()
inline void configTime(long, int, const char*) {}
#define SET_LOOP_TASK_STACK_SIZE(size) static_assert(size >= 8192, "stack")

class String {
public:
    String(const char* text = "") : text_(text) {}
    explicit String(int number) : text_(std::to_string(number)) {}
    explicit String(char letter) : text_(1, letter) {}
    size_t length() const { return text_.size(); }
    const char* c_str() const { return text_.c_str(); }
    char* begin() { return &text_[0]; }
    void reserve(size_t size) { text_.reserve(size); }
    int indexOf(const char* part, size_t from = 0) const { return index(text_.find(part, from)); }
    int indexOf(char part, size_t from = 0) const { return index(text_.find(part, from)); }
    bool startsWith(const char* part) const { return text_.compare(0, strlen(part), part) == 0; }
    bool endsWith(const char* part) const {
        const size_t size = strlen(part);
        return size <= text_.size() && text_.compare(text_.size() - size, size, part) == 0;
    }
    String substring(size_t from, size_t to = std::string::npos) const {
        return String(text_.substr(from, to == std::string::npos ? to : to - from));
    }
    String& operator+=(char letter) { text_ += letter; return *this; }
    bool operator==(const char* other) const { return text_ == other; }
    bool operator!=(const String& other) const { return text_ != other.text_; }
    friend String operator+(const String& a, const String& b) { return String(a.text_ + b.text_); }

private:
    explicit String(const std::string& text) : text_(text) {}
    static int index(size_t position) { return position == std::string::npos ? -1 : (int)position; }
    std::string text_;
};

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
