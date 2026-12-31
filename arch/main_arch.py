import configparser, getpass, grp, json, os, shutil, sqlite3, subprocess, sys, time
from pathlib import Path

# ---------- setup (runs before the imports that need it) ----------
DEPS = ["pyside6", "qt6-svg", "python-pyserial", "playerctl", "libpulse", "xdg-utils"]

def as_root(cmd):
    in_terminal = sys.stdin and sys.stdin.isatty()
    return subprocess.run(["sudo" if in_terminal else "pkexec", *cmd]).returncode == 0

def setup():
    missing = subprocess.run(["pacman", "-T", *DEPS], capture_output=True, text=True).stdout.split()
    if missing:
        print("Installing:", ", ".join(missing))
        flags = [] if sys.stdin and sys.stdin.isatty() else ["--noconfirm"]
        if not as_root(["pacman", "-S", "--needed", *flags, *missing]):
            sys.exit("Install failed. Run 'sudo pacman -Syu', then start the app again.")
    user, uucp = getpass.getuser(), grp.getgrnam("uucp")
    if uucp.gr_gid not in os.getgroups():
        if user not in uucp.gr_mem:
            print("Adding you to the uucp group for serial port access")
            as_root(["usermod", "-aG", "uucp", user])
        print("Log out and back in so the uucp group takes effect.")

setup()

import serial
from serial.tools import list_ports
from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication
from ui import MacroPadUI, STYLE

HOME = Path.home()
CONFIG = HOME / ".config/MacroPad/config.json"
SINK = "@DEFAULT_SINK@"
MEDIA = {
    "Play / Pause": ["playerctl", "play-pause"],
    "Next track": ["playerctl", "next"],
    "Previous track": ["playerctl", "previous"],
    "Mute": ["pactl", "set-sink-mute", SINK, "toggle"],
    "Volume up": ["pactl", "set-sink-volume", SINK, "+2%"],
    "Volume down": ["pactl", "set-sink-volume", SINK, "-2%"],
}
FLATPAK = [Path("/var/lib/flatpak/exports/bin"), HOME / ".local/share/flatpak/exports/bin"]
# name: (possible commands, possible profile folders)
BROWSERS = {
    "Chrome": (["google-chrome-stable"], [".config/google-chrome"]),
    "Chromium": (["chromium"], [".config/chromium"]),
    "Edge": (["microsoft-edge-stable"], [".config/microsoft-edge"]),
    "Brave": (["brave"], [".config/BraveSoftware/Brave-Browser"]),
    "Firefox": (["firefox", "org.mozilla.firefox"],
                [".config/mozilla/firefox", ".mozilla/firefox",
                 ".var/app/org.mozilla.firefox/.mozilla/firefox"]),
    "Zen": (["zen-browser", "zen", "app.zen_browser.zen"],
            [".zen", ".config/zen", ".var/app/app.zen_browser.zen/.zen"]),
}
GECKO = ("Firefox", "Zen")

def find_command(names):
    for name in names:
        found = shutil.which(name)
        if found:
            return found
        for folder in FLATPAK:
            if (folder / name).exists():
                return str(folder / name)

def gecko_profiles(root):
    found = {}  # profile folder -> name
    for db in root.glob("Profile Groups/*.sqlite"):  # newer Firefox profile manager
        try:
            con = sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)
            for name, path in con.execute("SELECT name, path FROM Profiles"):
                found[str(root / path)] = name
            con.close()
        except sqlite3.Error:
            pass
    ini = configparser.ConfigParser(interpolation=None)
    try:
        ini.read(root / "profiles.ini")
        for section in ini.sections():
            s = ini[section]
            if section.startswith("Profile") and "Path" in s:
                path = root / s["Path"] if s.get("IsRelative", "1") == "1" else Path(s["Path"])
                if path.is_dir():
                    found.setdefault(str(path), s.get("Name", path.name))
    except (configparser.Error, OSError):
        pass
    return [(name, path) for path, name in found.items()]

def launch(args):
    subprocess.Popen(args, start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def installed_apps():
    apps, seen = [], set()
    folders = [HOME / ".local/share/applications", Path("/usr/local/share/applications"),
               Path("/usr/share/applications"), Path("/var/lib/flatpak/exports/share/applications"),
               HOME / ".local/share/flatpak/exports/share/applications"]
    for folder in folders:
        for file in folder.glob("*.desktop"):
            if file.name in seen:
                continue
            seen.add(file.name)
            ini = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                ini.read(file, encoding="utf-8")
                e = ini["Desktop Entry"]
            except (configparser.Error, KeyError, UnicodeError):
                continue
            if e.get("Type") != "Application" or "true" in (e.get("NoDisplay"), e.get("Hidden")):
                continue
            name = e.get("Icon", "")
            icon = QIcon(name) if os.path.isabs(name) else QIcon.fromTheme(name)
            apps.append((e.get("Name", file.stem), str(file), icon))
    return sorted(apps, key=lambda a: a[0].lower())

class MacroPad:
    def __init__(self):
        try:
            self.config = json.loads(CONFIG.read_text())
        except (OSError, ValueError):
            self.config = {"port": "", "buttons": {}}
        self.browsers = {}
        for name, (commands, folders) in BROWSERS.items():
            command = find_command(commands)
            if command:
                self.browsers[name] = (command, [HOME / f for f in folders])
        self.ser, self.buffer, self.wanted = None, b"", False
        self.counter, self.last_seen = 0, {}
        self.ui = MacroPadUI(installed_apps(), self.browsers, self.profiles,
                             MEDIA, CONFIG.parent / "icons")
        self.ui.test_requested.connect(self.test)
        self.ui.save_requested.connect(self.save)
        self.ui.connect_requested.connect(self.connect_port)
        self.ui.refresh_requested.connect(self.refresh_ports)
        self.ui.set_buttons(self.config["buttons"])
        self.ui.set_status("Disconnected")
        self.refresh_ports()
        self.timers = []
        for interval, slot in ((20, self.poll), (2000, self.reconnect)):
            timer = QTimer()
            timer.timeout.connect(slot)
            timer.start(interval)
            self.timers.append(timer)
        if self.config["port"]:
            self.connect_port(self.config["port"])

    def profiles(self, browser):
        if browser not in self.browsers:
            return []
        folders = [f for f in self.browsers[browser][1] if f.is_dir()]
        if browser in GECKO:
            return [p for folder in folders for p in gecko_profiles(folder)]
        for folder in folders:
            try:
                state = json.loads((folder / "Local State").read_text())
                return [(info.get("name", key), key)
                        for key, info in state["profile"]["info_cache"].items()]
            except (OSError, KeyError, ValueError):
                pass
        return []

    def run(self, a):
        try:
            if a.get("type") == "app":
                launch(["gio", "launch", a["id"]])
            elif a.get("type") == "media":
                launch(MEDIA[a["key"]])
            elif a.get("type") == "web":
                if a["browser"] not in self.browsers:
                    launch(["xdg-open", a["url"]])
                else:
                    args = [self.browsers[a["browser"]][0]]
                    if a["profile"]:
                        args += (["--profile", a["profile"]] if a["browser"] in GECKO
                                 else [f"--profile-directory={a['profile']}"])
                    launch(args + [a["url"]])
            return True
        except (OSError, KeyError) as e:
            self.ui.show_message(f"Could not run: {e}", True)
            return False

    def test(self, action):
        if self.run(action):
            self.ui.show_message("Test sent")

    def write_config(self):
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        CONFIG.write_text(json.dumps(self.config, indent=2))

    def save(self, number, action):
        self.config["buttons"][str(number)] = action
        self.write_config()
        self.ui.set_buttons(self.config["buttons"])
        self.ui.show_message(f"Button {number} saved")

    def refresh_ports(self):
        ports = [(p.device, f"{p.device} - {p.description}")
                 for p in list_ports.comports() if "USB" in p.device or "ACM" in p.device]
        self.ui.set_ports(ports, self.config["port"])

    def connect_port(self, port):
        if not port:
            return self.ui.show_message("No port found. Plug in the Nano and refresh", True)
        self.config["port"], self.wanted = port, True
        self.write_config()
        self.disconnect_port()
        self.reconnect()

    def disconnect_port(self):
        if self.ser:
            self.ser.close()
        self.ser = None
        self.ui.set_status("Searching" if self.wanted else "Disconnected")

    def reconnect(self):
        if not self.wanted or self.ser:
            return
        try:
            self.ser = serial.Serial(self.config["port"], 9600, timeout=0)
            self.buffer, self.counter = b"", 0
            self.ui.set_status("Connected")
        except serial.SerialException as e:
            self.ui.set_status("Searching")
            if "Permission denied" in str(e):
                self.ui.show_message("No port access yet. Log out and back in", True)

    def poll(self):
        if not self.ser:
            return
        try:
            self.buffer += self.ser.read(self.ser.in_waiting)
        except (serial.SerialException, OSError):
            return self.disconnect_port()
        *lines, self.buffer = self.buffer.split(b"\n")
        for line in lines:
            self.handle(line.decode(errors="ignore").strip())

    def handle(self, msg):
        if msg.startswith("V_"):
            try:
                value = int(msg[2:])
            except ValueError:
                return
            step, self.counter = value - self.counter, value
            for _ in range(min(abs(step), 10)):
                self.run({"type": "media", "key": "Volume up" if step > 0 else "Volume down"})
            self.ui.turn_knob(value)
            return
        now = time.monotonic()
        held = now - self.last_seen.get(msg, 0) < 0.35
        self.last_seen[msg] = now
        if held:
            return
        if msg == "M":
            self.run({"type": "media", "key": "Mute"})
        elif msg.isdigit() and int(msg) in self.ui.keys:
            self.ui.flash(int(msg))
            self.run(self.config["buttons"].get(msg, {}))

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    pad = MacroPad()
    pad.ui.show()
    sys.exit(app.exec())
