/* A tiny stand-in for the Flipper system: just what claude_quotas.c calls. See test_app.c. */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define UNUSED(x)       (void)(x)
#define MIN(a, b)       ((a) < (b) ? (a) : (b))
#define FuriWaitForever 0xFFFFFFFFU
#define FuriFlagWaitAny 0U
#define FuriFlagError   0x80000000U

typedef void* FuriThreadId;
typedef struct FuriMutex FuriMutex;
typedef struct FuriStreamBuffer FuriStreamBuffer;
typedef enum { FuriMutexTypeNormal } FuriMutexType;

/* The firmware's malloc() clears memory. */
#define malloc(size) calloc(1, size)

void* furi_record_open(const char* name);
void furi_record_close(const char* name);
FuriThreadId furi_thread_get_current_id(void);
uint32_t furi_thread_flags_set(FuriThreadId thread, uint32_t flags);
uint32_t furi_thread_flags_wait(uint32_t flags, uint32_t options, uint32_t timeout);
uint32_t furi_get_tick(void);
uint32_t furi_kernel_get_tick_frequency(void);
FuriMutex* furi_mutex_alloc(FuriMutexType type);
void furi_mutex_free(FuriMutex* mutex);
int furi_mutex_acquire(FuriMutex* mutex, uint32_t timeout);
int furi_mutex_release(FuriMutex* mutex);
FuriStreamBuffer* furi_stream_buffer_alloc(size_t size, size_t trigger);
void furi_stream_buffer_free(FuriStreamBuffer* stream);
size_t furi_stream_buffer_send(FuriStreamBuffer* stream, const void* data, size_t size, uint32_t t);
size_t furi_stream_buffer_receive(FuriStreamBuffer* stream, void* data, size_t size, uint32_t t);
int furi_stream_buffer_reset(FuriStreamBuffer* stream);
