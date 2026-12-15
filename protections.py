"""Windscribe Linux CLI preferences. The caller serializes settings and CLI actions.

One save replaces all requested keys together, using confedit's recovery and
identity checks. The running client reloads them in stages. A successful
return confirms the file only. Windscribe 2.25.8's reload-config is a no-op.
"""

import ipaddress
import os
import re

import apps
import confedit

_MODES = ("Auto", "Manual", "Always On", "Always On+")
_BOOL_KEYS = {"lan": "AllowLANTraffic", "native": "Autoconnect"}
_FIELDS = {"mode", "split", *_BOOL_KEYS}
_DOMAIN = re.compile(
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+"
    r"[A-Za-z][A-Za-z0-9-]{0,61}[A-Za-z]"
)
_CONTROL = re.compile(r"[\x00-\x1f\x7f\ud800-\udfff]")


def _path():
    home = os.getenv("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(home, "Windscribe", "windscribe_cli.conf")


def _decode_list(value):
    """Decode Qt INI lists of printable paths, Flatpak IDs or destinations.

    Leave a setting unavailable if it uses an unsupported escape or a
    malformed quote. Guessing at its elements could change routing.
    """
    if not isinstance(value, str):
        raise ValueError("Missing or ambiguous split tunneling list.")
    if value in ("", "@Invalid()"):
        return []
    items = []
    current = []
    quoted = escaped = False
    for char in value:
        if escaped:
            if char not in ('\\', '"', "'", '?'):
                raise ValueError("Unsupported escape in Windscribe preferences.")
            current.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == '"':
            quoted = not quoted
        elif char in ",;" and not quoted:
            items.append("".join(current))
            current = []
            if char == ";":
                break
        elif not quoted and not current and char in " \t":
            continue
        else:
            current.append(char)
    if escaped or quoted:
        raise ValueError("Incomplete split tunneling list.")
    if current:
        items.append("".join(current))
    if any(_CONTROL.search(item) for item in items):
        raise ValueError("Unsupported character in split tunneling list.")
    return [s for s in items if s]


def _encode_list(items):
    """QSettings QStringList escaping for already validated, printable values."""
    encoded = []
    for item in items:
        escaped = item.replace("\\", "\\\\").replace('"', '\\"')
        if item != item.strip() or any(c in item for c in ',;='):
            escaped = '"' + escaped + '"'
        encoded.append(escaped)
    return ", ".join(encoded)


def _settings(lines):
    # QSettings can read duplicate sections differently from a line editor.
    # Refuse ambiguous keys without hiding unrelated controls.
    data = {}
    in_section = False
    for line in lines:
        line = line.strip()
        if line.startswith("["):
            in_section = line == "[Connection]"
        elif in_section and "=" in line:
            key, value = line.split("=", 1)
            key = key.strip()
            data[key] = value.strip() if key not in data else None

    out = {}
    if data.get("FirewallMode") in _MODES:
        out["mode"] = data["FirewallMode"]
    for field, key in _BOOL_KEYS.items():
        if data.get(key) in ("true", "false"):
            out[field] = data[key] == "true"
    active = data.get("SplitTunnelingEnabled")
    mode = data.get("SplitTunnelingMode")
    if active in ("true", "false") and mode in ("Include", "Exclude"):
        try:
            out["split"] = {
                "mode": mode if active == "true" else "Off",
                "apps": _decode_list(data["SplitTunnelingApps"]),
                "routes": _decode_list(data["SplitTunnelingRoutes"]),
            }
        except (KeyError, ValueError):
            pass
    return out


def _check_status(status):
    if status == confedit.EXIT_MISSING:
        raise RuntimeError("Windscribe preferences are missing. Start the Linux CLI first.")
    if status == confedit.EXIT_RACED:
        raise RuntimeError("Windscribe is still updating preferences. Refresh and retry.")
    if status:
        raise RuntimeError("Cannot safely update Windscribe preferences. Check permissions and pending recovery.")


def read():
    """Read available settings. An absent or unsupported field is never 'off'."""
    path = _path()
    try:
        # A previous writer may have been interrupted with a newer file
        # held aside. Let the same locked journal machinery resolve it.
        if os.path.lexists(os.path.join(os.path.dirname(os.path.realpath(path)),
                                       confedit.JOURNAL_NAME)):
            _check_status(confedit.update(path, lambda lines: lines))
        return _settings(confedit.read_lines(path))
    except FileNotFoundError:
        return {}
    except OSError as error:
        raise RuntimeError("Cannot read Windscribe preferences.") from error


def _route(value):
    """Accept Windscribe IP literals, aligned CIDRs and individual hostnames."""
    if not isinstance(value, str) or not value or _CONTROL.search(value) or '%' in value:
        raise ValueError("Enter an IP address, subnet or hostname.")
    value = value.strip()
    if len(value) <= 253 and _DOMAIN.fullmatch(value):
        return value.lower(), True
    if "://" in value:
        raise ValueError("Enter only the hostname. The rule affects the entire site.")
    if "*" in value:
        raise ValueError("Wildcards are unsupported. Enter each hostname separately.")
    try:
        if "/" in value:
            if not re.fullmatch(r"[0-9]{1,3}", value.partition("/")[2]):
                raise ValueError()
            return str(ipaddress.ip_network(value, strict=True)), False
        return str(ipaddress.ip_address(value)), False
    except ValueError:
        raise ValueError("Enter a hostname, IP address or aligned subnet such as 192.0.2.0/24.") from None


def validate_split(split):
    """Validate and normalize a draft without requiring installed applications."""
    if not isinstance(split, dict) or split.keys() - {"mode", "apps", "routes"}:
        raise ValueError("Invalid split tunneling settings.")
    mode = split.get("mode")
    programs = split.get("apps", [])
    routes = split.get("routes", [])
    if mode not in ("Off", "Include", "Exclude"):
        raise ValueError("Choose Off, Include or Exclude.")
    if not isinstance(programs, list) or not isinstance(routes, list):
        raise ValueError("Expected lists of applications and destinations.")
    if len(programs) > 50:
        raise ValueError("Windscribe supports up to 50 apps.")
    if mode == "Include" and not (programs or routes):
        raise ValueError("Include requires at least one app or destination.")
    for app in programs:
        if not isinstance(app, str) or _CONTROL.search(app) or len(app) > 4096:
            raise ValueError("Invalid app entry.")
        if not app.startswith("/") and not (len(app) <= 255 and apps.FLATPAK_ID.fullmatch(app)):
            raise ValueError("Select an executable or a Flatpak app ID.")
    if len(set(programs)) != len(programs):
        raise ValueError("An app appears more than once.")

    normalized = []
    hostnames = 0
    for i, route in enumerate(routes, 1):
        try:
            value, is_hostname = _route(route)
        except ValueError as error:
            raise ValueError(f"Destination {i}. {error}") from None
        normalized.append(value)
        hostnames += is_hostname
        if hostnames > 50 or i - hostnames > 4096:
            raise ValueError("Windscribe supports up to 50 hostnames and 4,096 IP rules.")
    if len(set(normalized)) != len(normalized):
        raise ValueError("A destination appears more than once.")
    return {"mode": mode, "apps": list(programs), "routes": normalized}


def missing_apps(split):
    """Return missing apps and ambiguous launchers, in the order supplied."""
    unavailable = []
    installed = None
    for app in split.get("apps", []):
        if app.startswith("/"):
            if apps.shared_launcher(app) or not apps.resolve(app):
                unavailable.append(app)
        else:
            if installed is None:
                installed = apps.collect()
            if app not in installed:
                unavailable.append(app)
    return unavailable


def _changes(current, changes, restoring):
    """Map UI fields to a minimal set of existing INI keys."""
    edits = {}
    for name, value in changes.items():
        if name not in current:
            raise RuntimeError(f"Windscribe has no usable {name} preference.")
        if name == "mode":
            if value not in _MODES:
                raise ValueError("Invalid firewall mode.")
            edits["FirewallMode"] = value
        elif name in _BOOL_KEYS:
            if not isinstance(value, bool):
                raise ValueError(f"Expected a boolean for {name}.")
            edits[_BOOL_KEYS[name]] = str(value).lower()
        elif name == "split":
            if not isinstance(value, dict):
                raise ValueError("Invalid split tunneling settings.")
            # A bare 'Off' must not delete dormant apps or routes.
            rules = {**current["split"], **value} if value.get("mode") == "Off" else value
            split = validate_split(rules)
            if restoring:
                # Preserve spelling and missing apps in a previous snapshot.
                split["routes"] = rules.get("routes", [])
            elif split["mode"] != "Off" and missing_apps(split):
                raise ValueError("A selected app is missing or uses a shared launcher. Review the app list.")
            active = split["mode"] != "Off"
            edits["SplitTunnelingEnabled"] = str(active).lower()
            if active:
                edits["SplitTunnelingMode"] = split["mode"]
            for field, key in (("apps", "SplitTunnelingApps"), ("routes", "SplitTunnelingRoutes")):
                if split[field] != current["split"][field]:
                    edits[key] = _encode_list(split[field])
    return edits


def apply(changes, expected=None, *, restoring=False):
    """Commit a protected batch and return its on-disk state.

    expected may contain a subset of read(). Check it again every time the
    engine races this write. Never restore a cached copy of the entire file.
    """
    if not isinstance(changes, dict) or changes.keys() - _FIELDS:
        raise ValueError("Unknown protection setting.")
    if expected is not None and (not isinstance(expected, dict) or expected.keys() - _FIELDS):
        raise ValueError("Invalid previous settings.")
    guard = dict(expected or {})
    target = {}

    def prepare(lines):
        current = _settings(lines)
        # Remember touched fields on the first attempt, including callers
        # without an explicit 'expected'. Rebase only over unrelated saves.
        for field in changes:
            if field in current:
                guard.setdefault(field, current[field])
        if any(k not in current or current[k] != v for k, v in guard.items()):
            raise RuntimeError("Windscribe settings changed elsewhere. Refresh before trying again.")
        result = lines
        for key, value in _changes(current, changes, restoring).items():
            if confedit.value_of(result, "Connection", key) != value:
                result = confedit.edit_line(result, "Connection", key, value)
                if result is None:
                    return None
        target.update(_settings(result))
        return result

    if not changes:
        return read()
    try:
        _check_status(confedit.update(_path(), prepare))
        actual = read()
    except OSError as error:
        raise RuntimeError("Could not save Windscribe preferences.") from error
    if any(actual.get(k) != target.get(k) for k in guard):
        raise RuntimeError("Windscribe replaced a saved setting. Refresh and check the current values.")
    return actual
