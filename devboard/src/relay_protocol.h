#ifndef CLAUDE_QUOTAS_RELAY_PROTOCOL_H
#define CLAUDE_QUOTAS_RELAY_PROTOCOL_H

#include <cstddef>
#include <cstdint>
#include <cstring>

// Plain C++ without Arduino, so that it is tested on a computer.
// The line format is described in flipper/quota_protocol.h.

constexpr size_t kLineLimit = 48;
constexpr size_t kTagLength = 3;  // "CL1" or "CQ1"

// QuotaError values of the Claude Quotas app.
enum class BoardError : uint8_t { Setup = 1, Wifi = 2, Clock = 3, Relay = 4, Token = 5 };

// What a request from the Flipper leads to.
struct Outcome {
    enum Kind { Forward, Wait, Error } kind;
    BoardError error;

    static Outcome forward() { return {Forward, BoardError::Relay}; }
    static Outcome wait() { return {Wait, BoardError::Relay}; }
    static Outcome failure(BoardError error) { return {Error, error}; }
};

// Accepts exactly one line with this tag, followed by a space and one of these kinds.
inline bool validLine(const char* tag, const char* kinds, const char* line, size_t length) {
    return length > kTagLength + 2 && length < kLineLimit && memcmp(line, tag, kTagLength) == 0 &&
           line[kTagLength] == ' ' && line[kTagLength + 1] != '\0' &&
           strchr(kinds, line[kTagLength + 1]) != nullptr && line[length - 1] == '\n' &&
           memchr(line, '\n', length - 1) == nullptr;
}

// `status` is an HTTP status, or a negative number when the relay was not reached.
inline Outcome relayOutcome(const char* tag, int status, const char* body, size_t length) {
    if (status == 200 && validLine(tag, "RD", body, length)) return Outcome::forward();
    // The Claude relay explains why it has no reading. The Codex relay sends plain text.
    if (status == 503 && validLine(tag, "WE", body, length)) return Outcome::forward();
    if (status == 401) return Outcome::failure(BoardError::Token);
    return Outcome::failure(BoardError::Relay);
}

#endif
