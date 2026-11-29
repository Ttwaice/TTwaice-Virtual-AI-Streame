import asyncio

from events import Event, Kind
from listeners.base import BaseListener

HELP = """Тестовий режим (замість реального чату):
  просто текст            -> коментар із чату
  /gift Імʼя 5$ текст     -> донат
  /likes 1000             -> мілестоун лайків
  /pause /resume /clear   -> пауза / продовжити / очистити чергу
  /status                 -> стан програми
  /quit                   -> вихід"""


class ConsoleListener(BaseListener):
    async def run(self):
        print(HELP)
        while True:
            line = (await asyncio.to_thread(input, "")).strip()
            if not line:
                continue
            if self.command and await self.command(line):
                continue
            if line == "/quit":
                raise SystemExit
            if line.startswith("/gift"):
                parts = line.split(maxsplit=3)
                user = parts[1] if len(parts) > 1 else "Глядач"
                amount = parts[2] if len(parts) > 2 else ""
                text = parts[3] if len(parts) > 3 else ""
                await self.push(Event(Kind.GIFT, user, text, {"amount": amount}))
            elif line.startswith("/likes"):
                parts = line.split()
                count = parts[1] if len(parts) > 1 else "1000"
                await self.push(Event(Kind.LIKE, extra={"count": count}))
            else:
                await self.push(Event(Kind.COMMENT, "Глядач", line, {"source": "console"}))
