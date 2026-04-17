"""
proyecto_memory.py - Gestión de memoria persistente por proyecto.

Mantiene el contexto acumulado de análisis anteriores:
- resumen maestro del expediente
- lecciones aprendidas del proyecto
- índice ligero de documentos y hallazgos (lógica tipo RAG simplificada)

La memoria permite que una segunda ejecución sobre la misma licitación
arranque con contexto previo sin repetir análisis ya realizados.
"""

import json
from pathlib import Path
from datetime import datetime
from typing import Optional

from logger_config import get_logger
from core.base_datos import BaseDatos
from core.consolidacion import ResultadoConsolidado
import config

logger = get_logger("licitacion_analyzer.memoria")


class ProyectoMemory:
    """
    Gestor de memoria persistente por proyecto.

    Funcionalidades:
    - cargar contexto previo (resumen maestro + lecciones)
    - guardar nuevo resumen consolidado
    - indexar hallazgos por categoría para recuperación ligera (RAG básico)
    - agregar y consultar lecciones aprendidas
    """

    def __init__(self, proyecto_id: str, db: BaseDatos):
        self.proyecto_id = proyecto_id
        self.db = db
        self._indice: dict[str, list[str]] = {}   # categoría → fragmentos relevantes
        logger.info(f"ProyectoMemory inicializado: {proyecto_id}")

    # ── Resumen maestro ───────────────────────────────────────────────────────

    def cargar_contexto_previo(self) -> Optional[str]:
        """
        Recupera el resumen maestro de la ejecución anterior del proyecto.
        Retorna None si es la primera vez que se procesa este proyecto.
        """
        resumen = self.db.recuperar_resumen_maestro(self.proyecto_id)
        if resumen:
            logger.info(f"Contexto previo cargado para '{self.proyecto_id}'")
        else:
            logger.info(f"Primera ejecución para proyecto '{self.proyecto_id}'")
        return resumen

    def guardar_resultado(self, resultado: ResultadoConsolidado) -> None:
        """Persiste el resultado consolidado como nueva memoria del proyecto."""
        self.db.guardar_resumen_maestro(
            self.proyecto_id,
            resultado.resumen_maestro,
        )
        logger.info(f"Memoria del proyecto '{self.proyecto_id}' actualizada")

    # ── Lecciones aprendidas ──────────────────────────────────────────────────

    def agregar_leccion(
        self,
        categoria: str,
        descripcion: str,
        fuente: str = "",
    ) -> int:
        """Agrega una lección aprendida al repositorio global."""
        lid = self.db.agregar_leccion(categoria, descripcion, fuente)
        logger.info(f"Lección agregada: [{categoria}] {descripcion[:60]}")
        return lid

    def obtener_lecciones_relevantes(
        self,
        categoria: Optional[str] = None,
        limite: int = 20,
    ) -> list[dict]:
        """
        Retorna lecciones aprendidas previas para enriquecer el contexto.
        Usadas como checklist auxiliar, nunca como verdad absoluta.
        """
        return self.db.consultar_lecciones(categoria=categoria, limite=limite)

    def lecciones_como_texto(self, categoria: Optional[str] = None) -> str:
        """Formatea lecciones para incluirlas en prompt o reportes."""
        lecciones = self.obtener_lecciones_relevantes(categoria=categoria)
        if not lecciones:
            return "(Sin lecciones aprendidas registradas)"
        lineas = ["LECCIONES APRENDIDAS PREVIAS (referencia):"]
        for l in lecciones:
            lineas.append(f"  [{l['categoria']}] {l['descripcion']}")
        return "\n".join(lineas)

    # ── Índice ligero tipo RAG ────────────────────────────────────────────────

    def indexar_bloques(self, bloques: list) -> None:
        """
        Indexa bloques de texto por categoría para recuperación rápida.
        No usa embeddings ni vector DB: índice en memoria para la sesión actual.

        Los bloques más relevantes (mayor score) se priorizan en el índice.
        """
        for bloque in bloques:
            cat = getattr(bloque, "categoria", "desconocido")
            if cat not in self._indice:
                self._indice[cat] = []
            if bloque.relevancia_score > 0.05:
                self._indice[cat].append(bloque.texto[:500])

        total = sum(len(v) for v in self._indice.values())
        logger.debug(f"Índice RAG: {total} fragmentos indexados en {len(self._indice)} categorías")

    def recuperar_fragmentos_relevantes(
        self,
        categoria: str,
        max_fragmentos: int = 5,
    ) -> list[str]:
        """
        Recupera los fragmentos más relevantes de una categoría.
        En versiones futuras este método puede evolucionar a búsqueda vectorial.
        """
        fragmentos = self._indice.get(categoria, [])
        return fragmentos[:max_fragmentos]

    def exportar_indice_json(self, ruta: Path) -> None:
        """Exporta el índice de sesión a JSON para análisis externo."""
        try:
            ruta.write_text(
                json.dumps(self._indice, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            logger.debug(f"Índice exportado: {ruta}")
        except OSError as e:
            logger.warning(f"No se pudo exportar índice: {e}")

    # ── Estado del proyecto ────────────────────────────────────────────────────

    def resumen_estado(self) -> dict:
        """Retorna estado actual de la memoria del proyecto."""
        stats = self.db.estadisticas()
        resumen_previo = self.db.recuperar_resumen_maestro(self.proyecto_id)
        return {
            "proyecto_id": self.proyecto_id,
            "tiene_contexto_previo": resumen_previo is not None,
            "lecciones_disponibles": stats["lecciones"],
            "documentos_en_bd": stats["documentos"],
            "chunks_en_bd": stats["chunks_analizados"],
        }
