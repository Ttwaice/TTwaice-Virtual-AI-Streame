"""Сторінки вікна: Стрічка подій і Налаштування."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLineEdit, QPlainTextEdit, QScrollArea, QSpinBox,
                               QVBoxLayout, QWidget)

from .pages import Page, fmt_time, vbox
from .widgets import Card, Toggle, button, clear_layout, label, set_cls

FEED_TAGS = {"chat": ("Чат", "#60a5fa"), "ai": ("Відповіді AI", "#c4b5fd"), "gift": ("Подарунки", "#fbbf24"),
             "system": ("Системні", "#d4d4d4")}
FILTERS = [("all", "Усі події"), ("chat", "Чат"), ("ai", "Відповіді AI"), ("gift", "Подарунки"), ("system", "Системні")]


def initials(name):
    t = str(name or "?").lstrip("@").strip()
    return (t[:2] or "?").upper()


# ============================================================ Стрічка
class FeedPage(Page):
    MAX_ROWS = 80

    def __init__(self, ctx):
        super().__init__(ctx)
        self.filter = "all"
        self._dirty = True
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        stats = QHBoxLayout()
        stats.setSpacing(12)
        self.stat_val, self.stat_note = {}, {}
        for key, title in (("in_comment", "ПОВІДОМЛЕННЯ В ЧАТІ"), ("in_gift", "ПОДАРУНКИ"), ("answered", "ВІДПОВІДІ СТРІМЕРА")):
            card = Card()
            card.add(label(title, "cardtitle"))
            val = label("0", "big")
            note = label(" ", "hint")
            card.add(val)
            card.add(note)
            self.stat_val[key], self.stat_note[key] = val, note
            stats.addWidget(card, 1)
        root.addLayout(stats)

        body = QHBoxLayout()
        body.setSpacing(12)
        act = Card()
        head = QHBoxLayout()
        self.count = label("СТРІЧКА ПОДІЙ", "cardtitle")
        head.addWidget(self.count)
        head.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Пошук подій…")
        self.search.setMaximumWidth(220)
        self.search.textChanged.connect(lambda _t: self.render())
        head.addWidget(self.search)
        act.add_layout(head)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setMinimumHeight(280)
        holder = QWidget()
        self.rows = QVBoxLayout(holder)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(6)
        self.rows.addStretch(1)
        self.scroll.setWidget(holder)
        act.add(self.scroll, 1)
        foot = QHBoxLayout()
        self.socket = label("● Двигун працює", "ok")
        foot.addWidget(self.socket)
        foot.addStretch(1)
        foot.addWidget(button("Очистити стрічку", slot=self.clear))
        act.add_layout(foot)
        body.addWidget(act, 3)

        side = vbox(12)
        flt = Card("ФІЛЬТРИ", button("Скинути", "link", slot=self.reset))
        self.fbtn = {}
        for fid, name in FILTERS:
            b = button(name, "choice", checkable=True)
            b.clicked.connect(lambda _=False, f=fid: self.set_filter(f))
            flt.add(b)
            self.fbtn[fid] = b
        self.fbtn["all"].setChecked(True)
        side.addWidget(flt)
        health = Card("СТАН РОБОТИ")
        self.h = {}
        for key, title in (("queue", "У черзі"), ("lat", "Середня відповідь"), ("vf", "Збоїв озвучення"), ("up", "Час роботи")):
            row = QHBoxLayout()
            row.addWidget(label(title, "muted"))
            row.addStretch(1)
            v = label("—", "strong")
            row.addWidget(v)
            health.add_layout(row)
            self.h[key] = v
        side.addWidget(health)
        side.addStretch(1)
        body.addLayout(side, 1)
        root.addLayout(body, 1)

    # ---------- дії ----------
    def clear(self):
        self.ctx.state.feed.clear()
        self.render()

    def reset(self):
        self.search.clear()
        self.set_filter("all")

    def set_filter(self, fid):
        self.filter = fid
        for k, b in self.fbtn.items():
            b.setChecked(k == fid)
        self.render()

    # ---------- відображення ----------
    def on_message(self, m):
        if m.get("type") in ("event", "answer", "listener", "voice"):
            self.render()

    def _row(self, item):
        tag, color = FEED_TAGS[item["kind"]]
        frame = QFrame()
        frame.setObjectName("event")
        lay = QHBoxLayout(frame)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(10)
        mark = {"ai": "AI", "system": "SYS"}.get(item["kind"]) or initials(item["user"])
        av = label(mark)
        av.setFixedSize(30, 30)
        av.setAlignment(Qt.AlignmentFlag.AlignCenter)
        av.setStyleSheet(f"border: 1px solid {color}; border-radius: 15px; color: {color}; font-size: 9px; font-weight: 700;"
                         " background: rgba(255,255,255,13);")
        lay.addWidget(av, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        head = QHBoxLayout()
        name = label(str(item["user"]), "strong")
        name.setMaximumWidth(220)
        head.addWidget(name)
        t = label(tag)
        t.setStyleSheet(f"color: {color}; font-size: 10px; border: 1px solid {color}; border-radius: 4px; padding: 0 6px;")
        head.addWidget(t)
        head.addStretch(1)
        head.addWidget(label(item.get("time", ""), "hint"))
        col.addLayout(head)
        col.addWidget(label(item["text"], wrap=True, selectable=True))
        lay.addLayout(col, 1)
        return frame

    def render(self):
        if not self.isVisible():
            self._dirty = True            # приховану сторінку перемальовуємо, коли її відкриють
            return
        self._dirty = False
        feed = self.ctx.state.feed
        q = self.search.text().strip().lower()
        rows = [i for i in feed if (self.filter == "all" or i["kind"] == self.filter)
                and (not q or q in (str(i["user"]) + " " + i["text"]).lower())][-self.MAX_ROWS:]
        while self.rows.count() > 1:
            item = self.rows.takeAt(0)
            if item.widget():
                item.widget().setParent(None)
                item.widget().deleteLater()
        if not rows:
            self.rows.insertWidget(0, label("Подій ще немає. Тут з'являтимуться повідомлення чату, подарунки та "
                                            "відповіді стрімера.", "hint", wrap=True))
        for i, item in enumerate(reversed(rows)):
            self.rows.insertWidget(i, self._row(item))
        self.count.setText(f"СТРІЧКА ПОДІЙ  ({len(rows)})")
        cnt = {"all": len(feed), "chat": 0, "ai": 0, "gift": 0, "system": 0}
        for i in feed:
            cnt[i["kind"]] += 1
        for fid, name in FILTERS:
            self.fbtn[fid].setText(f"{name}   ({cnt[fid]})")

    def on_show(self):
        self.render()
        self.refresh()

    def refresh(self):
        st = self.ctx.state
        c, lat = st.stats.get("counts") or {}, st.stats.get("latency") or {}
        self.stat_val["in_comment"].setText(str(c.get("in_comment", 0)))
        self.stat_note["in_comment"].setText(f"відкинуто: {c.get('dropped', 0)}")
        self.stat_val["in_gift"].setText(str(c.get("in_gift", 0)))
        self.stat_note["in_gift"].setText(f"лайків: {c.get('in_like', 0)}")
        self.stat_val["answered"].setText(str(c.get("answered", 0)))
        self.stat_note["answered"].setText(f"озвучено: {c.get('spoken', 0)}")
        self.h["queue"].setText(str(st.status.get("queue", 0)))
        self.h["lat"].setText("—" if lat.get("average") is None else f"{lat['average']} с")
        self.h["vf"].setText(str(c.get("voice_failed", 0)))
        self.h["up"].setText(fmt_time(st.status.get("uptime_seconds")))
        self.socket.setText("● Двигун працює" if st.online else "● Зв'язок з двигуном втрачено")
        set_cls(self.socket, "ok" if st.online else "err")


# ============================================================ Налаштування
class SettingsPage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)
        outer.setSpacing(12)

        # 1. модель ШІ
        c1 = Card("1. МОДЕЛЬ ШІ")
        self.prov = QComboBox()
        for val, name in (("auto", "auto (Gemini + Ollama)"), ("gemini", "Тільки Gemini"), ("ollama", "Тільки Ollama")):
            self.prov.addItem(name, val)
        self.prov.setMinimumWidth(210)
        c1.add_layout(self._row("Звідки брати відповіді", "auto: спершу Gemini, а якщо він недоступний, то Ollama на цьому комп'ютері", self.prov))
        head = QHBoxLayout()
        head.addWidget(label("Ключ Gemini", "strong"))
        self.gstate = label("ключа немає", "off")
        head.addWidget(self.gstate)
        head.addStretch(1)
        c1.add_layout(head)
        self.gkey = QLineEdit()
        self.gkey.setEchoMode(QLineEdit.EchoMode.Password)
        self.gkey.setPlaceholderText("Вставте ключ із aistudio.google.com")
        c1.add(self.gkey)
        c1.add(label("Ключ записується у файл .env поруч із програмою й нікуди не надсилається, крім Google.", "hint", wrap=True))
        krow = QHBoxLayout()
        krow.addStretch(1)
        self.gdel = button("Видалити ключ", slot=lambda: self.secret("GEMINI_API_KEY", "", "Ключ видалено"))
        krow.addWidget(self.gdel)
        krow.addWidget(button("Зберегти ключ", "primary", slot=lambda: self.secret("GEMINI_API_KEY", self.gkey.text().strip(), "Ключ Gemini збережено")))
        c1.add_layout(krow)
        self.gmodel, self.omodel = QLineEdit(), QLineEdit()
        for w in (self.gmodel, self.omodel):
            w.setMinimumWidth(210)
        c1.add_layout(self._row("Модель Gemini", "", self.gmodel))
        c1.add_layout(self._row("Модель Ollama", "Має бути завантажена командою ollama pull", self.omodel))
        mrow = QHBoxLayout()
        mrow.addStretch(1)
        mrow.addWidget(button("Зберегти модель", "primary", slot=self.save_models))
        c1.add_layout(mrow)
        c1.add(label("Провайдер і назви моделей застосовуються після перезапуску програми.", "hint"))
        outer.addWidget(c1)

        # 2. чат і поведінка
        c2 = Card("2. ЧАТ І ПОВЕДІНКА")
        self.t_cmd, self.t_nat = Toggle(), Toggle()
        self.t_cmd.toggled.connect(lambda on: ctx.save({"commands": on}))
        self.t_nat.toggled.connect(lambda on: ctx.save({"natural_commands": on}))
        c2.add_layout(self._row("Команди чату", "!факт, !жарт, !правила, !ші, !команди", self.t_cmd))
        c2.add_layout(self._row("Команди словами", "Наприклад, «розкажи жарт»", self.t_nat))
        self.idle, self.milestone = QSpinBox(), QSpinBox()
        for sp in (self.idle, self.milestone):
            sp.setRange(1, 100000)
            sp.setMinimumWidth(90)
        self.idle.editingFinished.connect(lambda: ctx.save({"idle_seconds": self.idle.value()}, ok="Збережено"))
        self.milestone.editingFinished.connect(lambda: ctx.save({"like_milestone": self.milestone.value()}, ok="Збережено"))
        c2.add_layout(self._row("Пауза перед фоновою реплікою", "Скільки секунд тиші, після яких стрімер сам щось скаже", self.idle))
        c2.add_layout(self._row("Реакція на лайки", "Дякувати кожні N лайків (TikTok)", self.milestone))
        outer.addWidget(c2)

        # 3. модерація
        c3 = Card("3. МОДЕРАЦІЯ")
        c3.add(label("Заборонені слова (через кому)", "muted"))
        self.blocklist = QPlainTextEdit()
        self.blocklist.setFixedHeight(64)
        c3.add(self.blocklist)
        c3.add(label("Заблоковані нікі (через кому)", "muted"))
        self.blocked = QPlainTextEdit()
        self.blocked.setFixedHeight(64)
        c3.add(self.blocked)
        r3 = QHBoxLayout()
        r3.addStretch(1)
        r3.addWidget(button("Зберегти", "primary", slot=self.save_moderation))
        c3.add_layout(r3)
        outer.addWidget(c3)

        # 4. TikTok
        c4 = Card("4. TIKTOK (НЕОБОВ'ЯЗКОВО)")
        h4 = QHBoxLayout()
        h4.addWidget(label("Ключ сервера підписів", "strong"))
        self.tstate = label("ключа немає", "off")
        h4.addWidget(self.tstate)
        h4.addStretch(1)
        c4.add_layout(h4)
        self.tkey = QLineEdit()
        self.tkey.setEchoMode(QLineEdit.EchoMode.Password)
        self.tkey.setPlaceholderText("Потрібен лише якщо TikTok не підключається без нього")
        c4.add(self.tkey)
        r4 = QHBoxLayout()
        r4.addStretch(1)
        self.tdel = button("Видалити ключ", slot=lambda: self.secret("TIKTOK_SIGN_API_KEY", "", "Ключ видалено"))
        r4.addWidget(self.tdel)
        r4.addWidget(button("Зберегти ключ", "primary", slot=lambda: self.secret("TIKTOK_SIGN_API_KEY", self.tkey.text().strip(), "Ключ збережено")))
        c4.add_layout(r4)
        outer.addWidget(c4)

        # 5. голос (Whisper)
        cw = Card("5. ГОЛОС: МІКРОФОН (WHISPER)")
        self.t_mic = Toggle()
        self.t_mic.toggled.connect(self.toggle_mic)
        cw.add_layout(self._row("Слухати мікрофон", "Ви говорите, Whisper розпізнає, стрімер відповідає голосом", self.t_mic))
        self.mic_state = label("вимкнено", "off", wrap=True)
        cw.add(self.mic_state)
        self.wmodel, self.wlang, self.wdev = QComboBox(), QComboBox(), QComboBox()
        for m, note in (("tiny", "tiny: найшвидша, найгірша"), ("base", "base"), ("small", "small: добрий баланс"),
                        ("medium", "medium: точніша, потрібен потужний ПК"), ("turbo", "turbo: точна й швидка (потрібна відеокарта)"),
                        ("large", "large: найточніша, найповільніша")):
            self.wmodel.addItem(note, m)
        for code, name in (("uk", "Українська"), ("en", "English"), ("pl", "Polski"), ("auto", "Визначати автоматично")):
            self.wlang.addItem(name, code)
        self.wdev.addItem("Мікрофон за замовчуванням", "")
        for w in (self.wmodel, self.wlang, self.wdev):
            w.setMinimumWidth(210)
        cw.add_layout(self._row("Модель Whisper", "Під час першого запуску модель завантажується з інтернету", self.wmodel))
        cw.add_layout(self._row("Мова мовлення", "", self.wlang))
        cw.add_layout(self._row("Мікрофон", "", self.wdev))
        self.t_wake = Toggle()
        self.t_wake.toggled.connect(lambda on: ctx.save({"whisper.require_wake_word": on}))
        cw.add_layout(self._row("Відповідати лише на звертання", "Інакше стрімер реагуватиме на кожну вашу фразу", self.t_wake))
        self.wwords = QLineEdit()
        self.wwords.setMinimumWidth(210)
        cw.add_layout(self._row("Звертання (через кому)", "Наприклад: кіра, кіро", self.wwords))
        wrow = QHBoxLayout()
        wrow.addStretch(1)
        wrow.addWidget(button("Зберегти", "primary", slot=self.save_voice))
        cw.add_layout(wrow)
        cw.add(label("Модель і мікрофон застосовуються одразу, мікрофон перезапускається. Поки стрімер говорить, мікрофон не слухає.", "hint", wrap=True))
        outer.addWidget(cw)

        # 6. про програму
        c5 = Card("6. ПРО ПРОГРАМУ")
        self.about = {}
        for key, title in (("version", "Версія"), ("dir", "Папка програми"), ("url", "Адреса аватара"), ("model", "Модель зараз")):
            row = QHBoxLayout()
            row.addWidget(label(title, "muted"))
            row.addStretch(1)
            v = label("—", "strong", wrap=True, selectable=True)
            v.setAlignment(Qt.AlignmentFlag.AlignRight)
            row.addWidget(v, 3)
            c5.add_layout(row)
            self.about[key] = v
        c5.add(label("Усі дані зберігаються на цьому комп'ютері: налаштування в config.json, runtime.json і streamers.json, журнали в папці logs.", "hint", wrap=True))
        r5 = QHBoxLayout()
        r5.addStretch(1)
        r5.addWidget(button("Перезапустити програму", slot=ctx.restart_app))
        c5.add_layout(r5)
        outer.addWidget(c5)
        outer.addStretch(1)

    @staticmethod
    def _row(title, note, widget):
        row = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(label(title, "strong"))
        if note:
            col.addWidget(label(note, "hint", wrap=True))
        row.addLayout(col, 1)
        row.addWidget(widget, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return row

    # ---------- дії ----------
    def secret(self, name, value, ok):
        if not value and "видалено" not in ok:
            self.ctx.toast("Вставте ключ", True)
            return

        def done(_p):
            self.gkey.clear()
            self.tkey.clear()
            self.ctx.get("/secrets", done=self._set_secrets)

        self.ctx.post("/secret", {"name": name, "value": value}, ok=ok, then=done)

    def _set_secrets(self, p):
        self.ctx.state.secrets = p
        self.refresh()

    def save_models(self):
        self.ctx.save({"llm.provider": self.prov.currentData(), "gemini.model": self.gmodel.text().strip(),
                       "llm.model": self.omodel.text().strip()}, ok="Збережено")

    def save_moderation(self):
        split = lambda w: [x.strip() for x in w.toPlainText().replace("\n", ",").split(",") if x.strip()]
        self.ctx.save({"blocklist": split(self.blocklist), "blocked_users": split(self.blocked)}, ok="Збережено")

    def toggle_mic(self, on):
        def fail(text):
            self.ctx.toast(text, True)
            self._mic_sync()

        self.ctx.save({"whisper.autostart": on})
        self.ctx.post("/listener", {"name": "whisper", "enabled": on}, ok="Мікрофон: " + ("вмикаю…" if on else "вимкнено"), fail=fail)

    def save_voice(self):
        words = [x.strip() for x in self.wwords.text().replace(";", ",").split(",") if x.strip()]
        self.ctx.save({"whisper.model": self.wmodel.currentData(), "whisper.language": self.wlang.currentData(),
                       "whisper.input_device": self.wdev.currentData() or "", "whisper.wake_words": words}, ok="Збережено")

    def _mic_sync(self):
        self.t_mic.blockSignals(True)
        self.t_mic.setChecked(self.ctx.state.status.get("listeners", {}).get("whisper", {}).get("state") in ("on", "ing"))
        self.t_mic.blockSignals(False)

    def _set_whisper(self, p):
        cur = self.wdev.currentData()
        self.wdev.blockSignals(True)
        self.wdev.clear()
        self.wdev.addItem("Мікрофон за замовчуванням", "")
        for name in p.get("devices") or []:
            self.wdev.addItem(name, name)
        self.wdev.setCurrentIndex(max(0, self.wdev.findData(self.ctx.state.settings.get("whisper.input_device") or cur or "")))
        self.wdev.blockSignals(False)
        if p.get("missing"):
            from whisper_stt import NO_BUNDLE
            from paths import FROZEN
            self.mic_state.setText(NO_BUNDLE if FROZEN else "не встановлено: " + ", ".join(p["missing"]))
            set_cls(self.mic_state, "err")

    # ---------- стан ----------
    def on_loaded(self):
        s = self.ctx.state.settings
        self.wmodel.setCurrentIndex(max(0, self.wmodel.findData(s.get("whisper.model") or "small")))
        self.wlang.setCurrentIndex(max(0, self.wlang.findData(s.get("whisper.language") or "uk")))
        self.wwords.setText(", ".join(s.get("whisper.wake_words") or []))
        self.t_wake.blockSignals(True)
        self.t_wake.setChecked(s.get("whisper.require_wake_word") is not False)
        self.t_wake.blockSignals(False)
        self.ctx.get("/whisper", done=self._set_whisper)
        self.prov.setCurrentIndex(max(0, self.prov.findData(s.get("llm.provider") or "auto")))
        self.gmodel.setText(s.get("gemini.model") or "")
        self.omodel.setText(s.get("llm.model") or "")
        for tg, key in ((self.t_cmd, "commands"), (self.t_nat, "natural_commands")):
            tg.blockSignals(True)
            tg.setChecked(bool(s.get(key)))
            tg.blockSignals(False)
        self.idle.setValue(int(s.get("idle_seconds") or 60))
        self.milestone.setValue(int(s.get("like_milestone") or 1000))
        self.blocklist.setPlainText(", ".join(s.get("blocklist") or []))
        self.blocked.setPlainText(", ".join(s.get("blocked_users") or []))

    def refresh(self):
        st = self.ctx.state
        for key, lab, btn in (("GEMINI_API_KEY", self.gstate, self.gdel), ("TIKTOK_SIGN_API_KEY", self.tstate, self.tdel)):
            ok = bool(st.secrets.get(key))
            lab.setText("ключ задано" if ok else "ключа немає")
            set_cls(lab, "ok" if ok else "off")
            btn.setVisible(ok)
        ws = st.status.get("listeners", {}).get("whisper") or {"state": "off"}
        if not ((self.mic_state.text().startswith(("не встановлено", "У цьому exe")) ) and ws["state"] == "off"):
            self.mic_state.setText({"on": ws.get("message") or "слухаю", "ing": ws.get("message") or "запускаю…", "err": ws.get("message") or "помилка"}.get(ws["state"], "вимкнено"))
            set_cls(self.mic_state, {"on": "ok", "ing": "warn", "err": "err"}.get(ws["state"], "off"))
        self._mic_sync()
        self.about["version"].setText(str(st.info.get("version") or "—"))
        self.about["dir"].setText(str(st.info.get("app_dir") or "—"))
        self.about["url"].setText(str(st.info.get("avatar_url") or "—"))
        self.about["model"].setText(f"{st.status.get('model') or '—'} ({st.status.get('provider') or '—'})")
