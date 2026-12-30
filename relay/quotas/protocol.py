"""Lines exchanged with the Flipper and the Devboard. See flipper/quota_protocol.h."""
from dataclasses import dataclass
import re
from typing import Optional, Tuple

REQUEST = b"CL1?\n"
READY = b"CL1 READY\n"
WAIT = b"CL1 W\n"

# QuotaError values. Codes 1 to 5 come from the Devboard.
ERROR_CLAUDE = 6
ERROR_SIGN_IN = 7

MAX_PERCENT = 999
MAX_RESET_SECONDS = 864_000
MAX_AGE_SECONDS = 86_400
MAX_LINE = 48

READING = re.compile(
    rb"CL1 ([RD]) (-1|[0-9]{1,3}) (-1|[0-9]{1,6}) (-1|[0-9]{1,3}) (-1|[0-9]{1,6}) ([0-9]{1,5})\n"
)


@dataclass(frozen=True)
class Window:
    """One usage window. None means that Claude did not give the value."""

    used: Optional[int] = None
    resets_at: Optional[float] = None  # Unix time


Windows = Tuple[Window, Window]  # 5-hour, then weekly


def reading_line(windows, now, age, demo=False):
    fields = []
    for window in windows:
        used = reset = -1
        if window.used is not None:
            used = min(window.used, MAX_PERCENT)
            if window.resets_at is not None:
                seconds = max(0, round(window.resets_at - now))
                reset = seconds if seconds <= MAX_RESET_SECONDS else -1
        fields += [used, reset]
    fields.append(min(max(0, int(age)), MAX_AGE_SECONDS))
    return "CL1 {} {}\n".format("D" if demo else "R", " ".join(map(str, fields))).encode("ascii")


def error_line(code):
    return f"CL1 E {code}\n".encode("ascii")
