"""Exercise client selection and window placement without contacting Hyprland."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import window


class PlacementTest(unittest.TestCase):
    def setUp(self):
        self.client = {"address": "0xCAfe", "pid": 17, "mapped": True, "monitor": 4,
                       "class": "org.quickshell", "title": "Windscribe for Omarchy"}
        self.clients = [self.client]
        self.dispatch = []
        self.enterContext(patch.object(window, "hypr", side_effect=self.call))
        self.enterContext(patch.object(window.time, "sleep"))

    def call(self, *args):
        if args == ("-j", "clients"):
            return json.dumps(self.clients)
        if args == ("-j", "monitors"):
            return json.dumps([{"id": 4, "width": 1280, "height": 900, "scale": 1.5,
                                "reserved": [0, 30, 0, 0]}])
        self.assertEqual(args[0], "dispatch")
        self.dispatch.append(args[1])

    def test_only_targets_our_window(self):
        for change in ({"pid": 3}, {"mapped": False}, {"title": "Other"}, {"class": "Other"},
                       {"address": "0x2abc; other"}):
            self.clients = [{**self.client, **change}]
            window.place(17, 890, 624, False)
        self.clients = [self.client, self.client]
        window.place(17, 890, 624, False)
        self.assertFalse(self.dispatch)

    def test_adjusts_to_monitor(self):
        window.place(17, 890, 624, False)
        self.assertEqual(len(self.dispatch), 3)
        self.assertTrue(all('window = "address:0xCAfe"' in op for op in self.dispatch))
        self.assertIn('action = "on"', self.dispatch[0])
        self.assertIn("x = 821, y = 538", self.dispatch[1])
        self.assertIn("center", self.dispatch[2])
        self.assertEqual(window.size({"width": 1600, "height": 720, "transform": 1}, 890, 624),
                         (688, 624))

    def test_reopen_preserves_manual_placement(self):
        window.place(17, 890, 624, True)
        self.assertEqual(self.dispatch, ['hl.dsp.focus({ window = "address:0xCAfe" })'])

    def test_app_id_is_scoped_to_our_own_window(self):
        self.client["class"] = window.APP_ID
        window.place(17, 890, 624, True)
        window.place(18, 890, 624, True)
        self.assertEqual(len(self.dispatch), 1)

    def test_icon_is_idempotent_and_keeps_local_edits(self):
        with tempfile.TemporaryDirectory() as data, patch.dict(os.environ, XDG_DATA_HOME=data):
            window.install_icon()
            window.install_icon()
            entry = Path(data) / "applications" / (window.APP_ID + ".desktop")
            self.assertIn(f"Icon={window.PLUGIN / 'favicon.svg'}\n", entry.read_text())
            self.assertIn(f"StartupWMClass={window.APP_ID}\n", entry.read_text())
            entry.write_text("local")
            with self.assertRaises(FileExistsError):
                window.install_icon()
            self.assertEqual(entry.read_text(), "local")

    def test_window_reuses_one_private_runtime_config(self):
        with tempfile.TemporaryDirectory() as runtime, patch.dict(os.environ, XDG_RUNTIME_DIR=runtime):
            config = window.window_config()
            self.assertEqual((config / "plugin").resolve(), window.PLUGIN)
            self.assertIn("pragma AppId " + window.APP_ID, (config / "shell.qml").read_text())
            self.assertEqual(window.window_config(), config)
            self.assertEqual(list(Path(runtime).iterdir()), [config])
            config.chmod(0o755)
            with self.assertRaises(RuntimeError):
                window.window_config()


if __name__ == "__main__":
    unittest.main()
