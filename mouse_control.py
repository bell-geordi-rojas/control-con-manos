"""Control del mouse de Windows con las dos manos.

    Mover la mano                      mueve el cursor (salvo puño o dos dedos)
    Señalando: doblar y estirar rápido clic izquierdo donde apuntabas
    Dos dedos (índice y medio)         subir / bajar la página moviendo la mano
    Mano abierta: doblar el índice     clic izquierdo
    Mano abierta: doblar el medio      clic derecho
    Cuatro dedos (pulgar recogido)     mantiene pulsado el clic izquierdo
    Juntar índice y pulgar             agarra y mueve la ventana bajo el cursor
    Cerrar el puño (medio segundo)     pulsa la tecla Windows (abre/cierra Inicio)
    Cerrar las dos manos a la vez      activa / desactiva el control

Windows tiene un solo cursor: lo lleva la mano que se esté moviendo, desplazando
o agarrando.
"""
import ctypes
import os
from collections import deque
from ctypes import wintypes

import numpy as np

from tracking import OneEuro

# Distancias relativas al tamaño de la palma (entrar, salir)
PINCH = (0.28, 0.45)       # pulgar - índice
TUCKED = (0.75, 0.95)      # pulgar recogido: cerca de la base del meñique
BENT = (130, 150)          # ángulo del dedo: doblado por debajo, recto por encima
TAP_TIME = (0.04, 0.7)     # duración válida de un toque (s)
AIM_TAP_MAX = 0.45         # toque señalando; más lento sería un puño

# El cursor funciona como un mouse: avanza lo que avanza la mano, multiplicado
# por una ganancia que crece con la rapidez del gesto.
GAIN_SLOW = 1.5                # anchos de pantalla por ancho de imagen: para apuntar
GAIN_FAST = 6.0                # al mover rápido: para cruzar la pantalla
FAST = (0.08, 0.9)             # rapidez (anchos de imagen/s) donde empieza y acaba
SCROLL = 3000                  # rueda por cada imagen entera que sube la mano


def _angle(a, b, c):
    ba, bc = a - b, c - b
    cos = np.dot(ba, bc) / max(np.linalg.norm(ba) * np.linalg.norm(bc), 1e-6)
    return float(np.degrees(np.arccos(np.clip(cos, -1.0, 1.0))))


class Debounce:
    """Solo cambia de estado si la condición se mantiene un tiempo."""

    def __init__(self, on_delay, off_delay):
        self.delays = {True: on_delay, False: off_delay}
        self.state = False
        self.since = None

    def update(self, raw, now):
        if raw == self.state:
            self.since = None
        else:
            if self.since is None:
                self.since = now
            if now - self.since >= self.delays[raw]:
                self.state, self.since = raw, None
        return self.state


def is_fist(p):
    """Los cuatro dedos doblados y con las puntas recogidas."""
    return all(_angle(p[mcp], p[pip], p[tip]) < 135
               and np.linalg.norm(p[tip] - p[0]) < 1.1 * np.linalg.norm(p[pip] - p[0])
               for mcp, pip, tip in ((5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20)))


def extended_fingers(p, world=None):
    """Qué dedos están estirados (índice a meñique).

    Mezcla las medidas de la imagen con las 3D de MediaPipe: así acierta más
    con la mano girada o inclinada.
    """
    d = np.linalg.norm
    shapes = [p] if world is None else [p, world]
    result = []
    for mcp, pip, tip in ((5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20)):
        reach = np.mean([d(q[tip] - q[0]) / max(d(q[pip] - q[0]), 1e-6) for q in shapes])
        length = np.mean([d(q[tip] - q[mcp]) / max(d(q[pip] - q[mcp]), 1e-6) for q in shapes])
        result.append(bool(reach > 1.12 and length > 1.25))
    return result


class TwoFists:
    """Avisa una vez cuando las dos manos, vistas abiertas, se cierran juntas."""

    def __init__(self, hold=0.6):
        self.hold = hold
        self.armed = False
        self.since = None
        self.lost = None

    def update(self, hands, now):
        """hands: puntos en píxeles de cada mano. True cuando toca alternar."""
        closed = [is_fist(p) for p in hands]
        if len(closed) < 2:
            # un fallo corto de detección no reinicia la cuenta
            if self.lost is None:
                self.lost = now
            if now - self.lost > 0.2:
                self.since = None
            return False
        self.lost = None
        if not any(closed):
            self.armed, self.since = True, None
        elif all(closed) and self.armed:
            if self.since is None:
                self.since = now
            if now - self.since >= self.hold:
                self.armed, self.since = False, None
                return True
        else:
            self.since = None
        return False


class HandState:
    """Interpreta los 21 puntos (en píxeles) de una mano."""

    def __init__(self):
        self.pinch = Debounce(0.08, 0.08)
        self.four = Debounce(0.2, 0.1)
        self.pinch_raw = self.four_raw = False
        self.point = Debounce(0.1, 0.1)     # solo índice
        self.two = Debounce(0.12, 0.1)      # índice y medio
        self.point_raw = self.two_raw = False
        self.tip = None
        self.aimed = -10.0           # última vez que señalaba con firmeza
        self.aim_start = None        # cuándo dobló el índice señalando
        self.closed = False
        self.fist = Debounce(0.5, 0.15)
        self.fist_ready = False      # exige haber visto la mano abierta antes
        self.fist_event = False      # True solo en el instante en que se cierra
        self.bent = {"left": False, "right": False}
        self.armed = False
        self.pending = None          # (botón, instante en que se dobló)
        self.position = None
        self.speed = 0.0
        self.seen = 0.0
        self.jumps = 0

    def jumped(self, position, now):
        """Un salto imposible en un solo cuadro suele ser un reflejo: se ignora."""
        if (self.position is not None and now - self.seen < 0.15 and self.jumps < 2
                and np.linalg.norm(position - self.position) > 0.25):
            self.jumps += 1
            return True
        self.jumps = 0
        return False

    def update(self, p, position, now, world=None):
        """Devuelve "left" / "right" si se completó un clic, o None."""
        if self.position is not None:
            self.speed = 0.7 * self.speed + 0.3 * float(
                np.linalg.norm(position - self.position))
        self.position, self.seen = position, now

        palm = max(np.linalg.norm(p[9] - p[0]),
                   np.linalg.norm(p[17] - p[5]), 1e-6)
        for button, (mcp, pip, tip) in (("left", (5, 6, 8)), ("right", (9, 10, 12))):
            limit = BENT[1] if self.bent[button] else BENT[0]
            self.bent[button] = _angle(p[mcp], p[pip], p[tip]) < limit

        # Pinza: pulgar e índice juntos, con el índice fuera del puño
        index_out = (np.linalg.norm(p[8] - p[0])
                     > 1.1 * np.linalg.norm(p[5] - p[0]))
        gap = np.linalg.norm(p[4] - p[8]) / palm
        self.pinch_raw = bool(gap < PINCH[self.pinch_raw] and index_out)

        # Cuatro dedos estirados y el pulgar recogido (con cinco no hace nada)
        extended = extended_fingers(p, world)
        straight = all(extended)
        gap = np.linalg.norm(p[4] - p[17]) / palm
        self.four_raw = bool(straight and gap < TUCKED[self.four_raw]
                             and not self.pinch_raw)

        free = not self.pinch_raw
        self.point_raw = free and extended == [True, False, False, False]
        self.two_raw = free and extended == [True, True, False, False]
        self.point.update(self.point_raw, now)
        self.two.update(self.two_raw, now)
        self.pinch.update(self.pinch_raw, now)
        self.four.update(self.four_raw, now)

        ring_pinky = [_angle(p[13], p[14], p[16]), _angle(p[17], p[18], p[20])]
        self.others_up = min(ring_pinky) > BENT[1]       # para armar un clic
        self.others_down = max(ring_pinky) < BENT[0]     # cancela el clic

        # Puño: los cuatro dedos doblados y con las puntas recogidas
        closed = self.closed = is_fist(p)
        was_closed = self.fist.state
        self.fist.update(closed, now)
        self.fist_event = self.fist.state and not was_closed and self.fist_ready
        if not closed and not self.fist.state:
            self.fist_ready = True
        aim = self._aim_tap(now)     # antes de _tap: no se mezclan
        return aim or self._tap(now)

    def _aim_tap(self, now):
        """Clic sin dejar de señalar: doblar el índice y volver a estirarlo."""
        if self.pinch_raw or not self.others_down or not self.bent["right"]:
            self.aim_start = None
        if self.point_raw:
            start, self.aim_start = self.aim_start, None
            if self.point.state:
                self.aimed = now
            if start is not None and TAP_TIME[0] <= now - start <= AIM_TAP_MAX:
                self.aimed = now      # permite dos clics seguidos (doble clic)
                self.clicked_from = start
                return "aim"
        elif (self.aim_start is None and self.bent["left"] and self.bent["right"]
                and self.others_down and not self.pinch_raw and now - self.aimed < 0.3):
            self.aim_start = now
        return None

    def _tap(self, now):
        if self.pinch_raw or self.four_raw or self.pinch.state or self.four.state:
            self.pending, self.armed = None, False
            return None
        down = [button for button, bent in self.bent.items() if bent]
        click = None
        if self.others_down:
            self.pending, self.armed = None, False
            return None
        if self.pending:
            button, start = self.pending
            if any(other != button for other in down):
                self.pending = None            # se está cerrando el puño
            elif button not in down:
                if TAP_TIME[0] <= now - start <= TAP_TIME[1]:
                    click = button
                self.pending = None
        elif self.armed and len(down) == 1:
            self.pending, self.armed = (down[0], now), False
        elif self.armed and down:
            self.armed = False
        if not down and self.others_up:
            self.armed = True
        return click


class HandMouse:
    def __init__(self, backend):
        self.backend = backend
        self.hands = {}
        self.owner = None
        self.grab = None             # None, "hold" o "drag"
        self.cursor = None
        self.smooth = None
        self.moved = 0.0
        self.last_windows = -10.0
        self.windows_at = None       # tecla Windows pendiente (hora, mano)
        self.source = None           # (mano, parte) que está moviendo el cursor
        self.last = None             # su posición en el cuadro anterior
        self.history = deque(maxlen=60)   # (instante, cursor antes de moverse)
        self.scroll_y = None
        self.scroll_rest = 0.0

    def release(self):
        """Suelta todo. Se llama al desactivar, salir o perder la mano."""
        if self.grab == "hold":
            self.backend.left_up()
        elif self.grab == "drag":
            self.backend.drag_end()
        self.grab = None

    def reset(self):
        self.release()
        self.hands.clear()
        self.owner = self.cursor = self.source = self.windows_at = None

    def update(self, hands, width, height, now):
        """hands: (nombre, puntos normalizados[, puntos 3D]). Devuelve {nombre: texto}."""
        self.now, self.aspect = now, height / width
        clicks = []
        for name, points, *world in hands:
            state = self.hands.setdefault(name, HandState())
            palm = points[[0, 5, 9, 17], :2].mean(axis=0)
            position = np.array([1 - palm[0], palm[1]])      # vista espejo
            if state.jumped(position, now):
                continue
            click = state.update(points * (width, height, width), position, now, *world)
            state.tip = np.array([1 - points[8, 0], points[8, 1]])
            if click:
                clicks.append((name, click))

        for name in [n for n, s in self.hands.items() if now - s.seen > 0.25]:
            if name == self.owner:
                self.release()
                self.owner = None
            del self.hands[name]
        if not self.hands:
            self.cursor = self.source = None
            return {}

        self._choose_owner()
        self._update_grab()
        self._move()
        self._scroll()
        for name, button in clicks:
            if not self.grab:
                if button == "aim":
                    self._rewind(self.hands[name].clicked_from - 0.12)
                    button = "left"
                self.backend.click(button)

        # La pausa evita que dos puños a la vez abran y cierren Inicio
        for name, s in self.hands.items():
            if s.fist_event and s.seen == now and not self.windows_at:
                # Con dos manos se espera: quizá se están cerrando las dos
                self.windows_at = (now + (0.35 if len(self.hands) > 1 else 0), name)
        if self.windows_at and now >= self.windows_at[0]:
            others = [s for n, s in self.hands.items() if n != self.windows_at[1]]
            if (not self.grab and now - self.last_windows > 1.0
                    and not any(s.closed for s in others)):
                self.backend.windows_key()
                self.last_windows = now
            self.windows_at = None

        labels = {name: "Tecla Windows" for name, s in self.hands.items()
                  if s.fist.state and s.fist_ready}
        owner = self.hands[self.owner]
        if owner.two.state:
            labels[self.owner] = "Desplazando"
        elif owner.point.state:
            labels[self.owner] = "Cursor"
        for name, button in clicks:
            labels[name] = "Clic derecho" if button == "right" else "Clic izquierdo"
        if self.grab:
            labels[self.owner] = "Manteniendo" if self.grab == "hold" else "Moviendo ventana"
        return labels

    def _choose_owner(self):
        if self.grab:
            return
        if self.owner not in self.hands:
            self.owner = next(iter(self.hands))
        grabbing = [n for n, s in self.hands.items() if s.pinch.state or s.four.state]
        scrolling = [n for n, s in self.hands.items() if s.two.state]
        for group in (grabbing, scrolling):
            if group:
                if self.owner not in group:
                    self.owner, self.scroll_y = group[0], None
                return
        for name, state in self.hands.items():
            current = self.hands[self.owner]
            if (name != self.owner and not state.closed
                    and state.speed > 0.006 and state.speed > 3 * current.speed):
                self.owner = name

    def _update_grab(self):
        state = self.hands[self.owner]
        wanted = ("drag" if state.pinch.state
                  else "hold" if state.four.state else None)
        if wanted == self.grab:
            return
        self.release()
        if wanted:
            # El agarre empieza donde está el cursor y luego sigue a la mano
            self.cursor = np.array(self.backend.cursor_position(), dtype=float)
            self.source = None
            started = (self.backend.drag_start() if wanted == "drag"
                       else self.backend.left_down())
            if started:
                self.grab = wanted

    def _move(self):
        state = self.hands[self.owner]
        if state.seen != self.now:
            return
        resting = (state.closed or state.two_raw or state.two.state
                   or any(s.pending or s.aim_start is not None for s in self.hands.values()))
        if resting and not self.grab:     # puño, dos dedos o haciendo clic
            self.source = None
            return
        source, raw = self.owner, state.position
        # Misma escala en los dos ejes (la imagen es más ancha que alta)
        point = raw * (1.0, self.aspect)
        if source != self.source or self.cursor is None:   # al empezar no hay salto
            self.source, self.moved = source, self.now
            self.smooth = OneEuro(1.5, 4.0)
            self.last = self.smooth.filter(point, 1 / 30)
            self.cursor = np.array(self.backend.cursor_position(), dtype=float)
            return
        dt = min(max(self.now - self.moved, 1 / 120), 0.1)
        self.moved = self.now
        point = self.smooth.filter(point, dt)
        delta, self.last = point - self.last, point
        speed = float(np.linalg.norm(delta)) / dt
        if speed < 0.015:                 # temblor: se ignora
            return
        t = np.clip((speed - FAST[0]) / (FAST[1] - FAST[0]), 0, 1)
        gain = GAIN_SLOW + (GAIN_FAST - GAIN_SLOW) * t * t * (3 - 2 * t)
        width, height = self.backend.screen_size()
        self.history.append((self.now, self.cursor))
        self.cursor = np.clip(self.cursor + delta * gain * width,
                              0, [width - 1, height - 1])
        self.backend.move(int(round(self.cursor[0])), int(round(self.cursor[1])))
        if self.grab == "drag":
            self.backend.drag_move()

    def _rewind(self, when):
        """Al doblar el dedo el cursor se arrastra un poco: volver a antes."""
        for moved, before in self.history:
            if moved > when:
                self.cursor = before
                self.backend.move(int(round(before[0])), int(round(before[1])))
                break
        self.history.clear()

    def _scroll(self):
        state = self.hands[self.owner]
        if self.grab or not (state.two.state and state.two_raw and state.seen == self.now):
            self.scroll_y, self.scroll_rest = None, 0.0
            return
        y = float(state.position[1])
        if self.scroll_y is None:
            self.scroll_y = y
        elif abs(y - self.scroll_y) > 0.004:          # mano quieta: nada
            self.scroll_rest += (self.scroll_y - y) * SCROLL   # subir = rueda arriba
            self.scroll_y = y
            if abs(self.scroll_rest) >= 20:
                self.backend.scroll(int(self.scroll_rest))
                self.scroll_rest -= int(self.scroll_rest)


class WindowsMouse:
    """Acciones reales sobre Windows (pantalla principal)."""

    LEFT_DOWN, LEFT_UP, RIGHT_DOWN, RIGHT_UP = 0x2, 0x4, 0x8, 0x10

    def __init__(self):
        self.user32 = u = ctypes.WinDLL("user32")
        # Coordenadas en píxeles reales aunque la pantalla tenga escala
        u.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        u.WindowFromPoint.argtypes = [wintypes.POINT]
        u.WindowFromPoint.restype = wintypes.HWND
        u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        u.GetAncestor.restype = wintypes.HWND
        u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND,
                                               ctypes.POINTER(wintypes.DWORD)]
        u.IsZoomed.argtypes = [wintypes.HWND]
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.SetForegroundWindow.argtypes = [wintypes.HWND]
        u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   wintypes.UINT]
        self.dragged = None

    def screen_size(self):
        return self.user32.GetSystemMetrics(0), self.user32.GetSystemMetrics(1)

    def move(self, x, y):
        self.user32.SetCursorPos(x, y)

    def _event(self, flags):
        self.user32.mouse_event(flags, 0, 0, 0, 0)

    def cursor_position(self):
        point = self._cursor()
        return point.x, point.y

    def scroll(self, amount):
        self.user32.mouse_event(0x0800, 0, 0, amount, 0)    # MOUSEEVENTF_WHEEL

    def click(self, button):
        down, up = ((self.LEFT_DOWN, self.LEFT_UP) if button == "left"
                    else (self.RIGHT_DOWN, self.RIGHT_UP))
        self._event(down)
        self._event(up)

    def windows_key(self):
        self.user32.keybd_event(0x5B, 0, 0, 0)       # VK_LWIN abajo
        self.user32.keybd_event(0x5B, 0, 0x2, 0)     # arriba

    def _cursor(self):
        point = wintypes.POINT()
        self.user32.GetCursorPos(ctypes.byref(point))
        return point

    def _window(self):
        hwnd = self.user32.WindowFromPoint(self._cursor())
        return self.user32.GetAncestor(hwnd, 2) if hwnd else None   # GA_ROOT

    def _is_own(self, hwnd):
        pid = wintypes.DWORD()
        self.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value == os.getpid()

    def left_down(self):
        # Mantener pulsado sobre nuestras propias ventanas congelaría el programa
        hwnd = self._window()
        if hwnd and self._is_own(hwnd):
            return False
        self._event(self.LEFT_DOWN)
        return True

    def left_up(self):
        self._event(self.LEFT_UP)

    def _rect(self, hwnd):
        rect = wintypes.RECT()
        self.user32.GetWindowRect(hwnd, ctypes.byref(rect))
        return rect

    def drag_start(self):
        hwnd = self._window()
        if not hwnd:
            return False
        name = ctypes.create_unicode_buffer(64)
        self.user32.GetClassNameW(hwnd, name, 64)
        if name.value in ("Progman", "WorkerW", "Shell_TrayWnd"):
            return False                      # escritorio y barra de tareas
        point, rect = self._cursor(), self._rect(hwnd)
        fx = (point.x - rect.left) / max(rect.right - rect.left, 1)
        dx, dy = point.x - rect.left, point.y - rect.top
        if self.user32.IsZoomed(hwnd):        # maximizada: restaurar primero
            self.user32.ShowWindow(hwnd, 9)
            rect = self._rect(hwnd)
            dx = int(fx * (rect.right - rect.left))
            dy = min(dy, 30)
        self.user32.SetForegroundWindow(hwnd)
        self.dragged = (hwnd, dx, dy)
        self.drag_move()
        return True

    def drag_move(self):
        if self.dragged:
            hwnd, dx, dy = self.dragged
            point = self._cursor()
            # SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS
            self.user32.SetWindowPos(hwnd, None, point.x - dx, point.y - dy,
                                     0, 0, 0x4015)

    def drag_end(self):
        self.dragged = None
