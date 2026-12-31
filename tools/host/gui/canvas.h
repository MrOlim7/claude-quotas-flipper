/* Just enough of the Flipper canvas to compile quota_view.c on a computer. */
#pragma once

#include <stddef.h>
#include <stdint.h>

typedef struct Canvas Canvas;

typedef enum { ColorWhite, ColorBlack } Color;
typedef enum { FontPrimary, FontSecondary } Font;
typedef enum { AlignRight, AlignBottom } Align;

void canvas_clear(Canvas* canvas);
void canvas_set_color(Canvas* canvas, Color color);
void canvas_set_font(Canvas* canvas, Font font);
void canvas_draw_str(Canvas* canvas, int32_t x, int32_t y, const char* text);
void canvas_draw_str_aligned(
    Canvas* canvas,
    int32_t x,
    int32_t y,
    Align horizontal,
    Align vertical,
    const char* text);
void canvas_draw_box(Canvas* canvas, int32_t x, int32_t y, size_t width, size_t height);
void canvas_draw_frame(Canvas* canvas, int32_t x, int32_t y, size_t width, size_t height);
void canvas_draw_rframe(
    Canvas* canvas,
    int32_t x,
    int32_t y,
    size_t width,
    size_t height,
    size_t radius);
void canvas_draw_dot(Canvas* canvas, int32_t x, int32_t y);
uint16_t canvas_string_width(Canvas* canvas, const char* text);
void canvas_draw_line(Canvas* canvas, int32_t x1, int32_t y1, int32_t x2, int32_t y2);
