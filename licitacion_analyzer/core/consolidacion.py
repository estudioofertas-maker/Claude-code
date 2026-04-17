"""
consolidacion.py - Unificación y deduplicación de resultados de análisis IA.

Recibe múltiples respuestas parciales por chunk y produce:
- observaciones unificadas sin redundancia
- preguntas de aclaración depuradas
- riesgos clasificados por severidad
- síntesis maestra del expediente

No usa IA en esta etapa: trabaja sobre el JSON estructurado de cada chunk.
"""

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Optional

from logger_config import get_logger

logger = get_logger("licitacion_analyzer.consolidacion")

SIMILITUD_MIN = 0.78  # Umbral para considerar dos textos como duplicados


# ─── Estructuras de salida ────────────────────────────────────────────────────

@dataclass
class Observacion:
    categoria: str
    tema: str
    descripcion: str
    nivel_riesgo: str        # Alto | Medio | Bajo
    archivo_origen: str
    chunk_ref: str = ""

    def texto_clave(self) -> str:
        return f"{self.categoria}|{self.tema}|{self.descripcion[:80]}"


@dataclass
class Pregunta:
    categoria: str
    pregunta: str
    justificacion: str
    archivo_origen: str
    chunk_ref: str = ""

    def texto_clave(self) -> str:
        return self.pregunta[:80]


@dataclass
class Riesgo:
    categoria: str
    riesgo: str
    severidad: str           # Alto | Medio | Bajo
    fundamento: str
    archivo_origen: str
    chunk_ref: str = ""

    def texto_clave(self) -> str:
        return f"{self.categoria}|{self.riesgo[:80]}"


@dataclass
class ResultadoConsolidado:
    """Producto final del proceso de consolidación."""
    observaciones: list[Observacion] = field(default_factory=list)
    preguntas: list[Pregunta]        = field(default_factory=list)
    riesgos: list[Riesgo]            = field(default_factory=list)
    resumen_maestro: str             = ""
    num_chunks_procesados: int       = 0
    num_chunks_cache: int            = 0


# ─── Deduplicación ────────────────────────────────────────────────────────────

def _similitud(a: str, b: str) -> float:
    """Ratio de similitud entre dos cadenas (SequenceMatcher)."""
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


def _deduplicar(items: list, campo_clave: callable) -> list:
    """
    Elimina elementos similares manteniendo el primero encontrado.
    Usa similitud de texto para detectar duplicados semánticos.
    """
    unicos: list = []
    for item in items:
        clave = campo_clave(item)
        es_dup = any(
            _similitud(clave, campo_clave(existente)) >= SIMILITUD_MIN
            for existente in unicos
        )
        if not es_dup:
            unicos.append(item)
    return unicos


# ─── Normalización de campos ──────────────────────────────────────────────────

def _normalizar_severidad(valor: str) -> str:
    valor = valor.strip().lower()
    if "alto" in valor or "high" in valor or "crítico" in valor:
        return "Alto"
    if "medio" in valor or "medium" in valor or "moderado" in valor:
        return "Medio"
    return "Bajo"


def _normalizar_categoria(valor: str) -> str:
    valor = valor.strip()
    mapeo = {
        "tecnico": "Técnico",
        "técnico": "Técnico",
        "contractual": "Contractual/Legal",
        "contractual_legal": "Contractual/Legal",
        "legal": "Contractual/Legal",
        "comercial": "Económico/Comercial",
        "economico_comercial": "Económico/Comercial",
        "económico": "Económico/Comercial",
    }
    return mapeo.get(valor.lower(), valor.title())


# ─── Parseo de respuestas parciales ──────────────────────────────────────────

def _parsear_observaciones(data: dict, chunk_ref: str) -> list[Observacion]:
    resultado = []
    for item in data.get("observaciones", []):
        if not isinstance(item, dict):
            continue
        descripcion = str(item.get("descripcion", item.get("observacion", ""))).strip()
        if not descripcion:
            continue
        resultado.append(
            Observacion(
                categoria=_normalizar_categoria(str(item.get("categoria", "General"))),
                tema=str(item.get("tema", "Sin tema")).strip(),
                descripcion=descripcion,
                nivel_riesgo=_normalizar_severidad(str(item.get("nivel_riesgo", "Bajo"))),
                archivo_origen=str(item.get("archivo_origen", "")).strip(),
                chunk_ref=chunk_ref,
            )
        )
    return resultado


def _parsear_preguntas(data: dict, chunk_ref: str) -> list[Pregunta]:
    resultado = []
    for item in data.get("preguntas", []):
        if not isinstance(item, dict):
            continue
        pregunta = str(item.get("pregunta", "")).strip()
        if not pregunta:
            continue
        resultado.append(
            Pregunta(
                categoria=_normalizar_categoria(str(item.get("categoria", "General"))),
                pregunta=pregunta,
                justificacion=str(item.get("justificacion", "")).strip(),
                archivo_origen=str(item.get("archivo_origen", "")).strip(),
                chunk_ref=chunk_ref,
            )
        )
    return resultado


def _parsear_riesgos(data: dict, chunk_ref: str) -> list[Riesgo]:
    resultado = []
    for item in data.get("riesgos", []):
        if not isinstance(item, dict):
            continue
        riesgo = str(item.get("riesgo", "")).strip()
        if not riesgo:
            continue
        resultado.append(
            Riesgo(
                categoria=_normalizar_categoria(str(item.get("categoria", "General"))),
                riesgo=riesgo,
                severidad=_normalizar_severidad(str(item.get("severidad", "Bajo"))),
                fundamento=str(item.get("fundamento", "")).strip(),
                archivo_origen=str(item.get("archivo_origen", "")).strip(),
                chunk_ref=chunk_ref,
            )
        )
    return resultado


# ─── Síntesis maestra ─────────────────────────────────────────────────────────

def _construir_resumen_maestro(
    observaciones: list[Observacion],
    preguntas: list[Pregunta],
    riesgos: list[Riesgo],
    resumenes_parciales: list[str],
) -> str:
    """
    Construye síntesis maestra sin IA combinando:
    - resúmenes parciales de cada chunk
    - estadísticas de hallazgos
    - riesgos altos priorizados
    """
    altos = [r for r in riesgos if r.severidad == "Alto"]
    medios = [r for r in riesgos if r.severidad == "Medio"]

    lineas: list[str] = [
        "═══ SÍNTESIS MAESTRA DEL EXPEDIENTE ═══",
        "",
        f"Observaciones identificadas: {len(observaciones)}",
        f"Preguntas de aclaración:      {len(preguntas)}",
        f"Riesgos detectados:           {len(riesgos)} "
        f"({len(altos)} Alto, {len(medios)} Medio, "
        f"{len(riesgos)-len(altos)-len(medios)} Bajo)",
        "",
    ]

    if altos:
        lineas.append("─── RIESGOS CRÍTICOS (Alto) ───")
        for r in altos[:10]:  # Máximo 10 para el resumen
            lineas.append(f"  • [{r.categoria}] {r.riesgo}")
        lineas.append("")

    if resumenes_parciales:
        lineas.append("─── SÍNTESIS POR LOTE ───")
        for i, res in enumerate(resumenes_parciales[:10], 1):
            if res and "[Error" not in res:
                lineas.append(f"\n[{i}] {res.strip()}")

    return "\n".join(lineas)


# ─── Consolidación principal ──────────────────────────────────────────────────

def consolidar_resultados(
    respuestas: list[tuple[str, dict]],  # (chunk_id, respuesta_dict)
    num_cache: int = 0,
) -> ResultadoConsolidado:
    """
    Consolida todas las respuestas parciales de IA en un resultado unificado.

    Args:
        respuestas: Lista de tuplas (chunk_id, dict_respuesta).
        num_cache:  Cuántos chunks se reutilizaron desde caché.

    Returns:
        ResultadoConsolidado con datos deduplicados y priorizados.
    """
    todas_obs: list[Observacion]  = []
    todas_preg: list[Pregunta]    = []
    todos_riesgos: list[Riesgo]   = []
    resumenes: list[str]          = []

    for chunk_id, data in respuestas:
        if not isinstance(data, dict):
            logger.warning(f"Respuesta inválida para {chunk_id}: {type(data)}")
            continue

        todas_obs.extend(_parsear_observaciones(data, chunk_id))
        todas_preg.extend(_parsear_preguntas(data, chunk_id))
        todos_riesgos.extend(_parsear_riesgos(data, chunk_id))

        resumen_chunk = str(data.get("resumen", "")).strip()
        if resumen_chunk:
            resumenes.append(resumen_chunk)

    logger.info(
        f"Antes de deduplicación: "
        f"{len(todas_obs)} obs, {len(todas_preg)} preg, {len(todos_riesgos)} riesgos"
    )

    # Deduplicar
    obs_uniq    = _deduplicar(todas_obs,     lambda o: o.texto_clave())
    preg_uniq   = _deduplicar(todas_preg,    lambda p: p.texto_clave())
    riesg_uniq  = _deduplicar(todos_riesgos, lambda r: r.texto_clave())

    # Ordenar riesgos por severidad
    orden_sev = {"Alto": 0, "Medio": 1, "Bajo": 2}
    riesg_uniq.sort(key=lambda r: orden_sev.get(r.severidad, 9))

    logger.info(
        f"Después de deduplicación: "
        f"{len(obs_uniq)} obs, {len(preg_uniq)} preg, {len(riesg_uniq)} riesgos"
    )

    resumen_maestro = _construir_resumen_maestro(obs_uniq, preg_uniq, riesg_uniq, resumenes)

    return ResultadoConsolidado(
        observaciones=obs_uniq,
        preguntas=preg_uniq,
        riesgos=riesg_uniq,
        resumen_maestro=resumen_maestro,
        num_chunks_procesados=len(respuestas),
        num_chunks_cache=num_cache,
    )
