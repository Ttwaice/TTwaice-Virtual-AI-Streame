"""Слухач YouTube Live на pytchat (неофіційна бібліотека, pip install pytchat).

  повідомлення -> COMMENT;  Super Chat, Super Sticker, нові учасники каналу -> GIFT.
Налаштування в config.json:
  "youtube": {"video_id": "ID або повне посилання на трансляцію"}
Увага: pytchat давно не оновлювалась і може перестати працювати після змін у YouTube.
Тоді переписується лише цей файл (напр. на офіційний YouTube Data API з OAuth).
"""
import asyncio
import re
import time

from events import Event, Kind
from listeners.base import BaseListener, ListenerConfigError

BACKLOG_SECONDS = 30   # старіші повідомлення (історія чату при підключенні) ігноруємо


def extract_video_id(value: str):
    value = (value or "").strip()
    m = re.search(r"(?:v=|youtu\.be/|/live/|/shorts/|/embed/)([\w-]{11})", value)
    if m:
        return m.group(1)
    return value if re.fullmatch(r"[\w-]{11}", value) else None


class YouTubeListener(BaseListener):
    async def handle_item(self, item):
        ts = getattr(item, "timestamp", 0) or 0
        if ts and time.time() * 1000 - ts > BACKLOG_SECONDS * 1000:
            return
        user = item.author.name
        if item.type == "textMessage":
            if item.message.strip():
                await self.push(Event(Kind.COMMENT, user, item.message))
        elif item.type in ("superChat", "superSticker"):
            await self.push(Event(Kind.GIFT, user, item.message or "",
                                  {"amount": getattr(item, "amountString", "") or "Super Chat"}))
        elif item.type == "newSponsor":                      # нове членство в каналі
            await self.push(Event(Kind.GIFT, user, "", {"amount": "нове членство в каналі"}))

    async def run(self):
        video_id = extract_video_id(self.cfg.get("youtube", {}).get("video_id"))
        if not video_id:
            raise ListenerConfigError('не вказано "youtube": {"video_id": "..."} у config.json')
        import pytchat  # pip install pytchat

        while True:
            try:
                print(f"YouTube: підключаюсь до трансляції {video_id} ...")
                self.set_status("ing")
                chat = pytchat.create(video_id=video_id, interruptable=False)
                print("YouTube: підключено, слухаю чат.")
                self.set_status("on")
                while chat.is_alive():
                    data = await asyncio.to_thread(chat.get)
                    for item in getattr(data, "items", []):   # .items — без штучних пауз sync_items()
                        await self.handle_item(item)
                    await asyncio.sleep(1)
                print("YouTube: чат закрито (ефір завершено чи ще не почався). Повторю за 30 с.")
                self.set_status("err", "Чат закрито: ефір завершено або ще не почався")
            except Exception as ex:
                print(f"YouTube: помилка ({ex}). Повторю за 30 с.")
                self.set_status("err", f"Помилка: {ex}")
            await asyncio.sleep(30)
        # TODO: лічильник лайків/глядачів — окремим таймером через YouTube Data API
