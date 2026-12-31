/* Draws the app's screens with the Flipper's own fonts. Built by render_screens.py. */
#include "quota_view.h"

#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <u8g2.h>

#define WIDTH  128
#define HEIGHT 64

struct Canvas {
    u8g2_t fb;
};

static Canvas canvas;
static uint8_t buffer[WIDTH * HEIGHT / 8];

/*
 * Every element is drawn alone first. Two elements may never share a pixel, and a text needs one
 * free pixel all around. The title bar background is the only exception.
 */
static uint8_t ink[WIDTH * HEIGHT / 8];
static Color color;
static bool overlap;

static bool pixel(const uint8_t* pixels, int x, int y) {
    return x >= 0 && x < WIDTH && pixels[y / 8 * WIDTH + x] & (1u << (y % 8));
}

static uint8_t screen[sizeof(buffer)];

static void begin_element(void) {
    memcpy(screen, buffer, sizeof(buffer));
    memset(buffer, 0, sizeof(buffer));
    u8g2_SetDrawColor(&canvas.fb, 1);
}

static void end_element(bool text) {
    for(size_t i = 0; i < sizeof(buffer); i++) {
        uint8_t near = buffer[i];
        if(text) {
            if(i % WIDTH > 0) near |= buffer[i - 1];
            if(i % WIDTH < WIDTH - 1) near |= buffer[i + 1];
            near |= buffer[i] << 1 | buffer[i] >> 1;
            if(i >= WIDTH) near |= buffer[i - WIDTH] >> 7;
            if(i + WIDTH < sizeof(buffer)) near |= buffer[i + WIDTH] << 7;
        }
        if(near & ink[i]) overlap = true;
    }
    for(size_t i = 0; i < sizeof(buffer); i++) {
        ink[i] |= buffer[i];
        buffer[i] = color == ColorWhite ? screen[i] & ~buffer[i] : screen[i] | buffer[i];
    }
}

/* Same calls as applications/services/gui/canvas.c in the official firmware. */
void canvas_clear(Canvas* c) {
    u8g2_ClearBuffer(&c->fb);
    memset(ink, 0, sizeof(ink));
    overlap = false;
    color = ColorBlack;
}
void canvas_set_color(Canvas* c, Color value) {
    (void)c;
    color = value;
}
void canvas_set_font(Canvas* c, Font font) {
    u8g2_SetFontMode(&c->fb, 1);
    u8g2_SetFont(&c->fb, font == FontPrimary ? u8g2_font_helvB08_tr : u8g2_font_haxrcorp4089_tr);
}
uint16_t canvas_string_width(Canvas* c, const char* text) {
    return u8g2_GetUTF8Width(&c->fb, text);
}
void canvas_draw_str(Canvas* c, int32_t x, int32_t y, const char* text) {
    // A "g" goes two pixels below the baseline.
    if(x < 0 || x + canvas_string_width(c, text) > WIDTH || y > HEIGHT - 2) overlap = true;
    begin_element();
    u8g2_DrawUTF8(&c->fb, x, y, text);
    end_element(true);
}
void canvas_draw_str_aligned(
    Canvas* c,
    int32_t x,
    int32_t y,
    Align horizontal,
    Align vertical,
    const char* text) {
    (void)horizontal, (void)vertical;
    canvas_draw_str(c, x - canvas_string_width(c, text), y, text);
}
void canvas_draw_box(Canvas* c, int32_t x, int32_t y, size_t width, size_t height) {
    if(width == WIDTH) {
        u8g2_SetDrawColor(&c->fb, 1);
        u8g2_DrawBox(&c->fb, x, y, width, height);
        return;
    }
    begin_element();
    u8g2_DrawBox(&c->fb, x, y, width, height);
    end_element(false);
}
void canvas_draw_rframe(
    Canvas* c,
    int32_t x,
    int32_t y,
    size_t width,
    size_t height,
    size_t radius) {
    begin_element();
    u8g2_DrawRFrame(&c->fb, x, y, width, height, radius);
    end_element(false);
}
void canvas_draw_dot(Canvas* c, int32_t x, int32_t y) {
    begin_element();
    u8g2_DrawPixel(&c->fb, x, y);
    end_element(false);
}
void canvas_draw_line(Canvas* c, int32_t x1, int32_t y1, int32_t x2, int32_t y2) {
    begin_element();
    u8g2_DrawLine(&c->fb, x1, y1, x2, y2);
    end_element(false);
}

static bool draw(const QuotaState* state) {
    QuotaView view;
    quota_view_build(&view, state);
    quota_view_draw(&canvas, &view);
    if(overlap) {
        fprintf(
            stderr, "Overlap: %s / %s | %s %s | %s %s | %s / %s\n", view.title, view.mode,
            view.rows[0].label, view.rows[0].value, view.rows[1].label, view.rows[1].value,
            view.status, view.hint);
    }
    return !overlap;
}

static void save(const char* name, const QuotaState* state) {
    if(!draw(state)) exit(1);
    char path[64];
    snprintf(path, sizeof(path), "%s.pbm", name);
    FILE* file = fopen(path, "wb");
    if(!file) exit(1);
    fprintf(file, "P1\n%d %d\n", WIDTH, HEIGHT);
    for(int y = 0; y < HEIGHT; y++) {
        for(int x = 0; x < WIDTH; x++) {
            fputs(pixel(buffer, x, y) ? "1 " : "0 ", file);
        }
        fputc('\n', file);
    }
    fclose(file);
}

/* Every combination of texts the app can put on a screen. */
static bool check_layout(void) {
    static const int32_t resets[] = {-1, 0, 59, 3599, 86399, 863999};
    static const uint32_t ages[] = {0, 59 * 60, 23 * 3600, 90000};
    static const int16_t percents[] = {-1, 0, 999};
    int screens = 0;
    bool ok = true;
    for(int flags = 0; flags < 128; flags++) {
        for(int error = 0; error <= 11; error++) {
            for(int value = 0; value < 6 * 3; value++) {
                const QuotaWindow window = {
                    percents[value % 3], percents[value % 3] < 0 ? -1 : resets[value / 3]};
                for(int page = 0; page < 3; page++) {
                    QuotaState state = {
                        .wifi = flags & 1,
                        .french = flags & 2,
                        .show_used = flags & 4,
                        .details = flags & 8,
                        .port_open = flags & 16,
                        .linked = flags & 32,
                        .has_reading = flags & 64,
                        .error = error,
                        .page = page,
                        .reading = {
                            .windows = {window, window},
                            .models = {{"Sonnet 4.6", window}, {"WWWWWWWWWWWW", window},
                                       {"Opus", window}, {"gggggggggggg", window}},
                            .model_count = 4,
                            .age_seconds = ages[value % 4],
                        },
                    };
                    ok = draw(&state) && ok;
                    screens++;
                }
            }
        }
    }
    if(ok) printf("%d screens checked, no overlap\n", screens);
    return ok;
}

int main(void) {
    u8g2_SetupDisplay(
        &canvas.fb, u8x8_dummy_cb, u8x8_dummy_cb, u8x8_dummy_cb, u8x8_dummy_cb);
    static const u8x8_display_info_t display = {
        .tile_width = 16, .tile_height = 8, .pixel_width = WIDTH, .pixel_height = HEIGHT};
    canvas.fb.u8x8.display_info = &display;
    u8g2_SetupBuffer(&canvas.fb, buffer, 8, u8g2_ll_hvline_vertical_top_lsb, U8G2_R0);
    if(!check_layout()) return 1;

    QuotaState state = {
        .port_open = true,
        .linked = true,
        .has_reading = true,
        .reading = {
            .windows = {{27, 7320}, {64, 192300}},
            .models = {{"Opus", {82, 192300}}, {"Sonnet", {35, 192300}}},
            .model_count = 2,
        },
    };
    save("quotas", &state);
    state.page = 1;
    save("models", &state);
    state.page = 0;
    state.show_used = true;
    save("used", &state);
    state.show_used = false;
    state.details = true;
    save("reset", &state);
    state.page = 1;
    state.french = true;
    save("reset-francais", &state);

    state.details = false;
    save("modeles", &state);
    state.page = 0;
    state.wifi = true;
    save("francais", &state);
    state.french = false;
    save("wifi", &state);
    state.reading.model_count = 0;
    save("without-models", &state);
    state.reading.windows[0] = (QuotaWindow){0, -1};
    state.reading.windows[1] = (QuotaWindow){-1, -1};
    save("no-data", &state);
    state.details = true;
    save("no-data-reset", &state);
    state.details = false;
    state.reading.windows[0] = (QuotaWindow){27, 300};
    state.reading.windows[1] = (QuotaWindow){64, 192300};
    state.elapsed = 600;
    state.waiting = true;
    save("checking", &state);
    state.waiting = false;
    state.reading.windows[0] = (QuotaWindow){27, 7320};

    static const struct {
        const char* name;
        uint8_t error;
    } errors[] = {
        {"error-relay", QuotaErrorRelay}, {"error-name", QuotaErrorName},
        {"error-certificate", QuotaErrorCertificate}, {"error-answer", QuotaErrorAnswer},
        {"error-token", QuotaErrorToken}, {"error-claude", QuotaErrorClaude},
        {"error-sign-in", QuotaErrorSignIn}, {"error-wifi", QuotaErrorWifi},
    };
    for(size_t i = 0; i < sizeof(errors) / sizeof(errors[0]); i++) {
        state.error = errors[i].error;
        state.french = i % 2;
        save(errors[i].name, &state);
    }
    state = (QuotaState){.wifi = true, .port_open = true};
    save("no-devboard", &state);
    state = (QuotaState){0};
    save("usb-busy", &state);
    return 0;
}
