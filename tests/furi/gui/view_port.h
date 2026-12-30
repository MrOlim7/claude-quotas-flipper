#pragma once

#include <gui/canvas.h>

typedef enum {
    InputKeyUp,
    InputKeyDown,
    InputKeyRight,
    InputKeyLeft,
    InputKeyOk,
    InputKeyBack,
    InputKeyMAX,
} InputKey;
typedef enum { InputTypePress, InputTypeRelease, InputTypeShort, InputTypeLong } InputType;
typedef struct {
    InputKey key;
    InputType type;
} InputEvent;

typedef struct ViewPort ViewPort;
typedef void (*ViewPortDrawCallback)(Canvas* canvas, void* context);
typedef void (*ViewPortInputCallback)(InputEvent* event, void* context);

ViewPort* view_port_alloc(void);
void view_port_free(ViewPort* view_port);
void view_port_update(ViewPort* view_port);
void view_port_draw_callback_set(ViewPort* view_port, ViewPortDrawCallback callback, void* context);
void view_port_input_callback_set(
    ViewPort* view_port,
    ViewPortInputCallback callback,
    void* context);
