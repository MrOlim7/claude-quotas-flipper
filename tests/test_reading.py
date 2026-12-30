"""From Claude Code to the line sent to the Flipper."""
import os
import tempfile
import time
import unittest
from unittest.mock import patch

from support import build_flipper, flipper_reads, install_fake_claude

from quotas.cache import QuotaCache, demo_reader
from quotas.claude import SourceError, extract_windows, read_usage
from quotas.protocol import ERROR_CLAUDE, ERROR_SIGN_IN, READING, Window, error_line, reading_line


def usage(five_hour=None, seven_day=None):
    return {"rate_limits_available": True,
            "rate_limits": {"five_hour": five_hour, "seven_day": seven_day}}


class ExtractTests(unittest.TestCase):
    def test_windows(self):
        windows = extract_windows(usage(
            {"utilization": 27.9, "resets_at": "2026-01-01T00:00:10.500000+00:00"},
            {"utilization": 0, "resets_at": "2026-01-01T00:00:00Z"},
        ))
        self.assertEqual(windows, (Window(27, 1767225610.5), Window(0, 1767225600.0)))

    def test_missing_or_odd_values_stay_unknown(self):
        for record in (None, [], {}, {"utilization": None}, {"utilization": "12"},
                       {"utilization": True}, {"utilization": -1}, {"utilization": 1000},
                       {"utilization": float("nan")}):
            with self.subTest(record=record):
                self.assertEqual(extract_windows(usage(record)), (Window(), Window()))
        for moment in (None, 5, "", "tomorrow"):
            with self.subTest(moment=moment):
                record = {"utilization": 5, "resets_at": moment}
                self.assertEqual(extract_windows(usage(record))[0], Window(5, None))

    def test_no_reading_says_why(self):
        for answer, code in (
            (None, ERROR_CLAUDE), ({}, ERROR_CLAUDE),
            ({"rate_limits_available": False, "rate_limits": None}, ERROR_SIGN_IN),
            ({"rate_limits_available": True, "rate_limits": None}, ERROR_CLAUDE),
        ):
            with self.subTest(answer=answer), self.assertRaises(SourceError) as caught:
                extract_windows(answer)
            self.assertEqual(caught.exception.code, code)


class LineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.flipper = build_flipper(folder.name)

    def test_the_flipper_reads_every_line_the_relay_can_send(self):
        cases = (
            ((Window(27, 1100), Window(64, 193_300)), 3, "27 100 64 192300 3"),
            ((Window(), Window(64, None)), 0, "-1 -1 64 -1 0"),
            ((Window(), Window()), 0, "-1 -1 -1 -1 0"),
            ((Window(100, 990), Window(5, 1000 + 864_001)), 5, "100 0 5 -1 5"),
            ((Window(5000, 1000 + 864_000), Window(0, 1000)), 10 ** 9, "999 864000 0 0 86400"),
        )
        for windows, age, expected in cases:
            for demo, kind in ((False, "reading"), (True, "demo")):
                with self.subTest(expected=expected, kind=kind):
                    line = reading_line(windows, 1000, age, demo)
                    self.assertRegex(line, READING)
                    self.assertEqual(flipper_reads(self.flipper, line), [f"{kind} {expected}"])
        self.assertEqual(flipper_reads(self.flipper, error_line(7)), ["error 7"])


class ClaudeCodeTests(unittest.TestCase):
    """The real process handling, against a fake `claude` program."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.claude = install_fake_claude(folder.name)

    def read(self, mode="", timeout=10):
        login = {"ANTHROPIC_API_KEY": "x", "CLAUDE_CODE_OAUTH_TOKEN": "x"}
        with patch.dict(os.environ, {"FAKE_MODE": mode, **login}):
            return read_usage(self.claude, timeout)

    def test_reading(self):
        five_hours, weekly = self.read()
        self.assertEqual((five_hours.used, weekly.used), (27, 64))
        self.assertAlmostEqual(five_hours.resets_at, time.time() + 7320, delta=10)

    def test_failures(self):
        for mode, code, text in (
            ("crash", ERROR_CLAUDE, "stopped"),
            ("old", ERROR_CLAUDE, "update"),
            ("no-limits", ERROR_CLAUDE, "again later"),
            ("signed-out", ERROR_SIGN_IN, "claude auth login"),
        ):
            with self.subTest(mode=mode), self.assertRaisesRegex(SourceError, text) as caught:
                self.read(mode)
            self.assertEqual(caught.exception.code, code)

    def test_a_blocked_program_is_stopped(self):
        started = time.monotonic()
        with self.assertRaisesRegex(SourceError, "in time"):
            self.read("hang", timeout=1)
        self.assertLess(time.monotonic() - started, 6)

    def test_missing_program(self):
        with self.assertRaisesRegex(SourceError, "could not start"):
            read_usage(self.claude + "-missing")


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.answers = []
        self.reads = 0

    def cache(self, **options):
        def read():
            self.reads += 1
            answer = self.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        return QuotaCache(read, monotonic=self.clock, wall=self.clock, **options)

    def ask(self, cache):
        if cache.claim():
            cache.refresh()
        return cache.line()

    def test_displays_share_a_reading_and_the_countdown_goes_on(self):
        cache = self.cache()
        self.answers = [(Window(27, 9000), Window(64)), (Window(30, 9000), Window(65))]
        self.assertIsNone(cache.line())
        self.assertEqual(self.ask(cache), b"CL1 R 27 8000 64 -1 0\n")
        self.clock.now += 119
        self.assertEqual(self.ask(cache), b"CL1 R 27 7881 64 -1 119\n")
        self.assertEqual(self.reads, 1)
        self.clock.now += 1
        self.assertEqual(self.ask(cache), b"CL1 R 30 7880 65 -1 0\n")

    def test_only_one_reading_at_a_time(self):
        cache = self.cache()
        self.assertTrue(cache.claim())
        self.assertFalse(cache.claim())

    def test_read_again_soon_after_a_reset(self):
        cache = self.cache()
        self.answers = [(Window(90, 1060), Window(64)), (Window(0), Window(64))]
        self.ask(cache)
        self.clock.now = 1064
        self.assertEqual(self.ask(cache), b"CL1 R 90 0 64 -1 64\n")
        self.clock.now = 1065
        self.assertEqual(self.ask(cache), b"CL1 R 0 -1 64 -1 0\n")

    def test_a_past_reset_does_not_cause_a_rush(self):
        cache = self.cache()
        self.answers = [(Window(90, 900), Window(64))]
        self.ask(cache)
        self.clock.now += 119
        self.assertFalse(cache.claim())

    def test_failures_are_spaced_out_and_reported_after_a_while(self):
        cache = self.cache()
        failure = SourceError("no", ERROR_SIGN_IN)
        self.answers = [(Window(27), Window(64))] + [failure] * 6 + [(Window(1), Window(2))]
        self.ask(cache)
        self.clock.now += 120
        self.assertEqual(self.ask(cache), b"CL1 R 27 -1 64 -1 120\n")
        waits = []
        while self.reads < 7:
            before = self.clock.now
            while not cache.claim():
                self.clock.now += 1
            waits.append(self.clock.now - before)
            cache.refresh()
        self.assertEqual(waits, [30, 60, 120, 300, 600])
        self.assertEqual(cache.line(), b"CL1 E 7\n")
        self.clock.now += 600
        self.assertEqual(self.ask(cache), b"CL1 R 1 -1 2 -1 0\n")

    def test_an_unexpected_failure_does_not_block_the_next_reading(self):
        errors = []
        cache = self.cache(report=lambda windows, error: errors.append(str(error)))
        self.answers = [RuntimeError("surprise"), (Window(1), Window(2))]
        self.assertEqual(self.ask(cache), b"CL1 E 6\n")
        self.assertIn("surprise", errors[0])
        self.clock.now += 30
        self.assertEqual(self.ask(cache), b"CL1 R 1 -1 2 -1 0\n")

    def test_after_a_long_pause_the_old_reading_is_not_sent(self):
        cache = self.cache()
        self.answers = [(Window(27), Window(64))]
        self.ask(cache)
        self.clock.now += 301
        self.assertIsNone(cache.line())

    def test_demo_is_marked(self):
        cache = QuotaCache(demo_reader(self.clock), demo=True, monotonic=self.clock, wall=self.clock)
        self.assertEqual(self.ask(cache), b"CL1 D 27 7320 64 192300 0\n")


if __name__ == "__main__":
    unittest.main()
