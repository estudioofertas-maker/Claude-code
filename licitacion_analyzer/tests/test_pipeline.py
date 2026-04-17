"""
test_pipeline.py - Tests unitarios del pipeline sin dependencias externas.

Ejecutar con:
    pytest tests/ -v
"""

import json
import tempfile
import shutil
from pathlib import Path

import pytest

# Ajustar path para imports desde raíz
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))


# ─── utils ────────────────────────────────────────────────────────────────────

class TestUtils:
    def test_calcular_hash_archivo(self, tmp_path):
        from core.utils import calcular_hash_archivo
        f = tmp_path / "test.txt"
        f.write_bytes(b"contenido de prueba")
        h = calcular_hash_archivo(f)
        assert len(h) == 64
        assert h == calcular_hash_archivo(f)  # Determinista

    def test_calcular_hash_texto(self):
        from core.utils import calcular_hash_texto
        h1 = calcular_hash_texto("hola mundo")
        h2 = calcular_hash_texto("hola mundo")
        h3 = calcular_hash_texto("diferente")
        assert h1 == h2
        assert h1 != h3

    def test_normalizar_texto(self):
        from core.utils import normalizar_texto
        texto = "  hola   mundo  \n\n\n\n\ntres newlines  "
        resultado = normalizar_texto(texto)
        assert "   " not in resultado
        assert "\n\n\n" not in resultado

    def test_estimar_tokens(self):
        from core.utils import estimar_tokens
        texto = "a" * 400
        assert estimar_tokens(texto) == 100

    def test_truncar_texto(self):
        from core.utils import truncar_texto
        texto = "Párrafo uno.\n\nPárrafo dos.\n\nPárrafo tres."
        resultado = truncar_texto(texto, max_chars=15)
        assert len(resultado) <= 15

    def test_formato_duracion(self):
        from core.utils import formato_duracion
        assert "s" in formato_duracion(5.0)
        assert "m" in formato_duracion(90.0)


# ─── preprocesador ────────────────────────────────────────────────────────────

class TestPreprocesador:
    def _doc(self, texto: str, nombre: str = "test.pdf"):
        from core.lector_archivos import DocumentoRaw
        return DocumentoRaw(
            archivo=nombre,
            ruta=Path(nombre),
            tipo="pdf",
            hash_archivo="abc123",
            texto=texto,
        )

    def test_preprocesar_documento_basico(self):
        from core.preprocesador import preprocesar_documento
        doc = self._doc("Este es un contrato de licitación EPC para una subestación de 220 kV.")
        bloques = preprocesar_documento(doc)
        assert len(bloques) >= 1

    def test_documento_vacio(self):
        from core.preprocesador import preprocesar_documento
        doc = self._doc("")
        bloques = preprocesar_documento(doc)
        assert bloques == []

    def test_clasificacion_tecnica(self):
        from core.preprocesador import _puntuar_categoria
        texto = "El transformador de 220 kV con protecciones diferenciales y relés de distancia."
        cat = _puntuar_categoria(texto)
        assert cat == "tecnico"

    def test_clasificacion_contractual(self):
        from core.preprocesador import _puntuar_categoria
        texto = "El contrato establece garantías, multas y penalidades por incumplimiento de plazo."
        cat = _puntuar_categoria(texto)
        assert cat == "contractual_legal"

    def test_clasificacion_comercial(self):
        from core.preprocesador import _puntuar_categoria
        texto = "El precio del presupuesto en suma alzada incluye IVA y gastos generales."
        cat = _puntuar_categoria(texto)
        assert cat == "economico_comercial"


# ─── clasificador ─────────────────────────────────────────────────────────────

class TestClasificador:
    def _crear_bloques(self, n: int, categoria: str, chars_por_bloque: int = 100):
        from core.preprocesador import BloqueTexto
        return [
            BloqueTexto(
                texto="x" * chars_por_bloque,
                categoria=categoria,
                archivo_origen=f"doc_{i}.pdf",
                indice_bloque=i,
                relevancia_score=0.5,
            )
            for i in range(n)
        ]

    def test_clasificar_y_agrupar_basico(self):
        from core.clasificador import clasificar_y_agrupar
        bloques = self._crear_bloques(5, "tecnico", 200)
        lotes = clasificar_y_agrupar(bloques, max_chars=2000)
        assert len(lotes) >= 1
        assert all(l.num_chars <= 2000 + 200 for l in lotes)  # tolerancia un bloque

    def test_lote_abre_nuevo_al_superar_limite(self):
        from core.clasificador import clasificar_y_agrupar
        bloques = self._crear_bloques(20, "tecnico", 600)
        lotes = clasificar_y_agrupar(bloques, max_chars=1000)
        assert len(lotes) >= 2

    def test_categorias_separadas(self):
        from core.clasificador import clasificar_y_agrupar
        bloques_tec = self._crear_bloques(3, "tecnico")
        bloques_con = self._crear_bloques(3, "contractual_legal")
        lotes = clasificar_y_agrupar(bloques_tec + bloques_con, max_chars=10000)
        categorias = {l.categoria for l in lotes}
        assert "tecnico" in categorias
        assert "contractual_legal" in categorias


# ─── chunker ─────────────────────────────────────────────────────────────────

class TestChunker:
    def test_generar_chunks_basico(self):
        from core.preprocesador import BloqueTexto
        from core.clasificador import LoteAnalisis
        from core.chunker import generar_chunks

        lote = LoteAnalisis(lote_id="tecnico_1", categoria="tecnico")
        for i in range(3):
            b = BloqueTexto(
                texto="Texto de prueba " * 20,
                categoria="tecnico",
                archivo_origen="test.pdf",
                indice_bloque=i,
            )
            lote.agregar_bloque(b)

        chunks = generar_chunks([lote], max_chars=500)
        assert len(chunks) >= 1
        assert all(len(c.texto) <= 600 for c in chunks)  # tolerancia cabecera

    def test_chunk_tiene_hash(self):
        from core.preprocesador import BloqueTexto
        from core.clasificador import LoteAnalisis
        from core.chunker import generar_chunks

        lote = LoteAnalisis(lote_id="comercial_1", categoria="economico_comercial")
        b = BloqueTexto(
            texto="Presupuesto suma alzada con IVA.",
            categoria="economico_comercial",
            archivo_origen="base.pdf",
            indice_bloque=0,
        )
        lote.agregar_bloque(b)
        chunks = generar_chunks([lote])
        assert chunks[0].hash_chunk != ""
        assert len(chunks[0].hash_chunk) == 64


# ─── base_datos ───────────────────────────────────────────────────────────────

class TestBaseDatos:
    @pytest.fixture
    def db_tmp(self, tmp_path):
        from core.base_datos import BaseDatos
        return BaseDatos(db_path=tmp_path / "test.db")

    def test_crear_tablas(self, db_tmp):
        stats = db_tmp.estadisticas()
        assert "lecciones" in stats

    def test_agregar_y_consultar_leccion(self, db_tmp):
        db_tmp.agregar_leccion("Técnico", "Verificar puesta a tierra en zona desértica")
        lecciones = db_tmp.consultar_lecciones()
        assert len(lecciones) == 1
        assert "puesta a tierra" in lecciones[0]["descripcion"]

    def test_registrar_documento(self, db_tmp):
        db_tmp.registrar_documento("planos.pdf", "/data/input/planos.pdf", "hash123abc")
        assert db_tmp.hash_archivo_conocido("hash123abc")
        assert not db_tmp.hash_archivo_conocido("hash_inexistente")

    def test_guardar_y_recuperar_chunk(self, db_tmp):
        respuesta = {"observaciones": [], "preguntas": [], "riesgos": [], "resumen": "Test"}
        db_tmp.guardar_analisis_chunk(
            chunk_id="tecnico_1_chunk000",
            hash_chunk="hash_chunk_test",
            archivo_origen="doc.pdf",
            categoria="tecnico",
            respuesta_ia=respuesta,
        )
        recuperado = db_tmp.recuperar_analisis_por_hash("hash_chunk_test")
        assert recuperado is not None
        assert recuperado["respuesta_ia"]["resumen"] == "Test"

    def test_resumen_maestro(self, db_tmp):
        db_tmp.guardar_resumen_maestro("PROY_001", "Resumen del análisis de la licitación XYZ.")
        recuperado = db_tmp.recuperar_resumen_maestro("PROY_001")
        assert "XYZ" in recuperado
        assert db_tmp.recuperar_resumen_maestro("INEXISTENTE") is None


# ─── cache_manager ────────────────────────────────────────────────────────────

class TestCacheManager:
    @pytest.fixture
    def setup(self, tmp_path):
        from core.base_datos import BaseDatos
        from core.cache_manager import CacheManager
        db = BaseDatos(db_path=tmp_path / "test.db")
        cache = CacheManager(db=db, cache_dir=tmp_path / "cache", activo=True)
        return cache

    def _chunk_fake(self, chunk_id: str = "test_chunk_001"):
        from core.chunker import Chunk
        from core.utils import calcular_hash_texto
        texto = f"Texto de prueba para chunk {chunk_id}"
        return Chunk(
            chunk_id=chunk_id,
            lote_id="tecnico_1",
            categoria="tecnico",
            texto=texto,
            hash_chunk=calcular_hash_texto(texto),
            archivos_ref=["test.pdf"],
        )

    def test_miss_inicial(self, setup):
        cache = setup
        chunk = self._chunk_fake()
        assert cache.obtener_analisis(chunk) is None
        assert cache.misses == 1

    def test_guardar_y_recuperar(self, setup):
        cache = setup
        chunk = self._chunk_fake()
        respuesta = {"observaciones": [], "preguntas": [], "riesgos": [], "resumen": "ok"}
        cache.guardar_analisis(chunk, respuesta)
        recuperado = cache.obtener_analisis(chunk)
        assert recuperado == respuesta
        assert cache.hits == 1

    def test_cache_inactivo(self, tmp_path):
        from core.base_datos import BaseDatos
        from core.cache_manager import CacheManager
        db = BaseDatos(db_path=tmp_path / "test.db")
        cache = CacheManager(db=db, cache_dir=tmp_path / "cache", activo=False)
        chunk = self._chunk_fake()
        respuesta = {"observaciones": [], "preguntas": [], "riesgos": [], "resumen": "ok"}
        cache.guardar_analisis(chunk, respuesta)
        assert cache.obtener_analisis(chunk) is None


# ─── consolidacion ────────────────────────────────────────────────────────────

class TestConsolidacion:
    def test_consolidar_basico(self):
        from core.consolidacion import consolidar_resultados
        respuestas = [
            ("chunk_001", {
                "observaciones": [{"categoria": "Técnico", "tema": "Alcance", "descripcion": "No se define la puesta en servicio.", "nivel_riesgo": "Alto", "archivo_origen": "base.pdf"}],
                "preguntas": [{"categoria": "Técnico", "pregunta": "¿Se incluye commissioning?", "justificacion": "No se menciona.", "archivo_origen": "base.pdf"}],
                "riesgos": [{"categoria": "Técnico", "riesgo": "Sin pruebas FAT definidas", "severidad": "Medio", "fundamento": "No se menciona FAT.", "archivo_origen": "base.pdf"}],
                "resumen": "Análisis del bloque técnico."
            }),
        ]
        resultado = consolidar_resultados(respuestas)
        assert len(resultado.observaciones) == 1
        assert len(resultado.preguntas) == 1
        assert len(resultado.riesgos) == 1

    def test_deduplicacion(self):
        from core.consolidacion import consolidar_resultados
        resp_dup = {
            "observaciones": [{"categoria": "Técnico", "tema": "Alcance", "descripcion": "No se define la puesta en servicio.", "nivel_riesgo": "Alto", "archivo_origen": "base.pdf"}],
            "preguntas": [],
            "riesgos": [],
            "resumen": "Test",
        }
        respuestas = [("chunk_001", resp_dup), ("chunk_002", resp_dup)]
        resultado = consolidar_resultados(respuestas)
        # Debe deduplicar la observación idéntica
        assert len(resultado.observaciones) == 1

    def test_orden_riesgos(self):
        from core.consolidacion import consolidar_resultados
        respuestas = [
            ("chunk_001", {
                "observaciones": [],
                "preguntas": [],
                "riesgos": [
                    {"categoria": "T", "riesgo": "R bajo", "severidad": "Bajo", "fundamento": "F", "archivo_origen": ""},
                    {"categoria": "T", "riesgo": "R alto", "severidad": "Alto", "fundamento": "F", "archivo_origen": ""},
                    {"categoria": "T", "riesgo": "R medio", "severidad": "Medio", "fundamento": "F", "archivo_origen": ""},
                ],
                "resumen": "",
            }),
        ]
        resultado = consolidar_resultados(respuestas)
        severidades = [r.severidad for r in resultado.riesgos]
        assert severidades[0] == "Alto"
