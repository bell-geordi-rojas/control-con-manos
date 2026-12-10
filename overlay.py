"""Capa transparente que dibuja las manos sobre toda la pantalla.

Los clics la atraviesan: solo sirve para ver dónde están tus manos respecto a
la cámara (los bordes de la pantalla son los bordes de la imagen).
"""
import ctypes
import time
import tkinter as tk

CLEAR = "#010203"          # este color se vuelve transparente
COLORS = ("#78e6aa", "#8c6ed2")


class Overlay:
    def __init__(self, root, connections):
        self.connections = connections
        self.visible = False         # manos dibujadas: apagadas; los avisos salen igual
        self.message_until = 0.0
        self.message = ""
        self.window = tk.Toplevel(root)
        self.window.overrideredirect(True)
        self.width = self.window.winfo_screenwidth()
        self.height = self.window.winfo_screenheight()
        self.window.geometry(f"{self.width}x{self.height}+0+0")
        self.window.attributes("-topmost", True)
        self.window.attributes("-transparentcolor", CLEAR)
        self.canvas = tk.Canvas(self.window, bg=CLEAR, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.window.update_idletasks()
        self._click_through()

    def _click_through(self):
        u = ctypes.windll.user32
        u.GetParent.restype = ctypes.c_void_p
        u.GetParent.argtypes = [ctypes.c_void_p]
        u.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        u.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
        self.hwnd = u.GetParent(self.window.winfo_id())
        # LAYERED | TRANSPARENT (sin clics) | TOOLWINDOW | NOACTIVATE
        style = u.GetWindowLongW(self.hwnd, -20) | 0x80000 | 0x20 | 0x80 | 0x08000000
        u.SetWindowLongW(self.hwnd, -20, style)

    def toggle(self):
        self.visible = not self.visible

    def announce(self, text):
        self.message, self.message_until = text, time.perf_counter() + 2.0

    def draw(self, hands):
        """hands: lista de puntos normalizados (21 x 3) de la cámara."""
        c = self.canvas
        c.delete("all")
        for points, color in zip(hands if self.visible else [], COLORS):
            xy = [((1 - p[0]) * self.width, p[1] * self.height) for p in points]
            for a, b in self.connections:
                c.create_line(*xy[a], *xy[b], fill=color, width=3)
            for x, y in xy:
                c.create_oval(x - 5, y - 5, x + 5, y + 5, fill=color, outline="")
        if time.perf_counter() < self.message_until:
            c.create_rectangle(self.width / 2 - 220, 30, self.width / 2 + 220, 90,
                               fill="#202020", outline="")
            c.create_text(self.width / 2, 60, text=self.message, fill="white",
                          font=("Segoe UI", 18, "bold"))
