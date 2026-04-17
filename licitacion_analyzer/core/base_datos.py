"""
base_datos.py - Capa de acceso a SQLite para memoria persistente del sistema.

Almacena:
- documentos procesados con hash para detección de cambios
- análisis de chunks (caché persistente de respuestas IA)
- lecciones aprendidas reutilizables entre proyectos
- resumen maestro por proyecto

Thread-safe con context manager de conexión.
"""

import sqlite3
import json
from datetime import datetime
from pathlib import Path
from contextlib import contextmanager
from typing import Optional, Generator

from logger_config import get_logger
import config

logger = get_logger("licitacion_analyzer.bd")


# ─── DDL ──────────────────────────────────────────────────────────────────────

DDL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS lecciones (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    categoria        TEXT    NOT NULL,
    descripcion      TEXT    NOT NULL,
    fuente           TEXT    DEFAULT '',
    fecha            TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS documentos_procesados (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre_archivo   TEXT    NOT NULL,
    ruta             TEXT    NOT NULL,
    hash_archivo     TEXT    NOT NULL,
    fecha_proceso    TEXT    NOT NULL,
    categoria_detectada TEXT DEFAULT '',
    cache_valida     INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS analisis_chunks (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    chunk_id         TEXT    NOT NULL UNIQUE,
    hash_chunk       TEXT    NOT NULL,
    archivo_origen   TEXT    NOT NULL,
    categoria        TEXT    NOT NULL,
    respuesta_ia     TEXT    NOT NULL,
    fecha_proceso    TEXT    NOT NULL,
    proveedor_modelo TEXT    DEFAULT ''
);

CREATE TABLE IF NOT EXISTS memoria_proyecto (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    proyecto_id      TEXT    NOT NULL UNIQUE,
    resumen_maestro  TEXT    NOT NULL,
    fecha_actualizacion TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_hash_archivo ON documentos_procesados(hash_archivo);
CREATE INDEX IF NOT EXISTS idx_hash_chunk   ON analisis_chunks(hash_chunk);
CREATE INDEX IF NOT EXISTS idx_proyecto     ON memoria_proyecto(proyecto_id);
"""


# ─── Conexión ─────────────────────────────────────────────────────────────────

class BaseDatos:
    """
    Gestor de base de datos SQLite con operaciones tipadas para el sistema.

    Usa context manager interno para garantizar cierre correcto de conexiones.
    Crea las tablas si no existen en la inicialización.
    """

    def __init__(self, db_path: Path = config.DB_PATH):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._inicializar()

    @contextmanager
    def _conexion(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(self.db_path, timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _inicializar(self) -> None:
        """Crea tablas e índices si no existen."""
        with self._conexion() as conn:
            conn.executescript(DDL)
        logger.info(f"Base de datos inicializada: {self.db_path}")

    # ── Lecciones ─────────────────────────────────────────────────────────────

    def agregar_leccion(
        self,
        categoria: str,
        descripcion: str,
        fuente: str = "",
    ) -> int:
        """Inserta una lección aprendida. Retorna el ID insertado."""
        with self._conexion() as conn:
            cur = conn.execute(
                "INSERT INTO lecciones (categoria, descripcion, fuente, fecha) VALUES (?,?,?,?)",
                (categoria, descripcion, fuente, _ahora()),
            )
            lid = cur.lastrowid
        logger.debug(f"Lección agregada id={lid}: [{categoria}] {descripcion[:60]}")
        return lid

    def consultar_lecciones(
        self,
        categoria: Optional[str] = None,
        limite: int = 100,
    ) -> list[dict]:
        """Retorna lecciones, opcionalmente filtradas por categoría."""
        with self._conexion() as conn:
            if categoria:
                rows = conn.execute(
                    "SELECT * FROM lecciones WHERE categoria=? ORDER BY fecha DESC LIMIT ?",
                    (categoria, limite),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM lecciones ORDER BY fecha DESC LIMIT ?",
                    (limite,),
                ).fetchall()
        return [dict(r) for r in rows]

    def eliminar_leccion(self, leccion_id: int) -> None:
        with self._conexion() as conn:
            conn.execute("DELETE FROM lecciones WHERE id=?", (leccion_id,))

    # ── Documentos procesados ─────────────────────────────────────────────────

    def registrar_documento(
        self,
        nombre: str,
        ruta: str,
        hash_archivo: str,
        categoria: str = "",
        cache_valida: bool = False,
    ) -> None:
        """Registra un documento procesado. Actualiza si ya existe por hash."""
        with self._conexion() as conn:
            existe = conn.execute(
                "SELECT id FROM documentos_procesados WHERE hash_archivo=? AND nombre_archivo=?",
                (hash_archivo, nombre),
            ).fetchone()
            if existe:
                conn.execute(
                    "UPDATE documentos_procesados SET fecha_proceso=?, cache_valida=? WHERE id=?",
                    (_ahora(), int(cache_valida), existe["id"]),
                )
            else:
                conn.execute(
                    """INSERT INTO documentos_procesados
                       (nombre_archivo, ruta, hash_archivo, fecha_proceso, categoria_detectada, cache_valida)
                       VALUES (?,?,?,?,?,?)""",
                    (nombre, ruta, hash_archivo, _ahora(), categoria, int(cache_valida)),
                )

    def hash_archivo_conocido(self, hash_archivo: str) -> bool:
        """Retorna True si este hash ya fue procesado anteriormente."""
        with self._conexion() as conn:
            row = conn.execute(
                "SELECT id FROM documentos_procesados WHERE hash_archivo=?",
                (hash_archivo,),
            ).fetchone()
        return row is not None

    def listar_documentos(self) -> list[dict]:
        with self._conexion() as conn:
            rows = conn.execute(
                "SELECT * FROM documentos_procesados ORDER BY fecha_proceso DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    # ── Chunks analizados ─────────────────────────────────────────────────────

    def guardar_analisis_chunk(
        self,
        chunk_id: str,
        hash_chunk: str,
        archivo_origen: str,
        categoria: str,
        respuesta_ia: dict | str,
        proveedor_modelo: str = "",
    ) -> None:
        """
        Persiste la respuesta IA de un chunk.
        Si ya existe por chunk_id, actualiza.
        """
        respuesta_str = (
            json.dumps(respuesta_ia, ensure_ascii=False)
            if isinstance(respuesta_ia, dict)
            else str(respuesta_ia)
        )
        with self._conexion() as conn:
            conn.execute(
                """INSERT INTO analisis_chunks
                   (chunk_id, hash_chunk, archivo_origen, categoria, respuesta_ia, fecha_proceso, proveedor_modelo)
                   VALUES (?,?,?,?,?,?,?)
                   ON CONFLICT(chunk_id) DO UPDATE SET
                       respuesta_ia=excluded.respuesta_ia,
                       fecha_proceso=excluded.fecha_proceso,
                       proveedor_modelo=excluded.proveedor_modelo""",
                (
                    chunk_id, hash_chunk, archivo_origen, categoria,
                    respuesta_str, _ahora(), proveedor_modelo,
                ),
            )
        logger.debug(f"Chunk guardado en BD: {chunk_id}")

    def recuperar_analisis_por_hash(self, hash_chunk: str) -> Optional[dict]:
        """
        Busca un análisis previo por hash de chunk.
        Retorna dict con respuesta_ia parseada, o None si no existe.
        """
        with self._conexion() as conn:
            row = conn.execute(
                "SELECT * FROM analisis_chunks WHERE hash_chunk=? ORDER BY fecha_proceso DESC LIMIT 1",
                (hash_chunk,),
            ).fetchone()
        if not row:
            return None
        resultado = dict(row)
        try:
            resultado["respuesta_ia"] = json.loads(resultado["respuesta_ia"])
        except (json.JSONDecodeError, TypeError):
            pass
        return resultado

    def listar_chunks(self, categoria: Optional[str] = None) -> list[dict]:
        with self._conexion() as conn:
            if categoria:
                rows = conn.execute(
                    "SELECT * FROM analisis_chunks WHERE categoria=? ORDER BY fecha_proceso DESC",
                    (categoria,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM analisis_chunks ORDER BY fecha_proceso DESC"
                ).fetchall()
        return [dict(r) for r in rows]

    # ── Memoria de proyecto ────────────────────────────────────────────────────

    def guardar_resumen_maestro(self, proyecto_id: str, resumen: str) -> None:
        """Guarda o actualiza el resumen maestro de un proyecto."""
        with self._conexion() as conn:
            conn.execute(
                """INSERT INTO memoria_proyecto (proyecto_id, resumen_maestro, fecha_actualizacion)
                   VALUES (?,?,?)
                   ON CONFLICT(proyecto_id) DO UPDATE SET
                       resumen_maestro=excluded.resumen_maestro,
                       fecha_actualizacion=excluded.fecha_actualizacion""",
                (proyecto_id, resumen, _ahora()),
            )
        logger.info(f"Resumen maestro guardado para proyecto: {proyecto_id}")

    def recuperar_resumen_maestro(self, proyecto_id: str) -> Optional[str]:
        """Retorna el resumen maestro del proyecto, o None si no existe."""
        with self._conexion() as conn:
            row = conn.execute(
                "SELECT resumen_maestro FROM memoria_proyecto WHERE proyecto_id=?",
                (proyecto_id,),
            ).fetchone()
        return row["resumen_maestro"] if row else None

    def listar_proyectos(self) -> list[dict]:
        with self._conexion() as conn:
            rows = conn.execute(
                "SELECT proyecto_id, fecha_actualizacion FROM memoria_proyecto ORDER BY fecha_actualizacion DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    # ── Estadísticas ──────────────────────────────────────────────────────────

    def estadisticas(self) -> dict:
        """Retorna conteos de registros en cada tabla."""
        with self._conexion() as conn:
            return {
                "lecciones":            conn.execute("SELECT COUNT(*) FROM lecciones").fetchone()[0],
                "documentos":           conn.execute("SELECT COUNT(*) FROM documentos_procesados").fetchone()[0],
                "chunks_analizados":    conn.execute("SELECT COUNT(*) FROM analisis_chunks").fetchone()[0],
                "proyectos":            conn.execute("SELECT COUNT(*) FROM memoria_proyecto").fetchone()[0],
            }


# ─── Helper ───────────────────────────────────────────────────────────────────

def _ahora() -> str:
    return datetime.now().isoformat(sep=" ", timespec="seconds")
