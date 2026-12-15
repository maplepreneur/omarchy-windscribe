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
        self.enterContext(patch.dict(os.environ, XDG_STATE_HOME=directory, XDG_CONFIG_HOME=directory,
                                     XDG_RUNTIME_DIR=directory, NOTIFY_SOCKET="@fake"))
        self.run = self.enterContext(patch.object(portal.subprocess, "run", side_effect=self.command))
        self.browser = self.enterContext(patch.object(portal.subprocess, "Popen"))
        self.browser.return_value.wait.return_value = 0
        self.socket = self.enterContext(patch.object(portal.socket, "socket"))
        self.prefs = {"mode": "Auto", "native": False, "lan": True}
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

    def legacy_sign_in(self, mode="Always On"):
        """Simulate an upgrade while 2.1.1 has already lowered the saved mode."""
        self.assertEqual(self.prefs["mode"], "Auto")
        self.on = False
        self.connection = "Disconnected"
        rec = {"id": "a" * 32, "phase": "open", "boot": portal._boot(),
               "network": next(iter(portal._wifi())), "until": portal._now() + 300,
               "mode": mode, "on": True}
        portal._store(rec)
        portal._start_worker(rec["id"])

    def run_original_worker(self):
        # The real watcher reads "starting", signals readiness, then waits for
        # begin() to release the CLI lock with the journal in "open".
        rec = portal._load()
        load = portal._load
        first = [{"phase": "starting", "id": rec["id"]}]
        with patch.object(portal, "_load", side_effect=lambda: first.pop() if first else load()):
            portal._watch(rec["id"])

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

        if cmd == "systemctl":
            self.assertEqual(args[0], "--user")
            if args[1:] in (["daemon-reload"], ["is-active", "--quiet", "graphical-session.target"]):
                return response()
            prepare, watch = portal._units(portal._load()["id"])
            if args[1:] == ["is-active", "--quiet", watch.name]:
                return response()
            if args[1] == "show":
                self.assertIn(args[2], ("default.target", "graphical-session.target"))
                self.assertEqual(args[3:], ["--property=Wants", "--value"])
                wants = prepare.parent / (args[2] + ".wants")
                return response(" ".join(p.name for p in wants.iterdir() if p.is_file()))
            self.assertEqual(args[1:], ["start", watch.name])
            self.assertIn("Type=notify", watch.read_text())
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
        self.assertEqual(self.actions, ["ready", "disconnect -n", "firewall off"])
        self.assertEqual(self.browser.call_args.args[0], ["omarchy-launch-webapp", portal._LOGIN_PAGE])
        rec = portal._load()
        self.assertFalse(portal._due(rec))  # NetworkManager's global result is already full.
        self.connectivity = "full"
        self.run_original_worker()
        self.assertEqual(self.actions[-1], "firewall on")
        self.protections.apply.assert_not_called()
        self.assertTrue(self.on)
        self.assertFalse(portal.inspect())
        self.assertEqual(self.prefs, {"mode": "Auto", "native": False, "lan": True})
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

    def test_manager_also_recovers_after_reboot(self):
        portal.begin()
        self.boot.return_value = "boot-2"
        self.clock.return_value = 1
        self.assertEqual(portal.inspect(), {})
        self.assertTrue(self.on)

    def test_logout_restores_before_the_deadline_and_cleans_units(self):
        self.legacy_sign_in("Always On+")
        token = portal._load()["id"]
        prepare, watch = portal._units(token)
        self.assertIn("Before=windscribe.service", prepare.read_text())
        self.assertIn("--prepare " + token, prepare.read_text())
        self.assertIn(f"After={prepare.name} windscribe.service", watch.read_text())
        self.assertIn("PartOf=graphical-session.target windscribe.service", watch.read_text())
        self.assertIn("ExecStopPost=", watch.read_text())
        self.assertIn("--stop " + token, watch.read_text())
        for unit in (prepare, watch):
            for target in ("default.target", "graphical-session.target"):
                self.assertEqual((unit.parent / (target + ".wants") / unit.name).resolve(), unit)
        portal._session(token, stopping=True)
        self.assertEqual(self.actions[-2:], ["Always On+", "firewall on"])
        self.assertTrue(self.on)
        self.assertFalse(portal._load())
        self.assertFalse(list(watch.parent.rglob("*.service")))

    def test_reboot_prepares_saved_policy_before_cli_then_confirms_without_manager(self):
        self.legacy_sign_in()
        token = portal._load()["id"]
        self.boot.return_value = "new-boot"
        self.run.reset_mock()
        portal._session(token, stopping=False)
        self.run.assert_not_called()
        self.assertEqual(self.prefs["mode"], "Always On")
        self.assertEqual(portal._load()["phase"], "restoring")
        self.assertTrue(all(unit.exists() for unit in portal._units(token)))
        portal._watch(token)
        self.assertTrue(self.on)
        self.assertFalse(portal._load())

    def test_same_boot_new_user_session_never_continues_the_exception(self):
        portal.begin()
        token = portal._load()["id"]
        portal._session(token, stopping=False)
        portal._watch(token)
        self.assertTrue(self.on)
        self.assertEqual(self.clock.return_value, 12)
        self.assertFalse(portal._load())

    def test_restarted_watcher_does_not_trust_an_open_journal(self):
        portal.begin()
        portal._watch(portal._load()["id"])
        self.assertTrue(self.on)
        self.assertEqual(self.clock.return_value, 12)
        self.assertFalse(portal._load())

    def test_missing_cli_at_logout_preserves_policy_and_login_retry(self):
        self.legacy_sign_in()
        token = portal._load()["id"]
        self.failures.add("windscribe-cli")
        with self.assertRaisesRegex(RuntimeError, "Protection not confirmed"):
            portal._session(token, stopping=True)
        self.assertEqual(self.prefs["mode"], "Always On")
        self.assertTrue(portal._load()["error"])
        self.assertTrue(all(unit.exists() for unit in portal._units(token)))
        self.failures.clear()
        portal._session(token, stopping=False)
        portal._watch(token)
        self.assertTrue(self.on)
        self.assertFalse(portal._load())

    def test_old_session_hook_rechecks_token_under_lock(self):
        portal.begin()
        token = portal._load()["id"]
        def replace(*_):
            portal.restore()
            portal.begin()
        with patch.object(portal.fcntl, "flock", side_effect=replace):
            portal._session(token, stopping=True)
        portal._session(token, stopping=False)
        self.assertNotEqual(token, portal._load()["id"])
        self.assertEqual(portal._load()["phase"], "open")
        self.assertEqual(self.prefs["mode"], "Auto")
        self.assertFalse(self.on)

    def test_login_preserves_external_mode_for_review(self):
        portal.begin()
        token = portal._load()["id"]
        self.prefs["mode"] = "Manual"
        portal._session(token, stopping=False)
        portal._watch(token)
        portal._session(token, stopping=True)
        self.assertEqual(self.prefs["mode"], "Manual")
        self.assertEqual(self.actions.count("firewall on"), 1)
        self.assertEqual(portal.inspect()["conflict"]["current"], "Manual")

    def test_leaving_wifi_restores_even_if_internet_unavailable(self):
        portal.begin()
        self.activation = "8"  # New association to the same profile.
        self.run_original_worker()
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
        self.run_original_worker()
        self.assertEqual(self.clock.return_value, rec["until"])
        self.assertTrue(self.on)

    def test_ipv6_full_does_not_cancel_ipv4_portal(self):
        self.ipv6 = "full"
        portal.begin()
        self.assertFalse(portal._due(portal._load()))
        self.connectivity = "full"
        self.assertTrue(portal._due(portal._load()))

    def test_stale_worker_cannot_restore_new_session(self):
        portal._watch("0" * 32)
        portal.begin()
        token = portal._load()["id"]
        portal.restore()
        portal.begin()
        self.connectivity = "full"
        portal._watch(token)
        self.socket.assert_not_called()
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

    def test_always_on_and_mismatched_live_state_block_before_setup(self):
        for mode, fw in (("Always On", "Always On"), ("Always On+", "Always On"),
                         ("Always On+", "On"), ("Always On", "Off"),
                         ("Auto", "Always On"), ("Manual", "Always On")):
            with self.subTest(mode=mode, fw=fw), patch.object(portal, "_status", return_value=(fw, False)):
                self.prefs["mode"] = mode
                with self.assertRaisesRegex(RuntimeError, "unavailable with Always On"):
                    portal.begin()
                self.assertEqual(self.prefs["mode"], mode)
                self.assertFalse(portal._load())
                self.assertFalse(self.actions)
        self.assertFalse(self.browser.called)
        self.protections.apply.assert_not_called()
        self.assertFalse((portal._config() / "systemd").exists())

    def test_legacy_sign_in_restores_immediately_on_upgrade(self):
        self.legacy_sign_in("Always On+")
        self.assertTrue(portal._due(portal._load()))
        self.assertEqual(portal.inspect(), {})
        self.assertEqual(self.prefs["mode"], "Always On+")
        self.assertTrue(self.on)
        self.assertFalse(self.browser.called)

    def test_live_always_on_during_setup_prevents_disconnect(self):
        with patch.object(portal, "_status", side_effect=[("On", False), ("Always On", False),
                                                          ("On", False), ("On", False)]):
            with self.assertRaisesRegex(RuntimeError, "Always On"):
                portal.begin()
        self.assertNotIn("disconnect -n", self.actions)
        self.assertNotIn("firewall off", self.actions)
        self.protections.apply.assert_not_called()
        self.assertFalse(self.browser.called)

    def test_always_on_enabled_during_disconnect_is_preserved(self):
        def enable(argv, **options):
            result = self.command(argv, **options)
            if argv == ["windscribe-cli", "disconnect", "-n"]:
                self.prefs["mode"] = "Always On+"
            return result
        self.run.side_effect = enable
        with self.assertRaisesRegex(RuntimeError, "Always On"):
            portal.begin()
        self.assertEqual(self.prefs["mode"], "Always On+")
        self.assertNotIn("firewall off", self.actions)
        self.protections.apply.assert_not_called()
        self.assertFalse(self.browser.called)

    def test_worker_alone_restores_on_deadline(self):
        self.connectivity = "unknown"
        self.failures.add(("networking", "connectivity", "check"))
        portal.begin()
        rec = portal._load()
        self.sleep(297)
        self.run_original_worker()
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
        self.failures.add("systemctl")
        with self.assertRaisesRegex(RuntimeError, "left intact"):
            portal.begin()
        self.assertFalse(self.actions)
        self.assertFalse(portal.inspect())
        self.assertTrue(self.on)
        self.assertFalse(self.browser.called)

    def test_partial_install_never_replaces_or_deletes_an_existing_service(self):
        token = "1" * 32
        prepare, watch = portal._units(token)
        watch.parent.mkdir(parents=True)
        watch.write_text("existing service")
        with patch.object(portal.secrets, "token_hex", return_value=token):
            with self.assertRaisesRegex(RuntimeError, "left intact"):
                portal.begin()
        self.assertFalse(prepare.exists())
        self.assertEqual(watch.read_text(), "existing service")
        self.assertFalse(self.actions)
        self.assertFalse(portal._load())

    def test_missing_login_dependency_refuses_sign_in_and_removes_partial_setup(self):
        def missing(argv, **options):
            if argv[:4] == ["systemctl", "--user", "show", "graphical-session.target"]:
                return subprocess.CompletedProcess(argv, 0, stdout="unrelated.service")
            return self.command(argv, **options)
        self.run.side_effect = missing
        with self.assertRaisesRegex(RuntimeError, "left intact"):
            portal.begin()
        self.assertFalse(self.actions)
        self.assertFalse(portal._load())
        self.assertFalse(list(portal._config().rglob("*.service")))

    def test_worker_timeout_aborts_without_disconnecting(self):
        def fail_start(argv, **options):
            if argv[:3] == ["systemctl", "--user", "start"]:
                raise subprocess.TimeoutExpired(argv, 8)
            return self.command(argv, **options)
        self.run.side_effect = fail_start
        with self.assertRaisesRegex(RuntimeError, "left intact"):
            portal.begin()
        self.assertFalse(self.actions)
        self.assertFalse(portal._load())
        self.assertFalse(list(portal._config().rglob("*.service")))

    def test_session_ending_during_setup_leaves_protection_intact(self):
        self.failures.add(("--user", "is-active", "--quiet", "graphical-session.target"))
        with self.assertRaisesRegex(RuntimeError, "left intact"):
            portal.begin()
        self.assertEqual(self.actions, ["ready"])
        self.assertFalse(portal._load())
        self.assertFalse(list(portal._config().rglob("*.service")))

    def test_recovery_service_paths_are_literal_and_runtime_is_not_saved(self):
        with patch.dict(os.environ, XDG_CONFIG_HOME='/home/try "100% $USER"',
                        XDG_STATE_HOME='/home/state path', XDG_RUNTIME_DIR='/run/old'):
            for unit in portal._unit_text("a" * 32):
                self.assertIn(r'Environment="XDG_CONFIG_HOME=/home/try \"100%% $USER\""', unit)
                self.assertIn('Environment="XDG_STATE_HOME=/home/state path"', unit)
                self.assertIn("ExecStart=:", unit)
                self.assertNotIn("/run/old", unit)
        for bad in ("relative", "/dir\nExecStart=another"):
            with self.assertRaises(RuntimeError):
                portal._quote(bad)

    def test_partial_change_restores_firewall_without_changing_mode(self):
        self.failures.add(("firewall", "off"))
        with self.assertRaises(RuntimeError):
            portal.begin()
        self.assertEqual(self.prefs["mode"], "Auto")
        self.protections.apply.assert_not_called()
        self.assertTrue(self.on)
        self.assertFalse(self.browser.called)
        self.assertFalse(portal.inspect())

    def test_failed_launch_restores_immediately(self):
        self.browser.return_value.wait.return_value = 1
        with self.assertRaisesRegex(RuntimeError, "Could not open"):
            portal.begin()
        self.assertEqual(self.prefs["mode"], "Auto")
        self.protections.apply.assert_not_called()
        self.assertTrue(self.on)
        self.assertFalse(portal.inspect())

    def test_engine_unavailable_at_expiry_retries_without_clearing_journal(self):
        self.legacy_sign_in()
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
        approval = {"id": rec["id"], "before": "Auto", "current": "Manual"}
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
        self.legacy_sign_in()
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
