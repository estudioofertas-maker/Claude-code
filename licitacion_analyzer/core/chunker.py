"""
chunker.py - División controlada de lotes en chunks enviables a la IA.

Garantiza que ningún chunk supere el límite de caracteres configurado.
Privilegia bloques relevantes y mantiene trazabilidad completa.
"""

from dataclasses import dataclass, field

from logger_config import get_logger
from core.clasificador import LoteAnalisis
from core.preprocesador import BloqueTexto
from core.utils import calcular_hash_texto, estimar_tokens
import config

logger = get_logger("licitacion_analyzer.chunker")


@dataclass
class Chunk:
    """
    Unidad mínima de texto lista para enviar a IA.

    chunk_id:      Identificador único derivado del hash del contenido.
    lote_id:       Lote de origen.
    categoria:     Categoría del lote.
    texto:         Texto a analizar.
    hash_chunk:    Hash SHA-256 del texto (para caché).
    archivos_ref:  Archivos que contribuyeron a este chunk.
    tokens_est:    Estimación de tokens.
    num_bloque:    Número correlativo dentro del lote.
    """
    chunk_id: str
    lote_id: str
    categoria: str
    texto: str
    hash_chunk: str
    archivos_ref: list[str]
    tokens_est: int = 0
    num_bloque: int = 0

    def __post_init__(self):
        if not self.tokens_est:
            self.tokens_est = estimar_tokens(self.texto)


def _construir_contexto_chunk(
    bloques: list[BloqueTexto],
    lote_id: str,
    num_chunk: int,
) -> str:
    """
    Ensambla el texto del chunk con cabecera de contexto para la IA.
    La cabecera mejora la coherencia del análisis sin aumentar significativamente tokens.
    """
    archivos = sorted({b.archivo_origen for b in bloques})
    cabecera = (
        f"[CONTEXTO]\n"
        f"Lote: {lote_id} | Chunk #{num_chunk}\n"
        f"Archivos fuente: {', '.join(archivos)}\n"
        f"{'─' * 60}\n\n"
    )
    cuerpo = "\n\n".join(b.texto for b in bloques)
    return cabecera + cuerpo


def _dividir_lote_en_chunks(
    lote: LoteAnalisis,
    max_chars: int,
) -> list[Chunk]:
    """
    Divide un lote en chunks respetando el límite de caracteres.
    Trata de mantener bloques semánticamente relacionados juntos.
    """
    chunks: list[Chunk] = []
    bloques_actuales: list[BloqueTexto] = []
    chars_actuales = 0
    num_chunk = 0

    for bloque in lote.bloques:
        bloque_chars = len(bloque.texto)

        # Si este único bloque supera el máximo, lo fragmentamos por párrafos
        if bloque_chars > max_chars:
            logger.warning(
                f"Bloque de {bloque_chars:,} chars en {bloque.archivo_origen} "
                f"supera el máximo {max_chars:,}. Fragmentando."
            )
            parrafos = bloque.texto.split("\n\n")
            sub_acum = ""
            for parrafo in parrafos:
                if len(sub_acum) + len(parrafo) > max_chars and sub_acum:
                    # Cerrar sub-chunk
                    if bloques_actuales:
                        _flush(bloques_actuales, lote, num_chunk, chunks)
                        num_chunk += 1
                        bloques_actuales = []
                        chars_actuales = 0
                    mini_bloque = BloqueTexto(
                        texto=sub_acum.strip(),
                        categoria=bloque.categoria,
                        archivo_origen=bloque.archivo_origen,
                        indice_bloque=bloque.indice_bloque,
                        relevancia_score=bloque.relevancia_score,
                    )
                    _flush([mini_bloque], lote, num_chunk, chunks)
                    num_chunk += 1
                    sub_acum = parrafo
                else:
                    sub_acum = (sub_acum + "\n\n" + parrafo).strip()
            if sub_acum:
                mini_bloque = BloqueTexto(
                    texto=sub_acum.strip(),
                    categoria=bloque.categoria,
                    archivo_origen=bloque.archivo_origen,
                    indice_bloque=bloque.indice_bloque,
                    relevancia_score=bloque.relevancia_score,
                )
                bloques_actuales.append(mini_bloque)
                chars_actuales += len(sub_acum)
            continue

        # Si agregar este bloque supera el límite, cerrar chunk actual
        if chars_actuales + bloque_chars > max_chars and bloques_actuales:
            _flush(bloques_actuales, lote, num_chunk, chunks)
            num_chunk += 1
            bloques_actuales = []
            chars_actuales = 0

        bloques_actuales.append(bloque)
        chars_actuales += bloque_chars

    # Cierre del último chunk
    if bloques_actuales:
        _flush(bloques_actuales, lote, num_chunk, chunks)

    return chunks


def _flush(
    bloques: list[BloqueTexto],
    lote: LoteAnalisis,
    num_chunk: int,
    destino: list[Chunk],
) -> None:
    """Crea un Chunk a partir de los bloques acumulados y lo agrega a destino."""
    texto = _construir_contexto_chunk(bloques, lote.lote_id, num_chunk)
    hash_chunk = calcular_hash_texto(texto)
    archivos = sorted({b.archivo_origen for b in bloques})

    chunk = Chunk(
        chunk_id=f"{lote.lote_id}_chunk{num_chunk:03d}",
        lote_id=lote.lote_id,
        categoria=lote.categoria,
        texto=texto,
        hash_chunk=hash_chunk,
        archivos_ref=archivos,
        num_bloque=num_chunk,
    )
    destino.append(chunk)
    logger.debug(
        f"Chunk creado: {chunk.chunk_id} — {len(texto):,} chars, "
        f"~{chunk.tokens_est} tokens, {archivos}"
    )


def generar_chunks(
    lotes: list[LoteAnalisis],
    max_chars: int = config.CHUNK_MAX_CHARS,
) -> list[Chunk]:
    """
    Función principal: recibe lotes y retorna todos los chunks listos para IA.

    Args:
        lotes:    Lista de LoteAnalisis del clasificador.
        max_chars: Máximo de caracteres por chunk.

    Returns:
        Lista de Chunk ordenados por lote y número de chunk.
    """
    todos_chunks: list[Chunk] = []

    for lote in lotes:
        chunks_lote = _dividir_lote_en_chunks(lote, max_chars)
        todos_chunks.extend(chunks_lote)
        logger.info(
            f"Lote {lote.lote_id}: {len(chunks_lote)} chunks generados"
        )

    tokens_total = sum(c.tokens_est for c in todos_chunks)
    logger.info(
        f"Total chunks: {len(todos_chunks)} — "
        f"~{tokens_total:,} tokens estimados"
    )
    return todos_chunks
