"""Lectura de boletas con IA (Claude Haiku) + un extractor falso para pruebas."""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional, Protocol

from pydantic import BaseModel

from . import imagen


class ErrorTemporal(Exception):
    """Falla que vale la pena reintentar (sin internet, API saturada, etc.)."""


class ErrorPermanente(Exception):
    """Falla que no se arregla reintentando (la imagen no es una boleta, etc.)."""


class DatosBoleta(BaseModel):
    es_boleta: bool
    fecha: Optional[str]          # YYYY-MM-DD
    comercio: Optional[str]
    monto_total: Optional[int]
    medio_pago: Literal["credito", "debito", "efectivo", "transferencia", "desconocido"]
    ultimos4: Optional[str]
    categoria: str


@dataclass
class Uso:
    tokens_entrada: int = 0
    tokens_salida: int = 0


class Extractor(Protocol):
    def leer_boleta(self, ruta: Path, enviado_en: datetime) -> tuple[DatosBoleta, Uso]: ...


def _esquema(categorias: list[str]) -> dict:
    nulable = lambda t: {"anyOf": [{"type": t}, {"type": "null"}]}  # noqa: E731
    return {
        "type": "object",
        "properties": {
            "es_boleta": {"type": "boolean"},
            "fecha": nulable("string"),
            "comercio": nulable("string"),
            "monto_total": nulable("integer"),
            "medio_pago": {"type": "string",
                           "enum": ["credito", "debito", "efectivo", "transferencia", "desconocido"]},
            "ultimos4": nulable("string"),
            "categoria": {"type": "string", "enum": categorias},
        },
        "required": ["es_boleta", "fecha", "comercio", "monto_total", "medio_pago",
                     "ultimos4", "categoria"],
        "additionalProperties": False,
    }


INSTRUCCIONES = (
    "Lees fotos de boletas, facturas, vouchers y comprobantes de transferencia de Chile. "
    "Extrae: fecha (YYYY-MM-DD), comercio (nombre corto), monto_total (TOTAL pagado en pesos, "
    "entero, sin puntos), medio_pago, ultimos4 (últimos 4 dígitos de la tarjeta si aparecen) "
    "y categoria. Si un dato no se ve, usa null. Si la imagen no es un comprobante de pago, "
    "es_boleta=false."
)


class ExtractorClaude:
    def __init__(self, categorias: list[str], modelo: str = "claude-haiku-5-5",
                 esfuerzo: str = "low", lado_maximo: int = 1100):
        import anthropic  # import aquí: las pruebas no necesitan la librería

        self._anthropic = anthropic
        self.client = anthropic.Anthropic()
        self.categorias = categorias
        self.modelo = modelo
        self.esfuerzo = esfuerzo
        self.lado_maximo = lado_maximo

    def leer_boleta(self, ruta: Path, enviado_en: datetime) -> tuple[DatosBoleta, Uso]:
        jpeg, _ = imagen.preparar_para_ia(ruta, self.lado_maximo)
        a = self._anthropic
        try:
            resp = self.client.messages.create(
                model=self.modelo,
                max_tokens=2048,
                system=INSTRUCCIONES,
                output_config={
                    "effort": self.esfuerzo,
                    "format": {"type": "json_schema", "schema": _esquema(self.categorias)},
                },
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "image", "source": {
                            "type": "base64", "media_type": "image/jpeg",
                            "data": base64.standard_b64encode(jpeg).decode()}},
                        {"type": "text", "text": f"Foto enviada el {enviado_en:%Y-%m-%d}."},
                    ],
                }],
            )
        except (a.APIConnectionError, a.RateLimitError, a.InternalServerError) as e:
            raise ErrorTemporal(str(e)) from e
        except a.APIStatusError as e:
            if e.status_code >= 500 or e.status_code in (408, 409, 429):
                raise ErrorTemporal(str(e)) from e
            raise ErrorPermanente(str(e)) from e

        uso = Uso(resp.usage.input_tokens, resp.usage.output_tokens)
        if resp.stop_reason == "refusal":
            raise ErrorPermanente("La IA no pudo procesar esta imagen.")
        if resp.stop_reason == "max_tokens":
            raise ErrorTemporal("Respuesta cortada; se reintenta.")
        texto = next(b.text for b in resp.content if b.type == "text")
        return DatosBoleta.model_validate(json.loads(texto)), uso


class ExtractorFalso:
    """Para pruebas sin API: devuelve datos fijos según el nombre del archivo.
    Puede simular fallas temporales con `fallar_veces`."""

    def __init__(self, respuestas: dict[str, DatosBoleta], fallar_veces: dict[str, int] | None = None):
        self.respuestas = respuestas
        self.fallar_veces = dict(fallar_veces or {})
        self.llamadas = 0

    def leer_boleta(self, ruta: Path, enviado_en: datetime) -> tuple[DatosBoleta, Uso]:
        self.llamadas += 1
        nombre = Path(ruta).name
        if self.fallar_veces.get(nombre, 0) > 0:
            self.fallar_veces[nombre] -= 1
            raise ErrorTemporal("Sin conexión con la IA (simulado)")
        if nombre not in self.respuestas:
            raise ErrorPermanente(f"Sin datos de prueba para {nombre}")
        return self.respuestas[nombre], Uso(1300, 90)
