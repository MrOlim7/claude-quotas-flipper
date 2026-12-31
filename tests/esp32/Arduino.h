/* What the network libraries of the framework expect from the ESP32, on a computer.
   String, Stream, IPAddress, HTTPClient, WiFiClientSecure and ssl_client are the real ones. */
#pragma once
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <time.h>

#define PROGMEM
#define PGM_P const char*
#define PSTR(text) (text)
#define memcpy_P memcpy
#define strlen_P strlen
typedef bool boolean;
typedef int esp_err_t;

uint32_t millis();
void delay(uint32_t ms);
inline void vTaskDelay(int ticks) { delay(ticks); }
inline void configTime(long, int, const char*) {}
#define SET_LOOP_TASK_STACK_SIZE(size) static_assert(size >= 8192, "stack")

#include "../arduino/hardware.h"
#include "esp32-hal-log.h"

#include "WString.h"
#include "Stream.h"
#include "IPAddress.h"

/* Where the Preferences of tests/arduino keep the settings. */
struct World {
    std::map<std::string, std::string> storage;
};
extern World world;
