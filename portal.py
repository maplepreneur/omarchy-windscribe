#!/usr/bin/env python3
"""Temporary Wi-Fi sign-in, with recovery independent of the Omarchy shell.

The manager holds the shared CLI lock across begin(), inspect() and restore().
The detached worker uses the same lock to restore, never to poll the network.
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
_MODES = (*_ALWAYS, "Auto", "Manual")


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


def _start_worker(token):
    # Type=notify makes systemd-run wait for the worker itself to confirm that
    # it read our journal. The worker sends READY before attempting our lock.
    argv = ["systemd-run", "--user", "--collect", "--quiet",
            "--unit=omarchy-windscribe-portal-" + token,
            "--property=Type=notify", "--property=TimeoutStartSec=6",
            "--property=Restart=on-failure", "--property=RestartSec=3",
            "--expand-environment=no"]
    for name in ("XDG_STATE_HOME", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME"):
        if os.environ.get(name):
            argv.append("--setenv=" + name)
    argv.extend([sys.executable, "-B", str(Path(__file__).resolve()), "--watch", token])
    _run(argv, "Could not start automatic firewall recovery. Protection was left intact.", 8)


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
    if rec["boot"] != _boot():
        return 0
    seconds = math.ceil(rec["until"] - _now())
    return seconds if 0 < seconds <= _SECONDS else 0


def _view(rec):
    return {"active": True, "remaining": _remaining(rec),
            "error": rec.get("error", ""), "restoring": rec["phase"] == "restoring"}


def _release(rec):
    prefs = protections.read()
    if (not _remaining(rec) or rec["network"] not in _wifi()
            or prefs.get("native") is not False or prefs.get("mode") != rec["mode"]):
        raise RuntimeError("Wi-Fi or firewall settings changed while preparing sign-in.")
    _, down = _status()
    if not down:
        _cli("disconnect", "-n")
        _confirm(lambda fw, down: down)
    if rec["mode"] in _ALWAYS:
        protections.apply({"mode": "Auto"}, expected={"mode": rec["mode"], "native": False})
    fw, _ = _confirm(lambda fw, down: down and fw != "Always On")
    # Disconnecting can take long enough for another client to change policy.
    # Never turn off a firewall enabled since the user approved sign-in.
    prefs = protections.read()
    expected = "Auto" if rec["mode"] in _ALWAYS else rec["mode"]
    if (prefs.get("mode") != expected or prefs.get("native") is not False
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
    if prefs.get("native") is not False:
        raise RuntimeError("Turn off Windscribe Auto-connect before starting Wi-Fi sign-in.")
    mode = prefs.get("mode")
    fw, _ = _status()
    if mode not in _MODES or ((fw == "Always On") != (mode in _ALWAYS)):
        raise RuntimeError("Check the Windscribe firewall mode before starting Wi-Fi sign-in.")

    rec = {"id": secrets.token_hex(16), "phase": "starting", "boot": _boot(),
           "network": next(iter(networks)), "until": _now() + _SECONDS,
           "mode": mode, "on": fw != "Off"}
    try:
        _store(rec)
        _start_worker(rec["id"])
    except (RuntimeError, OSError) as e:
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
    mode = protections.read().get("mode")
    if rec["mode"] in _ALWAYS and mode == "Auto" and not rec.get("review"):
        # Preserve the startup policy even if the engine has stopped.
        protections.apply({"mode": rec["mode"]}, expected={"mode": "Auto"})
        mode = rec["mode"]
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


def restore(*, keep=None):
    """Idempotent manual or automatic recovery. Never disable protection here."""
    rec = _load()
    if keep is not None and (not rec or rec.get("review") not in _MODES
                             or keep != _review(rec)["conflict"]):
        raise RuntimeError("Wi-Fi recovery changed. Review the current settings.")
    if rec is None:
        return {}
    if rec["phase"] != "restoring":
        rec["phase"] = "restoring"
        try:
            _store(rec)
        except OSError:
            # Even a full disk must not prevent re-enabling the firewall.
            pass
    try:
        changed = _restore_settings(rec)
        if changed:
            rec["review"] = changed
            rec.pop("error", None)
            review = _review(rec)
            if keep != review["conflict"]:
                _store(rec)
                return review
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


def _watch(token):
    rec = _load()
    if not rec or rec["id"] != token:
        return
    address = os.environ["NOTIFY_SOCKET"]
    if address.startswith("@"):
        address = "\0" + address[1:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.sendto(b"READY=1", address)

    while True:
        rec = _load()
        if not rec or rec["id"] != token:
            return
        if _due(rec):
            with _lock_path().open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                current = _load()
                if not current or current["id"] != token:
                    return
                # If startup just completed while waiting for the lock, start
                # watching. If the initiator died during setup, restore now.
                if rec["phase"] == "starting" and current["phase"] == "open":
                    continue
                try:
                    restore()
                    return
                except RuntimeError:
                    pass
            time.sleep(5)
        else:
            time.sleep(min(2, _remaining(rec)))


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "--watch" or not re.fullmatch("[0-9a-f]{32}", sys.argv[2]):
        sys.exit(2)
    _watch(sys.argv[2])
