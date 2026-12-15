"""Run the Windscribe window with its own Wayland identity and place it on Hyprland."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

APP_ID = "io.github.maplepreneur.omarchy-windscribe"
PLUGIN = Path(__file__).resolve().parent


def install_icon():
    """Register the app for the titlebar and dock without claiming other Quickshell windows."""
    data = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share")
    entry = data / "applications" / (APP_ID + ".desktop")
    icon = PLUGIN / "favicon.svg"
    if not icon.is_file():
        raise FileNotFoundError(icon)
    contents = ("[Desktop Entry]\nType=Application\nName=Windscribe\nNoDisplay=true\n"
                f"Icon={icon}\nStartupWMClass={APP_ID}\nExec=omarchy shell {APP_ID} open\n")
    entry.parent.mkdir(parents=True, exist_ok=True)
    if entry.exists() and entry.read_text() == contents:
        return
    with entry.open("x") as f:
        f.write(contents)


def window_config():
    runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    if runtime.stat().st_uid != os.getuid() or runtime.stat().st_mode & 0o077:
        raise RuntimeError("Expected a private XDG runtime directory.")
    host = Path(os.getenv("OMARCHY_PATH") or "/usr/share/omarchy") / "shell"
    # Reuse one private config per login. Omarchy may destroy its panel
    # process immediately on close, so per-open directories would accumulate.
    config = runtime / "omarchy-windscribe-window"
    config.mkdir(mode=0o700, exist_ok=True)
    if config.is_symlink() or config.stat().st_uid != os.getuid() or config.stat().st_mode & 0o077:
        raise RuntimeError("Expected a private window directory.")
    # qs.Commons and qs.Ui resolve relative to the top-level shell.
    with tempfile.TemporaryDirectory(dir=config) as directory:
        stage = Path(directory)
        for name, source in (("Commons", host / "Commons"), ("Ui", host / "Ui"), ("plugin", PLUGIN)):
            dest = config / name
            if not dest.is_symlink() or dest.readlink() != source:
                (stage / name).symlink_to(source, target_is_directory=True)
                (stage / name).replace(dest)
        source, dest = PLUGIN / "window" / "shell.qml", config / "shell.qml"
        if dest.is_symlink() or not dest.is_file() or dest.read_bytes() != source.read_bytes():
            shutil.copyfile(source, stage / "shell.qml")
            (stage / "shell.qml").replace(dest)
    return config


def launch(endpoint):
    env = {**os.environ, "OMARCHY_WINDSCRIBE_SOCKET": endpoint}
    os.execvpe("quickshell", ["quickshell", "-p", str(window_config()), "--no-color"], env)


def hypr(*args):
    return subprocess.run(["hyprctl", *args], capture_output=True, text=True, check=True,
                          timeout=1).stdout


def client(pid):
    matches = [c for c in json.loads(hypr("-j", "clients"))
               if c.get("pid") == pid and c.get("class") in (APP_ID, "org.quickshell")
               and c.get("title") == "Windscribe for Omarchy" and c.get("mapped")
               and re.fullmatch(r"0x[0-9a-fA-F]+", c.get("address", ""))]
    return matches[0] if len(matches) == 1 else None


def size(monitor, width, height):
    w, h = monitor["width"], monitor["height"]
    if monitor.get("transform", 0) % 2:
        w, h = h, w
    scale = monitor.get("scale") or 1
    left, top, right, bottom = monitor.get("reserved", [0] * 4)
    return (max(390, min(width, int(w / scale) - left - right - 32)),
            max(390, min(height, int(h / scale) - top - bottom - 32)))


def place(pid, width, height, focus_only):
    for _ in range(6):
        c = client(pid)
        if c:
            break
        time.sleep(0.06)
    if not c:
        return
    selector = 'window = "address:' + c["address"] + '"'
    if focus_only:
        hypr("dispatch", "hl.dsp.focus({ " + selector + " })")
        return
    if not c.get("floating"):
        hypr("dispatch", "hl.dsp.window.float({ " + selector + ', action = "on" })')
    for monitor in json.loads(hypr("-j", "monitors")):
        if monitor.get("id") == c.get("monitor"):
            width, height = size(monitor, width, height)
            break
    hypr("dispatch", f"hl.dsp.window.resize({{ {selector}, x = {width}, y = {height} }})")
    hypr("dispatch", "hl.dsp.window.center({ " + selector + " })")


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["install-icon"]:
            install_icon()
        elif len(sys.argv) == 3 and sys.argv[1] == "launch":
            launch(sys.argv[2])
        else:
            place(os.getppid(), int(sys.argv[1]), int(sys.argv[2]), sys.argv[3] == "focus")
    except (subprocess.SubprocessError, OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
        if sys.argv[1:] == ["install-icon"]:
            print(f"Could not register the Windscribe icon. {error}", file=sys.stderr)
        # Outside a supported Hyprland session the regular window stays usable.
        sys.exit(1)
