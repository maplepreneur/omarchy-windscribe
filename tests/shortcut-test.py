"""The installer sees only a temporary HOME and a simulated hyprctl."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOL = Path(__file__).resolve().parents[1] / "bin" / "windscribe-shortcut"

# Simulate the active binding list separately from the file. A reload
# can fail, see an unrelated edit or silently ignore the user module.
FAKE = r'''
import json, os, re, sys
from pathlib import Path

base = Path.home()
args = " ".join(sys.argv[1:])
with (base / "calls").open("a") as log:
    print(args, file=log)
path = base / "cfg/hypr/bindings.lua"
live = base / "active"
scenario = os.getenv("SCENARIO")
if args == "-j binds":
    if scenario in ("legacy", "garbage"):
        print("invalid JSON")
    elif scenario == "malformed":
        print('[{"key":"v"}]')
    elif scenario == "offline":
        sys.exit(1)
    else:
        print(live.read_text())
elif args == "binds":
    if scenario == "legacy":
        print("bind\n\tmodmask: 65\n\tkey: SUPER + SHIFT + v\n\tdescription: Already bound\n")
    else:
        print("error")
elif args.startswith("-j getoption input:kb_"):
    print(json.dumps({"str": "us,fr" if args.endswith("layout") else "[[EMPTY]]"}))
elif args == "configerrors":
    if scenario == "error" or scenario == "reject" and "Windscribe manager" in path.read_text():
        print("invalid configuration")
elif args == "reload":
    if scenario == "offline":
        sys.exit(1)
    if scenario == "reject" and not (base / "edited").exists():
        with path.open("a") as fp:
            fp.write("-- saved while reloading\n")
        (base / "edited").touch()
    if scenario != "ignore":
        rows = []
        for keys, label in re.findall(r'^o\.bind\("([^"]+)", "([^"]+)"', path.read_text(), re.M):
            *mods, key = keys.split(" + ")
            mask = sum({"SUPER":64,"ALT":8,"CTRL":4,"SHIFT":1}[m] for m in mods)
            rows.append({"key": key.lower(), "modmask": mask, "description": label})
        live.write_text(json.dumps(rows))
    print("ok")
else:
    sys.exit(2)
'''


class ShortcutTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.home / "cfg/hypr/bindings.lua"
        self.file.parent.mkdir(parents=True)
        self.original = b'-- user bindings\r\no.bind("SUPER + V", "Paste", "paste")'
        self.file.write_bytes(self.original)
        self.file.chmod(0o640)
        self.bindings = self.home / "active"
        self.bindings.write_text('[{"key":"V","modmask":64,"description":"Paste"}]')
        self.log = self.home / "calls"
        (self.home / "python3").symlink_to(sys.executable)
        fake = self.home / "hyprctl"
        fake.write_text(f"#!{sys.executable}\n" + FAKE)
        fake.chmod(0o700)

    def invoke(self, *args, expect=True, scenario=""):
        result = subprocess.run([TOOL, *args], capture_output=True, timeout=8, text=True, cwd=self.home,
                                env={"HOME": str(self.home), "PATH": str(self.home),
                                     "XDG_RUNTIME_DIR": str(self.home), "XDG_CONFIG_HOME": str(self.home / "cfg"),
                                     "PYTHONDONTWRITEBYTECODE": "1", "SCENARIO": scenario})
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.returncode == 0, expect, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def test_check_is_read_only(self):
        self.assertIn("available", self.invoke("check"))
        self.assertEqual(self.file.read_bytes(), self.original)
        self.assertEqual(self.log.read_text(), "-j binds\n")

    def test_round_trip_preserves_user_edits_and_mode(self):
        self.invoke("install")
        installed = self.file.read_bytes()
        self.assertIn(b'o.bind("SUPER + SHIFT + V", "Windscribe manager", '
                      b'"omarchy shell io.github.maplepreneur.omarchy-windscribe open")', installed)
        self.assertTrue(installed.endswith(b"\r\n" + self.original))
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o640)
        self.assertIn("reload\nconfigerrors\n-j binds", self.log.read_text())
        inode = self.file.stat().st_ino
        self.assertIn("already", self.invoke("install"))
        self.assertIn("already", self.invoke("check"))
        self.assertEqual(self.file.stat().st_ino, inode)
        with self.file.open("ab") as stream:
            stream.write(b"\n-- added after installation")
        self.invoke("remove")
        self.assertEqual(self.file.read_bytes(), self.original + b"\n-- added after installation")
        self.assertIn("No managed", self.invoke("remove"))

    def test_different_chord_replaces_only_managed_line(self):
        self.invoke("install", "--key", "w")
        self.assertIn("SUPER + SHIFT + W", self.file.read_text())
        self.invoke("install", "--key", "ctrl + Super+F12")
        self.assertEqual(self.file.read_text().count("Windscribe manager"), 1)
        self.assertIn("SUPER + CTRL + F12", self.invoke("check"))
        self.invoke("remove", "--key", "V", expect=False)
        self.invoke("remove")
        self.assertEqual(self.file.read_bytes(), self.original)

    def test_conflict_does_not_replace_anything(self):
        for key in ("v", "SUPER + SHIFT + V", "V"):
            self.bindings.write_text(json.dumps([{"key": key, "modmask": 65, "description": "Windscribe manager"}]))
            self.assertIn("already in use", self.invoke("install", expect=False))
        self.assertNotIn("reload", self.log.read_text())
        self.assertEqual(self.file.read_bytes(), self.original)

    def test_duplicate_live_binding_also_conflicts(self):
        self.invoke("install")
        installed = self.file.read_bytes()
        self.bindings.write_text(json.dumps(json.loads(self.bindings.read_text()) * 2))
        self.invoke("check", expect=False)
        self.invoke("install", expect=False)
        self.assertEqual(self.file.read_bytes(), installed)

    def test_physical_keycode_uses_layout_even_with_lua_display_key(self):
        xkb = self.home / "xkbcli"
        xkb.write_text(f"#!{sys.executable}\nimport sys\n"
                       'assert sys.argv[-3:] == ["--layout","us","v"]\n'
                       'print("55      AB04      1      English (US)      1      [ ]")\n')
        xkb.chmod(0o700)
        for key, code in (("", 55), ("SUPER + SHIFT + code:55", 0)):
            self.bindings.write_text(json.dumps([{"key": key, "modmask": 65, "keycode": code}]))
            self.assertIn("already in use", self.invoke("install", expect=False))
        self.bindings.write_text('[{"key":"","modmask":65,"keycode":34}]')
        self.assertIn("available", self.invoke("check"))
        self.assertEqual(self.file.read_bytes(), self.original)

    def test_unusable_session_or_config(self):
        for scenario in ("offline", "malformed", "garbage", "error", "legacy"):
            with self.subTest(scenario=scenario):
                self.invoke("install", scenario=scenario, expect=False)
                self.assertEqual(self.file.read_bytes(), self.original)
        self.assertNotIn("reload", self.log.read_text())

    def test_invalid_key_cannot_inject_lua(self):
        for key in ("", "CTRL++V", 'V"); os.exit()', "SUPER+SUPER+K", "SUPER+ALT+V\n--", "CONTROLLED+9"):
            self.invoke("install", "--key", key, expect=False)
        self.assertFalse(self.log.exists())
        self.assertEqual(self.file.read_bytes(), self.original)

    def test_changed_line_or_duplicate_cannot_be_deleted(self):
        self.invoke("install")
        saved = self.file.read_bytes()
        for candidate in (saved.replace(b"manager", b"custom"), saved + b"\n" + saved):
            self.file.write_bytes(candidate)
            self.invoke("remove", expect=False)
            self.assertEqual(self.file.read_bytes(), candidate)

    def test_rollback_preserves_an_edit_during_reload(self):
        self.assertIn("Reverted", self.invoke("install", expect=False, scenario="reject"))
        self.assertEqual(self.file.read_bytes(), self.original + b"-- saved while reloading\n")

    def test_not_loaded_means_not_installed(self):
        self.invoke("install", expect=False, scenario="ignore")
        self.assertEqual(self.file.read_bytes(), self.original)

    def test_symlink_preserved_and_empty_file_restored(self):
        target = self.home / "dotfiles.lua"
        target.write_bytes(b"")
        self.file.unlink()
        self.file.symlink_to(target)
        self.invoke("install")
        self.assertTrue(self.file.is_symlink())
        self.assertIn("Windscribe manager", target.read_text())
        self.invoke("remove", scenario="offline", expect=False)
        self.assertEqual(target.read_bytes(), b"")

    def test_no_legacy_configuration_created(self):
        self.file.unlink()
        self.invoke("install", expect=False)
        self.assertFalse(self.file.exists())


if __name__ == "__main__":
    unittest.main()
