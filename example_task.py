"""
Ejemplos de uso de TelegramNotifier
=====================================
Ejecuta este archivo para probar las tres formas de notificación.

Requisitos previos:
    1. cp .env.example .env
    2. Completa .env con tu TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID
    3. pip install -r requirements.txt
"""

import time
from telegram_notifier import TelegramNotifier

notifier = TelegramNotifier()


# ──────────────────────────────────────────────
# 1. Envío directo de mensajes
# ──────────────────────────────────────────────

def demo_directo():
    notifier.info("Script iniciado correctamente.")
    notifier.send("Mensaje personalizado con <b>HTML</b> y <i>formato</i>.")
    notifier.notify_warning("Demo", "El disco supera el 80% de uso.")


# ──────────────────────────────────────────────
# 2. Decorador  @notifier.task(...)
# ──────────────────────────────────────────────

@notifier.task("Procesamiento de datos")
def procesar_datos():
    print("Procesando datos...")
    time.sleep(1)          # Simula trabajo
    print("Datos procesados.")


@notifier.task("Tarea con error simulado")
def tarea_fallida():
    print("Iniciando tarea que fallará...")
    time.sleep(0.5)
    raise ValueError("Archivo de entrada no encontrado.")


# ──────────────────────────────────────────────
# 3. Context manager  with notifier.task_context(...)
# ──────────────────────────────────────────────

def demo_context_manager():
    with notifier.task_context("Generación de reporte PDF"):
        print("Generando reporte...")
        time.sleep(1)
        print("Reporte generado.")


# ──────────────────────────────────────────────
# Punto de entrada
# ──────────────────────────────────────────────

if __name__ == "__main__":
    print("=== Demo 1: mensajes directos ===")
    demo_directo()

    print("\n=== Demo 2: decorador (éxito) ===")
    procesar_datos()

    print("\n=== Demo 3: context manager ===")
    demo_context_manager()

    print("\n=== Demo 4: decorador (error) ===")
    try:
        tarea_fallida()
    except ValueError:
        pass  # El notifier ya capturó y notificó el error

    print("\nRevisa tu Telegram — deberías tener los mensajes.")
