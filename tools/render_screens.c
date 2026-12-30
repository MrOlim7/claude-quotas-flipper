/* Draws the app's screens with the Flipper's own fonts. Built by render_screens.py. */
#include "quota_view.h"

#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <u8g2.h>

struct Canvas {
    u8g2_t fb;
};

/* Same calls as applications/services/gui/canvas.c in the official firmware. */
void canvas_clear(Canvas* canvas) {
    u8g2_ClearBuffer(&canvas->fb);
}
void canvas_set_color(Canvas* canvas, Color color) {
    u8g2_SetDrawColor(&canvas->fb, color);
}
void canvas_set_font(Canvas* canvas, Font font) {
    u8g2_SetFontMode(&canvas->fb, 1);
    u8g2_SetFont(
        &canvas->fb, font == FontPrimary ? u8g2_font_helvB08_tr : u8g2_font_haxrcorp4089_tr);
}
void canvas_draw_str(Canvas* canvas, int32_t x, int32_t y, const char* text) {
    u8g2_DrawUTF8(&canvas->fb, x, y, text);
}
void canvas_draw_str_aligned(
    Canvas* canvas,
    int32_t x,
    int32_t y,
    Align horizontal,
    Align vertical,
    const char* text) {
    (void)horizontal, (void)vertical;
    u8g2_DrawUTF8(&canvas->fb, x - u8g2_GetUTF8Width(&canvas->fb, text), y, text);
}
void canvas_draw_box(Canvas* canvas, int32_t x, int32_t y, size_t width, size_t height) {
    u8g2_DrawBox(&canvas->fb, x, y, width, height);
}
void canvas_draw_frame(Canvas* canvas, int32_t x, int32_t y, size_t width, size_t height) {
    u8g2_DrawFrame(&canvas->fb, x, y, width, height);
}
void canvas_draw_line(Canvas* canvas, int32_t x1, int32_t y1, int32_t x2, int32_t y2) {
    u8g2_DrawLine(&canvas->fb, x1, y1, x2, y2);
}

static Canvas canvas;
static uint8_t buffer[128 * 64 / 8];

static void save(const char* name, const QuotaState* state) {
    QuotaView view;
    quota_view_build(&view, state);
    canvas_set_color(&canvas, ColorBlack);
    quota_view_draw(&canvas, &view);

    char path[64];
    snprintf(path, sizeof(path), "%s.pbm", name);
    FILE* file = fopen(path, "wb");
    if(!file) exit(1);
    fprintf(file, "P1\n128 64\n");
    for(int y = 0; y < 64; y++) {
        for(int x = 0; x < 128; x++) {
            fputs(buffer[y / 8 * 128 + x] & (1u << (y % 8)) ? "1 " : "0 ", file);
        }
        fputc('\n', file);
    }
    fclose(file);
}

static bool fits(Font font, const char* left, const char* right) {
    canvas_set_font(&canvas, font);
    const int left_width = u8g2_GetUTF8Width(&canvas.fb, left);
    canvas_set_font(&canvas, FontSecondary);
    const int right_width = u8g2_GetUTF8Width(&canvas.fb, right);
    if(left_width + right_width + 3 <= 120) return true;
    fprintf(stderr, "Too wide: \"%s\" + \"%s\"\n", left, right);
    return false;
}

/* Every text the app can put side by side must leave a gap. */
static bool check_layout(void) {
    static const int32_t resets[] = {-1, 0, 60, 3599, 86399, 863999};
    static const uint32_t ages[] = {0, 59 * 60, 23 * 3600, 90000};
    bool ok = true;
    for(int flags = 0; flags < 128; flags++) {
        for(int error = 0; error <= 8; error++) {
            for(int reset = 0; reset < 6; reset++) {
                for(int age = 0; age < 4; age++) {
                    QuotaState state = {
                        .wifi = flags & 1,
                        .french = flags & 2,
                        .show_used = flags & 4,
                        .details = flags & 8,
                        .port_open = flags & 16,
                        .linked = flags & 32,
                        .has_reading = flags & 64,
                        .error = error,
                        .reading = {.windows = {{999, resets[reset]}, {999, resets[reset]}}},
                    };
                    state.reading.age_seconds = ages[age];
                    QuotaView view;
                    quota_view_build(&view, &state);
                    ok = fits(FontPrimary, view.title, view.mode) && ok;
                    ok = fits(FontSecondary, view.rows[0].label, view.rows[0].value) && ok;
                    ok = fits(FontSecondary, view.rows[1].label, view.rows[1].value) && ok;
                    ok = fits(FontSecondary, view.status, view.hint) && ok;
                    if(!ok) return false;
                }
            }
        }
    }
    return ok;
}

int main(void) {
    u8g2_SetupDisplay(
        &canvas.fb, u8x8_dummy_cb, u8x8_dummy_cb, u8x8_dummy_cb, u8x8_dummy_cb);
    static const u8x8_display_info_t display = {
        .tile_width = 16, .tile_height = 8, .pixel_width = 128, .pixel_height = 64};
    canvas.fb.u8x8.display_info = &display;
    u8g2_SetupBuffer(&canvas.fb, buffer, 8, u8g2_ll_hvline_vertical_top_lsb, U8G2_R0);
    if(!check_layout()) return 1;

    QuotaState state = {
        .port_open = true,
        .linked = true,
        .has_reading = true,
        .reading = {.windows = {{27, 7320}, {64, 192300}}},
    };
    save("quotas", &state);
    state.show_used = true;
    save("used", &state);
    state.show_used = false;
    state.details = true;
    save("reset", &state);

    state.details = false;
    state.wifi = true;
    save("wifi", &state);
    state.french = true;
    save("francais", &state);
    state.french = false;
    state.error = QuotaErrorRelay;
    state.elapsed = 600;
    save("offline", &state);
    return 0;
}
