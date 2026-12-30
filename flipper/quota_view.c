#include "quota_view.h"

#include <stdio.h>
#include <string.h>

static const char* pick(const QuotaState* state, const char* english, const char* french) {
    return state->french ? french : english;
}

static const char* error_text(const QuotaState* state) {
    switch(state->error) {
    case QuotaErrorBoardSetup:
        return pick(state, "Set up Devboard", "Devboard a regler");
    case QuotaErrorWifi:
        return pick(state, "No Wi-Fi", "Pas de Wi-Fi");
    case QuotaErrorClock:
        return pick(state, "No network time", "Heure absente");
    case QuotaErrorRelay:
        return pick(state, "Relay offline", "Relais absent");
    case QuotaErrorToken:
        return pick(state, "Token refused", "Jeton refuse");
    case QuotaErrorClaude:
        return pick(state, "Claude offline", "Claude absent");
    case QuotaErrorSignIn:
        return pick(state, "Sign in to Claude", "Connecte Claude");
    default:
        return pick(state, "Relay error", "Erreur relais");
    }
}

static const char* status_text(const QuotaState* state) {
    if(!state->port_open) {
        return state->wifi ? pick(state, "GPIO busy", "GPIO occupe") :
                             pick(state, "Close qFlipper", "Ferme qFlipper");
    }
    if(!state->linked) {
        return state->wifi ? pick(state, "No Devboard", "Devboard absente") :
                             pick(state, "Start PC relay", "Lance le relais");
    }
    if(state->error != QuotaErrorNone) return error_text(state);
    if(!state->has_reading || state->waiting) return pick(state, "Please wait...", "Patiente...");
    if(state->reading.demo) return pick(state, "Demo mode", "Mode demo");
    if(state->reading.windows[0].used_percent < 0 && state->reading.windows[1].used_percent < 0) {
        return pick(state, "No plan limits", "Aucun quota");
    }
    return state->wifi ? pick(state, "Live via Wi-Fi", "Direct Wi-Fi") :
                         pick(state, "Live via USB", "Direct USB");
}

static void format_age(char* buffer, size_t size, const QuotaState* state) {
    const uint32_t minutes = (state->elapsed + state->reading.age_seconds) / 60;
    char age[8];
    if(minutes >= 60 * 24) {
        snprintf(age, sizeof(age), "%s", state->french ? ">1j" : ">1d");
    } else if(minutes >= 60) {
        snprintf(age, sizeof(age), "%uh", (unsigned)(minutes / 60));
    } else if(minutes > 0) {
        snprintf(age, sizeof(age), "%um", (unsigned)minutes);
    } else {
        snprintf(age, sizeof(age), "<1m");
    }
    snprintf(buffer, size, state->french ? "il y a %s" : "%s ago", age);
}

static void
    format_reset(char* buffer, size_t size, const QuotaState* state, const QuotaWindow* window) {
    if(window->reset_seconds < 0) {
        snprintf(buffer, size, "--");
        return;
    }
    if(state->elapsed >= (uint32_t)window->reset_seconds) {
        snprintf(buffer, size, "%s", pick(state, "Checking", "A verifier"));
        return;
    }

    const unsigned minutes = (window->reset_seconds - state->elapsed + 59) / 60;
    if(minutes >= 60 * 24) {
        snprintf(
            buffer,
            size,
            "%u%c %uh",
            minutes / (60 * 24),
            state->french ? 'j' : 'd',
            minutes / 60 % 24);
    } else if(minutes >= 60) {
        snprintf(buffer, size, "%uh %02u", minutes / 60, minutes % 60);
    } else {
        snprintf(buffer, size, "%u min", minutes);
    }
}

static int visible_percent(const QuotaState* state, const QuotaWindow* window) {
    if(window->used_percent < 0 || state->show_used) return window->used_percent;
    return window->used_percent >= 100 ? 0 : 100 - window->used_percent;
}

void quota_view_build(QuotaView* view, const QuotaState* state) {
    static const QuotaWindow unknown = {.used_percent = -1, .reset_seconds = -1};
    // Clears the bytes after each string too, so that views can be compared.
    memset(view, 0, sizeof(*view));

    if(state->details) {
        snprintf(
            view->title, sizeof(view->title), "%s", pick(state, "Time to reset", "Avant le reset"));
    } else {
        snprintf(view->title, sizeof(view->title), "Claude");
        snprintf(
            view->mode,
            sizeof(view->mode),
            "%s",
            state->show_used ? pick(state, "Used", "Utilise") :
                               pick(state, "Remaining", "Restant"));
    }

    view->show_bars = !state->details;
    for(size_t i = 0; i < 2; i++) {
        const QuotaWindow* window = state->has_reading ? &state->reading.windows[i] : &unknown;
        snprintf(
            view->rows[i].label,
            sizeof(view->rows[i].label),
            "%s",
            i == 0 ? pick(state, "5 h session", "Session 5 h") : pick(state, "Weekly", "Semaine"));

        char* value = view->rows[i].value;
        const size_t size = sizeof(view->rows[i].value);
        const int percent = visible_percent(state, window);
        if(state->details) {
            format_reset(value, size, state, window);
        } else if(percent < 0) {
            snprintf(value, size, "--");
        } else {
            snprintf(value, size, "%d%%", percent);
            view->rows[i].bar = ((percent > 100 ? 100 : percent) * QUOTA_BAR_WIDTH + 50) / 100;
        }
    }

    snprintf(view->status, sizeof(view->status), "%s", status_text(state));
    const bool live = state->port_open && state->linked && !state->waiting &&
                      state->error == QuotaErrorNone;
    if(state->has_reading && !live) {
        // The values on screen are old: say how old instead of showing the key hint.
        format_age(view->hint, sizeof(view->hint), state);
    } else {
        snprintf(view->hint, sizeof(view->hint), "%s", state->details ? "OK Quotas" : "OK Reset");
    }
}

void quota_view_draw(Canvas* canvas, const QuotaView* view) {
    canvas_clear(canvas);
    canvas_draw_box(canvas, 0, 0, 128, 13);
    canvas_set_color(canvas, ColorWhite);
    canvas_set_font(canvas, FontPrimary);
    canvas_draw_str(canvas, 4, 10, view->title);
    canvas_set_font(canvas, FontSecondary);
    canvas_draw_str_aligned(canvas, 124, 10, AlignRight, AlignBottom, view->mode);
    canvas_set_color(canvas, ColorBlack);

    for(size_t i = 0; i < 2; i++) {
        const int32_t y = i == 0 ? 22 : 43;
        canvas_draw_str(canvas, 4, y, view->rows[i].label);
        canvas_draw_str_aligned(canvas, 124, y, AlignRight, AlignBottom, view->rows[i].value);
        if(view->show_bars) {
            canvas_draw_frame(canvas, 4, y + 1, QUOTA_BAR_WIDTH + 4, 7);
            if(view->rows[i].bar > 0) canvas_draw_box(canvas, 6, y + 3, view->rows[i].bar, 3);
        } else {
            canvas_draw_line(canvas, 4, y + 3, 123, y + 3);
        }
    }

    canvas_draw_line(canvas, 0, 53, 127, 53);
    canvas_draw_str(canvas, 4, 63, view->status);
    canvas_draw_str_aligned(canvas, 124, 63, AlignRight, AlignBottom, view->hint);
}
