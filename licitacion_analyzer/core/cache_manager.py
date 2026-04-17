"""
cache_manager.py - Sistema de caché persistente por archivo y por chunk.

Evita reprocesamiento y llamadas redundantes a la IA cuando:
- el archivo no cambió (mismo hash)
- el chunk no cambió (mismo hash de texto)

Usa la BD SQLite como backend principal y archivos JSON en /cache como
respaldo secundario para recuperación sin BD.
"""

import json
from pathlib import Path
from typing import Optional

from logger_config import get_logger
from core.base_datos import BaseDatos
from core.chunker import Chunk
import config

logger = get_logger("licitacion_analyzer.cache")


class CacheManager:
    """
    Gestor de caché para análisis IA.

    Niveles de caché:
    1. BD SQLite (analisis_chunks por hash_chunk) → fuente primaria
    2. Archivo JSON en data/cache/ → respaldo legible
    """

    def __init__(
        self,
        db: BaseDatos,
        cache_dir: Path = config.CACHE_DIR,
        activo: bool = config.USE_CACHE,
    ):
        self.db = db
        self.cache_dir = Path(cache_dir)
        self.activo = activo
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        self._hits = 0
        self._misses = 0

    # ── Chunk cache ───────────────────────────────────────────────────────────

    def obtener_analisis(self, chunk: Chunk) -> Optional[dict]:
        """
        Busca análisis previo para este chunk.

        Primero consulta BD por hash_chunk.
        Si no está en BD, busca archivo JSON en cache_dir.
        Retorna la respuesta IA como dict, o None si no hay caché.
        """
        if not self.activo:
            return None

        # 1. Buscar en BD
        registro = self.db.recuperar_analisis_por_hash(chunk.hash_chunk)
        if registro:
            self._hits += 1
            logger.info(f"Cache HIT (BD): {chunk.chunk_id}")
            respuesta = registro.get("respuesta_ia")
            if isinstance(respuesta, dict):
                return respuesta
            if isinstance(respuesta, str):
                try:
                    return json.loads(respuesta)
                except json.JSONDecodeError:
                    pass

        # 2. Buscar en archivo JSON
        json_path = self._ruta_json(chunk.hash_chunk)
        if json_path.exists():
            try:
                datos = json.loads(json_path.read_text(encoding="utf-8"))
                self._hits += 1
                logger.info(f"Cache HIT (JSON): {chunk.chunk_id}")
                return datos
            except Exception as e:
                logger.warning(f"Cache JSON corrupto para {chunk.chunk_id}: {e}")

        self._misses += 1
        logger.debug(f"Cache MISS: {chunk.chunk_id}")
        return None

    def guardar_analisis(
        self,
        chunk: Chunk,
        respuesta: dict,
        proveedor_modelo: str = "",
    ) -> None:
        """
        Persiste la respuesta IA para un chunk en BD y archivo JSON.
        """
        if not self.activo:
            return

        archivos_str = ", ".join(chunk.archivos_ref)

        # Guardar en BD
        self.db.guardar_analisis_chunk(
            chunk_id=chunk.chunk_id,
            hash_chunk=chunk.hash_chunk,
            archivo_origen=archivos_str,
            categoria=chunk.categoria,
            respuesta_ia=respuesta,
            proveedor_modelo=proveedor_modelo,
        )

        # Guardar JSON de respaldo
        json_path = self._ruta_json(chunk.hash_chunk)
        try:
            json_path.write_text(
                json.dumps(respuesta, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError as e:
            logger.warning(f"No se pudo escribir cache JSON {json_path.name}: {e}")

        logger.debug(f"Cache guardado: {chunk.chunk_id}")

    # ── Archivo cache ─────────────────────────────────────────────────────────

    def archivo_ya_procesado(self, hash_archivo: str) -> bool:
        """
        Retorna True si este hash de archivo ya fue procesado en alguna ejecución anterior.
        """
        if not self.activo:
            return False
        return self.db.hash_archivo_conocido(hash_archivo)

    # ── Estadísticas ──────────────────────────────────────────────────────────

    @property
    def hits(self) -> int:
        return self._hits

    @property
    def misses(self) -> int:
        return self._misses

    @property
    def tasa_hit(self) -> float:
        total = self._hits + self._misses
        return self._hits / total if total > 0 else 0.0

    def resumen(self) -> str:
        return (
            f"Cache: {self._hits} hits, {self._misses} misses "
            f"({self.tasa_hit:.0%} tasa de reutilización)"
        )

    # ── Limpieza ──────────────────────────────────────────────────────────────

    def limpiar_cache_json(self) -> int:
        """Elimina todos los archivos JSON de caché. Retorna cantidad eliminada."""
        eliminados = 0
        for f in self.cache_dir.glob("chunk_*.json"):
            try:
                f.unlink()
                eliminados += 1
            except OSError:
                pass
        logger.info(f"Cache JSON limpiado: {eliminados} archivos eliminados")
        return eliminados

    # ── Interno ───────────────────────────────────────────────────────────────

    def _ruta_json(self, hash_chunk: str) -> Path:
        return self.cache_dir / f"chunk_{hash_chunk[:16]}.json"
