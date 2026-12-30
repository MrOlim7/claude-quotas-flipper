#pragma once

#include <stdbool.h>

typedef struct {
    int ports;
} FuriHalUsbInterface;

extern FuriHalUsbInterface usb_cdc_single;
extern FuriHalUsbInterface usb_cdc_dual;

bool furi_hal_usb_set_config(FuriHalUsbInterface* interface, void* context);
