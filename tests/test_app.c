/*
 * Runs the real app loop on a computer, against a simulated Flipper.
 * Each step of a scenario is what happens while the app waits for an event.
 */
#include "claude_quotas.c"

#define CHECK(condition)                                                                       \
    do {                                                                                       \
        if(!(condition)) {                                                                     \
            fprintf(stderr, "%s, step %d, line %d: %s\n", scenario_name, step, __LINE__, #condition); \
            exit(1);                                                                           \
        }                                                                                      \
    } while(0)
#define CHECK_STATUS(text, hint_text)                                                          \
    do {                                                                                       \
        if(strcmp(app->view.status, text) != 0 || strcmp(app->view.hint, hint_text) != 0) {    \
            fprintf(                                                                           \
                stderr, "%s, step %d, line %d: \"%s\" / \"%s\"\n", scenario_name, step,        \
                __LINE__, app->view.status, app->view.hint);                                   \
            exit(1);                                                                           \
        }                                                                                      \
    } while(0)

#define DEMO_LINE "CL1 R 27 7320 64 192300 0\n"

static const char* scenario_name;
static bool (*scenario)(void);
static int step;
static QuotaApp* app;

/* System state. */
static uint32_t ticks;
static uint32_t flags;
static int open_records;
static int allocations;
static int redraws;
static ViewPortInputCallback input;

static bool cli_enabled = true;
static bool expansion_enabled = true;
static bool usb_locked;
static FuriHalUsbInterface* usb = &usb_cdc_single;
static CdcCallbacks* usb_app;
static uint8_t usb_lines;
static char usb_in[64];
static size_t usb_in_size;

static bool uart_busy;
static bool uart_taken;
static FuriHalSerialAsyncRxCallback uart_app;
static uint8_t uart_byte;
static FuriHalSerialHandle* const uart_handle = (FuriHalSerialHandle*)&uart_byte;

static char sent[256];
static bool saved_exists;
static QuotaSettings saved_settings;
static int saves;

struct FuriStreamBuffer {
    uint8_t data[RX_BUFFER_SIZE];
    size_t used;
};

/* What the scenarios do. */

static void press(InputKey key, InputType type) {
    InputEvent event = {.key = key, .type = type};
    input(&event, app);
}

static void usb_receive(const char* text) {
    CHECK(usb == &usb_cdc_dual && usb_app);
    usb_in_size = strlen(text);
    memcpy(usb_in, text, usb_in_size);
    usb_app->rx_ep_callback(app);
}

static void usb_set_lines(uint8_t lines) {
    usb_lines = lines;
    usb_app->ctrl_line_callback(app, lines);
}

static void uart_receive(const char* text) {
    CHECK(uart_app);
    for(; *text; text++) {
        uart_byte = *text;
        uart_app(uart_handle, FuriHalSerialRxEventData, app);
    }
}

static void pass_seconds(uint32_t seconds) {
    ticks += seconds * furi_kernel_get_tick_frequency();
}

/* Returns what the app has sent since the last call. */
static const char* take_sent(void) {
    static char taken[sizeof(sent)];
    memcpy(taken, sent, sizeof(sent));
    sent[0] = '\0';
    return taken;
}

/* The system. */

FuriHalUsbInterface usb_cdc_single = {1};
FuriHalUsbInterface usb_cdc_dual = {2};

void* furi_record_open(const char* name) {
    open_records++;
    return (void*)name;
}
void furi_record_close(const char* name) {
    (void)name;
    open_records--;
}
FuriThreadId furi_thread_get_current_id(void) {
    return &flags;
}
uint32_t furi_thread_flags_set(FuriThreadId thread, uint32_t value) {
    CHECK(thread == &flags);
    return flags |= value;
}
uint32_t furi_thread_flags_wait(uint32_t mask, uint32_t options, uint32_t timeout) {
    (void)options;
    // Everything the app opened is in a consistent state whenever it waits.
    CHECK(cli_enabled == app->state.wifi);
    CHECK(expansion_enabled == !app->state.wifi);
    CHECK((usb == &usb_cdc_dual) == (!app->state.wifi && app->state.port_open));
    CHECK(uart_taken == (app->state.wifi && app->state.port_open));

    step++;
    CHECK(step < 200);
    if(!scenario()) press(InputKeyBack, InputTypeShort);
    if(!(flags & mask)) {
        ticks += timeout;
        return FuriFlagError | 2U;
    }
    const uint32_t result = flags & mask;
    flags = 0;
    return result;
}
uint32_t furi_get_tick(void) {
    return ticks;
}
uint32_t furi_kernel_get_tick_frequency(void) {
    return 1000;
}
FuriMutex* furi_mutex_alloc(FuriMutexType type) {
    (void)type;
    allocations++;
    return (FuriMutex*)&allocations;
}
void furi_mutex_free(FuriMutex* mutex) {
    (void)mutex;
    allocations--;
}
int furi_mutex_acquire(FuriMutex* mutex, uint32_t timeout) {
    (void)mutex, (void)timeout;
    return 0;
}
int furi_mutex_release(FuriMutex* mutex) {
    (void)mutex;
    return 0;
}
FuriStreamBuffer* furi_stream_buffer_alloc(size_t size, size_t trigger) {
    (void)size, (void)trigger;
    allocations++;
    return malloc(sizeof(FuriStreamBuffer));
}
void furi_stream_buffer_free(FuriStreamBuffer* stream) {
    allocations--;
    free(stream);
}
size_t furi_stream_buffer_send(FuriStreamBuffer* stream, const void* data, size_t size, uint32_t t) {
    (void)t;
    if(stream->used + size > sizeof(stream->data)) return 0;
    memcpy(stream->data + stream->used, data, size);
    stream->used += size;
    return size;
}
size_t furi_stream_buffer_receive(FuriStreamBuffer* stream, void* data, size_t size, uint32_t t) {
    (void)t;
    const size_t count = size < stream->used ? size : stream->used;
    memcpy(data, stream->data, count);
    stream->used -= count;
    memmove(stream->data, stream->data + count, stream->used);
    return count;
}
int furi_stream_buffer_reset(FuriStreamBuffer* stream) {
    stream->used = 0;
    return 0;
}

FuriHalSerialHandle* furi_hal_serial_control_acquire(FuriHalSerialId id) {
    (void)id;
    CHECK(!uart_taken && !expansion_enabled);
    uart_taken = !uart_busy;
    return uart_taken ? uart_handle : NULL;
}
void furi_hal_serial_control_release(FuriHalSerialHandle* handle) {
    CHECK(handle == uart_handle && uart_taken && !uart_app);
    uart_taken = false;
}
void furi_hal_serial_init(FuriHalSerialHandle* handle, uint32_t baud) {
    CHECK(handle == uart_handle && baud == 115200);
}
void furi_hal_serial_deinit(FuriHalSerialHandle* handle) {
    CHECK(handle == uart_handle && uart_taken);
}
void furi_hal_serial_tx(FuriHalSerialHandle* handle, const uint8_t* data, size_t size) {
    CHECK(handle == uart_handle && uart_taken && strlen(sent) + size < sizeof(sent));
    strncat(sent, (const char*)data, size);
}
void furi_hal_serial_async_rx_start(
    FuriHalSerialHandle* handle,
    FuriHalSerialAsyncRxCallback callback,
    void* context,
    bool report_errors) {
    (void)report_errors;
    CHECK(handle == uart_handle && context == app);
    uart_app = callback;
}
void furi_hal_serial_async_rx_stop(FuriHalSerialHandle* handle) {
    CHECK(handle == uart_handle);
    uart_app = NULL;
}
uint8_t furi_hal_serial_async_rx(FuriHalSerialHandle* handle) {
    (void)handle;
    return uart_byte;
}

bool furi_hal_usb_set_config(FuriHalUsbInterface* interface, void* context) {
    (void)context;
    CHECK(!cli_enabled && !usb_app);
    if(usb_locked) return false;
    usb = interface;
    usb_lines = 0;
    return true;
}
void furi_hal_cdc_set_callbacks(uint8_t port, CdcCallbacks* callbacks, void* context) {
    CHECK(port == 1 && (!callbacks || context == app));
    usb_app = callbacks;
}
uint8_t furi_hal_cdc_get_ctrl_line_state(uint8_t port) {
    CHECK(port == 1);
    return usb_lines;
}
void furi_hal_cdc_send(uint8_t port, uint8_t* data, uint16_t size) {
    CHECK(port == 1 && size <= CDC_DATA_SZ && strlen(sent) + size < sizeof(sent));
    CHECK(usb_lines & CdcCtrlLineDTR);
    CHECK(sent[0] == '\0'); // Two packets in a row: the second one would be lost.
    strncat(sent, (const char*)data, size);
}
int32_t furi_hal_cdc_receive(uint8_t port, uint8_t* data, uint16_t size) {
    CHECK(port == 1 && size >= usb_in_size);
    const size_t count = usb_in_size;
    memcpy(data, usb_in, count);
    usb_in_size = 0;
    return count;
}

void cli_vcp_enable(CliVcp* cli) {
    (void)cli;
    CHECK(!cli_enabled && usb == &usb_cdc_single);
    cli_enabled = true;
}
void cli_vcp_disable(CliVcp* cli) {
    (void)cli;
    CHECK(cli_enabled);
    cli_enabled = false;
}
void expansion_enable(Expansion* expansion) {
    (void)expansion;
    CHECK(!expansion_enabled && !uart_taken);
    expansion_enabled = true;
}
void expansion_disable(Expansion* expansion) {
    (void)expansion;
    CHECK(expansion_enabled);
    expansion_enabled = false;
}

ViewPort* view_port_alloc(void) {
    allocations++;
    return (ViewPort*)&allocations;
}
void view_port_free(ViewPort* view_port) {
    (void)view_port;
    allocations--;
}
void view_port_update(ViewPort* view_port) {
    (void)view_port;
    redraws++;
}
void view_port_draw_callback_set(ViewPort* view_port, ViewPortDrawCallback callback, void* context) {
    (void)view_port, (void)callback;
    app = context;
}
void view_port_input_callback_set(
    ViewPort* view_port,
    ViewPortInputCallback callback,
    void* context) {
    (void)view_port, (void)context;
    input = callback;
}
void gui_add_view_port(Gui* gui, ViewPort* view_port, GuiLayer layer) {
    (void)gui, (void)view_port, (void)layer;
}
void gui_remove_view_port(Gui* gui, ViewPort* view_port) {
    (void)gui, (void)view_port;
}
bool saved_struct_load(const char* path, void* data, size_t size, uint8_t magic, uint8_t version) {
    (void)magic, (void)version;
    CHECK(strcmp(path, "/data/settings.bin") == 0 && size == sizeof(saved_settings));
    if(saved_exists) memcpy(data, &saved_settings, size);
    return saved_exists;
}
bool saved_struct_save(
    const char* path,
    const void* data,
    size_t size,
    uint8_t magic,
    uint8_t version) {
    (void)path, (void)magic, (void)version;
    memcpy(&saved_settings, data, size);
    saved_exists = true;
    saves++;
    return true;
}

/* Scenarios. Return false to leave the app. */

static bool usb_scenario(void) {
    switch(step) {
    case 1:
        CHECK_STATUS("Close qFlipper", "OK Used");
        usb_locked = false;
        return true;
    case 2:
        CHECK_STATUS("Start PC relay", "OK Used");
        CHECK(take_sent()[0] == '\0');
        usb_set_lines(CdcCtrlLineDTR);
        return true;
    case 3:
        usb_receive("CL1?\n");
        return true;
    case 4:
        CHECK(strcmp(take_sent(), "CL1 READY\n") == 0);
        CHECK_STATUS("Please wait...", "OK Used");
        usb_receive("CL1 W\n");
        return true;
    case 5:
        CHECK_STATUS("Please wait...", "OK Used");
        usb_receive("CL1 R 27 7320 6");
        return true;
    case 6:
        usb_receive("4 192300 0\n");
        return true;
    case 7:
        CHECK_STATUS("Live via USB", "OK Used");
        CHECK(strcmp(app->view.rows[0].value, "73%") == 0);
        CHECK(take_sent()[0] == '\0');
        redraws = 0;
        pass_seconds(28);
        return true;
    case 8:
        CHECK(take_sent()[0] == '\0');
        return true;
    case 9:
        CHECK(strcmp(take_sent(), "CL1?\n") == 0); // 30 seconds after the last one.
        pass_seconds(3);
        return true;
    case 10:
        CHECK(redraws == 0); // Nothing changed on screen.
        take_sent();
        usb_receive(DEMO_LINE);
        pass_seconds(6);
        press(InputKeyDown, InputTypeShort);
        return true;
    case 11:
        CHECK(strcmp(take_sent(), "CL1?\n") == 0);
        press(InputKeyDown, InputTypeShort);
        return true;
    case 12:
        CHECK(take_sent()[0] == '\0'); // Keys cannot flood the relay.
        usb_receive("CL1 E 7\n");
        return true;
    case 13:
        CHECK_STATUS("Sign in to Claude", "<1m ago");
        pass_seconds(120);
        usb_set_lines(0);
        return true;
    case 14:
        CHECK_STATUS("Start PC relay", "2m ago");
        CHECK(strcmp(app->view.rows[0].value, "73%") == 0);
        take_sent();
        usb_set_lines(CdcCtrlLineDTR);
        usb_receive("CL1?\n");
        return true;
    case 15:
        CHECK(strcmp(take_sent(), "CL1 READY\n") == 0);
        CHECK_STATUS("Please wait...", "2m ago"); // Never "Live" with an old value.
        usb_receive(DEMO_LINE);
        return true;
    case 16:
        CHECK_STATUS("Live via USB", "OK Used");
        // A relay that hangs without closing the port.
        pass_seconds(LINK_SECONDS);
        return true;
    case 17:
        return true;
    case 18:
        CHECK_STATUS("Start PC relay", "1m ago");
        return false;
    }
    return false;
}

static bool usb_reopen_scenario(void) {
    switch(step) {
    case 1:
        usb_set_lines(CdcCtrlLineDTR);
        usb_receive("CL1?\n");
        return true;
    case 2:
        take_sent();
        usb_receive(DEMO_LINE "CL1 R 1 2");
        return true;
    case 3:
        CHECK_STATUS("Live via USB", "OK Used");
        usb_set_lines(0);
        return true;
    case 4:
        // The port is open again, but nothing says yet that a relay is behind it.
        usb_set_lines(CdcCtrlLineDTR);
        return true;
    case 5:
        CHECK_STATUS("Start PC relay", "<1m ago");
        CHECK(take_sent()[0] == '\0');
        usb_receive("CL1?\n"); // The cut line does not spoil the next one.
        return true;
    case 6:
        CHECK(strcmp(take_sent(), "CL1 READY\n") == 0);
        return false;
    }
    return false;
}

static bool wifi_scenario(void) {
    switch(step) {
    case 1:
        press(InputKeyUp, InputTypeShort);
        return true;
    case 2:
        CHECK_STATUS("GPIO busy", "OK Used");
        uart_busy = false;
        return true;
    case 3:
        return true;
    case 4:
        // The first request goes out as soon as the port is open.
        CHECK(strcmp(take_sent(), "CL1?\n") == 0);
        CHECK_STATUS("Please wait...", "OK Used");
        pass_seconds(GRACE_SECONDS);
        return true;
    case 5:
        return true;
    case 6:
        CHECK_STATUS("No Devboard", "OK Used");
        take_sent();
        uart_receive("ESP-ROM:esp32s2\r\nboot\nCL1 W\n");
        return true;
    case 7:
        CHECK_STATUS("Please wait...", "OK Used");
        uart_receive("CL1 E 2\n");
        return true;
    case 8:
        CHECK_STATUS("No Wi-Fi", "OK Used");
        take_sent();
        pass_seconds(RETRY_SECONDS);
        return true;
    case 9:
        return true;
    case 10:
        CHECK(strcmp(take_sent(), "CL1?\n") == 0);
        uart_receive(DEMO_LINE);
        return true;
    case 11:
        CHECK_STATUS("Live via Wi-Fi", "OK Used");
        pass_seconds(200);
        return true;
    case 12:
        return true;
    case 13:
        CHECK_STATUS("No Devboard", "3m ago");
        CHECK(strcmp(take_sent(), "CL1?\n") == 0); // It keeps trying.
        uart_receive(DEMO_LINE);
        return true;
    case 14:
        CHECK_STATUS("Live via Wi-Fi", "OK Used");
        press(InputKeyOk, InputTypeShort);
        return true;
    case 15:
        CHECK(strcmp(app->view.mode, "Used") == 0);
        press(InputKeyOk, InputTypeShort);
        return true;
    case 16:
        CHECK(strcmp(app->view.mode, "Resets in") == 0);
        // With a single page, the arrows change the percentage.
        press(InputKeyLeft, InputTypeShort);
        return true;
    case 17:
        CHECK(strcmp(app->view.mode, "Used") == 0);
        press(InputKeyOk, InputTypeLong);
        return true;
    case 18:
        CHECK_STATUS("Direct Wi-Fi", "OK Reset");
        // Another transport never shows the values of the previous one.
        press(InputKeyUp, InputTypeShort);
        return true;
    case 19:
        CHECK_STATUS("Lance le relais", "OK Reset");
        CHECK(strcmp(app->view.rows[0].value, "--") == 0);
        press(InputKeyUp, InputTypeShort);
        return true;
    }
    return false;
}

/* The longest answer arrives in one go: it must fit in the buffer and be read to the end. */
#define MODEL_LINES                                                                      \
    "CL1 M 100 864000 Model Nr One\nCL1 M 100 864000 Model Nr Two\n"                     \
    "CL1 M 100 864000 Model Three!\nCL1 M 35 60 Sonnet\n"

static bool pages_scenario(void) {
    switch(step) {
    case 1:
        uart_receive("CL1 W\n" MODEL_LINES DEMO_LINE);
        return true;
    case 2:
        CHECK_STATUS("Direct Wi-Fi", "OK Reset");
        CHECK(app->view.pages == 3 && app->view.page == 0);
        press(InputKeyLeft, InputTypeShort);
        return true;
    case 3:
        CHECK(app->view.page == 2);
        CHECK(strcmp(app->view.rows[1].label, "Sonnet") == 0);
        CHECK(strcmp(app->view.rows[1].value, "35%") == 0);
        press(InputKeyRight, InputTypeShort);
        return true;
    case 4:
        CHECK(app->view.page == 0);
        press(InputKeyRight, InputTypeShort);
        return true;
    case 5:
        CHECK(app->view.page == 1);
        CHECK(strcmp(app->view.rows[0].label, "Model Nr One") == 0);
        CHECK(strcmp(app->view.mode, "Utilise") == 0);
        // The plan has changed: these limits are gone.
        uart_receive(DEMO_LINE);
        return true;
    case 6:
        CHECK(app->view.pages == 1 && app->view.page == 0);
        CHECK(strcmp(app->view.rows[0].label, "Session 5 h") == 0);
        return false;
    }
    return false;
}

static bool saved_scenario(void) {
    CHECK(app->state.wifi && app->state.french && app->state.show_used);
    CHECK_STATUS("Patiente...", "OK Reset");
    return false;
}

static bool exit_at_once(void) {
    return false;
}

static void run(const char* name, bool (*steps)(void), uint32_t start) {
    scenario_name = name;
    scenario = steps;
    step = 0;
    ticks = start;
    flags = 0;
    sent[0] = '\0';
    CHECK(claude_quotas_app(NULL) == 0);
    // The Flipper is left as it was found.
    CHECK(open_records == 0 && allocations == 0);
    CHECK(cli_enabled && expansion_enabled && !uart_taken && !uart_app && !usb_app);
    CHECK(usb == &usb_cdc_single);
}

int main(void) {
    usb_locked = true;
    run("usb", usb_scenario, 0);
    CHECK(saves == 1);
    run("usb reopened", usb_reopen_scenario, 0);
    uart_busy = true;
    // The tick counter wraps around in the middle of this one.
    run("wifi", wifi_scenario, UINT32_MAX - 100000);
    CHECK(saves == 2 && saved_settings.wifi && saved_settings.french && saved_settings.show_used);
    run("saved settings", saved_scenario, 5000);
    run("pages", pages_scenario, 5000);
    CHECK(saves == 2); // Nothing to write.

    // Leaving while the port is still refused must also restore everything.
    uart_busy = true;
    run("busy GPIO", exit_at_once, 5000);
    saved_exists = false;
    usb_locked = false;
    run("USB", exit_at_once, 5000);
    return 0;
}
