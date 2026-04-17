"""
extractor_texto.py - Extracción de texto plano desde PDF, Word y Excel.

Cada extractor opera de forma independiente y robusta ante errores parciales.
Mantiene referencia de página/hoja cuando el formato lo permite.
"""

from pathlib import Path
from typing import Optional

from logger_config import get_logger
from core.lector_archivos import DocumentoRaw

logger = get_logger("licitacion_analyzer.extractor")


# ─── PDF ──────────────────────────────────────────────────────────────────────

def _extraer_pdf(ruta: Path) -> tuple[str, dict]:
    """
    Extrae texto de PDF usando pdfplumber.
    Retorna texto completo y metadatos básicos (número de páginas).
    """
    try:
        import pdfplumber
    except ImportError:
        raise RuntimeError("pdfplumber no instalado. Ejecuta: pip install pdfplumber")

    partes: list[str] = []
    metadatos: dict = {"paginas": 0}

    try:
        with pdfplumber.open(ruta) as pdf:
            metadatos["paginas"] = len(pdf.pages)
            for i, pagina in enumerate(pdf.pages, start=1):
                try:
                    texto_pagina = pagina.extract_text() or ""
                    if texto_pagina.strip():
                        partes.append(f"[Página {i}]\n{texto_pagina}")
                except Exception as e:
                    logger.warning(f"Error en página {i} de {ruta.name}: {e}")
    except Exception as e:
        logger.error(f"No se pudo abrir PDF {ruta.name}: {e}")
        raise

    return "\n\n".join(partes), metadatos


# ─── Word ─────────────────────────────────────────────────────────────────────

def _extraer_word(ruta: Path) -> tuple[str, dict]:
    """
    Extrae texto de DOCX usando python-docx.
    Preserva párrafos y tablas como texto plano.
    """
    try:
        import docx
    except ImportError:
        raise RuntimeError("python-docx no instalado. Ejecuta: pip install python-docx")

    partes: list[str] = []
    metadatos: dict = {"parrafos": 0, "tablas": 0}

    try:
        doc = docx.Document(ruta)
        for para in doc.paragraphs:
            texto = para.text.strip()
            if texto:
                partes.append(texto)

        metadatos["parrafos"] = len(partes)

        # Incluir texto de tablas
        for tabla in doc.tables:
            filas_texto: list[str] = []
            for fila in tabla.rows:
                celdas = [c.text.strip() for c in fila.cells if c.text.strip()]
                if celdas:
                    filas_texto.append(" | ".join(celdas))
            if filas_texto:
                partes.append("\n".join(filas_texto))

        metadatos["tablas"] = len(doc.tables)

    except Exception as e:
        logger.error(f"No se pudo abrir Word {ruta.name}: {e}")
        raise

    return "\n\n".join(partes), metadatos


# ─── Excel ────────────────────────────────────────────────────────────────────

def _extraer_excel(ruta: Path) -> tuple[str, dict]:
    """
    Extrae contenido de Excel usando openpyxl.
    Convierte celdas a texto plano preservando estructura de hojas.
    """
    try:
        import openpyxl
    except ImportError:
        raise RuntimeError("openpyxl no instalado. Ejecuta: pip install openpyxl")

    partes: list[str] = []
    metadatos: dict = {"hojas": []}

    try:
        wb = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
        for nombre_hoja in wb.sheetnames:
            ws = wb[nombre_hoja]
            filas_texto: list[str] = []
            for fila in ws.iter_rows(values_only=True):
                celdas = [str(c) for c in fila if c is not None and str(c).strip()]
                if celdas:
                    filas_texto.append(" | ".join(celdas))

            if filas_texto:
                bloque = f"[Hoja: {nombre_hoja}]\n" + "\n".join(filas_texto)
                partes.append(bloque)
                metadatos["hojas"].append(nombre_hoja)

        wb.close()

    except Exception as e:
        logger.error(f"No se pudo abrir Excel {ruta.name}: {e}")
        raise

    return "\n\n".join(partes), metadatos


# ─── Texto plano ──────────────────────────────────────────────────────────────

def _extraer_txt(ruta: Path) -> tuple[str, dict]:
    """Extrae texto de archivo .txt con detección de encoding."""
    for encoding in ("utf-8", "latin-1", "cp1252"):
        try:
            texto = ruta.read_text(encoding=encoding)
            return texto, {"encoding": encoding}
        except UnicodeDecodeError:
            continue
    raise RuntimeError(f"No se pudo decodificar {ruta.name}")


# ─── Dispatcher ──────────────────────────────────────────────────────────────

_EXTRACTORES = {
    "pdf":   _extraer_pdf,
    "word":  _extraer_word,
    "excel": _extraer_excel,
    "texto": _extraer_txt,
}


def extraer_texto(doc: DocumentoRaw) -> DocumentoRaw:
    """
    Extrae el texto de un DocumentoRaw y lo almacena en doc.texto.
    Captura errores sin propagar: registra en doc.error y continúa.

    Args:
        doc: DocumentoRaw con ruta y tipo definidos.

    Returns:
        El mismo doc mutado con texto y metadatos completados.
    """
    extractor = _EXTRACTORES.get(doc.tipo)
    if extractor is None:
        doc.error = f"No hay extractor para tipo '{doc.tipo}'"
        logger.error(doc.error)
        return doc

    try:
        texto, metadatos = extractor(doc.ruta)
        doc.texto = texto
        doc.metadatos = metadatos
        logger.info(
            f"Extraído: {doc.archivo} — {len(texto):,} chars, metadatos={metadatos}"
        )
    except Exception as e:
        doc.error = str(e)
        logger.error(f"Error extrayendo {doc.archivo}: {e}")

    return doc


def extraer_todos(docs: list[DocumentoRaw]) -> list[DocumentoRaw]:
    """Extrae texto de una lista de DocumentoRaw, continuando ante errores."""
    resultados: list[DocumentoRaw] = []
    for doc in docs:
        resultados.append(extraer_texto(doc))
    return resultados
