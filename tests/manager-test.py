#!/usr/bin/env python3
"""Exercise real request boundaries with a simulated Windscribe client.

Run with python3 tests/manager-test.py. Every request uses a fresh Manager
and temporary files. No system commands, user preferences or services.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import manager
import portal

STATIC = {"title": "Toronto", "args": ["static", "203.0.113.24"]}
CITY = {"title": "Toronto", "args": ["Toronto"]}
THE_SIX = {"kind": "server", "region": "Canada East", "title": "Toronto · The 6", "args": ["The 6"]}
BACKUP = {"title": "Montréal", "args": ["Montréal"]}
MISSING = "Error: Location does not exist or is disabled"
OFF = {"mode": "Off", "apps": [], "routes": []}


class ManagerTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.dir = root / "omarchy-windscribe"
        self.dir.mkdir()
        self.state = self.dir / "manager-v2.json"
        self.legacy = self.dir / "state.json"
        self.enterContext(patch.dict(os.environ, HOME=str(root), XDG_CONFIG_HOME=str(root),
                                     XDG_STATE_HOME=str(root), XDG_RUNTIME_DIR=str(root)))
        self.enterContext(patch.multiple(manager, STATE_DIR=self.dir, RUNTIME=root,
                                         LOCK=root / "omarchy-windscribe-cli.lock"))
        self.clock = self.enterContext(patch.object(manager.time, "time", return_value=1000))
        self.enterContext(patch.object(manager.time, "sleep", side_effect=self.elapse))
        self.enterContext(patch.object(manager.shutil, "which", return_value="/fake/windscribe-cli"))
        self.enterContext(patch.object(subprocess, "run", side_effect=self.command))
        self.enterContext(patch.object(subprocess, "Popen", side_effect=AssertionError("real process")))

        self.settings = dict(mode="Auto", lan=False, native=False, split=deepcopy(OFF))
        self.writes = []
        self.enterContext(patch.object(manager.protections, "read", side_effect=lambda: deepcopy(self.settings)))
        self.enterContext(patch.object(manager.protections, "apply", side_effect=self.apply))
        self.enterContext(patch.object(manager.protections, "missing_apps", return_value=[]))
        self.portal = self.enterContext(patch.object(manager, "portal"))
        self.portal.check_mode.side_effect = portal.check_mode
        self.portal.detected.return_value = False
        self.portal.inspect.return_value = {}
        self.portal.begin.side_effect = self.sign_in
        self.portal.restore.side_effect = self.restore

        self.online = True
        self.firewall = False
        self.login = "Logged in"
        self.connection = "Disconnected"
        self.ip = ""
        self.commands = []
        self.catalog = "Canada East - Toronto - The 6\nCanada East - Montréal - Harbour\n"
        self.unresponsive = False

    def elapse(self, seconds):
        self.clock.return_value += seconds

    def sign_in(self):
        self.connection = "Disconnected"
        self.portal.inspect.return_value = {"active": True, "remaining": 300, "error": ""}
        return self.portal.inspect.return_value

    def restore(self):
        self.portal.inspect.return_value = {}
        return {}

    def apply(self, changes, expected=None, *, restoring=False):
        for k, v in (expected or {}).items():
            if self.settings.get(k) != v:
                raise RuntimeError("Preferences changed during save")
        self.writes.append(deepcopy(changes))
        self.settings.update(deepcopy(changes))
        if self.settings["mode"].startswith("Always On"):
            self.firewall = True
        return deepcopy(self.settings)

    def command(self, argv, **kwargs):
        self.assertEqual(argv[0], "windscribe-cli")
        args = argv[1:]
        if self.unresponsive:
            raise subprocess.TimeoutExpired(argv, 1)
        if args == ["status"]:
            mode = self.settings["mode"]
            fw = "Always On" if mode.startswith("Always On") else "On" if self.firewall else "Off"
            output = (f"Login: {self.login}\nConnection: {self.connection}\n"
                      f"Firewall: {fw}\nInternet: {'Available' if self.online else 'Unavailable'}\n")
            if self.ip:
                output += f"IP: {self.ip}\n"
            return subprocess.CompletedProcess(argv, 0, output, "")
        if args == ["locations"]:
            return subprocess.CompletedProcess(argv, 0, self.catalog, "")
        self.commands.append(args)
        if args[:2] == ["connect", "-n"]:
            self.connection = "Connecting to requested server"
            self.ip = ""
        elif args == ["disconnect", "-n"]:
            self.connection = "Disconnected"
            self.ip = ""
            if self.settings["mode"] == "Auto":
                self.firewall = False
        elif args in (["firewall", "on"], ["firewall", "off"]):
            self.firewall = args[1] == "on"
        elif args == ["locations", "static"]:
            return subprocess.CompletedProcess(argv, 0, "Device name: Test\nToronto - 203.0.113.24\n", "")
        elif args == ["ip", "rotate"]:
            self.ip = "198.51.100.21 (VPN)"
        else:
            self.fail(f"Unexpected Windscribe request {args!r}")
        return subprocess.CompletedProcess(argv, 0, "Request accepted", "")

    def request(self, action="poll", **options):
        with manager.exclusive():
            return manager.Manager(self.dir).run({"action": action, **options})

    def ok(self, action="poll", **options):
        result = self.request(action, **options)
        self.assertNotIn("error", result)
        self.assertNotIn("prompt", result)
        return result

    def approve(self, action, **options):
        first = self.request(action, **options)
        self.assertIn("prompt", first)
        return self.ok(action, confirm=first["prompt"]["token"], **options)

    def work(self, **changes):
        record = {**STATIC, "name": "Work", "id": "work", "color": "green",
                  "auto": True, "backup": BACKUP, **changes}
        self.ok("saveProfile", profile=record)
        return self.ok("connect", id="work")

    def arrive(self, city="Toronto", ip="203.0.113.24"):
        self.connection = f"Connected to {city}"
        self.ip = ip + " (VPN)"
        self.firewall = True
        return self.ok()

    def connects(self):
        return [args[2:] for args in self.commands if args[0] == "connect"]

    def test_migrate_once_preserving_legacy_copy_and_exact_destinations(self):
        p = {**STATIC, "name": "Work", "id": "p123", "color": "green"}
        old = dict(profiles=[p], recents=[STATIC, CITY], autoConnect=True, quickExpanded=False)
        self.legacy.write_text(json.dumps(old))
        self.online = False
        result = self.ok()["state"]
        self.assertEqual(result["version"], 2)
        self.assertTrue(result["autoConnect"])
        self.assertEqual(result["target"]["args"], STATIC["args"])
        self.assertEqual([x["args"] for x in result["recents"]], [STATIC["args"], CITY["args"]])
        migrated = result["profiles"][0]
        for key in ("id", "name", "args", "color"):
            self.assertEqual(migrated[key], p[key])
        for key in ("backup", "mode", "auto", "lan", "split"):
            self.assertIsNone(migrated.get(key))
        self.assertFalse(result["quickExpanded"])
        self.ok("star", row=STATIC)
        self.assertEqual(len(self.ok()["state"]["stars"]), 1)
        self.assertEqual(self.legacy.read_text(), json.dumps(old))
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o600)
        self.assertFalse(self.commands or self.writes)

    def test_unreadable_or_future_state_is_never_replaced(self):
        for raw in ("{", '{}', '{"version": 3, "profiles": []}', '{"version":2,"stars":[{}]}',
                    '{"version":2,"target":{"args":[]}}'):
            self.state.write_text(raw)
            with self.assertRaises(ValueError):
                self.request("star", row=CITY)
            self.assertEqual(self.state.read_text(), raw)
        self.state.unlink()
        self.legacy.write_text("{")
        with self.assertRaises(ValueError):
            self.request()
        self.assertFalse(self.state.exists())
        self.assertEqual(self.legacy.read_text(), "{")

    def test_favourite_is_local_and_distinct_from_same_city(self):
        self.ok("star", row=STATIC)
        self.ok("star", row=CITY)
        saved = self.ok("star", row=CITY)["state"]["stars"]
        self.assertEqual([p["args"] for p in saved], [STATIC["args"]])
        self.assertFalse(self.commands or self.writes)

    def test_simultaneous_request_cannot_enter_the_cli_lock(self):
        with manager.exclusive():
            with self.assertRaises(BlockingIOError):
                self.request("connect", row=CITY)
        self.assertFalse(self.state.exists())
        self.assertFalse(self.commands)

    def test_invalid_targets_and_profile_drafts_never_connect(self):
        for args in (["static", "Toronto"], ["-n"], ["static", "999.2.3.4"], ["best", "extra"]):
            self.assertIn("error", self.request("connect", row={"args": args}))
        record = {**STATIC, "name": "Work"}
        for invalid in ({"backup": STATIC}, {"port": 65536}, {"protocol": "-n"}, {"name": ""}):
            self.assertIn("error", self.request("saveProfile", profile={**record, **invalid}))
        self.ok("saveProfile", profile=record)
        self.assertIn("error", self.request("saveProfile", profile={**record, "name": "WORK"}))
        self.assertFalse(self.commands or self.writes)

    def test_inherited_external_change_suspends_automatic_reconnect(self):
        self.work()
        self.arrive()
        self.connection = "Disconnected"
        self.settings["split"] = {"mode": "Exclude", "apps": [], "routes": ["example.org"]}
        self.assertTrue(self.ok()["conflict"])
        self.assertEqual(len(self.connects()), 1)
        self.assertIn("error", self.request("resume"))
        consent = self.request("connect", id="work")
        self.assertIn("example.org", consent["prompt"]["reason"])
        self.ok("connect", id="work", confirm=consent["prompt"]["token"])
        self.assertFalse(self.arrive()["conflict"])

    def test_stop_is_durable_before_any_cli_request(self):
        self.work()
        def observe():
            self.assertTrue(json.loads(self.state.read_text())["paused"])
            raise RuntimeError("Unavailable")
        with patch.object(manager, "status", side_effect=observe):
            self.assertIn("error", self.request("stop"))
        self.assertTrue(self.ok()["state"]["paused"])

    def test_portal_approval_cannot_pause_another_session(self):
        self.work()
        self.arrive()
        self.ok("wifi", approved=True)
        current = {"id": "this", "before": "Always On", "current": "Manual"}
        self.portal.inspect.return_value["conflict"] = current
        result = self.request("restore", keep={**current, "id": "old"})
        self.assertIn("error", result)
        self.assertTrue(result["state"]["wifiResume"])
        self.assertFalse(result["state"]["paused"])
        self.portal.restore.assert_not_called()
        self.portal.restore.side_effect = lambda keep: self.restore()
        self.assertTrue(self.ok("restore", keep=current)["state"]["paused"])
        self.portal.restore.assert_called_once_with(keep=current)

    def test_legacy_dynamic_targets_do_not_break_migration_or_auto_connect(self):
        rows = [{"name": "Last", "title": "Last used", "args": [], "id": "last"},
                {"name": "Office", "title": "Toronto", "args": ["static", "Toronto"], "id": "office"}]
        self.legacy.write_text(json.dumps(dict(profiles=rows, autoConnect=True, recents=rows)))
        data = self.ok()["state"]
        self.assertEqual([p["kind"] for p in data["profiles"]], ["unresolved", "unresolved"])
        self.assertFalse(data.get("target"))
        for row in rows:
            self.assertIn("error", self.request("connect", id=row["id"]))
        self.assertFalse(self.connects())

    def test_reused_name_never_reconnects_or_changes_protections(self):
        toronto = dict(**CITY, region="Canada East", kind="city")
        self.ok("saveProfile", profile=dict(**toronto, id="test", name="Test", mode="Always On", auto=True))
        self.catalog += "Other - Toronto - New"
        self.assertIn("error", self.request("connect", id="test"))
        self.assertFalse(self.writes or self.connects())
        self.catalog = "Canada East - Toronto - The 6"
        self.ok("connect", id="test")
        self.arrive()
        self.connection = "Disconnected"
        self.catalog = "Other - Toronto - New"
        self.assertIn("error", self.request())
        self.assertTrue(self.ok()["state"]["needsChoice"])
        self.assertEqual(self.connects(), [["Toronto"]])

    def test_favourites_distinguish_same_name_in_another_region(self):
        for region in ("Canada East", "Other"):
            self.ok("star", row=dict(**CITY, region=region, kind="city"))
        self.assertEqual(len(self.ok()["state"]["stars"]), 2)

    def test_server_nickname_is_one_argument_and_only_exact_status_confirms_it(self):
        self.catalog += "Canada East - Toronto - Comfort Zone (10 Gbps)"
        self.ok("connect", row=THE_SIX)
        self.assertEqual(self.commands, [["connect", "-n", "The 6"]])
        for where in ("Toronto", "Toronto - Comfort Zone", "Montréal - The 6",
                      "Toronto - The 6 (checking the connection)"):
            state = self.arrive(where)["state"]
            self.assertEqual(state["pending"]["args"], ["The 6"])
            self.assertFalse(state["recents"])
        state = self.arrive("Toronto - The 6")["state"]
        self.assertIsNone(state["pending"])
        self.assertEqual(state["recents"][0]["kind"], "server")
        self.assertEqual(state["recents"][0]["title"], THE_SIX["title"])

    def test_wrong_datacentre_never_confirms_the_requested_server(self):
        self.work(**THE_SIX)
        self.elapse(16)
        state = self.arrive("Toronto - Another server")["state"]
        self.assertIn("The 6", state["failure"])
        self.assertTrue(state["needsChoice"])
        self.assertFalse(state["recents"])
        self.connection = "Disconnected"
        self.ok()
        self.assertEqual(self.connects(), [["The 6"]])

    def test_profile_reconnect_keeps_server_protocol_and_port(self):
        self.work(**THE_SIX, protocol="WireGuard", port=443)
        self.arrive("Toronto - The 6")
        self.connection = "Disconnected"
        self.ok()
        self.assertEqual(self.connects(), [["The 6", "wireguard:443"]] * 2)

    def test_reassigned_server_preserves_old_star_and_recent_without_redirecting(self):
        self.ok("star", row=THE_SIX)
        self.ok("connect", row=THE_SIX)
        self.arrive("Toronto - The 6")
        self.catalog = "Canada East - Montréal - The 6"
        self.assertIn("error", self.request("connect", row=THE_SIX))
        self.assertEqual(self.connects(), [["The 6"]])
        moved = {**THE_SIX, "title": "Montréal · The 6"}
        self.ok("star", row=moved)
        self.ok("connect", row=moved)
        state = self.arrive("Montréal - The 6")["state"]
        for key in ("stars", "recents"):
            self.assertEqual({row["title"] for row in state[key]}, {THE_SIX["title"], moved["title"]})
        state = self.ok("star", row=THE_SIX)["state"]
        self.assertEqual([row["title"] for row in state["stars"]], [moved["title"]])

    def test_rejects_duplicate_disabled_and_pro_servers_before_replacing_a_connection(self):
        self.arrive("Toronto - Comfort Zone")
        for suffix in (" (Pro) (10 Gbps)", " (Disabled)", "\nCanada East - Ottawa - The 6"):
            self.catalog = "Canada East - Toronto - Comfort Zone\nCanada East - Toronto - The 6" + suffix
            result = self.request("connect", row=THE_SIX)
            self.assertIn("error", result)
            self.assertIn("Connected to Toronto - Comfort Zone", result["raw"])
            if "(Pro)" in suffix:
                self.assertIn("Pro", result["error"])
        self.assertFalse(self.commands or self.writes)
        self.ok("connect", row=CITY)
        self.assertEqual(self.connects(), [["Toronto"]])

    def test_server_aliases_cannot_request_last_best_or_whole_country(self):
        for nickname in ("best", "Best", "wireguard", "Stealth", "TCP", "udp", "WStunnel", "IKEv2", "CA"):
            self.catalog = "Canada East - Toronto - " + nickname
            row = {**THE_SIX, "title": "Toronto · " + nickname, "args": [nickname]}
            self.assertIn("error", self.request("connect", row=row))
        self.assertFalse(self.commands or self.writes)

    def test_old_connection_does_not_verify_a_new_request(self):
        self.ok("connect", row=CITY)
        self.arrive("Montréal")
        self.assertTrue(self.ok()["state"]["pending"])
        self.elapse(20)
        data = self.ok()["state"]
        self.assertTrue(data["failure"])
        self.assertFalse(data["recents"])

    def test_ambiguous_backup_does_not_loop_or_connect(self):
        self.work()
        self.connection = MISSING
        self.ok()
        self.catalog += "Second - Montréal - Other"
        self.assertIn("error", self.request())
        self.assertTrue(self.ok()["state"]["needsChoice"])
        self.assertEqual(self.connects(), [STATIC["args"]])

    def test_native_offer_is_valid_for_one_specific_change(self):
        self.settings["native"] = True
        result = self.work()
        self.assertTrue(self.settings["native"])
        self.ok("prefs", patch={"native": False}, confirm=result["offerNative"]["token"])
        self.assertFalse(self.settings["native"])

    def test_external_static_session_resumes_exact_address(self):
        self.arrive()
        self.ok("wifi", approved=True)
        self.ok("restore")
        self.ok()
        self.assertEqual(self.connects(), [STATIC["args"]])

    def test_external_regular_session_never_resumes_a_stale_target(self):
        self.ok("connect", row=CITY)
        self.arrive()
        self.arrive("Another city", "198.51.100.8")
        self.ok("wifi", approved=True)
        self.ok("restore")
        data = self.ok()["state"]
        self.assertTrue(data["wifiChoose"])
        self.assertTrue(data["paused"])
        self.assertFalse(data.get("target"))
        self.assertEqual(self.connects(), [["Toronto"]])

    def test_static_waits_for_exact_verified_vpn_address(self):
        self.work(protocol="WireGuard", port=443)
        self.assertEqual(self.connects(), [[*STATIC["args"], "wireguard:443"]])
        self.connection = "Connected to Toronto (checking the connection)"
        self.ip = "203.0.113.24 (VPN)"
        self.assertFalse(self.ok()["state"]["recents"])
        self.connection = "Connected to Toronto"
        for ip in ("", "203.0.113.24 (public)", "203.0.113.99 (VPN)"):
            self.ip = ip
            self.assertFalse(self.ok()["state"]["recents"])
        self.assertEqual(self.arrive()["state"]["recents"][0]["args"], STATIC["args"])

    def test_static_mismatch_never_claims_success_or_uses_backup(self):
        self.work()
        self.elapse(20)
        result = self.arrive(ip="203.0.113.90")["state"]
        self.assertFalse(result["recents"])
        self.assertTrue(result.get("failure"))
        self.assertFalse(result.get("fallbackPending"))
        self.assertEqual(self.connects(), [STATIC["args"]])

    def test_rotate_is_rejected_for_static_connections(self):
        self.work()
        self.arrive()
        self.assertIn("error", self.request("rotate"))
        self.assertNotIn(["ip", "rotate"], self.commands)

    def test_rotate_is_available_on_regular_backup_of_static_primary(self):
        self.work()
        self.connection = MISSING
        self.ok()
        self.ok()
        self.arrive("Montréal", "198.51.100.8")
        self.ok("rotate")
        self.assertIn(["ip", "rotate"], self.commands)

    def test_rotate_is_rejected_on_static_backup_of_regular_primary(self):
        self.work(**CITY, backup=STATIC)
        self.connection = MISSING
        self.ok()
        self.ok()
        self.arrive()
        self.assertIn("error", self.request("rotate"))
        self.assertNotIn(["ip", "rotate"], self.commands)

    def test_static_ip_selected_outside_the_manager_cannot_be_rotated(self):
        self.arrive()
        self.assertIn("error", self.request("rotate"))
        self.assertNotIn(["ip", "rotate"], self.commands)

    def test_offline_retry_waits_and_cancelled_attempt_ignores_late_result(self):
        self.work()
        self.arrive()
        self.connection = "Disconnected"
        self.online = False
        self.ok()
        self.assertEqual(len(self.connects()), 1)
        self.online = True
        self.ok()
        self.assertEqual(self.connects(), [STATIC["args"]] * 2)
        self.ok("stop")
        self.assertEqual(self.commands[-1], ["disconnect", "-n"])
        self.assertTrue(self.arrive()["state"]["paused"])
        self.connection = "Disconnected"
        self.elapse(200)
        self.assertTrue(self.ok()["state"]["paused"])
        self.assertEqual(len(self.connects()), 2)

    def test_stale_report_does_not_attempt_recovery_and_stop_still_persists(self):
        self.work()
        self.arrive()
        self.connection = "Disconnected"
        self.unresponsive = True
        self.assertIn("statusError", self.request())
        self.assertTrue(self.request("stop")["state"]["paused"])
        self.unresponsive = False
        self.assertTrue(self.ok()["state"]["paused"])
        self.assertEqual(len(self.connects()), 1)

    def test_backup_only_for_a_clear_failure_and_primary_on_next_reconnect(self):
        self.work()
        self.connection = MISSING
        self.ok()
        self.online = False
        self.ok()
        self.assertEqual(len(self.connects()), 1)
        self.online = True
        self.ok()
        self.assertEqual(self.connects()[-1], BACKUP["args"])
        self.arrive("Montréal", "198.51.100.8")
        self.elapse(3600)
        state = self.ok()["state"]
        self.assertTrue(state["usingBackup"])
        self.assertEqual(state["target"]["args"], STATIC["args"])
        self.assertEqual(len(self.connects()), 2)
        self.connection = "Disconnected"
        self.ok()
        self.assertEqual(self.connects(), [STATIC["args"], BACKUP["args"], STATIC["args"]])

    def test_blocked_or_ambiguous_failure_does_not_authorize_backup(self):
        self.work()
        self.connection = "Error: No API connectivity"
        self.ok()
        self.elapse(400)
        self.ok()
        self.assertEqual(self.connects(), [STATIC["args"]])

    def test_connection_timeout_requires_a_choice(self):
        self.work()
        self.elapse(180)
        self.assertTrue(self.ok()["state"]["needsChoice"])
        self.connection = "Disconnected"
        self.elapse(180)
        self.ok()
        self.assertEqual(self.connects(), [STATIC["args"]])

    def test_failed_backup_keeps_primary_for_next_manual_attempt(self):
        self.work()
        self.connection = MISSING
        self.ok()
        self.ok()
        self.assertEqual(self.connects()[-1], BACKUP["args"])
        self.connection = MISSING
        self.ok()
        self.elapse(180)
        self.assertTrue(self.ok()["state"]["needsChoice"])
        self.assertEqual(len(self.connects()), 2)
        self.ok("primary")
        self.assertEqual(self.connects()[-1], STATIC["args"])

    def test_try_primary_from_a_healthy_backup(self):
        self.work()
        self.connection = MISSING
        self.ok()
        self.ok()
        self.arrive("Montréal", "198.51.100.8")
        result = self.ok("primary")
        self.assertFalse(result["state"]["usingBackup"])
        self.assertEqual(self.connects(), [STATIC["args"], BACKUP["args"], STATIC["args"]])

    def test_missing_backup_does_not_delegate_to_last_or_best(self):
        self.work(backup=None)
        self.connection = MISSING
        self.ok()
        self.elapse(400)
        self.ok()
        self.assertEqual(self.connects(), [STATIC["args"]])

    def test_explicit_stop_while_backup_is_pending_cancels_both_attempts(self):
        self.work()
        self.connection = MISSING
        self.ok()
        self.ok("stop")
        self.elapse(200)
        self.ok()
        self.assertEqual(self.connects(), [STATIC["args"]])
        self.ok("resume")
        self.assertEqual(self.connects(), [STATIC["args"]] * 2)

    def test_failed_pause_save_prevents_retries_for_this_session(self):
        self.work()
        self.arrive()
        self.connection = "Disconnected"
        original = self.state.read_bytes()
        with patch.object(manager, "atomic_save", side_effect=OSError("disk full")):
            self.assertIn("error", self.request("stop"))
        self.assertEqual(self.state.read_bytes(), original)
        self.ok()
        self.assertEqual(self.connects(), [STATIC["args"]])
        self.assertTrue(self.ok("stop")["state"]["paused"])
        self.ok("resume")
        self.assertEqual(self.connects(), [STATIC["args"]] * 2)

    def test_profile_consent_once_for_each_effective_reduction(self):
        # A previous visit that reduced nothing is not consent to lower
        # protection when switching from a stricter profile later.
        self.ok("saveProfile", profile={**CITY, "id": "home", "name": "Home", "auto": True})
        self.ok("connect", id="home")
        self.arrive(ip="198.51.100.1")
        self.work(mode="Always On")
        self.arrive()
        before = deepcopy((self.commands, self.settings))
        prompt = self.request("connect", id="home")
        self.assertIn("prompt", prompt)
        self.assertEqual((self.commands, self.settings), before)
        self.assertEqual(prompt["state"]["active"]["id"], "work")
        self.ok("connect", id="home", confirm=prompt["prompt"]["token"])
        self.assertEqual(self.settings["mode"], "Auto")
        self.arrive(ip="198.51.100.1")
        self.ok("connect", id="work")
        self.arrive()
        self.ok("connect", id="home")  # No repeated consent.
        self.arrive(ip="198.51.100.1")
        self.ok("connect", id="work")
        self.arrive()
        self.settings["split"] = {"mode": "Exclude", "apps": [], "routes": ["example.org"]}
        changed = self.request("connect", id="home", confirm=prompt["prompt"]["token"])
        self.assertIn("prompt", changed)
        self.assertNotEqual(changed["prompt"]["token"], prompt["prompt"]["token"])
        self.assertEqual(self.settings["mode"], "Always On")

    def test_editing_profile_does_not_silently_change_active_target(self):
        self.work(mode="Always On")
        self.arrive()
        self.ok("saveProfile", profile={**CITY, "name": "Work", "id": "work", "mode": "Auto"})
        self.assertEqual(self.settings["mode"], "Always On")
        self.connection = "Disconnected"
        self.ok()
        self.assertEqual(self.connects(), [STATIC["args"]] * 2)
        self.assertIn("error", self.request("deleteProfile", id="work"))

    def test_pause_preserves_profile_and_end_restores_globals(self):
        self.work(mode="Always On")
        self.arrive()
        result = self.ok("stop")
        self.assertEqual(result["state"]["active"]["id"], "work")
        self.assertEqual(result["actual"]["mode"], "Always On")
        self.assertEqual(result["prefs"]["mode"], "Auto")
        self.assertTrue(result["state"]["paused"])
        self.ok()
        restored = self.approve("end")
        self.assertEqual(restored["actual"]["mode"], "Auto")
        self.assertFalse(restored["state"]["active"])
        self.assertTrue(restored["state"]["paused"])
        self.assertFalse(self.firewall)
        self.ok()
        self.assertEqual(len(self.connects()), 1)

    def test_global_setting_can_change_while_another_setting_is_overridden(self):
        self.work(mode="Always On")
        self.arrive()
        self.assertIn("error", self.request("prefs", patch={"mode": "Auto"}))
        self.approve("prefs", patch={"lan": True})
        state = self.arrive()["state"]
        self.assertTrue(self.settings["lan"])
        self.assertEqual(state["applied"]["mode"], "Always On")
        self.assertEqual(state["original"]["mode"], "Auto")
        self.assertFalse(state.get("routing"))

    def test_external_edit_stops_automatic_and_manual_profile_recovery(self):
        self.work(mode="Always On")
        self.arrive()
        self.settings["mode"] = "Manual"
        self.connection = "Disconnected"
        original = deepcopy(self.writes)
        self.assertTrue(self.ok()["conflict"])
        self.assertIn("error", self.request("resume"))
        self.assertIn("error", self.request("end"))
        self.assertEqual(self.writes, original)
        self.assertEqual(self.connects(), [STATIC["args"]])

    def test_never_retry_using_unknown_native_state_or_signed_out_account(self):
        self.work()
        self.arrive()
        self.connection = "Disconnected"
        self.settings.pop("native")
        self.ok()
        self.settings["native"] = False
        self.login = "Logged out"
        self.ok()
        self.assertEqual(self.connects(), [STATIC["args"]])

    def test_native_autoconnect_can_only_be_changed_with_consent(self):
        self.settings["native"] = True
        self.work()
        self.arrive()
        self.connection = "Disconnected"
        self.ok()
        self.assertEqual(self.connects(), [STATIC["args"]])
        prompt = self.request("prefs", patch={"native": False})
        self.assertTrue(self.settings["native"])
        self.assertFalse(self.writes)
        self.ok("prefs", patch={"native": False}, confirm=prompt["prompt"]["token"])
        self.assertEqual(self.writes, [{"native": False}])
        self.ok()
        self.assertEqual(self.connects(), [STATIC["args"]] * 2)

    def test_offline_user_can_turn_off_reconnect_and_firewall_separately(self):
        self.online = False
        self.settings["mode"] = "Always On"
        self.firewall = True
        self.ok("prefs", patch={"auto": True})
        self.approve("prefs", patch={"auto": False})
        self.assertTrue(self.firewall)
        self.approve("prefs", patch={"mode": "Auto"})
        self.assertTrue(self.firewall)
        self.approve("firewall", enabled=False)
        self.assertFalse(self.firewall)
        self.assertFalse(self.connects())

    def test_rules_are_previewed_and_profile_changes_keep_separate_lists(self):
        exclude = {"mode": "Exclude", "apps": [], "routes": ["example.org", "192.0.2.0/24"]}
        include = {"mode": "Include", "apps": [], "routes": ["example.net"]}
        for name, split in (("work", include), ("home", exclude)):
            self.ok("saveProfile", profile={**STATIC, "name": name, "id": name, "split": split})
            prompt = self.request("connect", id=name)["prompt"]
            for route in split["routes"]:
                self.assertIn(route, prompt["reason"])
            self.ok("connect", id=name, confirm=prompt["token"])
            self.assertEqual(self.settings["split"], split)
            result = self.arrive()
            self.assertEqual(result["prefs"]["split"], OFF)
            self.assertFalse(result["state"].get("routing"))
        self.ok("connect", id="work")
        self.arrive()
        self.assertEqual(self.settings["split"], include)
        self.ok("end")
        self.assertEqual(self.settings["split"], OFF)

    def test_portal_hint_alone_never_lowers_protection(self):
        self.portal.detected.return_value = True
        self.assertTrue(self.ok(hint=True)["portalHint"])
        self.assertIn("error", self.request("wifi"))
        self.portal.begin.assert_not_called()
        self.assertFalse(self.commands or self.writes)

    def test_approved_wifi_cannot_pause_or_override_an_always_on_profile(self):
        self.work(mode="Always On")
        self.arrive()
        before = self.state.read_bytes(), deepcopy(self.commands), deepcopy(self.writes)
        result = self.request("wifi", approved=True)
        self.assertEqual(result["prefs"]["mode"], "Auto")
        self.assertEqual(result["actual"]["mode"], "Always On")
        self.assertIn("unavailable with Always On", result["error"])
        self.assertEqual((self.state.read_bytes(), self.commands, self.writes), before)
        self.portal.begin.assert_not_called()

    def test_wifi_requires_confirmed_mode_and_live_state_even_after_approval(self):
        for mode, firewall in (("Always On+", "On"), ("Manual", "Always On"),
                               (None, "Off"), ("Auto", None)):
            with self.subTest(mode=mode, firewall=firewall):
                self.settings["mode"] = mode
                with patch.object(manager, "status", return_value={"firewall": firewall}):
                    self.assertIn("error", self.request("wifi", approved=True))
        self.assertFalse(self.commands or self.writes)
        self.portal.begin.assert_not_called()

    def test_failed_signin_setup_preserves_pending_request(self):
        self.work()
        self.portal.begin.side_effect = RuntimeError("Recovery worker unavailable")
        failed = self.request("wifi", approved=True)
        self.assertIn("error", failed)
        self.assertFalse(failed["state"].get("wifiResume"))
        self.assertEqual(failed["state"]["pending"]["args"], STATIC["args"])
        self.ok()
        self.assertEqual(self.connects(), [STATIC["args"]])

    def test_hotel_wifi_restoration_resumes_exact_profile_once_when_online(self):
        self.work()
        self.arrive()
        self.online = False
        self.assertTrue(self.ok("wifi", approved=True)["wifi"]["active"])
        self.assertIn("error", self.request("connect", row=CITY))
        self.assertIn("error", self.request("prefs", patch={"lan": True}))
        self.elapse(120)
        self.ok()
        self.portal.inspect.return_value = {"active": True, "restoring": True, "error": "Unconfirmed"}
        self.online = True
        self.ok()
        self.assertEqual(self.connects(), [STATIC["args"]])
        self.portal.inspect.return_value = {}  # The independent worker has finished.
        self.ok()
        self.ok()
        self.assertEqual(self.connects(), [STATIC["args"]] * 2)

    def test_stop_during_portal_prevents_resume(self):
        self.work()
        self.arrive()
        self.ok("wifi", approved=True)
        self.ok("stop")
        self.ok("restore")
        self.assertTrue(self.ok()["state"]["paused"])
        self.assertEqual(self.connects(), [STATIC["args"]])

    def test_prior_pause_survives_wifi_signin(self):
        self.work()
        self.arrive()
        self.ok("stop")
        self.ok("wifi", approved=True)
        self.ok("restore")
        self.assertTrue(self.ok()["state"]["paused"])
        self.assertEqual(self.connects(), [STATIC["args"]])


if __name__ == "__main__":
    unittest.main()
