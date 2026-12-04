"""Carga de la configuración (config.json)."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Tarjeta:
    alias: str
    banco: str
    tipo: str  # "credito" | "debito"
    ultimos4: str


@dataclass
class Config:
    moneda: str
    clasificaciones: dict[str, list[str]]
    respaldar_fotos_de: list[str]
    tarjetas: list[Tarjeta]
    categorias: dict[str, list[str]]
    modelo: str = "claude-haiku-5-5"
    esfuerzo: str = "low"
    lado_maximo_px: int = 1100
    espera_lote_segundos: int = 120
    ventana_clasificacion_minutos: int = 10
    max_intentos: int = 10
    base_datos: Path = Path("datos/gastos.db")
    fotos_entrantes: Path = Path("datos/entrantes")
    respaldo: Path = Path("datos/Gastos")
    extra: dict = field(default_factory=dict)

    def tarjeta_por_alias(self, alias: str | None) -> Tarjeta | None:
        return next((t for t in self.tarjetas if t.alias == alias), None)

    def tarjeta_por_ultimos4(self, ultimos4: str | None) -> Tarjeta | None:
        if not ultimos4:
            return None
        return next((t for t in self.tarjetas if t.ultimos4 == ultimos4), None)


def cargar(ruta: str | Path = "config.json", base: str | Path | None = None) -> Config:
    ruta = Path(ruta)
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    base = Path(base) if base else ruta.parent
    ia = datos.get("ia", {})
    cola = datos.get("cola", {})
    rutas = datos.get("rutas", {})
    return Config(
        moneda=datos.get("moneda", "CLP"),
        clasificaciones=datos["clasificaciones"],
        respaldar_fotos_de=datos.get("respaldar_fotos_de", ["patronic"]),
        tarjetas=[Tarjeta(**t) for t in datos.get("tarjetas", [])],
        categorias=datos.get("categorias", {"otros": []}),
        modelo=ia.get("modelo", "claude-haiku-5-5"),
        esfuerzo=ia.get("esfuerzo", "low"),
        lado_maximo_px=ia.get("lado_maximo_px", 1100),
        espera_lote_segundos=cola.get("espera_lote_segundos", 120),
        ventana_clasificacion_minutos=cola.get("ventana_clasificacion_minutos", 10),
        max_intentos=cola.get("max_intentos", 10),
        base_datos=base / rutas.get("base_datos", "datos/gastos.db"),
        fotos_entrantes=base / rutas.get("fotos_entrantes", "datos/entrantes"),
        respaldo=base / rutas.get("respaldo", "datos/Gastos"),
    )
