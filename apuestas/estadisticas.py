"""Historial de partidos -> promedio de la liga, promedio de cada equipo y media del cruce.

Estadísticas: goles, tiros (totales) y tiros_arco (tiros al arco / a puerta = on target).
Acepta CSV en español o con las columnas de football-data.co.uk.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from statistics import mean, pvariance

ESTADISTICAS = ("goles", "tiros", "tiros_arco")

# columna interna -> nombres aceptados
_COLUMNAS = {
    "fecha": ("fecha", "Date"),
    "local": ("local", "HomeTeam", "Home"),
    "visita": ("visita", "AwayTeam", "Away"),
    "goles_local": ("goles_local", "FTHG", "HG"),
    "goles_visita": ("goles_visita", "FTAG", "AG"),
    "tiros_local": ("tiros_local", "HS"),
    "tiros_visita": ("tiros_visita", "AS"),
    "tiros_arco_local": ("tiros_arco_local", "HST"),
    "tiros_arco_visita": ("tiros_arco_visita", "AST"),
}


@dataclass
class Partido:
    fecha: str
    local: str
    visita: str
    valores: dict[str, tuple[float, float]]  # estadística -> (local, visita)


def leer_historial(ruta: str | Path) -> list[Partido]:
    partidos = []
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        lector = csv.DictReader(f)
        encabezados = lector.fieldnames or []
        col = {}
        for interno, opciones in _COLUMNAS.items():
            col[interno] = next((o for o in opciones if o in encabezados), None)
        for nombre in ("local", "visita", "goles_local", "goles_visita"):
            if not col[nombre]:
                raise ValueError(f"Al historial le falta la columna '{nombre}'")
        for fila in lector:
            if not fila.get(col["local"]) or not fila.get(col["goles_local"]):
                continue  # partido sin jugar o fila vacía
            valores = {}
            for est in ESTADISTICAS:
                cl, cv = col[f"{est}_local"], col[f"{est}_visita"]
                if cl and cv and fila.get(cl) not in (None, "") and fila.get(cv) not in (None, ""):
                    valores[est] = (float(fila[cl]), float(fila[cv]))
            partidos.append(Partido(
                fecha=fila.get(col["fecha"] or "", "") if col["fecha"] else "",
                local=fila[col["local"]].strip(),
                visita=fila[col["visita"]].strip(),
                valores=valores,
            ))
    return partidos


@dataclass
class Desglose:
    """Cómo se llegó al valor esperado de un equipo en una estadística."""
    estadistica: str
    equipo: str
    condicion: str              # "local" | "visita"
    liga: float                 # promedio de la liga para esa condición
    a_favor: float              # promedio del equipo (ajustado a la liga si hay pocos partidos)
    a_favor_n: int
    rival_en_contra: float      # lo que concede el rival en su condición
    rival_n: int
    esperado: float

    def texto(self) -> str:
        return (f"{self.equipo} ({self.condicion}) {self.estadistica}: liga {self.liga:.2f} | "
                f"equipo {self.a_favor:.2f} ({self.a_favor_n}p) | rival concede "
                f"{self.rival_en_contra:.2f} ({self.rival_n}p) -> esperado {self.esperado:.2f}")


class Estadisticas:
    def __init__(self, partidos: list[Partido], metodo: str = "media",
                 peso_liga: float = 4, ultimos_partidos: int = 10):
        if metodo not in ("media", "fuerzas"):
            raise ValueError("metodo debe ser 'media' o 'fuerzas'")
        self.partidos = partidos
        self.metodo = metodo
        self.peso_liga = peso_liga
        self.ultimos = ultimos_partidos
        self.equipos = sorted({p.local for p in partidos} | {p.visita for p in partidos})

    def disponibles(self) -> set[str]:
        return {e for p in self.partidos for e in p.valores}

    def promedio_liga(self, est: str, condicion: str) -> float:
        i = 0 if condicion == "local" else 1
        datos = [p.valores[est][i] for p in self.partidos if est in p.valores]
        if not datos:
            raise ValueError(f"No hay datos de '{est}' en el historial")
        return mean(datos)

    def dispersion(self, est: str) -> float:
        """varianza/media de la liga: >1 significa más irregular que Poisson (típico en tiros)."""
        datos = [v for p in self.partidos if est in p.valores for v in p.valores[est]]
        m = mean(datos)
        return pvariance(datos) / m if m else 1.0

    def _serie(self, equipo: str, est: str, condicion: str, a_favor: bool) -> list[float]:
        serie = []
        for p in self.partidos:
            if est not in p.valores:
                continue
            if condicion == "local" and p.local == equipo:
                serie.append(p.valores[est][0 if a_favor else 1])
            elif condicion == "visita" and p.visita == equipo:
                serie.append(p.valores[est][1 if a_favor else 0])
        return serie[-self.ultimos:] if self.ultimos else serie

    def _ajustado(self, serie: list[float], liga: float) -> float:
        # Con pocos partidos el promedio del equipo se acerca al de la liga.
        return (sum(serie) + self.peso_liga * liga) / (len(serie) + self.peso_liga)

    def esperado(self, est: str, equipo: str, rival: str, condicion: str) -> Desglose:
        for e in (equipo, rival):
            if e not in self.equipos:
                raise KeyError(f"Equipo sin historial: '{e}'")
        rival_cond = "visita" if condicion == "local" else "local"
        liga = self.promedio_liga(est, condicion)
        favor = self._serie(equipo, est, condicion, a_favor=True)
        contra = self._serie(rival, est, rival_cond, a_favor=False)
        ataque = self._ajustado(favor, liga)
        defensa = self._ajustado(contra, liga)
        if self.metodo == "media":
            esperado = (ataque + defensa) / 2
        else:  # fuerzas: liga x (ataque/liga) x (defensa/liga)
            esperado = ataque * defensa / liga if liga else 0.0
        return Desglose(est, equipo, condicion, liga, ataque, len(favor), defensa, len(contra), esperado)

    def partido(self, est: str, local: str, visita: str) -> tuple[Desglose, Desglose]:
        return (self.esperado(est, local, visita, "local"),
                self.esperado(est, visita, local, "visita"))
