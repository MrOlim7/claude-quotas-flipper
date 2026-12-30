#include <Arduino.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <mbedtls/base64.h>
#include <cstring>
#include <time.h>
#include "relay_protocol.h"
#include "status_led.h"

namespace {
constexpr int kFlipperRx = 44;  // ESP32-S2 RX, Flipper pin 13 (TX).
constexpr int kFlipperTx = 43;  // ESP32-S2 TX, Flipper pin 14 (RX).
constexpr size_t kConsoleLimit = 4096;
constexpr uint32_t kRejoinMs = 15000;
constexpr uint32_t kClockGraceMs = 20000;
constexpr uint32_t kRadioIdleMs = 120000;
constexpr time_t kValidClock = 1704067200;  // 2024-01-01

struct Settings {
    String url;
    String ssid;
    String password;
    String token;
    String ntp;
    String ca;
};

// One Devboard serves both apps. The Codex Quotas entry keeps the commands, the storage name and
// the format of its own firmware, so its saved settings and its setup script still work.
struct Profile {
    const char* tag;        // Starts every line exchanged with the Flipper.
    const char* ping;
    const char* pong;
    const char* configure;  // Followed by the settings in base64.
    const char* accepted;
    const char* rejected;
    const char* storage;
    bool detailed;          // The app understands "wait" and numbered errors.
    bool configured;
    Settings settings;
};

Profile profiles[] = {
    {"CL1", "CLPING", "CLBOARD 1", "CLCFG ", "CLCFG OK", "CLCFG ERROR", "claudequotas", true, false, {}},
    {"CQ1", "CQPING", "CQBOARD 1", "CQCFG ", "CQCFG OK", "CQCFG ERROR", "codexquotas", false, false, {}},
};

const Profile* joined = nullptr;  // Whose Wi-Fi settings are in use.
uint32_t joinStarted = 0;         // First attempt since the last connection.
uint32_t lastJoin = 0;
uint32_t lastRequest = 0;
const Profile* clockSource = nullptr;
uint32_t clockStarted = 0;
uint32_t lastStatusCheck = 0;
StatusPolicy statusPolicy;
StatusLed statusLed;
String consoleLine;
bool discardConsole = false;
char uartLine[8];
size_t uartLength = 0;
bool discardUart = false;

bool validToken(const String& token) {
    return token.length() == 64 && strspn(token.c_str(), "0123456789abcdef") == 64;
}

bool parseSettings(const String& data, Settings& out) {
    String* fields[] = {&out.url, &out.ssid, &out.password, &out.token, &out.ntp};
    int offset = 0;
    for (String* field : fields) {
        const int end = data.indexOf('\n', offset);
        if (end < 0) return false;
        *field = data.substring(offset, end);
        if (field->indexOf('\r') >= 0) return false;
        offset = end + 1;
    }
    out.ca = data.substring(offset);
    return out.url.startsWith("https://") && out.url.endsWith("/v1/quotas") &&
           out.url.length() <= 253 && out.url.indexOf('@') < 0 &&
           out.url.indexOf('?') < 0 && out.url.indexOf('#') < 0 &&
           out.ssid.length() > 0 && out.ssid.length() <= 32 &&
           out.password.length() <= 63 && validToken(out.token) &&
           out.ntp.length() > 0 && out.ntp.length() <= 253 &&
           out.ca.startsWith("-----BEGIN CERTIFICATE-----\n") &&
           out.ca.indexOf("-----END CERTIFICATE-----") > 0 && out.ca.length() <= 2400;
}

void radioOff() {
    WiFi.disconnect(true);
    WiFi.mode(WIFI_OFF);
    joined = nullptr;
    statusPolicy.reset();
}

bool saveSettings(Profile& profile, const char* encoded, size_t length) {
    static unsigned char decoded[kConsoleLimit + 1];
    size_t size = 0;
    if (mbedtls_base64_decode(decoded, kConsoleLimit, &size,
                              reinterpret_cast<const unsigned char*>(encoded), length) != 0 ||
        memchr(decoded, '\0', size)) {
        return false;
    }
    decoded[size] = '\0';
    const String data(reinterpret_cast<const char*>(decoded));
    Settings next;
    Preferences prefs;
    if (!parseSettings(data, next) || !prefs.begin(profile.storage, false)) return false;
    const bool saved = prefs.putString("config", data) == data.length();
    prefs.end();
    if (!saved) return false;

    profile.settings = next;
    profile.configured = true;
    clockSource = nullptr;
    radioOff();
    return true;
}

void handleConsole(const String& line) {
    for (Profile& profile : profiles) {
        if (line == profile.ping) {
            Serial.println(profile.pong);
        } else if (line.startsWith(profile.configure)) {
            const size_t prefix = strlen(profile.configure);
            const bool saved = saveSettings(profile, line.c_str() + prefix, line.length() - prefix);
            Serial.println(saved ? profile.accepted : profile.rejected);
        }
    }
}

void serviceConsole() {
    while (Serial.available()) {
        const char byte = static_cast<char>(Serial.read());
        if (byte == '\n') {
            if (!discardConsole) handleConsole(consoleLine);
            consoleLine = "";
            discardConsole = false;
        } else if (byte != '\r' && !discardConsole) {
            if (consoleLine.length() >= kConsoleLimit) discardConsole = true;
            else consoleLine += byte;
        }
    }
}

// Returns true when connected with this profile's settings, or starts a connection.
bool ensureWifi(const Profile& profile) {
    const Settings& wanted = profile.settings;
    if (joined && (joined->settings.ssid != wanted.ssid ||
                   joined->settings.password != wanted.password)) {
        radioOff();
    }
    if (joined && WiFi.status() == WL_CONNECTED) {
        joinStarted = millis();
        return true;
    }
    const uint32_t now = millis();
    if (!joined || now - lastJoin >= kRejoinMs) {
        if (!joined) joinStarted = now;
        WiFi.mode(WIFI_STA);
        WiFi.setSleep(true);
        WiFi.begin(wanted.ssid.c_str(), wanted.password.c_str());
        joined = &profile;
        lastJoin = now;
    }
    return false;
}

// Certificates cannot be checked before the time is known.
bool ensureClock(const Profile& profile) {
    if (time(nullptr) >= kValidClock) return true;
    if (clockSource != &profile) {
        configTime(0, 0, profile.settings.ntp.c_str());
        clockSource = &profile;
        clockStarted = millis();
    }
    return false;
}

Outcome askRelay(const Profile& profile, char* line, size_t& length) {
    WiFiClientSecure tls;
    tls.setCACert(profile.settings.ca.c_str());
    tls.setHandshakeTimeout(4);
    HTTPClient http;
    http.setConnectTimeout(3000);
    http.setTimeout(3000);
    http.setFollowRedirects(HTTPC_DISABLE_FOLLOW_REDIRECTS);
    http.useHTTP10(true);
    if (!http.begin(tls, profile.settings.url)) return Outcome::failure(BoardError::Relay);
    http.addHeader("Authorization", "Bearer " + profile.settings.token);

    const int status = http.GET();
    const int size = status > 0 ? http.getSize() : 0;
    length = 0;
    if (size > 0 && size < static_cast<int>(kLineLimit)) {
        length = http.getStream().readBytes(line, size);
        if (length != static_cast<size_t>(size)) length = 0;
    }
    http.end();
    return relayOutcome(profile.tag, status, line, length);
}

Outcome readQuotas(const Profile& profile, char* line, size_t& length) {
    if (!profile.configured) return Outcome::failure(BoardError::Setup);
    if (!ensureWifi(profile)) {
        return millis() - joinStarted < kRejoinMs ? Outcome::wait() :
                                                    Outcome::failure(BoardError::Wifi);
    }
    if (!ensureClock(profile)) {
        if (millis() - clockStarted < kClockGraceMs) return Outcome::wait();
        statusLed.show(statusPolicy.relayResult(millis(), false));
        return Outcome::failure(BoardError::Clock);
    }
    const Outcome outcome = askRelay(profile, line, length);
    const bool reading = outcome.kind == Outcome::Forward &&
                         (line[kTagLength + 1] == 'R' || line[kTagLength + 1] == 'D');
    statusLed.show(statusPolicy.relayResult(millis(), reading));
    return outcome;
}

void answerFlipper(const Profile& profile) {
    lastRequest = millis();
    char line[kLineLimit];
    size_t length = 0;
    const Outcome outcome = readQuotas(profile, line, length);
    if (outcome.kind == Outcome::Forward) {
        Serial1.write(reinterpret_cast<const uint8_t*>(line), length);
    } else if (!profile.detailed) {
        Serial1.printf("%s E\n", profile.tag);
    } else if (outcome.kind == Outcome::Wait) {
        Serial1.printf("%s W\n", profile.tag);
    } else {
        Serial1.printf("%s E %u\n", profile.tag, static_cast<unsigned>(outcome.error));
    }
}

void serviceFlipper() {
    while (Serial1.available()) {
        const char byte = static_cast<char>(Serial1.read());
        if (byte == '\n') {
            if (!discardUart && uartLength == kTagLength + 1 && uartLine[kTagLength] == '?') {
                for (const Profile& profile : profiles) {
                    if (memcmp(uartLine, profile.tag, kTagLength) == 0) answerFlipper(profile);
                }
            }
            uartLength = 0;
            discardUart = false;
        } else if (!discardUart) {
            if (uartLength == sizeof(uartLine)) discardUart = true;
            else uartLine[uartLength++] = byte;
        }
    }
}
}  // namespace

void setup() {
    statusLed.begin();
    statusLed.show(Signal::Boot);
    Serial.setRxBufferSize(kConsoleLimit + 16);
    consoleLine.reserve(kConsoleLimit);
    Serial.begin(115200);
    Serial1.begin(115200, SERIAL_8N1, kFlipperRx, kFlipperTx);
    WiFi.persistent(false);
    for (Profile& profile : profiles) {
        Preferences prefs;
        if (!prefs.begin(profile.storage, true)) continue;
        profile.configured = parseSettings(prefs.getString("config"), profile.settings);
        prefs.end();
    }
}

void loop() {
    serviceConsole();
    const uint32_t now = millis();
    if (joined && now - lastRequest >= kRadioIdleMs) {
        // The app is closed: stop drawing power from the Flipper for the radio.
        radioOff();
    } else if (joined && now - lastStatusCheck >= 100) {
        lastStatusCheck = now;
        const bool connected = WiFi.status() == WL_CONNECTED;
        statusLed.show(statusPolicy.observeWifi(now, connected, true));
        // Get the time right away, so that the next request can go through.
        if (connected) ensureClock(*joined);
    }
    serviceFlipper();
    delay(10);
}
