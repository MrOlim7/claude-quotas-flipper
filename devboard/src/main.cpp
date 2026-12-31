#include <Arduino.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <mbedtls/base64.h>
#include <cstring>
#include <time.h>
#include "relay_certificate.h"
#include "relay_protocol.h"
#include "status_led.h"

namespace {
constexpr int kFlipperRx = 44;  // ESP32-S2 RX, Flipper pin 13 (TX).
constexpr int kFlipperTx = 43;  // ESP32-S2 TX, Flipper pin 14 (RX).
constexpr char kVersion[] = "1.1.0";
constexpr size_t kConsoleLimit = 4096;
constexpr uint32_t kRejoinMs = 15000;
constexpr uint32_t kClockGraceMs = 20000;
constexpr uint32_t kRadioIdleMs = 120000;
constexpr uint32_t kSocketSeconds = 3;
constexpr uint32_t kHandshakeSeconds = 5;
constexpr uint32_t kTestWifiMs = 20000;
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
    bool detailed;          // The app understands "wait", numbered errors and model lines.
    bool configured;
    bool asked;             // The relay was already asked since the Wi-Fi connection.
    Settings settings;
};

Profile profiles[] = {
    {"CL1", "CLPING", "CLBOARD 1", "CLCFG ", "CLCFG OK", "CLCFG ERROR", "claudequotas", true, false, false, {}},
    {"CQ1", "CQPING", "CQBOARD 1", "CQCFG ", "CQCFG OK", "CQCFG ERROR", "codexquotas", false, false, false, {}},
};

const Profile* joined = nullptr;  // Whose Wi-Fi settings are in use.
uint32_t joinStarted = 0;         // First attempt since the last connection.
volatile uint8_t wifiReason = 0;  // Why the last attempt failed, for the USB test.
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

// Overwrites a password or a token before its memory is used for something else.
void wipe(void* data, size_t size) {
    volatile uint8_t* bytes = static_cast<volatile uint8_t*>(data);
    while (size--) *bytes++ = 0;
}

void wipe(String& text) {
    wipe(text.begin(), text.length());
    text = "";
}

void radioOff() {
    WiFi.disconnect(true);
    WiFi.mode(WIFI_OFF);
    joined = nullptr;
    for (Profile& profile : profiles) profile.asked = false;
    statusPolicy.reset();
}

bool storeSettings(Profile& profile, const String& data) {
    Settings next;
    Preferences prefs;
    // Each app has its own storage: writing one never touches the other.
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

bool saveSettings(Profile& profile, const char* encoded, size_t length) {
    static unsigned char decoded[kConsoleLimit + 1];
    size_t size = 0;
    bool saved = false;
    if (mbedtls_base64_decode(decoded, kConsoleLimit, &size,
                              reinterpret_cast<const unsigned char*>(encoded), length) == 0 &&
        !memchr(decoded, '\0', size)) {
        decoded[size] = '\0';
        String data(reinterpret_cast<const char*>(decoded));
        saved = storeSettings(profile, data);
        wipe(data);
    }
    wipe(decoded, sizeof(decoded));
    return saved;
}

void joinWifi(const Profile& profile) {
    const uint32_t now = millis();
    if (joined) {
        // A stuck attempt is dropped before the next one.
        WiFi.disconnect();
    } else {
        joinStarted = now;
        WiFi.mode(WIFI_STA);
        WiFi.setSleep(true);
        wifiReason = 0;
    }
    WiFi.begin(profile.settings.ssid.c_str(), profile.settings.password.c_str());
    joined = &profile;
    lastJoin = now;
}

// Returns true when connected with this profile's settings, or starts a connection.
bool ensureWifi(const Profile& profile) {
    if (joined && (joined->settings.ssid != profile.settings.ssid ||
                   joined->settings.password != profile.settings.password)) {
        radioOff();
    }
    if (joined && WiFi.status() == WL_CONNECTED) {
        joinStarted = millis();
        return true;
    }
    if (!joined || millis() - lastJoin >= kRejoinMs) joinWifi(profile);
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

// Steps of the USB test. Without a test, nothing is printed.
enum class Trace { Off, Failures, All };
Trace trace = Trace::Off;

void step(const char* name, bool ok, const String& detail = "") {
    if (trace == Trace::Off || (ok && trace == Trace::Failures)) return;
    Serial.printf("CLTEST %s %s%s%s\n", name, ok ? "ok" : "fail", detail.length() ? " " : "",
                  detail.c_str());
}

// The TLS client of the framework, with the certificate check it lacks.
class RelayClient : public WiFiClientSecure {
public:
    // Kept by the framework until stop(), which connect() calls after a failure.
    void useCheck(CertificateCheck& check) {
        mbedtls_ssl_conf_verify(&sslclient->ssl_conf, checkCertificate, &check);
    }
    int result() { return _lastError; }
};

bool resolve(const char* host, CertificateCheck& check, IPAddress& address) {
    check.hasAddress = parseAddress(host, check.address);
    if (check.hasAddress) {
        address = IPAddress(check.address);
        return true;
    }
    // Static: after its own timeout, the framework may still write a late answer there.
    static IPAddress answer;
    if (!WiFi.hostByName(host, answer)) {
        step("dns", false);
        return false;
    }
    address = answer;
    step("dns", true, address.toString());
    return true;
}

Outcome askRelay(const Profile& profile, char* body, size_t& length) {
    length = 0;
    char host[254];
    uint16_t port;
    const char* path;
    if (!parseRelayUrl(profile.settings.url.c_str(), host, sizeof(host), port, path)) {
        return Outcome::failure(BoardError::Setup);
    }
    CertificateCheck check;
    IPAddress address;
    if (!resolve(host, check, address)) return Outcome::failure(BoardError::Name);

    RelayClient tls;
    tls.useCheck(check);
    tls.setTimeout(kSocketSeconds);
    tls.setHandshakeTimeout(kHandshakeSeconds);
    if (!tls.connect(address, port, host, profile.settings.ca.c_str(), nullptr, nullptr)) {
        const BoardError error = connectionError(tls.result(), check.problems);
        if (error == BoardError::Certificate) {
            step("certificate", false, certificateProblem(check.problems));
        } else {
            step(error == BoardError::Relay ? "network" : "tls", false, String(tls.result()));
        }
        return Outcome::failure(error);
    }
    step("certificate", true);

    // The connection is open and checked. If it closed now, the client would refuse to open
    // another one, because it has no certificate authority of its own.
    HTTPClient http;
    http.setTimeout(kSocketSeconds * 1000);
    http.setFollowRedirects(HTTPC_DISABLE_FOLLOW_REDIRECTS);
    http.useHTTP10(true);
    // Not begin(tls, url): it takes this first host for a change of host and closes the connection.
    if (!http.begin(tls, host, port, path, true)) return Outcome::failure(BoardError::Relay);
    http.addHeader("Authorization", "Bearer " + profile.settings.token);
    if (profile.detailed) http.addHeader("Quota-Detail", "models");

    const int status = http.GET();
    const int size = status > 0 ? http.getSize() : 0;
    if (size > 0 && size <= static_cast<int>(kAnswerLimit)) {
        length = http.getStream().readBytes(body, size);
        if (length != static_cast<size_t>(size)) length = 0;
    }
    http.end();

    const Outcome outcome = relayOutcome(profile.tag, profile.detailed, status, body, length);
    if (outcome.kind == Outcome::Error) {
        const char* name = outcome.error == BoardError::Token ? "token" :
                           outcome.error == BoardError::Relay ? "network" : "answer";
        step(name, false, String(status));
    }
    return outcome;
}

bool isReading(const Outcome& outcome, const char* body) {
    if (outcome.kind != Outcome::Forward) return false;
    // The kinds are R or D, after possible M lines. W and E are answers without a reading.
    const char kind = body[kTagLength + 1];
    return kind != 'W' && kind != 'E';
}

Outcome readQuotas(Profile& profile, char* body, size_t& length) {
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
    if (!profile.asked && profile.detailed) {
        // The first exchange can be long. The app then knows that the Devboard is there.
        Serial1.printf("%s W\n", profile.tag);
    }
    profile.asked = true;
    const Outcome outcome = askRelay(profile, body, length);
    statusLed.show(statusPolicy.relayResult(millis(), isReading(outcome, body)));
    return outcome;
}

void answerFlipper(Profile& profile) {
    char body[kAnswerLimit];
    size_t length = 0;
    const Outcome outcome = readQuotas(profile, body, length);
    if (outcome.kind == Outcome::Forward) {
        Serial1.write(reinterpret_cast<const uint8_t*>(body), length);
    } else if (!profile.detailed) {
        Serial1.printf("%s E\n", profile.tag);
    } else if (outcome.kind == Outcome::Wait) {
        Serial1.printf("%s W\n", profile.tag);
    } else {
        Serial1.printf("%s E %u\n", profile.tag, static_cast<unsigned>(outcome.error));
    }
}

void serviceFlipper() {
    // While the relay was slow, the app may have asked several times: one answer is enough.
    Profile* asking = nullptr;
    while (Serial1.available()) {
        const char byte = static_cast<char>(Serial1.read());
        if (byte == '\n') {
            if (!discardUart && uartLength == kTagLength + 1 && uartLine[kTagLength] == '?') {
                for (Profile& profile : profiles) {
                    if (memcmp(uartLine, profile.tag, kTagLength) == 0) asking = &profile;
                }
            }
            uartLength = 0;
            discardUart = false;
        } else if (!discardUart) {
            if (uartLength == sizeof(uartLine)) discardUart = true;
            else uartLine[uartLength++] = byte;
        }
    }
    if (!asking) return;
    lastRequest = millis();
    answerFlipper(*asking);
    lastRequest = millis();
}

const char* wifiProblem() {
    switch (wifiReason) {
    case WIFI_REASON_AUTH_FAIL:
    case WIFI_REASON_AUTH_EXPIRE:
    case WIFI_REASON_4WAY_HANDSHAKE_TIMEOUT:
    case WIFI_REASON_HANDSHAKE_TIMEOUT:
    case WIFI_REASON_MIC_FAILURE:
        return "password";
    case WIFI_REASON_NO_AP_FOUND:
        return "absent";
    default:
        return "";
    }
}

// The whole way to the relay, one printed line per step. Never prints a setting or a reading.
bool testRelay(Profile& profile) {
    if (!profile.configured) {
        step("setup", false);
        return false;
    }
    radioOff();
    const uint32_t started = millis();
    while (!ensureWifi(profile)) {
        if (millis() - started >= kTestWifiMs) {
            step("wifi", false, wifiProblem());
            return false;
        }
        delay(50);
    }
    step("wifi", true, WiFi.localIP().toString() + " " + String(WiFi.RSSI()) + " dBm");
    while (!ensureClock(profile)) {
        if (millis() - clockStarted >= kClockGraceMs) {
            step("clock", false);
            return false;
        }
        delay(50);
    }
    step("clock", true);

    char body[kAnswerLimit];
    size_t length = 0;
    Outcome outcome = askRelay(profile, body, length);
    for (int i = 0; i < 10 && outcome.kind == Outcome::Forward && body[kTagLength + 1] == 'W'; ++i) {
        delay(1000);  // First reading on its way.
        trace = Trace::Failures;
        outcome = askRelay(profile, body, length);
        trace = Trace::All;
    }
    if (outcome.kind != Outcome::Forward) return false;
    if (!isReading(outcome, body)) {
        step("claude", false, body[kTagLength + 1] == 'E' ? String(body[kTagLength + 3]) : "wait");
        return false;
    }
    step("reading", true);
    return true;
}

void handleConsole(const String& line) {
    if (line == "CLINFO") {
        Serial.printf("CLINFO %s claude=%s codex=%s\n", kVersion,
                      profiles[0].configured ? "yes" : "no", profiles[1].configured ? "yes" : "no");
        return;
    }
    if (line == "CLTEST") {
        trace = Trace::All;
        const bool ok = testRelay(profiles[0]);
        trace = Trace::Off;
        lastRequest = millis();
        Serial.println(ok ? "CLTEST END ok" : "CLTEST END fail");
        return;
    }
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
            // It may have been the settings. The memory is kept for the next line.
            wipe(consoleLine);
            discardConsole = false;
        } else if (byte != '\r' && !discardConsole) {
            if (consoleLine.length() >= kConsoleLimit) discardConsole = true;
            else consoleLine += byte;
        }
    }
}
}  // namespace

// The TLS handshake and the answer buffers share this stack.
SET_LOOP_TASK_STACK_SIZE(12 * 1024);

void setup() {
    statusLed.begin();
    statusLed.show(Signal::Boot);
    Serial.setRxBufferSize(kConsoleLimit + 16);
    consoleLine.reserve(kConsoleLimit);
    Serial.begin(115200);
    Serial1.begin(115200, SERIAL_8N1, kFlipperRx, kFlipperTx);
    WiFi.persistent(false);
    WiFi.onEvent([](arduino_event_id_t, arduino_event_info_t info) {
        const uint8_t reason = info.wifi_sta_disconnected.reason;
        // Leaving on purpose before another attempt says nothing about the problem.
        if (reason != WIFI_REASON_ASSOC_LEAVE) wifiReason = reason;
    }, ARDUINO_EVENT_WIFI_STA_DISCONNECTED);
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
        if (connected) {
            joinStarted = now;  // The delay before "No Wi-Fi" starts when the connection is lost.
            // Get the time right away, so that the next request can go through.
            ensureClock(*joined);
        }
    }
    serviceFlipper();
    delay(10);
}
