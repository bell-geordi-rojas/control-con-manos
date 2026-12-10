"""Seguimiento de manos en tiempo real con MediaPipe + OpenCV.

Reconstruido a partir del video "Computer Vision 101". Lo que se veía en pantalla
está tal cual; los tramos que el video no mostraba (angle, colores, chip, bucle
principal, resto de gestos) están completados y marcados con "# [completado]".

Teclas:  1 = caja   2 = + esqueleto   3 = + puntos   4 = + gestos   q / ESC = salir
         F8 = activar / desactivar el control del mouse (ver mouse_control.py)
         n = modo nocturno AUTO / SI / NO (ver light.py)
         v = ver u ocultar las manos sobre la pantalla (ver overlay.py)
"""
import os
import sys
import threading
import time
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from light import LightFilter
from mouse_control import HandMouse, TwoFists, WindowsMouse
from overlay import Overlay
from panel import ControlPanel
from smooth import SmoothMouse
from tracking import HandTracker

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/latest/hand_landmarker.task"
)
# Fuera de Documentos: el "Acceso controlado a carpetas" de Windows impide que
# Python escriba allí
MODEL_PATH = (Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache")
              / "manos" / "hand_landmarker.task")

# [completado] paleta (BGR) usada por draw_hand / chip
MINT = (170, 230, 120)
VIOLET = (210, 110, 140)
DARK = (30, 20, 20)
WHITE = (255, 255, 255)

# [completado] conexiones del esqueleto de la mano (21 landmarks)
HAND_CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 4),          # pulgar
    (0, 5), (5, 6), (6, 7), (7, 8),          # índice
    (5, 9), (9, 10), (10, 11), (11, 12),     # medio
    (9, 13), (13, 14), (14, 15), (15, 16),   # anular
    (13, 17), (17, 18), (18, 19), (19, 20),  # meñique
    (0, 17),                                 # borde de la palma
]


# --------------------------------------------------------------------------- #
# Cámara: un hilo lee siempre y solo guardamos el último frame (sin retraso)
# --------------------------------------------------------------------------- #
class LatestCamera:
    def __init__(self, index, width, height, fps):
        backend = cv2.CAP_AVFOUNDATION if sys.platform == "darwin" else cv2.CAP_ANY
        self.capture = cv2.VideoCapture(index, backend)
        self.capture.set(cv2.CAP_PROP_FRAME_WIDTH, width)       # [completado]
        self.capture.set(cv2.CAP_PROP_FRAME_HEIGHT, height)     # [completado]
        self.capture.set(cv2.CAP_PROP_FPS, fps)                 # [completado]
        self.capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)            # [completado]
        if not self.capture.isOpened():
            raise RuntimeError(f"No se pudo abrir la cámara {index}")
        self.lock = threading.Lock()                            # [completado]
        self.stopped = threading.Event()                        # [completado]
        self.sequence = 0
        self.packet = None
        self.error = None
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self):
        failures = 0
        try:
            while not self.stopped.is_set():
                ok, frame = self.capture.read()
                if not ok:                                      # [completado]
                    failures += 1
                    if failures > 30:
                        self.error = RuntimeError("La cámara dejó de responder")
                        return
                    time.sleep(0.01)
                    continue
                failures = 0
                captured = time.perf_counter()
                with self.lock:
                    self.sequence += 1
                    self.packet = (self.sequence, frame, captured)
        finally:
            self.capture.release()

    def read(self, last_sequence=0):
        """Devuelve (sequence, frame, captured) solo si hay un frame nuevo."""
        if self.error:
            raise self.error
        with self.lock:
            packet = self.packet
        if packet is None or packet[0] == last_sequence:
            return None
        return packet

    def close(self):
        self.stopped.set()
        self.thread.join(timeout=1)


# --------------------------------------------------------------------------- #
# Modelo de MediaPipe
# --------------------------------------------------------------------------- #
def ensure_model(path=MODEL_PATH):                              # [completado]
    # En el programa instalado el modelo va incluido
    bundled = Path(getattr(sys, "_MEIPASS", "")) / "hand_landmarker.task"
    if getattr(sys, "frozen", False) and bundled.exists():
        return bundled
    if not path.exists():
        print("Descargando modelo de manos...")
        path.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(MODEL_URL, path)
    return path


def create_landmarker(model):
    import mediapipe as mp

    options = mp.tasks.vision.HandLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(
            # En memoria: MediaPipe falla con rutas no ASCII en Windows
            model_asset_buffer=Path(model).read_bytes(),
            delegate=mp.tasks.BaseOptions.Delegate.CPU,         # [completado]
        ),
        running_mode=mp.tasks.vision.RunningMode.VIDEO,
        num_hands=2,
        min_hand_detection_confidence=0.5,
        min_hand_presence_confidence=0.5,
        min_tracking_confidence=0.5,
    )
    return mp.tasks.vision.HandLandmarker.create_from_options(options)


def detect(landmarker, frame, captured, last_timestamp, scale=0.5, light=None, world=None):
    """Detecta manos. Devuelve (points, handedness, timestamp)."""
    import mediapipe as mp

    small = cv2.resize(frame, None, fx=scale, fy=scale)         # [completado]
    rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
    if light is not None:
        rgb = light.apply(rgb, captured)         # modo nocturno / destellos

    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    timestamp = max(last_timestamp + 1, int(captured * 1000))
    last_timestamp = timestamp

    result = landmarker.detect_for_video(image, timestamp)

    points = [np.array([(p.x, p.y, p.z) for p in hand])
              for hand in result.hand_landmarks]
    handedness = [h[0].category_name for h in result.handedness]  # [completado]
    if world is not None:                        # puntos 3D en metros
        world.extend(np.array([(p.x, p.y, p.z) for p in hand])
                     for hand in result.hand_world_landmarks)
    return points, handedness, last_timestamp


# --------------------------------------------------------------------------- #
# Dibujo
# --------------------------------------------------------------------------- #
def chip(frame, text, x, y, color):                             # [completado]
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
    cv2.rectangle(frame, (x, y), (x + tw + 12, y + th + 10), color, -1, cv2.LINE_AA)
    cv2.putText(frame, text, (x + 6, y + th + 3), cv2.FONT_HERSHEY_SIMPLEX,
                0.5, DARK, 1, cv2.LINE_AA)


def draw_hand(frame, points, handedness, stage):
    height, width = frame.shape[:2]

    # x espejado: el frame se muestra volteado (vista selfie)
    xy = np.column_stack(((1 - points[:, 0]) * (width - 1), points[:, 1] * (height - 1)))
    xy = np.rint(xy).astype(np.int32)
    xy[:, 0] = np.clip(xy[:, 0], 0, width - 1)
    xy[:, 1] = np.clip(xy[:, 1], 0, height - 1)
    color = MINT if handedness == "Left" else VIOLET
    lo = np.maximum(xy.min(axis=0) - 22, (0, 0))
    hi = np.minimum(xy.max(axis=0) + 22, (width - 1, height - 1))
    cv2.rectangle(frame, tuple(lo), tuple(hi), color, 1, cv2.LINE_AA)
    for x, y, dx, dy in ((lo[0], lo[1], 1, 1), (hi[0], lo[1], -1, 1),
                         (lo[0], hi[1], 1, -1), (hi[0], hi[1], -1, -1)):
        cv2.line(frame, (x, y), (x + dx * 16, y), color, 3, cv2.LINE_AA)
        cv2.line(frame, (x, y), (x, y + dy * 16), color, 3, cv2.LINE_AA)
    if stage >= 2:                                              # [completado]
        for a, b in HAND_CONNECTIONS:
            cv2.line(frame, tuple(xy[a]), tuple(xy[b]), color, 2, cv2.LINE_AA)
    if stage >= 3:
        for point in xy:
            cv2.circle(frame, tuple(point), 5, DARK, -1, cv2.LINE_AA)
            cv2.circle(frame, tuple(point), 3, color, -1, cv2.LINE_AA)
            cv2.circle(frame, tuple(point), 1, WHITE, -1, cv2.LINE_AA)
    label = handedness
    label_y = lo[1] - 42 if lo[1] >= 100 else hi[1] + 8
    chip(frame, label, lo[0], label_y, color)
    return lo, hi, label_y


# --------------------------------------------------------------------------- #
# Gestos
# --------------------------------------------------------------------------- #
def angle(a, b, c):                                             # [completado]
    """Ángulo en grados en el vértice b (a-b-c). Dedo recto ≈ 180°."""
    ba, bc = a - b, c - b
    cos = np.dot(ba, bc) / max(np.linalg.norm(ba) * np.linalg.norm(bc), 1e-6)
    return float(np.degrees(np.arccos(np.clip(cos, -1.0, 1.0))))


def classify_gesture(points):
    p = np.asarray(points, dtype=float)

    extended, folded = [], []

    for mcp, pip, tip in ((5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20)):
        bend = angle(p[mcp], p[pip], p[tip])
        reach = np.linalg.norm(p[tip] - p[0]) / max(
            np.linalg.norm(p[pip] - p[0]), 1e-6)

        extended.append(bend > 155 and reach > 1.12)
        folded.append(bend < 120 and reach < 1.10)

    # [completado] a partir de aquí el video no lo muestra
    index, middle, ring, pinky = extended
    palm = max(np.linalg.norm(p[9] - p[0]), 1e-6)
    pinch = np.linalg.norm(p[4] - p[8]) / palm        # pulgar tocando índice

    if pinch < 0.25 and middle and ring and pinky:
        return "OK sign"
    if all(extended):
        return "Open palm"
    if all(folded):
        return "Closed fist"
    if index and middle and folded[2] and folded[3]:
        return "Peace sign"
    if index and folded[1] and folded[2] and folded[3]:
        return "Pointing"
    return None


# --------------------------------------------------------------------------- #
# Programa principal
# --------------------------------------------------------------------------- #
def main():                                                     # [completado]
    pointer = SmoothMouse(WindowsMouse())         # cursor a 144 Hz
    mouse = HandMouse(pointer)
    light = LightFilter()
    tracker = HandTracker()
    panel = ControlPanel(on_disable=mouse.reset, light=light)
    panel.set_enabled(True)                       # pide permiso antes de activar
    two_fists = TwoFists()
    overlay = Overlay(panel.root, HAND_CONNECTIONS)
    panel.add_button("Manos sobre la pantalla: sí / no (v)", overlay.toggle)
    landmarker = create_landmarker(ensure_model())
    camera = LatestCamera(0, 1280, 720, 60)
    stage, last_seq, last_ts = 4, 0, 0
    frame_shown = None
    window_opened = False
    prev = time.perf_counter()
    fps = 0.0
    try:
        while True:
            panel.poll()
            packet = camera.read(last_seq)
            if packet is not None:
                last_seq, frame, captured = packet
                world = []
                points, hands, last_ts = detect(landmarker, frame, captured, last_ts,
                                                light=light, world=world)
                ids = tracker.assign(points, captured)
                frame = cv2.flip(frame, 1)               # vista selfie
                height, width = frame.shape[:2]
                # Se mira aunque el control esté apagado, para poder encenderlo
                if not light.flash and two_fists.update(
                        [p * (width, height, width) for p in points], captured):
                    panel.toggle()
                    overlay.announce("Control ACTIVADO" if panel.enabled
                                     else "Control DESACTIVADO")
                overlay.draw(points)
                actions = {}
                if panel.enabled and not light.flash:   # en un destello, quieto
                    actions = mouse.update(list(zip(ids, points, world)), width, height,
                                           captured)
                for pts, handed, hid in zip(points, hands, ids):
                    lo, _, label_y = draw_hand(frame, pts, handed, stage)
                    if stage >= 4:
                        # En píxeles para no deformar los ángulos en 16:9
                        gesture = actions.get(hid) or classify_gesture(
                            pts * (width, height, width))
                        if gesture:
                            # Justo debajo del chip de la mano, sin taparlo
                            chip(frame, gesture, int(lo[0]),
                                 min(int(label_y) + 21, height - 30), WHITE)
                now = time.perf_counter()
                fps = 0.9 * fps + 0.1 / max(now - prev, 1e-6)
                prev = now
                cv2.putText(frame, f"{fps:.1f} FPS cam", (frame.shape[1] - 140, 28),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, WHITE, 1, cv2.LINE_AA)
                status = f"Nocturno: {light.mode}" + (" (activo)" if light.night else "")
                if light.flash:
                    status += "  | destello ignorado"
                cv2.putText(frame, status, (12, 28),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, WHITE, 1, cv2.LINE_AA)
                frame_shown = frame
            if frame_shown is not None:
                # Si se cerró la ventana con la X, salir en vez de reabrirla
                if window_opened and cv2.getWindowProperty(
                        "Hand tracking", cv2.WND_PROP_VISIBLE) < 1:
                    break
                cv2.imshow("Hand tracking", frame_shown)
                window_opened = True
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
            if key in (ord("1"), ord("2"), ord("3"), ord("4")):
                stage = int(chr(key))
            if key == ord("v"):
                overlay.toggle()
            if key == ord("n"):
                panel.next_light_mode()
    finally:
        mouse.reset()                     # nunca dejar el clic pulsado
        pointer.close()
        panel.close()
        camera.close()
        landmarker.close()
        cv2.destroyAllWindows()


def selftest():
    """Comprueba que el programa compilado carga todo. No usa cámara ni mouse."""
    with create_landmarker(ensure_model()) as landmarker:
        detect(landmarker, np.zeros((720, 1280, 3), np.uint8), 1.0, 0,
               light=LightFilter(), world=[])


def launch():
    if "--selftest" in sys.argv:
        selftest()
        return
    try:
        main()
    except Exception as error:      # sin consola, el error debe verse en una ventana
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            None, f"{error}\n\nRevisa que la cámara esté conectada, permitida en "
                  "Configuración > Privacidad > Cámara y que otro programa no la use.",
            "Control con Manos", 0x10)
        sys.exit(1)


if __name__ == "__main__":
    launch()
