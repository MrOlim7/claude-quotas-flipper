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
    return relayOutcome(tag, status, body, strlen(body));
}

static void testRelayOutcome() {
    using O = Outcome;
    assert(outcome("CL1", 200, "CL1 R 27 7320 64 192300 0\n").kind == O::Forward);
    assert(outcome("CL1", 200, "CL1 D 27 7320 64 192300 0\n").kind == O::Forward);
    assert(outcome("CQ1", 200, "CQ1 R 27 7320 64 192300\n").kind == O::Forward);
    assert(outcome("CL1", 503, "CL1 W\n").kind == O::Forward);
    assert(outcome("CL1", 503, "CL1 E 7\n").kind == O::Forward);

    // Another relay, several lines, a cut line or an oversized one never reach the Flipper.
    for (const char* body : {"CQ1 R 27 7320 64 192300\n", "CL1 R 1 2 3 4 5\nCL1 R\n", "CL1 R 1 2 3 4 5",
                             "CL1 W\n", "", "\n", "<html></html>\n",
                             "CL1 R 1 2 3 4 5                                         \n"}) {
        const O result = outcome("CL1", 200, body);
        assert(result.kind == O::Error && result.error == BoardError::Relay);
    }
    assert(outcome("CQ1", 503, "Quotas unavailable\n").error == BoardError::Relay);
    assert(outcome("CL1", 401, "Unauthorized\n").error == BoardError::Token);
    assert(outcome("CL1", -1, "").error == BoardError::Relay);
    assert(outcome("CL1", 404, "Not found\n").error == BoardError::Relay);
}

int main() {
    testStatusPolicy();
    testRelayOutcome();
}
