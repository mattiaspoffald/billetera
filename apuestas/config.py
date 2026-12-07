"""Parámetros de criterio y riesgo (config_apuestas.json)."""
from __future__ import annotations

import json
from dataclasses import dataclass, fields
from pathlib import Path


@dataclass
class ConfigApuestas:
    moneda: str = "CLP"
    bankroll: float = 200_000
    # Combinada
    cuota_total_min: float = 2.7
    cuota_total_max: float = 3.6
    min_selecciones: int = 2
    max_selecciones: int = 3
    # Filtro de cada pierna
    cuota_pierna_min: float = 1.25
    cuota_pierna_max: float = 2.40
    prob_pierna_min: float = 0.50
    edge_pierna_min: float = 0.03
    # Modelo
    metodo: str = "media"           # "media" (tu criterio) o "fuerzas"
    peso_liga: float = 4            # partidos "ficticios" con el promedio de la liga
    ultimos_partidos: int = 10      # temporada: últimos N partidos por condición (local/visita)
    forma_partidos: int = 5         # forma: últimos N partidos de liga (local y visita)
    peso_forma: float = 0.5         # 0 = solo temporada, 1 = solo forma
    min_partidos_equipo: int = 4    # menos que esto (ascendidos, inicio de temporada): no se analiza
    confianza_modelo: float = 0.70  # 1 = confiar 100% en el modelo; 0 = en la casa
    # Riesgo
    kelly_fraccion: float = 0.25
    tope_por_combinada_pct: float = 2.0
    exposicion_max_dia_pct: float = 5.0
    max_combinadas: int = 3
    max_usos_por_pierna: int = 1
    prioridad: str = "probabilidad"  # "probabilidad" (rachas, cuotas bajas) o "valor" (edge)
    edge_pierna_max: float = 0.15    # más que esto es sospechoso: el modelo no ve algo (lesión, rotación)
    margen_doble_estimado: float = 0.06  # backtest: margen supuesto para cuotas de doble oportunidad
    redondeo_monto: int = 500


def cargar(ruta: str | Path = "config_apuestas.json") -> ConfigApuestas:
    ruta = Path(ruta)
    if not ruta.exists():
        return ConfigApuestas()
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    validos = {f.name for f in fields(ConfigApuestas)}
    desconocidos = set(datos) - validos - {"_comentarios"}
    if desconocidos:
        raise ValueError(f"Parámetros desconocidos en {ruta}: {sorted(desconocidos)}")
    return ConfigApuestas(**{k: v for k, v in datos.items() if k in validos})
