"""
lector_archivos.py - Ingesta y lectura de archivos desde la carpeta de entrada.

Detecta tipo de archivo, valida soporte y construye la estructura normalizada
de documentos para el resto del pipeline. Nunca lanza excepciones sin capturar.
"""

import os
from pathlib import Path
from typing import Generator
from dataclasses import dataclass, field

from logger_config import get_logger
from core.utils import calcular_hash_archivo

logger = get_logger("licitacion_analyzer.lector")

EXTENSIONES_SOPORTADAS = {
    ".pdf":  "pdf",
    ".docx": "word",
    ".doc":  "word",
    ".xlsx": "excel",
    ".xls":  "excel",
    ".txt":  "texto",
}


@dataclass
class DocumentoRaw:
    """
    Estructura normalizada de un documento leído desde disco.
    El texto se rellena en la etapa de extracción.
    """
    archivo: str
    ruta: Path
    tipo: str
    hash_archivo: str
    texto: str = ""
    metadatos: dict = field(default_factory=dict)
    error: str = ""


def descubrir_archivos(carpeta: Path) -> list[Path]:
    """
    Devuelve todos los archivos dentro de carpeta y subcarpetas,
    ordenados alfabéticamente.
    """
    carpeta = Path(carpeta)
    if not carpeta.exists():
        logger.error(f"Carpeta de entrada no existe: {carpeta}")
        return []

    archivos = sorted(
        p for p in carpeta.rglob("*")
        if p.is_file() and not p.name.startswith(".")
    )
    logger.info(f"Archivos encontrados en {carpeta}: {len(archivos)}")
    return archivos


def leer_carpeta(carpeta: Path) -> tuple[list[DocumentoRaw], list[Path]]:
    """
    Lee todos los archivos de una carpeta y construye DocumentoRaw por cada uno.

    Returns:
        (documentos_soportados, archivos_omitidos)
    """
    carpeta = Path(carpeta)
    archivos = descubrir_archivos(carpeta)

    soportados: list[DocumentoRaw] = []
    omitidos: list[Path] = []

    for ruta in archivos:
        extension = ruta.suffix.lower()
        tipo = EXTENSIONES_SOPORTADAS.get(extension)

        if tipo is None:
            logger.warning(f"Omitido (formato no soportado): {ruta.name}")
            omitidos.append(ruta)
            continue

        try:
            hash_archivo = calcular_hash_archivo(ruta)
        except OSError as e:
            logger.error(f"No se pudo leer hash de {ruta.name}: {e}")
            omitidos.append(ruta)
            continue

        doc = DocumentoRaw(
            archivo=ruta.name,
            ruta=ruta,
            tipo=tipo,
            hash_archivo=hash_archivo,
        )
        soportados.append(doc)
        logger.debug(f"Registrado: {ruta.name} [{tipo}] hash={hash_archivo[:8]}…")

    logger.info(
        f"Ingesta: {len(soportados)} soportados, {len(omitidos)} omitidos"
    )
    return soportados, omitidos


def iterar_documentos(carpeta: Path) -> Generator[DocumentoRaw, None, None]:
    """Generador que produce DocumentoRaw uno a uno para carpetas grandes."""
    soportados, _ = leer_carpeta(carpeta)
    yield from soportados
