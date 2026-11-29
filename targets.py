"""Розбір посилання / ніка з поля «Посилання на трансляцію» у програмі."""
import re

from listeners.youtube import extract_video_id


def parse_target(platform: str, value: str) -> dict:
    """Повертає фрагмент конфігу для слухача або кидає ValueError з текстом для користувача."""
    value = (value or "").strip()
    p = (platform or "").lower()
    if p == "tiktok":
        m = re.search(r"tiktok\.com/@([\w.]+)", value) or re.fullmatch(r"@?([\w.]{2,24})", value)
        if not m:
            raise ValueError("Невірне посилання. Приклад: https://www.tiktok.com/@користувач/live")
        return {"tiktok": {"username": "@" + m.group(1)}}
    if p == "twitch":
        m = re.search(r"twitch\.tv/(\w{3,25})", value) or re.fullmatch(r"@?(\w{3,25})", value)
        if not m:
            raise ValueError("Невірне посилання. Приклад: https://www.twitch.tv/назва_каналу")
        return {"twitch": {"channel": m.group(1).lower()}}
    if p == "youtube":
        vid = extract_video_id(value)
        if not vid:
            raise ValueError("Невірне посилання. Приклад: https://www.youtube.com/watch?v=XXXXXXXXXXX")
        return {"youtube": {"video_id": vid}}
    raise ValueError(f"Невідома платформа: {platform}")
