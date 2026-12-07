"""Cuotas de Coolbet + modelo -> piernas con valor -> combinadas de 2-3 partidos entre 2,7 y 3,6."""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from itertools import combinations
from math import prod
from pathlib import Path

from .config import ConfigApuestas
from .estadisticas import Desglose, Estadisticas
from .probabilidades import es_mas, probabilidad


@dataclass
class Cuota:
    local: str
    visita: str
    mercado: str
    seleccion: str
    cuota: float
    equipo: str = ""
    linea: float | None = None
    fecha: str = ""
    liga: str = ""

    @property
    def partido(self) -> str:
        return f"{self.local} vs {self.visita}"

    def nombre(self) -> str:
        quien = {"local": self.local, "visita": self.visita}.get(self.equipo.lower(), "")
        m = self.mercado.lower()
        if m == "1x2":
            return {"1": f"Gana {self.local}", "X": "Empate", "2": f"Gana {self.visita}"}[self.seleccion.upper()]
        if m == "doble":
            return f"Doble oportunidad {self.seleccion.upper()}"
        if m == "ambos_marcan":
            return f"Ambos marcan: {self.seleccion}"
        etiqueta = {"goles": "goles", "tiros": "tiros totales", "tiros_arco": "tiros al arco"}[m]
        sujeto = f" de {quien}" if quien else " del partido"
        sel = "Más" if es_mas(self.seleccion) else "Menos"
        return f"{sel} de {self.linea:g} {etiqueta}{sujeto}"


def leer_cuotas(ruta: str | Path) -> list[Cuota]:
    cuotas = []
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        for fila in csv.DictReader(f):
            if not (fila.get("local") or "").strip():
                continue
            linea = (fila.get("linea") or "").strip().replace(",", ".")
            cuotas.append(Cuota(
                local=fila["local"].strip(), visita=fila["visita"].strip(),
                mercado=fila["mercado"].strip().lower(), seleccion=fila["seleccion"].strip(),
                cuota=float(fila["cuota"].strip().replace(",", ".")),
                equipo=(fila.get("equipo") or "").strip().lower(),
                linea=float(linea) if linea else None,
                fecha=(fila.get("fecha") or "").strip(),
            ))
    return cuotas


@dataclass
class Pierna:
    cuota: Cuota
    prob_modelo: float
    prob_casa: float
    prob: float                     # mezcla modelo/casa según confianza_modelo
    desgloses: list[Desglose]

    @property
    def edge(self) -> float:
        return self.prob * self.cuota.cuota - 1


@dataclass
class Combinada:
    piernas: tuple[Pierna, ...]
    monto: float = 0.0
    cuota: float = field(init=False)   # se calculan una vez, no en cada comparación
    prob: float = field(init=False)
    edge: float = field(init=False)

    def __post_init__(self):
        self.cuota = prod(p.cuota.cuota for p in self.piernas)
        self.prob = prod(p.prob for p in self.piernas)
        self.edge = self.prob * self.cuota - 1


@dataclass
class Resultado:
    piernas: list[Pierna]
    descartadas: list[tuple[Cuota, str]]
    combinadas: list[Combinada]
    total_combinaciones_en_rango: int = 0
    avisos: list[str] = field(default_factory=list)


def evaluar(cuotas: list[Cuota], est: Estadisticas, cfg: ConfigApuestas) -> tuple[list[Pierna], list[tuple[Cuota, str]]]:
    piernas, descartadas, cache = [], [], {}
    for c in cuotas:
        pocos = [e for e in (c.local, c.visita) if est.partidos_de(e) < cfg.min_partidos_equipo]
        if pocos:
            descartadas.append((c, f"pocos partidos de liga: {', '.join(pocos)}"))
            continue
        try:
            p_modelo, desg = probabilidad(est, c.local, c.visita, c.mercado, c.seleccion, c.equipo, c.linea, cache)
        except (KeyError, ValueError) as e:
            descartadas.append((c, f"sin análisis: {e}"))
            continue
        p_casa = 1 / c.cuota
        p = cfg.confianza_modelo * p_modelo + (1 - cfg.confianza_modelo) * p_casa
        pierna = Pierna(c, p_modelo, p_casa, p, desg)
        if not cfg.cuota_pierna_min <= c.cuota <= cfg.cuota_pierna_max:
            descartadas.append((c, f"cuota {c.cuota:.2f} fuera de {cfg.cuota_pierna_min}-{cfg.cuota_pierna_max}"))
        elif p < cfg.prob_pierna_min:
            descartadas.append((c, f"probabilidad {p:.0%} < {cfg.prob_pierna_min:.0%}"))
        elif pierna.edge < cfg.edge_pierna_min:
            descartadas.append((c, f"sin valor: edge {pierna.edge:+.1%} (modelo {p_modelo:.0%} vs casa {p_casa:.0%})"))
        elif pierna.edge > cfg.edge_pierna_max:
            descartadas.append((c, f"sospechosa: edge {pierna.edge:+.1%} demasiado bueno, "
                                   f"revisar lesiones/rotaciones (modelo {p_modelo:.0%} vs casa {p_casa:.0%})"))
        else:
            piernas.append(pierna)
    return piernas, descartadas


def _monto(comb: Combinada, cfg: ConfigApuestas, bankroll: float) -> float:
    kelly = comb.edge / (comb.cuota - 1) if comb.cuota > 1 else 0
    fraccion = min(max(kelly, 0) * cfg.kelly_fraccion, cfg.tope_por_combinada_pct / 100)
    return fraccion * bankroll


def _candidatas(piernas: list[Pierna], cfg: ConfigApuestas) -> list[Combinada]:
    """Combinadas en rango, sin recorrer las imposibles: con las piernas ordenadas por cuota,
    apenas el producto pasa el máximo se corta esa rama (todas las siguientes son más altas)."""
    orden = sorted(piernas, key=lambda p: p.cuota.cuota)
    q = [p.cuota.cuota for p in orden]
    partido = [p.cuota.partido for p in orden]
    res = []

    def buscar(inicio: int, elegidas: list[int], producto: float):
        n = len(elegidas)
        if n >= cfg.min_selecciones and cfg.cuota_total_min <= producto:
            comb = Combinada(tuple(orden[i] for i in elegidas))
            if comb.edge > 0:
                res.append(comb)
        if n == cfg.max_selecciones:
            return
        usados = {partido[i] for i in elegidas}
        for j in range(inicio, len(orden)):
            nuevo = producto * q[j]
            if nuevo > cfg.cuota_total_max:
                break
            if partido[j] in usados:
                continue  # dos piernas del mismo partido están correlacionadas: no se combinan
            elegidas.append(j)
            buscar(j + 1, elegidas, nuevo)
            elegidas.pop()

    buscar(0, [], 1.0)
    return res


def combinar(piernas: list[Pierna], cfg: ConfigApuestas, bankroll: float | None = None):
    """Devuelve (combinadas elegidas con monto, total en rango, avisos)."""
    bankroll = cfg.bankroll if bankroll is None else bankroll
    candidatas = _candidatas(piernas, cfg)
    if cfg.prioridad == "probabilidad":
        candidatas.sort(key=lambda c: (c.prob, c.edge), reverse=True)
    else:
        candidatas.sort(key=lambda c: (c.edge, c.prob), reverse=True)

    elegidas, usos = [], {}
    for comb in candidatas:
        if len(elegidas) >= cfg.max_combinadas:
            break
        ids = [id(p) for p in comb.piernas]
        if any(usos.get(i, 0) >= cfg.max_usos_por_pierna for i in ids):
            continue
        elegidas.append(comb)
        for i in ids:
            usos[i] = usos.get(i, 0) + 1

    avisos = []
    for c in elegidas:
        c.monto = _monto(c, cfg, bankroll)
    total = sum(c.monto for c in elegidas)
    limite = cfg.exposicion_max_dia_pct / 100 * bankroll
    if total > limite:
        factor = limite / total
        for c in elegidas:
            c.monto *= factor
        avisos.append(f"Montos reducidos al {factor:.0%} para no exponer más de "
                      f"{cfg.exposicion_max_dia_pct:g}% del bankroll en el día.")
    r = cfg.redondeo_monto or 1
    for c in elegidas:
        c.monto = int(c.monto // r) * r
    return elegidas, len(candidatas), avisos


def armar(cuotas: list[Cuota], est: Estadisticas, cfg: ConfigApuestas) -> Resultado:
    piernas, descartadas = evaluar(cuotas, est, cfg)
    elegidas, total, avisos = combinar(piernas, cfg)
    return Resultado(piernas, descartadas, elegidas, total, avisos)
