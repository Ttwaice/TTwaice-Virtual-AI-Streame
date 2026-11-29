class ListenerConfigError(Exception):
    """Слухач не налаштований (немає ніка, ID тощо) — його просто пропускаємо."""


class BaseListener:
    """Усі джерела подій (консоль, TikTok, YouTube, Twitch...) наслідують цей клас.

    push — це async-функція, яка кладе Event у чергу стрімера.
    set_status — слухач повідомляє програмі стан підключення: "ing" | "on" | "err" | "off".
    """

    def __init__(self, cfg, push):
        self.cfg = cfg
        self.push = push
        self.status = "off"
        self.status_msg = ""
        self.on_status = None          # сюди програма підписується на зміни стану
        self.command = None            # async-обробник команд керування (/pause, /quit...) — підставляє програма
        self.on_viewers = None         # сюди програма підписується, щоб знати, скільки глядачів зараз в ефірі

    def report_viewers(self, count):
        """Слухач платформи повідомляє поточну кількість глядачів (для антиспаму, див. moderation.py)."""
        if self.on_viewers:
            try:
                self.on_viewers(int(count))
            except (TypeError, ValueError):
                pass

    def set_status(self, state: str, msg: str = ""):
        self.status, self.status_msg = state, msg
        if self.on_status:
            self.on_status(state, msg)

    async def run(self):
        raise NotImplementedError
