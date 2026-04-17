"""
clasificador.py - Agrupación inteligente de bloques en lotes por categoría.

Organiza bloques en lotes procesables por la IA:
- agrupa por categoría (tecnico, contractual_legal, economico_comercial)
- respeta límite de tamaño configurable por lote
- abre automáticamente nuevos lotes cuando se supera el umbral
- mantiene trazabilidad de qué archivos y bloques componen cada lote
"""

from dataclasses import dataclass, field
from typing import Iterator

from logger_config import get_logger
from core.preprocesador import BloqueTexto
import config

logger = get_logger("licitacion_analyzer.clasificador")


@dataclass
class LoteAnalisis:
    """
    Lote de bloques agrupados por categoría, listos para enviar a IA.

    lote_id:     Identificador único: ej. "tecnico_1", "contractual_legal_2"
    categoria:   Categoría dominante del lote
    bloques:     Lista de BloqueTexto incluidos
    texto_unido: Texto concatenado de todos los bloques del lote
    archivos:    Conjunto de archivos fuente en el lote
    num_chars:   Total de caracteres del lote
    """
    lote_id: str
    categoria: str
    bloques: list[BloqueTexto] = field(default_factory=list)
    texto_unido: str = ""
    archivos: set[str] = field(default_factory=set)
    num_chars: int = 0

    def agregar_bloque(self, bloque: BloqueTexto) -> None:
        separador = "\n\n---\n\n" if self.texto_unido else ""
        self.texto_unido += separador + bloque.texto
        self.bloques.append(bloque)
        self.archivos.add(bloque.archivo_origen)
        self.num_chars = len(self.texto_unido)

    @property
    def archivos_lista(self) -> list[str]:
        return sorted(self.archivos)

    @property
    def num_bloques(self) -> int:
        return len(self.bloques)


# ─── Clasificación y agrupación ───────────────────────────────────────────────

class AgrupadorLotes:
    """
    Distribuye bloques en lotes respetando:
    - categoría del bloque
    - límite máximo de caracteres por lote (BATCH_MAX_CHARS)

    Al superar el límite, cierra el lote actual y abre uno nuevo.
    """

    def __init__(self, max_chars_por_lote: int = config.BATCH_MAX_CHARS):
        self.max_chars = max_chars_por_lote
        self._lotes_abiertos: dict[str, LoteAnalisis] = {}
        self._contadores: dict[str, int] = {}
        self._lotes_cerrados: list[LoteAnalisis] = []

    def _nuevo_lote_id(self, categoria: str) -> str:
        self._contadores[categoria] = self._contadores.get(categoria, 0) + 1
        return f"{categoria}_{self._contadores[categoria]}"

    def _obtener_lote_activo(self, categoria: str) -> LoteAnalisis:
        """Retorna el lote abierto para la categoría, o crea uno nuevo."""
        if categoria not in self._lotes_abiertos:
            lote_id = self._nuevo_lote_id(categoria)
            self._lotes_abiertos[categoria] = LoteAnalisis(
                lote_id=lote_id, categoria=categoria
            )
        return self._lotes_abiertos[categoria]

    def _cerrar_lote(self, categoria: str) -> None:
        """Cierra el lote activo para esa categoría y lo mueve a cerrados."""
        lote = self._lotes_abiertos.pop(categoria, None)
        if lote and lote.num_bloques > 0:
            self._lotes_cerrados.append(lote)
            logger.debug(
                f"Lote cerrado: {lote.lote_id} — "
                f"{lote.num_bloques} bloques, {lote.num_chars:,} chars, "
                f"archivos: {lote.archivos_lista}"
            )

    def agregar(self, bloque: BloqueTexto) -> None:
        """Agrega un bloque al lote correspondiente, rotando si es necesario."""
        categoria = bloque.categoria

        # Bloques desconocidos van al lote técnico por defecto
        if categoria == "desconocido":
            categoria = "tecnico"

        lote = self._obtener_lote_activo(categoria)

        # Si agregar este bloque supera el límite, cerrar y abrir nuevo lote
        if lote.num_chars + len(bloque.texto) > self.max_chars and lote.num_bloques > 0:
            self._cerrar_lote(categoria)
            lote = self._obtener_lote_activo(categoria)

        lote.agregar_bloque(bloque)

    def finalizar(self) -> list[LoteAnalisis]:
        """Cierra todos los lotes abiertos y retorna la lista completa."""
        for categoria in list(self._lotes_abiertos.keys()):
            self._cerrar_lote(categoria)
        return self._lotes_cerrados

    def get_lotes(self) -> list[LoteAnalisis]:
        """Retorna lotes cerrados sin alterar estado."""
        return list(self._lotes_cerrados)


def clasificar_y_agrupar(
    bloques: list[BloqueTexto],
    max_chars: int = config.BATCH_MAX_CHARS,
) -> list[LoteAnalisis]:
    """
    Función principal: recibe bloques preprocesados y retorna lotes listos para IA.

    Ordena por relevancia descendente dentro de cada lote para priorizar
    bloques con más densidad de información antes de enviar a la IA.

    Args:
        bloques:   Lista de BloqueTexto clasificados por preprocesador.
        max_chars: Máximo de caracteres por lote.

    Returns:
        Lista de LoteAnalisis ordenados por categoría y número de lote.
    """
    # Ordenar bloques por relevancia desc para que los más ricos vayan primero
    bloques_ordenados = sorted(bloques, key=lambda b: b.relevancia_score, reverse=True)

    agrupador = AgrupadorLotes(max_chars_por_lote=max_chars)
    for bloque in bloques_ordenados:
        agrupador.agregar(bloque)

    lotes = agrupador.finalizar()

    # Ordenar lotes para proceso determinista: primero contractual, técnico, comercial
    orden_cat = {"contractual_legal": 0, "tecnico": 1, "economico_comercial": 2}
    lotes.sort(key=lambda l: (orden_cat.get(l.categoria, 9), l.lote_id))

    logger.info(
        f"Clasificación: {len(lotes)} lotes — "
        + ", ".join(f"{l.lote_id}({l.num_chars:,}ch)" for l in lotes)
    )
    return lotes


def resumen_lotes(lotes: list[LoteAnalisis]) -> str:
    """Genera string de resumen de la distribución de lotes."""
    lineas = [f"{'Lote':<25} {'Bloques':>8} {'Chars':>10} {'Archivos'}"]
    lineas.append("-" * 65)
    for l in lotes:
        lineas.append(
            f"{l.lote_id:<25} {l.num_bloques:>8} {l.num_chars:>10,}  "
            + ", ".join(l.archivos_lista[:3])
            + ("…" if len(l.archivos_lista) > 3 else "")
        )
    return "\n".join(lineas)
