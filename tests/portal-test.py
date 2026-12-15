#!/usr/bin/env python3
"""Recovery scenarios without systemd, NetworkManager or a real VPN."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import portal


class PortalTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_STATE_HOME=directory,
                                     XDG_RUNTIME_DIR=directory, NOTIFY_SOCKET="@fake"))
        self.run = self.enterContext(patch.object(portal.subprocess, "run", side_effect=self.command))
        self.browser = self.enterContext(patch.object(portal.subprocess, "Popen"))
        self.browser.return_value.wait.return_value = 0
        self.socket = self.enterContext(patch.object(portal.socket, "socket"))
        self.prefs = {"mode": "Always On", "native": False, "lan": True}
        self.protections = self.enterContext(patch.object(portal, "protections"))
        self.protections.read.side_effect = self.prefs.copy
        self.protections.apply.side_effect = self.apply
        self.clock = self.enterContext(patch.object(portal, "_now", return_value=12))
        self.boot = self.enterContext(patch.object(portal, "_boot", return_value="boot-1"))
        self.enterContext(patch.object(portal.time, "sleep", side_effect=self.sleep))
        self.connection = "Connecting to Toronto"
        self.on = True
        self.authentication = "Logged in"
        self.activation = "7"
        self.connectivity = "portal"
        self.ipv6 = "unknown"
        self.checks = "b true\nb true\n"
        self.failures = set()
        self.actions = []
        self.restoring = False

    def sleep(self, seconds):
        self.clock.return_value += seconds

    def apply(self, changes, expected):
        for key, val in expected.items():
            self.assertEqual(self.prefs[key], val)
        self.actions.append(changes["mode"])
        self.prefs.update(changes)
        return self.prefs.copy()

    def command(self, argv, **options):
        def response(stdout=""):
            return subprocess.CompletedProcess(argv, 0, stdout=stdout)

        cmd, *args = argv
        self.assertIs(options["stdin"], subprocess.DEVNULL)
        self.assertGreater(options["timeout"], 0)
        if cmd in self.failures or tuple(args) in self.failures:
            raise subprocess.TimeoutExpired(argv, timeout=1)

        if cmd == "systemd-run":
            self.assertIn("--property=Type=notify", args)
            self.assertEqual(portal._load()["id"], args[-1])
            self.actions.append("ready")
            return response()
        if cmd == "busctl":
            self.assertEqual(args, ["--system", "get-property", "org.freedesktop.NetworkManager",
                                    "/org/freedesktop/NetworkManager", "org.freedesktop.NetworkManager",
                                    "ConnectivityCheckAvailable", "ConnectivityCheckEnabled"])
            return response(self.checks)
        if cmd == "nmcli":
            if args[-2:] == ["device", "status"]:
                result = "ethernet:connected:office:/active/3:full:full\n"
                if self.activation:
                    result += (f"wifi:connected:hotel-profile:/active/{self.activation}:"
                               f"{self.connectivity}:{self.ipv6}\n")
                return response(result)
            self.assertEqual(args, ["networking", "connectivity", "check"])
            return response("full\n")  # Ethernet works even before Wi-Fi does.
        self.assertEqual(cmd, "windscribe-cli")
        if args == ["status"]:
            fw = "Always On" if self.prefs["mode"] in ("Always On", "Always On+") else "On" if self.on else "Off"
            conn = f"Connection: {self.connection}\n" if self.connection else ""
            return response(f"Login: {self.authentication}\n{conn}Firewall: {fw}\nInternet: Unavailable\n")
        self.actions.append(" ".join(args))
        if args == ["disconnect", "-n"]:
            self.connection = "Disconnected"
        elif args == ["firewall", "off"]:
            self.assertNotIn(self.prefs["mode"], ("Always On", "Always On+"))
            self.on = False
        elif args == ["firewall", "on"]:
            self.on = True
        else:
            self.fail(f"Unexpected CLI request {args}")
        return response()

    def test_worker_restores_after_same_wifi_gains_internet(self):
        self.assertFalse(portal.inspect())
        self.assertTrue(portal.detected())
        state = portal.begin()
        self.assertTrue(state["active"])
        self.assertFalse(self.on)
        self.assertEqual(self.actions, ["ready", "disconnect -n", "Auto", "firewall off"])
        self.assertEqual(self.browser.call_args.args[0], ["omarchy-launch-webapp", portal._LOGIN_PAGE])
        rec = portal._load()
        self.assertFalse(portal._due(rec))  # NetworkManager's global result is already full.
        self.connectivity = "full"
        portal._watch(rec["id"])
        self.assertEqual(self.actions[-2:], ["firewall on", "Always On"])
        self.assertTrue(self.on)
        self.assertFalse(portal.inspect())
        self.assertEqual(self.prefs, {"mode": "Always On", "native": False, "lan": True})
        self.socket.return_value.__enter__.return_value.sendto.assert_called_once_with(b"READY=1", "\0fake")

    def test_expiry_survives_window_reopen_and_suspend(self):
        self.assertEqual(portal.begin()["remaining"], 300)
        self.sleep(290)
        self.assertEqual(portal.begin()["remaining"], 10)
        self.assertEqual(self.browser.call_count, 1)
        self.assertEqual(self.actions.count("ready"), 1)
        self.sleep(15)
        self.assertEqual(portal.inspect(), {})
        self.assertTrue(self.on)
        self.assertEqual(portal.restore(), {})
        self.assertEqual(self.actions.count("firewall on"), 1)

    def test_reboot_restores_immediately(self):
        portal.begin()
        self.boot.return_value = "boot-2"
        self.clock.return_value = 1
        self.assertEqual(portal.inspect(), {})
        self.assertTrue(self.on)

    def test_leaving_wifi_restores_even_if_internet_unavailable(self):
        portal.begin()
        self.activation = "8"  # New association to the same profile.
        portal._watch(portal._load()["id"])
        self.assertTrue(self.on)
        self.assertFalse(portal.inspect())

    def test_unknown_connectivity_manual_signin_and_restore(self):
        self.connectivity = "unknown"
        self.failures.add(("networking", "connectivity", "check"))
        self.assertFalse(portal.detected())
        portal.begin()
        self.assertFalse(portal._due(portal._load()))
        self.assertEqual(portal.restore(), {})
        self.assertTrue(self.on)

    def test_synthetic_full_when_probes_disabled_keeps_manual_signin_open(self):
        self.connectivity = "full"
        portal.begin()
        rec = portal._load()
        for checks in ("b true\nb false\n", "b false\nb true\n", "b true\n"):
            self.checks = checks
            self.assertFalse(portal._due(rec))
        self.failures.add("busctl")
        self.assertFalse(portal._due(rec))
        self.assertFalse(self.on)
        self.assertFalse(any(c.args[0][1:3] == ["networking", "connectivity"] for c in self.run.call_args_list))
        self.assertFalse(portal.restore())
        self.assertTrue(self.on)

    def test_disabled_checks_still_restore_on_network_change_or_timeout(self):
        self.checks = "b true\nb false\n"
        portal.begin()
        rec = portal._load()
        self.activation = "8"
        self.assertTrue(portal._due(rec))
        self.activation = "7"
        self.sleep(299)
        portal._watch(rec["id"])
        self.assertEqual(self.clock.return_value, rec["until"])
        self.assertTrue(self.on)

    def test_ipv6_full_does_not_cancel_ipv4_portal(self):
        self.ipv6 = "full"
        portal.begin()
        self.assertFalse(portal._due(portal._load()))
        self.connectivity = "full"
        self.assertTrue(portal._due(portal._load()))

    def test_stale_worker_cannot_restore_new_session(self):
        portal.begin()
        token = portal._load()["id"]
        portal.restore()
        portal.begin()
        self.connectivity = "full"
        portal._watch(token)
        self.assertFalse(self.on)
        self.assertTrue(portal.inspect()["active"])

    def test_signed_out_firewall_is_still_local(self):
        self.authentication = "Logged out"
        self.connection = ""
        self.prefs["mode"] = "Manual"
        portal.begin()
        self.assertFalse(self.on)
        portal.restore()
        self.assertEqual(self.actions, ["ready", "firewall off", "firewall on"])
        self.assertTrue(self.on)

    def test_always_on_plus_is_restored_exactly(self):
        self.prefs["mode"] = "Always On+"
        portal.begin()
        self.assertEqual(self.prefs["mode"], "Auto")
        self.assertFalse(self.on)
        portal.restore()
        self.assertEqual(self.prefs["mode"], "Always On+")
        self.assertTrue(self.on)

    def test_worker_alone_restores_on_deadline(self):
        self.connectivity = "unknown"
        self.failures.add(("networking", "connectivity", "check"))
        portal.begin()
        rec = portal._load()
        self.sleep(297)
        portal._watch(rec["id"])
        self.assertEqual(self.clock.return_value, rec["until"])
        self.assertTrue(self.on)
        self.assertFalse(portal.inspect())

    def test_cannot_save_recovery_data_never_lowers_firewall(self):
        with patch.object(portal, "_store", side_effect=OSError("full")):
            with self.assertRaisesRegex(RuntimeError, "left intact"):
                portal.begin()
        self.assertFalse(self.actions)
        self.assertTrue(self.on)

    def test_full_disk_at_expiry_does_not_block_firewall_restore(self):
        portal.begin()
        self.sleep(301)
        with patch.object(portal, "_store", side_effect=OSError("full")):
            self.assertTrue(portal.inspect()["restoring"])
        self.assertTrue(self.on)
        self.assertFalse(portal.inspect())

    def test_automatic_mode_with_no_firewall_change(self):
        self.prefs["mode"] = "Auto"
        self.connection = "Error: No internet connectivity"
        self.on = False
        portal.begin()
        portal.restore()
        self.assertEqual(self.actions, ["ready"])
        self.assertFalse(self.on)

    def test_native_autoconnect_conflict_or_missing_settings(self):
        for native in (True, None):
            self.prefs["native"] = native
            with self.assertRaisesRegex(RuntimeError, "Auto-connect"):
                portal.begin()
            self.assertFalse(portal.inspect())
        self.assertFalse(self.actions)

    def test_no_associated_wifi_no_changes(self):
        self.activation = ""
        with self.assertRaisesRegex(RuntimeError, "Connect to one"):
            portal.begin()
        self.assertFalse(self.actions)

    def test_worker_failure_aborts_before_any_mutation(self):
        self.failures.add("systemd-run")
        with self.assertRaisesRegex(RuntimeError, "left intact"):
            portal.begin()
        self.assertFalse(self.actions)
        self.assertFalse(portal.inspect())
        self.assertTrue(self.on)
        self.assertFalse(self.browser.called)

    def test_partial_change_restores_always_on(self):
        self.failures.add(("firewall", "off"))
        with self.assertRaises(RuntimeError):
            portal.begin()
        self.assertEqual(self.prefs["mode"], "Always On")
        self.assertTrue(self.on)
        self.assertFalse(self.browser.called)
        self.assertFalse(portal.inspect())

    def test_failed_launch_restores_immediately(self):
        self.browser.return_value.wait.return_value = 1
        with self.assertRaisesRegex(RuntimeError, "Could not open"):
            portal.begin()
        self.assertEqual(self.prefs["mode"], "Always On")
        self.assertTrue(self.on)
        self.assertFalse(portal.inspect())

    def test_engine_unavailable_at_expiry_retries_without_clearing_journal(self):
        portal.begin()
        self.sleep(305)
        self.failures.add("windscribe-cli")
        result = portal.inspect()
        self.assertTrue(result["active"] and result["restoring"] and result["error"])
        self.assertEqual(self.prefs["mode"], "Always On")  # Reapply the policy even offline.
        self.assertTrue(portal._load())
        self.failures.clear()
        self.assertFalse(portal.inspect())
        self.assertTrue(self.on)

    def test_stronger_firewall_is_kept_instead_of_waiting_for_off(self):
        self.prefs["mode"] = "Manual"
        self.connection = "Disconnected"
        self.on = False
        portal.begin()
        self.on = True
        self.assertFalse(portal.restore())
        self.assertFalse(portal.inspect())
        self.assertTrue(self.on)
        self.assertEqual(self.actions, ["ready"])

    def test_firewall_enabled_during_disconnect_is_never_disabled(self):
        self.prefs["mode"] = "Manual"
        self.on = False

        def enable_during_disconnect(argv, **kwargs):
            result = self.command(argv, **kwargs)
            if argv == ["windscribe-cli", "disconnect", "-n"]:
                self.on = True
            return result

        self.run.side_effect = enable_during_disconnect
        with self.assertRaisesRegex(RuntimeError, "settings changed"):
            portal.begin()
        self.assertFalse(portal.inspect())
        self.assertTrue(self.on)
        self.assertFalse(self.browser.called)
        self.assertEqual(self.actions, ["ready", "disconnect -n"])

    def test_external_always_on_is_preserved_and_confirmed(self):
        self.prefs["mode"] = "Auto"
        self.connection = "Disconnected"
        self.on = False
        portal.begin()
        self.prefs["mode"] = "Always On+"
        self.assertFalse(portal.restore())
        self.assertEqual(self.prefs["mode"], "Always On+")
        self.assertTrue(self.on)
        self.assertEqual(self.actions, ["ready", "firewall on"])

    def test_changed_preferences_require_review_after_worker_exits(self):
        portal.begin()
        rec = portal._load()
        self.prefs["mode"] = "Manual"
        self.sleep(305)
        portal._watch(rec["id"])
        state = portal.inspect()
        approval = {"id": rec["id"], "before": "Always On", "current": "Manual"}
        self.assertTrue(state["active"] and state["error"])
        self.assertEqual(state["conflict"], approval)
        self.assertEqual(portal.inspect(), state)
        self.assertEqual(self.prefs["mode"], "Manual")
        self.assertTrue(self.on)
        self.assertEqual(self.actions.count("firewall on"), 1)
        self.assertFalse(portal.restore(keep=approval))
        self.assertFalse(portal.inspect())
        self.assertEqual(self.prefs["mode"], "Manual")
        self.assertTrue(self.on)

    def test_review_rechecks_live_protection_and_cannot_apply_to_another_session(self):
        portal.begin()
        self.prefs["mode"] = "Manual"
        approval = portal.restore()["conflict"]
        self.failures.add("windscribe-cli")
        with self.assertRaisesRegex(RuntimeError, "Protection not confirmed"):
            portal.restore(keep=approval)
        self.assertTrue(portal.inspect()["active"])
        self.failures.clear()
        self.assertEqual(portal.inspect()["conflict"], approval)
        self.assertFalse(portal.restore(keep=approval))
        portal.begin()
        with self.assertRaisesRegex(RuntimeError, "recovery changed"):
            portal.restore(keep=approval)
        self.assertFalse(self.on)
        self.assertFalse(portal.inspect()["restoring"])

    def test_second_external_mode_edit_needs_fresh_review(self):
        portal.begin()
        self.prefs["mode"] = "Manual"
        approval = portal.restore()["conflict"]
        self.prefs["mode"] = "Auto"
        updated = portal.restore(keep=approval)
        self.assertEqual(updated["conflict"]["current"], "Auto")
        self.assertEqual(self.prefs["mode"], "Auto")
        self.assertTrue(self.on)
        self.assertFalse(portal.restore(keep=updated["conflict"]))

    def test_private_journal_and_recovery_after_interrupted_setup(self):
        portal.begin()
        journal = portal._directory() / "portal.json"
        self.assertEqual(journal.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("hotel-profile", journal.read_text())
        self.assertNotIn("Toronto", journal.read_text())
        portal._store({**portal._load(), "phase": "starting"})
        self.assertFalse(portal.inspect())
        self.assertTrue(self.on)

    def test_old_callback_rechecks_ownership_after_lock(self):
        portal.begin()
        token = portal._load()["id"]
        self.connectivity = "full"
        with patch.object(portal.fcntl, "flock", side_effect=lambda *_: portal.restore()):
            portal._watch(token)
        self.assertEqual(self.actions.count("firewall on"), 1)


if __name__ == "__main__":
    unittest.main()
