"""Профілі стрімерів: кілька персонажів, між якими можна перемикатися одним натисненням.

Профіль зберігає те, що робить стрімера окремою особою: характер, тему й опис ефіру, скін, голос (темп, гучність),
креативність моделі та підключення до платформ. Спільне для всіх (ключі, модерація, команди чату, модель ШІ)
у профіль не потрапляє. Файл `streamers.json` лежить поруч із програмою.

Перший профіль («за замовчуванням») створюється сам зі значень, що діють зараз, тож після оновлення програма
поводиться як раніше. Зміни, які користувач робить на вкладках «Аватар», «AI-мозок», «Голос» і «Ефір»,
потрапляють в активний профіль автоматично (див. Streamer._apply_settings у main.py).
"""
import json
import os
import re
import time
import uuid

from control import coerce, _get
from paths import APP_DIR

STREAMERS_PATH = os.path.join(APP_DIR, "streamers.json")
DEFAULT_NAME = "Кіра"                      # так звуть персонажа, який був у програмі до появи профілів
MAX_STREAMERS = 20
MAX_NAME = 40

# Налаштування, що належать профілю (імена ті самі, що в control.EDITABLE).
PLATFORM_KEYS = {"tiktok": "tiktok.username", "twitch": "twitch.channel", "youtube": "youtube.video_id"}
PROFILE_KEYS = (
    "persona_name", "stream_topic", "stream_context",
    "stage.skin", "tts.voice", "tts.rate", "tts.volume", "llm.temperature",
    *PLATFORM_KEYS.values(),
)
# Якщо в профілі ключа немає, ці значення очищаються при перемиканні; решта (скін, голос…) лишається як є.
BLANK = {"persona_name": "", "stream_topic": "", "stream_context": "",
         "tiktok.username": "", "twitch.channel": "", "youtube.video_id": ""}


class StreamerError(ValueError):
    """Зрозуміла користувачеві помилка (українською)."""


def clean_value(v):
    return "" if isinstance(v, str) and "ВСТАВТЕ" in v else v


def snapshot(cfg: dict) -> dict:
    """Значення профільних налаштувань, що діють зараз. Порожні й заготовки «ВСТАВТЕ_…» пропускаємо."""
    out = {}
    for key in PROFILE_KEYS:
        v = clean_value(_get(cfg, key))
        if v is None or v == "":          # порожнє не зберігаємо: так config.json лишається чинним, поки його не змінили з вікна
            continue
        out[key] = v
    return out


def validate_name(name) -> str:
    name = re.sub(r"\s+", " ", str(name or "")).strip()
    if not name:
        raise StreamerError("Впишіть ім'я стрімера")
    if len(name) > MAX_NAME:
        raise StreamerError(f"Ім'я задовге (до {MAX_NAME} символів)")
    return name


def clean_settings(settings: dict) -> dict:
    """Лишає лише профільні ключі й перевіряє їх так само, як налаштування з програми. Кидає StreamerError."""
    out = {}
    for key, value in (settings or {}).items():
        if key not in PROFILE_KEYS:
            continue
        try:
            out[key] = coerce(key, value)
        except ValueError as ex:
            raise StreamerError(str(ex)) from None
    return out


def read_active_settings(path: str = STREAMERS_PATH) -> dict:
    """Для config.load_config: налаштування активного профілю (або {}, якщо файлу ще немає чи він пошкоджений).
    Некоректні значення (наприклад, скін, якого вже немає) мовчки пропускаються."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        item = next(i for i in data["items"] if i["id"] == data["active"])
        raw = item["settings"]
    except (OSError, ValueError, KeyError, StopIteration, TypeError):
        return {}
    out = {}
    for key in PROFILE_KEYS:
        if key in raw:
            try:
                out[key] = coerce(key, raw[key])
            except ValueError:
                pass
    return out


class StreamerStore:
    def __init__(self, path: str = STREAMERS_PATH):
        self.path = path
        self.active = ""
        self.items = []                    # [{"id", "name", "settings", "created"}]
        self._load()

    # ---------- файл ----------
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            items = []
            for i in data.get("items", []):
                if isinstance(i, dict) and i.get("id") and i.get("name") and isinstance(i.get("settings", {}), dict):
                    items.append({"id": str(i["id"]), "name": str(i["name"])[:MAX_NAME],
                                  "settings": i.get("settings", {}), "created": i.get("created", 0)})
            self.items = items
            self.active = data.get("active") if any(i["id"] == data.get("active") for i in items) else \
                (items[0]["id"] if items else "")
        except (OSError, ValueError, AttributeError):
            self.items, self.active = [], ""

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"active": self.active, "items": self.items}, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def ensure(self, cfg: dict):
        """Якщо профілів ще немає, створює перший зі значень, що діють зараз, і робить його активним."""
        if self.items:
            return
        self.items = [{"id": "default", "name": DEFAULT_NAME, "settings": snapshot(cfg), "created": int(time.time())}]
        self.active = "default"
        try:
            self.save()
        except OSError as ex:
            print(f"⚠ Не вдалося зберегти streamers.json: {ex}")

    # ---------- читання ----------
    def get(self, sid):
        return next((i for i in self.items if i["id"] == sid), None)

    def current(self):
        return self.get(self.active)

    def payload(self) -> dict:
        return {"active": self.active, "max": MAX_STREAMERS,
                "items": [{"id": i["id"], "name": i["name"], "settings": dict(i["settings"]),
                           "active": i["id"] == self.active} for i in self.items]}

    # ---------- зміни ----------
    def _unique_name(self, name, skip_id=None):
        if any(i["name"].casefold() == name.casefold() and i["id"] != skip_id for i in self.items):
            raise StreamerError(f"Стрімер «{name}» уже є: оберіть інше ім'я")

    def create(self, name, settings) -> dict:
        name = validate_name(name)
        if len(self.items) >= MAX_STREAMERS:
            raise StreamerError(f"Забагато стрімерів (до {MAX_STREAMERS})")
        self._unique_name(name)
        item = {"id": "s" + uuid.uuid4().hex[:8], "name": name, "settings": clean_settings(settings),
                "created": int(time.time())}
        self.items.append(item)
        self.save()
        return item

    def rename(self, sid, name):
        item = self.get(sid)
        if not item:
            raise StreamerError("Такого стрімера немає")
        name = validate_name(name)
        self._unique_name(name, skip_id=sid)
        item["name"] = name
        self.save()

    def delete(self, sid):
        item = self.get(sid)
        if not item:
            raise StreamerError("Такого стрімера немає")
        if sid == self.active:
            raise StreamerError("Активного стрімера видалити не можна: спершу оберіть іншого")
        self.items.remove(item)
        self.save()

    def set_active(self, sid):
        if not self.get(sid):
            raise StreamerError("Такого стрімера немає")
        self.active = sid
        self.save()

    def update_active(self, patch: dict):
        """Записує в активний профіль зміни налаштувань (лише профільні ключі)."""
        item = self.current()
        if not item:
            return
        changed = {k: v for k, v in patch.items() if k in PROFILE_KEYS}
        if not changed:
            return
        item["settings"].update(changed)
        try:
            self.save()
        except OSError as ex:
            print(f"⚠ Не вдалося зберегти streamers.json: {ex}")
