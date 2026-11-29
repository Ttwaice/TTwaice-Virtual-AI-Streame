"""Вкладка «Стрімери»: список персонажів, кнопка створення нового, перемикання, перейменування й видалення.

Стрімер = характер + тема + скін + голос + чати платформ (див. streamers.py). Активний стрімер один: саме він
говорить в ефірі, а правки на вкладках «Аватар», «AI-мозок», «Голос» і «Ефір» належать йому.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox,
                               QVBoxLayout)

from .pages import PLATFORMS, TOPICS, VOICES, Page, clean, vbox
from .widgets import Card, Toggle, button, clear_layout, label, skin_thumb

FIRST_PERSONA = "friendly"          # що обрано за замовчуванням у новому стрімері


def ask(parent, title, text, ok="Так"):
    """Питання «так/ні» у стилі програми (кнопки українською)."""
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    box.setIcon(QMessageBox.Icon.Question)
    yes = box.addButton(ok, QMessageBox.ButtonRole.AcceptRole)
    box.addButton("Скасувати", QMessageBox.ButtonRole.RejectRole)
    box.exec()
    return box.clickedButton() is yes


class NewStreamerDialog(QDialog):
    """Ім'я, характер, скін, голос і тема нового стрімера."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Новий стрімер")
        self.setMinimumWidth(420)
        st = ctx.state
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(8)

        lay.addWidget(label("Ім'я стрімера", "muted"))
        self.name = QLineEdit()
        self.name.setMaxLength(40)
        self.name.setPlaceholderText("Наприклад: Оля")
        lay.addWidget(self.name)

        lay.addWidget(label("Характер", "muted"))
        self.persona = QComboBox()
        for p in st.personas:
            self.persona.addItem(p["name"], p["id"])
        if not st.personas:
            self.persona.addItem("Стандартний", "")
        i = self.persona.findData(FIRST_PERSONA)
        self.persona.setCurrentIndex(max(0, i))
        lay.addWidget(self.persona)

        lay.addWidget(label("Скін аватара", "muted"))
        self.skin = QComboBox()
        for s in st.skins:
            self.skin.addItem(s["id"], s["id"])
        cur = self.skin.findData(st.status.get("skin"))
        self.skin.setCurrentIndex(max(0, cur))
        lay.addWidget(self.skin)

        lay.addWidget(label("Голос", "muted"))
        self.voice = QComboBox()
        for vid, name, note in VOICES:
            self.voice.addItem(f"{name}: {note}", vid)
        lay.addWidget(self.voice)

        lay.addWidget(label("Тема ефіру", "muted"))
        self.topic = QComboBox()
        for val, name in TOPICS:
            self.topic.addItem(name, val)
        lay.addWidget(self.topic)

        row = QHBoxLayout()
        row.addWidget(label("Одразу зробити активним", "strong"))
        row.addStretch(1)
        self.activate = Toggle(False)
        row.addWidget(self.activate)
        lay.addLayout(row)
        lay.addWidget(label("Чати платформ (TikTok, Twitch, YouTube) і решту можна налаштувати після створення: "
                            "оберіть стрімера активним і заповніть вкладки.", "hint", wrap=True))

        self.error = label("", "bad", wrap=True)
        self.error.hide()
        lay.addWidget(self.error)
        btns = QHBoxLayout()
        btns.addStretch(1)
        btns.addWidget(button("Скасувати", slot=self.reject))
        btns.addWidget(button("Створити", "primary", slot=self._accept))
        lay.addLayout(btns)
        self.name.returnPressed.connect(self._accept)

    def _accept(self):
        if not self.name.text().strip():
            self.error.setText("Впишіть ім'я стрімера")
            self.error.show()
            self.name.setFocus()
            return
        self.accept()

    def payload(self):
        settings = {"persona_name": self.persona.currentData() or "", "tts.voice": self.voice.currentData(),
                    "stream_topic": self.topic.currentData() or ""}
        if self.skin.currentData():
            settings["stage.skin"] = self.skin.currentData()
        return {"name": self.name.text().strip(), "settings": settings, "activate": self.activate.isChecked()}


class StreamersPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(14)

        self.new_btn = button("+ Новий стрімер", "primary", slot=self.create)
        self.card = Card("МОЇ СТРІМЕРИ", self.new_btn)
        self.rows = vbox(10)
        self.card.add_layout(self.rows)
        root.addWidget(self.card)

        info = Card("ЯК ЦЕ ПРАЦЮЄ")
        info.add(label("У кожного стрімера свій характер, скін, голос, тема ефіру й чати платформ. Активний стрімер "
                       "один: саме він говорить в ефірі й саме для нього відкривається сцена в OBS. "
                       "Усе, що ви змінюєте на вкладках «Аватар», «AI-мозок», «Голос» і «Ефір», зберігається "
                       "в активного стрімера.", "hint", wrap=True))
        info.add(label("Ключі, модель ШІ, модерація й команди чату спільні для всіх стрімерів. "
                       "Пам'ять про глядачів теж спільна.", "hint", wrap=True))
        root.addWidget(info)
        root.addStretch(1)
        self._built = None

    # ---------- дії ----------
    def create(self):
        dlg = NewStreamerDialog(self.ctx, self)
        if not dlg.exec():
            return
        data = dlg.payload()
        self.ctx.post("/streamers/create", data,
                      ok=f"Стрімера «{data['name']}» створено" + (" і обрано активним" if data["activate"] else ""),
                      then=lambda p: self._set(p))

    def switch(self, item):
        if item["active"]:
            return
        live = self.ctx.state.status.get("paused") is False
        if live and not ask(self, "Зараз іде ефір",
                            f"Ефір запущено. Перемкнутися на стрімера «{item['name']}»? Черга подій буде очищена, "
                            "чати перепідключаться, якщо в нього інші канали.", "Перемкнути"):
            return
        self.ctx.post("/streamers/switch", {"id": item["id"]}, ok=f"Активний стрімер: {item['name']}",
                      then=lambda p: self._set(p))

    def rename(self, item):
        dlg = QInputDialog(self)
        dlg.setWindowTitle("Перейменувати стрімера")
        dlg.setLabelText("Нове ім'я")
        dlg.setTextValue(item["name"])
        dlg.setOkButtonText("Зберегти")
        dlg.setCancelButtonText("Скасувати")
        if not dlg.exec():
            return
        name = dlg.textValue().strip()
        if name and name != item["name"]:
            self.ctx.post("/streamers/rename", {"id": item["id"], "name": name}, ok="Ім'я змінено",
                          then=lambda p: self._set(p))

    def delete(self, item):
        if ask(self, "Видалити стрімера", f"Видалити стрімера «{item['name']}»? Його налаштування буде втрачено.",
               "Видалити"):
            self.ctx.post("/streamers/delete", {"id": item["id"]}, ok="Стрімера видалено", then=lambda p: self._set(p))

    def _set(self, payload):
        old = self.ctx.state.streamers.get("active")
        self.ctx.state.streamers = {k: v for k, v in payload.items() if k in ("active", "items", "max")}
        if old and payload.get("active") != old:
            self.ctx.reload_state()           # інший стрімер: поля на всіх вкладках треба прочитати наново
        else:
            self.ctx.refresh_all()

    # ---------- відображення ----------
    def on_show(self):
        self.ctx.get("/streamers", done=self._set)         # налаштування могли змінитися на інших вкладках
        self.refresh()

    def _details(self, item):
        s, st = item["settings"], self.ctx.state
        pname = s.get("persona_name") or ""
        persona = next((p["name"] for p in st.personas if p["id"] == pname), pname) if pname else "власний (config.json)"
        voice = next((n for vid, n, _ in VOICES if vid == s.get("tts.voice")), s.get("tts.voice") or "—")
        line1 = f"Характер: {persona}   ·   Скін: {s.get('stage.skin') or '—'}   ·   Голос: {voice}"
        extra = []
        if s.get("stream_topic"):
            extra.append(f"Тема: {s['stream_topic']}")
        chats = [f"{name.split()[0]}: {clean(s.get(key))}" for _pid, name, key, _ph in PLATFORMS if clean(s.get(key))]
        extra.append("Чати: " + ", ".join(chats) if chats else "Чати не вказано")
        return line1, "   ·   ".join(extra)

    def _row(self, item, can_delete):
        box = QFrame()
        box.setObjectName("streamer")
        box.setProperty("active", "true" if item["active"] else "false")
        lay = QHBoxLayout(box)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(12)

        thumb = QLabel()
        thumb.setObjectName("thumb")
        thumb.setFixedSize(56, 56)
        thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pm = skin_thumb(item["settings"].get("stage.skin") or self.ctx.state.status.get("skin"))
        if pm is not None:
            thumb.setPixmap(pm)
        else:
            thumb.setText(item["name"][:1].upper())
        lay.addWidget(thumb)

        col = QVBoxLayout()
        col.setSpacing(2)
        head = QHBoxLayout()
        head.addWidget(label(item["name"], "strong"))
        if item["active"]:
            head.addWidget(label("АКТИВНИЙ", "live"))
        head.addStretch(1)
        col.addLayout(head)
        l1, l2 = self._details(item)
        col.addWidget(label(l1, "muted", wrap=True))
        col.addWidget(label(l2, "hint", wrap=True))
        lay.addLayout(col, 1)

        btns = QVBoxLayout()
        btns.setSpacing(5)
        if not item["active"]:
            btns.addWidget(button("Обрати", "primary", slot=lambda it=item: self.switch(it)))
        row = QHBoxLayout()
        row.setSpacing(5)
        row.addWidget(button("Ім'я", slot=lambda it=item: self.rename(it)))
        delete = button("Видалити", "off", slot=lambda it=item: self.delete(it))
        delete.setEnabled(can_delete)
        if item["active"]:
            delete.setToolTip("Активного стрімера видалити не можна: спершу оберіть іншого")
        elif not can_delete:
            delete.setToolTip("Має лишитися хоча б один стрімер")
        row.addWidget(delete)
        btns.addLayout(row)
        lay.addLayout(btns)
        return box

    def refresh(self):
        data = self.ctx.state.streamers
        key = repr((data, [(p["id"], p["name"]) for p in self.ctx.state.personas], self.ctx.state.status.get("skin")))
        if key == self._built:
            return
        self._built = key
        clear_layout(self.rows)
        items = data.get("items", [])
        if not items:
            self.rows.addWidget(label("Стрімерів ще немає.", "hint"))
        for item in items:
            self.rows.addWidget(self._row(item, can_delete=len(items) > 1 and not item["active"]))
        full = len(items) >= data.get("max", 20)
        self.new_btn.setEnabled(not full)
        self.new_btn.setToolTip("Досягнуто межі кількості стрімерів" if full else "")
