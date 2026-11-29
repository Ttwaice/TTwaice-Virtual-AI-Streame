"""Регресійні тести: кожен перевіряє помилку, яку було знайдено й виправлено в 1.5.5.
Запуск із папки програми:  python -m unittest discover -s tests -v"""
import asyncio
import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from config import DEFAULTS, deep_merge          # noqa: E402
from events import Event, Kind                   # noqa: E402


def make_cfg(**over):
    base = {"metrics": False, "viewers_memory": False, "log_to_file": False}
    return deep_merge(deep_merge(DEFAULTS, base), over)


class StubStage:
    api = None
    api_initial = None
    hooks = []
    url = "http://localhost:8765/"

    def api_broadcast(self, msg):
        pass

    def has_external_viewers(self):
        return False

    async def set_state(self, state):
        pass


class StubBrain:
    facts = []
    provider = "ollama"


class StubVoice:
    pass


def make_streamer(**over):
    from main import Streamer
    from streamers import StreamerStore
    tmp = tempfile.mkdtemp()
    cfg = make_cfg(**over)
    return Streamer(cfg, brain=StubBrain(), voice=StubVoice(), stage=StubStage(),
                    streamers=StreamerStore(os.path.join(tmp, "streamers.json")))


def run(coro):
    return asyncio.run(coro)


class GreetingHeadTests(unittest.TestCase):
    def test_greetings_work_after_queue_clear(self):
        async def go():
            s = make_streamer()
            await s.push(Event(Kind.COMMENT, "Оля", "привіт"))
            self.assertEqual(s.queue.qsize(), 1)
            s.queue_clear()                                   # кнопка «Очистити чергу»
            await s.push(Event(Kind.COMMENT, "Ася", "привіт"))
            self.assertEqual(s.queue.qsize(), 1, "привітання після очищення черги проковтнуто")
        run(go())

    def test_greetings_work_after_head_dropped_by_full_queue(self):
        async def go():
            s = make_streamer(max_queue=1)
            await s.push(Event(Kind.COMMENT, "Іра", "що ти думаєш про космос?"))
            await s.push(Event(Kind.COMMENT, "Оля", "привіт"))        # черга повна: відкинуто
            self.assertEqual(s.queue.qsize(), 1)
            s.queue.get_nowait()
            await s.push(Event(Kind.COMMENT, "Ася", "привіт"))
            self.assertEqual(s.queue.qsize(), 1, "привітання проковтнуто через відкинуту «голову»")
        run(go())


class GiftTests(unittest.TestCase):
    def test_gift_with_blocked_word_is_still_thanked(self):
        async def go():
            s = make_streamer(blocklist=["лайка"])
            await s.push(Event(Kind.GIFT, "Оля", "лайка дякую", {"amount": "Rose x1"}))
            self.assertEqual(s.queue.qsize(), 1, "подарунок зник через заборонене слово в підписі")
            _, _, e = s.queue.get_nowait()
            self.assertEqual(e.text, "")
        run(go())

    def test_comment_with_blocked_word_is_dropped(self):
        async def go():
            s = make_streamer(blocklist=["лайка"])
            await s.push(Event(Kind.COMMENT, "Оля", "ти лайка"))
            self.assertEqual(s.queue.qsize(), 0)
        run(go())


class IdleTests(unittest.TestCase):
    def test_idle_does_not_inflate_dropped_while_paused(self):
        async def go():
            s = make_streamer(idle_seconds=1)
            s.paused = True
            s.last_activity = time.time() - 100
            try:
                await asyncio.wait_for(s.idle_loop(), 2.6)
            except asyncio.TimeoutError:
                pass
            self.assertEqual(s.stats.counts["dropped"], 0)
            self.assertEqual(s.stats.counts["in_idle"], 0)
        run(go())


class StreamReplyTests(unittest.TestCase):
    def _brain(self):
        from brain import Brain
        cwd = os.getcwd()
        os.chdir(ROOT)
        try:
            return Brain(make_cfg())
        finally:
            os.chdir(cwd)

    def test_empty_stream_falls_back_to_regular_reply(self):
        b = self._brain()
        b._stream_ollama = lambda *a, **k: iter([("done", "stop")])      # модель нічого не написала
        b._chat_ollama = lambda *a, **k: "Цікаве питання, давай подумаємо разом над ним."

        async def go():
            out = []
            async for s in b.reply_stream(Event(Kind.COMMENT, "Оля", "що ти думаєш про космос?")):
                out.append(s)
            return out
        out = run(go())
        self.assertTrue(out, "порожня потокова відповідь лишила коментар без реакції")


class StageSecurityTests(unittest.TestCase):
    def test_origin_must_match_host_exactly(self):
        from stage import Stage
        ok = Stage._api_allowed
        h = lambda origin=None, host="localhost:8765": {k: v for k, v in
                                                          {"host": host, "origin": origin}.items() if v is not None}
        self.assertTrue(ok(h()))
        self.assertTrue(ok(h("null")))
        self.assertTrue(ok(h("file://")))
        self.assertTrue(ok(h("http://localhost:8765")))
        self.assertTrue(ok(h("http://127.0.0.1:8765", "127.0.0.1:8765")))
        self.assertFalse(ok(h("http://localhost.evil.com")))
        self.assertFalse(ok(h("http://127.0.0.1.evil.com")))
        self.assertFalse(ok(h("https://evil.com")))
        self.assertFalse(ok(h(None, "evil.com:8765")))

    def test_say_returns_when_avatar_page_disconnects(self):
        from stage import Stage

        async def go():
            st = Stage(make_cfg())
            st.grace, st.poll = 0.5, 0.1
            q = asyncio.Queue()
            st.clients.add(q)
            task = asyncio.ensure_future(st.say("x.mp3", "текст"))
            await asyncio.sleep(0.2)
            st.clients.discard(q)                              # закрили OBS посеред репліки
            return await asyncio.wait_for(task, 5)
        self.assertFalse(run(go()))


class ConfigTests(unittest.TestCase):
    def test_deep_merge_does_not_share_nested_dicts(self):
        cfg = deep_merge(DEFAULTS, {})
        cfg["antispam"]["probe"] = 1
        self.assertNotIn("probe", DEFAULTS["antispam"])


class SkinTests(unittest.TestCase):
    def test_duplicate_frame_warning_names_the_used_file(self):
        import skins
        tmp = tempfile.mkdtemp()
        files = {}
        for n in ("happy_open.png", "happy-open.png"):
            p = os.path.join(tmp, n)
            open(p, "wb").write(b"x")
            files[n] = p
        _, used, warns = skins._from_images(files)
        self.assertEqual(len(warns), 1)
        kept = next(iter(used))
        self.assertIn(kept, warns[0])
        self.assertIn("використано " + kept, warns[0].replace("«", "").replace("»", ""))


class AntispamTests(unittest.TestCase):
    def test_cooldown_grows_with_audience(self):
        from moderation import Moderator
        m = Moderator(make_cfg())
        vals = []
        for n in (1, 5, 30, 100, 300, 1000):
            m._active = {f"u{i}": 1000.0 for i in range(n)}
            vals.append(m.current_cooldown(1000.0))
        self.assertEqual(vals[0], 3.0)
        self.assertEqual(vals[-1], 30.0)
        self.assertEqual(vals, sorted(vals))

    def test_small_stream_allows_fast_replies_big_stream_blocks(self):
        from moderation import Moderator
        small = Moderator(make_cfg())
        self.assertTrue(small.allow_comment("a", "раз", 1000.0))
        self.assertTrue(small.allow_comment("a", "два", 1004.0))
        big = Moderator(make_cfg())
        big.set_viewers(1000, "tiktok", 1000.0)
        self.assertTrue(big.allow_comment("a", "раз", 1000.0))
        self.assertFalse(big.allow_comment("a", "два", 1025.0))
        self.assertTrue(big.allow_comment("a", "три", 1031.0))


class DuplicateFilterTests(unittest.TestCase):
    def test_same_greeting_from_two_people_is_merged_not_dropped(self):
        async def go():
            s = make_streamer()
            await s.push(Event(Kind.COMMENT, "Оля", "привіт"))
            await s.push(Event(Kind.COMMENT, "Ася", "привіт"))
            self.assertEqual(s.stats.counts["dropped"], 0, "друге «привіт» відсіяно як дублікат")
            self.assertEqual(s.stats.counts["merged_greetings"], 1)
        run(go())

    def test_same_command_from_two_people_is_not_a_duplicate(self):
        async def go():
            s = make_streamer(command_cooldown_seconds=0)
            await s.push(Event(Kind.COMMENT, "Оля", "!правила"))
            await s.push(Event(Kind.COMMENT, "Ася", "!правила"))
            self.assertEqual(s.queue.qsize(), 2)
        run(go())

    def test_copy_paste_spam_is_still_dropped(self):
        from moderation import Moderator
        m = Moderator(make_cfg())
        self.assertTrue(m.allow_comment("a", "купуй тут дешево", 1000.0))
        self.assertFalse(m.allow_comment("b", "купуй тут дешево", 1010.0))


class SegmenterTests(unittest.TestCase):
    def setUp(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("немає numpy")
        self.np = np

    def _feed(self, signal_fn, seconds):
        from whisper_stt import Segmenter
        seg = Segmenter()
        n = int(seconds * 16000 / 512)
        phrases = []
        for i in range(n):
            phrases += seg.feed(signal_fn(i))
        return phrases

    def test_steady_noise_does_not_make_endless_phrases(self):
        np = self.np
        rng = np.random.default_rng(1)
        noise = lambda i: (rng.standard_normal(512) * 0.05).astype(np.float32)
        self.assertEqual(self._feed(noise, 80), [])

    def test_speech_like_signal_still_makes_phrases(self):
        np = self.np
        rng = np.random.default_rng(2)

        def speech(i):                                   # склади: гучно-тихо, потім пауза
            t = i % 100
            amp = 0.0 if t >= 70 else (0.2 if (t // 6) % 2 == 0 else 0.03)
            return (rng.standard_normal(512) * amp).astype(np.float32)
        phrases = self._feed(speech, 30)
        self.assertGreaterEqual(len(phrases), 3)


if __name__ == "__main__":
    unittest.main()
