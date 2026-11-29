"""Слухач TikTok LIVE на бібліотеці TikTokLive (неофіційна, pip install TikTokLive).

Читає ефір будь-якого акаунта, який зараз у прямому ефірі:
  коментар -> COMMENT,  подарунок -> GIFT,  кожні N лайків -> LIKE.
Налаштування в config.json:
  "listener": "tiktok",
  "tiktok": {"username": "@нік_акаунта", "sign_api_key": ""},
  "like_milestone": 1000
"""
import asyncio

from events import Event, Kind
from listeners.base import BaseListener, ListenerConfigError


class TikTokListener(BaseListener):
    def __init__(self, cfg, push):
        super().__init__(cfg, push)
        self.milestone = max(1, int(cfg.get("like_milestone", 1000)))
        self.next_like_goal = None       # наступний поріг лайків (1000, 2000, ...)

    # ---------- обробники подій (окремо від мережі, щоб легко тестувати) ----------
    @staticmethod
    def _name(ev) -> str:
        user = getattr(ev, "user", None)
        return (getattr(user, "nickname", None) or getattr(user, "unique_id", None)
                or "Глядач")

    async def on_comment(self, ev):
        text = getattr(ev, "comment", "") or ""
        if text.strip():
            await self.push(Event(Kind.COMMENT, self._name(ev), text))

    async def on_gift(self, ev):
        if getattr(ev, "streaking", False):
            return                       # серія подарунків ще триває — чекаємо її кінця
        gift = getattr(ev, "gift", None)
        name = getattr(gift, "name", None) or "подарунок"
        amount = f"{name} x{getattr(ev, 'repeat_count', 1) or 1}"
        await self.push(Event(Kind.GIFT, self._name(ev), "", {"amount": amount}))

    async def on_room_users(self, ev):
        """TikTok періодично шле, скільки людей зараз дивляться ефір (поле total; старі версії: m_total)."""
        for field in ("total", "m_total", "viewer_count"):
            n = getattr(ev, field, None)
            if isinstance(n, int) and n >= 0:
                self.report_viewers(n)
                return

    async def on_like(self, ev):
        total = int(getattr(ev, "total", 0) or 0)
        if self.next_like_goal is None:  # перший сигнал: рахуємо від поточної позначки
            self.next_like_goal = (total // self.milestone + 1) * self.milestone
            return
        if total >= self.next_like_goal:
            reached = (total // self.milestone) * self.milestone
            self.next_like_goal = reached + self.milestone
            await self.push(Event(Kind.LIKE, extra={"count": reached}))

    # ---------- підключення ----------
    def _make_client(self, username):
        from TikTokLive import TikTokLiveClient
        from TikTokLive.events import CommentEvent, ConnectEvent, GiftEvent, LikeEvent, RoomUserSeqEvent

        client = TikTokLiveClient(unique_id=username)

        async def on_connect(_ev):
            print("TikTok: підключено, слухаю чат.")
            self.set_status("on")

        client.add_listener(ConnectEvent, on_connect)
        client.add_listener(CommentEvent, self.on_comment)
        client.add_listener(GiftEvent, self.on_gift)
        client.add_listener(LikeEvent, self.on_like)
        client.add_listener(RoomUserSeqEvent, self.on_room_users)
        return client

    async def run(self):
        from TikTokLive.client.errors import SignatureRateLimitError, UserOfflineError
        from TikTokLive.client.web.web_settings import WebDefaults

        t = self.cfg.get("tiktok", {})
        username = (t.get("username") or "").strip()
        if not username or "ВСТАВТЕ" in username:
            raise ListenerConfigError('не вказано "tiktok": {"username": "@нік"} у config.json')
        if t.get("sign_api_key"):
            WebDefaults.tiktok_sign_api_key = t["sign_api_key"]

        while True:
            delay = 20
            try:
                print(f"TikTok: підключаюсь до {username} ...")
                self.set_status("ing")
                await self._make_client(username).connect()   # чекає, поки з'єднання живе
                print("TikTok: з'єднання закрито.")
                self.set_status("err", "З'єднання закрито")
            except UserOfflineError:
                print("TikTok: цей акаунт зараз не в прямому ефірі. Повторю за 30 с.")
                self.set_status("err", "Цей акаунт зараз не в прямому ефірі")
                delay = 30
            except SignatureRateLimitError as ex:
                print(f"TikTok: ліміт сервера підписів, потрібна пауза ({ex}).")
                self.set_status("err", "Ліміт сервера підписів TikTok, повторю пізніше")
                delay = 60
            except Exception as ex:                           # мережа, зміни в TikTok тощо
                print(f"TikTok: помилка підключення: {ex}")
                self.set_status("err", f"Помилка підключення: {ex}")
            self.next_like_goal = None
            await asyncio.sleep(delay)
