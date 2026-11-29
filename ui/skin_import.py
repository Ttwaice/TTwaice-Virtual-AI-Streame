"""Завантаження скіна: вибір ZIP / папки / картинок -> перевірка двигуном -> підтвердження назви -> встановлення.

Користувач нічого не пише вручну: двигун (skins.py) сам розпізнає кадри за назвами файлів і складає skin.json."""
import os

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QLineEdit, QMenu, QVBoxLayout

from .widgets import Toggle, button, label, set_cls


def pick_skin_files(parent, how):
    """Діалог вибору файлів. how: "zip" | "folder" | "images". Повертає список шляхів (порожній, якщо скасовано)."""
    if how == "zip":
        path, _ = QFileDialog.getOpenFileName(parent, "Оберіть ZIP-архів зі скіном", "", "ZIP-архів (*.zip)")
        return [path] if path else []
    if how == "folder":
        path = QFileDialog.getExistingDirectory(parent, "Оберіть папку зі скіном")
        return [path] if path else []
    paths, _ = QFileDialog.getOpenFileNames(parent, "Оберіть картинки скіна (PNG або WebP)", "",
                                            "Картинки (*.png *.webp);;Усі файли (*)")
    return list(paths)


def upload_menu(parent, on_pick):
    """Меню кнопки «Завантажити скін…». on_pick(paths) викликається після вибору."""
    menu = QMenu(parent)

    def action(how):
        def run():                                   # без параметрів: Qt не підставить сюди «checked»
            paths = pick_skin_files(parent, how)
            if paths:
                on_pick(paths)
        return run

    for text, how in (("З ZIP-архіву…", "zip"), ("З папки…", "folder"), ("З окремих картинок…", "images")):
        menu.addAction(text, action(how))
    return menu


class SkinImportDialog(QDialog):
    """Показує, що знайдено у вибраному, і встановлює скін після підтвердження."""

    def __init__(self, ctx, paths, parent=None):
        super().__init__(parent)
        self.ctx, self.paths = ctx, paths
        self.result_info = None
        self._seq = 0
        self._ready = False
        self._named = False
        self.setWindowTitle("Завантажити скін")
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(8)

        src = paths[0] if len(paths) == 1 else f"{len(paths)} файлів"
        lay.addWidget(label("Джерело: " + (os.path.basename(src) or src), "hint", wrap=True))
        lay.addWidget(label("Назва скіна", "muted"))
        self.name = QLineEdit()
        self.name.setMaxLength(40)
        self.name.setPlaceholderText("Наприклад: Моя Кіра")
        self.name.textEdited.connect(self._name_edited)
        lay.addWidget(self.name)
        self.where = label("", "hint", wrap=True)
        lay.addWidget(self.where)

        self.summary = label("Перевіряю файли…", "muted", wrap=True)
        lay.addWidget(self.summary)
        self.problem = label("", "err", wrap=True)
        self.problem.hide()
        lay.addWidget(self.problem)
        self.warns = label("", "warn", wrap=True)
        self.warns.hide()
        lay.addWidget(self.warns)

        row = QHBoxLayout()
        row.addWidget(label("Одразу використати цей скін", "strong"))
        row.addStretch(1)
        self.activate = Toggle(True)
        row.addWidget(self.activate)
        lay.addLayout(row)

        btns = QHBoxLayout()
        btns.addStretch(1)
        btns.addWidget(button("Скасувати", slot=self.reject))
        self.ok = button("Встановити", "primary", slot=self.install)
        self.ok.setEnabled(False)
        btns.addWidget(self.ok)
        lay.addLayout(btns)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(350)
        self._debounce.timeout.connect(self.check)
        QTimer.singleShot(0, self.check)

    # ---------- перевірка ----------
    def _name_edited(self, _text):
        self._named = True
        self._ready = False
        self.ok.setEnabled(False)
        self._debounce.start()

    def check(self):
        self._seq += 1
        seq = self._seq
        name = self.name.text().strip() if self._named else None
        self.ctx.post("/skins/inspect", {"paths": self.paths, "name": name or None},
                      then=lambda info: seq == self._seq and self._show(info),
                      fail=lambda text: seq == self._seq and self._fail(text))

    def _fail(self, text):
        self._ready = False
        self.ok.setEnabled(False)
        self.summary.setText("")
        self.problem.setText(text)
        self.problem.show()
        self.warns.hide()

    def _show(self, info):
        self.info = info
        if not self._named:
            self.name.setText(info["name"])
        emos = info["emotions"]
        kind = "кадри" if info["type"] == "frames" else "шари"
        self.summary.setText(f"Знайдено: {len(emos)} емоц. ({', '.join(emos[:8])}{'…' if len(emos) > 8 else ''}), "
                             f"{info['frames']} зображень {info['width']}×{info['height']}, {info['size_mb']} МБ ({kind}).")
        set_cls(self.summary, "ok")
        self.problem.hide()
        self.warns.setText("\n".join("• " + w for w in info.get("warnings", [])))
        self.warns.setVisible(bool(info.get("warnings")))
        if info["builtin"]:
            self.where.setText(f"Назва «{info['id']}» зайнята вбудованим скіном: оберіть іншу.")
            set_cls(self.where, "err")
            self._ready = False
        elif info["exists"]:
            self.where.setText(f"Скін «{info['id']}» уже є: його буде замінено новим.")
            set_cls(self.where, "warn")
            self._ready = True
        else:
            self.where.setText(f"Скін збережеться як «{info['id']}».")
            set_cls(self.where, "hint")
            self._ready = True
        self.ok.setEnabled(self._ready)

    # ---------- встановлення ----------
    def install(self):
        if not self._ready:
            return
        self.ok.setEnabled(False)
        self.ok.setText("Встановлюю…")
        info = self.info

        def done(res):
            self.result_info = res
            self.accept()

        def fail(text):
            self.ok.setText("Встановити")
            self.ok.setEnabled(True)
            self._fail(text)

        self.ctx.post("/skins/import", {"paths": self.paths, "name": self.name.text().strip() or None,
                                        "overwrite": bool(info["exists"] and info["user_owned"]),
                                        "activate": self.activate.isChecked()}, then=done, fail=fail)
