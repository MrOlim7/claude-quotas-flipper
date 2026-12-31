#!/usr/bin/env python3
"""Relay between Claude Code and the Claude Quotas app for Flipper Zero."""
import argparse
from getpass import getpass
from pathlib import Path
import subprocess
import sys
import time

from quotas import __version__, account, board, certificates, doctor, server, usb
from quotas.cache import (
    DEFAULT_INTERVAL, MAX_INTERVAL, MIN_INTERVAL, QuotaCache, console_report, demo_reader, describe,
)
from quotas.claude import SourceError, find_claude, read_usage, sign_in_status

DEFAULT_CONFIG = Path("~/.config/claude-quotas").expanduser()
SETUP_FILES = ("relay.url", "ca.crt", "token")


def interval(value):
    seconds = int(value)
    if not MIN_INTERVAL <= seconds <= MAX_INTERVAL:
        raise argparse.ArgumentTypeError(f"choose {MIN_INTERVAL} to {MAX_INTERVAL} seconds")
    return seconds


def confirm(question, arguments):
    if arguments.yes:
        return
    if not sys.stdin.isatty():
        raise ValueError("Nothing was changed. Add --yes to confirm without a terminal.")
    if input(f"{question} [y/N] ").strip().lower() not in ("y", "yes", "o", "oui"):
        raise ValueError("Nothing was changed.")


def make_cache(arguments):
    if arguments.demo:
        return QuotaCache(demo_reader(), arguments.interval, demo=True)
    executable = find_claude()
    watch = account.SignInWatch(executable)

    def read():
        usage = read_usage(executable)
        watch.check()
        return usage

    return QuotaCache(read, arguments.interval, report=console_report())


def check(_arguments):
    usage = read_usage(find_claude())
    print(describe(usage))
    for label, window in (("5 h", usage.five_hour), ("Weekly", usage.weekly), *usage.models):
        if window.resets_at is not None:
            moment = time.strftime("%Y-%m-%d %H:%M", time.localtime(window.resets_at))
            print(f"{label} resets at {moment}")


def run_usb(arguments):
    usb.run(make_cache(arguments), arguments.port)


def serve(arguments):
    for path in certificates.exposed_files(arguments.config):
        print(f"Warning: other users of this computer can read {path}. Run: chmod 600 '{path}'",
              file=sys.stderr, flush=True)
    server.run(make_cache(arguments), arguments.bind, arguments.port, arguments.config)


def health(arguments):
    return 0 if server.healthy(arguments.config, arguments.port) else 1


def init(arguments):
    certificates.generate(arguments.config, arguments.host)
    print(f"Relay settings created in {arguments.config}")
    print("Copy ca.crt and token to the computer that sets up the Devboard. Keep server.key here.")


def renew(arguments):
    if arguments.undo:
        confirm("Go back to the previous certificate and token?", arguments)
        certificates.undo_renew(arguments.config)
        print("Previous configuration restored. Restart the relay.")
        return
    what = "token" if arguments.token_only else "certificate and token"
    confirm(f"Replace the {what}? Each Devboard stops until `provision` is run again.", arguments)
    certificates.renew(arguments.config, arguments.host, arguments.token_only)
    print(f"New {what} created. Now restart the relay, copy ca.crt and token again, and run "
          "`provision` for each Devboard. To go back: `renew --undo`.")


def run_account(arguments):
    executable = find_claude()
    if arguments.step == "status":
        usable, lines = account.describe(sign_in_status(executable), time.time())
        print("\n".join(lines))
        return 0 if usable else 1
    if arguments.step == "login":
        account.login(executable)
    elif arguments.step == "logout":
        confirm("Sign Claude Code out on this computer?", arguments)
        account.logout(executable)
        return 0
    else:
        confirm("Sign out of the current account, then sign in to another one?", arguments)
        if (sign_in_status(executable) or {}).get("loggedIn"):
            account.logout(executable)
        account.login(executable)
    usable, lines = account.describe(sign_in_status(executable), time.time())
    print("\n".join(lines))
    print("If a relay is running, restart it to forget the readings of the previous account.")
    return 0 if usable else 1


def relay_access(arguments):
    """Return (url, ca path, token) from --setup, or from the three separate options."""
    if arguments.setup:
        for name in SETUP_FILES:
            if not (arguments.setup / name).is_file():
                raise FileNotFoundError(f"{arguments.setup / name} is missing")
    elif not (arguments.url and arguments.ca and arguments.token_file):
        raise ValueError("Give --setup, or --url, --ca and --token-file together")
    url = arguments.url or (arguments.setup / "relay.url").read_text().strip()
    ca = arguments.ca or arguments.setup / "ca.crt"
    token = (arguments.token_file or arguments.setup / "token").read_text().strip()
    return doctor.checked_url(url), ca, token


def run_doctor(arguments):
    ok, message = doctor.check(*relay_access(arguments), arguments.wait)
    print(message)
    return 0 if ok else 1


def provision(arguments):
    url, ca_path, token = relay_access(arguments)
    ca = ca_path.read_text()
    board.check_relay_settings(url, token, arguments.ntp, ca)
    # Nothing private is asked for before a Devboard with the right firmware has answered.
    with board.connect(arguments.port) as (link, device):
        information = board.information(link)
        print(f"Devboard found on {device}, firmware {information['version']}")
    ssid = input("Wi-Fi name (2.4 GHz): ")
    password = getpass("Wi-Fi password (hidden): ")
    line = board.settings_line(url, ssid, password, token, arguments.ntp, ca)
    # The port may have changed in the meantime: look again unless it was chosen.
    with board.connect(arguments.port) as (link, _device):
        board.send(link, line)
        print("Settings saved in the Devboard. The Codex Quotas settings were not changed.")
        if information["version"] == "1.0" or arguments.no_test:
            return 0
        print("Testing the way to the relay, up to a minute...")
        return 0 if report_test(board.test(link)) else 1


def report_test(ok):
    print("Devboard ready." if ok else "The settings are saved, but the test failed. Fix the "
                                       "problem above, then run `board test`.")
    return ok


def run_board(arguments):
    with board.connect(arguments.port) as (link, device):
        if arguments.step == "test":
            return 0 if report_test(board.test(link)) else 1
        information = board.information(link)
        print(f"Devboard on {device}, firmware {information['version']}")
        for key, app in (("claude", "Claude Quotas"), ("codex", "Codex Quotas")):
            if key in information:
                print(f"{app}: {'set up' if information[key] == 'yes' else 'not set up'}")
    return 0


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    def command(name, action, text):
        sub = commands.add_parser(name, help=text, description=text)
        sub.set_defaults(action=action)
        return sub

    def reading_options(sub):
        sub.add_argument("--demo", action="store_true", help="send sample values, without Claude")
        sub.add_argument("--interval", type=interval, default=DEFAULT_INTERVAL, metavar="SECONDS",
                         help="shortest time between two readings (default: %(default)s)")

    def config_option(sub):
        sub.add_argument("--config", type=Path, default=DEFAULT_CONFIG,
                         help="folder of the relay settings (default: %(default)s)")

    def access_options(sub):
        sub.add_argument("--setup", type=Path, metavar="FOLDER",
                         help="folder with relay.url, ca.crt and token, made by install.sh")
        sub.add_argument("--url", help="https://<address or name>:8766/v1/quotas")
        sub.add_argument("--ca", type=Path, help="ca.crt created by `init`")
        sub.add_argument("--token-file", type=Path, help="token created by `init`")

    def yes_option(sub):
        sub.add_argument("--yes", action="store_true", help="do not ask for confirmation")

    command("check", check, "Print the limits once, without a Flipper.")

    sub = command("usb", run_usb, "Send the limits to a Flipper plugged in USB.")
    reading_options(sub)
    sub.add_argument("--port", help="data port, found automatically by default")

    sub = command("account", run_account, "Show, open or change the Claude account of the relay.")
    sub.add_argument("step", choices=("status", "login", "switch", "logout"))
    yes_option(sub)

    sub = command("init", init, "Create the certificate and token of a Wi-Fi relay.")
    sub.add_argument("--host", required=True, action="append",
                     help="address or name the Devboard will use. Repeat it to allow several")
    config_option(sub)

    sub = command("renew", renew, "Replace the certificate and token of a Wi-Fi relay.")
    sub.add_argument("--host", action="append",
                     help="new address or name, the current ones by default. Can be repeated")
    choice = sub.add_mutually_exclusive_group()
    choice.add_argument("--token-only", action="store_true", help="keep the certificate")
    choice.add_argument("--undo", action="store_true", help="go back to the previous ones")
    yes_option(sub)
    config_option(sub)

    sub = command("serve", serve, "Run the Wi-Fi relay on a server of your network.")
    reading_options(sub)
    sub.add_argument("--bind", required=True, help="address of this server on your network")
    sub.add_argument("--port", type=int, default=server.DEFAULT_PORT)
    config_option(sub)

    sub = command("health", health, "Exit with 0 when the relay of this computer runs.")
    sub.add_argument("--port", type=int, default=server.DEFAULT_PORT)
    config_option(sub)

    sub = command("doctor", run_doctor, "Check a Wi-Fi relay from another computer.")
    access_options(sub)
    sub.add_argument("--wait", type=int, default=30, help="seconds to wait for a first reading")

    sub = command("provision", provision, "Send the Wi-Fi settings to a Devboard plugged in USB.")
    access_options(sub)
    sub.add_argument("--port", help="serial port of the Devboard, found automatically by default")
    sub.add_argument("--ntp", default="pool.ntp.org", help="time server (default: %(default)s)")
    sub.add_argument("--no-test", action="store_true", help="do not test the relay afterwards")

    sub = command("board", run_board, "Show the state of a Devboard plugged in USB, or test it.")
    sub.add_argument("step", choices=("status", "test"))
    sub.add_argument("--port", help="serial port of the Devboard, found automatically by default")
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
