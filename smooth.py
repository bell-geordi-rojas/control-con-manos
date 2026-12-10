"""Mueve el cursor a 144 Hz aunque la cámara entregue menos imágenes.

Un hilo aparte reparte cada desplazamiento en pasos pequeños hasta la última
posición detectada.
"""
import threading
import time

RATE = 144


class SmoothMouse:
    """Envuelve el mouse real; HandMouse lo usa igual que antes."""

    def __init__(self, mouse):
        self.mouse = mouse
        self.lock = threading.RLock()
        self.stopped = threading.Event()
        self.position = None         # última posición enviada
        self.start = self.target = None
        self.since = 0.0
        self.interval = 1 / 30       # tiempo medio entre posiciones nuevas
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def move(self, x, y):
        now = time.perf_counter()
        with self.lock:
            gap = now - self.since
            if gap < 0.1:
                self.interval = 0.8 * self.interval + 0.2 * max(gap, 1 / RATE)
            self.start = self.position or (x, y)
            self.target, self.since = (x, y), now

    def _send(self, point):
        self.position = point
        self.mouse.move(round(point[0]), round(point[1]))
        self.mouse.drag_move()       # la ventana agarrada sigue al cursor

    def _step(self, now):
        with self.lock:
            if self.target is None:
                return               # mano quieta: el mouse físico queda libre
            t = min((now - self.since) / self.interval, 1.0)
            (x0, y0), (x1, y1) = self.start, self.target
            self._send((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
            if t >= 1.0:
                self.target = None

    def _run(self):
        next_time = time.perf_counter()
        while not self.stopped.is_set():
            self._step(time.perf_counter())
            next_time = max(next_time + 1 / RATE, time.perf_counter())
            time.sleep(next_time - time.perf_counter() if next_time > time.perf_counter() else 0)

    def _flush(self):
        """Antes de pulsar, el cursor debe estar ya en su destino."""
        with self.lock:
            if self.target is not None:
                self._send(self.target)
                self.target = None

    def screen_size(self):
        return self.mouse.screen_size()

    def cursor_position(self):
        self._flush()
        return self.mouse.cursor_position()

    def scroll(self, amount):
        self.mouse.scroll(amount)

    def click(self, button):
        self._flush()
        self.mouse.click(button)

    def left_down(self):
        self._flush()
        return self.mouse.left_down()

    def left_up(self):
        self._flush()
        self.mouse.left_up()

    def drag_start(self):
        self._flush()
        return self.mouse.drag_start()

    def drag_move(self):
        pass                         # lo hace el hilo en cada paso

    def drag_end(self):
        self._flush()
        with self.lock:
            self.mouse.drag_end()

    def windows_key(self):
        self.mouse.windows_key()

    def close(self):
        self.stopped.set()
        self.thread.join(timeout=1)
