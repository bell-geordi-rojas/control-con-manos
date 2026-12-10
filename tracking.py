"""Seguimiento y suavizado, adaptados de proyectomanos1 (hands.js y filters.js)."""
import math

import numpy as np

PALM = [0, 5, 9, 13, 17]
GRACE = 0.5      # una mano sobrevive a fallos cortos de detección (s)


class OneEuro:
    """Suaviza mucho si la señal va lenta (sin temblor) y poco si va rápida."""

    def __init__(self, min_cutoff=1.5, beta=0.01, d_cutoff=1.0):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self.x = None
        self.dx = 0.0

    @staticmethod
    def _alpha(cutoff, dt):
        return 1 / (1 + 1 / (2 * math.pi * cutoff * dt))

    def filter(self, value, dt):
        if self.x is None:
            self.x = value
            return value
        dx = (value - self.x) / dt
        self.dx = self.dx + self._alpha(self.d_cutoff, dt) * (dx - self.dx)
        cutoff = self.min_cutoff + self.beta * float(np.linalg.norm(self.dx))
        self.x = self.x + self._alpha(cutoff, dt) * (value - self.x)
        return self.x


class HandTracker:
    """Da a cada mano un nombre estable según su posición.

    La etiqueta izquierda/derecha de MediaPipe a veces parpadea; la posición no.
    """

    def __init__(self):
        self.tracks = {}     # nombre -> (posición, tamaño, visto)

    def assign(self, hands, now):
        """hands: lista de puntos normalizados. Devuelve un nombre por mano."""
        self.tracks = {k: v for k, v in self.tracks.items() if now - v[2] <= GRACE}
        found = [(h[PALM, :2].mean(axis=0), float(np.linalg.norm(h[9, :2] - h[0, :2])))
                 for h in hands]
        pairs = sorted((float(np.linalg.norm(pos - track[0])), i, name)
                       for i, (pos, _) in enumerate(found)
                       for name, track in self.tracks.items())
        names = [None] * len(found)
        for gap, i, name in pairs:
            if names[i] is None and name not in names and gap < max(0.25, 3 * self.tracks[name][1]):
                names[i] = name
        for i, (pos, size) in enumerate(found):
            if names[i] is None:
                free = [n for n in ("Mano 1", "Mano 2") if n not in names]
                # Primero un hueco libre; si no, se reemplaza una mano perdida
                names[i] = next((n for n in free if n not in self.tracks), free[0])
            self.tracks[names[i]] = (pos, size, now)
        return names
