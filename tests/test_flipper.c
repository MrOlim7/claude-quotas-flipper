/* Parser and screen text of the Flipper app, run on a computer by test_native.py. */
#include "quota_protocol.h"
#include "quota_view.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(condition)                                                  \
    do {                                                                  \
        if(!(condition)) {                                                \
            fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #condition); \
            exit(1);                                                      \
        }                                                                 \
    } while(0)
#define CHECK_TEXT(actual, expected)                                                  \
    do {                                                                              \
        if(strcmp(actual, expected) != 0) {                                           \
            fprintf(stderr, "%s:%d: \"%s\" != \"%s\"\n", __FILE__, __LINE__, actual, expected); \
            exit(1);                                                                  \
        }                                                                             \
    } while(0)

static QuotaMessage feed(QuotaParser* parser, const char* bytes, size_t length) {
    QuotaMessage last = QuotaMessageNone;
    for(size_t i = 0; i < length; i++) {
        const QuotaMessage message = quota_parser_feed(parser, bytes[i]);
        if(message != QuotaMessageNone) last = message;
    }
    return last;
}

static QuotaMessage feed_text(QuotaParser* parser, const char* text) {
    return feed(parser, text, strlen(text));
}

static void test_parser(void) {
    QuotaParser parser = {0};

    CHECK(feed_text(&parser, "CL1 R 27 7320 64 192300 12\n") == QuotaMessageReading);
    CHECK(parser.reading.windows[0].used_percent == 27);
    CHECK(parser.reading.windows[0].reset_seconds == 7320);
    CHECK(parser.reading.windows[1].used_percent == 64);
    CHECK(parser.reading.windows[1].reset_seconds == 192300);
    CHECK(parser.reading.age_seconds == 12);
    CHECK(!parser.reading.demo);

    static const char* const rejected[] = {
        "CL1 R 1 2 3 4\n",
        "CL1 R 1 2 3 4 5 6\n",
        "CL1 R 1 2 3 4 5 \n",
        "CL1 R 1 2 3 4 -1\n",
        "CL1 R -1 2 3 4 5\n",
        "CL1 R -2 -1 3 4 5\n",
        "CL1 R 1000 2 3 4 5\n",
        "CL1 R 1 864001 3 4 5\n",
        "CL1 R 1 2 3 4 86401\n",
        "CL1 R 1 99999999999999999999 3 4 5\n",
        "CL1 R 1  2 3 4 5\n",
        "CL1 R 1 2 3 4 5\r\n",
        "CL1 X 1 2 3 4 5\n",
        "CQ1 R 1 2 3 4\n",
        "CL1 E 0\n",
        "CL1 E 256\n",
        "CL1 E\n",
        "CL1 E 6 6\n",
        "CL1 R 1 2 3 4 0000000000000000000000000000000000000000000000000005\n",
        "\n",
    };
    for(size_t i = 0; i < sizeof(rejected) / sizeof(rejected[0]); i++) {
        CHECK(feed_text(&parser, rejected[i]) == QuotaMessageNone);
    }
    static const char with_nul[] = "CL1 R 1\0 2 3 4 5\n";
    CHECK(feed(&parser, with_nul, sizeof(with_nul) - 1) == QuotaMessageNone);
    // A refused line changes nothing, and the next one is read normally.
    CHECK(parser.reading.windows[0].used_percent == 27);

    CHECK(feed_text(&parser, "CL1 D 1 -1 -1 -1 0") == QuotaMessageNone);
    CHECK(feed_text(&parser, "\n") == QuotaMessageReading);
    CHECK(parser.reading.demo && parser.reading.windows[0].reset_seconds == -1);
    CHECK(parser.reading.windows[1].used_percent == -1);
    CHECK(feed_text(&parser, "CL1 R 999 864000 999 864000 86400\n") == QuotaMessageReading);

    CHECK(feed_text(&parser, "CL1?\n") == QuotaMessageProbe);
    CHECK(feed_text(&parser, "CL1 W\n") == QuotaMessageWait);
    CHECK(feed_text(&parser, "CL1 E 7\n") == QuotaMessageError && parser.error == 7);

    feed_text(&parser, "CL1 R 9");
    quota_parser_reset(&parser);
    CHECK(feed_text(&parser, "CL1 W\n") == QuotaMessageWait);
}

static void test_view(void) {
    QuotaView view, same;
    QuotaState state = {0};
    quota_view_build(&view, &state);
    CHECK_TEXT(view.status, "Close qFlipper");
    CHECK_TEXT(view.rows[0].value, "--");
    CHECK_TEXT(view.rows[1].value, "--");
    CHECK(view.rows[0].bar == 0);

    state.port_open = true;
    quota_view_build(&view, &state);
    CHECK_TEXT(view.status, "Start PC relay");
    state.linked = true;
    quota_view_build(&view, &state);
    CHECK_TEXT(view.status, "Please wait...");
    CHECK_TEXT(view.hint, "OK Reset");

    state.has_reading = true;
    state.reading = (QuotaReading){.windows = {{27, 7320}, {64, 192300}}, .age_seconds = 100};
    quota_view_build(&view, &state);
    CHECK_TEXT(view.title, "Claude");
    CHECK_TEXT(view.mode, "Remaining");
    CHECK_TEXT(view.rows[0].value, "73%");
    CHECK_TEXT(view.rows[1].value, "36%");
    CHECK(view.rows[0].bar == (73 * QUOTA_BAR_WIDTH + 50) / 100);
    CHECK_TEXT(view.status, "Live via USB");
    CHECK_TEXT(view.hint, "OK Reset");

    // The same second changes nothing on screen.
    state.elapsed = 1;
    quota_view_build(&same, &state);
    CHECK(memcmp(&view, &same, sizeof(view)) == 0);

    state.show_used = true;
    quota_view_build(&view, &state);
    CHECK_TEXT(view.mode, "Used");
    CHECK_TEXT(view.rows[0].value, "27%");

    state.elapsed = 0;
    state.details = true;
    quota_view_build(&view, &state);
    CHECK_TEXT(view.title, "Time to reset");
    CHECK_TEXT(view.rows[0].value, "2h 02");
    CHECK_TEXT(view.rows[1].value, "2d 5h");
    CHECK_TEXT(view.hint, "OK Quotas");
    state.elapsed = 7320 - 60;
    quota_view_build(&view, &state);
    CHECK_TEXT(view.rows[0].value, "1 min");
    state.elapsed = 7320;
    quota_view_build(&view, &state);
    CHECK_TEXT(view.rows[0].value, "Checking");

    // Old values are always shown with their age and the reason.
    state.wifi = true;
    state.error = QuotaErrorRelay;
    state.elapsed = 200;
    quota_view_build(&view, &state);
    CHECK_TEXT(view.status, "Relay offline");
    CHECK_TEXT(view.hint, "5m ago");
    state.elapsed = 3 * 3600;
    quota_view_build(&view, &state);
    CHECK_TEXT(view.hint, "3h ago");
    state.elapsed = 90000;
    quota_view_build(&view, &state);
    CHECK_TEXT(view.hint, ">1d ago");
    state.elapsed = 0;
    state.reading.age_seconds = 0;
    state.linked = false;
    quota_view_build(&view, &state);
    CHECK_TEXT(view.status, "No Devboard");
    CHECK_TEXT(view.hint, "<1m ago");
    state.linked = true;
    state.error = QuotaErrorNone;
    state.waiting = true;
    quota_view_build(&view, &state);
    CHECK_TEXT(view.status, "Please wait...");
    CHECK_TEXT(view.hint, "<1m ago");
    state.waiting = false;

    state.reading.demo = true;
    quota_view_build(&view, &state);
    CHECK_TEXT(view.status, "Demo mode");
    state.reading.demo = false;
    state.reading.windows[0] = (QuotaWindow){-1, -1};
    state.details = false;
    quota_view_build(&view, &state);
    CHECK_TEXT(view.rows[0].value, "--");
    CHECK_TEXT(view.status, "Live via Wi-Fi");
    state.reading.windows[1] = (QuotaWindow){-1, -1};
    quota_view_build(&view, &state);
    CHECK_TEXT(view.status, "No plan limits");

    // Above 100% used: never a negative remainder, never a bar out of its frame.
    state.reading.windows[0] = (QuotaWindow){104, 60};
    quota_view_build(&view, &state);
    CHECK_TEXT(view.rows[0].value, "104%");
    CHECK(view.rows[0].bar == QUOTA_BAR_WIDTH);
    state.show_used = false;
    quota_view_build(&view, &state);
    CHECK_TEXT(view.rows[0].value, "0%");
    CHECK(view.rows[0].bar == 0);

    state.french = true;
    quota_view_build(&view, &state);
    CHECK_TEXT(view.mode, "Restant");
    CHECK_TEXT(view.status, "Direct Wi-Fi");
    state.error = 42;
    quota_view_build(&view, &state);
    CHECK_TEXT(view.status, "Erreur relais");
    CHECK_TEXT(view.hint, "il y a <1m");
}

int main(int argc, char** argv) {
    if(argc == 1) {
        test_parser();
        test_view();
        return 0;
    }
    (void)argv;

    // With an argument: print what the app understands from standard input.
    QuotaParser parser = {0};
    int byte;
    while((byte = getchar()) != EOF) {
        const QuotaMessage message = quota_parser_feed(&parser, byte);
        const QuotaReading* reading = &parser.reading;
        if(message == QuotaMessageReading) {
            printf(
                "%s %d %d %d %d %d\n",
                reading->demo ? "demo" : "reading",
                reading->windows[0].used_percent,
                (int)reading->windows[0].reset_seconds,
                reading->windows[1].used_percent,
                (int)reading->windows[1].reset_seconds,
                (int)reading->age_seconds);
        } else if(message == QuotaMessageError) {
            printf("error %d\n", parser.error);
        } else if(message != QuotaMessageNone) {
            printf("%s\n", message == QuotaMessageProbe ? "probe" : "wait");
        }
    }
    return 0;
}
