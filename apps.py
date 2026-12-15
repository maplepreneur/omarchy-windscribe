#!/usr/bin/env python3
"""List installed apps as split-tunneling candidates, for the panel's picker.

Windscribe can also match a selected process's children. Each desktop
entry's Exec line is reduced to an executable or a Flatpak application ID
to avoid selecting a launcher shared by many apps. Windscribe 2.25.8
accepts both kinds of identifier on Linux.

The picker drops ambiguous entries:

  * Sandbox launchers with no identifiable application. Excluding
    /usr/bin/flatpak, for example, would catch every Flatpak app.
  * Anything that resolves to a shell, since a prefix match on /usr/bin/bash
    would catch most of the session, and anything that runs as another user,
    for the same reason.
  * Launcher stubs. Entries that go through hyprctl, uwsm, a terminal chooser
    or Omarchy's web-app handlers name the dispatcher, not the app, and the
    dispatcher has usually handed off to something else by the time the app
    opens a socket. Offering them would promise an exclusion that never fires.

Usage: apps.py            every candidate app, JSON, sorted by name
Prints [{"value": <path or id>, "label": <name>, "description": <detail>}, ...].
"""
import json
import os
import re
import shlex
import stat
import sys

# Exec lines carry these placeholders for files and URLs; none survive here.
FIELD_CODES = {"%f", "%F", "%u", "%U", "%d", "%D", "%n", "%N",
               "%i", "%c", "%k", "%v", "%m"}

# Runners whose path says nothing about which app is being launched.
SANDBOX_RUNNERS = {"flatpak", "snap", "flatpak-spawn"}
SHELLS = {"sh", "bash", "zsh", "fish", "dash", "ksh", "tcsh", "env",
          "gtk-launch", "xdg-open"}
DISPATCHERS = {"hyprctl", "uwsm", "xdg-terminal-exec", "dbus-launch"}
DISPATCHER_PREFIXES = ("omarchy-launch-", "omarchy-webapp-handler-")
FLATPAK_ID = re.compile(r"(?:[A-Za-z_][A-Za-z_0-9]*\.){2,}[A-Za-z_][A-Za-z_0-9-]*")


def shared_launcher(program):
    base = os.path.basename(program)
    return (base in SANDBOX_RUNNERS or base in SHELLS or base in DISPATCHERS
            or base.startswith(DISPATCHER_PREFIXES))


def data_dirs():
    """Every directory that can hold desktop entries, most specific first."""
    home = os.path.expanduser("~")
    data_home = os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    dirs = [data_home]
    raw = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    dirs.extend(d for d in raw.split(":") if d)
    dirs += [os.path.join(data_home, "flatpak", "exports", "share"),
             "/var/lib/flatpak/exports/share"]
    return [os.path.join(d, "applications") for d in dict.fromkeys(dirs)]


def parse_entry(path):
    """Returns (name, exec_line) from a .desktop file, or None to skip it."""
    name = None
    exec_line = None
    in_entry = False
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if line.startswith("["):
                    # Only the first group describes the app itself; the
                    # Desktop Action groups after it are separate launchers.
                    if in_entry:
                        break
                    in_entry = line == "[Desktop Entry]"
                    continue
                if not in_entry or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip()
                if key == "Type" and value != "Application":
                    return None
                if key in ("NoDisplay", "Hidden") and value.lower() == "true":
                    return None
                if key == "Name" and name is None:
                    name = value
                elif key == "Exec" and exec_line is None:
                    exec_line = value
    except OSError:
        return None
    if not name or not exec_line:
        return None
    return name, exec_line


def program_of(exec_line):
    """The binary or Flatpak ID an Exec line runs, or None for a launcher."""
    try:
        parts = shlex.split(exec_line)
    except ValueError:
        return None
    parts = [p for p in parts if p not in FIELD_CODES]
    # Strip leading VAR=value assignments and an `env` wrapper around them.
    while parts and (("=" in parts[0] and not parts[0].startswith("/"))
                     or os.path.basename(parts[0]) == "env"):
        parts.pop(0)
    if not parts:
        return None
    program = parts[0]
    if os.path.basename(program) == "flatpak" and parts[1:2] == ["run"]:
        # Exported .desktop files place --option=value flags before the ID.
        # Never guess from a URL, a different command or an app argument.
        app_id = next((p for p in parts[2:] if not p.startswith("-")), "")
        return app_id if len(app_id) <= 255 and FLATPAK_ID.fullmatch(app_id) else None
    if shared_launcher(program):
        return None
    return resolve(program)


def resolve(program):
    """Absolute path to an executable file, or None."""
    if program.startswith("/"):
        candidate = program
    else:
        candidate = None
        for directory in (os.environ.get("PATH") or "/usr/bin").split(":"):
            if not directory:
                continue
            guess = os.path.join(directory, program)
            if os.path.isfile(guess) and os.access(guess, os.X_OK):
                candidate = guess
                break
    if not candidate:
        return None
    candidate = os.path.realpath(candidate)
    if shared_launcher(candidate) or not os.path.isfile(candidate) or not os.access(candidate, os.X_OK):
        return None
    # A program that runs as another user is a wrapper around the real app,
    # and a prefix match on it would catch everything launched through it.
    try:
        mode = os.stat(candidate).st_mode
    except OSError:
        return None
    if mode & (stat.S_ISUID | stat.S_ISGID):
        return None
    return candidate


def collect():
    by_path = {}
    seen_files = set()
    for directory in data_dirs():
        try:
            names = sorted(os.listdir(directory))
        except OSError:
            continue
        for entry in names:
            if not entry.endswith(".desktop") or entry in seen_files:
                continue
            # An entry in a more specific directory shadows the same file
            # name later on, which is how a user override is meant to work.
            seen_files.add(entry)
            parsed = parse_entry(os.path.join(directory, entry))
            if not parsed:
                continue
            name, exec_line = parsed
            path = program_of(exec_line)
            if not path:
                continue
            # Several entries can share one binary; the shortest name is
            # nearly always the app itself rather than a variant of it.
            if path not in by_path or len(name) < len(by_path[path]):
                by_path[path] = name
    return by_path


def main():
    by_path = collect()
    apps = [{"value": path, "label": name,
             "description": path if path.startswith("/") else "Flatpak · " + path}
            for path, name in by_path.items()]
    apps.sort(key=lambda a: (a["label"].lower(), a["value"]))
    json.dump(apps, sys.stdout, separators=(",", ":"))


if __name__ == "__main__":
    main()
