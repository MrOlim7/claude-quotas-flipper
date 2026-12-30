/**
 * Line protocol shared by the USB relay, the Wi-Fi Devboard and this app.
 *
 * Flipper -> relay   CL1?                 ask for a reading
 *                    CL1 READY            answer to a relay probe (USB)
 * relay -> Flipper   CL1?                 probe (USB)
 *                    CL1 R u r u r a      reading: used % and seconds to reset for the 5-hour
 *                                         then weekly window, and the age of the reading
 *                    CL1 D u r u r a      same, with sample values
 *                    CL1 W                a reading is on its way
 *                    CL1 E n              no reading, see QuotaError
 *
 * Every line ends with \n. An unknown percentage or delay is -1.
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define QUOTA_LINE_SIZE         48
#define QUOTA_MAX_PERCENT       999
#define QUOTA_MAX_RESET_SECONDS 864000
#define QUOTA_MAX_AGE_SECONDS   86400

#define QUOTA_REQUEST "CL1?\n"
#define QUOTA_READY   "CL1 READY\n"

typedef struct {
    int16_t used_percent;
    int32_t reset_seconds;
} QuotaWindow;

typedef struct {
    QuotaWindow windows[2];
    int32_t age_seconds;
    bool demo;
} QuotaReading;

/** Values sent on the wire. Any other code is shown as a generic error. */
typedef enum {
    QuotaErrorNone = 0,
    QuotaErrorBoardSetup = 1,
    QuotaErrorWifi = 2,
    QuotaErrorClock = 3,
    QuotaErrorRelay = 4,
    QuotaErrorToken = 5,
    QuotaErrorClaude = 6,
    QuotaErrorSignIn = 7,
} QuotaError;

typedef enum {
    QuotaMessageNone,
    QuotaMessageProbe,
    QuotaMessageReading,
    QuotaMessageWait,
    QuotaMessageError,
} QuotaMessage;

typedef struct {
    char line[QUOTA_LINE_SIZE];
    uint8_t length;
    bool overflow;
    /** Last complete reading. Only replaced by a valid one. */
    QuotaReading reading;
    /** Set with QuotaMessageError. */
    uint8_t error;
} QuotaParser;

/** Feed one received byte. Returns a message when it completes a valid line. */
QuotaMessage quota_parser_feed(QuotaParser* parser, uint8_t byte);

/** Drop a partial line, for example after a disconnection. */
void quota_parser_reset(QuotaParser* parser);
