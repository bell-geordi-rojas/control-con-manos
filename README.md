# Control con Manos

Controla tu PC con Windows usando las manos y la cámara web, con
[MediaPipe](https://github.com/google-ai-edge/mediapipe) y OpenCV.

## Instalar

1. Descarga `ControlConManos-Setup-1.0.0.exe` desde la sección **Releases**.
2. Ejecútalo. El instalador no está firmado, así que Windows puede mostrar
   "Windows protegió su PC": pulsa **Más información > Ejecutar de todas formas**
   solo si lo descargaste de este repositorio.
3. Al abrirlo, el programa pide permiso antes de controlar el mouse.

Requisitos: Windows 10 u 11 de 64 bits y una cámara web.

## Gestos

| Gesto | Acción |
|---|---|
| Mover la mano | Mueve el cursor (con aceleración) |
| Mano abierta: doblar y estirar el índice | Clic izquierdo |
| Mano abierta: doblar y estirar el medio | Clic derecho |
| Solo el índice: doblarlo y estirarlo rápido | Clic izquierdo |
| Dos dedos, subiendo o bajando la mano | Desplazar la página |
| Cuatro dedos con el pulgar recogido | Mantener el clic (arrastrar) |
| Juntar índice y pulgar | Mover una ventana |
| Puño (medio segundo) | Tecla Windows |
| Dos puños a la vez | Activar o desactivar el control |

**Teclas:** `F8` activa o desactiva desde cualquier ventana. Con la ventana de la
cámara seleccionada: `1`-`4` nivel de dibujo, `n` modo nocturno, `v` manos sobre
la pantalla, `q` o `Esc` salir.

## Privacidad

El video se procesa en tu equipo. El código no guarda ni envía imágenes.

## Limitaciones

- Con poca luz o contraluz detecta peor.
- Algunos gestos fallan desde ciertos ángulos, sobre todo con dedos apuntando a la cámara.
- No controla ventanas abiertas como administrador.
- El cursor se mueve solo en la pantalla principal.

## Ejecutar desde el código

```powershell
pip install -r requirements.txt
python hand_tracking.py
```

## Crear el instalador

```powershell
pip install pyinstaller
winget install JRSoftware.InnoSetup
.\build.ps1
```

## Créditos

- La base de detección y dibujo se reconstruyó a partir de un video de
  "Computer Vision 101".
- El suavizado One Euro y el seguimiento por posición se adaptaron del proyecto
  `hands-detect-figer-motion`.
- Modelo y detección: MediaPipe (Google, Apache 2.0).
