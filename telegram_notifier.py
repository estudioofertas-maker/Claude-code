"""
Telegram Task Notifier
======================
Envía notificaciones a Telegram sobre el estado de ejecución de tareas.

Uso rápido:
    from telegram_notifier import TelegramNotifier

    notifier = TelegramNotifier()
    notifier.send("Mensaje directo")

Como decorador:
    @notifier.task("Nombre de mi tarea")
    def mi_tarea():
        ...

Como context manager:
    with notifier.task_context("Nombre de mi tarea"):
        ...
"""

import os
import time
import traceback
import functools
from datetime import datetime
from contextlib import contextmanager

import requests
from dotenv import load_dotenv

load_dotenv()

# Emojis de estado
EMOJI = {
    "start":   "▶️",
    "success": "✅",
    "error":   "❌",
    "warning": "⚠️",
    "info":    "ℹ️",
    "clock":   "🕐",
}


class TelegramNotifier:
    """Cliente de notificaciones para Telegram."""

    def __init__(self, token: str = None, chat_id: str = None):
        """
        Args:
            token:   Token del bot. Si no se pasa, se lee de TELEGRAM_BOT_TOKEN.
            chat_id: ID del chat destino. Si no se pasa, se lee de TELEGRAM_CHAT_ID.
        """
        self.token = token or os.getenv("TELEGRAM_BOT_TOKEN")
        self.chat_id = chat_id or os.getenv("TELEGRAM_CHAT_ID")

        if not self.token:
            raise ValueError(
                "Falta el token del bot. "
                "Define TELEGRAM_BOT_TOKEN en tu archivo .env o pásalo al constructor."
            )
        if not self.chat_id:
            raise ValueError(
                "Falta el chat_id. "
                "Define TELEGRAM_CHAT_ID en tu archivo .env o pásalo al constructor."
            )

        self._api_url = f"https://api.telegram.org/bot{self.token}/sendMessage"

    # ------------------------------------------------------------------
    # API pública
    # ------------------------------------------------------------------

    def send(self, message: str, parse_mode: str = "HTML") -> bool:
        """Envía un mensaje de texto plano a Telegram.

        Returns:
            True si el mensaje se envió correctamente, False en caso contrario.
        """
        payload = {
            "chat_id": self.chat_id,
            "text": message,
            "parse_mode": parse_mode,
        }
        try:
            response = requests.post(self._api_url, json=payload, timeout=10)
            response.raise_for_status()
            return True
        except requests.RequestException as exc:
            print(f"[TelegramNotifier] Error al enviar mensaje: {exc}")
            return False

    def notify_start(self, task_name: str) -> None:
        """Notifica que una tarea comenzó."""
        now = _now()
        self.send(
            f"{EMOJI['start']} <b>Tarea iniciada</b>\n"
            f"<b>Nombre:</b> {task_name}\n"
            f"{EMOJI['clock']} <b>Hora:</b> {now}"
        )

    def notify_success(self, task_name: str, elapsed: float = None) -> None:
        """Notifica que una tarea finalizó con éxito."""
        now = _now()
        duration = f"\n⏱ <b>Duración:</b> {_format_elapsed(elapsed)}" if elapsed is not None else ""
        self.send(
            f"{EMOJI['success']} <b>Tarea completada</b>\n"
            f"<b>Nombre:</b> {task_name}\n"
            f"{EMOJI['clock']} <b>Hora:</b> {now}"
            f"{duration}"
        )

    def notify_error(self, task_name: str, error: Exception, elapsed: float = None) -> None:
        """Notifica que una tarea falló."""
        now = _now()
        duration = f"\n⏱ <b>Duración:</b> {_format_elapsed(elapsed)}" if elapsed is not None else ""
        tb = traceback.format_exc()
        # Telegram tiene límite de 4096 caracteres por mensaje
        tb_snippet = tb[-800:] if len(tb) > 800 else tb
        self.send(
            f"{EMOJI['error']} <b>Tarea fallida</b>\n"
            f"<b>Nombre:</b> {task_name}\n"
            f"{EMOJI['clock']} <b>Hora:</b> {now}"
            f"{duration}\n"
            f"<b>Error:</b> {type(error).__name__}: {error}\n\n"
            f"<pre>{tb_snippet}</pre>"
        )

    def notify_warning(self, task_name: str, message: str) -> None:
        """Envía una advertencia asociada a una tarea."""
        self.send(
            f"{EMOJI['warning']} <b>Advertencia en:</b> {task_name}\n"
            f"{message}"
        )

    def info(self, message: str) -> None:
        """Envía un mensaje informativo genérico."""
        self.send(f"{EMOJI['info']} {message}")

    # ------------------------------------------------------------------
    # Decorador
    # ------------------------------------------------------------------

    def task(self, task_name: str = None):
        """Decorador que notifica inicio, éxito o error de la función decorada.

        Ejemplo:
            @notifier.task("Importación diaria de datos")
            def importar_datos():
                ...
        """
        def decorator(func):
            name = task_name or func.__name__

            @functools.wraps(func)
            def wrapper(*args, **kwargs):
                self.notify_start(name)
                start = time.monotonic()
                try:
                    result = func(*args, **kwargs)
                    self.notify_success(name, elapsed=time.monotonic() - start)
                    return result
                except Exception as exc:
                    self.notify_error(name, exc, elapsed=time.monotonic() - start)
                    raise
            return wrapper
        return decorator

    # ------------------------------------------------------------------
    # Context manager
    # ------------------------------------------------------------------

    @contextmanager
    def task_context(self, task_name: str):
        """Context manager que notifica inicio, éxito o error del bloque.

        Ejemplo:
            with notifier.task_context("Generación de reporte"):
                generar_reporte()
        """
        self.notify_start(task_name)
        start = time.monotonic()
        try:
            yield self
            self.notify_success(task_name, elapsed=time.monotonic() - start)
        except Exception as exc:
            self.notify_error(task_name, exc, elapsed=time.monotonic() - start)
            raise


# ------------------------------------------------------------------
# Helpers internos
# ------------------------------------------------------------------

def _now() -> str:
    return datetime.now().strftime("%d/%m/%Y %H:%M:%S")


def _format_elapsed(seconds: float) -> str:
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    minutes, secs = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m {secs}s"
    hours, mins = divmod(minutes, 60)
    return f"{hours}h {mins}m {secs}s"
