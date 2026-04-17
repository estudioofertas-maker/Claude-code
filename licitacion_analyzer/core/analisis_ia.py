"""
analisis_ia.py - Capa de análisis IA con soporte multi-proveedor.

Soporta OpenAI y Anthropic como proveedores configurables.
Diseñado para:
- usar modelos ligeros (filtrado, clasificación auxiliar)
- usar modelos potentes (razonamiento, detección de riesgos, contradicciones)
- reintentos automáticos ante errores transitorios
- estimación de costo por llamada
- retornar siempre JSON estructurado o dict vacío en caso de fallo
"""

import json
import time
import re
from typing import Optional

from logger_config import get_logger
from core.chunker import Chunk
from core.utils import estimar_tokens, estimar_costo_openai, estimar_costo_anthropic
import config

logger = get_logger("licitacion_analyzer.analisis_ia")

# Acumuladores de sesión
_tokens_entrada_total = 0
_tokens_salida_total = 0
_costo_total_estimado = 0.0
_llamadas_realizadas = 0


def get_estadisticas_uso() -> dict:
    """Retorna acumulado de uso de IA en esta sesión."""
    return {
        "llamadas": _llamadas_realizadas,
        "tokens_entrada": _tokens_entrada_total,
        "tokens_salida": _tokens_salida_total,
        "costo_estimado_usd": round(_costo_total_estimado, 4),
    }


# ─── Adaptadores de proveedor ─────────────────────────────────────────────────

class _AdaptadorOpenAI:
    """Encapsula la API de OpenAI."""

    def __init__(self, modelo: str):
        self.modelo = modelo
        try:
            from openai import OpenAI
            self._client = OpenAI(api_key=config.OPENAI_API_KEY)
        except ImportError:
            raise RuntimeError("openai no instalado. Ejecuta: pip install openai")

    def llamar(self, system_prompt: str, user_content: str) -> tuple[str, int, int]:
        """
        Realiza llamada a la API.
        Retorna (texto_respuesta, tokens_entrada, tokens_salida).
        """
        response = self._client.chat.completions.create(
            model=self.modelo,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user",   "content": user_content},
            ],
            temperature=0.1,
            response_format={"type": "json_object"},
            max_tokens=config.MAX_TOKENS_PER_CALL,
        )
        texto = response.choices[0].message.content or ""
        tok_in  = response.usage.prompt_tokens if response.usage else estimar_tokens(user_content)
        tok_out = response.usage.completion_tokens if response.usage else estimar_tokens(texto)
        return texto, tok_in, tok_out

    def nombre(self) -> str:
        return f"openai/{self.modelo}"


class _AdaptadorAnthropic:
    """Encapsula la API de Anthropic."""

    def __init__(self, modelo: str):
        self.modelo = modelo
        try:
            import anthropic
            self._client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
        except ImportError:
            raise RuntimeError("anthropic no instalado. Ejecuta: pip install anthropic")

    def llamar(self, system_prompt: str, user_content: str) -> tuple[str, int, int]:
        message = self._client.messages.create(
            model=self.modelo,
            max_tokens=config.MAX_TOKENS_PER_CALL,
            system=system_prompt,
            messages=[{"role": "user", "content": user_content}],
            temperature=0.1,
        )
        texto = message.content[0].text if message.content else ""
        tok_in  = message.usage.input_tokens if message.usage else estimar_tokens(user_content)
        tok_out = message.usage.output_tokens if message.usage else estimar_tokens(texto)
        return texto, tok_in, tok_out

    def nombre(self) -> str:
        return f"anthropic/{self.modelo}"


def _crear_adaptador(proveedor: str, modelo: str):
    if proveedor == "openai":
        return _AdaptadorOpenAI(modelo)
    if proveedor == "anthropic":
        return _AdaptadorAnthropic(modelo)
    raise ValueError(f"Proveedor no soportado: '{proveedor}'. Use 'openai' o 'anthropic'.")


# ─── Parseo de respuesta ──────────────────────────────────────────────────────

def _parsear_respuesta(texto: str, chunk_id: str) -> dict:
    """
    Intenta parsear la respuesta como JSON.
    Si falla, extrae JSON con regex y retorna dict vacío como fallback.
    """
    texto = texto.strip()

    # Intento directo
    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        pass

    # Extraer bloque JSON con regex
    match = re.search(r"\{[\s\S]+\}", texto)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass

    logger.warning(f"No se pudo parsear JSON de respuesta para {chunk_id}. Texto: {texto[:200]}")
    return {
        "observaciones": [],
        "preguntas": [],
        "riesgos": [],
        "resumen": f"[Error de parseo en chunk {chunk_id}]",
    }


# ─── Motor de análisis ────────────────────────────────────────────────────────

class AnalizadorIA:
    """
    Motor de análisis que orquesta las llamadas a IA por chunk.

    Soporta:
    - modelo_ligero: para clasificación auxiliar o análisis de baja complejidad
    - modelo_pesado: para análisis profundo EPC
    - reintentos con backoff exponencial
    - estimación de costo por llamada y acumulado de sesión
    """

    def __init__(
        self,
        proveedor: str = config.AI_PROVIDER,
        modelo_ligero: Optional[str] = None,
        modelo_pesado: Optional[str] = None,
    ):
        self.proveedor = proveedor

        if proveedor == "openai":
            self.modelo_ligero = modelo_ligero or config.MODEL_LIGHT
            self.modelo_pesado = modelo_pesado or config.MODEL_HEAVY
        else:
            self.modelo_ligero = modelo_ligero or config.ANTHROPIC_MODEL_LIGHT
            self.modelo_pesado = modelo_pesado or config.ANTHROPIC_MODEL_HEAVY

        self._adaptador_pesado  = _crear_adaptador(proveedor, self.modelo_pesado)
        self._adaptador_ligero  = _crear_adaptador(proveedor, self.modelo_ligero)

        logger.info(
            f"AnalizadorIA: proveedor={proveedor}, "
            f"modelo_pesado={self.modelo_pesado}, "
            f"modelo_ligero={self.modelo_ligero}"
        )

    def analizar_chunk(
        self,
        chunk: Chunk,
        usar_modelo_ligero: bool = False,
        max_reintentos: int = 3,
    ) -> dict:
        """
        Analiza un chunk enviándolo a la IA y retorna el dict de resultados.

        Args:
            chunk:              El chunk a analizar.
            usar_modelo_ligero: Si True, usa el modelo más económico.
            max_reintentos:     Número máximo de reintentos ante error transitorio.

        Returns:
            dict con observaciones, preguntas, riesgos y resumen.
            En caso de fallo persistente retorna dict vacío estructurado.
        """
        global _tokens_entrada_total, _tokens_salida_total, _costo_total_estimado, _llamadas_realizadas

        adaptador = self._adaptador_ligero if usar_modelo_ligero else self._adaptador_pesado
        modelo_nombre = adaptador.nombre()

        prompt_usuario = self._construir_prompt_usuario(chunk)

        for intento in range(1, max_reintentos + 1):
            try:
                logger.info(
                    f"Llamada IA: {chunk.chunk_id} | {modelo_nombre} | "
                    f"intento {intento}/{max_reintentos}"
                )
                texto_resp, tok_in, tok_out = adaptador.llamar(
                    config.SYSTEM_PROMPT_BASE, prompt_usuario
                )

                # Acumular estadísticas
                _tokens_entrada_total  += tok_in
                _tokens_salida_total   += tok_out
                _llamadas_realizadas   += 1

                if self.proveedor == "openai":
                    costo = estimar_costo_openai(tok_in, tok_out, adaptador.modelo)
                else:
                    costo = estimar_costo_anthropic(tok_in, tok_out, adaptador.modelo)
                _costo_total_estimado += costo

                logger.info(
                    f"Respuesta: {chunk.chunk_id} — "
                    f"{tok_in} tok_in, {tok_out} tok_out, ~${costo:.4f}"
                )

                return _parsear_respuesta(texto_resp, chunk.chunk_id)

            except Exception as e:
                espera = 2 ** intento
                logger.warning(
                    f"Error en llamada IA (intento {intento}/{max_reintentos}): {e}. "
                    f"Reintentando en {espera}s…"
                )
                if intento < max_reintentos:
                    time.sleep(espera)
                else:
                    logger.error(f"Fallo definitivo para chunk {chunk.chunk_id}: {e}")

        return {
            "observaciones": [],
            "preguntas": [],
            "riesgos": [],
            "resumen": f"[Análisis fallido para chunk {chunk.chunk_id}]",
        }

    def _construir_prompt_usuario(self, chunk: Chunk) -> str:
        """
        Construye el mensaje de usuario que acompaña al system prompt.
        Incluye contexto de categoría y archivos para guiar el análisis.
        """
        return (
            f"CATEGORÍA DEL BLOQUE: {chunk.categoria.upper()}\n"
            f"ARCHIVOS FUENTE: {', '.join(chunk.archivos_ref)}\n"
            f"IDENTIFICADOR DE LOTE: {chunk.lote_id}\n\n"
            f"CONTENIDO A ANALIZAR:\n"
            f"{'─' * 60}\n"
            f"{chunk.texto}\n"
            f"{'─' * 60}\n\n"
            f"Realiza el análisis completo según las instrucciones del sistema. "
            f"Responde SOLO en JSON válido."
        )
