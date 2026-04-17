"""
generador_excel.py - Generación del informe Excel profesional.

Produce un archivo .xlsx con 4 hojas estructuradas:
1. Resumen_Contrato  — observaciones con nivel de riesgo
2. Preguntas_Aclaracion — preguntas para el mandante
3. Riesgos           — riesgos clasificados por severidad
4. Trazabilidad      — registro de archivos procesados

Formato aplicado: encabezados en negrita, autofiltro, wrap text,
anchos ajustados, panel superior congelado, colores por severidad.
"""

from pathlib import Path
from datetime import datetime
from typing import Optional

import openpyxl
from openpyxl.styles import (
    Font, PatternFill, Alignment, Border, Side
)
from openpyxl.utils import get_column_letter

from logger_config import get_logger
from core.consolidacion import ResultadoConsolidado
from core.lector_archivos import DocumentoRaw
import config

logger = get_logger("licitacion_analyzer.excel")

# ─── Paleta de colores ────────────────────────────────────────────────────────

COLOR_HEADER    = "1F497D"   # Azul oscuro para encabezados
COLOR_ALTO      = "FF4444"   # Rojo para riesgo alto
COLOR_MEDIO     = "FFA500"   # Naranja para riesgo medio
COLOR_BAJO      = "92D050"   # Verde claro para riesgo bajo
COLOR_FILA_ALT  = "EBF1FA"   # Fondo alternado de filas

FONT_HEADER = Font(name="Calibri", bold=True, color="FFFFFF", size=11)
FONT_NORMAL = Font(name="Calibri", size=10)
FONT_RIESGO = Font(name="Calibri", bold=True, size=10, color="FFFFFF")

FILL_HEADER = PatternFill("solid", fgColor=COLOR_HEADER)
FILL_ALTO   = PatternFill("solid", fgColor=COLOR_ALTO)
FILL_MEDIO  = PatternFill("solid", fgColor=COLOR_MEDIO)
FILL_BAJO   = PatternFill("solid", fgColor=COLOR_BAJO)
FILL_ALT    = PatternFill("solid", fgColor=COLOR_FILA_ALT)

ALINEACION_CENTRO = Alignment(horizontal="center", vertical="center", wrap_text=True)
ALINEACION_IZQUIERDA = Alignment(horizontal="left", vertical="top", wrap_text=True)

BORDE_FINO = Border(
    left=Side(style="thin"), right=Side(style="thin"),
    top=Side(style="thin"),  bottom=Side(style="thin"),
)


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _fill_severidad(severidad: str) -> PatternFill:
    sev = severidad.strip().lower()
    if "alto" in sev:
        return FILL_ALTO
    if "medio" in sev:
        return FILL_MEDIO
    return FILL_BAJO


def _escribir_encabezado(ws, columnas: list[str]) -> None:
    """Escribe fila de encabezado con formato."""
    for col, nombre in enumerate(columnas, start=1):
        celda = ws.cell(row=1, column=col, value=nombre)
        celda.font = FONT_HEADER
        celda.fill = FILL_HEADER
        celda.alignment = ALINEACION_CENTRO
        celda.border = BORDE_FINO


def _aplicar_formato_fila(ws, fila: int, num_cols: int, fill_override=None) -> None:
    """Aplica formato base a todas las celdas de una fila de datos."""
    fill = fill_override or (FILL_ALT if fila % 2 == 0 else PatternFill())
    for col in range(1, num_cols + 1):
        celda = ws.cell(row=fila, column=col)
        celda.font = FONT_NORMAL
        celda.alignment = ALINEACION_IZQUIERDA
        celda.border = BORDE_FINO
        if fill:
            celda.fill = fill


def _ajustar_anchos(ws, anchos: list[int]) -> None:
    """Ajusta ancho de columnas en caracteres."""
    for i, ancho in enumerate(anchos, start=1):
        ws.column_dimensions[get_column_letter(i)].width = ancho


def _activar_autofiltro(ws, num_cols: int) -> None:
    """Activa autofiltro en la fila de encabezados."""
    col_final = get_column_letter(num_cols)
    ws.auto_filter.ref = f"A1:{col_final}1"


def _congelar_panel(ws) -> None:
    """Congela la primera fila."""
    ws.freeze_panes = "A2"


# ─── Hojas ────────────────────────────────────────────────────────────────────

def _hoja_resumen_contrato(wb, resultado: ResultadoConsolidado) -> None:
    ws = wb.create_sheet("Resumen_Contrato")
    columnas = ["Categoría", "Tema", "Observación", "Nivel de Riesgo", "Archivo Origen", "Referencia Chunk"]
    _escribir_encabezado(ws, columnas)

    for fila, obs in enumerate(resultado.observaciones, start=2):
        ws.cell(row=fila, column=1, value=obs.categoria)
        ws.cell(row=fila, column=2, value=obs.tema)
        ws.cell(row=fila, column=3, value=obs.descripcion)
        celda_riesgo = ws.cell(row=fila, column=4, value=obs.nivel_riesgo)
        celda_riesgo.fill = _fill_severidad(obs.nivel_riesgo)
        celda_riesgo.font = FONT_RIESGO
        celda_riesgo.alignment = ALINEACION_CENTRO
        ws.cell(row=fila, column=5, value=obs.archivo_origen)
        ws.cell(row=fila, column=6, value=obs.chunk_ref)
        _aplicar_formato_fila(ws, fila, len(columnas))
        # No sobreescribir el fill de riesgo
        ws.cell(row=fila, column=4).fill = _fill_severidad(obs.nivel_riesgo)

    _ajustar_anchos(ws, [20, 25, 60, 16, 25, 20])
    _activar_autofiltro(ws, len(columnas))
    _congelar_panel(ws)


def _hoja_preguntas(wb, resultado: ResultadoConsolidado) -> None:
    ws = wb.create_sheet("Preguntas_Aclaracion")
    columnas = ["Categoría", "Pregunta", "Justificación", "Archivo Origen", "Referencia Chunk"]
    _escribir_encabezado(ws, columnas)

    for fila, preg in enumerate(resultado.preguntas, start=2):
        ws.cell(row=fila, column=1, value=preg.categoria)
        ws.cell(row=fila, column=2, value=preg.pregunta)
        ws.cell(row=fila, column=3, value=preg.justificacion)
        ws.cell(row=fila, column=4, value=preg.archivo_origen)
        ws.cell(row=fila, column=5, value=preg.chunk_ref)
        _aplicar_formato_fila(ws, fila, len(columnas))

    _ajustar_anchos(ws, [20, 55, 45, 25, 20])
    _activar_autofiltro(ws, len(columnas))
    _congelar_panel(ws)


def _hoja_riesgos(wb, resultado: ResultadoConsolidado) -> None:
    ws = wb.create_sheet("Riesgos")
    columnas = ["Categoría", "Riesgo Detectado", "Severidad", "Fundamento", "Archivo Origen"]
    _escribir_encabezado(ws, columnas)

    for fila, riesgo in enumerate(resultado.riesgos, start=2):
        ws.cell(row=fila, column=1, value=riesgo.categoria)
        ws.cell(row=fila, column=2, value=riesgo.riesgo)
        celda_sev = ws.cell(row=fila, column=3, value=riesgo.severidad)
        celda_sev.fill = _fill_severidad(riesgo.severidad)
        celda_sev.font = FONT_RIESGO
        celda_sev.alignment = ALINEACION_CENTRO
        ws.cell(row=fila, column=4, value=riesgo.fundamento)
        ws.cell(row=fila, column=5, value=riesgo.archivo_origen)
        _aplicar_formato_fila(ws, fila, len(columnas))
        ws.cell(row=fila, column=3).fill = _fill_severidad(riesgo.severidad)

    _ajustar_anchos(ws, [20, 55, 14, 50, 25])
    _activar_autofiltro(ws, len(columnas))
    _congelar_panel(ws)


def _hoja_trazabilidad(
    wb,
    docs: list[DocumentoRaw],
    hashes_cache: set[str],
) -> None:
    ws = wb.create_sheet("Trazabilidad")
    columnas = [
        "Archivo", "Hash (primeros 12)", "Tipo", "Categoría Detectada",
        "Procesado por IA", "Reutilizado desde Caché", "Fecha",
    ]
    _escribir_encabezado(ws, columnas)

    ahora = datetime.now().strftime("%Y-%m-%d %H:%M")

    for fila, doc in enumerate(docs, start=2):
        desde_cache = doc.hash_archivo in hashes_cache
        ws.cell(row=fila, column=1, value=doc.archivo)
        ws.cell(row=fila, column=2, value=doc.hash_archivo[:12])
        ws.cell(row=fila, column=3, value=doc.tipo)
        ws.cell(row=fila, column=4, value=doc.metadatos.get("categoria_detectada", ""))
        ws.cell(row=fila, column=5, value="No" if desde_cache else "Sí")
        ws.cell(row=fila, column=6, value="Sí" if desde_cache else "No")
        ws.cell(row=fila, column=7, value=ahora)
        _aplicar_formato_fila(ws, fila, len(columnas))

    _ajustar_anchos(ws, [35, 16, 10, 22, 16, 22, 18])
    _activar_autofiltro(ws, len(columnas))
    _congelar_panel(ws)


def _hoja_resumen_ejecutivo(wb, resultado: ResultadoConsolidado) -> None:
    """Hoja inicial con síntesis maestra y estadísticas."""
    ws = wb.create_sheet("Resumen_Ejecutivo", 0)

    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 70

    # Título
    ws.merge_cells("A1:B1")
    titulo = ws.cell(row=1, column=1, value="ANÁLISIS DE LICITACIÓN EPC — RESUMEN EJECUTIVO")
    titulo.font = Font(name="Calibri", bold=True, size=14, color="FFFFFF")
    titulo.fill = FILL_HEADER
    titulo.alignment = ALINEACION_CENTRO
    ws.row_dimensions[1].height = 30

    # Estadísticas
    datos = [
        ("Fecha de generación", datetime.now().strftime("%Y-%m-%d %H:%M")),
        ("Total observaciones", len(resultado.observaciones)),
        ("Total preguntas de aclaración", len(resultado.preguntas)),
        ("Total riesgos detectados", len(resultado.riesgos)),
        ("Riesgos ALTO", sum(1 for r in resultado.riesgos if r.severidad == "Alto")),
        ("Riesgos MEDIO", sum(1 for r in resultado.riesgos if r.severidad == "Medio")),
        ("Riesgos BAJO", sum(1 for r in resultado.riesgos if r.severidad == "Bajo")),
        ("Chunks procesados", resultado.num_chunks_procesados),
        ("Reutilizados desde caché", resultado.num_chunks_cache),
    ]

    for fila, (clave, valor) in enumerate(datos, start=2):
        ws.cell(row=fila, column=1, value=clave).font = Font(name="Calibri", bold=True, size=10)
        ws.cell(row=fila, column=2, value=str(valor)).font = FONT_NORMAL
        ws.row_dimensions[fila].height = 18

    # Síntesis maestra
    fila_inicio = len(datos) + 3
    ws.merge_cells(f"A{fila_inicio}:B{fila_inicio}")
    encab = ws.cell(row=fila_inicio, column=1, value="SÍNTESIS MAESTRA")
    encab.font = FONT_HEADER
    encab.fill = FILL_HEADER
    encab.alignment = ALINEACION_CENTRO

    ws.merge_cells(f"A{fila_inicio+1}:B{fila_inicio+30}")
    celda_resumen = ws.cell(row=fila_inicio+1, column=1, value=resultado.resumen_maestro)
    celda_resumen.font = FONT_NORMAL
    celda_resumen.alignment = ALINEACION_IZQUIERDA
    ws.row_dimensions[fila_inicio+1].height = 400


# ─── Generador principal ──────────────────────────────────────────────────────

def generar_excel(
    resultado: ResultadoConsolidado,
    docs: list[DocumentoRaw],
    hashes_cache: Optional[set] = None,
    output_dir: Path = config.OUTPUT_DIR,
    nombre: str = config.EXCEL_OUTPUT_NAME,
) -> Path:
    """
    Genera el archivo Excel completo con todos los resultados del análisis.

    Args:
        resultado:    Resultado consolidado del análisis.
        docs:         Lista de documentos procesados (para trazabilidad).
        hashes_cache: Conjunto de hashes que se reutilizaron desde caché.
        output_dir:   Directorio de salida.
        nombre:       Nombre del archivo Excel.

    Returns:
        Path del archivo generado.
    """
    hashes_cache = hashes_cache or set()
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    wb = openpyxl.Workbook()
    # Eliminar hoja por defecto
    if "Sheet" in wb.sheetnames:
        del wb["Sheet"]

    _hoja_resumen_ejecutivo(wb, resultado)
    _hoja_resumen_contrato(wb, resultado)
    _hoja_preguntas(wb, resultado)
    _hoja_riesgos(wb, resultado)
    _hoja_trazabilidad(wb, docs, hashes_cache)

    ruta_salida = output_dir / nombre
    wb.save(ruta_salida)
    logger.info(f"Excel generado: {ruta_salida}")
    return ruta_salida
