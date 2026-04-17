"""
logger_config.py - Configuración centralizada de logging.

Provee un logger con salida simultánea a consola y archivo rotante.
Registra tiempos, errores y progreso. Nunca usa print() en producción.
"""

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from datetime import datetime


def setup_logger(
    name: str = "licitacion_analyzer",
    log_dir: Path | None = None,
    level: str = "INFO",
) -> logging.Logger:
    """
    Crea y retorna un logger configurado con handler de consola y archivo rotante.

    Args:
        name:    Nombre del logger.
        log_dir: Directorio donde guardar el archivo de log. Si es None, solo consola.
        level:   Nivel de logging (DEBUG, INFO, WARNING, ERROR).

    Returns:
        Logger configurado listo para usar.
    """
    logger = logging.getLogger(name)

    # Evitar duplicar handlers si ya fue configurado
    if logger.handlers:
        return logger

    logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    fmt = logging.Formatter(
        fmt="%(asctime)s [%(levelname)-8s] %(name)s — %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # ── Consola ────────────────────────────────────────────────────────────────
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(fmt)
    logger.addHandler(console_handler)

    # ── Archivo rotante ────────────────────────────────────────────────────────
    if log_dir is not None:
        log_dir = Path(log_dir)
        log_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d")
        log_file = log_dir / f"analyzer_{timestamp}.log"

        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=10 * 1024 * 1024,  # 10 MB
            backupCount=5,
            encoding="utf-8",
        )
        file_handler.setFormatter(fmt)
        logger.addHandler(file_handler)

    return logger


def get_logger(name: str = "licitacion_analyzer") -> logging.Logger:
    """Obtiene un logger ya configurado por su nombre."""
    return logging.getLogger(name)
