// Runs the real Devboard firmware on a computer, with simulated Wi-Fi, relay, storage and USB.
#include "main.cpp"

World world;
SerialPort Serial, Serial1;
SimulatedWifi WiFi;

#define CHECK(condition)                                                     \
    do {                                                                     \
        if (!(condition)) {                                                  \
            fprintf(stderr, "line %d: %s\nUART: %s\nUSB: %s\n", __LINE__, #condition, \
                    Serial1.output.c_str(), Serial.output.c_str());          \
            exit(1);                                                         \
        }                                                                    \
    } while (0)

static const std::string kToken(64, 'a');
static const std::string kCodexToken(64, 'b');
static const char kReading[] = "CL1 M 82 192300 Opus\nCL1 R 27 7320 64 192300 0\n";

static std::string settings(const std::string& url, const std::string& ssid,
                            const std::string& token) {
    return url + "\n" + ssid + "\nprivate-password\n" + token +
           "\npool.ntp.org\n-----BEGIN CERTIFICATE-----\nABC\n-----END CERTIFICATE-----\n";
}

static std::string encode(const std::string& text) {
    static const char letters[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    std::string out;
    for (size_t i = 0; i < text.size(); i += 3) {
        unsigned value = 0;
        for (size_t j = 0; j < 3; ++j) value = value << 8 | (i + j < text.size() ? (uint8_t)text[i + j] : 0);
        for (size_t j = 0; j < 4; ++j) out += i + j <= text.size() ? letters[value >> (18 - 6 * j) & 63] : '=';
    }
    return out;
}

static void run(uint32_t ms) {
    for (const uint32_t end = world.now + ms; static_cast<int32_t>(end - world.now) > 0;) loop();
}

// Sends one line, runs the firmware for a while and returns what it wrote.
static std::string ask(SerialPort& port, const std::string& line, uint32_t ms = 20) {
    port.output.clear();
    for (char byte : line + "\n") port.input.push_back(byte);
    run(ms);
    return port.output;
}
static std::string flipper(const std::string& line, uint32_t ms = 20) { return ask(Serial1, line, ms); }
static std::string usb(const std::string& line, uint32_t ms = 20) { return ask(Serial, line, ms); }

// A board that already serves Codex Quotas, as after its own set-up.
static void testCodexOnly() {
    world.storage["codexquotas"] =
        settings("https://192.168.1.20:8765/v1/quotas", "Home", kCodexToken);
    world.networks["Home"] = "private-password";
    setup();
    CHECK(usb("CQPING") == "CQBOARD 1\r\n");
    CHECK(usb("CLPING") == "CLBOARD 1\r\n");
    CHECK(usb("CLINFO") == "CLINFO 1.1.0 claude=no codex=yes\n");
    CHECK(usb("CLTEST") == "CLTEST setup fail\nCLTEST END fail\r\n");
    CHECK(flipper("CL1?") == "CL1 E 1\n");
    CHECK(!world.radio);

    // The same answers as the firmware of Codex Quotas: "E" while anything is missing.
    CHECK(flipper("CQ1?", 3000) == "CQ1 E\n");
    CHECK(flipper("CQ1?") == "CQ1 E\n");  // No network time yet.
    world.clockSet = true;
    world.body = "CQ1 R 27 7320 64 192300\n";
    CHECK(flipper("CQ1?") == world.body);
    CHECK(world.url == "https://192.168.1.20:8765/v1/quotas");
    CHECK(world.headers["Authorization"] == "Bearer " + kCodexToken);
    CHECK(world.headers.count("Quota-Detail") == 0);
    world.status = 503;
    world.body = "Quotas unavailable\n";
    CHECK(flipper("CQ1?") == "CQ1 E\n");
}

static void testClaudeSetup() {
    const std::string codex = world.storage["codexquotas"];
    const std::string good = settings("https://quota.home.arpa:8766/v1/quotas", "Home", kToken);
    for (const std::string& bad : {std::string("!"), encode("x"), encode(settings("http://x", "Home", kToken)),
                                   encode(good.substr(0, 60)), encode(good + std::string(1, '\0')),
                                   encode(settings("https://a/v1/quotas", "Home", "short"))}) {
        CHECK(usb("CLCFG " + bad) == "CLCFG ERROR\r\n");
        CHECK(world.storage.count("claudequotas") == 0);
    }
    // A line that is too long is dropped as a whole, whatever follows its first 4096 bytes.
    CHECK(usb("CLCFG " + std::string(5000, 'A')) == "");
    CHECK(usb("CLCFG " + encode(good)) == "CLCFG OK\r\n");
    CHECK(world.storage["claudequotas"] == good);
    CHECK(world.storage["codexquotas"] == codex);
    CHECK(usb("CLINFO") == "CLINFO 1.1.0 claude=yes codex=yes\n");
}

static void testClaudeReadings() {
    world.status = 200;
    world.body = kReading;
    CHECK(flipper("CL1?", 2500) == "CL1 W\n");
    // The wait line tells the app that the board is there, in case the first exchange is long.
    CHECK(flipper("CL1?") == std::string("CL1 W\n") + kReading);
    CHECK(flipper("CL1?") == kReading);
    CHECK(world.host == "quota.home.arpa");
    CHECK(world.headers["Authorization"] == "Bearer " + kToken);
    CHECK(world.headers["Quota-Detail"] == "models");

    // A relay 1.0 answers with a single line.
    world.body = "CL1 R 27 7320 64 192300 0\n";
    CHECK(flipper("CL1?") == world.body);
    world.status = 503;
    world.body = "CL1 E 7\n";
    CHECK(flipper("CL1?") == "CL1 E 7\n");
    world.status = 200;

    // Whatever does not come from the relay stays out of the Flipper.
    for (const std::string& odd : {std::string("<html>"), std::string(400, 'x'), std::string()}) {
        world.body = odd;
        CHECK(flipper("CL1?") == "CL1 E 10\n");
    }
    world.body = kReading;
    CHECK(flipper("CL1") == "" && flipper("CL1??") == "" && flipper("noise CL1?") == "");
}

static void testProblems() {
    world.status = 401;
    CHECK(flipper("CL1?") == "CL1 E 5\n");
    world.status = -11;
    CHECK(flipper("CL1?") == "CL1 E 4\n");
    world.status = 200;
    world.connectResult = -1;
    CHECK(flipper("CL1?") == "CL1 E 4\n");
    world.connectResult = -0x7200;
    CHECK(flipper("CL1?") == "CL1 E 10\n");
    world.connectResult = -0x2700;
    world.certificateFlags = MBEDTLS_X509_BADCERT_NOT_TRUSTED;
    CHECK(flipper("CL1?") == "CL1 E 9\n");
    world.connectResult = 0;
    world.certificateFlags = 0;
    world.names.clear();
    CHECK(flipper("CL1?") == "CL1 E 8\n");
    world.names = {"quota.home.arpa"};

    // Requests received while the relay was slow get a single answer.
    const int before = world.requests;
    CHECK(flipper("CL1?\nCL1?\nCL1?") == kReading);
    CHECK(world.requests == before + 1);
}

static void testWifiLoss() {
    world.networks.clear();
    run(200);
    CHECK(flipper("CL1?", 5000) == "CL1 W\n");
    run(kRejoinMs);
    CHECK(flipper("CL1?") == "CL1 E 2\n");
    world.networks["Home"] = "private-password";
    run(100);
    flipper("CL1?", 3000);
    run(kRejoinMs);
    CHECK(flipper("CL1?", 3000).find("CL1 E") == std::string::npos);
    CHECK(flipper("CL1?").find(kReading) != std::string::npos);

    // The app is closed: the radio stops, then everything comes back with the next request.
    run(kRadioIdleMs + 100);
    CHECK(!world.radio);
    CHECK(flipper("CL1?", 2500) == "CL1 W\n");
    CHECK(flipper("CL1?") == std::string("CL1 W\n") + kReading);
}

static void testUsbTest() {
    CHECK(usb("CLTEST") ==
          "CLTEST wifi ok 10.0.0.7 -60 dBm\nCLTEST clock ok\nCLTEST dns ok 10.0.0.7\n"
          "CLTEST certificate ok\nCLTEST reading ok\nCLTEST END ok\r\n");
    std::string everything = Serial.output;
    const auto fails = [&](const char* text) {
        const std::string output = usb("CLTEST");
        everything += output;
        CHECK(output.find(std::string(text) + "\nCLTEST END fail\r\n") != std::string::npos);
        CHECK(output.find("reading ok") == std::string::npos);
    };
    world.names.clear();
    fails("CLTEST dns fail");
    world.names = {"quota.home.arpa"};
    world.connectResult = -0x2700;
    world.certificateFlags = MBEDTLS_X509_BADCERT_CN_MISMATCH;
    fails("CLTEST certificate fail name");
    world.connectResult = -1;
    world.certificateFlags = 0;
    fails("CLTEST network fail -1");
    world.connectResult = 0;
    world.status = 401;
    fails("CLTEST token fail 401");
    world.status = 503;
    world.body = "CL1 E 7\n";
    fails("CLTEST claude fail 7");
    world.body = "CL1 W\n";
    fails("CLTEST claude fail wait");
    world.status = 404;
    fails("CLTEST answer fail 404");
    world.clockSet = false;
    fails("CLTEST clock fail");
    world.clockSet = true;
    world.networks["Home"] = "changed-password";
    fails("CLTEST wifi fail password");
    world.networks.clear();
    fails("CLTEST wifi fail absent");

    for (const std::string& secret : {kToken, kCodexToken, std::string("private-password"),
                                      std::string("Home"), std::string("27 7320")}) {
        CHECK(everything.find(secret) == std::string::npos);
    }
    // Nothing is printed on USB outside a test.
    CHECK(usb("") == "");
    flipper("CL1?");
    CHECK(Serial.output.empty());
}

static void testSwitchBetweenApps() {
    world.networks = {{"Home", "private-password"}, {"Other", "private-password"}};
    world.status = 200;
    world.body = "CQ1 R 1 2 3 4\n";
    flipper("CQ1?", 3000);
    CHECK(flipper("CQ1?") == world.body);
    CHECK(world.url == "https://192.168.1.20:8765/v1/quotas");
    // Another network for Claude: each app keeps its own.
    CHECK(usb("CLCFG " + encode(settings("https://192.168.1.20:8766/v1/quotas", "Other", kToken))) ==
          "CLCFG OK\r\n");
    world.body = kReading;
    flipper("CL1?", 3000);
    CHECK(flipper("CL1?").find(kReading) != std::string::npos);
    CHECK(world.joinedSsid == "Other" && world.host == "192.168.1.20");
    world.body = "CQ1 R 1 2 3 4\n";
    flipper("CQ1?", 3000);
    CHECK(flipper("CQ1?") == world.body);
    CHECK(world.joinedSsid == "Home");

    // The set-up script of Codex Quotas still works, and leaves the Claude settings alone.
    const std::string claude = world.storage["claudequotas"];
    const std::string codex = settings("https://10.0.0.4:8765/v1/quotas", "Other", kCodexToken);
    CHECK(usb("CQCFG " + encode("x")) == "CQCFG ERROR\r\n");
    CHECK(usb("CQCFG " + encode(codex)) == "CQCFG OK\r\n");
    CHECK(world.storage["codexquotas"] == codex && world.storage["claudequotas"] == claude);
}

int main() {
    testCodexOnly();
    testClaudeSetup();
    testClaudeReadings();
    testProblems();
    testWifiLoss();
    testUsbTest();
    testSwitchBetweenApps();
}
