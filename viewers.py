"""Пам'ять про глядачів (файл viewers.json).

Для кожного глядача зберігається: скільки разів писав і коли вперше/востаннє, що він сам про себе казав
(ім'я, місто, у що грає) і кілька останніх його розмов зі стрімером. Усе це стрімер отримує в промпті,
коли глядач пише знову, тож пам'ятає КОЖНОГО, а не лише постійних.

Приватність: зберігаються лише короткі уривки (до 100 знаків) і лише те, що людина сказала сама.
Вимкнути все: "viewers_memory": false. Не зберігати тексти розмов: "memory": {"store_text": false}.
Забути конкретну людину: Viewers.forget(нік). Старий формат файлу (лише лічильник і час) читається як є."""
import json
import os
import re
import time

_W = r"[A-Za-zА-Яа-яІіЇїЄєҐґ0-9'’\-]"
# Те, що глядач сказав про себе. Кожне значення проходить через _clean: лише літери, цифри, пробіл, дефіс.
_RX_NAME = re.compile(r"(?i:мене\s+звати|мене\s+кличуть|моє\s+ім['’]я|my\s+name\s+is)\s+([A-ZА-ЯІЇЄҐ]" + _W + r"{1,19})")
_RX_FROM = re.compile(r"(?i:\bя)\s+(?i:(з|зі|із))\s+([A-ZА-ЯІЇЄҐ]" + _W + r"{2,24})")
_RX_LIVE = re.compile(r"(?i:\bживу)\s+(?i:(в|у|на))\s+([A-ZА-ЯІЇЄҐ]" + _W + r"{2,24})")
_RX_GAME = re.compile(r"(?i:\bграю)\s+(?i:(?:в|у))\s+(" + _W + r"+(?:\s" + _W + r"+){0,2})")
_NOT_PLACE = {"Вами", "Вас", "Вам", "Тобою", "Тобі", "Вас", "Усіма", "Всіма", "Вами"}
_NOT_GAME = {"грі", "гру", "ігри", "ігор", "щось", "цю", "ту", "тебе", "вас", "тебя"}


def _clip(text, n=100):
    text = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f<>«»]+", " ", str(text or ""))).strip()
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _clean(value, n=30):
    return re.sub(r"[^\w '’\-]", "", str(value or ""), flags=re.U).strip()[:n]


def extract_facts(text):
    """{'name': ..., 'place': 'з Львова', 'games': ['Minecraft']} з повідомлення глядача (порожньо, якщо нічого немає)."""
    text = str(text or "")
    found = {}
    m = _RX_NAME.search(text)
    if m:
        found["name"] = _clean(m.group(1), 20)
    m = _RX_FROM.search(text) or _RX_LIVE.search(text)
    if m and m.group(2) not in _NOT_PLACE:
        found["place"] = _clean(f"{m.group(1)} {m.group(2)}")
    m = _RX_GAME.search(text)
    if m:
        words = m.group(1).split()
        game = [words[0]]                                    # «Dark Souls»: наступні слова лише з великої літери/цифри
        for w in words[1:]:
            if w[0].isupper() or w[0].isdigit():
                game.append(w)
            else:
                break
        game = _clean(" ".join(game))
        if game and game.lower() not in _NOT_GAME:
            found["games"] = [game]
    return found


class Viewers:
    def __init__(self, cfg, path="viewers.json", limit=5000):
        self.enabled = cfg.get("viewers_memory", True)
        mem = cfg.get("memory", {}) or {}
        self.keep_talks = int(mem.get("talks_per_viewer", 4))
        self.store_text = bool(mem.get("store_text", True))
        self.use_facts = bool(mem.get("facts", True))
        self.regular_after = int(mem.get("regular_after", 5))
        self.path, self.limit = path, limit
        self.data, self.dirty = {}, False
        if self.enabled and os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    self.data = json.load(f)
            except (OSError, ValueError):
                self.data = {}

    @staticmethod
    def _key(user):
        return (user or "").strip().lower()

    def touch(self, user):
        """Фіксує повідомлення. Повертає (скільки разів бачили ДО цього, секунд від минулого разу)."""
        key = self._key(user)
        if not self.enabled or not key:
            return 0, 0
        now = time.time()
        rec = self.data.get(key) or {"n": 0, "last": 0}
        before = rec.get("n", 0)
        since = now - rec["last"] if rec.get("last") else 0
        rec["n"], rec["last"] = before + 1, now
        rec.setdefault("first", now)
        rec["nick"] = (user or "").strip()[:30]
        self.data[key] = rec
        self.dirty = True
        if len(self.data) > self.limit:                       # забуваємо найменш знайомих і найдавніших
            order = sorted(self.data, key=lambda k: (self.data[k].get("n", 0) >= 5, self.data[k].get("last", 0)))
            for k in order[: len(self.data) - self.limit]:
                del self.data[k]
        return before, since

    def observe(self, user, text):
        """Запам'ятовує, що глядач сам про себе сказав (ім'я, місто, гра)."""
        rec = self.data.get(self._key(user))
        if not (self.enabled and self.use_facts and rec):
            return
        found = extract_facts(text)
        if not found:
            return
        facts = rec.setdefault("facts", {})
        for k, v in found.items():
            if k == "games":
                games = facts.setdefault("games", [])
                for g in v:
                    if g.lower() not in [x.lower() for x in games]:
                        games.append(g)
                facts["games"] = games[-3:]
            else:
                facts[k] = v
        self.dirty = True

    def add_talk(self, user, said, answer):
        """Зберігає розмову глядача зі стрімером (коротко). Лише відповіді моделі, не привітання."""
        rec = self.data.get(self._key(user))
        if not (self.enabled and self.store_text and rec):
            return
        talks = rec.setdefault("talks", [])
        talks.append([int(time.time()), _clip(said), _clip(answer)])
        rec["talks"] = talks[-self.keep_talks:]
        self.dirty = True

    def profile(self, user):
        """{'facts': {...}, 'talks': [[ts, said, answered], ...]} для промпту."""
        rec = self.data.get(self._key(user)) or {}
        return {"facts": rec.get("facts", {}), "talks": rec.get("talks", [])}

    def forget(self, user):
        if self.data.pop(self._key(user), None) is not None:
            self.dirty = True
            return True
        return False

    def save(self):
        if not (self.enabled and self.dirty):
            return
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False)
            os.replace(tmp, self.path)
            self.dirty = False
        except OSError as ex:
            print(f"(не вдалося зберегти viewers.json: {ex})")
