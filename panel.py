"""Permiso inicial, botón flotante y tecla F8 para activar/desactivar el control."""
import ctypes
import tkinter as tk
from tkinter import messagebox

F8 = 0x77


class ControlPanel:
    def __init__(self, on_disable, light):
        self.on_disable = on_disable
        self.light = light
        self.enabled = False
        self.granted = False
        self.key_was_down = False
        self.root = tk.Tk()
        self.root.title("Control con manos")
        self.root.attributes("-topmost", True)
        self.root.resizable(False, False)
        self.root.geometry("+20+20")
        self.button = tk.Button(self.root, width=30, height=2, fg="white",
                                font=("Segoe UI", 11, "bold"), command=self.toggle)
        self.button.pack(padx=8, pady=8)
        self.light_button = tk.Button(self.root, width=30, font=("Segoe UI", 10),
                                      command=self.next_light_mode)
        self.light_button.pack(padx=8, pady=(0, 8))
        self._paint_light()
        # Cerrar el panel solo desactiva el control
        self.root.protocol("WM_DELETE_WINDOW", lambda: self.set_enabled(False))
        self._paint()

    def ask_permission(self):
        self.root.withdraw()
        self.granted = messagebox.askyesno(
            "Permiso para controlar el mouse",
            "¿Permites que este programa controle tu mouse y mueva tus ventanas "
            "con los gestos de tus manos?\n\n"
            "Podrás desactivarlo en cualquier momento con el botón flotante "
            "o con la tecla F8.",
            parent=self.root)
        self.root.deiconify()
        return self.granted

    def set_enabled(self, value):
        if value and not self.granted and not self.ask_permission():
            return
        self.enabled = value
        if not value:
            self.on_disable()
        self._paint()

    def toggle(self):
        self.set_enabled(not self.enabled)

    def add_button(self, text, command):
        tk.Button(self.root, text=text, width=30, font=("Segoe UI", 10),
                  command=command).pack(padx=8, pady=(0, 8))

    def next_light_mode(self):
        self.light.next_mode()
        self._paint_light()

    def _paint_light(self):
        self.light_button.config(text=f"Modo nocturno: {self.light.mode} (n)")

    def _paint(self):
        text, color = (("Control ACTIVADO\nDesactivar (F8)", "#1b8a3a") if self.enabled
                       else ("Control DESACTIVADO\nActivar (F8)", "#b3261e"))
        self.button.config(text=text, bg=color, activebackground=color,
                           activeforeground="white")

    def poll(self):
        """Llamar en cada vuelta del bucle. F8 funciona desde cualquier ventana."""
        down = bool(ctypes.windll.user32.GetAsyncKeyState(F8) & 0x8000)
        if down and not self.key_was_down:
            self.toggle()
        self.key_was_down = down
        self.root.update()

    def close(self):
        self.root.destroy()
