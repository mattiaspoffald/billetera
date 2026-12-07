"""Valor esperado -> probabilidad de cada mercado.

Goles: Poisson. Tiros y tiros al arco: binomial negativa si la liga es más irregular que
Poisson (lo normal), para no sobreestimar la seguridad de los "más de".
"""
from __future__ import annotations

from math import exp, lgamma, log

from .estadisticas import Estadisticas

MAXIMO = {"goles": 15, "tiros": 70, "tiros_arco": 30}
MAS = {"mas", "más", "over", "+"}
MENOS = {"menos", "under", "-"}


def es_mas(seleccion: str) -> bool:
    return seleccion.strip().lower() in MAS


def distribucion(media: float, dispersion: float = 1.0, maximo: int = 30) -> list[float]:
    """P(X=k) para k=0..maximo. dispersion = varianza/media."""
    media = max(media, 1e-6)
    pmf = []
    if dispersion <= 1.05:
        for k in range(maximo + 1):
            pmf.append(exp(k * log(media) - media - lgamma(k + 1)))
    else:
        r = media / (dispersion - 1)       # var = media + media^2/r
        p = r / (r + media)
        for k in range(maximo + 1):
            pmf.append(exp(lgamma(k + r) - lgamma(r) - lgamma(k + 1) + r * log(p) + k * log(1 - p)))
    resto = max(0.0, 1 - sum(pmf))
    pmf[-1] += resto  # cola acumulada en el último valor
    return pmf


def sumar(a: list[float], b: list[float]) -> list[float]:
    res = [0.0] * (len(a) + len(b) - 1)
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            res[i + j] += x * y
    return res


def prob_mas(pmf: list[float], linea: float) -> float:
    """Probabilidad de superar la línea. En líneas enteras el empate (devolución) cuenta como no ganada."""
    return sum(p for k, p in enumerate(pmf) if k > linea)


def prob_menos(pmf: list[float], linea: float) -> float:
    return sum(p for k, p in enumerate(pmf) if k < linea)


def _resultado(gl: list[float], gv: list[float]) -> dict[str, float]:
    p1 = px = p2 = 0.0
    for i, a in enumerate(gl):
        for j, b in enumerate(gv):
            if i > j:
                p1 += a * b
            elif i == j:
                px += a * b
            else:
                p2 += a * b
    return {"1": p1, "X": px, "2": p2, "1X": p1 + px, "X2": px + p2, "12": p1 + p2}


def _modelo(est: Estadisticas, local: str, visita: str, stat: str, cache: dict | None):
    """Desgloses y distribuciones de un partido para una estadística (se calcula una vez por partido)."""
    clave = (local, visita, stat)
    if cache is not None and clave in cache:
        return cache[clave]
    disp = 1.0 if stat == "goles" else est.dispersion(stat)
    dl, dv = est.partido(stat, local, visita)
    m = {"dl": dl, "dv": dv, "l": distribucion(dl.esperado, disp, MAXIMO[stat]),
         "v": distribucion(dv.esperado, disp, MAXIMO[stat])}
    if cache is not None:
        cache[clave] = m
    return m


def probabilidad(est: Estadisticas, local: str, visita: str, mercado: str,
                 seleccion: str, equipo: str = "", linea: float | None = None, cache: dict | None = None):
    """Devuelve (probabilidad, lista de desgloses usados). `cache` reutiliza cálculos del mismo partido."""
    mercado = mercado.lower()
    seleccion = seleccion.strip()
    if mercado in ("1x2", "doble", "ambos_marcan"):
        m = _modelo(est, local, visita, "goles", cache)
        dl, dv, gl, gv = m["dl"], m["dv"], m["l"], m["v"]
        if mercado == "ambos_marcan":
            si = (1 - gl[0]) * (1 - gv[0])
            return (si if seleccion.lower() == "si" else 1 - si), [dl, dv]
        if "res" not in m:
            m["res"] = _resultado(gl, gv)
        res = m["res"]
        clave = seleccion.upper()
        if clave not in res:
            raise ValueError(f"Selección '{seleccion}' no válida para {mercado}")
        return res[clave], [dl, dv]

    if mercado not in ("goles", "tiros", "tiros_arco"):
        raise ValueError(f"Mercado no soportado: {mercado}")
    if linea is None:
        raise ValueError(f"El mercado {mercado} necesita línea")
    if mercado not in est.disponibles():
        raise ValueError(f"El historial no tiene datos de {mercado}")
    m = _modelo(est, local, visita, mercado, cache)
    equipo = (equipo or "").lower()
    if equipo == "local":
        pmf, usados = m["l"], [m["dl"]]
    elif equipo == "visita":
        pmf, usados = m["v"], [m["dv"]]
    else:
        if "total" not in m:
            m["total"] = sumar(m["l"], m["v"])
        pmf, usados = m["total"], [m["dl"], m["dv"]]
    sel = seleccion.lower()
    if sel in MAS:
        return prob_mas(pmf, linea), usados
    if sel in MENOS:
        return prob_menos(pmf, linea), usados
    raise ValueError(f"Selección '{seleccion}' debe ser 'mas' o 'menos'")
