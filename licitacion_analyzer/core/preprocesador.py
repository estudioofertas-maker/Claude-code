"""
preprocesador.py - Limpieza y etiquetado de texto sin uso de IA.

Aplica heurísticas para:
- eliminar contenido irrelevante (portadas, índices, pies de página)
- normalizar texto
- dividir en bloques temáticos
- etiquetar bloques como tecnico | contractual_legal | economico_comercial

Sin llamadas a IA. Todo basado en reglas y palabras clave configurables.
"""

import re
from dataclasses import dataclass, field
from typing import Literal

from logger_config import get_logger
from core.lector_archivos import DocumentoRaw
from core.utils import normalizar_texto, es_linea_irrelevante
import config

logger = get_logger("licitacion_analyzer.preprocesador")

CategoriaBloque = Literal["tecnico", "contractual_legal", "economico_comercial", "desconocido"]


@dataclass
class BloqueTexto:
    """
    Fragmento de texto preprocesado con su categoría estimada y trazabilidad.
    """
    texto: str
    categoria: CategoriaBloque
    archivo_origen: str
    indice_bloque: int
    num_chars: int = 0
    relevancia_score: float = 0.0

    def __post_init__(self):
        self.num_chars = len(self.texto)


# ─── Filtrado de líneas irrelevantes ─────────────────────────────────────────

def _es_pagina_irrelevante(bloque: str) -> bool:
    """
    Detecta si un bloque completo es basura: índice, portada, páginas en blanco.
    """
    lineas = [l.strip() for l in bloque.splitlines() if l.strip()]
    if not lineas:
        return True

    # Bloque muy corto con solo números o separadores
    if len(lineas) <= 3:
        todo_numeros = all(re.match(r"^[\d\s\.\-]+$", l) for l in lineas)
        if todo_numeros:
            return True

    texto_unido = " ".join(lineas).lower()

    # Índices / tabla de contenido explícita
    if re.match(r"^(índice|table of contents|contenido|indice general)", texto_unido):
        return True

    # Páginas de firma o aprobación sin contenido real
    firmas_keywords = ["firma:", "firmado por:", "approved by:", "elaborado por:"]
    if sum(1 for kw in firmas_keywords if kw in texto_unido) >= 2 and len(lineas) < 8:
        return True

    return False


def _filtrar_lineas(texto: str) -> str:
    """Elimina líneas individuales que coinciden con patrones irrelevantes."""
    lineas_filtradas: list[str] = []
    for linea in texto.splitlines():
        if not es_linea_irrelevante(linea, config.IRRELEVANT_PATTERNS):
            lineas_filtradas.append(linea)
    return "\n".join(lineas_filtradas)


# ─── Clasificación por palabras clave ────────────────────────────────────────

def _puntuar_categoria(texto: str) -> CategoriaBloque:
    """
    Asigna categoría al bloque según densidad de palabras clave.
    Devuelve la categoría con mayor puntaje.
    """
    texto_lower = texto.lower()

    def contar(keywords: list[str]) -> int:
        return sum(1 for kw in keywords if kw in texto_lower)

    score_tecnico      = contar(config.KEYWORDS_TECNICO)
    score_contractual  = contar(config.KEYWORDS_CONTRACTUAL)
    score_comercial    = contar(config.KEYWORDS_COMERCIAL)

    max_score = max(score_tecnico, score_contractual, score_comercial)
    if max_score == 0:
        return "desconocido"

    if score_tecnico == max_score:
        return "tecnico"
    if score_contractual == max_score:
        return "contractual_legal"
    return "economico_comercial"


def _calcular_relevancia(texto: str) -> float:
    """
    Puntúa la relevancia del bloque (0-1) en base a densidad de keywords EPC.
    Bloques con mayor densidad de términos técnicos o contractuales se priorizan.
    """
    todas_keywords = (
        config.KEYWORDS_TECNICO
        + config.KEYWORDS_CONTRACTUAL
        + config.KEYWORDS_COMERCIAL
    )
    texto_lower = texto.lower()
    total = len(todas_keywords)
    hits = sum(1 for kw in todas_keywords if kw in texto_lower)
    palabras = max(1, len(texto.split()))
    # Puntaje relativo a densidad y a tamaño del bloque
    densidad = hits / palabras
    return min(1.0, densidad * 20 + hits / total)


# ─── División en bloques ──────────────────────────────────────────────────────

def _dividir_en_bloques(texto: str, separador_min_chars: int = 200) -> list[str]:
    """
    Divide el texto en bloques lógicos usando saltos de párrafo doble,
    encabezados detectados o headers de sección típicos.
    """
    # Dividir por doble salto de línea (párrafos)
    bloques_raw = re.split(r"\n{2,}", texto)

    bloques: list[str] = []
    acumulado = ""

    for bloque in bloques_raw:
        bloque = bloque.strip()
        if not bloque:
            continue

        # Si el bloque empieza con un encabezado típico de sección, forzar corte
        es_encabezado = bool(
            re.match(
                r"^(\d+[\.\)]\s+[A-ZÁÉÍÓÚÑ]|[A-ZÁÉÍÓÚÑ]{3,}[\s\:]+)",
                bloque,
            )
        )

        if es_encabezado and acumulado:
            bloques.append(acumulado.strip())
            acumulado = bloque
        else:
            acumulado = (acumulado + "\n\n" + bloque).strip()

        # Forzar corte si el acumulado supera el mínimo y termina en punto
        if len(acumulado) >= separador_min_chars and acumulado.endswith("."):
            bloques.append(acumulado.strip())
            acumulado = ""

    if acumulado.strip():
        bloques.append(acumulado.strip())

    return [b for b in bloques if len(b) > 30]


# ─── Pipeline principal ───────────────────────────────────────────────────────

def preprocesar_documento(doc: DocumentoRaw) -> list[BloqueTexto]:
    """
    Preprocesa un DocumentoRaw y retorna una lista de BloqueTexto clasificados.

    Pipeline:
    1. Normaliza texto
    2. Filtra líneas irrelevantes
    3. Divide en bloques
    4. Descarta bloques irrelevantes
    5. Clasifica y puntúa cada bloque
    """
    if not doc.texto:
        logger.warning(f"Documento sin texto: {doc.archivo}")
        return []

    texto_norm = normalizar_texto(doc.texto)
    texto_filtrado = _filtrar_lineas(texto_norm)

    bloques_raw = _dividir_en_bloques(texto_filtrado)
    logger.debug(f"{doc.archivo}: {len(bloques_raw)} bloques antes de filtrado")

    bloques_resultado: list[BloqueTexto] = []
    for i, texto_bloque in enumerate(bloques_raw):
        if _es_pagina_irrelevante(texto_bloque):
            continue

        categoria = _puntuar_categoria(texto_bloque)
        relevancia = _calcular_relevancia(texto_bloque)

        bloque = BloqueTexto(
            texto=texto_bloque,
            categoria=categoria,
            archivo_origen=doc.archivo,
            indice_bloque=i,
            relevancia_score=relevancia,
        )
        bloques_resultado.append(bloque)

    logger.info(
        f"{doc.archivo}: {len(bloques_resultado)} bloques procesados "
        f"(descartados: {len(bloques_raw) - len(bloques_resultado)})"
    )
    return bloques_resultado


def preprocesar_todos(docs: list[DocumentoRaw]) -> list[BloqueTexto]:
    """Preprocesa una lista de documentos y retorna todos sus bloques."""
    todos: list[BloqueTexto] = []
    for doc in docs:
        if doc.error:
            logger.warning(f"Omitiendo {doc.archivo} por error previo: {doc.error}")
            continue
        todos.extend(preprocesar_documento(doc))

    logger.info(f"Total bloques preprocesados: {len(todos)}")
    return todos
