"""Сторінки вікна: Ефір, Аватар, AI-мозок, Голос. (Стрічка й Налаштування лежать у pages2.py.)

Кожна сторінка отримує ctx (головне вікно) з такими можливостями:
  ctx.state                 поточні дані двигуна (status, settings, stats, skins, ...)
  ctx.get / ctx.post        запити до двигуна
  ctx.save(patch, ok, then) зберегти налаштування
  ctx.toast(text, err)      коротке повідомлення знизу
  ctx.go(page_id)           перейти на іншу сторінку
  ctx.register_preview(w)   підписати перегляд аватара на події голосу
"""
import re

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLineEdit, QProgressBar, QScrollArea,
                               QSlider, QVBoxLayout, QWidget, QPlainTextEdit)

from .skin_import import SkinImportDialog, upload_menu
from .widgets import (AvatarPreview, Card, Toggle, Wave, button, clear_layout, forget_skin, label, repolish, set_cls,
                      set_variant)

SANDBOX_USER = "Пробний чат"
SAMPLE_PHRASE = "Привіт! Це перевірка голосу. Мене добре чути?"
VOICES = [
    ("uk-UA-OstapNeural", "Остап", "Чоловічий, спокійний. Голос за замовчуванням"),
    ("uk-UA-PolinaNeural", "Поліна", "Жіночий, м'який. Пасує до жіночої персони"),
]
TOPICS = [("", "Усі теми"), ("Ігри", "Ігри"), ("IT-новини", "IT-новини"), ("Філософія", "Філософія"),
          ("Англійська", "Англійська"), ("Гумор", "Гумор")]
PLATFORMS = [
    ("tiktok", "TikTok Live", "tiktok.username", "@нік"),
    ("twitch", "Twitch", "twitch.channel", "назва_каналу"),
    ("youtube", "YouTube Live", "youtube.video_id", "Посилання на трансляцію або її ID"),
]
SKIN_COLORS = ["#8d57ea", "#ff7b54", "#06d6a0", "#ef476f", "#3a86ff"]


def clean(v):
    return "" if isinstance(v, str) and "ВСТАВТЕ" in v else (v if v is not None else "")


def not_configured(s):
    return bool(s) and s.get("state") == "err" and "не вказано" in (s.get("message") or "")


def fmt_time(sec):
    sec = max(0, int(sec or 0))
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def pct(v):
    return f"{'+' if v >= 0 else ''}{v}%"


def parse_pct(s):
    try:
        return int(str(s or "0").replace("%", "").replace("+", ""))
    except ValueError:
        return 0


class Debounce:
    """Зберігає значення повзунка через мить після останньої зміни (працює і для миші, і для клавіатури)."""

    def __init__(self, parent, callback, ms=500):
        self.timer = QTimer(parent)
        self.timer.setSingleShot(True)
        self.timer.setInterval(ms)
        self.timer.timeout.connect(callback)

    def poke(self, *_):
        self.timer.start()


class Page(QWidget):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx

    def refresh(self):
        """Дані двигуна змінились: оновити відображення."""

    def on_loaded(self):
        """Перше завантаження даних завершено: заповнити поля введення."""

    def on_message(self, m):
        """Подія двигуна (answer, voice, ...)."""


def columns(page, left, right, ratio=(3, 2)):
    root = QHBoxLayout(page)
    root.setContentsMargins(16, 16, 16, 16)
    root.setSpacing(14)
    root.addLayout(left, ratio[0])
    root.addLayout(right, ratio[1])


def vbox(spacing=14):
    v = QVBoxLayout()
    v.setSpacing(spacing)
    v.setContentsMargins(0, 0, 0, 0)
    return v


# ============================================================ Ефір
class StreamPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        left, right = vbox(), vbox()

        card = Card("ПОПЕРЕДНІЙ ПЕРЕГЛЯД АВАТАРА")
        top = QHBoxLayout()
        self.live = label("ПАУЗА 00:00:00", "tag")
        self.skin = label("Скін: —", "tag")
        top.addWidget(self.live)
        top.addStretch(1)
        top.addWidget(self.skin)
        card.add_layout(top)
        self.preview = AvatarPreview()
        ctx.register_preview(self.preview)
        card.add(self.preview, 1)
        acts = QHBoxLayout()
        self.btn_air = button("Почати ефір", "primary", slot=self.toggle_air)
        self.btn_air.setMinimumWidth(130)
        acts.addWidget(self.btn_air)
        acts.addWidget(button("Очистити чергу", slot=lambda: ctx.post("/clear", {}, ok="Чергу очищено")))
        acts.addStretch(1)
        self.queue_lbl = label("У черзі: 0", "muted")
        acts.addWidget(self.queue_lbl)
        card.add_layout(acts)
        left.addWidget(card, 1)

        plats = Card("ЧАТИ ПЛАТФОРМ", button("Стрічка", "link", slot=lambda: ctx.go("feed")))
        self.rows = {}
        for i, (pid, name, key, ph) in enumerate(PLATFORMS):
            head = QHBoxLayout()
            head.addWidget(label(name, "strong"))
            head.addStretch(1)
            st = label("Вимкнено", "off")
            head.addWidget(st)
            edit = QLineEdit()
            edit.setPlaceholderText(ph)
            hint = label("", "bad", wrap=True)
            hint.hide()
            btns = QHBoxLayout()
            b_on = button("Підключити", slot=lambda p=pid: self.connect_platform(p))
            b_off = button("Відключити", "off", slot=lambda p=pid: self.disconnect_platform(p))
            b_off.hide()
            btns.addWidget(b_on, 1)
            btns.addWidget(b_off)
            plats.add_layout(head)
            plats.add(edit)
            plats.add(hint)
            plats.add_layout(btns)
            if i < len(PLATFORMS) - 1:
                line = QFrame()
                line.setFixedHeight(1)
                line.setStyleSheet("background: rgba(255,255,255,15); border: none;")
                plats.add(line)
            edit.textChanged.connect(lambda _t, p=pid: self.validate(p))
            self.rows[pid] = {"state": st, "edit": edit, "hint": hint, "on": b_on, "off": b_off}
        right.addWidget(plats)

        obs = Card("ПІДКЛЮЧЕННЯ ДО OBS")
        self.t_obs = Toggle()
        self.t_obs.toggled.connect(lambda on: ctx.save({"obs.auto_launch": on}))
        row = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(label("Відкривати OBS разом з ефіром", "strong"))
        col.addWidget(label("«Почати ефір» відкриє OBS зі сценою, де вже підключено аватара обраного стрімера", "hint", wrap=True))
        row.addLayout(col, 1)
        row.addWidget(self.t_obs, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        obs.add_layout(row)
        self.obs_state = label("", "hint", wrap=True)
        obs.add(self.obs_state)
        obs.add(button("Відкрити OBS зі сценою", slot=lambda: self.open_obs()))
        obs.add(label("Адреса аватара (для ручного підключення: джерело «Браузер»)", "muted"))
        row = QHBoxLayout()
        self.obs_url = QLineEdit()
        self.obs_url.setReadOnly(True)
        row.addWidget(self.obs_url, 1)
        row.addWidget(button("Копіювати", slot=self.copy_url))
        obs.add_layout(row)
        obs.add(label("Сцену програма створює сама: джерело «Браузер» з цією адресою, звук іде через OBS. "
                      "Це вікно лише показує аватара.", "hint", wrap=True))
        right.addWidget(obs)

        q = Card("ЧЕРГА ПОДІЙ")
        self.queue_bar = QProgressBar()
        self.queue_bar.setTextVisible(False)
        self.queue_bar.setRange(0, 100)
        q.add(self.queue_bar)
        self.queue_txt = label("0 з 20", "hint")
        q.add(self.queue_txt)
        right.addWidget(q)
        right.addStretch(1)
        columns(self, left, right)

    # ---------- дії ----------
    def toggle_air(self):
        if self.ctx.state.status.get("paused") is False:
            self.ctx.post("/pause", {}, then=lambda _p: self.ctx.post("/clear", {}, ok="Ефір зупинено, чергу очищено"))
        else:
            self.start_air()

    def start_air(self):
        """«Почати ефір»: знімає паузу і (якщо не вимкнено) відкриває OBS зі сценою, де підключено аватара."""
        auto = self.ctx.state.settings.get("obs.auto_launch") is not False

        def resumed(_p):
            if auto:
                self.open_obs("Ефір запущено. ")
            else:
                self.ctx.toast("Ефір запущено")

        self.ctx.post("/resume", {}, then=resumed)

    def open_obs(self, prefix=""):
        def done(res):
            self.ctx.toast(prefix + (res.get("message") or "OBS відкривається…"), res.get("status") == "running_no_avatar")
            self.load_obs_info()

        self.ctx.post("/obs/launch", {}, then=done, fail=lambda text: self.ctx.toast(prefix + text, True))

    def load_obs_info(self):
        def done(o):
            if not o.get("found"):
                text, cls = "OBS Studio не знайдено. Впишіть шлях до obs64.exe в config.json (obs.path).", "bad"
            elif o.get("running"):
                text, cls = "OBS зараз запущено.", "hint"
            else:
                text, cls = f"OBS знайдено. Буде відкрито сцену «{o.get('scene')}».", "hint"
            self.obs_state.setText(text)
            set_cls(self.obs_state, cls)

        self.ctx.get("/obs", done=done)

    def on_show(self):
        self.refresh()
        self.load_obs_info()

    def copy_url(self):
        self.ctx.copy_text(self.obs_url.text())
        self.ctx.toast("Адресу скопійовано")

    def validate(self, pid):
        row = self.rows[pid]
        v, msg = row["edit"].text().strip(), ""
        if pid == "youtube" and v:
            if re.match(r"^rtmps?://", v, re.I):
                msg = "Це адреса сервера для OBS, а не ID трансляції. Скопіюйте посилання на сам ефір."
            elif not re.search(r"(?:v=|youtu\.be/|/live/|/shorts/|/embed/)[\w-]{11}", v) and not re.fullmatch(r"[\w-]{11}", v):
                msg = "Потрібне посилання на трансляцію або її 11-символьний ID."
        row["hint"].setText(msg)
        row["hint"].setVisible(bool(msg))
        return not msg

    def connect_platform(self, pid):
        name, key = next((n, k) for i, n, k, _ in PLATFORMS if i == pid)
        row = self.rows[pid]
        value = row["edit"].text().strip()
        if not value:
            self.ctx.toast(f"Спершу впишіть дані для {name}", True)
            row["edit"].setFocus()
            return
        if not self.validate(pid):
            self.ctx.toast(row["hint"].text(), True)
            return

        def enable(_p=None):
            self.ctx.post("/listener", {"name": pid, "enabled": True}, ok=f"{name}: підключаюсь…")

        def after_save():
            cur = self.ctx.state.status.get("listeners", {}).get(pid, {})
            if cur.get("state") in ("on", "ing", "err") and not not_configured(cur):
                self.ctx.post("/listener", {"name": pid, "enabled": False}, then=enable)
            else:
                enable()

        self.ctx.save({key: value}, then=after_save)

    def disconnect_platform(self, pid):
        self.ctx.post("/listener", {"name": pid, "enabled": False})

    # ---------- стан ----------
    def on_loaded(self):
        for pid, _n, key, _ph in PLATFORMS:
            self.rows[pid]["edit"].setText(str(clean(self.ctx.state.settings.get(key))))
        self.obs_url.setText(self.ctx.state.info.get("avatar_url", ""))
        self.t_obs.blockSignals(True)
        self.t_obs.setChecked(self.ctx.state.settings.get("obs.auto_launch") is not False)
        self.t_obs.blockSignals(False)

    def refresh(self):
        st = self.ctx.state.status
        running = st.get("paused") is False
        self.btn_air.setText("Зупинити ефір" if running else "Почати ефір")
        set_variant(self.btn_air, "danger" if running else "primary")
        self.live.setText(f"{'ПРАЦЮЄ' if running else 'ПАУЗА'} {fmt_time(st.get('uptime_seconds'))}")
        self.skin.setText(f"Стрімер: {st.get('streamer') or '—'}  ·  Скін: {st.get('skin') or '—'}")
        self.preview.set_skin(st.get("skin"))
        mx, q = self.ctx.state.info.get("max_queue", 20) or 20, st.get("queue", 0)
        self.queue_lbl.setText(f"У черзі: {q}")
        self.queue_txt.setText(f"{q} з {mx}")
        self.queue_bar.setValue(min(100, int(q / mx * 100)))
        self.queue_bar.setProperty("high", q / mx > 0.7)
        repolish(self.queue_bar)
        for pid, name, _k, _ph in PLATFORMS:
            s = st.get("listeners", {}).get(pid) or {"state": "off"}
            idle = not_configured(s)
            kind = "off" if idle else s["state"]
            text = "Не налаштовано" if idle else {"on": "Підключено", "ing": "Підключаюсь…", "off": "Вимкнено",
                                                   "err": s.get("message") or "Помилка підключення"}.get(s["state"], "Вимкнено")
            row = self.rows[pid]
            row["state"].setText(text if len(text) < 46 else text[:44] + "…")
            row["state"].setToolTip(text)
            set_cls(row["state"], {"on": "ok", "ing": "warn", "err": "err"}.get(kind, "off"))
            running_l = s["state"] in ("on", "ing", "err") and not idle
            row["on"].setText("Перепідключити" if running_l else "Підключити")
            row["off"].setVisible(running_l)


# ============================================================ Аватар
class AvatarPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        left, right = vbox(), vbox()
        card = Card("СЦЕНА АВАТАРА")
        top = QHBoxLayout()
        top.addStretch(1)
        self.skin_lbl = label("Скін: —", "tag")
        top.addWidget(self.skin_lbl)
        card.add_layout(top)
        self.preview = AvatarPreview()
        ctx.register_preview(self.preview)
        card.add(self.preview, 1)
        card.add(label("Натисніть емоцію, і аватар скаже тестову фразу.", "hint"))
        self.emo_grid = QGridLayout()
        self.emo_grid.setSpacing(5)
        card.add_layout(self.emo_grid)
        left.addWidget(card, 1)

        self.upload_btn = button("+ Завантажити скін", "primary")
        self.upload_btn.setMenu(upload_menu(self, self.import_skin))
        self.skins_card = Card("СКІНИ АВАТАРА", self.upload_btn)
        self.skins_box = vbox(6)
        self.skins_card.add_layout(self.skins_box)
        self.skins_card.add(label("Після вибору скіна аватар в OBS перезавантажиться сам. "
                                  "Скін можна також перетягнути на цю сторінку: ZIP, папку або картинки.", "hint", wrap=True))
        self.skins_card.add(label("Назви картинок: емоція_closed.png (рот закритий), емоція_open.png (відкритий), "
                                  "необов'язково емоція_closed_blink.png і емоція_open_blink.png (очі закриті). "
                                  "Усі кадри однакового розміру, фон прозорий (PNG або WebP). Наприклад: neutral_open.png, happy_closed.png.",
                                  "hint", wrap=True))
        right.addWidget(self.skins_card)

        say = Card("РЕПЛІКА ВІД АВАТАРА")
        say.add(label("Що має сказати", "muted"))
        self.say_text = QLineEdit()
        self.say_text.setMaxLength(300)
        self.say_text.setPlaceholderText("Напишіть фразу…")
        self.say_text.returnPressed.connect(self.say)
        say.add(self.say_text)
        say.add(button("Сказати", "primary", slot=self.say))
        say.add(button("До керування ефіром", slot=lambda: ctx.go("stream")))
        right.addWidget(say)
        right.addStretch(1)
        columns(self, left, right)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self._built = None
        self.setAcceptDrops(True)

    # ---------- завантаження скінів ----------
    def import_skin(self, paths):
        dlg = SkinImportDialog(self.ctx, paths, self)
        if not dlg.exec() or not dlg.result_info:
            return
        res = dlg.result_info
        forget_skin(res["id"])
        if res.get("replaced") and res["id"] == self.ctx.state.status.get("skin"):
            self.preview.reload_skin()
        self.ctx.toast(f"Скін «{res['id']}» " + ("оновлено" if res.get("replaced") else "додано")
                       + (" і вибрано" if self.ctx.state.settings.get("stage.skin") != res["id"] and dlg.activate.isChecked() else ""))
        self.ctx.reload_skins()

    def delete_skin(self, sid):
        from .streamers import ask
        if not ask(self, "Видалити скін", f"Видалити скін «{sid}» разом із картинками? Це не можна скасувати.", ok="Видалити"):
            return

        def done(_p):
            forget_skin(sid)
            self.ctx.toast(f"Скін «{sid}» видалено")
            self.ctx.reload_skins()

        self.ctx.post("/skins/delete", {"id": sid}, then=done)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            event.acceptProposedAction()
            QTimer.singleShot(0, lambda: self.import_skin(paths))

    def say(self):
        t = self.say_text.text().strip()
        if t:
            self.ctx.post("/say", {"text": t, "user": "Панель"})

    def emotion(self, name):
        self.preview.set_emotion(name, 4000)
        self.ctx.post("/say", {"text": "Перевірка емоції: " + name, "emotion": name, "user": "Панель"})

    def choose(self, sid):
        if sid == self.ctx.state.status.get("skin"):
            return

        def reload_emotions():
            def done(p):
                self.ctx.state.emotions[:] = p.get("emotions", [])
                self.rebuild(True)

            self.ctx.get("/emotions", done=done)

        self.ctx.save({"stage.skin": sid}, ok="Скін змінено", then=reload_emotions)

    def rebuild(self, force=False):
        st = self.ctx.state
        key = (tuple(s["id"] for s in st.skins), st.status.get("skin"), tuple(st.emotions))
        if key == self._built and not force:
            return
        self._built = key
        clear_layout(self.skins_box)
        for b in list(self.group.buttons()):
            self.group.removeButton(b)
        cur = st.status.get("skin")
        if not st.skins:
            self.skins_box.addWidget(label("Скінів ще немає. Натисніть «Завантажити скін».", "hint", wrap=True))
        for i, s in enumerate(st.skins):
            b = button(f"{s['id']}   ({'кадри' if s['type'] == 'frames' else 'шари'}, {s['emotions']} емоцій)",
                       "skin", checkable=True)
            b.setChecked(s["id"] == cur)
            b.clicked.connect(lambda _=False, sid=s["id"]: self.choose(sid))
            self.group.addButton(b)
            if s.get("user") and s["id"] != cur:                 # свої скіни (не вбудовані й не активний) можна видалити
                row = QHBoxLayout()
                row.setSpacing(6)
                row.addWidget(b, 1)
                x = button("Видалити", slot=lambda sid=s["id"]: self.delete_skin(sid))
                x.setToolTip("Видалити цей скін із програми")
                row.addWidget(x)
                self.skins_box.addLayout(row)
            else:
                self.skins_box.addWidget(b)
        clear_layout(self.emo_grid)
        for i, e in enumerate(st.emotions):
            b = button(e, "emotion", slot=lambda n=e: self.emotion(n))
            self.emo_grid.addWidget(b, i // 4, i % 4)

    def refresh(self):
        s = self.ctx.state.status
        self.skin_lbl.setText("Скін: " + str(s.get("skin") or "—"))
        self.preview.set_skin(s.get("skin"))
        self.rebuild()


# ============================================================ AI-мозок
class BrainPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        left, right = vbox(), vbox()
        self.persona_card = Card("ХАРАКТЕР")
        self.persona_box = vbox(4)
        self.persona_card.add_layout(self.persona_box)
        self.persona_card.add(label("Під час зміни характеру історія розмови починається заново.", "hint", wrap=True))
        left.addWidget(self.persona_card)
        self.persona_group = QButtonGroup(self)
        self._personas_built = None

        topics = Card("ТЕМА ЕФІРУ")
        grid = QGridLayout()
        grid.setSpacing(5)
        self.topic_group = QButtonGroup(self)
        self.topic_buttons = {}
        for i, (val, name) in enumerate(TOPICS):
            b = button(name, "chip", checkable=True)
            b.clicked.connect(lambda _=False, v=val: self.ctx.save({"stream_topic": v}, ok="Тему змінено"))
            self.topic_group.addButton(b)
            self.topic_buttons[val] = b
            grid.addWidget(b, i // 3, i % 3)
        topics.add_layout(grid)
        left.addWidget(topics)

        temp = Card()
        head = QHBoxLayout()
        head.addWidget(label("КРЕАТИВНІСТЬ (TEMP)", "cardtitle"))
        head.addStretch(1)
        self.temp_val = label("0.60", "strong")
        head.addWidget(self.temp_val)
        temp.add_layout(head)
        self.temp = QSlider(Qt.Orientation.Horizontal)
        self.temp.setRange(0, 100)
        self.temp.setSingleStep(5)
        self.temp.setPageStep(5)
        self.temp.setValue(60)
        self.temp_save = Debounce(self, lambda: ctx.save({"llm.temperature": self.temp.value() / 100}))
        self.temp.valueChanged.connect(lambda v: self.temp_val.setText(f"{v / 100:.2f}"))
        self.temp.valueChanged.connect(self.temp_save.poke)
        temp.add(self.temp)
        temp.add(label("Менше значення дає передбачувані відповіді, більше дає несподіваніші.", "hint", wrap=True))
        left.addWidget(temp)

        ctxc = Card("ЩО ЗАРАЗ НА СТРІМІ")
        self.context = QPlainTextEdit()
        self.context.setPlaceholderText("Наприклад: граємо в Minecraft і будуємо будинок")
        self.context.setFixedHeight(72)
        ctxc.add(self.context)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Зберегти", slot=self.save_context))
        ctxc.add_layout(row)
        left.addWidget(ctxc)
        left.addStretch(1)

        # ---------- пробний чат ----------
        box = QFrame()
        box.setObjectName("sandbox")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(14, 10, 14, 10)
        head.addWidget(label("ПРОБНИЙ ЧАТ", "cardtitle"))
        head.addStretch(1)
        head.addWidget(button("Очистити історію", "link", slot=self.clear_chat))
        bl.addLayout(head)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setMinimumHeight(260)
        holder = QWidget()
        self.chat = QVBoxLayout(holder)
        self.chat.setContentsMargins(14, 10, 14, 10)
        self.chat.setSpacing(8)
        self.chat.addStretch(1)
        self.scroll.setWidget(holder)
        bl.addWidget(self.scroll, 1)
        self.empty = label("Напишіть повідомлення, і стрімер відповість так, ніби це написав глядач. "
                           "Відповідь буде озвучена, а в OBS її побачать усі.", "hint", wrap=True)
        self.chat.insertWidget(0, self.empty)
        self.typing = label("Стрімер думає…", "hint")
        self.typing.hide()
        self.chat.insertWidget(self.chat.count() - 1, self.typing)
        quick = QHBoxLayout()
        quick.setContentsMargins(14, 6, 14, 6)
        quick.addWidget(label("Швидко:", "hint"))
        for text, fn in (("Грубіян у чаті", lambda: self.send("comment", "Ти тупий бот, нічого путнього не вмієш")),
                         ("Подарунок", lambda: self.send("gift", "")),
                         ("Питання про код", lambda: self.send("comment", "Як у Python розвернути список?"))):
            quick.addWidget(button(text, "chip", slot=fn))
        quick.addStretch(1)
        bl.addLayout(quick)
        form = QHBoxLayout()
        form.setContentsMargins(10, 10, 10, 10)
        self.input = QLineEdit()
        self.input.setMaxLength(300)
        self.input.setPlaceholderText("Напишіть повідомлення від імені глядача…")
        self.input.returnPressed.connect(lambda: self.send("comment", self.input.text().strip(), clear=True))
        form.addWidget(self.input, 1)
        form.addWidget(button("Надіслати", "primary", slot=lambda: self.send("comment", self.input.text().strip(), clear=True)))
        bl.addLayout(form)
        right.addWidget(box, 1)
        columns(self, left, right, (2, 3))
        self._wait_timer = QTimer(self)
        self._wait_timer.setSingleShot(True)
        self._wait_timer.timeout.connect(lambda: self.typing.hide())
        self._has_msgs = False

    # ---------- чат ----------
    def _bubble(self, who, text, ai=False):
        self.empty.hide()
        self._has_msgs = True
        frame = QFrame()
        frame.setStyleSheet("QFrame { background: %s; border: 1px solid rgba(255,255,255,15); border-radius: 7px; }" %
                            ("#252530" if ai else "#19191d"))
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(10, 6, 10, 8)
        lay.setSpacing(2)
        head = label(who, "hint")
        head.setStyleSheet("border: none; background: transparent;")
        body = label(text, wrap=True, selectable=True)
        body.setStyleSheet("border: none; background: transparent; color: %s;" % ("#f3e8ff" if ai else "#e5e5e5"))
        lay.addWidget(head)
        lay.addWidget(body)
        self.chat.insertWidget(self.chat.count() - 2, frame)
        QTimer.singleShot(30, lambda: self.scroll.verticalScrollBar().setValue(self.scroll.verticalScrollBar().maximum()))

    def clear_chat(self):
        for i in reversed(range(self.chat.count())):
            w = self.chat.itemAt(i).widget()
            if w is not None and w not in (self.empty, self.typing):
                w.setParent(None)
                w.deleteLater()
        self.typing.hide()
        self.empty.show()
        self._has_msgs = False

    def send(self, kind, text, clear=False):
        if kind != "gift" and not text:
            return
        if self.ctx.state.status.get("paused") is not False:
            self.ctx.toast("Ефір на паузі. Натисніть «Почати ефір» на вкладці «Ефір».", True)
            return
        if clear:
            self.input.clear()
        if kind == "gift":
            self.ctx.post("/gift", {"user": SANDBOX_USER, "text": "", "amount": "Diamond x5"})
            self._bubble("Подарунок", "Надіслано подарунок: Diamond x5")
        else:
            self.ctx.post("/comment", {"user": SANDBOX_USER, "text": text})
            self._bubble("Ви", text)
        self.typing.show()
        self._wait_timer.start(90000)

    def on_message(self, m):
        if m.get("type") == "answer" and m.get("user") == SANDBOX_USER:
            self.typing.hide()
            self._wait_timer.stop()
            self._bubble("Стрімер", m.get("answer") or "", ai=True)

    # ---------- налаштування ----------
    def save_context(self):
        self.ctx.save({"stream_context": self.context.toPlainText().strip()}, ok="Збережено")

    def on_loaded(self):
        s = self.ctx.state.settings
        sid = self.ctx.state.streamers.get("active")
        if getattr(self, "_sid", None) not in (None, sid):   # інший стрімер: стара розмова вже не стосується
            self.clear_chat()
        self._sid = sid
        self.context.setPlainText(s.get("stream_context") or "")
        self.temp.blockSignals(True)
        self.temp.setValue(int(round((s.get("llm.temperature") or 0.6) * 100)))
        self.temp.blockSignals(False)
        self.temp_val.setText(f"{self.temp.value() / 100:.2f}")

    def refresh(self):
        st = self.ctx.state
        cur = st.settings.get("persona_name") or "pacan"
        key = (tuple(p["id"] for p in st.personas), cur)
        if key != self._personas_built:
            self._personas_built = key
            clear_layout(self.persona_box)
            for b in list(self.persona_group.buttons()):
                self.persona_group.removeButton(b)
            if not st.personas:
                self.persona_box.addWidget(label("У папці personas немає файлів.", "hint"))
            for p in st.personas:
                b = button(p["name"], "choice", checkable=True)
                b.setChecked(p["id"] == cur)
                b.clicked.connect(lambda _=False, pid=p["id"]: self.ctx.save({"persona_name": pid}, ok="Характер змінено"))
                self.persona_group.addButton(b)
                self.persona_box.addWidget(b)
        topic = st.settings.get("stream_topic") or ""
        if topic in self.topic_buttons:
            self.topic_buttons[topic].setChecked(True)


# ============================================================ Голос
class VoicePage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        left, right = vbox(), vbox()
        card = Card("ГОЛОСИ", label("Edge TTS (потрібен інтернет)", "hint"))
        self.voice_group = QButtonGroup(self)
        self.voice_btns = {}
        for vid, name, note in VOICES:
            row = QHBoxLayout()
            b = button(f"{name}\n{note}", "voice", checkable=True)
            b.clicked.connect(lambda _=False, v=vid: ctx.save({"tts.voice": v}, ok="Голос змінено"))
            self.voice_group.addButton(b)
            self.voice_btns[vid] = b
            row.addWidget(b, 1)
            row.addWidget(button("Прослухати", slot=lambda v=vid: self.preview(v)))
            card.add_layout(row)
        dsp = QFrame()
        dsp.setObjectName("dsp")
        dl = QVBoxLayout(dsp)
        dl.setContentsMargins(12, 12, 12, 12)
        head = QHBoxLayout()
        head.addWidget(label("ВИХІД ЗВУКУ", "cardtitle"))
        head.addStretch(1)
        self.dsp_state = label("Очікує", "hint")
        head.addWidget(self.dsp_state)
        dl.addLayout(head)
        self.wave = Wave()
        dl.addWidget(self.wave)
        card.add(dsp)
        card.lay.addStretch(1)
        left.addWidget(card, 1)

        tune = Card("ТЕМП І ГУЧНІСТЬ")
        self.rate, self.rate_val = self._slider(tune, "Швидкість мовлення", "tts.rate")
        self.vol, self.vol_val = self._slider(tune, "Гучність", "tts.volume")
        tune.add(button("Перевірити голос", "primary", slot=lambda: ctx.post("/say", {"text": SAMPLE_PHRASE, "user": "Панель"})))
        tune.add(label("Якщо аватар не відкрито в OBS, голос звучить через динаміки комп'ютера.", "hint", wrap=True))
        right.addWidget(tune)

        lat = Card("ШВИДКІСТЬ ВІДПОВІДІ")
        self.stat = {}
        for key, title in (("last", "Остання відповідь"), ("avg", "Середня відповідь"), ("max", "Найдовша відповідь"),
                           ("spoken", "Озвучено фраз"), ("vfail", "Збоїв озвучення"), ("fallback", "Запасний голос")):
            row = QHBoxLayout()
            row.addWidget(label(title, "muted"))
            row.addStretch(1)
            val = label("—", "strong")
            row.addWidget(val)
            lat.add_layout(row)
            self.stat[key] = val
        right.addWidget(lat)
        right.addStretch(1)
        columns(self, left, right)

    def _slider(self, card, title, key):
        head = QHBoxLayout()
        head.addWidget(label(title, "muted"))
        head.addStretch(1)
        val = label("+0%", "strong")
        head.addWidget(val)
        card.add_layout(head)
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setRange(-10, 10)          # шаг 5%: -50…+50
        sl.setPageStep(1)
        deb = Debounce(self, lambda: self.ctx.save({key: pct(sl.value() * 5)}))
        sl.valueChanged.connect(lambda v: val.setText(pct(v * 5)))
        sl.valueChanged.connect(deb.poke)
        card.add(sl)
        sl._deb = deb
        return sl, val

    def preview(self, vid):
        def speak(_p=None):
            self.ctx.post("/say", {"text": SAMPLE_PHRASE, "user": "Панель"})

        if self.ctx.state.settings.get("tts.voice") != vid:
            self.ctx.save({"tts.voice": vid}, then=speak)
        else:
            speak()

    def on_loaded(self):
        s = self.ctx.state.settings
        for sl, key in ((self.rate, "tts.rate"), (self.vol, "tts.volume")):
            sl.blockSignals(True)
            sl.setValue(parse_pct(s.get(key)) // 5)
            sl.blockSignals(False)
        self.rate_val.setText(pct(self.rate.value() * 5))
        self.vol_val.setText(pct(self.vol.value() * 5))

    def refresh(self):
        st = self.ctx.state
        cur = st.settings.get("tts.voice") or VOICES[0][0]
        if cur in self.voice_btns:
            self.voice_btns[cur].setChecked(True)
        self.wave.set_active(st.speaking)
        self.dsp_state.setText("Говорить" if st.speaking else "Очікує")
        lat, c = st.stats.get("latency") or {}, st.stats.get("counts") or {}
        f = lambda v: "—" if v is None else f"{v} с"
        self.stat["last"].setText(f(lat.get("last")))
        self.stat["avg"].setText(f(lat.get("average")))
        self.stat["max"].setText(f(lat.get("max")))
        self.stat["spoken"].setText(str(c.get("spoken", 0)))
        self.stat["vfail"].setText(str(c.get("voice_failed", 0)))
        set_cls(self.stat["vfail"], "err" if c.get("voice_failed") else "ok")
        self.stat["fallback"].setText(str(st.info.get("voice_fallback") or "вимкнено"))
