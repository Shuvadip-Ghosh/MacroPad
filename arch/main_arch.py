import configparser, getpass, grp, json, os, re, shutil, sqlite3, subprocess, sys, time
from pathlib import Path

GNOME = "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
DEPS = ["pyside6", "qt6-svg", "python-pyserial", "playerctl", "libpulse", "xdg-utils"]
if GNOME:
    DEPS.append("gnome-shell-extension-appindicator")

def as_root(cmd):
    tool = "sudo" if sys.stdin and sys.stdin.isatty() else "pkexec"
    return subprocess.run([tool, *cmd]).returncode == 0

def setup():
    missing = subprocess.run(["pacman", "-T", *DEPS], capture_output=True, text=True).stdout.split()
    if missing:
        flags = [] if sys.stdin and sys.stdin.isatty() else ["--noconfirm"]
        if not as_root(["pacman", "-S", "--needed", *flags, *missing]):
            sys.exit("Install failed. Run 'sudo pacman -Syu', then start the app again.")
    user, uucp = getpass.getuser(), grp.getgrnam("uucp")
    if uucp.gr_gid not in os.getgroups():
        if user not in uucp.gr_mem:
            as_root(["usermod", "-aG", "uucp", user])
        print("Log out and back in so the uucp group takes effect.")

setup()

import serial
from serial.tools import list_ports
from PySide6.QtCore import Qt, QTimer, QObject, QEvent
from PySide6.QtGui import QIcon, QImage, QPixmap, QPainter, QPainterPath, QColor
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import *
from ui import MacroPadUI, STYLE

HOME = Path.home()
SCRIPT = Path(__file__).resolve()
CONFIG = HOME / ".config/MacroPad/config.json"
ENTRY = HOME / ".local/share/applications/macropad.desktop"
AUTOSTART = HOME / ".config/autostart/macropad.desktop"
HYPR = HOME / ".config/caelestia/hypr-user.lua"
USB_IDS = {0x1A86, 0x0403, 0x2341, 0x2A03}
DEFAULTS = {"start_minimised": True, "close_to_tray": True, "auto_connect": True,
            "knob_step": 1, "notifications": False}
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

def launch(args):
    subprocess.Popen(args, start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

# ---------- logo, launcher entry, startup ----------
def load_logo():
    img = QImage(str(SCRIPT.parent.parent / "MacroPad.png"))
    out = QImage(256, 256, QImage.Format_ARGB32)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    clip = QPainterPath()
    clip.addRoundedRect(0, 0, 256, 256, 48, 48)
    p.setClipPath(clip)
    points = [(x, y) for y in range(0, img.height(), 3) for x in range(0, img.width(), 3)
              if img.pixelColor(x, y).alpha() > 200 and img.pixelColor(x, y).lightness() < 200]
    if points:
        xs, ys = zip(*points)
        tile = img.copy(min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1)
        p.drawImage(0, 0, tile.scaled(256, 256, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
    else:
        p.fillRect(0, 0, 256, 256, QColor("#38BDF8"))
    p.end()
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    out.save(str(CONFIG.parent / "logo.png"))
    return QIcon(QPixmap.fromImage(out))

def write_entry(path, flag=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[Desktop Entry]\nType=Application\nName=MacroPad\n"
                    f'Exec="{sys.executable}" "{SCRIPT}" {flag}\n'
                    f"Icon={CONFIG.parent / 'logo.png'}\nTerminal=false\nCategories=Utility;\n")

def set_startup(enabled):
    if enabled:
        write_entry(AUTOSTART, "--startup")
    else:
        AUTOSTART.unlink(missing_ok=True)
    if not HYPR.parent.is_dir():
        return
    old = HYPR.read_text() if HYPR.exists() else ""
    text = re.sub(r"\n?-- MacroPad start.*?-- MacroPad end\n?", "", old, flags=re.S)
    if enabled:
        text += ('\n-- MacroPad start\nhl.on("hyprland.start", function()\n'
                 f'    hl.exec_cmd([["{sys.executable}" "{SCRIPT}" --startup]])\n'
                 "end)\n-- MacroPad end\n")
    if text != old:
        HYPR.write_text(text)

# ---------- browsers and apps ----------
def find_command(names):
    for name in names:
        if shutil.which(name):
            return shutil.which(name)
        for folder in FLATPAK:
            if (folder / name).exists():
                return str(folder / name)

def gecko_profiles(root):
    found = {}
    for db in root.glob("Profile Groups/*.sqlite"):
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

def installed_apps():
    apps, seen = [], {ENTRY.name}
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

# ---------- the app ----------
class MacroPad(QObject):
    def __init__(self, logo):
        super().__init__()
        try:
            self.config = json.loads(CONFIG.read_text())
        except (OSError, ValueError):
            self.config = {"port": "", "buttons": {}}
        self.settings = {**DEFAULTS, **self.config.get("settings", {})}
        self.config["settings"] = self.settings
        self.browsers = {n: (find_command(c), [HOME / f for f in d])
                         for n, (c, d) in BROWSERS.items() if find_command(c)}
        self.ser, self.buffer, self.wanted = None, b"", self.settings["auto_connect"]
        self.counter, self.last_seen = 0, {}
        self.quitting = self.paused = False

        self.ui = MacroPadUI(installed_apps(), self.browsers, self.profiles,
                             MEDIA, CONFIG.parent / "icons")
        self.ui.test_requested.connect(self.test)
        self.ui.save_requested.connect(self.save)
        self.ui.connect_requested.connect(self.connect_port)
        self.ui.refresh_requested.connect(self.refresh_ports)
        self.ui.set_buttons(self.config["buttons"])
        self.ui.installEventFilter(self)

        header = self.ui.findChild(QFrame, "header").layout()
        mark = QLabel()
        mark.setPixmap(logo.pixmap(28, 28))
        header.insertWidget(0, mark)
        gear = QPushButton("Settings")
        gear.clicked.connect(self.open_settings)
        header.addWidget(gear)

        self.tray = QSystemTrayIcon(logo, self)
        self.tray.setToolTip("MacroPad")
        self.menu = QMenu()
        self.menu.addAction("Open", self.show)
        pause = self.menu.addAction("Pause buttons")
        pause.setCheckable(True)
        pause.toggled.connect(lambda on: setattr(self, "paused", on))
        self.menu.addAction("Quit", self.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(lambda r: r in (
            QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) and self.show())
        self.tray.show()

        self.ui.set_status("Searching" if self.wanted else "Disconnected")
        self.refresh_ports()
        self.timers = []
        for interval, slot in ((20, self.poll), (2000, self.reconnect)):
            timer = QTimer()
            timer.timeout.connect(slot)
            timer.start(interval)
            self.timers.append(timer)
        self.reconnect()

    def show(self):
        self.ui.showNormal()
        self.ui.raise_()
        self.ui.activateWindow()

    def check_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.ui.showMinimized()

    def quit(self):
        self.quitting = True
        self.tray.hide()
        QApplication.quit()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Close and not self.quitting:
            if not self.settings["close_to_tray"]:
                QTimer.singleShot(0, self.quit)
                return False
            event.ignore()
            if QSystemTrayIcon.isSystemTrayAvailable():
                self.ui.hide()
            else:
                self.ui.showMinimized()
            return True
        return False

    def open_settings(self):
        dialog = QDialog(self.ui)
        dialog.setWindowTitle("Settings")
        form = QFormLayout(dialog)
        labels = {"startup": "Start on login", "start_minimised": "Start hidden in tray on login",
                  "close_to_tray": "Close to tray", "auto_connect": "Auto-connect to the Nano",
                  "notifications": "Notify when the Nano disconnects"}
        boxes = {}
        for name, text in labels.items():
            boxes[name] = QCheckBox(text)
            boxes[name].setChecked(AUTOSTART.exists() if name == "startup" else self.settings[name])
            form.addRow(boxes[name])
        step = QSpinBox()
        step.setRange(1, 5)
        step.setValue(self.settings["knob_step"])
        form.addRow("Volume steps per knob click", step)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if not dialog.exec():
            return
        try:
            set_startup(boxes.pop("startup").isChecked())
        except OSError as e:
            self.ui.show_message(f"Could not change startup: {e}", True)
        self.settings.update({n: b.isChecked() for n, b in boxes.items()})
        self.settings["knob_step"] = step.value()
        self.wanted = self.wanted or self.settings["auto_connect"]
        self.write_config()

    def profiles(self, browser):
        if browser not in self.browsers:
            return []
        folders = [f for f in self.browsers[browser][1] if f.is_dir()]
        if browser in GECKO:
            return [p for folder in folders for p in gecko_profiles(folder)]
        for folder in folders:
            try:
                state = json.loads((folder / "Local State").read_text())
                return [(i.get("name", k), k) for k, i in state["profile"]["info_cache"].items()]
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
        CONFIG.write_text(json.dumps(self.config, indent=2))

    def save(self, number, action):
        self.config["buttons"][str(number)] = action
        self.write_config()
        self.ui.set_buttons(self.config["buttons"])
        self.ui.show_message(f"Button {number} saved")

    def usb_ports(self):
        return [p for p in list_ports.comports() if "USB" in p.device or "ACM" in p.device]

    def refresh_ports(self):
        self.ui.set_ports([(p.device, f"{p.device} - {p.description}") for p in self.usb_ports()],
                          self.config["port"])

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
        port = self.config["port"]
        if self.settings["auto_connect"]:
            ports = self.usb_ports()
            if not any(p.device == port for p in ports):
                port = next((p.device for p in ports if p.vid in USB_IDS), "")
        if not port:
            return
        try:
            self.ser = serial.Serial(port, 9600, timeout=0)
        except serial.SerialException as e:
            if "Permission denied" in str(e):
                self.ui.show_message("No port access yet. Log out and back in", True)
            return self.ui.set_status("Searching")
        self.buffer, self.counter = b"", 0
        self.config["port"] = port
        self.write_config()
        self.refresh_ports()
        self.ui.set_status("Connected")

    def poll(self):
        if not self.ser:
            return
        try:
            self.buffer += self.ser.read(self.ser.in_waiting)
        except (serial.SerialException, OSError):
            self.disconnect_port()
            if self.settings["notifications"]:
                self.tray.showMessage("MacroPad", "The Nano was disconnected", self.tray.icon(), 5000)
            return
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
            if step:
                percent = min(abs(step), 10) * self.settings["knob_step"] * 2
                sign = "+" if step > 0 else "-"
                launch(["pactl", "set-sink-volume", SINK, f"{sign}{percent}%"])
            self.ui.turn_knob(value)
            return
        now = time.monotonic()
        held = now - self.last_seen.get(msg, 0) < 0.35
        self.last_seen[msg] = now
        if held:
            return
        if msg == "M":
            self.run({"type": "media", "key": "Mute"})
        elif not self.paused and msg.isdigit() and int(msg) in self.ui.keys:
            self.ui.flash(int(msg))
            self.run(self.config["buttons"].get(msg, {}))

if __name__ == "__main__":
    app = QApplication(sys.argv)
    startup = "--startup" in sys.argv
    name = f"MacroPad-{os.getuid()}"

    socket = QLocalSocket()
    socket.connectToServer(name)
    if socket.waitForConnected(300):
        if not startup:
            socket.write(b"show")
            socket.waitForBytesWritten(300)
        sys.exit(0)
    QLocalServer.removeServer(name)
    server = QLocalServer()
    server.listen(name)

    app.setDesktopFileName("macropad")
    logo = load_logo()
    write_entry(ENTRY)
    if GNOME:
        launch(["gnome-extensions", "enable", "appindicatorsupport@rgcjonas.gmail.com"])
    app.setWindowIcon(logo)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE + "QDialog, QMenu { background: #171B21; } QMenu::item:selected { background: #16384A; }")
    app.setQuitOnLastWindowClosed(False)
    pad = MacroPad(logo)

    def on_connection():
        client = server.nextPendingConnection()
        client.readyRead.connect(pad.show)

    server.newConnection.connect(on_connection)
    app.commitDataRequest.connect(lambda _: setattr(pad, "quitting", True))
    if startup and pad.settings["start_minimised"]:
        QTimer.singleShot(8000, pad.check_tray)
    else:
        pad.show()
    sys.exit(app.exec())
