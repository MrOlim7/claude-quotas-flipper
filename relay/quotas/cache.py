"""Keep one reading and share it between the displays."""
from threading import Lock
import time

from .claude import SourceError
from .protocol import Usage, Window, error_line, reading_lines

DEFAULT_INTERVAL = 120
MIN_INTERVAL = 60
MAX_INTERVAL = 3600
# Delay before trying again after 1, 2, 3... failures in a row.
RETRY_SECONDS = (30, 60, 120, 300, 600)
# A window that has just been reset is read again shortly after.
RESET_MARGIN_SECONDS = 5


class QuotaCache:
    """Nothing is read from Claude unless a display asks: see `claim`."""

    def __init__(self, read, interval=DEFAULT_INTERVAL, demo=False, report=None,
                 monotonic=time.monotonic, wall=time.time):
        self._read = read
        self._interval = interval
        self._demo = demo
        self._report = report or (lambda usage, error: None)
        self._monotonic = monotonic
        self._wall = wall
        self._lock = Lock()
        self._refreshing = False
        self._next = float("-inf")
        self._failures = 0
        self._usage = None
        self._measured_at = 0.0
        self._error = None

    def claim(self):
        """Return True to the one caller that must now call `refresh`."""
        with self._lock:
            if self._refreshing or self._monotonic() < self._next:
                return False
            self._refreshing = True
            return True

    def refresh(self):
        usage = error = None
        try:
            usage = self._read()
        except SourceError as caught:
            error = caught
        except Exception as caught:  # The display must hear about any failure.
            error = SourceError(f"Unexpected error: {caught!r}")
        finally:
            with self._lock:
                self._store(usage, error)
        self._report(usage, error)

    def _store(self, usage, error):
        now = self._monotonic()
        self._refreshing = False
        self._error = error
        if usage is None:
            delay = RETRY_SECONDS[min(self._failures, len(RETRY_SECONDS) - 1)]
            self._failures += 1
        else:
            self._failures = 0
            self._usage = usage
            self._measured_at = now
            delay = self._interval
            for window in usage.windows():
                if window.resets_at is not None and window.resets_at > self._wall():
                    until_reset = window.resets_at - self._wall() + RESET_MARGIN_SECONDS
                    delay = min(delay, max(until_reset, RETRY_SECONDS[0]))
        self._next = now + delay

    def answer(self, detail=True):
        """Return the lines to send, or None while the first reading is on its way.

        Without `detail`, a reading is a single line, as in version 1.0.
        """
        with self._lock:
            age = self._monotonic() - self._measured_at
            # One late or failed reading is not worth an alert. Past that, say so.
            if self._usage is not None and age <= 2 * self._interval + 60:
                return reading_lines(self._usage, self._wall(), age, self._demo, detail)
            if self._error is not None:
                return error_line(self._error.code)
            return None


def demo_reader(wall=time.time):
    """Sample values, sent as such: the Flipper shows "Demo mode"."""
    started = wall()

    def read():
        return Usage(
            Window(27, started + 7320), Window(64, started + 192_300),
            (("Opus", Window(82, started + 192_300)), ("Sonnet", Window(35, started + 192_300))),
        )

    return read


def console_report(output=print):
    """Return a callback that prints each change once."""
    last = None

    def report(usage, error):
        nonlocal last
        message = f"Claude | {error}" if error else describe(usage)
        if message != last:
            output(message, flush=True)
            last = message

    return report


def describe(usage):
    parts = []
    for label, window in (("5 h", usage.five_hour), ("Weekly", usage.weekly), *usage.models):
        if window.used is None:
            parts.append(f"{label}: unknown")
        else:
            parts.append(f"{label}: {max(0, 100 - window.used)}% remaining, {window.used}% used")
    return " | ".join(parts)
