import configparser, ctypes, json, os, subprocess, sys, time, webbrowser, winreg
from ctypes import wintypes
from pathlib import Path

import serial
from serial.tools import list_ports
from pynput.keyboard import Controller, Key
from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import QApplication

from ui import MacroPadUI, STYLE

LOCAL, ROAMING = Path(os.environ["LOCALAPPDATA"]), Path(os.environ["APPDATA"])
CONFIG = ROAMING / "MacroPad" / "config.json"
keyboard = Controller()
MEDIA = {"Play / Pause": Key.media_play_pause, "Next track": Key.media_next,
         "Previous track": Key.media_previous, "Mute": Key.media_volume_mute,
         "Volume up": Key.media_volume_up, "Volume down": Key.media_volume_down}

def tap(key):
    keyboard.press(key)
    keyboard.release(key)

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

class MacroPad:
    def __init__(self):
        try:
            self.config = json.loads(CONFIG.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.config = {"port": "", "buttons": {}}
        self.browsers = installed_browsers()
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

    def refresh_ports(self):
        ports = [(p.device, f"{p.device} - {p.description}") for p in list_ports.comports()]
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
        except serial.SerialException:
            self.ui.set_status("Searching")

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
