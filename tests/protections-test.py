"""Isolated preference and guarded routing tests. No VPN or desktop required."""
import contextlib
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import apps
import confedit
import protections
import manager


INI = """[General]
Locale=en
[Connection]
Autoconnect=false
FirewallMode=Auto
AllowLANTraffic=true
SplitTunnelingEnabled=false
SplitTunnelingMode=Exclude
SplitTunnelingApps=
SplitTunnelingRoutes=
Unrelated=untouched
[Other]
FirewallMode=Manual"""


class TemporarySettings(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.ini = self.home / "Windscribe" / "windscribe_cli.conf"
        self.ini.parent.mkdir()
        self.ini.write_text(INI)
        self.ini.chmod(0o600)
        env = patch.dict(os.environ, dict.fromkeys(
            ["HOME", "XDG_DATA_HOME", "XDG_DATA_DIRS", "XDG_RUNTIME_DIR",
             "XDG_CONFIG_HOME", "XDG_STATE_HOME"], tmp.name))
        env.start()
        self.addCleanup(env.stop)
        dirs = patch.object(apps, "data_dirs", return_value=[str(self.home)])
        dirs.start()
        self.addCleanup(dirs.stop)


class Settings(TemporarySettings):
    def test_missing_and_unsupported(self):
        self.ini.unlink()
        self.assertEqual(protections.read(), {})
        with self.assertRaises(RuntimeError):
            protections.apply({"native": True})
        self.assertFalse(self.ini.exists())
        self.ini.write_text("[Connection]\nFirewallMode=Always On+\nAllowLANTraffic=unknown")
        self.assertEqual(protections.read(), {"mode": "Always On+"})
        with self.assertRaises(RuntimeError):
            protections.apply({"mode": "Auto", "lan": True})
        self.assertEqual(protections.read()["mode"], "Always On+")
        self.ini.write_text(INI + "\n[Connection]\nAutoconnect=true")
        self.assertNotIn("native", protections.read())

    def test_ambiguous_journal(self):
        hold = self.ini.parent / "older"
        hold.write_text("unknown")
        journal = self.ini.parent / confedit.JOURNAL_NAME
        journal.write_text(f"older\t-\tswap\t-\t{hold}\n")
        with self.assertRaises(RuntimeError):
            protections.read()
        with self.assertRaises(RuntimeError):
            protections.apply({"mode": "Manual"})
        self.assertTrue(journal.exists())
        self.assertEqual(hold.read_text(), "unknown")
        self.assertEqual(self.ini.read_text(), INI)

    def test_checked_batch(self):
        raw = INI.replace("\n", "\r\n").encode() + b"\xff"
        self.ini.write_bytes(raw)
        changed = {"mode": "Always On", "lan": False}
        calls = []
        with patch.object(confedit, "stage_write", side_effect=self.stage_hook(calls.append)):
            with contextlib.redirect_stdout(io.StringIO()) as stdout:
                result = protections.apply(changed, expected={"native": False, "mode": "Auto"})
            self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.ini.read_bytes(), raw.replace(b"Mode=Auto", b"Mode=Always On")
                         .replace(b"Traffic=true", b"Traffic=false"))
        self.assertEqual(self.ini.stat().st_mode & 0o777, 0o600)
        self.assertEqual(result, {**changed, "native": False,
                                  "split": {"mode": "Off", "apps": [], "routes": []}})
        inode = self.ini.stat().st_ino
        self.assertEqual(protections.apply(changed), result)
        self.assertEqual(inode, self.ini.stat().st_ino)

    def stage_hook(self, first_stage):
        original = confedit.stage_write
        once = True

        def hooked(*args):
            nonlocal once
            filename = original(*args)
            if once:
                once = False
                first_stage(filename)
            return filename

        return hooked

    def race(self, new_text):
        def engine_save(_):
            temp = self.home / "engine.tmp"
            temp.write_text(new_text)
            temp.replace(self.ini)

        return patch.object(confedit, "stage_write", side_effect=self.stage_hook(engine_save))

    def test_concurrent_saves(self):
        with self.race(INI.replace("Locale=en", "Locale=fr")):
            protections.apply({"native": True, "lan": False})
        saved = self.ini.read_text()
        self.assertEqual(saved, INI.replace("Locale=en", "Locale=fr")
                         .replace("connect=false", "connect=true")
                         .replace("Traffic=true", "Traffic=false"))
        external = saved.replace("Mode=Auto", "Mode=Always On")
        with self.race(external), self.assertRaisesRegex(RuntimeError, "elsewhere"):
            protections.apply({"mode": "Manual", "lan": True})
        self.assertEqual(self.ini.read_text(), external)
        with self.assertRaisesRegex(RuntimeError, "elsewhere"):
            protections.apply({"mode": "Manual"}, expected={"native": False})
        self.assertEqual(self.ini.read_text(), external)

    def test_flatpak_and_paths(self):
        app_id = "org.mozilla.firefox"
        desktop = self.home / "example.desktop"
        desktop.write_text("[Desktop Entry]\nName=Firefox\nType=Application\n"
                           f"Exec=/usr/bin/flatpak run --branch=stable {app_id} @@u %u @@\n")
        self.assertEqual(apps.collect(), {app_id: "Firefox"})
        self.assertIsNone(apps.program_of("flatpak run --branch=stable"))
        self.assertIsNone(apps.program_of("flatpak install org.example.Editor"))
        self.assertIsNone(apps.program_of("snap run app"))
        self.assertIsNone(apps.program_of("/bin/sh -c foo"))
        executable = self.home / 'A,B; Éditeur "2" \\=nine'
        executable.touch(mode=0o700)
        split = {"mode": "Include", "apps": [str(executable), app_id],
                 "routes": ["example.com", "192.0.2.1", "2001:db8::", "2001:db8:ff::/48"]}
        self.assertEqual(protections.apply({"split": split})["split"], split)
        self.assertIn('SplitTunnelingApps="/', self.ini.read_text())
        previous = protections.read()
        protections.apply({"split": {"mode": "Off"}})
        self.assertEqual(protections.read()["split"], {**split, "mode": "Off"})
        executable.unlink()
        self.assertEqual(protections.missing_apps(split), [str(executable)])
        with self.assertRaisesRegex(ValueError, "missing"):
            protections.apply({"split": split})
        self.assertEqual(protections.apply(previous, restoring=True), previous)
        self.assertEqual(protections.apply({"split": {**split, "apps": [app_id]}})
                         ["split"]["apps"], [app_id])

    def test_validation(self):
        def rules(routes, applications=None):
            return protections.validate_split({"mode": "Include", "apps": applications or [],
                                               "routes": routes})

        self.assertEqual(rules(["FOO.example", "2001:0db8::01", "0.0.0.0/0",
                                "::/0"])["routes"],
                         ["foo.example", "2001:db8::1", "0.0.0.0/0", "::/0"])
        for bad in ["", "a", "localhost", "example.net\n", "*.domain.org", "example.org:443",
                    "https://domain.org/", "01.2.3.4", "fe80::1%iface", "192.0.2.1/24",
                    "10.0.0.0/33", "2001:db8::/129", "192.0.2.0/255.255.255.0"]:
            with self.subTest(destination=bad), self.assertRaises(ValueError):
                rules([bad])
        for bad in ("not-a-path", "../foo", "/bin/test\n", "x\0y"):
            with self.subTest(app=bad), self.assertRaises(ValueError):
                rules([], [bad])
        for bad in [[], ["Example.com", "example.com"], ["2001:db8::1", "2001:db8::01"]]:
            with self.assertRaises(ValueError):
                rules(bad)
        with self.assertRaises(ValueError):
            protections.apply({"mode": "Manual\nNEW=true"})
        with self.assertRaises(ValueError):
            protections.apply({"lan": "false"})
        self.assertEqual(self.ini.read_text(), INI)

    def test_limits(self):
        programs = [f"/opt/tool/{n}" for n in range(50)]
        hosts = [f"{n}.example" for n in range(50)]
        ips = [f"2001:db8::{n:x}" for n in range(1, 4097)]
        limits = {"mode": "Exclude", "apps": programs, "routes": hosts + ips}
        self.assertEqual(protections.validate_split(limits), limits)
        for extra in [{"apps": programs + ["/opt/tool/test"]},
                      {"routes": hosts + ["a.example"]}, {"routes": ips + ["192.0.2.4"]}]:
            with self.assertRaises(ValueError):
                protections.validate_split({**limits, **extra})


class Routing(TemporarySettings):
    """Use real files and a fake engine that follows the preference mode."""

    def setUp(self):
        super().setUp()
        self.connected = self.firewall = True
        self.calls = []
        self.stuck = False
        self.manager = manager.Manager(self.home / "state")
        mock_cli = patch.object(manager, "cli", side_effect=self.cli)
        mock_cli.start()
        self.addCleanup(mock_cli.stop)
        self.manager.request = {"action": "connect"}
        self.refresh()

    def refresh(self):
        self.manager.prefs = protections.read()
        self.manager.observe()

    def cli(self, *args):
        prefs = protections.read()
        mode = prefs["mode"]
        always = mode in ("Always On", "Always On+") and not self.stuck
        if args == ("status",):
            conn = "Connected to Toronto" if self.connected else "Disconnected"
            fw = "Always On" if always else "On" if self.firewall else "Off"
            return f"Login: Logged in\nFirewall: {fw}\nConnection: {conn}\nInternet: Available"
        self.calls.append((args, mode, prefs["lan"], self.firewall))
        if args == ("firewall", "on"):
            self.firewall = True
        elif args == ("firewall", "off"):
            self.assertFalse(always)
            self.firewall = False
        elif args == ("disconnect", "-n"):
            self.assertTrue(always and self.firewall)
            self.connected = False
        else:
            raise AssertionError(f"Unexpected simulated action {args}")
        return ""

    def test_reconnect_after_shell_restart(self):
        split = {"mode": "Include", "apps": [], "routes": ["example.com"]}
        self.manager.write_policy({"lan": False, "split": split},
                                  {"lan": True, "split": self.manager.prefs["split"]})
        self.assertEqual(self.calls,
                         [(("firewall", "on"), "Auto", True, True),
                          (("disconnect", "-n"), "Always On", True, True)])
        self.assertEqual(protections.read()["mode"], "Always On")
        self.assertEqual(protections.read()["split"], split)
        self.assertFalse(protections.read()["lan"])
        self.manager = manager.Manager(self.home / "state")
        self.refresh()
        with self.assertRaisesRegex(ValueError, "Waiting"):
            self.manager.finish_routing()
        self.assertTrue(self.firewall)
        self.connected = True
        self.refresh()
        self.manager.finish_routing()
        self.assertEqual(protections.read()["mode"], "Auto")
        self.assertTrue(self.firewall)
        self.assertIsNone(self.manager.data["routing"])
        self.manager.finish_routing()
        self.assertEqual(len(self.calls), 2)

    def test_preserves_always_on_plus(self):
        protections.apply({"mode": "Always On+"})
        self.refresh()
        self.manager.write_policy({"lan": False}, {"mode": "Auto"})
        self.assertEqual(protections.read()["mode"], "Always On+")
        self.manager.finish_routing(cancel=True)
        self.assertEqual(self.manager.data["applied"], {"mode": "Always On+"})
        self.assertTrue(self.firewall)
        self.assertEqual(self.calls[-1][1], "Always On+")

    def test_restore_live_firewall_after_disconnected_edit(self):
        self.connected = self.firewall = False
        self.refresh()
        self.manager.request = {"action": "prefs"}
        self.manager.write_policy({"lan": False}, {})
        self.assertIsNone(self.manager.data["routing"])
        self.assertFalse(self.firewall)
        self.assertEqual(protections.read()["mode"], "Auto")
        self.assertEqual(self.calls[-1], (("firewall", "off"), "Auto", False, True))

    def test_intentional_stop_after_failed_reconnect(self):
        self.manager.write_policy({"lan": False}, {})
        self.assertTrue(self.firewall)
        self.assertFalse(self.connected)
        self.manager.finish_routing(cancel=True)
        self.assertEqual(protections.read()["mode"], "Auto")
        self.assertFalse(self.firewall)

    def test_pending_connect_cannot_be_treated_as_offline_edit(self):
        self.connected = self.firewall = False
        self.refresh()
        self.manager.request = {"action": "prefs"}
        self.manager.save(pending={"args": ["Toronto"]})
        with self.assertRaisesRegex(ValueError, "Stop"):
            self.manager.write_policy({"lan": False}, {})
        self.assertEqual(self.calls, [])
        self.assertTrue(protections.read()["lan"])

    def test_interrupted_guard_release(self):
        self.manager.write_policy({"lan": False}, {})
        self.connected = True
        self.refresh()
        with patch.object(self.manager, "refresh_firewall", side_effect=RuntimeError("Interrupted")):
            with self.assertRaisesRegex(RuntimeError, "Interrupted"):
                self.manager.finish_routing()
        self.assertEqual(protections.read()["mode"], "Auto")
        self.manager = manager.Manager(self.home / "state")
        self.refresh()
        self.assertTrue(self.manager.data["routing"]["releasing"])
        self.manager.finish_routing()
        self.assertTrue(self.firewall)
        self.assertIsNone(self.manager.data["routing"])

    def test_does_not_weaken_target_profile_on_stop(self):
        self.manager.write_policy({"lan": False, "mode": "Always On"}, {"mode": "Auto"})
        self.manager.finish_routing(cancel=True)
        self.assertEqual(protections.read()["mode"], "Always On")
        self.assertTrue(self.firewall)

    def test_no_disconnect_before_guard_confirmation(self):
        self.stuck = True
        with patch.object(manager.time, "sleep"), self.assertRaises(RuntimeError):
            self.manager.write_policy({"lan": False}, {})
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(self.connected)
        self.assertEqual(protections.read()["mode"], "Auto")
        self.assertTrue(protections.read()["lan"])
        self.assertFalse(self.manager.data["transition"])
        self.assertFalse(self.manager.data["routing"])

    def test_missing_app_detected_before_disconnect(self):
        missing = {"mode": "Include", "apps": ["/missing/app"], "routes": []}
        with self.assertRaises(ValueError):
            self.manager.write_policy({"split": missing}, {})
        self.assertEqual(self.calls, [])
        self.assertTrue(self.connected)

    def test_preserve_external_edits(self):
        self.manager.write_policy({"lan": False}, {})
        protections.apply({"mode": "Manual"})
        with self.assertRaisesRegex(ValueError, "elsewhere"):
            self.manager.finish_routing(cancel=True)
        self.assertTrue(self.firewall)
        self.assertTrue(self.manager.data["routing"])
        self.assertEqual(protections.read()["mode"], "Manual")

    def test_change_while_waiting_for_cli(self):
        def settle():
            protections.apply({"lan": False})
            self.connected = False
            self.manager.observe()
        with patch.object(self.manager, "settle_disconnect", side_effect=settle), \
                self.assertRaisesRegex(RuntimeError, "changed elsewhere"):
            self.manager.write_policy({"lan": False}, {})
        self.assertFalse(protections.read()["lan"])
        self.assertTrue(self.firewall)


if __name__ == "__main__":
    unittest.main()
