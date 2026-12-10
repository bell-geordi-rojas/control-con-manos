"""Modo nocturno y protección contra destellos.

Solo se modifica la copia de la imagen que analiza MediaPipe, no la que ves.
"""
import cv2
import numpy as np

MODES = ("AUTO", "SI", "NO")
DARK_ON, DARK_OFF = 75, 95     # brillo medio (0-255) para entrar/salir en AUTO
TARGET = 115                   # brillo que busca el modo nocturno
FLASH_LEVEL = 30               # salto brusco de brillo medio
FLASH_AREA = 0.08              # aumento brusco de la zona quemada
FLASH_MAX = 0.5                # después, se acepta como la luz normal (s)


class LightFilter:
    def __init__(self):
        self.mode = "AUTO"
        self.night = False
        self.flash = False
        self.level = None          # brillo medio habitual
        self.burnt = 0.0           # fracción habitual de píxeles quemados
        self.flash_since = None

    def next_mode(self):
        self.mode = MODES[(MODES.index(self.mode) + 1) % len(MODES)]

    def apply(self, rgb, now):
        lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
        light = lab[:, :, 0]
        level = float(light.mean())
        burnt = float((light > 245).mean())
        self._watch_flash(level, burnt, now)

        if self.mode == "AUTO":
            self.night = self.level < (DARK_OFF if self.night else DARK_ON)
        else:
            self.night = self.mode == "SI"
        if not self.night and burnt < 0.03:
            return rgb                      # luz normal: no se toca

        curve = np.arange(256, dtype=np.float64)
        if self.night:                      # aclara las sombras
            gamma = np.log(TARGET / 255) / np.log(np.clip(level, 5, TARGET) / 255)
            curve = 255 * (curve / 255) ** np.clip(gamma, 0.4, 1.0)
        # Aplana los brillos para que un reflejo no tape los dedos
        curve = np.where(curve > 200, 200 + (curve - 200) * 0.4, curve)
        lab[:, :, 0] = cv2.LUT(light, curve.astype(np.uint8))
        return cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)

    def _watch_flash(self, level, burnt, now):
        if self.level is None:
            self.level, self.burnt = level, burnt
        sudden = (abs(level - self.level) > FLASH_LEVEL
                  or burnt - self.burnt > FLASH_AREA)
        if sudden:
            if self.flash_since is None:
                self.flash_since = now
            if now - self.flash_since <= FLASH_MAX:
                self.flash = True
                return
            self.level, self.burnt = level, burnt     # la luz cambió de verdad
        self.flash, self.flash_since = False, None
        self.level += 0.1 * (level - self.level)
        self.burnt += 0.1 * (burnt - self.burnt)
