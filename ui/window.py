"""Головне вікно TTVAISE: бічна навігація, шапка зі статусом, банер із проблемами та сторінки."""
import os
from datetime import datetime

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow, QPushButton,
                               QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

from paths import APP_DIR

from .pages import AvatarPage, BrainPage, Page, SANDBOX_USER, StreamPage, VoicePage, not_configured
from .pages2 import FeedPage, SettingsPage
from .streamers import StreamersPage
from .widgets import button, label, repolish, set_cls

ASSETS = os.path.join(APP_DIR, "ui", "assets")
PAGES = [
    ("stream", "Ефір", "57411", "Керування ефіром", "Запуск, підключення чатів і перегляд аватара", StreamPage),
    ("streamers", "Стрімери", "streamers", "Стрімери", "Кілька персонажів і швидке перемикання між ними", StreamersPage),
    ("avatar", "Аватар", "53817", "Аватар", "Скіни й перевірка емоцій", AvatarPage),
    ("brain", "AI-мозок", "c020d", "Налаштування AI-мозку", "Характер, тема ефіру та пробний чат", BrainPage),
    ("voice", "Голос", "4bbe0", "Голос стрімера", "Вибір голосу, темп, гучність і швидкість відповіді", VoicePage),
    ("feed", "Стрічка", "06dcb", "Стрічка подій", "Чат, подарунки та відповіді в реальному часі", FeedPage),
    ("settings", "Налаштування", "6278f", "Налаштування", "Ключі, модель ШІ, команди чату й модерація", SettingsPage),
]
Page.on_show = lambda self: self.refresh()          # типова поведінка при відкритті сторінки


class State:
    def __init__(self):
        self.status, self.settings, self.secrets, self.info, self.stats = {}, {}, {}, {}, {}
        self.skins, self.personas, self.emotions, self.feed = [], [], [], []
        self.streamers = {"active": "", "items": [], "max": 20}      # профілі стрімерів (streamers.json)
        self.unread = 0
        self.online = True
        self.speaking = False


def tinted_icon(asset, color, size=20):
    pm = QPixmap(os.path.join(ASSETS, asset + ".png"))
    if pm.isNull():
        return QIcon()
    pm = pm.scaled(size * 2, size * 2, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    out = QPixmap(pm.size())
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.drawPixmap(0, 0, pm)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(out.rect(), QColor(color))
    p.end()
    return QIcon(out)


class MainWindow(QMainWindow):
    def __init__(self, bridge):
        super().__init__()
        self.bridge = bridge
        self.state = State()
        self.previews = []
        self.setWindowTitle("TTVAISE")
        self.resize(1120, 780)
        self.setMinimumSize(900, 640)

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---------- бічна панель ----------
        side = QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(214)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(10, 18, 10, 12)
        sl.setSpacing(3)
        self.nav, self.nav_group, self.badges = {}, QButtonGroup(self), {}
        self.nav_group.setExclusive(True)
        for pid, name, asset, *_ in PAGES:
            b = QPushButton("  " + name)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setIconSize(QSize(20, 20))
            b.setIcon(tinted_icon(asset, "#9ca3af"))
            lay = QHBoxLayout(b)
            lay.setContentsMargins(0, 0, 10, 0)
            lay.addStretch(1)
            badge = QLabel("")
            badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            badge.setStyleSheet("color: #30d158; font-size: 11px; background: transparent;")
            lay.addWidget(badge)
            b.clicked.connect(lambda _=False, p=pid: self.go(p))
            self.nav_group.addButton(b)
            self.nav[pid], self.badges[pid] = b, badge
            sl.addWidget(b)
        sl.addStretch(1)
        brand = QLabel("TTVAISE")
        brand.setObjectName("brand")
        brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sl.addWidget(brand)
        outer.addWidget(side)

        # ---------- права частина ----------
        right = QVBoxLayout()
        right.setSpacing(0)
        head = QWidget()
        head.setObjectName("header")
        head.setFixedHeight(46)
        hl = QHBoxLayout(head)
        hl.setContentsMargins(20, 0, 20, 0)
        self.title = QLabel("")
        self.title.setObjectName("pagetitle")
        hl.addWidget(self.title)
        hl.addStretch(1)
        self.chip_streamer = label("", "chip")
        self.chip_air = label("ПАУЗА", "chip")
        self.chip_obs = label("OBS: ні", "chip")
        hl.addWidget(self.chip_streamer)
        hl.addWidget(self.chip_air)
        hl.addWidget(self.chip_obs)
        right.addWidget(head)

        self.banner = QFrame()
        self.banner.setObjectName("bannerbox")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(20, 7, 20, 7)
        self.banner_text = QLabel("")
        self.banner_text.setWordWrap(True)
        bl.addWidget(self.banner_text, 1)
        self.banner_btn = QPushButton("")
        self.banner_btn.setObjectName("bannerbtn")
        self.banner_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.banner_btn.clicked.connect(self._banner_action)
        bl.addWidget(self.banner_btn)
        self.banner.hide()
        self._banner_act = None
        right.addWidget(self.banner)

        self.stack = QStackedWidget()
        self.pages = {}
        for pid, _n, _a, _t, _s, factory in PAGES:
            page = factory(self)
            sa = QScrollArea()
            sa.setWidgetResizable(True)
            sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            sa.setWidget(page)
            self.stack.addWidget(sa)
            self.pages[pid] = page
        right.addWidget(self.stack, 1)
        outer.addLayout(right, 1)

        self.toast_lbl = QLabel("", root)
        self.toast_lbl.setObjectName("toast")
        self.toast_lbl.setWordWrap(True)
        self.toast_lbl.setMaximumWidth(360)
        self.toast_lbl.hide()
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self.toast_lbl.hide)

        # ---------- дані й підписки ----------
        self.page_id = "stream"
        self._load()
        self.bridge.message.connect(self.on_message)
        self.bridge.error.connect(lambda t: self.toast(t, True))
        self.bridge.stopped.connect(self.close)
        self.poll = QTimer(self)
        self.poll.setInterval(3000)
        self.poll.timeout.connect(self._poll)
        self.poll.start()
        self.go("stream")

    # ============================================================ дані
    def _load(self):
        st, call = self.state, self.bridge.call_sync
        try:
            st.status = call("GET", "/status")
            st.settings = call("GET", "/settings")
            st.info = call("GET", "/info")
            st.secrets = call("GET", "/secrets")
            st.skins = call("GET", "/skins")["skins"]
            st.personas = call("GET", "/personas")["personas"]
            st.emotions = call("GET", "/emotions")["emotions"]
            st.streamers = call("GET", "/streamers")
            st.stats = call("GET", "/stats")
            recent = call("GET", "/recent").get("items", [])
        except Exception as ex:                    # noqa: BLE001
            st.online = False
            self.toast(f"Не вдалося отримати дані двигуна: {ex}", True)
            recent = []
        for i in recent:
            self.feed_add("gift" if i.get("kind") == "GIFT" else "chat", i.get("user") or "Глядач", i.get("text") or "", "—")
            if i.get("answer"):
                self.feed_add("ai", "Стрімер", i["answer"], "—")
        st.unread = 0
        for page in self.pages.values():
            page.on_loaded()

    def reload_state(self):
        """Після перемикання стрімера: заново читає налаштування й оновлює поля на всіх сторінках."""
        st, call = self.state, self.bridge.call_sync
        try:
            st.status = call("GET", "/status")
            st.settings = call("GET", "/settings")
            st.emotions = call("GET", "/emotions")["emotions"]
            st.streamers = call("GET", "/streamers")
        except Exception as ex:                    # noqa: BLE001
            self.toast(f"Не вдалося оновити дані: {ex}", True)
            return
        for page in self.pages.values():
            page.on_loaded()
        self.refresh_all()

    def reload_skins(self):
        """Після завантаження чи видалення скіна: оновлює список скінів, поточний скін і його емоції."""
        st = self.state

        def emotions(p):
            st.emotions[:] = p.get("emotions", [])
            self.refresh_all()

        def skins(p):
            st.skins = p["skins"]
            self.get("/emotions", done=emotions)

        self.get("/status", done=lambda s: (st.status.update(s), self.get("/skins", done=skins)))

    def _poll(self):
        def ok(stats):
            self.state.stats = stats
            self.state.status["uptime_seconds"] = stats.get("uptime_seconds", 0)
            self.state.online = True
            self.refresh_all()

        def bad(_t):
            self.state.online = False
            self.refresh_all()

        self.bridge.get("/stats", done=ok, fail=bad)
        self.bridge.get("/status", done=lambda s: (self.state.status.update(s), self.refresh_all()), fail=bad)

    # ============================================================ API для сторінок (ctx)
    def get(self, route, done=None):
        self.bridge.get(route, done=done)

    def post(self, route, data=None, ok=None, then=None, fail=None):
        def done(payload):
            if ok:
                self.toast(ok)
            if then:
                then(payload)

        self.bridge.post(route, data or {}, done=done, fail=fail)

    def save(self, patch, ok=None, then=None):
        def done(settings):
            self.state.settings = settings
            self.refresh_all()
            if ok:
                self.toast(ok)
            if then:
                then()

        self.bridge.post("/settings", patch, done=done)

    def toast(self, text, err=False):
        self.toast_lbl.setText(text)
        self.toast_lbl.setProperty("err", bool(err))
        repolish(self.toast_lbl)
        self._place_toast()
        self.toast_lbl.show()
        self.toast_lbl.raise_()
        self._toast_timer.start(min(12000, 3000 + 45 * len(text)))      # довге повідомлення читається довше

    def _place_toast(self):
        self.toast_lbl.adjustSize()
        root = self.centralWidget()
        self.toast_lbl.move(max(0, root.width() - self.toast_lbl.width() - 18), max(0, root.height() - self.toast_lbl.height() - 18))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.toast_lbl.isVisible():
            self._place_toast()

    def copy_text(self, text):
        QApplication.clipboard().setText(text)

    def register_preview(self, widget):
        self.previews.append(widget)

    def restart_app(self):
        self.post("/restart", {}, ok="Перезапускаю програму…")

    # ============================================================ навігація й відображення
    def go(self, pid):
        self.page_id = pid
        idx = [p[0] for p in PAGES].index(pid)
        self.stack.setCurrentIndex(idx)
        if pid == "feed":
            self.state.unread = 0
        self.pages[pid].on_show()
        self.refresh_all()

    def refresh_all(self):
        st = self.state
        meta = next(p for p in PAGES if p[0] == self.page_id)
        self.title.setText(meta[3])
        for pid, name, asset, *_ in PAGES:
            on = pid == self.page_id
            self.nav[pid].setChecked(on)
            self.nav[pid].setIcon(tinted_icon(asset, "#ffffff" if on else "#9ca3af"))
        live = st.online and st.status.get("paused") is False
        self.chip_air.setText("НЕМАЄ ЗВ'ЯЗКУ" if not st.online else "В ЕФІРІ" if live else "ПАУЗА")
        self.chip_air.setProperty("live", "true" if live else "false")
        name = st.status.get("streamer") or next((i["name"] for i in st.streamers["items"] if i["active"]), "")
        self.chip_streamer.setText(f"Стрімер: {name}" if name else "")
        self.chip_streamer.setVisible(bool(name))
        self.chip_obs.setText("OBS: так" if st.status.get("avatar_open") else "OBS: ні")
        self.chip_obs.setProperty("live", "ok" if st.status.get("avatar_open") else "false")
        repolish(self.chip_air)
        repolish(self.chip_obs)
        self.badges["stream"].setText("●" if live else "")
        self.badges["avatar"].setText(f"{len(st.skins)} скін." if st.skins else "")
        self.badges["feed"].setText(str(min(st.unread, 99)) + ("+" if st.unread > 99 else "") if st.unread else "")
        self._update_banner()
        self.pages[self.page_id].refresh()

    def _update_banner(self):
        st = self.state.status
        warn, act = [], None
        gem = st.get("provider") not in (None, "ollama")
        if not self.state.online:
            warn.append("Немає зв'язку з двигуном програми. Закрийте програму й запустіть її знову.")
        llm = st.get("llm")
        if llm == "down":
            warn.append("Gemini недоступний: перевірте інтернет." if gem else "Ollama недоступна: запустіть її, інакше стрімер не зможе відповідати.")
        elif llm == "nomodel":
            warn.append("Такої моделі немає в Gemini: змініть її в налаштуваннях." if gem else "Моделі немає в Ollama: виконайте ollama pull <назва>.")
            act = ("Відкрити налаштування", lambda: self.go("settings"))
        elif llm == "nokey":
            warn.append("Не задано ключ Gemini: вставте його в налаштуваннях.")
            act = ("Відкрити налаштування", lambda: self.go("settings"))
        elif llm == "badkey":
            warn.append("Ключ Gemini не підійшов: перевірте його в налаштуваннях.")
            act = ("Відкрити налаштування", lambda: self.go("settings"))
        for name, s in (st.get("listeners") or {}).items():
            if s.get("state") == "err" and not not_configured(s):
                warn.append(f"{name}: {s.get('message') or 'помилка підключення'}")
        restart = bool(st.get("restart_pending"))
        if restart:
            warn.append("Зміни моделі набудуть чинності після перезапуску.")
            act = ("Перезапустити", self.restart_app)
        if self.page_id == "settings" and not restart:
            act = None
        self.banner.setVisible(bool(warn))
        if not warn:
            return
        only_info = restart and len(warn) == 1
        self.banner.setProperty("level", "warn" if only_info else "err")
        repolish(self.banner)
        for w in self.banner.findChildren(QLabel):
            repolish(w)
        self.banner_text.setText(" ".join(warn))
        self._banner_act = act[1] if act else None
        self.banner_btn.setVisible(act is not None)
        if act:
            self.banner_btn.setText(act[0])

    def _banner_action(self):
        if self._banner_act:
            self._banner_act()

    # ============================================================ події двигуна
    def feed_add(self, kind, user, text, when=None):
        item = {"kind": kind, "user": user, "text": text, "time": when or datetime.now().strftime("%H:%M:%S")}
        self.state.feed.append(item)
        if len(self.state.feed) > 300:
            self.state.feed.pop(0)

    def on_message(self, m):
        t, st = m.get("type"), self.state
        shown = self.page_id == "feed"
        if t == "status":
            st.status.update({k: v for k, v in m.items() if k != "type"})
        elif t == "listener":
            st.status.setdefault("listeners", {})[m.get("name")] = {"state": m.get("state"), "message": m.get("message")}
            word = {"on": "підключено", "ing": "підключаюсь", "off": "вимкнено", "err": "помилка"}.get(m.get("state"), "")
            self.feed_add("system", m.get("name") or "?", word + (": " + m["message"] if m.get("message") else ""))
        elif t == "event":
            if m.get("kind") != "IDLE":
                self.feed_add("gift" if m.get("kind") == "GIFT" else "chat", m.get("user") or "Глядач", m.get("text") or "")
        elif t == "answer":
            self.feed_add("ai", "Стрімер", m.get("answer") or "")
        elif t == "voice":
            if m.get("state") == "playing":
                st.speaking = True
            elif m.get("state") in ("completed", "failed"):
                st.speaking = False
            for pv in self.previews:
                pv.set_talking(st.speaking)
            if m.get("state") == "failed" and m.get("reason") and m.get("reason") != "порожній текст":
                self.feed_add("system", "голос", "не вдалося озвучити: " + str(m["reason"]))
        elif t == "speak":
            for pv in self.previews:
                pv.set_emotion(m.get("emotion") or "neutral", 4000)
        elif t == "streamer":
            switched = m.get("active") != st.streamers.get("active")
            st.streamers = {k: v for k, v in m.items() if k != "type"}
            if switched:                           # інший стрімер: у нього інші скін, голос, характер і чати
                self.reload_state()
        if t in ("event", "answer", "listener") and not shown:
            st.unread += 1
        for page in self.pages.values():
            page.on_message(m)
        if t in ("status", "listener", "voice", "event", "answer"):
            self.refresh_all()
