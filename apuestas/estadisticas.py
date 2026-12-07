"""Historial de liga -> promedio de la liga, del equipo (temporada y forma) y media del cruce.

Solo partidos de LIGA: copas y torneos internacionales no entran (los archivos de
football-data.co.uk ya vienen por división; con la API se filtra por torneo).
Estadísticas: goles, tiros (totales) y tiros_arco (al arco / a puerta = on target).
"""
from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

ESTADISTICAS = ("goles", "tiros", "tiros_arco")

# columna interna -> nombres aceptados (español o football-data.co.uk)
_COLUMNAS = {
    "liga": ("liga", "Div"),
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
# cuotas previas (promedio de casas, si no Bet365) y de cierre, para el backtest
_CUOTAS = {"1": ("AvgH", "B365H"), "X": ("AvgD", "B365D"), "2": ("AvgA", "B365A"),
           "mas_2.5": ("Avg>2.5", "B365>2.5"), "menos_2.5": ("Avg<2.5", "B365<2.5")}
_CIERRE = {"1": ("AvgCH", "B365CH"), "X": ("AvgCD", "B365CD"), "2": ("AvgCA", "B365CA"),
           "mas_2.5": ("AvgC>2.5", "B365C>2.5"), "menos_2.5": ("AvgC<2.5", "B365C<2.5")}


@dataclass
class Partido:
    fecha: str                                  # ISO yyyy-mm-dd
    local: str
    visita: str
    valores: dict[str, tuple[float, float]]     # estadística -> (local, visita)
    liga: str = ""
    cuotas: dict[str, float] = field(default_factory=dict)
    cierre: dict[str, float] = field(default_factory=dict)


def _fecha_iso(texto: str) -> str:
    texto = (texto or "").strip()
    for formato in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(texto, formato).date().isoformat()
        except ValueError:
            pass
    return texto


def _numero(fila: dict, opciones: tuple[str, ...]) -> float | None:
    for o in opciones:
        v = (fila.get(o) or "").strip()
        if v:
            try:
                return float(v)
            except ValueError:
                pass
    return None


def leer_historial(*rutas: str | Path) -> list[Partido]:
    partidos = []
    for ruta in rutas:
        with open(ruta, encoding="utf-8-sig", newline="", errors="replace") as f:
            lector = csv.DictReader(f)
            encabezados = lector.fieldnames or []
            col = {k: next((o for o in ops if o in encabezados), None) for k, ops in _COLUMNAS.items()}
            for nombre in ("local", "visita", "goles_local", "goles_visita"):
                if not col[nombre]:
                    raise ValueError(f"A {ruta} le falta la columna '{nombre}'")
            for fila in lector:
                if not (fila.get(col["local"]) or "").strip() or not (fila.get(col["goles_local"]) or "").strip():
                    continue  # partido sin jugar o fila vacía
                valores = {}
                for est in ESTADISTICAS:
                    cl, cv = col[f"{est}_local"], col[f"{est}_visita"]
                    if cl and cv and (fila.get(cl) or "").strip() and (fila.get(cv) or "").strip():
                        valores[est] = (float(fila[cl]), float(fila[cv]))
                cuotas = {k: v for k, ops in _CUOTAS.items() if (v := _numero(fila, ops))}
                cierre = {k: v for k, ops in _CIERRE.items() if (v := _numero(fila, ops))}
                partidos.append(Partido(
                    fecha=_fecha_iso(fila.get(col["fecha"]) if col["fecha"] else ""),
                    local=fila[col["local"]].strip(), visita=fila[col["visita"]].strip(),
                    valores=valores, liga=(fila.get(col["liga"]) or "").strip() if col["liga"] else "",
                    cuotas=cuotas, cierre=cierre,
                ))
    partidos.sort(key=lambda p: p.fecha)
    return partidos


@dataclass
class Desglose:
    """Cómo se llegó al valor esperado de un equipo en una estadística."""
    estadistica: str
    equipo: str
    condicion: str              # "local" | "visita"
    liga: float                 # promedio de la liga para esa condición
    a_favor: float              # temporada, en esa condición (ajustado a la liga si hay pocos partidos)
    a_favor_n: int
    rival_en_contra: float      # lo que concede el rival en su condición
    rival_n: int
    esperado: float
    forma_favor: float | None = None    # últimos N partidos (local y visita, llevados a esta condición)
    forma_contra: float | None = None

    def texto(self) -> str:
        forma = ""
        if self.forma_favor is not None:
            forma = f" | forma: hace {self.forma_favor:.2f}, rival concede {self.forma_contra:.2f}"
        return (f"{self.equipo} ({self.condicion}) {self.estadistica}: liga {self.liga:.2f} | "
                f"equipo {self.a_favor:.2f} ({self.a_favor_n}p) | rival concede "
                f"{self.rival_en_contra:.2f} ({self.rival_n}p){forma} -> esperado {self.esperado:.2f}")


def _otra(condicion: str) -> str:
    return "visita" if condicion == "local" else "local"


class Estadisticas:
    """Estadísticas de UNA liga. Se alimenta en orden de fecha con agregar() (sirve para backtest)."""

    def __init__(self, partidos=(), metodo: str = "media", peso_liga: float = 4,
                 ultimos_partidos: int = 10, forma_partidos: int = 5, peso_forma: float = 0.5):
        if metodo not in ("media", "fuerzas"):
            raise ValueError("metodo debe ser 'media' o 'fuerzas'")
        self.metodo = metodo
        self.peso_liga = peso_liga
        self.ultimos = ultimos_partidos
        self.forma_n = forma_partidos
        self.peso_forma = peso_forma
        self.equipos: set[str] = set()
        self._cond = defaultdict(list)    # (equipo, condición, est) -> [(favor, contra)]
        self._todos = defaultdict(list)   # (equipo, est) -> [(condición, favor, contra)]
        self._suma = defaultdict(float)   # (est, condición) -> suma
        self._n = defaultdict(int)
        self._cuad = defaultdict(float)   # est -> suma de cuadrados (ambos lados)
        for p in partidos:
            self.agregar(p)

    def agregar(self, p: Partido) -> None:
        self.equipos |= {p.local, p.visita}
        for est, (vl, vv) in p.valores.items():
            self._cond[(p.local, "local", est)].append((vl, vv))
            self._cond[(p.visita, "visita", est)].append((vv, vl))
            self._todos[(p.local, est)].append(("local", vl, vv))
            self._todos[(p.visita, est)].append(("visita", vv, vl))
            self._suma[(est, "local")] += vl
            self._suma[(est, "visita")] += vv
            self._n[(est, "local")] += 1
            self._n[(est, "visita")] += 1
            self._cuad[est] += vl * vl + vv * vv

    def disponibles(self) -> set[str]:
        return {est for (est, _), n in self._n.items() if n}

    def partidos_de(self, equipo: str) -> int:
        return len(self._todos.get((equipo, "goles"), []))

    def promedio_liga(self, est: str, condicion: str) -> float:
        n = self._n.get((est, condicion), 0)
        if not n:
            raise ValueError(f"No hay datos de '{est}' en el historial")
        return self._suma[(est, condicion)] / n

    def dispersion(self, est: str) -> float:
        """varianza/media de la liga: >1 = más irregular que Poisson (típico en tiros)."""
        n = self._n[(est, "local")] + self._n[(est, "visita")]
        m = (self._suma[(est, "local")] + self._suma[(est, "visita")]) / n
        return (self._cuad[est] / n - m * m) / m if m else 1.0

    def _ajustado(self, serie: list[float], liga: float) -> float:
        # Con pocos partidos el promedio del equipo se acerca al de la liga.
        if not serie and not self.peso_liga:
            return liga
        return (sum(serie) + self.peso_liga * liga) / (len(serie) + self.peso_liga)

    def esperado(self, est: str, equipo: str, rival: str, condicion: str) -> Desglose:
        for e in (equipo, rival):
            if e not in self.equipos:
                raise KeyError(f"Equipo sin historial: '{e}'")
        rival_cond = _otra(condicion)
        liga = self.promedio_liga(est, condicion)
        liga_por = {c: self.promedio_liga(est, c) for c in ("local", "visita")}

        favor = [f for f, _ in self._cond[(equipo, condicion, est)][-self.ultimos:]]
        contra = [c for _, c in self._cond[(rival, rival_cond, est)][-self.ultimos:]]
        ataque = self._ajustado(favor, liga)
        defensa = self._ajustado(contra, liga)

        forma_f = forma_c = None
        if self.peso_forma > 0 and self.forma_n > 0:
            # Últimos N partidos sin importar condición, escalados a la condición de este partido.
            escala = {c: (liga / v if v else 1.0) for c, v in liga_por.items()}
            ult_f = [f * escala[c] for c, f, _ in self._todos[(equipo, est)][-self.forma_n:]]
            ult_c = [k * escala[_otra(c)] for c, _, k in self._todos[(rival, est)][-self.forma_n:]]
            forma_f, forma_c = self._ajustado(ult_f, liga), self._ajustado(ult_c, liga)
            ataque = (1 - self.peso_forma) * ataque + self.peso_forma * forma_f
            defensa = (1 - self.peso_forma) * defensa + self.peso_forma * forma_c

        if self.metodo == "media":
            esperado = (ataque + defensa) / 2
        else:  # fuerzas: liga x (ataque/liga) x (defensa/liga)
            esperado = ataque * defensa / liga if liga else 0.0
        return Desglose(est, equipo, condicion, liga, ataque, len(favor), defensa, len(contra),
                        esperado, forma_f, forma_c)

    def partido(self, est: str, local: str, visita: str) -> tuple[Desglose, Desglose]:
        return (self.esperado(est, local, visita, "local"),
                self.esperado(est, visita, local, "visita"))
