import array
import asyncio
import hashlib
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

from subtitles import Subtitles

_SENT = re.compile(r"(?<=[.!?…])\s+")
from paths import APP_DIR
_BASE = Path(APP_DIR)
_RATE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*%\s*$")

# Стани однієї репліки (одного виклику speak / speak_stream), про які дізнається Core.
QUEUED, GENERATING, PLAYING, COMPLETED, FAILED = "queued", "generating", "playing", "completed", "failed"


def _percent(value) -> float:
    m = _RATE.match(str(value or ""))
    return float(m.group(1)) if m else 0.0


def rate_to_length_scale(rate: str) -> float:
    """"+20%" (формат edge-tts) -> length_scale для Piper: швидше = менше число."""
    speed = 1 + _percent(rate) / 100
    return round(1 / min(max(speed, 0.5), 2.0), 3)


def volume_to_factor(volume: str) -> float:
    """"-30%" -> множник амплітуди 0.7 (для голосів, які не вміють гучність самі)."""
    return round(min(max(1 + _percent(volume) / 100, 0.0), 2.0), 3)


def normalize_percent(value, name: str) -> str:
    """edge-tts приймає лише рядки виду "+10%" / "-10%". Зайве виправляємо, зламане замінюємо на "+0%"."""
    s = "+0%" if value is None else str(value).strip()
    if re.fullmatch(r"\d+%", s):
        s = "+" + s
    if re.fullmatch(r"[+-]\d+%", s):
        return s
    print(f"⚠ tts.{name} = «{value}» — потрібен вигляд +10% або -10%; використовую +0%.")
    return "+0%"


def explain_error(ex: BaseException) -> str:
    """Людське пояснення помилки озвучення (для консолі і для стану failed)."""
    if isinstance(ex, asyncio.CancelledError):
        return "скасовано"
    if isinstance(ex, (FileNotFoundError, PermissionError, IsADirectoryError)):
        return str(ex)
    net = isinstance(ex, (OSError, TimeoutError, asyncio.TimeoutError)) or \
        type(ex).__module__.split(".")[0] == "aiohttp"
    if net:
        return ("немає зв'язку з сервісом edge-tts або він відхилив запит — перевірте інтернет "
                f"і дату/час на комп'ютері ({type(ex).__name__}: {ex})")
    return str(ex) or type(ex).__name__


def scale_wav(path: str, factor: float):
    """Змінює гучність 16-бітного WAV (потрібно для Piper будь-якої версії)."""
    if abs(factor - 1.0) < 0.01:
        return
    with wave.open(path, "rb") as r:
        params, frames = r.getparams(), r.readframes(r.getnframes())
    if params.sampwidth != 2:
        return
    a = array.array("h")
    a.frombytes(frames)
    if sys.byteorder == "big":
        a.byteswap()
    a = array.array("h", (max(-32768, min(32767, int(x * factor))) for x in a))
    if sys.byteorder == "big":
        a.byteswap()
    with wave.open(path, "wb") as w:
        w.setparams(params)
        w.writeframes(a.tobytes())


_PITCH = re.compile(r"^\s*([+-]\d{1,3})\s*Hz\s*$", re.I)


def add_percent(base: str, extra) -> str:
    """"+0%" і "+8%" -> "+8%": додає зміну темпу до основного темпу голосу (в межах ±100%)."""
    total = max(-100.0, min(100.0, _percent(base) + (_percent(extra) if extra else 0.0)))
    return f"{int(round(total)):+d}%"


def normalize_pitch(value):
    """"+4Hz" -> "+4Hz", усе інше -> None (тон не змінюємо)."""
    m = _PITCH.match(str(value or ""))
    return f"{int(m.group(1)):+d}Hz" if m else None


def _tmp(suffix):
    fd, path = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    return path


def split_sentences(text: str, min_len: int = 25):
    """Ділить текст на речення; зовсім короткі приклеює до сусіднього."""
    parts = [p.strip() for p in _SENT.split(text) if p.strip()]
    out = []
    for p in parts:
        if out and len(out[-1]) < min_len:
            out[-1] += " " + p
        else:
            out.append(p)
    return out or [text]


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


class Voice:
    """Озвучення по реченнях: поки звучить одне, наступні вже генеруються.
    Основний голос — edge-tts (чоловічий uk-UA-OstapNeural). Якщо він відмовляє, вмикається
    запасний: локальний Piper (офлайн, без лімітів, чоловічий голос), а якщо Piper не
    встановлено — gTTS (єдиний голос, не чоловічий; лише щоб стрім не мовчав).
    Звук іде в аватар (браузер/OBS); якщо сторінка не відкрита — локально через pygame.

    Core може передати on_state(state, event_id, **info) і отримувати стани репліки:
    queued -> generating -> playing -> completed | failed (info["reason"] пояснює причину,
    info["interrupted"] — репліку перебито подарунком). Помилка зворотного виклику озвучення не ламає."""

    def __init__(self, cfg, stage=None, on_state=None):
        tts = cfg["tts"]
        self.stage = stage
        self.on_state = on_state
        self.subs = Subtitles(cfg.get("subtitles_file", "subtitles.txt"))   # текст для OBS
        self.last_error = None               # остання причина збою (рядок) — для діагностики
        self.mode = cfg.get("stage", {}).get("audio", "browser")   # "browser" | "local"
        self.voice = tts["voice"]
        self.rate = normalize_percent(tts.get("rate"), "rate")
        self.volume = normalize_percent(tts.get("volume"), "volume")
        self.fallback = tts.get("fallback", "piper")                # "piper" | "gtts" | "" (вимкнено)
        self.piper_model = tts.get("piper_model", "models/uk_UA-ukrainian_tts-medium.onnx")
        self.piper_speaker = tts.get("piper_speaker", "mykyta")     # ім'я або номер голосу в моделі
        self.cache_on = bool(tts.get("cache", False))               # кеш озвучених речень на диску
        self.cache_dir = Path(tts.get("cache_dir") or (_BASE / "cache" / "tts"))
        self.cache_max = int(tts.get("cache_max_files", 300))
        self.styles = tts.get("emotion_style") or {}                # емоція -> {"rate": "+8%", "pitch": "+4Hz"}
        self._no_avatar_warned = 0.0
        self._edge_fails = 0
        self._edge_down_until = 0.0
        self._pygame = None
        self._piper = None                   # (PiperVoice, speaker_id) після завантаження
        self._piper_error = None             # чому Piper недоступний (пояснення, друкується раз)
        self._piper_lock = threading.Lock()  # espeak усередині Piper не потокобезпечний
        if self.fallback == "piper":
            self._report_fallback()

    def _emit(self, state, event_id, **info):
        if state == FAILED:
            self.last_error = info.get("reason")
        if self.on_state:
            try:
                self.on_state(state, event_id, **info)
            except Exception as ex:
                print(f"(помилка в обробнику стану голосу: {ex})")

    def _report_fallback(self):
        try:
            self._load_piper()
            print(f"Запасний голос: Piper («{self.piper_speaker}», локально, без лімітів).")
        except Exception as ex:
            print(f"⚠ Piper недоступний: {ex}\n"
                  "  Основний голос працює, але якщо edge-tts відмовить, запасним буде gTTS (не чоловічий).\n"
                  "  Як увімкнути Piper — див. README, розділ «Голос».")

    # ---------- Piper (локальний запасний голос) ----------
    def _load_piper(self):
        if self._piper:
            return self._piper
        if self._piper_error:
            raise self._piper_error
        try:
            try:
                from piper import PiperVoice
            except ImportError:
                raise RuntimeError("не встановлено бібліотеку (python -m pip install piper-tts)")
            model = Path(self.piper_model)
            if not model.is_absolute():
                model = _BASE / model
            if not model.is_file():
                raise RuntimeError(f"немає файлу моделі {model.name} (запустіть python get_piper_voice.py)")
            voice = PiperVoice.load(str(model))
            speakers = getattr(voice.config, "speaker_id_map", None) or {}
            sid = None
            if speakers:
                key = str(self.piper_speaker)
                if key in speakers:
                    sid = speakers[key]
                elif key.isdigit():
                    sid = int(key)
                else:
                    raise RuntimeError(f"у моделі немає голосу «{key}»; є: {', '.join(speakers)}")
            self._piper = (voice, sid)
            return self._piper
        except Exception as ex:
            self._piper_error = ex if isinstance(ex, RuntimeError) else RuntimeError(str(ex))
            raise self._piper_error

    def _synth_piper(self, text, path, style=None):
        voice, sid = self._load_piper()
        scale = rate_to_length_scale(add_percent(self.rate, style.get("rate")) if style else self.rate)
        with self._piper_lock:
            with wave.open(path, "wb") as wf:
                if hasattr(voice, "synthesize_wav"):          # piper-tts 1.3+
                    from piper import SynthesisConfig
                    voice.synthesize_wav(text, wf, syn_config=SynthesisConfig(
                        speaker_id=sid, length_scale=scale))
                else:                                          # piper-tts 1.2
                    voice.synthesize(text, wf, speaker_id=sid, length_scale=scale)
        if os.path.getsize(path) < 200:
            raise RuntimeError("Piper повернув порожнє аудіо")
        scale_wav(path, volume_to_factor(self.volume))

    # ---------- синтез ----------
    async def _to_tmp(self, suffix, fn):
        """Створює тимчасовий файл, викликає fn(path); при будь-якій помилці файл прибирається.
        Порожній файл вважається помилкою: «файл створено» ще не означає «звук є»."""
        path = _tmp(suffix)
        try:
            await fn(path)
            if os.path.getsize(path) == 0:
                raise RuntimeError("синтез повернув порожній файл")
            return path
        except BaseException:
            _remove(path)
            raise

    async def _synth_edge(self, text, path, style=None):
        import edge_tts
        rate, kw = self.rate, {}
        if style:                                    # інтонація під емоцію: трохи швидше/повільніше, вище/нижче
            rate = add_percent(self.rate, style.get("rate"))
            pitch = normalize_pitch(style.get("pitch"))
            if pitch:
                kw["pitch"] = pitch
        await edge_tts.Communicate(text, self.voice, rate=rate, volume=self.volume, **kw).save(path)

    # ---------- кеш озвучених речень ----------
    def _style(self, emotion):
        st = self.styles.get(emotion) if emotion else None
        return st if isinstance(st, dict) and st else None

    def _cache_file(self, text, style):
        key = f"{self.voice}|{self.rate}|{self.volume}|{sorted((style or {}).items())}|{text}"
        return self.cache_dir / (hashlib.sha1(key.encode("utf-8")).hexdigest() + ".mp3")

    def _cache_get(self, text, style):
        """Копія готового файлу (його видалять після відтворення, а оригінал лишається) або None."""
        if not self.cache_on:
            return None
        f = self._cache_file(text, style)
        try:
            if f.is_file() and f.stat().st_size > 200:
                path = _tmp(".mp3")
                shutil.copyfile(f, path)
                os.utime(f, None)                    # «свіжий» — довше житиме в кеші
                return path
        except OSError:
            pass
        return None

    def _cache_put(self, text, style, path):
        if not self.cache_on or len(text) > 140:
            return
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, self._cache_file(text, style))
            files = sorted(self.cache_dir.glob("*.mp3"), key=lambda p: p.stat().st_mtime)
            for old in files[:-self.cache_max]:
                old.unlink()
        except OSError:
            pass

    async def warm_cache(self, texts, limit=60):
        """Озвучує готові фрази наперед (у фоні, повільно), щоб потім вони звучали миттєво й без інтернету."""
        if not self.cache_on:
            return
        done = 0
        for text in texts:
            for s in split_sentences(text):
                if done >= limit or time.time() < self._edge_down_until:
                    return
                if self._cache_file(s, None).exists():
                    continue
                try:
                    path = await self._to_tmp(".mp3", lambda p, s=s: self._synth_edge(s, p))
                except Exception:
                    return                           # edge-tts недоступний — кешу просто не буде
                self._cache_put(s, None, path)
                _remove(path)
                done += 1
                await asyncio.sleep(0.3)

    async def _synth_gtts(self, text, path):
        from gtts import gTTS            # pip install gTTS  (гучність не підтримує)
        lang = (self.voice.split("-")[0] or "uk")
        await asyncio.to_thread(lambda: gTTS(text=text, lang=lang).save(path))

    async def _synth_fallback(self, text, style=None):
        if not self.fallback:
            raise RuntimeError("запасний голос вимкнено")
        if self.fallback == "piper" and (self._piper or not self._piper_error):
            try:
                extra = (style,) if style else ()
                return await self._to_tmp(".wav", lambda p: asyncio.to_thread(self._synth_piper, text, p, *extra))
            except Exception as ex:
                print(f"(Piper не спрацював: {ex}; пробую gTTS)")
                self._piper_error = self._piper_error or RuntimeError(str(ex))
        return await self._to_tmp(".mp3", lambda p: self._synth_gtts(text, p))

    async def _synth(self, text, style=None):
        cached = self._cache_get(text, style)
        if cached:
            return cached
        if time.time() >= self._edge_down_until:
            try:
                if style:
                    path = await self._to_tmp(".mp3", lambda p: self._synth_edge(text, p, style))
                else:
                    path = await self._to_tmp(".mp3", lambda p: self._synth_edge(text, p))
                self._edge_fails = 0
                self._cache_put(text, style, path)
                return path
            except Exception as ex:
                self._edge_fails += 1
                print(f"(edge-tts не спрацював: {explain_error(ex)})")
                if not self.fallback:
                    raise RuntimeError(explain_error(ex)) from ex
                if self._edge_fails >= 2:
                    self._edge_down_until = time.time() + 300
                    print("(перемикаюсь на запасний голос на 5 хвилин)")
        return await self._synth_fallback(text, style)

    # ---------- відтворення ----------
    async def speak(self, text: str, emotion=None, event_id=None) -> bool:
        """Озвучує репліку. True — відтворено (навіть якщо перебито), False — нічого озвучувати
        (порожній текст). Помилки синтезу й відтворення викидаються як виняток; стан failed надсилається."""
        if not text or not text.strip():
            self._emit(QUEUED, event_id)
            self._emit(FAILED, event_id, reason="порожній текст")
            return False

        async def one_by_one():
            for s in split_sentences(text):
                yield s
        return await self.speak_stream(one_by_one(), emotion, event_id=event_id)

    async def speak_stream(self, sentences, emotion=None, should_stop=None, event_id=None) -> bool:
        """sentences — асинхронний генератор речень. Синтез наступних іде, поки грає поточне.
        should_stop() перевіряється після кожного речення (так подарунок перебиває розмову)."""
        should_stop = should_stop or (lambda: False)
        sem = asyncio.Semaphore(3)               # не більше 3 запитів до сервісу одночасно
        style = self._style(emotion)
        q = asyncio.Queue()
        played, interrupted, generating = 0, False, False
        self._emit(QUEUED, event_id)

        async def synth(s):
            nonlocal generating
            async with sem:
                if not generating:
                    generating = True
                    self._emit(GENERATING, event_id)
                return await (self._synth(s, style) if style else self._synth(s))

        async def producer():
            try:
                async for s in sentences:
                    if s and s.strip():          # порожні речення не озвучуємо
                        q.put_nowait((s, asyncio.create_task(synth(s))))
            finally:
                q.put_nowait(None)

        prod = asyncio.create_task(producer())
        items = []
        try:
            while True:
                item = await q.get()
                if item is None:
                    break
                items.append(item)
                s, task = item
                path = await task
                if played == 0:
                    self._emit(PLAYING, event_id)
                try:
                    await self._play(path, s, emotion)
                finally:
                    _remove(path)
                played += 1
                if should_stop():
                    interrupted = True
                    break
            if prod.done() and not prod.cancelled() and prod.exception():
                raise prod.exception()           # помилка генерації тексту не має губитись
        except BaseException as ex:
            self._emit(FAILED, event_id, reason=explain_error(ex))
            raise
        finally:
            prod.cancel()
            await asyncio.gather(prod, return_exceptions=True)
            while not q.empty():
                item = q.get_nowait()
                if item:
                    items.append(item)
            for _, t in items:                   # прибираємо недограні файли
                if not t.done():
                    t.cancel()
                elif not t.cancelled() and t.exception() is None:
                    _remove(t.result())
        if played == 0:
            self._emit(FAILED, event_id, reason="порожній текст")
            return False
        self._emit(COMPLETED, event_id, interrupted=interrupted)
        return True

    async def _play(self, path, text, emotion):
        if not os.path.isfile(path):
            raise FileNotFoundError(f"аудіофайл зник до відтворення: {os.path.basename(path)}")
        self.subs.show(text)                                   # субтитр: поки речення звучить
        try:
            if self.mode == "browser" and self.stage and self.stage.has_viewers():
                if await self.stage.say(path, text, emotion) is False:     # аватар закрили посеред репліки
                    await asyncio.to_thread(self._play_local, path)
            else:
                if self.mode == "browser" and self.stage and time.time() - self._no_avatar_warned > 120:
                    self._no_avatar_warned = time.time()
                    print("⚠ Сторінка аватара не відкрита (OBS Browser Source), тому звучу через динаміки комп'ютера. "
                          "Відкрийте адресу аватара в OBS.")
                await asyncio.to_thread(self._play_local, path)
        finally:
            self.subs.clear()

    def _play_local(self, path):
        if self._pygame is None:
            try:
                import pygame
                pygame.mixer.init()
                self._pygame = pygame
            except Exception as ex:
                # Не вдаємо, що відтворили: Core має побачити збій, а не «успіх» без звуку.
                raise RuntimeError("сторінка аватара не відкрита, а локальне відтворення недоступне "
                                   f"({ex}); відкрийте {self.stage.url if self.stage else 'сторінку аватара'} "
                                   "в OBS або встановіть pygame-ce")
        m = self._pygame.mixer.music
        m.load(path)
        m.play()
        while m.get_busy():
            self._pygame.time.Clock().tick(20)
        m.unload()
