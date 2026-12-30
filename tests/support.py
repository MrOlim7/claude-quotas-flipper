"""Shared by the tests: import path, native builds and a fake Claude Code."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
RELAY = ROOT / "relay"
sys.path.insert(0, str(RELAY))

# Answers like `claude --print --input-format stream-json ...`. FAKE_MODE selects the behaviour and
# FAKE_CALLS receives one line per usage reading.
FAKE_CLAUDE = '''#!{python}
import json, os, sys, time
from datetime import datetime, timedelta, timezone

mode = os.environ.get("FAKE_MODE", "")
assert "--print" in sys.argv and "--safe-mode" in sys.argv
assert "ANTHROPIC_API_KEY" not in os.environ and "CLAUDE_CODE_OAUTH_TOKEN" not in os.environ
if mode == "crash":
    sys.exit(1)
started = False
for line in sys.stdin:
    message = json.loads(line)
    # Anything but a control request could cost usage.
    assert message["type"] == "control_request", message
    request = message["request"]
    answer = {{"subtype": "success", "request_id": message["request_id"], "response": {{}}}}
    if request["subtype"] == "initialize":
        started = True
    else:
        assert started and request == {{"subtype": "get_usage", "skip_behaviors": True}}, request
        if os.environ.get("FAKE_CALLS"):
            with open(os.environ["FAKE_CALLS"], "a") as calls:
                calls.write("read\\n")
        if mode == "hang":
            time.sleep(60)
        moment = datetime.now(timezone.utc)
        limits = {{
            "five_hour": {{"utilization": 27, "utilization_precise": 27.4,
                          "resets_at": (moment + timedelta(seconds=7320)).isoformat()}},
            "seven_day": {{"utilization": 64.0,
                          "resets_at": (moment + timedelta(days=2)).isoformat()}},
            "seven_day_opus": None,
        }}
        answer["response"] = {{
            "session": {{}}, "subscription_type": "max", "behaviors": None,
            "rate_limits_available": mode != "signed-out",
            "rate_limits": None if mode in ("signed-out", "no-limits") else limits,
        }}
        if mode == "old":
            answer = {{"subtype": "error", "request_id": message["request_id"],
                      "error": "Unsupported control request subtype: get_usage"}}
    print("not json", flush=True)
    print(json.dumps({{"type": "system", "subtype": "init"}}), flush=True)
    print(json.dumps({{"type": "control_response", "response": answer}}), flush=True)
'''


def install_fake_claude(folder):
    path = Path(folder) / "claude"
    path.write_text(FAKE_CLAUDE.format(python=sys.executable))
    path.chmod(0o755)
    return str(path)


def environment(folder, **extra):
    """Environment whose `claude` is the fake one."""
    return {**os.environ, "PATH": f"{folder}{os.pathsep}{os.environ['PATH']}", **extra}


def build_c(folder, test, *includes):
    """Compile a C test with the app's parser and screen logic, for this computer."""
    program = Path(folder) / Path(test).stem
    folders = [ROOT / "flipper", ROOT / "tools/host", *includes]
    subprocess.run(
        ["cc", "-std=gnu11", "-g", "-Wall", "-Wextra", "-Werror", *(f"-I{path}" for path in folders),
         str(ROOT / "tests" / test), str(ROOT / "tools/host/canvas_stub.c"),
         str(ROOT / "flipper/quota_protocol.c"), str(ROOT / "flipper/quota_view.c"),
         "-o", str(program)],
        check=True,
    )
    return str(program)


def build_flipper(folder):
    return build_c(folder, "test_flipper.c")


def flipper_reads(program, data):
    """Return what the app's own C parser understands from these bytes."""
    result = subprocess.run([program, "read"], input=data, capture_output=True, check=True)
    return result.stdout.decode().splitlines()
