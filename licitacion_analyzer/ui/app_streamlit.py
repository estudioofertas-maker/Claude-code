"""
app_streamlit.py - Interfaz local simple para el sistema de análisis de licitaciones EPC.

Permite operar todo el flujo desde el navegador local sin necesidad de terminal.
Diseño sobrio y funcional orientado a uso profesional.

Ejecutar con:
    streamlit run ui/app_streamlit.py
"""

import sys
import json
import time
import threading
import subprocess
from pathlib import Path
from datetime import datetime
from io import StringIO

import streamlit as st

# ── Ajustar sys.path para importar desde raíz del proyecto ───────────────────
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import config
from logger_config import setup_logger, get_logger
from core.base_datos import BaseDatos
from core.proyecto_memory import ProyectoMemory
from core.analisis_ia import get_estadisticas_uso

setup_logger("licitacion_analyzer", log_dir=config.LOGS_DIR, level=config.LOG_LEVEL)
logger = get_logger("licitacion_analyzer.ui")

# ─── Configuración de página ──────────────────────────────────────────────────

st.set_page_config(
    page_title="Análisis Licitaciones EPC",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─── CSS mínimo ───────────────────────────────────────────────────────────────

st.markdown("""
<style>
    .metric-box {
        background: #f0f4f8;
        border-radius: 8px;
        padding: 12px 16px;
        margin: 4px 0;
        border-left: 4px solid #1F497D;
    }
    .risk-alto   { border-left-color: #FF4444; background: #fff5f5; }
    .risk-medio  { border-left-color: #FFA500; background: #fff8f0; }
    .risk-bajo   { border-left-color: #92D050; background: #f5fff0; }
    .section-header {
        font-size: 1.1rem;
        font-weight: 600;
        color: #1F497D;
        border-bottom: 2px solid #1F497D;
        padding-bottom: 4px;
        margin: 12px 0 8px 0;
    }
</style>
""", unsafe_allow_html=True)


# ─── Estado de sesión ─────────────────────────────────────────────────────────

def _init_estado():
    defaults = {
        "ejecutando": False,
        "log_buffer": [],
        "resultado": None,
        "ruta_excel": None,
        "proyecto_id": f"PROYECTO_{datetime.now().strftime('%Y%m%d')}",
        "proceso_iniciado": False,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


_init_estado()


# ─── Sidebar ──────────────────────────────────────────────────────────────────

with st.sidebar:
    st.title("⚡ Análisis EPC")
    st.caption("Subestaciones y Líneas de Alta Tensión — Chile")
    st.divider()

    st.markdown("### Configuración del análisis")

    carpeta_input = st.text_input(
        "Carpeta de entrada",
        value=str(config.INPUT_DIR),
        help="Ruta absoluta o relativa con los archivos PDF, DOCX, XLSX",
    )

    carpeta_output = st.text_input(
        "Carpeta de salida",
        value=str(config.OUTPUT_DIR),
    )

    proyecto_id = st.text_input(
        "ID del proyecto",
        value=st.session_state["proyecto_id"],
        help="Identificador para memoria persistente entre ejecuciones",
    )
    st.session_state["proyecto_id"] = proyecto_id

    proveedor = st.selectbox(
        "Proveedor IA",
        options=["openai", "anthropic"],
        index=0 if config.AI_PROVIDER == "openai" else 1,
    )

    usar_cache = st.toggle("Usar caché", value=True, help="Reutiliza análisis previos")
    dry_run = st.toggle("Dry-run (sin IA)", value=False, help="Ejecuta el pipeline sin llamar a la IA")

    st.divider()

    if st.button("▶ Ejecutar análisis", type="primary", use_container_width=True):
        st.session_state["ejecutando"] = True
        st.session_state["log_buffer"] = []
        st.session_state["resultado"] = None
        st.session_state["ruta_excel"] = None
        st.session_state["proceso_iniciado"] = True

    if st.button("🗑 Limpiar caché JSON", use_container_width=True):
        from core.base_datos import BaseDatos
        from core.cache_manager import CacheManager
        db = BaseDatos()
        cm = CacheManager(db=db)
        n = cm.limpiar_cache_json()
        st.success(f"Caché limpiado: {n} archivos eliminados")

    st.divider()
    st.caption(f"Versión 1.0 | {datetime.now().strftime('%Y-%m-%d')}")


# ─── Tabs principales ─────────────────────────────────────────────────────────

tab_analisis, tab_resultados, tab_memoria, tab_lecciones, tab_bd = st.tabs([
    "🔍 Análisis",
    "📊 Resultados",
    "🧠 Memoria del Proyecto",
    "📚 Lecciones",
    "🗄 Base de Datos",
])


# ══════════════════════════════════════════════════════════════════════════════
# TAB 1 — ANÁLISIS
# ══════════════════════════════════════════════════════════════════════════════

with tab_analisis:
    st.header("Ejecución del análisis")

    col_info, col_estado = st.columns([3, 1])

    with col_info:
        ruta_entrada = Path(carpeta_input)
        if ruta_entrada.exists():
            archivos = list(ruta_entrada.rglob("*"))
            archivos_soportados = [
                f for f in archivos
                if f.is_file() and f.suffix.lower() in {".pdf", ".docx", ".xlsx", ".xls", ".doc", ".txt"}
            ]
            st.success(f"Carpeta válida — {len(archivos_soportados)} archivo(s) soportado(s) encontrado(s)")
            if archivos_soportados:
                with st.expander("Ver archivos detectados"):
                    for f in archivos_soportados:
                        st.text(f"  • {f.name} ({f.suffix.upper()})")
        else:
            st.warning(f"La carpeta de entrada no existe: {carpeta_input}")
            st.info("Crea la carpeta y coloca tus documentos de licitación dentro.")

    with col_estado:
        if st.session_state["ejecutando"]:
            st.info("🔄 Ejecutando…")
        elif st.session_state["resultado"] is not None:
            st.success("✅ Completado")
        else:
            st.info("⏸ En espera")

    # ── Ejecución del proceso ──────────────────────────────────────────────────

    if st.session_state["proceso_iniciado"] and st.session_state["ejecutando"]:
        st.session_state["proceso_iniciado"] = False

        log_placeholder = st.empty()
        progress_bar = st.progress(0, text="Iniciando…")

        # Capturar log en buffer de sesión
        log_lines: list[str] = []

        def actualizar_log(mensaje: str):
            log_lines.append(f"[{datetime.now().strftime('%H:%M:%S')}] {mensaje}")
            log_placeholder.text_area(
                "Log de ejecución",
                value="\n".join(log_lines[-40:]),
                height=300,
                key=f"log_{len(log_lines)}",
            )

        try:
            actualizar_log("Iniciando pipeline…")

            # ── Importar pipeline ──────────────────────────────────────────────
            from core.lector_archivos import leer_carpeta
            from core.extractor_texto import extraer_todos
            from core.preprocesador import preprocesar_todos
            from core.clasificador import clasificar_y_agrupar
            from core.chunker import generar_chunks
            from core.analisis_ia import AnalizadorIA
            from core.consolidacion import consolidar_resultados
            from core.generador_excel import generar_excel
            from core.cache_manager import CacheManager
            from core.base_datos import BaseDatos

            db      = BaseDatos(config.DB_PATH)
            cache   = CacheManager(db=db, activo=usar_cache)
            memoria = ProyectoMemory(proyecto_id=proyecto_id, db=db)

            # Etapa 1 — Ingesta
            progress_bar.progress(10, "Leyendo documentos…")
            actualizar_log("Etapa 1: Ingesta de documentos")
            docs, omitidos = leer_carpeta(Path(carpeta_input))
            actualizar_log(f"  → {len(docs)} docs soportados, {len(omitidos)} omitidos")

            if not docs:
                st.error("No se encontraron documentos soportados.")
                st.session_state["ejecutando"] = False
                st.stop()

            # Detectar caché de archivo
            hashes_cache = set()
            docs_nuevos, docs_reutilizados = [], []
            for doc in docs:
                if cache.archivo_ya_procesado(doc.hash_archivo):
                    hashes_cache.add(doc.hash_archivo)
                    docs_reutilizados.append(doc)
                    actualizar_log(f"  → Caché: {doc.archivo}")
                else:
                    docs_nuevos.append(doc)

            # Etapa 2 — Extracción
            progress_bar.progress(20, "Extrayendo texto…")
            actualizar_log("Etapa 2: Extracción de texto")
            docs_extraidos = extraer_todos(docs_nuevos)
            docs_cache_texto = extraer_todos(docs_reutilizados)
            actualizar_log(f"  → Texto extraído de {len(docs_extraidos)} docs nuevos")

            # Etapa 3 — Preprocesamiento
            progress_bar.progress(35, "Preprocesando…")
            actualizar_log("Etapa 3: Preprocesamiento")
            bloques = preprocesar_todos(docs_extraidos) + preprocesar_todos(docs_cache_texto)
            actualizar_log(f"  → {len(bloques)} bloques generados")
            memoria.indexar_bloques(bloques)

            # Etapa 4 — Clasificación
            progress_bar.progress(45, "Clasificando…")
            actualizar_log("Etapa 4: Clasificación en lotes")
            lotes = clasificar_y_agrupar(bloques)
            actualizar_log(f"  → {len(lotes)} lotes creados")

            # Etapa 5 — Chunking
            progress_bar.progress(55, "Generando chunks…")
            actualizar_log("Etapa 5: Generación de chunks")
            chunks = generar_chunks(lotes)
            actualizar_log(f"  → {len(chunks)} chunks")

            # Etapa 6 — IA
            progress_bar.progress(60, "Analizando con IA…")
            actualizar_log("Etapa 6: Análisis IA")

            if not dry_run:
                analizador = AnalizadorIA(proveedor=proveedor)
            else:
                analizador = None

            respuestas = []
            num_cache_chunks = 0
            total_chunks = len(chunks)

            for i, chunk in enumerate(chunks):
                prog = 60 + int(30 * i / total_chunks)
                progress_bar.progress(prog, f"Chunk {i+1}/{total_chunks}: {chunk.chunk_id}")
                actualizar_log(f"  → Chunk {i+1}/{total_chunks}: {chunk.chunk_id}")

                cacheado = cache.obtener_analisis(chunk)
                if cacheado:
                    respuestas.append((chunk.chunk_id, cacheado))
                    num_cache_chunks += 1
                    actualizar_log(f"    [CACHÉ]")
                elif dry_run:
                    resp = {
                        "observaciones": [{"categoria": chunk.categoria, "tema": "DRY-RUN",
                                           "descripcion": f"Simulado: {chunk.chunk_id}",
                                           "nivel_riesgo": "Bajo", "archivo_origen": ""}],
                        "preguntas": [], "riesgos": [],
                        "resumen": f"[DRY-RUN] {chunk.chunk_id}",
                    }
                    cache.guardar_analisis(chunk, resp, "dry-run")
                    respuestas.append((chunk.chunk_id, resp))
                else:
                    resp = analizador.analizar_chunk(chunk)
                    cache.guardar_analisis(chunk, resp)
                    respuestas.append((chunk.chunk_id, resp))

            # Etapa 7 — Consolidación
            progress_bar.progress(92, "Consolidando…")
            actualizar_log("Etapa 7: Consolidación")
            resultado = consolidar_resultados(respuestas, num_cache=num_cache_chunks)
            actualizar_log(
                f"  → {len(resultado.observaciones)} obs | "
                f"{len(resultado.preguntas)} preg | "
                f"{len(resultado.riesgos)} riesgos"
            )

            # Registrar docs en BD
            for doc in docs:
                db.registrar_documento(doc.archivo, str(doc.ruta), doc.hash_archivo,
                                       cache_valida=doc.hash_archivo in hashes_cache)

            # Etapa 8 — Excel
            progress_bar.progress(96, "Generando Excel…")
            actualizar_log("Etapa 8: Generando Excel")
            ruta_excel = generar_excel(
                resultado=resultado,
                docs=docs,
                hashes_cache=hashes_cache,
                output_dir=Path(carpeta_output),
            )
            actualizar_log(f"  → Excel: {ruta_excel}")

            # Etapa 9 — Memoria
            progress_bar.progress(98, "Guardando memoria…")
            memoria.guardar_resultado(resultado)

            progress_bar.progress(100, "✅ Completado")
            actualizar_log("═══ ANÁLISIS COMPLETADO ═══")

            st.session_state["resultado"] = resultado
            st.session_state["ruta_excel"] = ruta_excel
            st.session_state["ejecutando"] = False
            st.success("Análisis completado exitosamente.")
            st.balloons()

        except Exception as e:
            st.session_state["ejecutando"] = False
            logger.exception(f"Error en pipeline UI: {e}")
            st.error(f"Error durante la ejecución: {e}")
            actualizar_log(f"ERROR: {e}")


# ══════════════════════════════════════════════════════════════════════════════
# TAB 2 — RESULTADOS
# ══════════════════════════════════════════════════════════════════════════════

with tab_resultados:
    st.header("Resultados del análisis")

    resultado = st.session_state.get("resultado")
    ruta_excel = st.session_state.get("ruta_excel")

    if resultado is None:
        st.info("Ejecuta el análisis para ver resultados aquí.")
    else:
        # KPIs
        col1, col2, col3, col4 = st.columns(4)
        altos  = sum(1 for r in resultado.riesgos if r.severidad == "Alto")
        medios = sum(1 for r in resultado.riesgos if r.severidad == "Medio")
        bajos  = sum(1 for r in resultado.riesgos if r.severidad == "Bajo")

        col1.metric("Observaciones", len(resultado.observaciones))
        col2.metric("Preguntas", len(resultado.preguntas))
        col3.metric("Riesgos", len(resultado.riesgos))
        col4.metric("Riesgos ALTO", altos, delta=f"+{altos}" if altos else None,
                    delta_color="inverse" if altos else "off")

        # Descargar Excel
        if ruta_excel and Path(ruta_excel).exists():
            with open(ruta_excel, "rb") as f:
                st.download_button(
                    label="⬇ Descargar Excel",
                    data=f.read(),
                    file_name=Path(ruta_excel).name,
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    type="primary",
                )

        st.divider()

        # Riesgos
        st.markdown('<div class="section-header">⚠ Riesgos detectados</div>', unsafe_allow_html=True)
        severidad_filtro = st.selectbox("Filtrar por severidad", ["Todos", "Alto", "Medio", "Bajo"])

        riesgos_filtrados = [
            r for r in resultado.riesgos
            if severidad_filtro == "Todos" or r.severidad == severidad_filtro
        ]

        for riesgo in riesgos_filtrados:
            css_class = f"risk-{riesgo.severidad.lower()}"
            with st.expander(f"[{riesgo.severidad}] {riesgo.categoria} — {riesgo.riesgo[:70]}"):
                st.markdown(f"**Categoría:** {riesgo.categoria}")
                st.markdown(f"**Severidad:** `{riesgo.severidad}`")
                st.markdown(f"**Fundamento:** {riesgo.fundamento}")
                st.markdown(f"**Archivo:** {riesgo.archivo_origen}")

        st.divider()

        # Observaciones
        st.markdown('<div class="section-header">📋 Observaciones</div>', unsafe_allow_html=True)
        for obs in resultado.observaciones:
            with st.expander(f"[{obs.nivel_riesgo}] {obs.categoria} — {obs.tema}"):
                st.write(obs.descripcion)
                st.caption(f"Archivo: {obs.archivo_origen} | Chunk: {obs.chunk_ref}")

        st.divider()

        # Preguntas
        st.markdown('<div class="section-header">❓ Preguntas de aclaración</div>', unsafe_allow_html=True)
        for i, preg in enumerate(resultado.preguntas, 1):
            with st.expander(f"P{i:02d}. [{preg.categoria}] {preg.pregunta[:70]}"):
                st.write(f"**Pregunta:** {preg.pregunta}")
                st.write(f"**Justificación:** {preg.justificacion}")
                st.caption(f"Archivo: {preg.archivo_origen}")

        st.divider()

        # Síntesis maestra
        st.markdown('<div class="section-header">🗺 Síntesis maestra</div>', unsafe_allow_html=True)
        st.text_area("", value=resultado.resumen_maestro, height=250, disabled=True)


# ══════════════════════════════════════════════════════════════════════════════
# TAB 3 — MEMORIA DEL PROYECTO
# ══════════════════════════════════════════════════════════════════════════════

with tab_memoria:
    st.header("Memoria del proyecto")

    try:
        db_mem = BaseDatos(config.DB_PATH)
        proyectos = db_mem.listar_proyectos()

        if not proyectos:
            st.info("No hay proyectos en memoria todavía.")
        else:
            proyecto_sel = st.selectbox(
                "Seleccionar proyecto",
                options=[p["proyecto_id"] for p in proyectos],
            )

            if proyecto_sel:
                resumen = db_mem.recuperar_resumen_maestro(proyecto_sel)
                if resumen:
                    st.markdown(f"**Proyecto:** `{proyecto_sel}`")
                    st.text_area("Resumen maestro guardado", value=resumen, height=300, disabled=True)
                else:
                    st.warning("Sin resumen guardado para este proyecto.")

            st.subheader("Estadísticas de BD")
            stats = db_mem.estadisticas()
            cols = st.columns(4)
            cols[0].metric("Lecciones", stats["lecciones"])
            cols[1].metric("Documentos", stats["documentos"])
            cols[2].metric("Chunks analizados", stats["chunks_analizados"])
            cols[3].metric("Proyectos", stats["proyectos"])

    except Exception as e:
        st.error(f"Error accediendo a memoria: {e}")


# ══════════════════════════════════════════════════════════════════════════════
# TAB 4 — LECCIONES APRENDIDAS
# ══════════════════════════════════════════════════════════════════════════════

with tab_lecciones:
    st.header("Lecciones aprendidas")

    db_les = BaseDatos(config.DB_PATH)

    # Agregar nueva lección
    st.subheader("Agregar lección")
    with st.form("form_leccion"):
        col_cat, col_desc = st.columns([1, 3])
        with col_cat:
            cat_nueva = st.selectbox(
                "Categoría",
                ["Técnico", "Contractual/Legal", "Económico/Comercial", "General"],
            )
        with col_desc:
            desc_nueva = st.text_area("Descripción de la lección", height=80)

        fuente_nueva = st.text_input("Fuente (opcional, ej: Proyecto XYZ 2024)")
        submitted = st.form_submit_button("Agregar lección")

        if submitted:
            if desc_nueva.strip():
                db_les.agregar_leccion(cat_nueva, desc_nueva.strip(), fuente_nueva.strip())
                st.success("Lección agregada exitosamente.")
                st.rerun()
            else:
                st.warning("Ingresa una descripción para la lección.")

    st.divider()

    # Ver lecciones existentes
    st.subheader("Lecciones registradas")
    cat_filtro = st.selectbox(
        "Filtrar por categoría",
        ["Todas", "Técnico", "Contractual/Legal", "Económico/Comercial", "General"],
    )
    lecciones = db_les.consultar_lecciones(
        categoria=None if cat_filtro == "Todas" else cat_filtro,
        limite=200,
    )

    if not lecciones:
        st.info("No hay lecciones registradas aún.")
    else:
        for lec in lecciones:
            with st.expander(f"[{lec['categoria']}] {lec['descripcion'][:80]}"):
                st.write(f"**Descripción:** {lec['descripcion']}")
                st.caption(f"Fuente: {lec.get('fuente', '-')} | Fecha: {lec['fecha']}")
                if st.button("🗑 Eliminar", key=f"del_{lec['id']}"):
                    db_les.eliminar_leccion(lec["id"])
                    st.rerun()


# ══════════════════════════════════════════════════════════════════════════════
# TAB 5 — BASE DE DATOS
# ══════════════════════════════════════════════════════════════════════════════

with tab_bd:
    st.header("Base de datos — Documentos procesados")

    db_bd = BaseDatos(config.DB_PATH)

    docs_bd = db_bd.listar_documentos()

    if not docs_bd:
        st.info("No hay documentos registrados en la BD.")
    else:
        import pandas as pd
        df = pd.DataFrame(docs_bd)
        df["cache_valida"] = df["cache_valida"].map({1: "Sí", 0: "No"})
        df = df.rename(columns={
            "nombre_archivo": "Archivo",
            "hash_archivo": "Hash",
            "fecha_proceso": "Fecha",
            "categoria_detectada": "Categoría",
            "cache_valida": "Caché válida",
        })
        st.dataframe(
            df[["Archivo", "Hash", "Categoría", "Caché válida", "Fecha"]],
            use_container_width=True,
        )

    st.subheader("Chunks analizados")
    chunks_bd = db_bd.listar_chunks()
    if chunks_bd:
        df_ch = pd.DataFrame(chunks_bd)
        df_ch = df_ch[["chunk_id", "categoria", "fecha_proceso", "proveedor_modelo"]]
        df_ch.columns = ["Chunk ID", "Categoría", "Fecha", "Modelo"]
        st.dataframe(df_ch, use_container_width=True)
    else:
        st.info("No hay chunks registrados.")
