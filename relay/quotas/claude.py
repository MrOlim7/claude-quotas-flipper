"""Read the plan usage limits from Claude Code, without sending any prompt.

The relay runs the installed `claude` program and asks it for the data behind its own `/usage`
screen. Claude Code signs in, refreshes its session and talks to Anthropic by itself: the relay
never opens the credentials. The request, `get_usage`, is marked experimental by Anthropic, so
everything read from the answer is checked and a missing value stays unknown.
"""
from datetime import datetime, timezone
import json
import math
import os
from queue import Empty, Queue
import shutil
import subprocess
from threading import Thread
import time

from .protocol import ERROR_CLAUDE, ERROR_SIGN_IN, MAX_PERCENT, Usage, Window, model_name

TIMEOUT_SECONDS = 30
STATUS_TIMEOUT_SECONDS = 15

# Any of these would replace the subscription login and hide the plan limits.
OTHER_LOGINS = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_BASE_URL",
    "CLAUDE_CODE_OAUTH_TOKEN",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_FOUNDRY",
    "CLAUDE_CODE_USE_VERTEX",
)

SIGN_IN_ADVICE = "Sign in with a Claude subscription: `relay.py account login`."

COMMAND = (
    "--print", "--verbose",
    "--input-format", "stream-json", "--output-format", "stream-json",
    "--safe-mode",  # No hook, plugin, MCP server or project file.
    "--no-session-persistence",
    "--tools", "",
)


class SourceError(Exception):
    """No usable reading. `code` is the QuotaError shown on the Flipper."""

    def __init__(self, message, code=ERROR_CLAUDE):
        super().__init__(message)
        self.code = code


def find_claude():
    executable = shutil.which("claude")
    if executable is None:
        raise SourceError("Claude Code was not found in PATH. Install it, then run `relay.py account login`.")
    return executable


def claude_environment():
    environment = {key: value for key, value in os.environ.items() if key not in OTHER_LOGINS}
    environment["DISABLE_AUTOUPDATER"] = "1"
    return environment


def sign_in_status(executable, timeout=STATUS_TIMEOUT_SECONDS):
    """Return what `claude auth status` says as a dict, or None when it says nothing usable."""
    try:
        result = subprocess.run(
            [executable, "auth", "status", "--json"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace", timeout=timeout,
            env=claude_environment(), cwd=os.path.expanduser("~"),
        )
        status = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return status if isinstance(status, dict) and isinstance(status.get("loggedIn"), bool) else None


def _collect(stream, answers):
    for line in stream:
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if isinstance(message, dict) and message.get("type") == "control_response":
            answers.put(message.get("response"))
    answers.put(None)


def _request(process, answers, request_id, request, deadline):
    message = {"type": "control_request", "request_id": request_id, "request": request}
    try:
        process.stdin.write(json.dumps(message) + "\n")
        process.stdin.flush()
    except OSError as error:
        raise SourceError("Claude Code stopped. Try `claude --version` and update it.") from error

    while True:
        try:
            answer = answers.get(timeout=max(0, deadline - time.monotonic()))
        except Empty as error:
            raise SourceError("Claude Code did not answer in time.") from error
        if answer is None:
            raise SourceError("Claude Code stopped. Try `claude --version` and update it.")
        if not isinstance(answer, dict) or answer.get("request_id") != request_id:
            continue
        if answer.get("subtype") != "success":
            raise SourceError("Claude Code refused the usage request. Update it with `claude update`.")
        return answer.get("response")


def _stop(process):
    try:
        process.stdin.close()
    except OSError:
        pass
    process.terminate()
    try:
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def read_usage(executable, timeout=TIMEOUT_SECONDS):
    """Return the Usage given by Claude Code, or raise SourceError."""
    deadline = time.monotonic() + timeout
    try:
        process = subprocess.Popen(
            [executable, *COMMAND],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace",
            env=claude_environment(), cwd=os.path.expanduser("~"),
        )
    except OSError as error:
        raise SourceError(f"Claude Code could not start: {error}") from error

    answers = Queue()
    reader = Thread(target=_collect, args=(process.stdout, answers), daemon=True)
    reader.start()
    try:
        _request(process, answers, "start", {"subtype": "initialize"}, deadline)
        usage = _request(
            process, answers, "usage", {"subtype": "get_usage", "skip_behaviors": True}, deadline
        )
    finally:
        _stop(process)
        reader.join(timeout=2)
        process.stdout.close()
    if _limits_are_missing(usage) and (sign_in_status(executable) or {}).get("loggedIn") is False:
        # An expired session first looks like a passing failure: the sign-in has just been dropped.
        raise SourceError("The Claude sign-in has expired. " + SIGN_IN_ADVICE, ERROR_SIGN_IN)
    return extract_usage(usage)


def _limits_are_missing(usage):
    return (
        isinstance(usage, dict) and usage.get("rate_limits_available") is True
        and not isinstance(usage.get("rate_limits"), dict)
    )


def extract_usage(usage):
    if not isinstance(usage, dict) or "rate_limits_available" not in usage:
        raise SourceError("Unexpected answer from Claude Code. This version may be unsupported.")
    if usage["rate_limits_available"] is not True:
        raise SourceError("Claude Code has no plan limits to show. " + SIGN_IN_ADVICE, ERROR_SIGN_IN)
    limits = usage.get("rate_limits")
    if not isinstance(limits, dict):
        raise SourceError("Claude did not give the plan limits. Trying again later.")
    return Usage(
        _window(limits.get("five_hour")), _window(limits.get("seven_day")), _models(limits)
    )


def _models(limits):
    """Weekly limits of single models, in the order Claude gives them.

    Three generations of the answer exist. `limits` is the list of the server and names any model.
    `model_scoped` is what Claude Code keeps of it. Older answers only had one field per family.
    """
    found = {}

    def add(name, record, key="utilization"):
        name = model_name(name)
        if name and isinstance(record, dict) and name not in found:
            found[name] = _window(record, key)

    for row in _records(limits.get("limits")):
        scope = row.get("scope")
        model = scope.get("model") if isinstance(scope, dict) else None
        if row.get("kind") == "weekly_scoped" and isinstance(model, dict):
            add(model.get("display_name"), row, "percent")
    for row in _records(limits.get("model_scoped")):
        add(row.get("display_name"), row)
    for family, field in (("Opus", "seven_day_opus"), ("Sonnet", "seven_day_sonnet")):
        # "Opus 5" in a list and "Opus" here would be the same limit twice.
        if not any(family.lower() in name.lower().split() for name in found):
            add(family, limits.get(field))
    return tuple(found.items())


def _records(value):
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _window(record, key="utilization"):
    if not isinstance(record, dict):
        return Window()
    used = record.get(key)
    if type(used) not in (int, float) or not 0 <= used <= MAX_PERCENT:
        return Window()
    return Window(math.floor(used), parse_time(record.get("resets_at")))


def parse_time(value):
    """Unix time of an ISO 8601 date, or None."""
    if not isinstance(value, str):
        return None
    try:
        # Python 3.9 and 3.10 do not read the Z suffix.
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return moment.timestamp()
    except (ValueError, OverflowError):
        return None
