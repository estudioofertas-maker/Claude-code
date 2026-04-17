# Sistema de Análisis de Licitaciones EPC
## Subestaciones Eléctricas y Líneas de Alta Tensión — Chile

Sistema profesional en Python para automatizar el análisis técnico, contractual y comercial de antecedentes de licitaciones EPC. Diseñado para uso real en estudios técnico-comerciales con foco en calidad de análisis, trazabilidad y control de costos de API.

---

## Características principales

- **Análisis como especialista senior EPC**: prompts calibrados para detectar vacíos, contradicciones, ambigüedades y riesgos inferibles en licitaciones de subestaciones y líneas AT en Chile.
- **Multi-formato**: lee PDF, DOCX, XLSX y TXT.
- **Caché persistente por archivo y chunk**: no repaga análisis ya realizados.
- **Multi-proveedor IA**: OpenAI (GPT-4o) y Anthropic (Claude), configurable sin tocar código.
- **Clasificación inteligente sin IA**: preprocesamiento por heurísticas, agrupación en lotes por categoría.
- **Excel profesional**: 5 hojas con formato, filtros, colores por severidad.
- **SQLite de memoria**: lecciones aprendidas, chunks, resúmenes por proyecto.
- **Interfaz Streamlit**: operar sin terminal, ver resultados, gestionar lecciones.
- **CLI completo**: integrable en scripts y automatizaciones.

---

## Estructura del proyecto

```
licitacion_analyzer/
│
├── main.py               ← Script maestro CLI
├── config.py             ← Configuración central
├── logger_config.py      ← Logging con archivo rotante
├── requirements.txt
├── .env.example
│
├── core/
│   ├── lector_archivos.py    ← Ingesta y hash de documentos
│   ├── extractor_texto.py    ← Extracción PDF/Word/Excel
│   ├── preprocesador.py      ← Limpieza y etiquetado sin IA
│   ├── chunker.py            ← División controlada en chunks
│   ├── clasificador.py       ← Agrupación inteligente por categoría
│   ├── analisis_ia.py        ← Motor IA multi-proveedor
│   ├── consolidacion.py      ← Unificación y deduplicación
│   ├── generador_excel.py    ← Excel profesional con openpyxl
│   ├── base_datos.py         ← SQLite (lecciones, chunks, proyectos)
│   ├── cache_manager.py      ← Caché persistente por chunk
│   ├── proyecto_memory.py    ← Memoria del proyecto + RAG ligero
│   └── utils.py              ← Utilidades transversales
│
├── ui/
│   └── app_streamlit.py  ← Interfaz local Streamlit
│
├── data/
│   ├── input/            ← Colocar aquí los archivos de licitación
│   ├── output/           ← Excel y resultados generados
│   ├── cache/            ← JSON de caché por chunk
│   ├── logs/             ← Archivos de log rotantes
│   └── db/               ← lecciones.db (SQLite)
│
└── tests/
    └── test_pipeline.py  ← Tests unitarios
```

---

## Instalación

### 1. Crear entorno virtual

```bash
python -m venv .venv
# Linux/Mac:
source .venv/bin/activate
# Windows:
.venv\Scripts\activate
```

### 2. Instalar dependencias

```bash
pip install -r requirements.txt
```

### 3. Configurar variables de entorno

```bash
cp .env.example .env
# Editar .env con tu editor y agregar las claves API reales
```

El archivo `.env` debe quedar en la carpeta `licitacion_analyzer/`.

---

## Uso — CLI

```bash
# Análisis básico (usa carpetas por defecto de .env)
python main.py

# Especificar carpetas
python main.py --input ./data/input --output ./data/output

# Con ID de proyecto para memoria persistente
python main.py --input ./data/input --project-id LICITACION_SE_220kV_2025

# Con proveedor Anthropic
python main.py --input ./data/input --provider anthropic

# Sin caché (reprocesa todo)
python main.py --input ./data/input --no-cache

# Dry-run (sin llamadas reales a IA, para probar el pipeline)
python main.py --input ./data/input --dry-run

# Todas las opciones
python main.py --help
```

### Opciones CLI

| Opción | Default | Descripción |
|--------|---------|-------------|
| `--input` | `data/input` | Carpeta con documentos de licitación |
| `--output` | `data/output` | Carpeta de salida |
| `--project-id` | fecha actual | ID del proyecto para memoria persistente |
| `--provider` | `openai` | Proveedor IA: `openai` o `anthropic` |
| `--model-heavy` | config.py | Modelo para análisis profundo |
| `--model-light` | config.py | Modelo para clasificación ligera |
| `--no-cache` | False | Ignorar caché y reprocesar todo |
| `--dry-run` | False | Ejecutar sin llamadas a IA (testing) |

---

## Uso — Interfaz Streamlit

```bash
streamlit run ui/app_streamlit.py
```

Abre `http://localhost:8501` en el navegador.

La interfaz permite:
- seleccionar carpeta de entrada y proyecto
- ejecutar el análisis con barra de progreso
- ver resultados filtrados por severidad
- descargar el Excel final
- gestionar lecciones aprendidas
- consultar memoria del proyecto y BD

---

## Ejecutar tests

```bash
pytest tests/ -v
```

Los tests no requieren API key y se ejecutan sin conexión a internet.

---

## Flujo del pipeline

```
Documentos  →  Ingesta  →  Extracción texto  →  Preprocesamiento (sin IA)
                                                        ↓
                                           Clasificación en lotes
                                                        ↓
                                           Chunking controlado
                                                        ↓
                              Caché hit? → Reutilizar análisis previo
                                   ↓ miss
                              Análisis IA (OpenAI / Anthropic)
                                                        ↓
                                           Consolidación + deduplicación
                                                        ↓
                              Excel  +  SQLite  +  Memoria del proyecto
```

---

## Caché y memoria persistente

- **Nivel 1 — Archivo**: si el hash del archivo no cambió, no se reextrae ni reanaliza.
- **Nivel 2 — Chunk**: si el contenido del chunk no cambió, se reutiliza la respuesta IA desde SQLite o JSON.
- **Nivel 3 — Proyecto**: el resumen maestro del expediente se guarda por `project-id` y se carga en la siguiente ejecución.

Si mañana agregas un documento nuevo a la carpeta y corres nuevamente el sistema con el mismo `project-id`, solo analizará los documentos nuevos o modificados.

---

## Salidas generadas

| Archivo | Descripción |
|---------|-------------|
| `data/output/analisis_licitacion.xlsx` | Informe Excel con 5 hojas estructuradas |
| `data/db/lecciones.db` | SQLite con toda la memoria del sistema |
| `data/cache/chunk_*.json` | Respuestas IA en JSON por chunk |
| `data/logs/analyzer_YYYYMMDD.log` | Log completo de la ejecución |

---

## Configuración avanzada

Todos los parámetros son ajustables desde `.env` sin tocar código:

```env
# Tamaño de chunks enviados a IA (en caracteres)
CHUNK_MAX_CHARS=12000

# Tamaño máximo por lote antes de abrir otro
BATCH_MAX_CHARS=40000

# Desactivar caché para reprocesar todo
USE_CACHE=false

# Cambiar modelo sin tocar código
MODEL_HEAVY=gpt-4-turbo
```

---

## Seguridad

- Las claves API se leen exclusivamente desde variables de entorno (`.env`).
- El archivo `.env` nunca debe subirse al repositorio (ya está en `.gitignore`).
- La BD SQLite es local y no se transmite a ningún servicio externo.

---

## Evolución futura

La arquitectura está preparada para:
- Agregar embeddings y búsqueda vectorial (reemplazar `proyecto_memory.py` → ChromaDB / pgvector)
- Incorporar modelos locales (Ollama) como nuevo proveedor en `analisis_ia.py`
- Añadir más formatos (imágenes de planos vía OCR, CAD metadata)
- API REST con FastAPI sobre el mismo pipeline
- Autenticación y multi-usuario en la interfaz Streamlit
