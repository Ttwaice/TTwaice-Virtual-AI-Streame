"""Міст між вікном (потік Qt) і двигуном стрімера (власний потік з asyncio).

Вікно викликає ті самі обробники, що й локальний /api (Streamer.handle_api), але напряму, без HTTP.
Події двигуна (статус, повідомлення чату, відповіді, голос) приходять сигналом message."""
import asyncio

from PySide6.QtCore import QObject, Signal


class Bridge(QObject):
    message = Signal(dict)      # події двигуна: status, listener, event, answer, voice, speak, state
    error = Signal(str)         # текст помилки для показу користувачеві
    stopped = Signal()          # двигун зупинився (закрити вікно)
    _finished = Signal(object)  # внутрішній: (done, fail, future)

    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        self.streamer = engine.streamer
        self._finished.connect(self._deliver)
        self.streamer.stage.hooks.append(self.message.emit)     # викликається з потоку двигуна, Qt сам ставить у чергу

    # ---------- запити ----------
    def _submit(self, method, route, data):
        if not route.startswith("/api"):
            route = "/api" + route
        coro = self.streamer.handle_api(method, route, {}, data or {})
        return asyncio.run_coroutine_threadsafe(coro, self.engine.loop)

    def call_sync(self, method, route, data=None, timeout=10):
        """Лише для старту вікна: блокує, поки двигун відповість."""
        status, payload = self._submit(method, route, data).result(timeout)
        if status >= 400:
            raise RuntimeError(payload.get("error", f"помилка {status}"))
        return payload

    def request(self, method, route, data=None, done=None, fail=None):
        """Асинхронний запит: done(payload) або fail(текст) виконуються в потоці Qt."""
        try:
            fut = self._submit(method, route, data)
        except RuntimeError as ex:                 # цикл двигуна вже закрито
            self.error.emit(str(ex))
            return
        fut.add_done_callback(lambda f: self._finished.emit((done, fail, f)))

    def get(self, route, done=None, fail=None):
        self.request("GET", route, None, done, fail)

    def post(self, route, data=None, done=None, fail=None):
        self.request("POST", route, data or {}, done, fail)

    def _deliver(self, pack):
        done, fail, fut = pack
        try:
            status, payload = fut.result()
        except Exception as ex:                    # noqa: BLE001: помилку показуємо користувачеві
            status, payload = 500, {"error": str(ex)}
        if status >= 400:
            text = payload.get("error", f"помилка {status}")
            if fail:
                fail(text)
            else:
                self.error.emit(text)
        elif done:
            done(payload)
