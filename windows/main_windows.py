import configparser, ctypes, json, os, subprocess, sys, time, webbrowser, winreg
from ctypes import wintypes
from pathlib import Path

import serial
from serial.tools import list_ports
from pynput.keyboard import Controller, Key
from PySide6.QtCore import Qt, QTimer, QObject, QEvent
from PySide6.QtGui import QIcon, QImage, QPixmap, QPainter, QPainterPath, QColor
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import *

from ui import MacroPadUI, STYLE

LOCAL, ROAMING = Path(os.environ["LOCALAPPDATA"]), Path(os.environ["APPDATA"])
CONFIG = ROAMING / "MacroPad" / "config.json"
LOGO = Path(__file__).resolve().parent.parent / "MacroPad.png"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
USB_IDS = {0x1A86, 0x0403, 0x2341, 0x2A03}  # CH340, FTDI, Arduino
DEFAULTS = {"start_minimised": True, "close_to_tray": True, "auto_connect": True,
            "knob_step": 1, "notifications": False}
keyboard = Controller()
MEDIA = {"Play / Pause": Key.media_play_pause, "Next track": Key.media_next,
         "Previous track": Key.media_previous, "Mute": Key.media_volume_mute,
         "Volume up": Key.media_volume_up, "Volume down": Key.media_volume_down}

def tap(key):
    keyboard.press(key)
    keyboard.release(key)

def load_logo():
    """Loads MacroPad.png and crops its margin. Draws the logo if the file is missing."""
    here = Path(__file__).resolve().parent
    img = QImage()
    for path in (here / "MacroPad.png", here.parent / "MacroPad.png", LOGO):
        if img.load(str(path)):
            break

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
        print(f"Logo not found, using a drawn one. Put MacroPad.png in: {here.parent}")
        p.fillRect(0, 0, 256, 256, QColor("#171B21"))
        p.setPen(Qt.NoPen)
        for x, y, color in ((36, 36, "#38BDF8"), (140, 36, "#2A323D"), (36, 140, "#2A323D")):
            p.setBrush(QColor(color))
            p.drawRoundedRect(x, y, 80, 80, 14, 14)
        p.setBrush(QColor("#2A323D"))
        p.drawEllipse(140, 140, 80, 80)
        p.fillRect(176, 148, 8, 24, QColor("#38BDF8"))
    p.end()
    return QIcon(QPixmap.fromImage(out))

# ---------- start with Windows ----------
def startup_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, "MacroPad")
        return True
    except OSError:
        return False

def set_startup(enabled):
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            if getattr(sys, "frozen", False):   # running as a built exe
                command = f'"{sys.executable}"'
            else:                               # running as a script
                command = f'"{pythonw}" "{Path(__file__).resolve()}"'
            winreg.SetValueEx(key, "MacroPad", 0, winreg.REG_SZ, command)
        elif startup_enabled():
            winreg.DeleteValue(key, "MacroPad")

# ---------- browsers, apps and icons ----------
def find_exe(exe, fallback):
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            path = winreg.QueryValue(
                root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}").strip('"')
            if os.path.isfile(path):
                return path
        except OSError:
            pass
    for base in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        path = os.path.join(os.environ.get(base, ""), fallback)
        if os.path.isfile(path):
            return path

def installed_browsers():
    known = {
        "Chrome": ("chrome.exe", r"Google\Chrome\Application\chrome.exe", LOCAL / "Google/Chrome/User Data"),
        "Edge": ("msedge.exe", r"Microsoft\Edge\Application\msedge.exe", LOCAL / "Microsoft/Edge/User Data"),
        "Brave": ("brave.exe", r"BraveSoftware\Brave-Browser\Application\brave.exe",
                  LOCAL / "BraveSoftware/Brave-Browser/User Data"),
        "Firefox": ("firefox.exe", r"Mozilla Firefox\firefox.exe", ROAMING / "Mozilla/Firefox"),
    }
    return {name: (find_exe(exe, fallback), data)
            for name, (exe, fallback, data) in known.items() if find_exe(exe, fallback)}

class SHFILEINFO(ctypes.Structure):
    _fields_ = [("hIcon", wintypes.HICON), ("iIcon", ctypes.c_int), ("attr", wintypes.DWORD),
                ("name", wintypes.WCHAR * 260), ("type", wintypes.WCHAR * 80)]

shell32 = ctypes.windll.shell32
shell32.SHParseDisplayName.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_void_p), wintypes.ULONG, ctypes.c_void_p]
shell32.SHGetFileInfoW.argtypes = [ctypes.c_void_p, wintypes.DWORD,
    ctypes.POINTER(SHFILEINFO), wintypes.UINT, wintypes.UINT]
ctypes.windll.user32.DestroyIcon.argtypes = [wintypes.HICON]
ctypes.windll.ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]

def app_icon(app_id):
    pidl, info = ctypes.c_void_p(), SHFILEINFO()
    if shell32.SHParseDisplayName("shell:AppsFolder\\" + app_id, None, ctypes.byref(pidl), 0, None):
        return QIcon()
    shell32.SHGetFileInfoW(pidl, 0, ctypes.byref(info), ctypes.sizeof(info), 0x100 | 0x8)
    ctypes.windll.ole32.CoTaskMemFree(pidl)
    if not info.hIcon:
        return QIcon()
    icon = QIcon(QPixmap.fromImage(QImage.fromHICON(info.hIcon)))
    ctypes.windll.user32.DestroyIcon(info.hIcon)
    return icon

def installed_apps():
    cmd = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"
    out = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True,
                         encoding="utf-8", creationflags=subprocess.CREATE_NO_WINDOW).stdout
    apps = json.loads(out or "[]")
    apps = [apps] if isinstance(apps, dict) else apps
    return [(a["Name"], a["AppID"], app_icon(a["AppID"]))
            for a in sorted(apps, key=lambda a: a["Name"].lower())]

# ---------- the app ----------
class MacroPad(QObject):
    def __init__(self, logo):
        super().__init__()
        try:
            self.config = json.loads(CONFIG.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.config = {"port": "", "buttons": {}}
        self.settings = {**DEFAULTS, **self.config.get("settings", {})}
        self.config["settings"] = self.settings
        self.browsers = installed_browsers()
        self.ser, self.buffer = None, b""
        self.wanted = self.settings["auto_connect"]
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

        # logo and settings button in the header
        header = self.ui.findChild(QFrame, "header").layout()
        mark = QLabel()
        mark.setPixmap(logo.pixmap(28, 28))
        header.insertWidget(0, mark)
        gear = QPushButton("Settings")
        gear.clicked.connect(self.open_settings)
        header.addWidget(gear)

        # tray
        self.tray = QSystemTrayIcon(logo, self)
        self.tray.setToolTip("MacroPad")
        self.menu = QMenu()
        self.menu.addAction("Open", self.show)
        pause = self.menu.addAction("Pause buttons")
        pause.setCheckable(True)
        pause.toggled.connect(lambda on: setattr(self, "paused", on))
        self.menu.addAction("Quit", self.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(
            lambda reason: reason == QSystemTrayIcon.DoubleClick and self.show())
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

    # ----- window and tray -----
    def show(self):
        self.ui.showNormal()
        self.ui.raise_()
        self.ui.activateWindow()

    def quit(self):
        self.quitting = True
        self.tray.hide()
        QApplication.quit()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Close and not self.quitting:
            if self.settings["close_to_tray"]:
                self.ui.hide()
                event.ignore()
                return True
            QTimer.singleShot(0, self.quit)
        return False

    def open_settings(self):
        dialog = QDialog(self.ui)
        dialog.setWindowTitle("Settings")
        form = QFormLayout(dialog)
        boxes = {}
        labels = {"startup": "Start with Windows", "start_minimised": "Start minimised to tray",
                  "close_to_tray": "Close to tray", "auto_connect": "Auto-connect to the Nano",
                  "notifications": "Notify when the Nano disconnects"}
        for name, text in labels.items():
            boxes[name] = QCheckBox(text)
            boxes[name].setChecked(startup_enabled() if name == "startup" else self.settings[name])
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
        self.settings.update({name: box.isChecked() for name, box in boxes.items()})
        self.settings["knob_step"] = step.value()
        self.wanted = self.wanted or self.settings["auto_connect"]
        self.write_config()

    # ----- actions -----
    def profiles(self, browser):
        if browser not in self.browsers:
            return []
        data = self.browsers[browser][1]
        try:
            if browser == "Firefox":
                ini = configparser.ConfigParser(interpolation=None)
                ini.read(data / "profiles.ini", encoding="utf-8")
                return [(ini[s]["Name"],) * 2 for s in ini.sections() if s.startswith("Profile")]
            state = json.loads((data / "Local State").read_text(encoding="utf-8"))
            return [(info.get("name", folder), folder)
                    for folder, info in state["profile"]["info_cache"].items()]
        except (OSError, KeyError, ValueError):
            return []

    def run(self, a):
        try:
            if a.get("type") == "app":
                os.startfile("shell:AppsFolder\\" + a["id"])
            elif a.get("type") == "media":
                tap(MEDIA[a["key"]])
            elif a.get("type") == "web":
                if a["browser"] not in self.browsers:
                    webbrowser.open(a["url"])
                else:
                    args = [self.browsers[a["browser"]][0]]
                    if a["profile"]:
                        args += (["-P", a["profile"]] if a["browser"] == "Firefox"
                                 else [f"--profile-directory={a['profile']}"])
                    subprocess.Popen(args + [a["url"]])
            return True
        except Exception as e:
            self.ui.show_message(f"Could not run: {e}", True)
            return False

    def test(self, action):
        if self.run(action):
            self.ui.show_message("Test sent")

    def write_config(self):
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        CONFIG.write_text(json.dumps(self.config, indent=2), encoding="utf-8")

    def save(self, number, action):
        self.config["buttons"][str(number)] = action
        self.write_config()
        self.ui.set_buttons(self.config["buttons"])
        self.ui.show_message(f"Button {number} saved")

    # ----- serial -----
    def refresh_ports(self):
        ports = [(p.device, f"{p.device} - {p.description}") for p in list_ports.comports()]
        self.ui.set_ports(ports, self.config["port"])

    def find_port(self):
        ports = list(list_ports.comports())
        if any(p.device == self.config["port"] for p in ports):
            return self.config["port"]
        return next((p.device for p in ports if p.vid in USB_IDS), "")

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
        port = self.find_port() if self.settings["auto_connect"] else self.config["port"]
        if not port:
            return
        try:
            self.ser = serial.Serial(port, 9600, timeout=0)
        except serial.SerialException:
            return self.ui.set_status("Searching")
        self.buffer, self.counter = b"", 0
        if port != self.config["port"]:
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
            for _ in range(min(abs(step), 10) * self.settings["knob_step"]):
                tap(Key.media_volume_up if step > 0 else Key.media_volume_down)
            self.ui.turn_knob(value)
            return
        now = time.monotonic()
        held = now - self.last_seen.get(msg, 0) < 0.35
        self.last_seen[msg] = now
        if held:
            return
        if msg == "M":
            tap(Key.media_volume_mute)
        elif not self.paused and msg.isdigit() and int(msg) in self.ui.keys:
            self.ui.flash(int(msg))
            self.run(self.config["buttons"].get(msg, {}))

if __name__ == "__main__":
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MacroPad")
    app = QApplication(sys.argv)

    # only one copy: tell the running one to show itself
    socket = QLocalSocket()
    socket.connectToServer("MacroPad")
    if socket.waitForConnected(300):
        sys.exit(0)
    server = QLocalServer()
    server.listen("MacroPad")

    logo = load_logo()
    app.setWindowIcon(logo)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE + "QDialog, QMenu { background: #171B21; } QMenu::item:selected { background: #16384A; }")
    app.setQuitOnLastWindowClosed(False)
    pad = MacroPad(logo)
    server.newConnection.connect(pad.show)
    app.commitDataRequest.connect(lambda _: setattr(pad, "quitting", True))
    if not pad.settings["start_minimised"]:
        pad.show()
    sys.exit(app.exec())
