#pragma once

#include <stdint.h>

#define CDC_DATA_SZ 64

typedef enum { CdcStateDisconnected, CdcStateConnected } CdcState;
typedef enum { CdcCtrlLineDTR = 1 } CdcCtrlLine;

typedef struct {
    void (*tx_ep_callback)(void* context);
    void (*rx_ep_callback)(void* context);
    void (*state_callback)(void* context, CdcState state);
    void (*ctrl_line_callback)(void* context, CdcCtrlLine state);
    void (*config_callback)(void* context, void* config);
} CdcCallbacks;

void furi_hal_cdc_set_callbacks(uint8_t port, CdcCallbacks* callbacks, void* context);
uint8_t furi_hal_cdc_get_ctrl_line_state(uint8_t port);
void furi_hal_cdc_send(uint8_t port, uint8_t* data, uint16_t size);
int32_t furi_hal_cdc_receive(uint8_t port, uint8_t* data, uint16_t size);
