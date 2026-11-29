"""Слухач Twitch: читає чат через IRC (без бібліотек, без логіну).

  повідомлення -> COMMENT;  біти, підписки, подаровані підписки, рейди -> GIFT.
Налаштування в config.json:
  "twitch": {"channel": "назва_каналу", "ignore_users": ["nightbot"]}
Для ЧИТАННЯ чату вхід в акаунт не потрібен (анонімний режим). Бот у чат нічого не пише.
"""
import asyncio
import random

from events import Event, Kind
from listeners.base import BaseListener, ListenerConfigError

HOST, PORT = "irc.chat.twitch.tv", 6697
DEFAULT_IGNORE = ["nightbot", "streamelements", "streamlabs", "moobot", "fossabot"]
_ESC = {":": ";", "s": " ", "\\": "\\", "r": "\r", "n": "\n"}


def unescape(value: str) -> str:
    """Розкодовує спецсимволи в значеннях IRC-тегів (\\s = пробіл тощо)."""
    out, i = [], 0
    while i < len(value):
        c = value[i]
        if c == "\\" and i + 1 < len(value):
            out.append(_ESC.get(value[i + 1], value[i + 1]))
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def parse_irc(line: str):
    """-> (tags: dict, prefix: str, command: str, params: list)"""
    tags = {}
    if line.startswith("@"):
        raw, _, line = line.partition(" ")
        for pair in raw[1:].split(";"):
            k, _, v = pair.partition("=")
            tags[k] = unescape(v)
    prefix = ""
    if line.startswith(":"):
        prefix, _, line = line[1:].partition(" ")
    if " :" in line:
        head, _, trailing = line.partition(" :")
        parts = head.split(" ") + [trailing]
    else:
        parts = line.split(" ")
    return tags, prefix, parts[0], parts[1:]


class TwitchListener(BaseListener):
    def __init__(self, cfg, push):
        super().__init__(cfg, push)
        t = cfg.get("twitch", {})
        self.channel = (t.get("channel") or "").strip().lstrip("#@").lower()
        self.ignore = {u.lower() for u in t.get("ignore_users", DEFAULT_IGNORE)}
        self._announced = False

    @staticmethod
    def _user(tags, prefix) -> str:
        return tags.get("display-name") or prefix.split("!")[0] or "Глядач"

    async def handle_line(self, line: str, writer=None):
        tags, prefix, cmd, params = parse_irc(line)

        if cmd == "PING":
            if writer:
                writer.write(f"PONG :{params[0] if params else 'tmi.twitch.tv'}\r\n".encode())
                await writer.drain()
        elif cmd == "RECONNECT":
            raise ConnectionError("Twitch просить перепідключитись")
        elif cmd in ("ROOMSTATE", "366") and not self._announced:
            self._announced = True
            print(f"Twitch: підключено до чату #{self.channel}, слухаю.")
            self.set_status("on")
        elif cmd == "PRIVMSG" and len(params) >= 2:
            user = self._user(tags, prefix)
            if user.lower() in self.ignore:
                return
            text = params[1]
            if text.startswith("\x01ACTION"):                 # повідомлення «/me ...»
                text = text[len("\x01ACTION"):].strip("\x01 ")
            bits = tags.get("bits")
            if bits and bits.isdigit():
                await self.push(Event(Kind.GIFT, user, text, {"amount": f"{bits} бітів"}))
            elif text.strip():
                await self.push(Event(Kind.COMMENT, user, text))
        elif cmd == "USERNOTICE":
            user = self._user(tags, prefix)
            text = params[1] if len(params) >= 2 else ""
            kind = tags.get("msg-id", "")
            if kind in ("sub", "resub"):
                months = tags.get("msg-param-cumulative-months", "")
                amount = f"підписка ({months} міс.)" if months and kind == "resub" else "підписка"
            elif kind in ("subgift", "anonsubgift"):
                amount = "подарована підписка"
            elif kind == "submysterygift":
                amount = f"{tags.get('msg-param-mass-gift-count', '')} подарованих підписок".strip()
            elif kind == "raid":
                amount = f"рейд із {tags.get('msg-param-viewerCount', '?')} глядачів"
            else:
                return
            await self.push(Event(Kind.GIFT, user, text, {"amount": amount}))

    async def _session(self):
        reader, writer = await asyncio.open_connection(HOST, PORT, ssl=True)
        self._announced = False
        try:
            nick = f"justinfan{random.randint(10000, 99999)}"    # анонімний користувач
            for cmd in ("CAP REQ :twitch.tv/tags twitch.tv/commands", "PASS SCHMOOPIIE",
                        f"NICK {nick}", f"JOIN #{self.channel}"):
                writer.write((cmd + "\r\n").encode())
            await writer.drain()
            while True:
                raw = await asyncio.wait_for(reader.readline(), 400)   # Twitch шле PING ~кожні 5 хв
                if not raw:
                    raise ConnectionError("сервер закрив з'єднання")
                await self.handle_line(raw.decode("utf-8", "replace").rstrip("\r\n"), writer)
        finally:
            writer.close()

    async def run(self):
        if not self.channel or "ВСТАВТЕ" in self.channel.upper():
            raise ListenerConfigError('не вказано "twitch": {"channel": "назва_каналу"} у config.json')
        while True:
            try:
                print(f"Twitch: підключаюсь до #{self.channel} ...")
                self.set_status("ing")
                await self._session()
            except (OSError, ConnectionError, asyncio.IncompleteReadError) as ex:
                print(f"Twitch: з'єднання втрачено ({ex}). Повторю за 10 с.")
                self.set_status("err", f"З'єднання втрачено: {ex}")
            await asyncio.sleep(10)
