/** Turns the app state into the exact text and bars on screen, then draws them. */
#pragma once

#include "quota_protocol.h"

#include <gui/canvas.h>

#define QUOTA_BAR_WIDTH 116

typedef struct {
    /* Choices kept between launches. */
    bool wifi;
    bool french;
    bool show_used;

    bool details;
    /** The USB or GPIO port is open. */
    bool port_open;
    /** The other side is present and answering. */
    bool linked;
    /** A reading is on its way. The one on screen, if any, is old. */
    bool waiting;
    /** QuotaError, or QuotaErrorNone. */
    uint8_t error;
    bool has_reading;
    QuotaReading reading;
    /** Seconds since the reading was received. */
    uint32_t elapsed;
} QuotaState;

typedef struct {
    char title[16];
    char mode[12];
    struct {
        char label[16];
        char value[12];
        uint8_t bar;
    } rows[2];
    bool show_bars;
    char status[24];
    char hint[16];
} QuotaView;

/** Two equal views draw the same pixels, so memcmp() tells whether to redraw. */
void quota_view_build(QuotaView* view, const QuotaState* state);

void quota_view_draw(Canvas* canvas, const QuotaView* view);
