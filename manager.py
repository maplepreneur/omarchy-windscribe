"""One serialized Windscribe operation per request from the Omarchy service.

Local choices, observed CLI state and temporary Windscribe preferences are
separate. All operations, including recovery after a shell reload, take the
same advisory lock as portal.py. Requests arrive on stdin, never via a shell.
"""
import contextlib
import fcntl
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

import portal
import protections


STATE_DIR = Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state") / "omarchy-windscribe"
RUNTIME = Path(os.getenv("XDG_RUNTIME_DIR") or STATE_DIR)
LOCK = RUNTIME / "omarchy-windscribe-cli.lock"
COLORS = ("accent", "red", "yellow", "green", "cyan", "blue", "magenta")
PROTOCOLS = ("Auto", "WireGuard", "UDP", "TCP", "Stealth", "WStunnel")
# The CLI can interpret these as a protocol for the last location rather
# than a name. Its argument parser also recognises IKEv2 on Linux.
PROTOCOL_SELECTORS = {p.lower() for p in PROTOCOLS[1:]} | {"ikev2"}
MANAGED = ("mode", "lan", "split")
LOCATION_FAILURE = re.compile(r"location does not exist or is disabled|location is unavailable", re.I)
NATIVE_NOTICE = ("Disable Windscribe Auto-connect? Windscribe can otherwise choose a different server. "
                 "With it disabled, automatic recovery requires the Omarchy shell and plugin.")


def cli(*args):
    try:
        p = subprocess.run(["windscribe-cli", *args], timeout=6, capture_output=True,
                           text=True, errors="replace", stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Windscribe did not answer. Refresh status and try again.") from exc
    except OSError as exc:
        raise RuntimeError("Cannot start windscribe-cli.") from exc
    out = re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", p.stdout).strip()
    if p.returncode:
        raise RuntimeError(" ".join((p.stderr or out).split())[:220] or "Windscribe command failed.")
    return out


def status():
    raw = cli("status")
    fields = {k.strip().lower(): v.strip() for k, _, v in
              (line.partition(":") for line in raw.splitlines())}
    login, conn = fields.get("login", ""), fields.get("connection", "")
    if not login or (login == "Logged in" and not conn):
        raise RuntimeError("Incomplete response from Windscribe.")
    match = re.fullmatch(r"Connected to (.+?)(?: \((checking the connection|network interference detected)\))?", conn)
    return dict(raw=raw, signed=login == "Logged in", conn=conn,
                connected=bool(match), where=match[1] if match else "",
                ready=bool(match and not match[2]), online=fields.get("internet") == "Available",
                down=conn == "Disconnected" or conn.startswith("Error:"),
                firewall=fields.get("firewall"), ip=fields.get("ip", ""))


def atomic_save(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w") as fp:
        temp = Path(fp.name)
        try:
            json.dump(data, fp, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            fp.flush()
            os.fsync(fp.fileno())
            os.replace(temp, path)
            fd = os.open(path.parent, os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            temp.unlink(missing_ok=True)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def label(value):
    return " ".join(str(value or "").split())[:128]


def destination(row):
    require(isinstance(row, dict), "Choose a location.")
    args = row.get("args")
    require(isinstance(args, list) and len(args) in (1, 2) and
            all(isinstance(v, str) and 0 < len(v) <= 128 for v in args), "Invalid destination.")
    if len(args) == 2:
        require(args[0] == "static", "Invalid static destination.")
        try:
            ipaddress.IPv4Address(args[1])
        except ValueError as exc:
            raise ValueError("Choose the exact static IP in Locations.") from exc
    else:
        require(re.fullmatch(r"[\w][\w .()'’&,+-]*", args[0], re.UNICODE)
                and args[0].lower() not in ("static", "fav"), "Unsupported location name.")
    return dict(args=args, title=label(row.get("title")) or args[-1],
                subtitle=label(row.get("subtitle")), key=":".join(args),
                region=label(row.get("region")), kind=label(row.get("kind")))


def same_destination(a, b):
    # v1 recents have no kind or region. An exact static IP is its own identity.
    if a["args"] != b["args"]:
        return False
    if a["args"][:1] == ["static"] or not a.get("kind") or not b.get("kind"):
        return True
    if (a["kind"], a.get("region")) != (b["kind"], b.get("region")):
        return False
    # The server title includes the city. A nickname can move within a region.
    return a["kind"] != "server" or a["title"] == b["title"]


def resolve(target):
    """A saved name is unsafe if an update reassigns it or introduces a duplicate."""
    name = target["args"][0]
    if name == "static" or (name == "best" and target["kind"] in ("", "best")):
        return target, []
    require(name.lower() != "best" and name.lower() not in PROTOCOL_SELECTORS,
            "Windscribe reserves this name. Choose another destination.")
    matches = {}
    found = False
    pro_only = True
    for line in cli("locations").splitlines():
        clean = re.sub(r"\s*\((10 Gbps|Pro|Disabled)\)(?=\s|\(|$)", "", line, flags=re.I)
        parts = [s.strip() for s in clean.split(" - ", 2)]
        if len(parts) < 2 or not all(parts[:2]) or parts[0] == "Best Location":
            continue
        found = True
        region, city = parts[:2]
        flags = line.lower()
        options = [("city", city, city)]
        if region != city:
            options.append(("region", region, region))
        if len(parts) > 2 and parts[2] != city:
            options.append(("server", parts[2], city + " · " + parts[2]))
        for kind, selector, title in options:
            if selector.casefold() != name.casefold():
                continue
            cities = matches.setdefault((kind, region, title), set())
            # The CLI prints (Pro) instead of (Disabled) for locations the
            # current account cannot use. Requesting one can drop a working VPN.
            if "(pro)" in flags:
                continue
            pro_only = False
            if "(disabled)" not in flags:
                cities.add(city)
    require(found, "Could not check locations. Refresh and try again.")
    require(len(matches) <= 1, "Multiple locations share that name. Choose a unique datacentre.")
    if not matches:
        raise RuntimeError("Location is unavailable. Choose another location.")
    (kind, region, title), cities = next(iter(matches.items()))
    require((not target["kind"] or target["kind"] == kind) and
            (not target["region"] or target["region"] == region) and
            (kind != "server" or not target["kind"] or target["title"] == title),
            "This name now identifies a different location. Choose a new destination.")
    # Country codes win over nicknames and are omitted from the CLI catalogue.
    require(kind != "server" or not re.fullmatch(r"[A-Za-z]{2}", name),
            "This nickname can select a country instead. Choose another server.")
    require(not pro_only, "Windscribe Pro is required for this location.")
    if not cities:
        raise RuntimeError("Location is unavailable. Choose another location.")
    return {**target, "kind": kind, "region": region, "title": title}, sorted(cities)


def migrate_target(row, is_profile=False):
    # Last used follows mutable client state. Old city-only static selectors
    # can match several addresses. Keep them editable but never guess an IP.
    args = row.get("args")
    if args == [] or (isinstance(args, list) and len(args) == 2 and args[0] == "static"
                      and isinstance(args[1], str) and re.fullmatch(r"[\w][\w .'’-]*", args[1])
                      and not re.fullmatch(r"[\d.]+", args[1])):
        old = profile({**row, "args": ["best"]}) if is_profile else destination({**row, "args": ["best"]})
        return {**old, "kind": "unresolved", "args": args, "key": "unresolved",
                "subtitle": "Select an exact location before connecting"}
    return profile(row) if is_profile else destination(row)


def profile(row):
    target = destination(row)
    name = label(row.get("name"))
    require(0 < len(name) <= 32, "Enter a profile name up to 32 characters.")
    pid = row.get("id") or secrets.token_hex(8)
    require(isinstance(pid, str) and re.fullmatch("[a-zA-Z0-9]{1,32}", pid), "Invalid profile ID.")
    backup = destination(row["backup"]) if row.get("backup") else None
    require(not backup or backup["args"] != target["args"], "Choose a different backup.")
    protocol, port = row.get("protocol") or "Auto", row.get("port") or 0
    require(protocol in PROTOCOLS and type(port) is int and 0 <= port <= 65535
            and (not port or protocol != "Auto"), "Check the protocol and port.")
    require(row.get("mode") in (None, "Auto", "Always On", "Manual"), "Unknown firewall mode.")
    for key in ("auto", "lan"):
        require(row.get(key) is None or type(row[key]) is bool, "Invalid profile switch.")
    split = protections.validate_split(row["split"]) if row.get("split") is not None else None
    return dict(target, id=pid, name=name, color=row.get("color") if row.get("color") in COLORS else "accent",
                backup=backup, protocol=protocol, port=port, mode=row.get("mode"),
                auto=row.get("auto"), lan=row.get("lan"), split=split)


def load_state(directory):
    path = directory / "manager-v2.json"
    legacy = directory / "state.json"
    current = path.exists()
    src = path if current else legacy
    data = json.loads(src.read_text()) if src.exists() else {}
    require(isinstance(data, dict) and data.get("version", None if current else 2) == 2,
            "Unrecognized manager state.")
    for key in ("profiles", "recents", "stars"):
        items = data.setdefault(key, [])
        require(isinstance(items, list) and all(isinstance(r, dict) and isinstance(r.get("args"), list)
                                                 for r in items), "Invalid saved " + key)
    require(all(isinstance(p.get("id"), str) and p["id"] and p.get("name") for p in data["profiles"]),
            "Invalid saved profile.")
    require(len({p["id"] for p in data["profiles"]}) == len(data["profiles"]), "Duplicate saved profile ID.")
    if not current:
        # The old writer drops fields it doesn't understand. Leave it a rollback copy.
        data["version"] = 2
        data["profiles"] = [migrate_target(p, True) for p in data.get("profiles", [])]
        data["recents"] = [migrate_target(r) for r in data.get("recents", [])]
        if data.get("autoConnect") is True and data["recents"] and data["recents"][0]["kind"] != "unresolved":
            data["target"] = data["recents"][0]
    for item in data["profiles"] + data["stars"] + data["recents"]:
        if item.get("kind") != "unresolved":
            destination(item)
        if item.get("backup"):
            destination(item["backup"])
    for key in ("pending", "target", "active"):
        if data.get(key):
            destination(data[key])
    if not current:
        atomic_save(path, data)
    return data


def effective(prefs, overrides):
    return {**prefs, **{k: overrides[k] for k in (*MANAGED, "auto") if overrides.get(k) is not None}}


def reductions(before, after):
    changes = []
    if before.get("mode") in ("Always On", "Always On+") and after.get("mode") != before["mode"]:
        changes.append("Always On will end. Traffic may go outside the VPN after disconnecting.")
    if after.get("lan") and not before.get("lan"):
        changes.append("Local network access will be allowed.")
    if before.get("auto") and not after.get("auto"):
        changes.append("Automatic reconnect will stop.")
    split = after.get("split", {})
    if split != before.get("split") and split.get("mode") in ("Include", "Exclude"):
        rules = split.get("apps", []) + split.get("routes", [])
        if split["mode"] == "Include":
            changes.append("Only the listed traffic will use the VPN. Everything else bypasses it.")
        else:
            changes.append("These apps and destinations will bypass the VPN.")
        changes.append("\n".join(rules))
    return "\n".join(changes)


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


class Manager:
    def __init__(self, directory=STATE_DIR):
        self.path = directory / "manager-v2.json"
        self.latch = (RUNTIME if directory == STATE_DIR else directory) / "omarchy-windscribe-stopped"
        self.data = load_state(directory)
        self.report = {}
        self.prefs = {}
        self.wifi = {}
        self.reply = {}
        self.request = {}

    def save(self, **updates):
        data = {**self.data, **updates}
        atomic_save(self.path, data)
        self.data = data

    def observe(self):
        self.report = {}
        self.report = status()
        self.reply.pop("statusError", None)
        return self.report

    def globals(self):
        values = dict(self.prefs)
        if self.data.get("routing"):
            values["mode"] = self.data["routing"]["after"]
        return {**values, **self.data.get("original", {}), "auto": self.data.get("autoConnect") is True}

    def active(self):
        return self.data.get("active") or {}

    def auto(self):
        return effective(self.globals(), self.active()).get("auto", False)

    def confirm(self, title, reason, subject):
        token = digest([title, reason, subject])
        if self.request.get("confirm") == token:
            return True
        self.reply["prompt"] = dict(title=title, reason=reason, token=token)
        return False

    def refresh_firewall(self, allowed):
        for _ in range(12):
            if self.observe()["firewall"] in allowed:
                return
            time.sleep(0.12)
        raise RuntimeError("Windscribe has not confirmed the firewall change. Refresh status.")

    def firewall(self, enabled):
        if not enabled:
            require(self.prefs.get("mode") not in ("Always On", "Always On+") and self.report.get("firewall") != "Always On",
                    "Change Firewall mode to Auto before turning off the firewall.")
        cli("firewall", "on" if enabled else "off")
        self.refresh_firewall(("Always On", "On") if enabled else ("Off",))

    def settle_disconnect(self):
        if not self.report.get("signed") or self.report.get("down"):
            return
        cli("disconnect", "-n")
        for _ in range(25):
            if self.observe()["down"]:
                return
            time.sleep(0.12)
        raise RuntimeError("Waiting for Windscribe to disconnect. Check status and retry.")

    def _guard_routes(self, record):
        # In Auto mode a deliberate disconnect can disable the firewall.
        # Ask for "on" while it is still possible to observe the live bit,
        # then verify Always On has taken effect *before* disconnecting.
        self.firewall(True)
        if record["before"] != record["guard"]:
            self.prefs = protections.apply({"mode": record["guard"]},
                                           expected=self.prefs)
        self.refresh_firewall(("Always On",))
        self.settle_disconnect()
        require(self.report.get("firewall") == "Always On",
                "Windscribe did not keep the firewall on. Check protection.")

    def finish_routing(self, cancel=False):
        """Release one saved guard after a verified connection or an intentional stop."""
        record = self.data.get("routing")
        if not record:
            return
        require(not self.data.get("transition"), "Recover the interrupted settings change first.")
        if not cancel:
            require(self.report.get("ready"), "Waiting for Windscribe to confirm the connection.")
        require(self.report.get("firewall") in ("Off", "On", "Always On"),
                "Refresh firewall status before ending the temporary protection.")
        # If the batch never completed, recovery must restore the *old* mode.
        mode = record["after"] if record["ready"] else record["before"]
        guard = record["guard"]
        self.prefs = protections.read()
        expected = record["rules"] if record["ready"] else {}
        require(all(self.prefs.get(k) == v for k, v in expected.items()),
                "Routing settings changed externally. Check protection before resuming.")
        current = self.prefs.get("mode")
        # A crash can leave a release halfway through. Only tolerate the
        # intended mode once its restoration was recorded before the write.
        if current != guard:
            require(current == mode and (record.get("releasing") or not record["ready"]),
                    "The firewall mode changed elsewhere. Review it before continuing.")
        elif current != mode:
            self.save(routing={**record, "releasing": True})
            self.prefs = protections.apply({"mode": mode}, expected={**expected, "mode": guard})
        always = mode in ("Always On", "Always On+")
        self.refresh_firewall(("Always On",) if always else ("On", "Off"))
        if not cancel:
            require(self.report.get("ready"), "Connection interrupted. Check the firewall and retry.")
        # Restore ordinary internet only on an intentional stop or an edit
        # that began disconnected. Never lower the firewall for a failed VPN.
        if not always and self.report["firewall"] == "On":
            release = cancel and self.report.get("down") and (
                not record["wasOn"] or (mode == "Auto" and record["wasConnected"] and record["ready"]))
            if release or (not cancel and mode == "Manual" and not record["wasOn"]):
                self.firewall(False)
        elif not always and self.report["firewall"] == "Off":
            if (not cancel and mode == "Auto") or (mode == "Manual" and record["wasOn"]):
                self.firewall(True)
        applied = dict(self.data.get("applied", {}))
        if "mode" in applied:
            applied["mode"] = mode
        self.save(routing=None, applied=applied)

    def write_policy(self, desired, original, restoring=False, **on_success):
        require(not self.data.get("routing"), "Finish the protected reconnect or stop it first.")
        changes = {k: desired[k] for k in MANAGED if k in desired and desired[k] != self.prefs.get(k)}
        require(all(k in self.prefs for k in (*changes, *original)),
                "Windscribe has not saved all required settings yet.")
        if not changes:
            self.save(original=original, applied={k: self.prefs[k] for k in original}, **on_success)
            return

        routing = None
        if {"lan", "split"} & changes.keys():
            # An in-flight connect can still report Disconnected. Treating
            # this as an offline preferences edit would drop the guard early.
            if self.request.get("action") == "prefs":
                require(not self.data.get("pending") and
                        (self.report.get("down") or self.report.get("ready")),
                        "Wait for the connection to settle or choose Stop before changing routes.")
            split = changes.get("split")
            if split and split["mode"] != "Off" and not restoring:
                require(not protections.missing_apps(split),
                        "Check missing applications before changing split tunneling.")
            mode = self.prefs.get("mode")
            fw = self.report.get("firewall")
            require(mode and fw in ("Off", "On", "Always On")
                    and ((mode in ("Always On", "Always On+")) == (fw == "Always On")),
                    "Refresh firewall status before changing routes.")
            target_mode = changes.pop("mode", mode)
            guard = "Always On+" if mode == "Always On+" else "Always On"
            routing = dict(before=mode, after=target_mode, guard=guard, wasOn=fw != "Off",
                           wasConnected=bool(self.report.get("connected")), rules=changes, ready=False)
        old = {k: self.prefs[k] for k in changes}
        committed = False
        self.save(transition={"before": old, "after": changes}, routing=routing)
        try:
            expected = dict(self.prefs)
            if routing:
                self._guard_routes(routing)
                expected["mode"] = routing["guard"]
            self.prefs = protections.apply(changes, expected=expected, restoring=restoring)
            committed = True
            if "mode" in changes:
                always = changes["mode"] in ("Always On", "Always On+")
                self.refresh_firewall(("Always On",) if always else ("Off", "On"))
            if routing:
                routing = {**routing, "ready": True}
                self.reply["notice"] = "Rules saved. Restart affected apps to refresh existing connections."
            # Commit the matching profile with the policy. A shell restart must
            # never retry the previous target using the new profile's rules.
            self.save(original=original, applied={k: self.prefs[k] for k in original},
                      transition=None, routing=routing, **on_success)
        except (OSError, RuntimeError, ValueError) as exc:
            latest = protections.read()
            if committed and all(latest.get(k) == v for k, v in changes.items()):
                latest = protections.apply(old, expected=changes, restoring=True)
            self.prefs = latest
            if all(latest.get(k) == v for k, v in old.items()):
                self.save(transition=None)
                self.finish_routing(cancel=True)
            raise RuntimeError("Could not confirm all settings. Check protection before retrying. " + str(exc)) from exc

        if routing and (self.request.get("action") == "end" or
                        (self.request.get("action") == "prefs" and not routing["wasConnected"])):
            self.finish_routing(cancel=True)

    def backup_available(self):
        return bool(self.active().get("backup")) and not self.data.get("usingBackup")

    def record_failure(self, message):
        # Account errors, timeouts and unavailable networks cannot authorize a fallback.
        fallback = bool(LOCATION_FAILURE.search(message) and self.backup_available())
        self.save(pending=None, failure=label(message), retryAt=time.time() + 30,
                  fallbackPending=fallback, needsChoice=not fallback)

    def connect(self, backup=False, resolved=None):
        p = self.active()
        target = p.get("backup") if backup else self.data.get("target")
        target = destination(target)
        protocol = p.get("protocol", "Auto")
        port = p.get("port", 0)
        require(protocol in PROTOCOLS and type(port) is int and 0 <= port <= 65535,
                "Invalid saved protocol or port.")
        try:
            target, cities = resolved if resolved else resolve(target)
        except (RuntimeError, ValueError) as exc:
            if backup:
                self.save(usingBackup=True)
            self.record_failure(str(exc))
            raise
        args = ["connect", "-n", *target["args"]]
        if protocol != "Auto":
            args.append(protocol.lower() + (":" + str(port) if port else ""))
        self.latch.unlink(missing_ok=True)
        self.save(paused=False, pending=target, expectedCities=cities, usingBackup=backup,
                  started=time.time(), cancelPending=False, wifiResume=False, wifiChoose=False, verified=None,
                  fallbackPending=False, failure="", needsChoice=False, retryAt=0)
        try:
            cli(*args)
        except RuntimeError as exc:
            self.record_failure(str(exc))
            raise

    def activate(self, p, target):
        require(self.report.get("signed"), "Sign in to Windscribe to connect.")
        require(not self.policy_conflict(overrides_only=True), "Windscribe settings changed. Review the active profile first.")
        defaults = self.globals()
        before = {**effective(defaults, self.active()), **self.data.get("inherited", {})}
        desired = effective(defaults, p)
        reduced = reductions(before, desired)
        pid = p.get("id", "global")
        accepted = self.data.get("approvals", {})
        key = digest([pid, desired])
        if reduced and accepted.get(pid) != key and not self.confirm("Review protections", reduced, key):
            return
        if p.get("split") is not None and p["split"]["mode"] != "Off":
            require(not protections.missing_apps(p["split"]), "A selected app is missing. Review the profile.")
        # Validate before touching the current connection or reducing protections.
        backup = False
        try:
            resolved = resolve(target)
            target = resolved[0]
        except RuntimeError as exc:
            if not (p.get("backup") and desired["auto"] and self.report["online"] and
                    self.prefs.get("native") is False and LOCATION_FAILURE.search(str(exc))):
                raise
            resolved = resolve(p["backup"])
            backup = True
        if reduced:
            accepted = {**accepted, pid: key}
        overridden = {k: defaults[k] for k in MANAGED if p.get(k) is not None and k in defaults}
        inherited = {k: defaults[k] for k in MANAGED if p and k in defaults and k not in overridden}
        self.write_policy(desired, overridden, restoring=not p, active=p, target=target,
                          approvals=accepted, usingBackup=False, paused=True, inherited=inherited,
                          pending=None, wifiResume=False, cancelPending=False, verified=None)
        self.connect(backup, resolved)
        if desired["auto"] and self.prefs.get("native") is True:
            title = "Review protection change"
            self.reply["offerNative"] = dict(title=title, reason=NATIVE_NOTICE, button="Disable Auto-connect",
                                             token=digest([title, NATIVE_NOTICE, {**desired, "native": False}]))
        elif desired["auto"] and self.prefs.get("native") is None:
            self.reply["notice"] = "Manual connection. Cannot verify Windscribe Auto-connect. Retries are paused."

    def policy_conflict(self, overrides_only=False):
        expected = self.data.get("applied", {})
        if not overrides_only:
            expected = {**self.data.get("inherited", {}), **expected}
        routing = self.data.get("routing")
        if routing and routing["ready"] and not routing.get("releasing"):
            expected = {**expected, "mode": routing["guard"]}
        return any(self.prefs.get(k) != v for k, v in expected.items())

    def session_target(self):
        """Only resume the manager's verified session or an exact external static allocation."""
        d, report = self.data, self.report
        if d.get("pending") or not report.get("connected"):
            return d.get("target")
        if report["ready"] and d.get("verified") == {"where": report["where"], "ip": report["ip"]}:
            return d.get("target")  # This includes the primary of a working backup.
        if not self.active() and report["ready"] and report["ip"].endswith(" (VPN)"):
            ip = report["ip"].split(" ")[0]
            with contextlib.suppress(RuntimeError, ValueError):
                for line in cli("locations", "static").splitlines():
                    city, _, address = line.rpartition(" - ")
                    if city and address == ip:
                        return destination(dict(title=city, args=["static", ip], kind="static"))
        return None

    def pause(self):
        # Make a failed state save fail closed for retries in this session.
        with contextlib.suppress(OSError):
            self.latch.touch(mode=0o600)
        try:
            self.save(paused=True, pending=None, fallbackPending=False, needsChoice=False, failure="",
                      wifiResume=False, cancelPending=True)
        except OSError as exc:
            raise RuntimeError("Cannot save pause. Retries may resume on restart. Retry Stop.") from exc
        self.latch.unlink(missing_ok=True)

    def stop(self, end=False):
        p = self.active()
        if end and p:
            require(not self.policy_conflict(), "Settings changed outside the manager. Review before ending.")
            base = self.globals()
            reason = reductions(effective(base, p), base)
            if reason and not self.confirm("End " + p["name"] + "?", reason, base):
                return
        if not self.data.get("paused") or not self.data.get("cancelPending"):
            self.pause()
        if self.wifi:
            self.save(cancelPending=False)
            return
        if end and p:
            self.write_policy(self.globals(), {}, restoring=True, active={}, usingBackup=False,
                              target=None, inherited={}, verified=None)
        if self.report.get("down") and not self.data.get("transition"):
            self.finish_routing(cancel=True)
        if not self.report:
            raise RuntimeError("Retries paused. Windscribe has not confirmed disconnection.")
        if self.report.get("signed") and not self.report["down"]:
            cli("disconnect", "-n")
        elif end and self.prefs.get("mode") == "Auto" and self.report.get("firewall") == "On":
            self.firewall(False)

    def reconcile(self):
        d, s = self.data, self.report
        if self.wifi or d.get("transition") or not s or self.latch.exists():
            return
        if d.get("wifiResume"):
            if self.policy_conflict() or not s["signed"] or not s["online"] or self.prefs.get("native") is not False:
                return
            self.save(wifiResume=False)
            if d.get("target") and not d.get("paused") and not s["connected"]:
                self.connect()
            return
        if d.get("paused"):
            if d.get("cancelPending") and s["signed"]:
                if s["down"]:
                    self.finish_routing(cancel=True)
                    self.save(cancelPending=False)
                elif not s["conn"].startswith("Disconnecting"):
                    cli("disconnect", "-n")
            return
        pending = d.get("pending")
        if pending:
            age = time.time() - d.get("started", 0)
            if s["ready"]:
                if pending["args"][0] == "static" and s["ip"] != pending["args"][1] + " (VPN)":
                    if age > 15:
                        self.record_failure("Could not verify the requested static IP. Check the actual address.")
                    return
                if d.get("expectedCities"):
                    city, _, nickname = s["where"].partition(" - ")
                    if city not in d["expectedCities"] or (pending["kind"] == "server"
                            and nickname.casefold() != pending["args"][0].casefold()):
                        if age > 15:
                            if pending["kind"] == "server":
                                self.record_failure("Windscribe did not confirm " + pending["title"] + ". Check the server.")
                            else:
                                self.record_failure("Windscribe reported another location. Check the connection.")
                        return
                self.finish_routing()
                recent = [pending] + [r for r in d["recents"] if not same_destination(r, pending)]
                self.save(recents=recent[:8], pending=None, failure="", needsChoice=False,
                          verified={"where": s["where"], "ip": s["ip"]})
            elif (s["down"] and (s["conn"].startswith("Error:") or age > 12)) or age > 150:
                self.record_failure(s["conn"] if s["conn"].startswith("Error:") else "Connection not confirmed. Retry or choose a location.")
            return
        if (not self.auto() or not d.get("target") or self.policy_conflict()
                or self.prefs.get("native") is not False or d.get("needsChoice")
                or not (s["signed"] and s["online"] and s["down"])):
            return
        if d.get("fallbackPending") and self.backup_available():
            self.connect(backup=True)
        elif time.time() >= d.get("retryAt", 0):
            self.connect()

    def change_prefs(self, patch):
        require(isinstance(patch, dict) and len(patch) == 1, "Choose one protection to change.")
        key, value = next(iter(patch.items()))
        require(not self.policy_conflict() or (key == "auto" and value is False),
                "Review changed Windscribe settings before editing protections.")
        require(key in (*MANAGED, "auto", "native"), "Unknown setting.")
        require(key not in self.data.get("original", {}) and self.active().get(key) is None,
                "This setting comes from the active profile. Edit the profile or end it first.")
        if key in ("auto", "lan", "native"):
            require(type(value) is bool, "Invalid switch.")
        if key == "native":
            require(value is False, "Disable Windscribe Auto-connect to use profile automation.")
        if key == "split":
            value = protections.validate_split(value)
        if key == "mode":
            require(value in ("Always On", "Auto", "Manual"), "Unsupported firewall mode.")
        before = effective(self.globals(), self.active())
        after = {**before, key: value}
        reason = reductions(before, after)
        if key == "native" or (key == "auto" and value and self.prefs.get("native")):
            reason = NATIVE_NOTICE
        if reason and not self.confirm("Review protection change", reason, after):
            return
        if key == "auto":
            if value and self.prefs.get("native"):
                self.prefs = protections.apply({"native": False}, expected={"native": True})
            self.save(autoConnect=value, paused=False if value else self.data.get("paused", False),
                      needsChoice=False, fallbackPending=False)
            if not value:
                self.reply["notice"] = "Automatic retries stopped. Firewall mode is unchanged."
            elif not self.data.get("target"):
                self.reply["notice"] = "Choose a location to start automatic reconnection."
        elif key == "native":
            self.prefs = protections.apply({"native": False}, expected={"native": True})
        else:
            reconnect = key in ("lan", "split") and self.report.get("connected")
            if reconnect:
                target = self.session_target()
                require(target, "Select a destination first so the manager can reconnect safely.")
            updates = {}
            if self.active():
                updates["inherited"] = {**self.data.get("inherited", {}), key: value}
            if reconnect:
                updates.update(target=target, verified=None)
            self.write_policy({key: value}, self.data.get("original", {}), **updates)
            if reconnect:
                self.connect()

    def local_change(self, action, req):
        d = self.data
        if action == "star":
            row = destination(req.get("row"))
            stars = [r for r in d["stars"] if not same_destination(r, row)]
            if len(stars) == len(d["stars"]):
                stars.append(row)
            self.save(stars=stars)
        elif action == "saveProfile":
            p = profile(req["profile"])
            items = [r for r in d["profiles"] if r["id"] != p["id"]]
            require(all(r["name"].casefold() != p["name"].casefold() for r in items),
                    "Choose a unique profile name.")
            self.save(profiles=items + [p])
            if self.active().get("id") == p["id"]:
                self.reply["notice"] = "Profile saved. Select it again to apply the changes."
        elif action == "deleteProfile":
            require(self.active().get("id") != req["id"], "End this profile before deleting it.")
            self.save(profiles=[r for r in d["profiles"] if r["id"] != req["id"]],
                      approvals={k: v for k, v in d.get("approvals", {}).items() if k != req["id"]})
        else:
            return False
        return True

    def handle(self, req):
        action = req.get("action", "poll")
        d = self.data
        if self.local_change(action, req):
            return
        if action == "stop":
            self.stop()
            return
        if action == "restore":
            if req.get("keep"):
                require(req["keep"] == self.wifi.get("conflict"), "This Wi-Fi recovery has changed. Review it again.")
                self.save(paused=True, wifiResume=False)
                self.wifi = portal.restore(keep=req["keep"])
            else:
                self.wifi = portal.restore()
            return
        if action == "poll":
            if not req.get("halt") or d.get("paused"):
                self.reconcile()
            if req.get("hint"):
                self.reply["portalHint"] = portal.detected()
            return
        if action == "catalog":
            self.reply["locations"] = cli("locations")
            self.reply["statics"] = cli("locations", "static")
            return
        if action == "ports":
            require(req["protocol"] in PROTOCOLS[1:], "Unsupported protocol.")
            self.reply["ports"] = [int(p) for p in re.findall(r"\b\d{1,5}\b", cli("ports", req["protocol"].lower()))]
            return
        require(not self.wifi, "Restore Wi-Fi protection first.")
        if action == "recover":
            change = d.get("transition")
            if change:
                old, new = change["before"], change["after"]
                if not all(self.prefs.get(k) == v for k, v in old.items()):
                    self.prefs = protections.apply(old, expected=new, restoring=True)
                self.save(transition=None)
                self.finish_routing(cancel=True)
            else:
                require(self.policy_conflict() and not d.get("routing") and not self.reply.get("prefsError"),
                        "Refresh Windscribe settings before resolving the change.")
                self.save(original={}, applied={}, active={}, inherited={}, paused=True, pending=None,
                          wifiResume=False, usingBackup=False, target=None)
            return
        require(not d.get("transition"), "Restore the interrupted settings change first.")
        if d.get("routing"):
            require(action in ("resume", "primary", "backup"), "Finish the protected reconnect or stop it first.")
        if action == "wifi":
            require(req.get("approved") is True, "Wi-Fi sign-in requires confirmation.")
            # Reject stale approvals before touching retries or the resume target.
            portal.check_mode(self.prefs.get("mode"), self.report.get("firewall"))
            resume = not d.get("paused") and bool(self.report.get("connected") or d.get("pending") or self.auto())
            target = self.session_target() if resume else d.get("target")
            choose = bool(resume and not target)
            self.save(wifiResume=bool(resume and target), wifiChoose=choose, target=target,
                      paused=choose or bool(d.get("paused")), pending=None, fallbackPending=False, needsChoice=False)
            try:
                self.wifi = portal.begin()
            except (RuntimeError, ValueError, OSError):
                self.save(**{k: d.get(k) for k in ("wifiResume", "wifiChoose", "target", "paused",
                                                  "pending", "fallbackPending", "needsChoice")})
                raise
        elif action == "prefs":
            self.change_prefs(req["patch"])
        elif action == "firewall":
            require(self.report.get("firewall") in ("Off", "On"), "Check Firewall mode and refresh status first.")
            enabled = req["enabled"]
            require(type(enabled) is bool, "Invalid switch.")
            if enabled or self.confirm("Turn off the firewall?", "Apps can use the network outside the VPN.", self.report["firewall"]):
                self.firewall(enabled)
        elif action == "connect":
            p = {}
            if req.get("id"):
                found = next((x for x in d["profiles"] if x["id"] == req["id"]), None)
                require(found is not None, "Profile no longer available.")
                p = profile(found)
            self.activate(p, destination(p or req.get("row")))
        elif action in ("resume", "backup", "primary"):
            require(self.report.get("signed"), "Sign in before reconnecting.")
            require(not self.policy_conflict(), "Review changed Windscribe settings first.")
            self.connect(backup=action == "backup")
        elif action == "end":
            self.stop(end=True)
        elif action == "rotate":
            current = self.active().get("backup") if d.get("usingBackup") else d.get("target")
            require(self.report.get("ready") and (current or {}).get("args", [""])[0] != "static",
                    "Connect to a regular location to rotate IP.")
            address = self.report.get("ip", "").split(" ")[0]
            require(address and not any(line.rstrip().endswith(" - " + address)
                                        for line in cli("locations", "static").splitlines()),
                    "Static IPs cannot be rotated.")
            cli("ip", "rotate")
        elif action == "logout":
            require(not self.active(), "End the active profile before signing out.")
            self.save(paused=True, pending=None, fallbackPending=False, target=None)
            cli("logout", "on" if self.report.get("firewall") in ("On", "Always On") else "off")
        else:
            raise ValueError("Unknown command.")

    def run(self, request):
        self.request = request
        self.reply = {"installed": shutil.which("windscribe-cli") is not None}
        # Persist Stop even if the local CLI hangs or recovery cannot run.
        if request.get("action") == "stop":
            try:
                self.pause()
            except RuntimeError as exc:
                self.reply["error"] = str(exc)
        self.wifi = portal.inspect()
        try:
            self.prefs = protections.read()
        except (RuntimeError, ValueError, OSError) as exc:
            self.reply["prefsError"] = str(exc)
        try:
            self.observe()
        except RuntimeError as exc:
            self.reply["statusError"] = str(exc)
        try:
            if "error" not in self.reply:
                self.handle(request)
        except (ValueError, RuntimeError, OSError, TypeError, KeyError) as exc:
            self.reply["error"] = str(exc)
        if request.get("action") in ("wifi", "restore"):
            self.wifi = portal.inspect()
            try:
                self.prefs = protections.read()
                self.observe()
            except (ValueError, RuntimeError, OSError) as exc:
                self.reply["statusError"] = str(exc)
        self.reply.update(state=self.data, raw=self.report.get("raw", ""), actual=self.prefs,
                          prefs=self.globals(), auto=self.auto(), conflict=self.policy_conflict(),
                          wifi=self.wifi or {})
        return self.reply


@contextlib.contextmanager
def exclusive():
    RUNTIME.mkdir(mode=0o700, parents=True, exist_ok=True)
    with LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def main():
    try:
        req = json.loads(sys.stdin.readline())
        with exclusive():
            return Manager().run(req)
    except BlockingIOError:
        return {"locked": True}
    except (ValueError, TypeError, AttributeError, KeyError, OSError, RuntimeError) as exc:
        return {"error": "Manager unavailable. " + str(exc)[:200]}


if __name__ == "__main__":
    print(json.dumps(main(), separators=(",", ":"), allow_nan=False))
