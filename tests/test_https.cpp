// Runs the real Devboard firmware with the real network libraries of its framework.
// Usage: test_https < lines. Each line "usb ..." or "flipper ..." goes to one port, and what the
// board wrote there comes back, followed by an empty line.
#include "main.cpp"
#include <chrono>
#include <iostream>
#include <thread>
#include <lwip/sockets.h>

World world;
SerialPort Serial, Serial1;
SimulatedWifi WiFi;

uint32_t millis() {
    using namespace std::chrono;
    static const auto start = steady_clock::now();
    return 1000 + duration_cast<milliseconds>(steady_clock::now() - start).count();
}
void delay(uint32_t ms) { std::this_thread::sleep_for(std::chrono::milliseconds(ms)); }

int WiFiGenericClass::hostByName(const char* host, IPAddress& address) {
    if (address.fromString(host)) return 1;
    if (strcmp(host, "localhost") != 0) return 0;
    address = IPAddress(127, 0, 0, 1);
    return 1;
}

// From the C library of the board.
extern "C" char* utoa(unsigned value, char* text, int base) {
    char digits[33];
    int count = 0;
    do digits[count++] = "0123456789abcdef"[value % base];
    while (value /= base);
    char* end = text;
    while (count) *end++ = digits[--count];
    *end = '\0';
    return text;
}
extern "C" char* itoa(int value, char* text, int base) {
    if (value >= 0 || base != 10) return utoa(value, text, base);
    *text = '-';
    utoa(0u - value, text + 1, base);
    return text;
}

// The public certificate bundle is not used: a relay has its own authority.
extern "C" int arduino_esp_crt_bundle_attach(void*) { abort(); }
extern "C" void arduino_esp_crt_bundle_detach(mbedtls_ssl_config*) { abort(); }
extern "C" void arduino_esp_crt_bundle_set(const uint8_t*) { abort(); }

int main() {
    setup();
    for (std::string line; std::getline(std::cin, line);) {
        SerialPort& port = line.compare(0, 4, "usb ") == 0 ? Serial : Serial1;
        const std::string text = line.substr(line.find(' ') + 1) + "\n";
        port.input.insert(port.input.end(), text.begin(), text.end());
        port.output.clear();
        loop();
        std::cout << port.output << std::endl;
    }
}
