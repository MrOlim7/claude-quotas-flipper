"""Lines exchanged with the Flipper and the Devboard. See flipper/quota_protocol.h."""
from dataclasses import dataclass
import re
from typing import Optional, Tuple
import unicodedata

REQUEST = b"CL1?\n"
READY = b"CL1 READY\n"
WAIT = b"CL1 W\n"

# QuotaError values. Codes 1 to 5 and 8 to 10 come from the Devboard.
ERROR_CLAUDE = 6
ERROR_SIGN_IN = 7

MAX_PERCENT = 999
MAX_RESET_SECONDS = 864_000
MAX_AGE_SECONDS = 86_400
MAX_LINE = 48
MAX_MODELS = 4
MAX_MODEL_NAME = 12
MAX_ANSWER = (MAX_MODELS + 1) * MAX_LINE

# A Devboard that sends this header also gets the model lines. Firmware 1.0 does not, and it would
# refuse an answer of several lines.
DETAIL_HEADER = "Quota-Detail"
DETAIL_MODELS = "models"

READING = re.compile(
    rb"(?:CL1 M (?:-1|[0-9]{1,3}) (?:-1|[0-9]{1,6}) [!-~](?:[ -~]{0,10}[!-~])?\n){0,4}"
    rb"CL1 ([RD]) (-1|[0-9]{1,3}) (-1|[0-9]{1,6}) (-1|[0-9]{1,3}) (-1|[0-9]{1,6}) ([0-9]{1,5})\n"
)


@dataclass(frozen=True)
class Window:
    """One usage window. None means that Claude did not give the value."""

    used: Optional[int] = None
    resets_at: Optional[float] = None  # Unix time


@dataclass(frozen=True)
class Usage:
    """Everything Claude said about the plan. `models` only has the limits it listed."""

    five_hour: Window = Window()
    weekly: Window = Window()
    models: Tuple[Tuple[str, Window], ...] = ()

    def windows(self):
        return (self.five_hour, self.weekly, *(window for _, window in self.models))


def model_name(value):
    """Return a name the Flipper can draw, or an empty string."""
    if not isinstance(value, str):
        return ""
    plain = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    name = " ".join("".join(c for c in plain if " " <= c <= "~").split())
    return name.removeprefix("Claude ")[:MAX_MODEL_NAME].strip()


def _fields(window, now):
    if window.used is None:
        return [-1, -1]
    reset = -1
    if window.resets_at is not None:
        seconds = max(0, round(window.resets_at - now))
        reset = seconds if seconds <= MAX_RESET_SECONDS else -1
    return [min(window.used, MAX_PERCENT), reset]


def reading_lines(usage, now, age, demo=False, detail=True):
    """The model lines come first: the reading line completes the answer."""
    lines = []
    if detail:
        for name, window in usage.models[:MAX_MODELS]:
            lines.append("CL1 M {} {} {}\n".format(*_fields(window, now), name))
    fields = _fields(usage.five_hour, now) + _fields(usage.weekly, now)
    fields.append(min(max(0, int(age)), MAX_AGE_SECONDS))
    lines.append("CL1 {} {}\n".format("D" if demo else "R", " ".join(map(str, fields))))
    return "".join(lines).encode("ascii")


def error_line(code):
    return f"CL1 E {code}\n".encode("ascii")
