#ifndef CLAUDE_QUOTAS_RELAY_PROTOCOL_H
#define CLAUDE_QUOTAS_RELAY_PROTOCOL_H

#include <cstddef>
#include <cstdint>
#include <cstring>

// Plain C++ without Arduino, so that it is tested on a computer.
// The line format is described in flipper/quota_protocol.h.

constexpr size_t kLineLimit = 48;
constexpr size_t kModelLines = 4;
constexpr size_t kAnswerLimit = (kModelLines + 1) * kLineLimit;
constexpr size_t kTagLength = 3;  // "CL1" or "CQ1"

// QuotaError values of the Claude Quotas app. 6 and 7 come from the relay.
enum class BoardError : uint8_t {
    Setup = 1,
    Wifi = 2,
    Clock = 3,
    Relay = 4,  // No connection, or it was cut.
    Token = 5,
    Name = 8,
    Certificate = 9,
    Answer = 10,  // Something else than the relay answers.
};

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
    if (length <= kTagLength + 2 || length >= kLineLimit || line[length - 1] != '\n' ||
        memcmp(line, tag, kTagLength) != 0 || line[kTagLength] != ' ' ||
        strchr(kinds, line[kTagLength + 1]) == nullptr) {
        return false;
    }
    for (size_t i = 0; i < length - 1; ++i) {
        if (line[i] < ' ' || line[i] > '~') return false;
    }
    return true;
}

// Accepts a reading, after up to four model lines when `models` is true.
inline bool validReading(const char* tag, bool models, const char* body, size_t length) {
    for (size_t count = 0; models && count < kModelLines; ++count) {
        const char* end = static_cast<const char*>(memchr(body, '\n', length));
        const size_t size = end ? end - body + 1 : 0;
        if (!validLine(tag, "M", body, size)) break;
        body += size;
        length -= size;
    }
    return validLine(tag, "RD", body, length);
}

// `status` is an HTTP status, or a negative number when the exchange was cut.
inline Outcome relayOutcome(const char* tag, bool detailed, int status, const char* body,
                            size_t length) {
    if (status == 200 && validReading(tag, detailed, body, length)) return Outcome::forward();
    // The Claude relay explains why it has no reading. The Codex relay sends plain text.
    if (status == 503 && detailed && validLine(tag, "WE", body, length)) return Outcome::forward();
    if (status == 401) return Outcome::failure(BoardError::Token);
    if (status <= 0 || status >= 500) return Outcome::failure(BoardError::Relay);
    return Outcome::failure(BoardError::Answer);
}

// Splits https://host[:port]/path. `host` receives a terminated copy, `path` points into `url`.
inline bool parseRelayUrl(const char* url, char* host, size_t hostSize, uint16_t& port,
                          const char*& path) {
    static const char scheme[] = "https://";
    if (strncmp(url, scheme, sizeof(scheme) - 1) != 0) return false;
    url += sizeof(scheme) - 1;
    const size_t length = strcspn(url, ":/");
    if (length == 0 || length >= hostSize) return false;
    memcpy(host, url, length);
    host[length] = '\0';
    url += length;
    uint32_t number = 443;
    if (*url == ':') {
        number = 0;
        for (++url; *url >= '0' && *url <= '9'; ++url) {
            number = number * 10 + (*url - '0');
            if (number > 65535) return false;
        }
    }
    port = static_cast<uint16_t>(number);
    path = url;
    return number > 0 && *url == '/';
}

// Reads an IPv4 address such as 192.168.1.20. Anything else is a DNS name.
inline bool parseAddress(const char* text, uint8_t (&address)[4]) {
    for (int i = 0; i < 4; ++i) {
        if (i > 0 && *text++ != '.') return false;
        unsigned number = 0;
        int digits = 0;
        for (; *text >= '0' && *text <= '9'; ++text) {
            number = number * 10 + (*text - '0');
            if (++digits > 3 || number > 255) return false;
        }
        if (digits == 0) return false;
        address[i] = static_cast<uint8_t>(number);
    }
    return *text == '\0';
}

#endif
