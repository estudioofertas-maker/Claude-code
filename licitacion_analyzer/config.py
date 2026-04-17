"""
config.py - Configuración central del sistema de análisis de licitaciones EPC.

Carga parámetros desde variables de entorno y provee valores por defecto.
Nunca hardcodea secretos; claves API siempre desde .env.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# ─── Raíz del proyecto ───────────────────────────────────────────────────────

BASE_DIR = Path(__file__).parent

# ─── Carpetas de trabajo ─────────────────────────────────────────────────────

INPUT_DIR   = Path(os.getenv("INPUT_DIR",  str(BASE_DIR / "data" / "input")))
OUTPUT_DIR  = Path(os.getenv("OUTPUT_DIR", str(BASE_DIR / "data" / "output")))
CACHE_DIR   = Path(os.getenv("CACHE_DIR",  str(BASE_DIR / "data" / "cache")))
LOGS_DIR    = Path(os.getenv("LOGS_DIR",   str(BASE_DIR / "data" / "logs")))
DB_DIR      = Path(os.getenv("DB_DIR",     str(BASE_DIR / "data" / "db")))

DB_PATH     = DB_DIR / "lecciones.db"

# ─── APIs ─────────────────────────────────────────────────────────────────────

OPENAI_API_KEY       = os.getenv("OPENAI_API_KEY", "")
ANTHROPIC_API_KEY    = os.getenv("ANTHROPIC_API_KEY", "")

# Proveedor activo: "openai" | "anthropic"
AI_PROVIDER          = os.getenv("AI_PROVIDER", "openai")

# Modelos configurables por rol
MODEL_LIGHT          = os.getenv("MODEL_LIGHT",  "gpt-4o-mini")       # clasificación, filtrado
MODEL_HEAVY          = os.getenv("MODEL_HEAVY",  "gpt-4o")            # análisis profundo

# Para Anthropic
ANTHROPIC_MODEL_LIGHT  = os.getenv("ANTHROPIC_MODEL_LIGHT",  "claude-haiku-4-5-20251001")
ANTHROPIC_MODEL_HEAVY  = os.getenv("ANTHROPIC_MODEL_HEAVY",  "claude-sonnet-4-6")

# ─── Chunking y agrupación ────────────────────────────────────────────────────

# Máximo de caracteres por chunk enviado a IA
CHUNK_MAX_CHARS      = int(os.getenv("CHUNK_MAX_CHARS", "12000"))

# Máximo de caracteres por lote por categoría antes de abrir otro lote
BATCH_MAX_CHARS      = int(os.getenv("BATCH_MAX_CHARS", "40000"))

# Máximo de tokens estimados por llamada (para estimación de costo)
MAX_TOKENS_PER_CALL  = int(os.getenv("MAX_TOKENS_PER_CALL", "4096"))

# ─── Comportamiento del sistema ───────────────────────────────────────────────

USE_CACHE            = os.getenv("USE_CACHE", "true").lower() == "true"
LOG_LEVEL            = os.getenv("LOG_LEVEL", "INFO")
STREAMLIT_PORT       = int(os.getenv("STREAMLIT_PORT", "8501"))

# ─── Clasificación por palabras clave ────────────────────────────────────────

# Heurísticas para etiquetar bloques sin IA
KEYWORDS_TECNICO = [
    "subestación", "línea de transmisión", "alta tensión", "kv",
    "conductor", "transformador", "protección", "relé", "scada",
    "fundación", "estructura", "obra civil", "excavación", "puesta a tierra",
    "prueba", "commissioning", "puesta en servicio", "topografía",
    "servidumbre", "vano", "torre", "poste", "aislador", "cable", "ducto",
    "celda", "barra", "interruptor", "seccionador", "fusible", "condensador",
    "reactor", "medición", "energía", "mvar", "mw", "corriente", "voltaje",
    "norma", "ieee", "iec", "nch", "sec", "cnoe", "cne",
]

KEYWORDS_CONTRACTUAL = [
    "contrato", "bases", "licitación", "propuesta", "oferta",
    "garantía", "boleta", "póliza", "seguro", "multa", "penalidad",
    "plazo", "hito", "entrega", "recepc", "liquidación", "acta",
    "responsabilidad", "indemnización", "fuerza mayor", "subcontrato",
    "cesión", "prorroga", "modificación", "adenda", "orden de cambio",
    "arbitraje", "tribunal", "jurisdicción", "confidencialidad",
    "propiedad intelectual", "anticipo", "retención", "pago",
    "factura", "uf", "usd", "clp", "reajuste", "índice",
]

KEYWORDS_COMERCIAL = [
    "precio", "costo", "presupuesto", "suma alzada", "unitario",
    "apu", "análisis de precio", "overhead", "utilidad", "margen",
    "gg", "gastos generales", "impuesto", "iva", "retención",
    "cotización", "moneda", "tipo de cambio", "uf", "reajustabilidad",
    "cronograma de pagos", "valorizacion", "cubicación", "metrado",
    "desglose", "item", "partida", "glosa",
]

# Encabezados irrelevantes típicos a filtrar
IRRELEVANT_PATTERNS = [
    r"^\s*página\s+\d+",
    r"^\s*page\s+\d+",
    r"^[─═\-\*]{5,}$",
    r"^\s*(índice|table of contents|contenido)\s*$",
    r"^\s*\d+\s*$",
    r"^(confidencial|reservado|draft|borrador)\s*$",
]

# ─── Nombre del archivo Excel de salida ───────────────────────────────────────

EXCEL_OUTPUT_NAME    = os.getenv("EXCEL_OUTPUT_NAME", "analisis_licitacion.xlsx")

# ─── Prompt base del sistema ──────────────────────────────────────────────────

SYSTEM_PROMPT_BASE = """Actúa como un ingeniero senior especialista en evaluación de contratos EPC \
de subestaciones eléctricas y líneas de transmisión en Chile.

Considera experiencia en:
- proyectos en zona norte, zona centro, cordillera y costa
- entornos urbanos y rurales
- condiciones de construcción en desierto, montaña y sectores aislados

Analiza el siguiente contenido de licitación y realiza:

1. Identificación de condiciones contractuales clave:
   - tipo de contrato
   - responsabilidades del contratista
   - garantías, seguros, multas
   - plazos relevantes

2. Detección de:
   - ambigüedades técnicas
   - contradicciones entre documentos
   - vacíos de información relevantes
   - riesgos no explícitos pero inferibles

3. Evaluación tipo EPC integral:
   valida si el alcance cubre completamente:
   - obras civiles
   - electromecánico
   - protecciones y control
   - permisos
   - servidumbres
   - suministros críticos
   - pruebas
   - puesta en servicio

   levanta alertas si faltan elementos típicos

4. Generación de:
   A) observaciones profesionales en tono ingenieril, no especulativo
   B) preguntas de aclaración contractuales y técnicas
   C) riesgos clasificados como Alto, Medio o Bajo

REGLAS:
- no inventar información
- no asumir condiciones no mencionadas
- si algo no está, indicarlo explícitamente como ausencia
- mantener redacción profesional
- priorizar análisis fundado en el texto entregado
- cuando detectes contradicción, indicar entre qué tipos de documentos o bloques se observa
- cuando detectes riesgo inferible, explicar brevemente por qué se infiere

Responde EXCLUSIVAMENTE en formato JSON válido con esta estructura:
{
  "observaciones": [
    {"categoria": "...", "tema": "...", "descripcion": "...", "nivel_riesgo": "Alto|Medio|Bajo", "archivo_origen": "..."}
  ],
  "preguntas": [
    {"categoria": "...", "pregunta": "...", "justificacion": "...", "archivo_origen": "..."}
  ],
  "riesgos": [
    {"categoria": "...", "riesgo": "...", "severidad": "Alto|Medio|Bajo", "fundamento": "...", "archivo_origen": "..."}
  ],
  "resumen": "párrafo de síntesis del análisis"
}
"""
