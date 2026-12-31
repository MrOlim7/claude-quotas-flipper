#include "relay_protocol.h"
#include "status_policy.h"
#include <cassert>
#include <cstdint>
#include <cstring>
#include <initializer_list>

static void testStatusPolicy() {
    StatusPolicy status;
    using S = Signal;
    assert(status.observeWifi(0, false, false) == S::None);
    assert(status.observeWifi(6000, false, true) == S::None);
    assert(status.observeWifi(20999, false, true) == S::None);
    assert(status.observeWifi(21000, false, true) == S::WifiError);
    assert(status.observeWifi(26000, false, true) == S::None);
    assert(status.observeWifi(50999, false, true) == S::None);
    assert(status.observeWifi(51000, false, true) == S::WifiError);
    assert(status.observeWifi(51050, true, true) == S::WifiConnected);
    assert(status.observeWifi(51060, true, true) == S::None);
    assert(status.relayResult(52000, false) == S::None);
    assert(status.relayResult(57000, false) == S::RelayError);
    assert(status.relayResult(62000, false) == S::None);
    assert(status.relayResult(63000, true) == S::Reading);
    assert(status.observeWifi(65000, false, true) == S::WifiError);
    assert(status.observeWifi(65010, true, true) == S::WifiConnected);
    assert(status.relayResult(67000, true) == S::Reading);
    status.reset();
    assert(status.observeWifi(UINT32_MAX - 1000, false, true) == S::None);
    assert(status.observeWifi(13998, false, true) == S::None);
    assert(status.observeWifi(13999, false, true) == S::WifiError);
}

static Outcome outcome(const char* tag, int status, const char* body) {
    return relayOutcome(tag, strcmp(tag, "CL1") == 0, status, body, strlen(body));
}

#define MODEL "CL1 M 82 192300 Opus\n"
#define READING "CL1 R 27 7320 64 192300 0\n"

static void testRelayOutcome() {
    using O = Outcome;
    assert(outcome("CL1", 200, "CL1 R 27 7320 64 192300 0\n").kind == O::Forward);
    assert(outcome("CL1", 200, "CL1 D 27 7320 64 192300 0\n").kind == O::Forward);
    assert(outcome("CQ1", 200, "CQ1 R 27 7320 64 192300\n").kind == O::Forward);
    assert(outcome("CL1", 503, "CL1 W\n").kind == O::Forward);
    assert(outcome("CL1", 503, "CL1 E 7\n").kind == O::Forward);
    assert(outcome("CL1", 200, MODEL READING).kind == O::Forward);
    assert(outcome("CL1", 200, MODEL MODEL MODEL MODEL READING).kind == O::Forward);

    // Another relay, several lines, a cut line or an oversized one never reach the Flipper.
    for (const char* body : {"CQ1 R 27 7320 64 192300\n", "CL1 R 1 2 3 4 5\nCL1 R\n", "CL1 R 1 2 3 4 5",
                             "CL1 W\n", "", "\n", "<html></html>\n", MODEL, MODEL "CL1 W\n",
                             READING MODEL, MODEL MODEL MODEL MODEL MODEL READING,
                             MODEL "CQ1 R 27 7320 64 192300\n", "CL1 M 1 2 \x01\n" READING,
                             "CL1 R 1 2 3 4 5                                         \n"}) {
        const O result = outcome("CL1", 200, body);
        assert(result.kind == O::Error && result.error == BoardError::Answer);
    }
    assert(outcome("CQ1", 503, "Quotas unavailable\n").error == BoardError::Relay);
    assert(outcome("CL1", 401, "Unauthorized\n").error == BoardError::Token);
    assert(outcome("CL1", -1, "").error == BoardError::Relay);
    assert(outcome("CL1", 502, "<html></html>\n").error == BoardError::Relay);
    assert(outcome("CL1", 404, "Not found\n").error == BoardError::Answer);
    // Codex Quotas never gets the lines of the other app.
    assert(outcome("CQ1", 200, "CQ1 M 82 192300 Opus\nCQ1 R 1 2 3 4\n").kind == O::Error);
    assert(outcome("CQ1", 200, READING).kind == O::Error);
    assert(outcome("CQ1", 503, "CQ1 W\n").kind == O::Error);
}

static void testRelayUrl() {
    char host[20];
    uint16_t port = 0;
    const char* path = "";
    assert(parseRelayUrl("https://192.168.1.20:8766/v1/quotas", host, sizeof(host), port, path));
    assert(strcmp(host, "192.168.1.20") == 0 && port == 8766 && strcmp(path, "/v1/quotas") == 0);
    assert(parseRelayUrl("https://quota.home.arpa/v1/quotas", host, sizeof(host), port, path));
    assert(strcmp(host, "quota.home.arpa") == 0 && port == 443 && strcmp(path, "/v1/quotas") == 0);
    for (const char* url : {"http://a/v1", "https:///v1", "https://a", "https://a:0/v1", "https://a:/v1",
                            "https://a:65536/v1", "https://a:99999999999/v1", "https://a:1x/v1",
                            "https://a-name-of-20-letters/v1"}) {
        assert(!parseRelayUrl(url, host, sizeof(host), port, path));
    }

    uint8_t address[4];
    assert(parseAddress("192.168.1.20", address));
    assert(address[0] == 192 && address[1] == 168 && address[2] == 1 && address[3] == 20);
    for (const char* text : {"", "1.2.3", "1.2.3.4.5", "1.2.3.256", "1.2.3.4 ", "1..2.3", "a.b.c.d",
                             "0001.2.3.4", "1.2.3.", "quota.home.arpa"}) {
        assert(!parseAddress(text, address));
    }
}

int main() {
    testStatusPolicy();
    testRelayOutcome();
    testRelayUrl();
}
