"""
utils.py - Utilidades transversales del sistema.

Funciones auxiliares sin dependencias internas para mantener módulos limpios.
"""

import hashlib
import time
import re
import unicodedata
from pathlib import Path
from typing import Any


def calcular_hash_archivo(ruta: Path) -> str:
    """
    Calcula el hash SHA-256 de un archivo en disco.
    Usado para detectar cambios entre ejecuciones y evitar reprocesamiento.
    """
    sha256 = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(65536), b""):
            sha256.update(bloque)
    return sha256.hexdigest()


def calcular_hash_texto(texto: str) -> str:
    """Calcula el hash SHA-256 de una cadena de texto."""
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def normalizar_texto(texto: str) -> str:
    """
    Normalización básica de texto:
    - Elimina caracteres de control (excepto newlines)
    - Normaliza unicode a NFC
    - Colapsa múltiples espacios y líneas en blanco
    """
    # Normalizar unicode
    texto = unicodedata.normalize("NFC", texto)
    # Eliminar caracteres de control excepto \n y \t
    texto = re.sub(r"[\x00-\x08\x0b-\x0c\x0e-\x1f\x7f]", "", texto)
    # Colapsar múltiples espacios en uno
    texto = re.sub(r"[ \t]+", " ", texto)
    # Colapsar más de 3 newlines consecutivos en 2
    texto = re.sub(r"\n{3,}", "\n\n", texto)
    return texto.strip()


def estimar_tokens(texto: str) -> int:
    """
    Estimación rápida de tokens sin llamar a la API.
    Aproximación: 1 token ≈ 4 caracteres en español.
    Suficiente para control de costo; no usar para billing exacto.
    """
    return max(1, len(texto) // 4)


def estimar_costo_openai(tokens_entrada: int, tokens_salida: int, modelo: str) -> float:
    """
    Estima el costo en USD de una llamada a OpenAI.
    Precios aproximados a 2025; actualizar según tarifa vigente.
    """
    precios = {
        "gpt-4o":       (0.0025, 0.010),   # (entrada/1k, salida/1k)
        "gpt-4o-mini":  (0.00015, 0.0006),
        "gpt-4-turbo":  (0.010, 0.030),
        "gpt-3.5-turbo": (0.0005, 0.0015),
    }
    entrada_p, salida_p = precios.get(modelo, (0.002, 0.006))
    costo = (tokens_entrada / 1000) * entrada_p + (tokens_salida / 1000) * salida_p
    return round(costo, 6)


def estimar_costo_anthropic(tokens_entrada: int, tokens_salida: int, modelo: str) -> float:
    """Estima el costo en USD de una llamada a Anthropic."""
    precios = {
        "claude-sonnet-4-6":        (0.003, 0.015),
        "claude-haiku-4-5-20251001": (0.00025, 0.00125),
        "claude-opus-4-7":          (0.015, 0.075),
    }
    entrada_p, salida_p = precios.get(modelo, (0.003, 0.015))
    costo = (tokens_entrada / 1000) * entrada_p + (tokens_salida / 1000) * salida_p
    return round(costo, 6)


def truncar_texto(texto: str, max_chars: int) -> str:
    """Trunca texto respetando fin de párrafo para no cortar a la mitad."""
    if len(texto) <= max_chars:
        return texto
    truncado = texto[:max_chars]
    ultimo_parrafo = truncado.rfind("\n\n")
    if ultimo_parrafo > max_chars * 0.7:
        return truncado[:ultimo_parrafo].strip()
    return truncado.strip()


def formato_duracion(segundos: float) -> str:
    """Formatea duración en texto legible."""
    if segundos < 60:
        return f"{segundos:.1f}s"
    minutos = int(segundos // 60)
    segs = segundos % 60
    return f"{minutos}m {segs:.0f}s"


def limpiar_nombre_archivo(nombre: str) -> str:
    """Sanitiza un nombre de archivo eliminando caracteres problemáticos."""
    nombre = unicodedata.normalize("NFD", nombre)
    nombre = nombre.encode("ascii", "ignore").decode("ascii")
    nombre = re.sub(r"[^\w\s\-\.]", "_", nombre)
    nombre = re.sub(r"\s+", "_", nombre)
    return nombre[:200]


def es_linea_irrelevante(linea: str, patrones_ignorar: list[str]) -> bool:
    """Verifica si una línea coincide con algún patrón de contenido irrelevante."""
    linea_stripped = linea.strip()
    if not linea_stripped:
        return True
    for patron in patrones_ignorar:
        if re.match(patron, linea_stripped, re.IGNORECASE):
            return True
    return False


class TemporizadorEtapa:
    """
    Context manager para medir y registrar la duración de etapas de proceso.

    Uso:
        with TemporizadorEtapa("Extracción de texto", logger) as t:
            ...
        # Al salir imprime la duración
    """

    def __init__(self, nombre: str, logger: Any = None):
        self.nombre = nombre
        self.logger = logger
        self.inicio: float = 0.0
        self.duracion: float = 0.0

    def __enter__(self):
        self.inicio = time.perf_counter()
        if self.logger:
            self.logger.info(f"[INICIO] {self.nombre}")
        return self

    def __exit__(self, *_):
        self.duracion = time.perf_counter() - self.inicio
        if self.logger:
            self.logger.info(
                f"[FIN]   {self.nombre} — {formato_duracion(self.duracion)}"
            )
