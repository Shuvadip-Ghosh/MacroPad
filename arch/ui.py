# pip install pyserial pynput PySide6

from urllib.parse import urlparse
from PySide6.QtCore import Qt, QSize, QTimer, QByteArray, QUrl, QPointF, Signal
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QPen
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PySide6.QtWidgets import *

ACCENT, TEXT, MUTED, DARK = "#38BDF8", "#E6EAF0", "#8B95A5", "#0F1216"
KINDS = [("Nothing", "none", None), ("Website", "web", "web"),
         ("App", "app", "app"), ("Media control", "media", "media")]

PATHS = {
    "none": '<circle cx="12" cy="12" r="9"/><path d="M6 6l12 12"/>',
    "web": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>',
    "app": '<path d="M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z"/>',
    "media": '<path d="M9 18V5l10-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="16" cy="16" r="3"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "Play / Pause": '<path d="M5 5l9 7-9 7zM17 5v14M21 5v14"/>',
    "Next track": '<path d="M5 5l10 7-10 7zM19 5v14"/>',
    "Previous track": '<path d="M19 5L9 12l10 7zM5 5v14"/>',
    "Mute": '<path d="M11 5L6 9H3v6h3l5 4zM16 9l5 6M21 9l-5 6"/>',
    "Volume up": '<path d="M11 5L6 9H3v6h3l5 4zM15 9c2 2 2 4 0 6M18 6c4 4 4 8 0 12"/>',
    "Volume down": '<path d="M11 5L6 9H3v6h3l5 4zM15 9c2 2 2 4 0 6"/>',
    "refresh": '<path d="M20 11a8 8 0 10-2 6M20 4v7h-7"/>',
    "usb": '<path d="M12 3v15M9 6l3-3 3 3M12 14l-5-3V8M12 12l5-3V7"/><circle cx="12" cy="20" r="2"/>',
    "test": '<circle cx="12" cy="12" r="9"/><path d="M10 8l6 4-6 4z"/>',
    "save": '<path d="M5 3h12l4 4v14H3V3zM7 3v6h9M7 21v-7h10v7"/>',
}

STYLE = """
* { font-family: Inter, 'Segoe UI', 'Noto Sans'; font-size: 13px; color: #E6EAF0; }
QMainWindow, #root { background: #0F1216; }
#header, #deck, #editor { background: #171B21; border: 1px solid #2A323D; border-radius: 10px; }
#title { font-family: 'Space Grotesk', 'Segoe UI', 'Noto Sans'; font-size: 16px; font-weight: bold; }
QPushButton, QComboBox, QLineEdit { background: #1F252E; border: 1px solid #2A323D;
    border-radius: 6px; min-height: 32px; padding: 0 10px; }
QPushButton:hover, QToolButton:hover, QPushButton:focus { border-color: #38BDF8; }
QComboBox QAbstractItemView { background: #1F252E; selection-background-color: #16384A; }
#primary { background: #38BDF8; color: #0F1216; font-weight: bold; }
#kind { text-align: left; }
#kind:checked { background: #132B3A; border-color: #38BDF8; color: #38BDF8; }
QToolButton { background: #1F252E; border: 1px solid #2A323D; border-radius: 8px; padding-top: 12px; }
QToolButton[empty="true"] { background: #14181E; border-style: dashed; color: #8B95A5; }
QToolButton:checked { background: #132B3A; border: 2px solid #38BDF8; }
#number { font-size: 10px; color: #8B95A5; background: transparent; }
QListWidget { background: #14181E; border: 1px solid #2A323D; border-radius: 8px; }
QListWidget::item { border: 1px solid transparent; border-radius: 6px; padding: 4px; }
QListWidget::item:selected { background: #132B3A; border-color: #38BDF8; }
"""

def svg(name, color=TEXT):
    data = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
            f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{PATHS[name]}</svg>')
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(data.encode())).render(painter)
    painter.end()
    return QIcon(pixmap)

class Knob(QWidget):
    angle = 0

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(self.width() / 2, self.height() / 2)
        p.setPen(QPen(QColor("#3A4455"), 4))
        p.drawEllipse(QPointF(0, 0), 30, 30)
        p.rotate(self.angle)
        p.setPen(QPen(QColor(ACCENT), 5, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(0, -22, 0, -8)

class MacroPadUI(QMainWindow):
    test_requested = Signal(dict)
    save_requested = Signal(int, dict)
    connect_requested = Signal(str)
    refresh_requested = Signal()

    def __init__(self, apps, browsers, get_profiles, media_names, icon_dir, count=14):
        """apps: [(name, id, QIcon)], get_profiles(browser) -> [(label, value)]"""
        super().__init__()
        self.setWindowTitle("MacroPad Configurator")
        self.resize(920, 660)
        self.get_profiles, self.icon_dir = get_profiles, icon_dir
        self.actions_by_key, self.app_icons, self.pending = {}, {}, set()
        self.net = QNetworkAccessManager(self)
        icon_dir.mkdir(parents=True, exist_ok=True)

        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        main = QVBoxLayout(root)

        header, row = self.panel("header", QHBoxLayout)
        self.ports, self.status = QComboBox(), QLabel()
        self.ports.setMinimumWidth(230)
        row.addWidget(QLabel("MacroPad", objectName="title"))
        row.addWidget(self.status)
        row.addStretch()
        row.addWidget(self.ports)
        row.addWidget(self.button("Refresh", "refresh", self.refresh_requested.emit))
        row.addWidget(self.button("Connect", "usb", lambda: self.connect_requested.emit(
            self.ports.currentData() or ""), primary=True))
        main.addWidget(header)

        deck, grid = self.panel("deck", QGridLayout)
        self.group, self.keys = QButtonGroup(self), {}
        for i in range(1, count + 1):
            b = QToolButton()
            b.setCheckable(True)
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setIconSize(QSize(22, 22))
            b.setMinimumSize(82, 76)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            QLabel(f"{i:02}", b, objectName="number").move(8, 5)
            self.group.addButton(b, i)
            self.keys[i] = b
            grid.addWidget(b, (i - 1) // 7, (i - 1) % 7)
        self.knob = Knob()
        self.knob.setFixedSize(100, 90)
        box = QVBoxLayout()
        box.addWidget(self.knob, alignment=Qt.AlignCenter)
        box.addWidget(QLabel("Turn: volume\nPress: mute", alignment=Qt.AlignCenter))
        grid.addLayout(box, 0, 7, 2, 1)
        main.addWidget(deck)

        editor, body = self.panel("editor", QHBoxLayout)
        left = QVBoxLayout()
        self.heading = QLabel(objectName="title")
        left.addWidget(self.heading)
        self.kinds = QButtonGroup(self)
        for n, (text, icon, _) in enumerate(KINDS):
            b = self.button(text, icon)
            b.setObjectName("kind")
            b.setCheckable(True)
            b.setMinimumWidth(220)
            self.kinds.addButton(b, n)
            left.addWidget(b)
        left.addStretch()
        body.addLayout(left)

        right = QVBoxLayout()
        self.pages = QStackedWidget()
        self.pages.addWidget(QLabel("This button does nothing.", alignment=Qt.AlignCenter))

        web = QWidget()
        self.form = QFormLayout(web)
        self.url, self.browser, self.profile = QLineEdit(), QComboBox(), QComboBox()
        self.url.setPlaceholderText("github.com")
        self.browser.addItems(["Default browser", *browsers])
        for label, widget in (("URL", self.url), ("Browser", self.browser), ("Profile", self.profile)):
            self.form.addRow(label, widget)
        self.pages.addWidget(web)

        app_page = QWidget()
        box = QVBoxLayout(app_page)
        self.search, self.apps = QLineEdit(), QListWidget()
        self.search.setPlaceholderText("Search installed apps...")
        self.apps.setFlow(QListView.LeftToRight)
        self.apps.setWrapping(True)
        self.apps.setResizeMode(QListView.Adjust)
        self.apps.setIconSize(QSize(28, 28))
        for name, app_id, icon in apps:
            self.app_icons[app_id] = icon if not icon.isNull() else svg("app")
            item = QListWidgetItem(self.app_icons[app_id], name)
            item.setData(Qt.UserRole, app_id)
            item.setSizeHint(QSize(270, 46))
            item.setToolTip(name)
            self.apps.addItem(item)
        box.addWidget(self.search)
        box.addWidget(self.apps)
        self.pages.addWidget(app_page)

        holder = QWidget()
        self.media = QComboBox()
        for name in media_names:
            self.media.addItem(svg(name), name)
        QVBoxLayout(holder).addWidget(self.media, alignment=Qt.AlignTop)
        self.pages.addWidget(holder)
        right.addWidget(self.pages)

        footer = QHBoxLayout()
        self.message = QLabel()
        footer.addWidget(self.message, 1)
        footer.addWidget(self.button("Test", "test", self.on_test))
        footer.addWidget(self.button("Save", "save", self.on_save, primary=True))
        right.addLayout(footer)
        body.addLayout(right, 1)
        main.addWidget(editor, 1)

        self.kinds.idClicked.connect(self.pages.setCurrentIndex)
        self.browser.currentTextChanged.connect(self.load_profiles)
        self.search.textChanged.connect(self.filter_apps)
        self.group.idClicked.connect(self.load_editor)
        self.keys[1].setChecked(True)
        self.load_profiles(self.browser.currentText())

    # building blocks
    def panel(self, name, layout_type):
        frame = QFrame(objectName=name)
        return frame, layout_type(frame)

    def button(self, text, icon, slot=None, primary=False):
        b = QPushButton(text)
        b.setIcon(svg(icon, DARK if primary else TEXT))
        if primary:
            b.setObjectName("primary")
        if slot:
            b.clicked.connect(lambda _=False: slot())
        return b

    # editor
    def load_profiles(self, browser):
        self.profile.clear()
        for label, value in self.get_profiles(browser):
            self.profile.addItem(label, value)
        self.form.setRowVisible(self.profile, self.profile.count() > 0)

    def filter_apps(self, text):
        for i in range(self.apps.count()):
            item = self.apps.item(i)
            item.setHidden(text.lower() not in item.text().lower())

    def load_editor(self, number):
        a = self.actions_by_key.get(str(number), {})
        index = next(n for n, k in enumerate(KINDS) if k[2] == a.get("type"))
        self.kinds.button(index).setChecked(True)
        self.pages.setCurrentIndex(index)
        self.heading.setText(f"Button {number:02}")
        self.url.setText(a.get("url", ""))
        self.browser.setCurrentIndex(max(0, self.browser.findText(a.get("browser", ""))))
        self.profile.setCurrentIndex(max(0, self.profile.findData(a.get("profile"))))
        self.search.clear()
        self.apps.setCurrentRow(-1)
        for i in range(self.apps.count()):
            if self.apps.item(i).data(Qt.UserRole) == a.get("id"):
                self.apps.setCurrentRow(i)
        self.media.setCurrentText(a.get("key", "Play / Pause"))
        self.message.clear()

    def read_editor(self):
        kind = KINDS[self.kinds.checkedId()][2]
        url, item = self.url.text().strip(), self.apps.currentItem()
        if kind == "web" and url:
            return {"type": kind, "url": url if "://" in url else "https://" + url,
                    "browser": self.browser.currentText(), "profile": self.profile.currentData()}
        if kind == "app" and item:
            return {"type": kind, "name": item.text(), "id": item.data(Qt.UserRole)}
        if kind == "media":
            return {"type": kind, "key": self.media.currentText()}
        return {}

    def on_test(self):
        action = self.read_editor()
        if not action:
            return self.show_message("Enter a URL, app or control first", True)
        self.message.clear()
        self.test_requested.emit(action)

    def on_save(self):
        action = self.read_editor()
        if self.kinds.checkedId() and not action:
            return self.show_message("Enter a URL or select an app first", True)
        self.save_requested.emit(self.group.checkedId(), action)

    # called by the main file
    def set_buttons(self, actions):
        first = not self.heading.text()
        self.actions_by_key = actions
        for i in self.keys:
            self.draw_key(i)
        if first:
            self.load_editor(1)

    def set_ports(self, ports, selected):
        self.ports.clear()
        for device, label in ports:
            self.ports.addItem(label, device)
        self.ports.setCurrentIndex(max(0, self.ports.findData(selected)))

    def set_status(self, state):
        color = {"Connected": "#22C55E", "Searching": "#FBBF24"}.get(state, MUTED)
        self.status.setText(f"● {state}")
        self.status.setStyleSheet(f"color: {color};")

    def show_message(self, text, error=False):
        self.message.setText(text)
        self.message.setStyleSheet(f"color: {'#F87171' if error else '#22C55E'};")

    def flash(self, number):
        key = self.keys[number]
        key.setStyleSheet(f"background: {ACCENT}; color: {DARK};")
        QTimer.singleShot(250, lambda: key.setStyleSheet(""))

    def turn_knob(self, position):
        self.knob.angle = position * 12 % 360
        self.knob.update()

    # logos
    def site_icon(self, url):
        host = urlparse(url).hostname or ""
        path = self.icon_dir / f"{host}.png"
        if path.exists():
            return QIcon(str(path))
        if host and host not in self.pending:
            self.pending.add(host)
            reply = self.net.get(QNetworkRequest(QUrl(
                f"https://www.google.com/s2/favicons?domain={host}&sz=64")))
            reply.finished.connect(lambda: self.icon_ready(reply, path))
        return svg("web")

    def icon_ready(self, reply, path):
        pixmap = QPixmap()
        if pixmap.loadFromData(reply.readAll()):
            pixmap.save(str(path), "PNG")
            self.set_buttons(self.actions_by_key)
        reply.deleteLater()

    def draw_key(self, i):
        a, key = self.actions_by_key.get(str(i), {}), self.keys[i]
        kind = a.get("type")
        if kind == "web":
            host = (urlparse(a["url"]).hostname or "Website").removeprefix("www.")
            text, icon = host.split(".")[0].title(), self.site_icon(a["url"])
        elif kind == "app":
            text, icon = a["name"], self.app_icons.get(a["id"], svg("app"))
        elif kind == "media":
            text, icon = a["key"], svg(a["key"])
        else:
            text, icon = "Empty", svg("plus", MUTED)
        key.setText(text[:11])
        key.setIcon(icon)
        key.setProperty("empty", not kind)
        key.style().unpolish(key)
        key.style().polish(key)

