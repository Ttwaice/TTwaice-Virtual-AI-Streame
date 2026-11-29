"""Текстові файли для OBS («Текст із файлу»): субтитри того, що зараз каже стрімер, і мітка «AI-аватар»."""
import os

from paths import APP_DIR


def _path(name):
    return name if os.path.isabs(name) else os.path.join(APP_DIR, name)


def _write(path, text):
    """Атомарний запис, щоб OBS ніколи не прочитав половину тексту. Збій запису не валить програму."""
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
        return True
    except OSError:
        try:                                   # на Windows файл може бути зайнятий OBS — пишемо напряму
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            return True
        except OSError:
            return False


class Subtitles:
    def __init__(self, filename="subtitles.txt"):
        self.path = _path(filename) if filename else None

    @property
    def enabled(self):
        return bool(self.path)

    def show(self, text):
        if self.path:
            _write(self.path, (text or "").strip())

    def clear(self):
        if self.path:
            _write(self.path, "")


def write_label(text, filename="ai_label.txt"):
    """Постійна мітка «AI-аватар» (вимога платформ щодо розкриття ШІ). Порожній текст — нічого не пише."""
    if text and filename:
        return _write(_path(filename), str(text).strip())
    return False
