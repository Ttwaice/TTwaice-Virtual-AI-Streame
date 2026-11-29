"""Невеликі повторно використовувані віджети: картка, перемикач, хвиля, перегляд аватара."""
import json
import os
import random

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout,
                               QWidget)

from paths import APP_DIR


def repolish(widget):
    """Після зміни dynamic property (variant, cls, level) Qt має заново застосувати стилі."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def label(text="", cls=None, wrap=False, selectable=False):
    lab = QLabel(text)
    if cls:
        lab.setProperty("cls", cls)
    lab.setWordWrap(wrap)
    if selectable:
        lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lab


def set_cls(lab, cls):
    lab.setProperty("cls", cls)
    repolish(lab)


def button(text, variant=None, checkable=False, slot=None):
    btn = QPushButton(text)
    if variant:
        btn.setProperty("variant", variant)
    btn.setCheckable(checkable)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if slot:
        btn.clicked.connect(lambda _=False: slot())
    return btn


def set_variant(btn, variant):
    btn.setProperty("variant", variant)
    repolish(btn)


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


class Card(QFrame):
    """Картка з заголовком (як .card у дизайні)."""

    def __init__(self, title="", action=None, padding=14):
        super().__init__()
        self.setObjectName("card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(padding, padding, padding, padding)
        self.lay.setSpacing(8)
        if title or action:
            row = QHBoxLayout()
            row.addWidget(label(title, "cardtitle"))
            row.addStretch(1)
            if action is not None:
                row.addWidget(action)
            self.lay.addLayout(row)
            line = QFrame()
            line.setFixedHeight(1)
            line.setStyleSheet("background: rgba(255,255,255,15); border: none;")
            self.lay.addWidget(line)

    def add(self, widget, stretch=0):
        self.lay.addWidget(widget, stretch)
        return widget

    def add_layout(self, layout, stretch=0):
        self.lay.addLayout(layout, stretch)
        return layout


class Toggle(QAbstractButton):
    """Перемикач 36×20 зі стилем з дизайну."""

    def __init__(self, on=False):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(bool(on))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(36, 20)

    def sizeHint(self):
        return QSize(36, 20)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#8d57ea" if self.isChecked() else "#39393f"))
        p.drawRoundedRect(QRectF(0, 0, 36, 20), 10, 10)
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(18 if self.isChecked() else 2, 2, 16, 16))


class Wave(QWidget):
    """Смужки «вихід звуку»: рухаються, поки стрімер говорить."""

    BARS = 18

    def __init__(self):
        super().__init__()
        self.setFixedHeight(48)
        self.active = False
        self.heights = [10] * self.BARS
        self.timer = QTimer(self)
        self.timer.setInterval(110)
        self.timer.timeout.connect(self._tick)

    def set_active(self, on):
        self.active = bool(on)
        if on:
            self.timer.start()
        else:
            self.timer.stop()
            self.heights = [10] * self.BARS
            self.update()

    def _tick(self):
        self.heights = [random.randint(10, 32) for _ in range(self.BARS)]
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 100))
        p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 4, 4)
        p.setBrush(QColor("#8d57ea" if self.active else "#404040"))
        gap, w = 4, 4
        total = self.BARS * w + (self.BARS - 1) * gap
        x = (self.width() - total) / 2
        for h in self.heights:
            p.drawRoundedRect(QRectF(x, (self.height() - h) / 2, w, h), 2, 2)
            x += w + gap


class AvatarPreview(QLabel):
    """Нативний перегляд аватара: кадр поточної емоції зі скіна, рот ворушиться, поки стрімер говорить.
    Це лише перегляд. Те, що йде в ефір, показує OBS через сторінку http://localhost:порт/."""

    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(1, 1)
        self.setStyleSheet("background: #0e0e11; border: 1px solid rgba(255,255,255,26); border-radius: 7px; color: #737373;")
        self.skin_name = ""
        self.data = {}
        self.emotion = "neutral"
        self.mouth_open = False
        self.talking = False
        self._cache = {}
        self._hold = QTimer(self)
        self._hold.setSingleShot(True)
        self._hold.timeout.connect(lambda: self.set_emotion("neutral"))
        self._timer = QTimer(self)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self._toggle_mouth)

    def sizeHint(self):
        return QSize(420, 360)

    def minimumSizeHint(self):
        return QSize(220, 200)

    # ---------- скін ----------
    def reload_skin(self):
        """Файли поточного скіна замінили: перечитати їх."""
        name, self.skin_name = self.skin_name, None
        self.set_skin(name)

    def set_skin(self, name):
        if not name or name == self.skin_name:
            return
        self.skin_name = name
        self._cache.clear()
        path = os.path.join(APP_DIR, "web", "skins", name, "skin.json")
        try:
            with open(path, encoding="utf-8") as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}
        self.emotion = "neutral"
        self._render()

    def set_emotion(self, name, hold_ms=0):
        self.emotion = name or "neutral"
        if hold_ms:
            self._hold.start(hold_ms)
        self._render()

    def set_talking(self, on):
        self.talking = bool(on)
        if on:
            self._timer.start()
        else:
            self._timer.stop()
            self.mouth_open = False
            self._render()

    def _toggle_mouth(self):
        self.mouth_open = not self.mouth_open
        self._render()

    # ---------- малювання ----------
    def _frame_file(self):
        if self.data.get("type") != "frames":
            return None
        emotions = self.data.get("emotions", {})
        name = self.data.get("aliases", {}).get(self.emotion, self.emotion)
        if name not in emotions:
            name = self.data.get("default") if self.data.get("default") in emotions else next(iter(emotions), None)
        if not name:
            return None
        frames = emotions[name]
        return frames.get("open" if self.mouth_open else "closed") or frames.get("closed")

    def _render(self):
        fname = self._frame_file()
        if not fname:
            self.setPixmap(QPixmap())
            self.setText("Перегляд недоступний для цього скіна.\nАватар в OBS працює як звичайно.")
            return
        path = os.path.join(APP_DIR, "web", "skins", self.skin_name, fname)
        pm = self._cache.get(path)
        if pm is None:
            pm = QPixmap(path)
            self._cache[path] = pm
        if pm.isNull():
            self.setPixmap(QPixmap())
            self.setText("Не вдалося відкрити кадр скіна")
            return
        self.setText("")
        self.setPixmap(pm.scaled(max(1, self.width() - 4), max(1, self.height() - 4),
                                 Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._render()


_THUMBS = {}


def forget_skin(skin_id):
    """Скін замінили чи видалили: мініатюри цього скіна треба зробити заново."""
    for key in [k for k in _THUMBS if k[0] == skin_id]:
        del _THUMBS[key]


def skin_thumb(skin_id, size=56):
    """Кругла мініатюра скіна (верх нейтрального кадру, де обличчя). None, якщо скін без кадрів."""
    key = (skin_id, size)
    if key in _THUMBS:
        return _THUMBS[key]
    result = None
    try:
        base = os.path.join(APP_DIR, "web", "skins", str(skin_id))
        with open(os.path.join(base, "skin.json"), encoding="utf-8") as f:
            data = json.load(f)
        emotions = data.get("emotions", {})
        name = data.get("default") if data.get("default") in emotions else next(iter(emotions), None)
        frames = emotions.get(name) if data.get("type") == "frames" and name else None
        fname = (frames or {}).get("closed") or (frames or {}).get("open")
        pm = QPixmap(os.path.join(base, fname)) if fname else QPixmap()
        if not pm.isNull():
            side = min(pm.width(), pm.height())
            pm = pm.copy((pm.width() - side) // 2, 0, side, side).scaled(
                size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            result = QPixmap(size, size)
            result.fill(Qt.GlobalColor.transparent)
            p = QPainter(result)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            path = QPainterPath()
            path.addRoundedRect(QRectF(0, 0, size, size), 10, 10)
            p.setClipPath(path)
            p.drawPixmap(0, 0, pm)
            p.end()
    except (OSError, ValueError, TypeError):
        result = None
    _THUMBS[key] = result
    return result
