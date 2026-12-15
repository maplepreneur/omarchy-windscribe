#!/usr/bin/env python3
"""Temporary Wi-Fi sign-in, with recovery independent of the Omarchy shell.

The manager holds the shared CLI lock across begin(), inspect() and restore().
The user services use the same lock to restore, never to poll the network.
Only the manager can initiate an exception or reconnect the VPN. A surviving
journal is always a request to restore, never a request to lower protection.
"""
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time

import protections

_SECONDS = 300
# Same fixed redirect target as Omarchy's Network panel. Launch only the web
# app, since omarchy-network-captive-portal can also disable a Tailscale exit.
_LOGIN_PAGE = "http://ping.omacom.io/nm-check.txt"
_FAILURE = "Protection not confirmed. Retry restoring Wi-Fi protection."
_ALWAYS = ("Always On", "Always On+")
_SIGN_IN_MODES = ("Auto", "Manual")
_MODES = (*_ALWAYS, *_SIGN_IN_MODES)  # Older journals can still need Always On restored.
# The user manager can outlive logout, for example with another session open.
_TARGETS = ("default.target", "graphical-session.target")


def _directory():
    home = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    return Path(home) / "omarchy-windscribe"


def _lock_path():
    return Path(os.environ.get("XDG_RUNTIME_DIR") or _directory()) / "omarchy-windscribe-cli.lock"


def _boot():
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def _now():
    # Count suspend time. A reboot invalidates this clock, so record boot_id too.
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def _store(record):
    directory = _directory()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    journal = directory / "portal.json"
    if record is None:
        journal.unlink()
    else:
        with tempfile.NamedTemporaryFile("w", dir=directory, delete=False) as tmp:
            try:
                json.dump(record, tmp, allow_nan=False)
                tmp.flush()
                os.fsync(tmp.fileno())
                os.replace(tmp.name, journal)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
    _sync(directory)


def _sync(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _load():
    try:
        rec = json.loads((_directory() / "portal.json").read_text())
        if (rec["phase"] in ("starting", "open", "restoring")
                and rec["mode"] in _MODES and isinstance(rec["on"], bool)
                and re.fullmatch("[0-9a-f]{32}", rec["id"])
                and re.fullmatch("[0-9a-f]{64}", rec["network"])
                and isinstance(rec["boot"], str) and math.isfinite(rec["until"])):
            return rec
    except FileNotFoundError:
        return None
    except (OSError, KeyError, TypeError, ValueError, OverflowError):
        pass
    raise RuntimeError("Cannot read Wi-Fi recovery data. Check Windscribe's firewall.")


def _run(argv, message, timeout=3):
    # Never include CLI output, Wi-Fi identifiers or command arguments in errors.
    try:
        return subprocess.run(argv, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, check=True, timeout=timeout,
                              env={**os.environ, "LC_ALL": "C", "NO_COLOR": "1"},
                              encoding="utf-8", errors="replace").stdout
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError(message) from None


def _wifi():
    # device status exposes both per-device IP connectivity fields, even
    # though the default column list does not include either one.
    result = _run(["nmcli", "--colors", "no", "-t", "-e", "no", "-f",
                   "TYPE,STATE,CON-UUID,CON-PATH,IP4-CONNECTIVITY,IP6-CONNECTIVITY",
                   "device", "status"], "Could not check Wi-Fi with NetworkManager.", 2)
    networks = {}
    for line in result.splitlines():
        fields = line.split(":")
        if len(fields) != 6 or fields[0] != "wifi" or not fields[1].startswith("connected"):
            continue
        if not fields[2] or not fields[3].startswith("/"):
            continue
        # Include the activation path so leaving and rejoining the same SSID
        # ends the temporary exception. Do not save the name or UUID.
        key = hashlib.sha256((fields[2] + ":" + fields[3]).encode()).hexdigest()
        networks[key] = set(fields[4:])
    return networks


def detected():
    """An optional hint. A missing connectivity check never hides manual sign-in."""
    try:
        return any("portal" in states for states in _wifi().values())
    except RuntimeError:
        return False


def _cli(*args):
    return _run(["windscribe-cli", *args], "Windscribe did not confirm the Wi-Fi change.")


def _status():
    text = re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", _cli("status"))
    fields = {}
    for line in text.splitlines():
        key, sep, val = line.partition(":")
        if sep:
            fields[key.strip()] = val.strip()
    fw = fields.get("Firewall")
    connection = fields.get("Connection", "")
    if not fields.get("Login") or fw not in ("On", "Off", "Always On"):
        raise RuntimeError("Windscribe did not report its firewall status.")
    down = (connection == "Disconnected" or connection.startswith("Error:")
            or (not connection and fields["Login"] == "Logged out"))
    return fw, down


def _confirm(test):
    # A command can return before the engine finishes applying its effects.
    for _ in range(12):
        state = _status()
        if test(*state):
            return state
        time.sleep(0.2)
    raise RuntimeError("Windscribe has not confirmed the requested change.")


def _config():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def _quote(value, prefix=""):
    # systemd.syntax quoting, not shell quoting. Exec lines also use the ':'
    # prefix to turn off $ expansion. Never let a path add a unit directive.
    value = str(value)
    if not value.startswith("/") or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise RuntimeError("Wi-Fi recovery requires absolute paths.")
    return '"' + prefix + value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'


def _units(token):
    directory = _config() / "systemd/user"
    base = "omarchy-windscribe-portal-" + token
    return directory / (base + "-prepare.service"), directory / (base + ".service")


def _unit_text(token):
    prepare, _ = _units(token)
    command = f':{_quote(sys.executable)} -B {_quote(Path(__file__).resolve())}'
    # The next login has its own runtime directory. Never persist the old one.
    env = (f'Environment={_quote(_config(), "XDG_CONFIG_HOME=")}\n'
           f'Environment={_quote(_directory().parent, "XDG_STATE_HOME=")}')
    # One unit cannot both start before Windscribe and stop before it.
    # Only the second unit may invoke the CLI, which can start Windscribe.
    return (f"""[Unit]
Description=Restore Windscribe policy before startup
Before=windscribe.service

[Service]
Type=oneshot
{env}
ExecStart={command} --prepare {token}
""", f"""[Unit]
Description=Restore Windscribe protection after Wi-Fi sign-in
After={prepare.name} windscribe.service
PartOf=graphical-session.target windscribe.service

[Service]
Type=notify
{env}
ExecStart={command} --watch {token}
ExecStopPost={command} --stop {token}
TimeoutStartSec=6
TimeoutStopSec=20
Restart=on-failure
RestartSec=5
""")


def _systemctl(*args, timeout=5):
    return _run(["systemctl", "--user", *args], "Could not arm Wi-Fi recovery.", timeout)


def _disarm(units):
    # Never stop the current worker synchronously under the manager lock.
    # The token check makes a delayed stop hook or stale unit harmless.
    changed = False
    for unit in units:
        for target in _TARGETS:
            link = unit.parent / (target + ".wants") / unit.name
            if link.is_symlink() and os.readlink(link) == "../" + unit.name:
                link.unlink()
                _sync(link.parent)
                changed = True
        if unit.exists():
            unit.unlink()
            _sync(unit.parent)
            changed = True
    if changed:
        try:
            _systemctl("daemon-reload")
        except RuntimeError:
            # The user manager may already be shutting down.
            pass


def _start_worker(token):
    prepare, watch = _units(token)
    directory = watch.parent
    definitions = _unit_text(token)
    directory.mkdir(parents=True, exist_ok=True)
    created = []
    try:
        for unit, content in zip((prepare, watch), definitions):
            with unit.open("x", encoding="utf-8") as out:
                created.append(unit)
                out.write(content)
                out.flush()
                os.fsync(out.fileno())
        _enable_worker(prepare, watch)
    except (RuntimeError, OSError, ValueError):
        _disarm(created)
        raise


def _enable_worker(prepare, watch):
    directory = watch.parent
    for target in _TARGETS:
        wants = directory / (target + ".wants")
        wants.mkdir(exist_ok=True)
        for unit in (prepare, watch):
            (wants / unit.name).symlink_to("../" + unit.name)
        _sync(wants)
    for folder in (directory, directory.parent, _config()):
        _sync(folder)
    _systemctl("daemon-reload")
    for target in _TARGETS:
        enabled = _systemctl("show", target, "--property=Wants", "--value").split()
        if not {prepare.name, watch.name}.issubset(enabled):
            raise RuntimeError("Wi-Fi recovery is unavailable at login.")
    # Start only the watcher now. At the next user startup both units run.
    # Type=notify blocks until it has read our journal, before taking the lock.
    _systemctl("start", watch.name, timeout=8)
    # is-active succeeds if *any* supplied unit is active. Check both separately.
    _systemctl("is-active", "--quiet", watch.name)
    _systemctl("is-active", "--quiet", "graphical-session.target")


def _browser():
    try:
        proc = subprocess.Popen(["omarchy-launch-webapp", _LOGIN_PAGE],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        # Existing browsers hand off and exit. A fresh browser can stay open.
        if proc.wait(timeout=0.5) == 0:
            return
    except subprocess.TimeoutExpired:
        return
    except OSError:
        pass
    raise RuntimeError("Could not open the Wi-Fi sign-in page.")


def _remaining(rec):
    # An upgrade must end an older Always On exception immediately.
    if rec["mode"] in _ALWAYS or rec["boot"] != _boot():
        return 0
    seconds = math.ceil(rec["until"] - _now())
    return seconds if 0 < seconds <= _SECONDS else 0


def _view(rec):
    return {"active": True, "remaining": _remaining(rec),
            "error": rec.get("error", ""), "restoring": rec["phase"] == "restoring"}


def check_mode(mode, firewall):
    """A user-session recovery service cannot protect the next boot before login."""
    if mode in _ALWAYS or firewall in _ALWAYS:
        raise RuntimeError("Wi-Fi sign-in is unavailable with Always On. Review Protection.")
    if mode not in _SIGN_IN_MODES or firewall not in ("On", "Off"):
        raise RuntimeError("Check the Windscribe firewall mode before starting Wi-Fi sign-in.")


def _release(rec):
    if rec["network"] not in _wifi():
        raise RuntimeError("Wi-Fi changed while preparing sign-in.")
    fw, down = _status()
    prefs = protections.read()
    check_mode(prefs.get("mode"), fw)
    if (not _remaining(rec) or prefs.get("native") is not False or prefs.get("mode") != rec["mode"]):
        raise RuntimeError("Wi-Fi or firewall settings changed while preparing sign-in.")
    if not down:
        _cli("disconnect", "-n")
        fw, _ = _confirm(lambda fw, down: down)
    # Disconnecting can take long enough for another client to change policy.
    # Never turn off a firewall enabled since the user approved sign-in.
    prefs = protections.read()
    check_mode(prefs.get("mode"), fw)
    if (not _remaining(rec) or prefs.get("mode") != rec["mode"] or prefs.get("native") is not False
            or (fw == "On" and not rec["on"])):
        raise RuntimeError("Firewall settings changed while preparing sign-in.")
    if fw != "Off":
        _cli("firewall", "off")
    _confirm(lambda fw, down: down and fw == "Off")


def begin():
    """Called only after explicit consent for this sign-in."""
    rec = _load()
    if rec:
        return inspect()
    networks = _wifi()
    if len(networks) != 1:
        raise RuntimeError("Connect to one Wi-Fi network before starting sign-in.")
    prefs = protections.read()
    mode = prefs.get("mode")
    fw, _ = _status()
    check_mode(mode, fw)
    if prefs.get("native") is not False:
        raise RuntimeError("Turn off Windscribe Auto-connect before starting Wi-Fi sign-in.")

    rec = {"id": secrets.token_hex(16), "phase": "starting", "boot": _boot(),
           "network": next(iter(networks)), "until": _now() + _SECONDS,
           "mode": mode, "on": fw != "Off"}
    try:
        _store(rec)
        _start_worker(rec["id"])
    except (RuntimeError, OSError, ValueError) as e:
        # Nothing has been changed. Never open an exception without a worker.
        if (_directory() / "portal.json").exists():
            _store(None)
        raise RuntimeError("Could not prepare Wi-Fi recovery. Protection was left intact.") from e
    try:
        _release(rec)
        if not _remaining(rec) or rec["network"] not in _wifi():
            raise RuntimeError("Wi-Fi changed while opening sign-in.")
        _browser()
        rec["phase"] = "open"
        _store(rec)
        return _view(rec)
    except (ValueError, RuntimeError, OSError):
        restore()
        raise


def _restore_policy(rec):
    """Safe before windscribe.service starts. Do not invoke the CLI here."""
    mode = protections.read().get("mode")
    # Only versions through 2.1.1 could have changed Always On to Auto.
    if rec["mode"] in _ALWAYS and mode == "Auto" and not rec.get("review"):
        protections.apply({"mode": rec["mode"]}, expected={"mode": "Auto"})
        return rec["mode"]
    return mode


def _restore_settings(rec):
    # Always ask the CLI to enable a previously enabled firewall. The text
    # "Always On" by itself reflects the mode, not a live packet filter check.
    failed = False
    if rec["on"] or rec["mode"] in _ALWAYS:
        try:
            _cli("firewall", "on")
            _confirm(lambda fw, down: fw in ("On", "Always On"))
        except RuntimeError:
            failed = True
    mode = _restore_policy(rec)
    if failed or mode not in _MODES:
        raise RuntimeError(_FAILURE)
    if mode in _ALWAYS:
        if not rec["on"]:
            _cli("firewall", "on")
        _confirm(lambda fw, down: fw == "Always On")
    else:
        # If someone switched the firewall on during sign-in, leave it on.
        _confirm(lambda fw, down: fw == "On" or (not rec["on"] and fw == "Off"))
    if protections.read().get("mode") != mode:
        raise RuntimeError(_FAILURE)
    if mode == rec["mode"] or (mode in _ALWAYS and rec["mode"] not in _ALWAYS):
        return None
    return mode


def _review(rec):
    mode = rec["review"]
    return {"active": True, "remaining": 0, "restoring": True,
            "error": f"Firewall mode changed outside Wi-Fi sign-in. Review {mode} before resuming.",
            "conflict": {"id": rec["id"], "before": rec["mode"], "current": mode}}


def _mark_restoring(rec):
    if rec["phase"] != "restoring":
        rec["phase"] = "restoring"
        try:
            _store(rec)
        except OSError:
            # Even a full disk must not prevent re-enabling the firewall.
            pass


def restore(*, keep=None):
    """Idempotent manual or automatic recovery. Never disable protection here."""
    rec = _load()
    if keep is not None and (not rec or rec.get("review") not in _MODES
                             or keep != _review(rec)["conflict"]):
        raise RuntimeError("Wi-Fi recovery changed. Review the current settings.")
    if rec is None:
        return {}
    _mark_restoring(rec)
    try:
        changed = _restore_settings(rec)
        if changed:
            rec["review"] = changed
            rec.pop("error", None)
            review = _review(rec)
            if keep != review["conflict"]:
                _store(rec)
                return review
        _disarm(_units(rec["id"]))
        _store(None)
    except (OSError, RuntimeError, ValueError) as e:
        if not rec.get("error"):
            rec["error"] = _FAILURE
            try:
                _store(rec)
            except OSError:
                pass
        raise RuntimeError(_FAILURE) from e
    return {}


def inspect():
    """Called under the manager lock, including during the first startup poll."""
    try:
        rec = _load()
        if rec is None:
            return {}
        if rec["phase"] == "open" and _remaining(rec):
            return _view(rec)
        if (rec.get("review") in _MODES and not rec.get("error")
                and protections.read().get("mode") == rec["review"]):
            # Keep reconnects paused without repeatedly changing the firewall.
            # Explicit confirmation will recheck both the mode and live state.
            return _review(rec)
        # Unfinished setup, an old boot, expired timer or incomplete recovery.
        return restore()
    except (RuntimeError, OSError, ValueError):
        return {"active": True, "remaining": 0, "restoring": True, "error": _FAILURE}


def _due(rec):
    if rec["phase"] != "open" or not _remaining(rec):
        return True
    try:
        if rec["network"] not in _wifi():
            return True
        # With probes disabled NetworkManager can infer "full" from a
        # default route alone, including on a captive network.
        nm = "org.freedesktop.NetworkManager"
        checks = _run(["busctl", "--system", "get-property", nm,
                       "/org/freedesktop/NetworkManager", nm,
                       "ConnectivityCheckAvailable", "ConnectivityCheckEnabled"],
                      "Check unavailable.", 1)
        if checks.splitlines() != ["b true", "b true"]:
            return not _remaining(rec)
        # This refresh covers every interface. Only trust the original Wi-Fi
        # device's result, never the global result (which can be Ethernet).
        _run(["nmcli", "networking", "connectivity", "check"], "Check unavailable.",
             min(3, max(0.1, rec["until"] - _now())))
        states = _wifi().get(rec["network"])
        return not _remaining(rec) or states is None or ("full" in states and "portal" not in states)
    except RuntimeError:
        # Unavailable checks still allow manual sign-in and the deadline.
        return not _remaining(rec)


def _session(token, *, stopping):
    """Recover on logout or user startup, even within the original five minutes."""
    with _lock_path().open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rec = _load()
        if not rec or rec["id"] != token:
            return
        _mark_restoring(rec)
        # Write the policy first. During shutdown systemd can kill us while
        # waiting on the CLI. The next login must still get the original mode.
        if not stopping:
            _restore_policy(rec)
            return
        if rec.get("review") and not rec.get("error"):
            return
        try:
            _restore_policy(rec)
        except (OSError, RuntimeError, ValueError):
            pass  # Still try to turn the live firewall on.
        restore()


def _watch(token):
    rec = _load()
    if not rec or rec["id"] != token:
        return
    # The original worker must see "starting" before notifying begin(). A
    # replacement must restore immediately, even on the same boot or if the
    # login preparer couldn't persist "restoring" (e.g. the disk filled).
    restarted = rec["phase"] != "starting"
    address = os.environ["NOTIFY_SOCKET"]
    if address.startswith("@"):
        address = "\0" + address[1:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.sendto(b"READY=1", address)

    while rec and rec["id"] == token:
        if restarted or _due(rec):
            with _lock_path().open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                current = _load()
                if not current or current["id"] != token:
                    return
                # If startup just completed while waiting for the lock, start
                # watching. If the initiator died during setup, restore now.
                if rec["phase"] == "starting" and current["phase"] == "open":
                    rec = current
                    continue
                try:
                    restore()
                    return
                except RuntimeError:
                    pass
            time.sleep(5)
        else:
            time.sleep(min(2, _remaining(rec)))
        rec = _load()


if __name__ == "__main__":
    if (len(sys.argv) != 3 or sys.argv[1] not in ("--watch", "--prepare", "--stop")
            or not re.fullmatch("[0-9a-f]{32}", sys.argv[2])):
        sys.exit(2)
    if sys.argv[1] == "--watch":
        _watch(sys.argv[2])
    else:
        _session(sys.argv[2], stopping=sys.argv[1] == "--stop")
