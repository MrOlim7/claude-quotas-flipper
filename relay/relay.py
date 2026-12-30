#!/usr/bin/env python3
"""Relay between Claude Code and the Claude Quotas app for Flipper Zero."""
import argparse
from getpass import getpass
from pathlib import Path
import subprocess
import sys
import time

from quotas import board, certificates, doctor, server, usb
from quotas.cache import (
    DEFAULT_INTERVAL, MAX_INTERVAL, MIN_INTERVAL, QuotaCache, console_report, demo_reader, describe,
)
from quotas.claude import SourceError, find_claude, read_usage

DEFAULT_CONFIG = Path("~/.config/claude-quotas").expanduser()


def interval(value):
    seconds = int(value)
    if not MIN_INTERVAL <= seconds <= MAX_INTERVAL:
        raise argparse.ArgumentTypeError(f"choose {MIN_INTERVAL} to {MAX_INTERVAL} seconds")
    return seconds


def make_cache(arguments):
    if arguments.demo:
        return QuotaCache(demo_reader(), arguments.interval, demo=True)
    executable = find_claude()
    return QuotaCache(
        lambda: read_usage(executable), arguments.interval, report=console_report()
    )


def check(_arguments):
    windows = read_usage(find_claude())
    print(describe(windows))
    for label, window in zip(("5 h", "Weekly"), windows):
        if window.resets_at is not None:
            moment = time.strftime("%Y-%m-%d %H:%M", time.localtime(window.resets_at))
            print(f"{label} resets at {moment}")


def run_usb(arguments):
    usb.run(make_cache(arguments), arguments.port)


def serve(arguments):
    server.run(make_cache(arguments), arguments.bind, arguments.port, arguments.config)


def init(arguments):
    certificates.generate(arguments.config, arguments.host)
    print(f"Relay settings created in {arguments.config}")
    print("Copy ca.crt and token to the computer that sets up the Devboard. Keep server.key here.")


def run_doctor(arguments):
    ok, message = doctor.check(
        arguments.url, arguments.ca, arguments.token_file.read_text().strip(), arguments.wait
    )
    print(message)
    return 0 if ok else 1


def provision(arguments):
    ca = arguments.ca.read_text()
    token = arguments.token_file.read_text().strip()
    doctor.checked_url(arguments.url)
    ssid = input("Wi-Fi name (2.4 GHz): ")
    password = getpass("Wi-Fi password: ")
    line = board.settings_line(arguments.url, ssid, password, token, arguments.ntp, ca)
    board.send(arguments.port, line)
    print("Devboard ready")


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    def command(name, action, text):
        sub = commands.add_parser(name, help=text, description=text)
        sub.set_defaults(action=action)
        return sub

    def reading_options(sub):
        sub.add_argument("--demo", action="store_true", help="send sample values, without Claude")
        sub.add_argument("--interval", type=interval, default=DEFAULT_INTERVAL, metavar="SECONDS",
                         help="shortest time between two readings (default: %(default)s)")

    def relay_access(sub):
        sub.add_argument("--url", required=True, help="https://<name>:8766/v1/quotas")
        sub.add_argument("--ca", type=Path, required=True, help="ca.crt created by `init`")
        sub.add_argument("--token-file", type=Path, required=True, help="token created by `init`")

    command("check", check, "Print the limits once, without a Flipper.")

    sub = command("usb", run_usb, "Send the limits to a Flipper plugged in USB.")
    reading_options(sub)
    sub.add_argument("--port", help="data port, found automatically by default")

    sub = command("init", init, "Create the certificate and token of a Wi-Fi relay.")
    sub.add_argument("--host", required=True, help="name or address the Devboard will use")
    sub.add_argument("--config", type=Path, default=DEFAULT_CONFIG)

    sub = command("serve", serve, "Run the Wi-Fi relay on a server of your network.")
    reading_options(sub)
    sub.add_argument("--bind", required=True, help="address of this server on your network")
    sub.add_argument("--port", type=int, default=server.DEFAULT_PORT)
    sub.add_argument("--config", type=Path, default=DEFAULT_CONFIG)

    sub = command("doctor", run_doctor, "Check a Wi-Fi relay from another computer.")
    relay_access(sub)
    sub.add_argument("--wait", type=int, default=30, help="seconds to wait for a first reading")

    sub = command("provision", provision, "Send the Wi-Fi settings to a Devboard plugged in USB.")
    relay_access(sub)
    sub.add_argument("--port", required=True, help="serial port of the Devboard")
    sub.add_argument("--ntp", default="pool.ntp.org", help="time server (default: %(default)s)")
    return parser.parse_args(argv)


def main(argv=None):
    arguments = parse(argv)
    try:
        return arguments.action(arguments) or 0
    except KeyboardInterrupt:
        return 0
    except ModuleNotFoundError as error:
        if error.name != "serial":
            raise
        print("Install pyserial first: python -m pip install -r requirements.txt", file=sys.stderr)
    except subprocess.CalledProcessError as error:
        detail = error.stderr.decode(errors="replace").strip()
        print(f"openssl failed: {detail}", file=sys.stderr)
    except (SourceError, OSError, ValueError) as error:
        print(error, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
