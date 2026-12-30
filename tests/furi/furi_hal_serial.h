#pragma once

#include <furi.h>

typedef struct FuriHalSerialHandle FuriHalSerialHandle;
typedef enum { FuriHalSerialRxEventData = 1 } FuriHalSerialRxEvent;
typedef void (*FuriHalSerialAsyncRxCallback)(FuriHalSerialHandle*, FuriHalSerialRxEvent, void*);

void furi_hal_serial_init(FuriHalSerialHandle* handle, uint32_t baud);
void furi_hal_serial_deinit(FuriHalSerialHandle* handle);
void furi_hal_serial_tx(FuriHalSerialHandle* handle, const uint8_t* data, size_t size);
void furi_hal_serial_async_rx_start(
    FuriHalSerialHandle* handle,
    FuriHalSerialAsyncRxCallback callback,
    void* context,
    bool report_errors);
void furi_hal_serial_async_rx_stop(FuriHalSerialHandle* handle);
uint8_t furi_hal_serial_async_rx(FuriHalSerialHandle* handle);
