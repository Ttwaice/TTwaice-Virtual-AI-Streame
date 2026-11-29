"""Слухач мікрофона: ведучий говорить, Whisper розпізнає, стрімер відповідає (як на коментар із чату).

Як це працює: мікрофон -> Segmenter (ріже на фрази за паузами) -> Whisper (текст) -> Event(COMMENT, source="voice").
Поки стрімер сам говорить (або думає), мікрофон «глухий», щоб він не чув власний голос із колонок."""
import asyncio
import time

from events import Event, Kind
from listeners.base import BaseListener, ListenerConfigError
from whisper_stt import (SAMPLE_RATE, Segmenter, WhisperEngine, check_imports, clean_transcript, log,
                         match_wake_word, resolve_input_device)

BLOCK = 512                                  # ~32 мс звуку за раз


class WhisperListener(BaseListener):
    def __init__(self, cfg, push):
        super().__init__(cfg, push)
        self.is_speaking = lambda: False     # підставляє двигун: True, поки стрімер думає чи говорить
        self.engine = None
        self._base = "слухаю мікрофон"
        self._utts = None
        self._muted_until = 0.0
        self._wake_until = 0.0               # до якого моменту наступні фрази приймаємо без звертання
        self.apply(cfg)

    # ---------- налаштування (читаються з cfg["whisper"], частину можна міняти на льоту) ----------
    def apply(self, cfg=None):
        w = (cfg or self.cfg).get("whisper") or {}
        self.user = str(w.get("user_name") or "Ведучий").strip() or "Ведучий"
        self.require_wake = bool(w.get("require_wake_word", True))
        self.wake_words = [str(x).lower() for x in (w.get("wake_words") or []) if str(x).strip()]
        self.wake_window = float(w.get("wake_window_seconds", 20))
        self.mute_while_speaking = bool(w.get("mute_while_speaking", True))
        self.mute_tail = float(w.get("mute_tail_seconds", 0.7))
        self.min_confidence = float(w.get("min_confidence", 0.0))
        self.w = w

    def setting_changed(self, key):
        """Двигун повідомляє, що змінено whisper.*: мову, звертання тощо застосовуємо одразу.
        Модель і мікрофон потребують перезапуску слухача: це робить двигун (Streamer.reload_whisper)."""
        self.apply()
        if self.engine is not None and key == "whisper.language":
            self.engine.language = str(self.w.get("language") or "uk").lower()

    # ---------- джерело звуку ----------
    async def _audio_blocks(self):
        """Асинхронний ітератор блоків float32 (16 кГц, моно). Тести підміняють цей метод."""
        import numpy as np
        import sounddevice as sd
        loop = asyncio.get_running_loop()
        q = asyncio.Queue(maxsize=200)

        def put(data):
            try:
                q.put_nowait(data)
            except asyncio.QueueFull:                # розпізнавання відстає: найстаріший звук викидаємо
                pass

        def callback(indata, frames, t, status):     # потік PortAudio
            loop.call_soon_threadsafe(put, np.array(indata[:, 0], dtype=np.float32))

        try:
            device = resolve_input_device(self.w.get("input_device"))
        except ValueError as ex:
            raise ListenerConfigError(str(ex)) from None
        try:
            stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=BLOCK,
                                    device=device, callback=callback)
            stream.start()
        except Exception as ex:                      # noqa: BLE001: немає мікрофона, дозволу тощо
            raise ListenerConfigError(f"не вдалося відкрити мікрофон: {ex}") from None
        try:
            while True:
                yield await q.get()
        finally:
            stream.stop()
            stream.close()

    # ---------- основний цикл ----------
    async def run(self):
        self.set_status("ing", "перевіряю бібліотеки Whisper…")
        problem = await asyncio.to_thread(check_imports)
        if problem:
            log("помилка: " + problem)
            raise ListenerConfigError(problem)
        self.set_status("ing", f"завантажую Whisper «{self.w.get('model', 'small')}»…")
        self.engine = WhisperEngine(self.w)
        try:
            await asyncio.to_thread(self.engine.load)    # перший раз Whisper ще й завантажує модель з інтернету
        except Exception as ex:                          # noqa: BLE001
            log(f"помилка завантаження моделі: {ex!r}")
            raise ListenerConfigError(f"не вдалося завантажити модель Whisper: {ex}") from None
        self._utts = asyncio.Queue(maxsize=3)
        dev = self.engine.used_device
        self._base = f"слухаю мікрофон (Whisper {self.engine.model_name}, {dev})"
        self.set_status("on", self._base)
        log(f"модель «{self.engine.model_name}» готова ({dev}). Звертайтесь до стрімера: "
            f"{', '.join(self.wake_words[:3]) or 'без звертання'}")
        tasks = [asyncio.ensure_future(self._listen()), asyncio.ensure_future(self._transcriber())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in tasks:
                if t.done():
                    t.result()                           # помилка однієї задачі піде нагору
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _listen(self):
        seg = Segmenter(
            energy_threshold=float(self.w.get("energy_threshold", 0.015)),
            silence_seconds=float(self.w.get("silence_seconds", 0.8)),
            min_speech_seconds=float(self.w.get("min_speech_seconds", 0.4)),
            max_seconds=float(self.w.get("max_phrase_seconds", 20)))
        async for block in self._audio_blocks():
            now = time.time()
            if self.mute_while_speaking and (self.is_speaking() or now < self._muted_until):
                if self.is_speaking():
                    self._muted_until = now + self.mute_tail
                seg.reset()                              # власний голос стрімера не розпізнаємо
                continue
            for audio in seg.feed(block):
                item = (audio, time.time())
                if self._utts.full():
                    try:
                        self._utts.get_nowait()          # черга фраз повна: найстаріша вже неактуальна
                    except asyncio.QueueEmpty:
                        pass
                self._utts.put_nowait(item)

    async def _transcriber(self):
        while True:
            audio, ended = await self._utts.get()
            t0 = time.time()
            try:
                res = await asyncio.to_thread(self.engine.transcribe, audio)
            except Exception as ex:                      # noqa: BLE001: збій розпізнавання не зупиняє слухача
                print(f"[whisper] помилка розпізнавання: {ex}")
                continue
            if not clean_transcript(res.get("text")):
                self._note("почув шум без слів")
                continue
            await self.handle_text(res, ended, took=time.time() - t0, seconds=len(audio) / SAMPLE_RATE)

    def _note(self, text: str):
        """Останнє, що почув мікрофон, видно в «Налаштуваннях» під перемикачем: так зрозуміло, чому фраза не дійшла до стрімера."""
        self.set_status("on", f"{self._base} · {text}"[:200])

    async def handle_text(self, res: dict, ended: float, took: float = 0.0, seconds: float = 0.0):
        """Результат Whisper -> подія для стрімера (або мовчки ігноруємо)."""
        text = clean_transcript(res.get("text"))
        if not text:
            return
        if res.get("confidence", 1.0) < self.min_confidence:
            log(f"нерозбірливо, пропущено: {text}")
            self._note(f"«{text}»: нерозбірливо, пропущено")
            return
        found, stripped = match_wake_word(text, self.wake_words)
        now = time.time()
        if self.require_wake and self.wake_words:
            if found:
                self._wake_until = now + self.wake_window      # далі можна говорити без звертання
            elif now > self._wake_until:
                log(f"без звертання, пропущено: {text}")
                hint = ", ".join(self.wake_words[:2])
                self._note(f"почув «{text}», але без звертання ({hint}): пропущено")
                return
            else:
                stripped = text
        else:
            stripped = stripped if found else text
        log(f"«{text}»  ({seconds:.1f} с звуку, розпізнано за {took:.1f} с)")
        self._note(f"передано стрімеру: «{stripped}»")
        await self.push(Event(Kind.COMMENT, self.user, stripped, {
            "source": "voice", "voice": True, "heard": text, "confidence": res.get("confidence"),
            "stt_seconds": round(took, 2)}, created=ended))
