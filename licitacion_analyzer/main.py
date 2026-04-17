"""
main.py - Script maestro del sistema de análisis de licitaciones EPC.

Orquesta el pipeline completo:
  1. Ingesta de documentos
  2. Extracción de texto
  3. Preprocesamiento sin IA
  4. Clasificación y agrupación en lotes
  5. Chunking controlado
  6. Análisis IA (con caché)
  7. Consolidación de resultados
  8. Generación de Excel
  9. Persistencia en BD y memoria del proyecto

Uso:
    python main.py --input ./data/input --output ./data/output
    python main.py --input ./data/input --project-id LICITACION_XYZ --no-cache
"""

import argparse
import sys
import time
from pathlib import Path
from datetime import datetime

# ── Configuración temprana (antes de imports del core) ────────────────────────
import config
from logger_config import setup_logger, get_logger

# Inicializar logger con archivo
setup_logger(
    name="licitacion_analyzer",
    log_dir=config.LOGS_DIR,
    level=config.LOG_LEVEL,
)
logger = get_logger("licitacion_analyzer.main")

# ── Imports del pipeline ──────────────────────────────────────────────────────
from core.lector_archivos import leer_carpeta
from core.extractor_texto import extraer_todos
from core.preprocesador import preprocesar_todos
from core.clasificador import clasificar_y_agrupar, resumen_lotes
from core.chunker import generar_chunks
from core.analisis_ia import AnalizadorIA, get_estadisticas_uso
from core.consolidacion import consolidar_resultados
from core.generador_excel import generar_excel
from core.base_datos import BaseDatos
from core.cache_manager import CacheManager
from core.proyecto_memory import ProyectoMemory
from core.utils import TemporizadorEtapa, formato_duracion


# ─── CLI ──────────────────────────────────────────────────────────────────────

def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Sistema de análisis de licitaciones EPC — Subestaciones y Líneas AT",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos:
  python main.py --input ./data/input
  python main.py --input ./data/input --output ./data/output --project-id LICIT_001
  python main.py --input ./data/input --no-cache --provider anthropic
        """,
    )
    parser.add_argument(
        "--input", "-i",
        type=Path,
        default=config.INPUT_DIR,
        help="Carpeta con los archivos de licitación (PDF, DOCX, XLSX)",
    )
    parser.add_argument(
        "--output", "-o",
        type=Path,
        default=config.OUTPUT_DIR,
        help="Carpeta de salida para el Excel y resultados",
    )
    parser.add_argument(
        "--project-id", "-p",
        default=f"PROYECTO_{datetime.now().strftime('%Y%m%d')}",
        help="Identificador del proyecto (para memoria persistente)",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        default=False,
        help="Ignorar caché y reprocesar todos los documentos",
    )
    parser.add_argument(
        "--provider",
        choices=["openai", "anthropic"],
        default=config.AI_PROVIDER,
        help="Proveedor de IA a usar",
    )
    parser.add_argument(
        "--model-heavy",
        default=None,
        help="Modelo pesado para análisis profundo (anula config.py)",
    )
    parser.add_argument(
        "--model-light",
        default=None,
        help="Modelo ligero para clasificación (anula config.py)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Ejecutar sin llamadas a IA (para testing del pipeline)",
    )
    return parser.parse_args()


# ─── Validación de entorno ────────────────────────────────────────────────────

def _validar_entorno(args: argparse.Namespace) -> bool:
    """Verifica carpetas y credenciales antes de iniciar."""
    ok = True

    if not args.input.exists():
        logger.error(f"Carpeta de entrada no existe: {args.input}")
        ok = False

    if not args.dry_run:
        proveedor = args.provider
        if proveedor == "openai" and not config.OPENAI_API_KEY:
            logger.error("OPENAI_API_KEY no configurada. Agrega al archivo .env")
            ok = False
        if proveedor == "anthropic" and not config.ANTHROPIC_API_KEY:
            logger.error("ANTHROPIC_API_KEY no configurada. Agrega al archivo .env")
            ok = False

    return ok


# ─── Análisis de un chunk con caché ──────────────────────────────────────────

def _analizar_chunk_con_cache(
    chunk,
    analizador: AnalizadorIA,
    cache: CacheManager,
    dry_run: bool = False,
) -> tuple[dict, bool]:
    """
    Analiza un chunk reutilizando caché si existe.

    Returns:
        (respuesta_dict, desde_cache)
    """
    # Intentar caché primero
    respuesta_cacheada = cache.obtener_analisis(chunk)
    if respuesta_cacheada:
        return respuesta_cacheada, True

    # Sin caché: llamar a IA o modo dry-run
    if dry_run:
        logger.info(f"DRY-RUN: simulando análisis de {chunk.chunk_id}")
        respuesta = {
            "observaciones": [
                {
                    "categoria": chunk.categoria,
                    "tema": "DRY-RUN",
                    "descripcion": f"Análisis simulado para chunk {chunk.chunk_id}",
                    "nivel_riesgo": "Bajo",
                    "archivo_origen": ", ".join(chunk.archivos_ref),
                }
            ],
            "preguntas": [],
            "riesgos": [],
            "resumen": f"[DRY-RUN] Chunk {chunk.chunk_id} procesado sin IA.",
        }
    else:
        respuesta = analizador.analizar_chunk(chunk)

    # Guardar en caché
    cache.guardar_analisis(
        chunk,
        respuesta,
        proveedor_modelo=f"{args.provider}/{args.model_heavy or 'default'}"
        if not dry_run else "dry-run",
    )
    return respuesta, False


# ─── Pipeline principal ───────────────────────────────────────────────────────

def ejecutar_pipeline(args: argparse.Namespace) -> int:
    """
    Ejecuta el pipeline completo de análisis.
    Retorna 0 si éxito, 1 si error fatal.
    """
    t_inicio_total = time.perf_counter()

    logger.info("=" * 70)
    logger.info("SISTEMA DE ANÁLISIS DE LICITACIONES EPC")
    logger.info(f"Proyecto:  {args.project_id}")
    logger.info(f"Input:     {args.input}")
    logger.info(f"Output:    {args.output}")
    logger.info(f"Proveedor: {args.provider}")
    logger.info(f"Caché:     {'DESACTIVADA' if args.no_cache else 'ACTIVADA'}")
    logger.info(f"Dry-run:   {args.dry_run}")
    logger.info("=" * 70)

    # ── Inicializar componentes ────────────────────────────────────────────────
    db     = BaseDatos(config.DB_PATH)
    cache  = CacheManager(db=db, activo=not args.no_cache)
    memoria = ProyectoMemory(proyecto_id=args.project_id, db=db)

    # Cargar contexto previo si existe
    contexto_previo = memoria.cargar_contexto_previo()
    if contexto_previo:
        logger.info("Contexto previo del proyecto cargado desde memoria")

    # ── ETAPA 1: Ingesta de documentos ────────────────────────────────────────
    with TemporizadorEtapa("Etapa 1: Ingesta de documentos", logger):
        docs, omitidos = leer_carpeta(args.input)
        if not docs:
            logger.error("No se encontraron documentos soportados en la carpeta de entrada")
            return 1
        logger.info(f"Documentos leídos: {len(docs)} | Omitidos: {len(omitidos)}")

    # Detectar documentos ya procesados (caché de archivo)
    hashes_cache: set[str] = set()
    docs_nuevos = []
    docs_reutilizados = []

    for doc in docs:
        if cache.archivo_ya_procesado(doc.hash_archivo):
            hashes_cache.add(doc.hash_archivo)
            docs_reutilizados.append(doc)
            logger.info(f"Archivo sin cambios (caché): {doc.archivo}")
        else:
            docs_nuevos.append(doc)

    logger.info(
        f"Documentos nuevos/modificados: {len(docs_nuevos)} | "
        f"Sin cambios (caché): {len(docs_reutilizados)}"
    )

    # ── ETAPA 2: Extracción de texto ──────────────────────────────────────────
    with TemporizadorEtapa("Etapa 2: Extracción de texto", logger):
        docs_extraidos = extraer_todos(docs_nuevos)
        # Agregar documentos sin cambios (ya tienen texto en BD si se necesita)
        # Para análisis de caché a nivel chunk, los incluimos igual
        todos_docs_con_texto = docs_extraidos + docs_reutilizados

    # También extraer documentos de caché si aún no tienen texto
    # (necesario para indexar en memoria del proyecto)
    docs_cache_texto = extraer_todos(docs_reutilizados)

    # ── ETAPA 3: Preprocesamiento ─────────────────────────────────────────────
    with TemporizadorEtapa("Etapa 3: Preprocesamiento sin IA", logger):
        bloques_nuevos   = preprocesar_todos(docs_extraidos)
        bloques_reutilizados = preprocesar_todos(docs_cache_texto)
        todos_bloques = bloques_nuevos + bloques_reutilizados
        logger.info(f"Bloques totales preprocesados: {len(todos_bloques)}")

    # Indexar en memoria del proyecto (RAG ligero)
    memoria.indexar_bloques(todos_bloques)

    # ── ETAPA 4: Clasificación y agrupación ───────────────────────────────────
    with TemporizadorEtapa("Etapa 4: Clasificación en lotes", logger):
        lotes = clasificar_y_agrupar(todos_bloques, max_chars=config.BATCH_MAX_CHARS)
        logger.info(f"\n{resumen_lotes(lotes)}")

    # ── ETAPA 5: Chunking ─────────────────────────────────────────────────────
    with TemporizadorEtapa("Etapa 5: Generación de chunks", logger):
        chunks = generar_chunks(lotes, max_chars=config.CHUNK_MAX_CHARS)
        logger.info(f"Chunks generados: {len(chunks)}")

    if not chunks:
        logger.warning("No se generaron chunks. Verifica los documentos de entrada.")
        return 1

    # ── ETAPA 6: Análisis IA ──────────────────────────────────────────────────
    if not args.dry_run:
        analizador = AnalizadorIA(
            proveedor=args.provider,
            modelo_ligero=args.model_light,
            modelo_pesado=args.model_heavy,
        )
    else:
        analizador = None

    respuestas: list[tuple[str, dict]] = []
    num_desde_cache = 0

    with TemporizadorEtapa("Etapa 6: Análisis IA", logger):
        for i, chunk in enumerate(chunks, start=1):
            logger.info(
                f"Procesando chunk {i}/{len(chunks)}: {chunk.chunk_id} "
                f"(~{chunk.tokens_est} tokens)"
            )
            respuesta, desde_cache = _analizar_chunk_con_cache(
                chunk, analizador, cache, dry_run=args.dry_run
            )
            respuestas.append((chunk.chunk_id, respuesta))
            if desde_cache:
                num_desde_cache += 1

    logger.info(
        f"Análisis completado: {len(respuestas)} chunks | "
        f"{num_desde_cache} desde caché | "
        f"{len(respuestas) - num_desde_cache} llamadas a IA"
    )

    # ── ETAPA 7: Consolidación ────────────────────────────────────────────────
    with TemporizadorEtapa("Etapa 7: Consolidación de resultados", logger):
        resultado = consolidar_resultados(respuestas, num_cache=num_desde_cache)

    logger.info(
        f"Resultado consolidado: "
        f"{len(resultado.observaciones)} observaciones | "
        f"{len(resultado.preguntas)} preguntas | "
        f"{len(resultado.riesgos)} riesgos"
    )

    # ── Registrar documentos en BD ────────────────────────────────────────────
    for doc in docs:
        db.registrar_documento(
            nombre=doc.archivo,
            ruta=str(doc.ruta),
            hash_archivo=doc.hash_archivo,
            cache_valida=doc.hash_archivo in hashes_cache,
        )

    # ── ETAPA 8: Generación de Excel ──────────────────────────────────────────
    with TemporizadorEtapa("Etapa 8: Generación de Excel", logger):
        ruta_excel = generar_excel(
            resultado=resultado,
            docs=docs,
            hashes_cache=hashes_cache,
            output_dir=args.output,
            nombre=config.EXCEL_OUTPUT_NAME,
        )
    logger.info(f"Excel generado: {ruta_excel}")

    # ── ETAPA 9: Memoria del proyecto ─────────────────────────────────────────
    with TemporizadorEtapa("Etapa 9: Guardando memoria del proyecto", logger):
        memoria.guardar_resultado(resultado)

    # ── Estadísticas finales ──────────────────────────────────────────────────
    duracion_total = time.perf_counter() - t_inicio_total
    stats_ia = get_estadisticas_uso()

    logger.info("=" * 70)
    logger.info("ANÁLISIS FINALIZADO")
    logger.info(f"Duración total:         {formato_duracion(duracion_total)}")
    logger.info(f"Documentos procesados:  {len(docs)}")
    logger.info(f"Chunks analizados:      {len(chunks)}")
    logger.info(f"Reutilizados caché:     {num_desde_cache}")
    logger.info(f"Llamadas a IA:          {stats_ia['llamadas']}")
    logger.info(f"Tokens entrada:         {stats_ia['tokens_entrada']:,}")
    logger.info(f"Tokens salida:          {stats_ia['tokens_salida']:,}")
    logger.info(f"Costo estimado:         ${stats_ia['costo_estimado_usd']:.4f} USD")
    logger.info(f"Cache: {cache.resumen()}")
    logger.info(f"Excel:  {ruta_excel}")
    logger.info("=" * 70)

    return 0


# ─── Entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    args = _parse_args()

    if not _validar_entorno(args):
        sys.exit(1)

    # Crear carpetas de salida si no existen
    for directorio in [args.output, config.CACHE_DIR, config.LOGS_DIR, config.DB_DIR]:
        Path(directorio).mkdir(parents=True, exist_ok=True)

    exit_code = ejecutar_pipeline(args)
    sys.exit(exit_code)
