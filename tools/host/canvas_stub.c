/* Canvas that draws nothing, for the tests that only look at the text. */
#include <gui/canvas.h>

void canvas_clear(Canvas* canvas) {
    (void)canvas;
}
void canvas_set_color(Canvas* canvas, Color color) {
    (void)canvas, (void)color;
}
void canvas_set_font(Canvas* canvas, Font font) {
    (void)canvas, (void)font;
}
void canvas_draw_str(Canvas* canvas, int32_t x, int32_t y, const char* text) {
    (void)canvas, (void)x, (void)y, (void)text;
}
void canvas_draw_str_aligned(
    Canvas* canvas,
    int32_t x,
    int32_t y,
    Align horizontal,
    Align vertical,
    const char* text) {
    (void)canvas, (void)x, (void)y, (void)horizontal, (void)vertical, (void)text;
}
void canvas_draw_box(Canvas* canvas, int32_t x, int32_t y, size_t width, size_t height) {
    (void)canvas, (void)x, (void)y, (void)width, (void)height;
}
void canvas_draw_frame(Canvas* canvas, int32_t x, int32_t y, size_t width, size_t height) {
    (void)canvas, (void)x, (void)y, (void)width, (void)height;
}
void canvas_draw_rframe(
    Canvas* canvas,
    int32_t x,
    int32_t y,
    size_t width,
    size_t height,
    size_t radius) {
    (void)canvas, (void)x, (void)y, (void)width, (void)height, (void)radius;
}
void canvas_draw_dot(Canvas* canvas, int32_t x, int32_t y) {
    (void)canvas, (void)x, (void)y;
}
uint16_t canvas_string_width(Canvas* canvas, const char* text) {
    (void)canvas, (void)text;
    return 0;
}
void canvas_draw_line(Canvas* canvas, int32_t x1, int32_t y1, int32_t x2, int32_t y2) {
    (void)canvas, (void)x1, (void)y1, (void)x2, (void)y2;
}
