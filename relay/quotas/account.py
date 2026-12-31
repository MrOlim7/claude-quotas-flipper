"""Claude account used by the relay.

Everything goes through the `claude auth` commands. The relay never opens the credentials, and only
prints what helps to recognise the account.
"""
import subprocess
import time

from .claude import SourceError, claude_environment, parse_time, sign_in_status

# Claude Code warns during the last ten days too.
WARNING_SECONDS = 10 * 86_400


def masked(email):
    name, at, domain = str(email).partition("@")
    return f"{name[:2]}***{at}{domain}" if at else "***"


def sign_in_end(status):
    """Unix time after which a new sign-in is needed, or None when Claude Code does not know."""
    return parse_time((status or {}).get("loginExpiresAt"))


def describe(status, now):
    """Return (usable by the relay, lines to print)."""
    if status is None:
        return False, ["Claude Code did not give the sign-in status. Is it up to date?"]
    if not status["loggedIn"]:
        return False, ["Not signed in, or the sign-in has expired.",
                       "Sign in with: relay.py account login"]
    if status.get("authMethod") != "claude.ai":
        return False, [f"Signed in with another method ({status.get('authMethod')}), without plan limits.",
                       "Sign in with a Claude subscription: relay.py account login"]
    lines = [f"Signed in, plan: {status.get('subscriptionType') or 'unknown'}"]
    if status.get("email"):
        lines.append(f"Account: {masked(status['email'])}")
    end = sign_in_end(status)
    if end is not None:
        date = time.strftime("%Y-%m-%d", time.localtime(end))
        if end <= now:
            lines.append(f"The sign-in ended on {date}. Renew it: relay.py account login")
            return False, lines
        lines.append(f"The sign-in ends on {date} at the latest.")
        if end - now < WARNING_SECONDS:
            lines.append("Renew it soon: relay.py account login")
    return True, lines


def _run(executable, *arguments):
    """Run an interactive `claude auth` command in this terminal."""
    return subprocess.run([executable, "auth", *arguments], env=claude_environment()).returncode == 0


def login(executable):
    if not _run(executable, "login", "--claudeai"):
        raise SourceError("The sign-in was not completed")


def logout(executable):
    if not _run(executable, "logout"):
        raise SourceError("Claude Code could not sign out")


class SignInWatch:
    """Warns in the relay log, at most once a day, before the sign-in ends."""

    def __init__(self, executable, output=print, wall=time.time):
        self._executable = executable
        self._output = output
        self._wall = wall
        self._next = 0.0

    def check(self):
        now = self._wall()
        if now < self._next:
            return
        self._next = now + 86_400
        end = sign_in_end(sign_in_status(self._executable))
        if end is not None and end - now < WARNING_SECONDS:
            date = time.strftime("%Y-%m-%d", time.localtime(end))
            self._output(f"Claude | The sign-in ends by {date}. Renew it: relay.py account login",
                         flush=True)
