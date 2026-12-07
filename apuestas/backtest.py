"""Backtest: juega el pasado semana a semana con el criterio, usando SOLO lo que se sabía antes.

    python -m apuestas.backtest --historial datos/historial/*.csv --desde 2025-08-01
    python -m apuestas.backtest ... --set peso_forma=0.8 --set prioridad=valor

Mercados con cuota real en el historial: 1X2 y más/menos 2,5 goles. Doble oportunidad se
estima desde el 1X2 con un margen supuesto (margen_doble_estimado): resultados aparte.
No hay cuotas históricas de tiros: esos mercados se validarán con OddsPapi.
"""
from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from dataclasses import dataclass, field, fields
from datetime import date, timedelta
from pathlib import Path

from . import config as cfg_mod
from .combinador import Combinada, Cuota, Pierna, combinar, evaluar
from .config import ConfigApuestas
from .estadisticas import Estadisticas, Partido, leer_historial


def cuotas_de(p: Partido, cfg: ConfigApuestas) -> list[Cuota]:
    c = p.cuotas
    res = [Cuota(p.local, p.visita, "1x2", s, c[s], fecha=p.fecha) for s in ("1", "X", "2") if s in c]
    if "mas_2.5" in c:
        res.append(Cuota(p.local, p.visita, "goles", "mas", c["mas_2.5"], linea=2.5, fecha=p.fecha))
    if "menos_2.5" in c:
        res.append(Cuota(p.local, p.visita, "goles", "menos", c["menos_2.5"], linea=2.5, fecha=p.fecha))
    if cfg.margen_doble_estimado > 0 and all(s in c for s in "1X2"):
        inv = {s: 1 / c[s] for s in "1X2"}
        total = sum(inv.values())
        justa = {s: v / total for s, v in inv.items()}
        for sel, (a, b) in {"1X": ("1", "X"), "X2": ("X", "2")}.items():
            cuota = round(1 / ((justa[a] + justa[b]) * (1 + cfg.margen_doble_estimado)), 2)
            res.append(Cuota(p.local, p.visita, "doble", sel, cuota, equipo="estimada", fecha=p.fecha))
    return res


def acierta(c: Cuota, p: Partido) -> bool:
    gl, gv = p.valores["goles"]
    r = "1" if gl > gv else "X" if gl == gv else "2"
    if c.mercado == "1x2":
        return c.seleccion.upper() == r
    if c.mercado == "doble":
        return r in c.seleccion.upper()
    if c.mercado == "goles":
        total = gl + gv
        return total > c.linea if c.seleccion == "mas" else total < c.linea
    raise ValueError(c.mercado)


def _clave_cierre(c: Cuota) -> str | None:
    if c.mercado == "1x2":
        return c.seleccion.upper()
    if c.mercado == "goles":
        return f"{c.seleccion}_2.5"
    return None


@dataclass
class Apuesta:
    semana: str
    combinada: Combinada
    gano: bool
    resultado: float
    bankroll: float


@dataclass
class Informe:
    cfg: ConfigApuestas
    apuestas: list[Apuesta] = field(default_factory=list)
    piernas: list[tuple[Pierna, bool, float | None]] = field(default_factory=list)  # pierna, acierto, clv
    bankroll_inicial: float = 0
    semanas: int = 0
    semanas_sin_apuesta: int = 0

    # --- métricas ---
    def resumen(self) -> dict:
        a = self.apuestas
        jugado = sum(x.combinada.monto for x in a)
        ganancia = sum(x.resultado for x in a)
        rachas = _rachas([x.gano for x in a])
        pico, caida = self.bankroll_inicial, 0.0
        for x in a:
            pico = max(pico, x.bankroll)
            caida = max(caida, (pico - x.bankroll) / pico if pico else 0)
        clv = [v for _, _, v in self.piernas if v is not None]
        return {
            "combinadas": len(a),
            "acertadas": sum(x.gano for x in a),
            "acierto": sum(x.gano for x in a) / len(a) if a else 0,
            "acierto_esperado": sum(x.combinada.prob for x in a) / len(a) if a else 0,
            "cuota_media": sum(x.combinada.cuota for x in a) / len(a) if a else 0,
            "jugado": jugado,
            "ganancia": ganancia,
            "roi": ganancia / jugado if jugado else 0,
            "bankroll_final": a[-1].bankroll if a else self.bankroll_inicial,
            "caida_maxima": caida,
            "racha_ganadora": rachas[0],
            "racha_perdedora": rachas[1],
            "piernas": len(self.piernas),
            "acierto_piernas": sum(ok for _, ok, _ in self.piernas) / len(self.piernas) if self.piernas else 0,
            "clv_medio": sum(clv) / len(clv) if clv else None,
            "clv_positivo": sum(v > 0 for v in clv) / len(clv) if clv else None,
        }

    def texto(self) -> str:
        r = self.resumen()
        m = lambda x: f"${x:,.0f}".replace(",", ".")
        l = [
            f"Semanas {self.semanas} (sin apuesta: {self.semanas_sin_apuesta}) | combinadas {r['combinadas']} | "
            f"cuota media {r['cuota_media']:.2f}",
            f"Acierto combinadas: {r['acierto']:.1%} (el modelo esperaba {r['acierto_esperado']:.1%}) | "
            f"acierto piernas: {r['acierto_piernas']:.1%}",
            f"Jugado {m(r['jugado'])} | ganancia {m(r['ganancia'])} | ROI {r['roi']:+.1%} | "
            f"bankroll {m(self.bankroll_inicial)} -> {m(r['bankroll_final'])} | caída máx {r['caida_maxima']:.0%}",
            f"Rachas: mejor {r['racha_ganadora']} seguidas ganadas | peor {r['racha_perdedora']} seguidas perdidas",
        ]
        if r["clv_medio"] is not None:
            l.append(f"CLV (cuota tomada vs cierre): medio {r['clv_medio']:+.1%}, positivo en {r['clv_positivo']:.0%} de las piernas")
        l += ["", "Calibración de piernas (¿el % que dice el modelo se cumple?):"]
        for nombre, (n, esp, real) in self.calibracion().items():
            l.append(f"  {nombre}: {n:4d} piernas | modelo {esp:.0%} | real {real:.0%} | {'OK' if abs(esp - real) < .05 else 'DESCALIBRADO'}")
        l += ["", "Por mercado:"]
        for nombre, (n, acierto, roi) in self.por_mercado().items():
            l.append(f"  {nombre:<22} {n:4d} piernas | acierto {acierto:.0%} | ROI si fuera simple {roi:+.1%}")
        l += ["", "Por liga (combinadas con al menos una pierna de la liga):"]
        for nombre, (n, acierto) in self.por_liga().items():
            l.append(f"  {nombre:<5} {n:4d} | acierto {acierto:.0%}")
        return "\n".join(l)

    def calibracion(self) -> dict:
        tramos = defaultdict(list)
        for p, ok, _ in self.piernas:
            t = min(int(p.prob * 10), 9) * 10
            tramos[f"{t}-{t + 10}%"].append((p.prob, ok))
        return {k: (len(v), sum(x for x, _ in v) / len(v), sum(o for _, o in v) / len(v))
                for k, v in sorted(tramos.items())}

    def por_mercado(self) -> dict:
        g = defaultdict(list)
        for p, ok, _ in self.piernas:
            c = p.cuota
            nombre = c.mercado + (" " + c.seleccion if c.mercado != "goles" else f" {c.seleccion} 2.5")
            if c.equipo == "estimada":
                nombre += " (est.)"
            g[nombre].append((ok, c.cuota))
        return {k: (len(v), sum(o for o, _ in v) / len(v), sum((q - 1) if o else -1 for o, q in v) / len(v))
                for k, v in sorted(g.items())}

    def por_liga(self) -> dict:
        g = defaultdict(list)
        for a in self.apuestas:
            for liga in {p.cuota.fecha.split("|")[-1] for p in a.combinada.piernas}:
                g[liga].append(a.gano)
        return {k: (len(v), sum(v) / len(v)) for k, v in sorted(g.items())}

    def guardar_csv(self, ruta: str | Path) -> None:
        with open(ruta, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["semana", "cuota", "prob", "monto", "gano", "resultado", "bankroll", "piernas"])
            for a in self.apuestas:
                c = a.combinada
                w.writerow([a.semana, f"{c.cuota:.2f}", f"{c.prob:.3f}", c.monto, int(a.gano),
                            f"{a.resultado:.0f}", f"{a.bankroll:.0f}",
                            " + ".join(f"{p.cuota.partido}: {p.cuota.nombre()} @{p.cuota.cuota:.2f}"
                                       for p in c.piernas)])


def _rachas(serie: list[bool]) -> tuple[int, int]:
    mejor = peor = act_g = act_p = 0
    for g in serie:
        act_g, act_p = (act_g + 1, 0) if g else (0, act_p + 1)
        mejor, peor = max(mejor, act_g), max(peor, act_p)
    return mejor, peor


def _lunes(iso: str) -> str:
    d = date.fromisoformat(iso)
    return (d - timedelta(days=d.weekday())).isoformat()


def correr(partidos: list[Partido], cfg: ConfigApuestas, desde: str = "", hasta: str = "") -> Informe:
    ligas: dict[str, Estadisticas] = {}
    semanas = defaultdict(list)
    for p in partidos:
        semanas[_lunes(p.fecha)].append(p)
    inf = Informe(cfg, bankroll_inicial=cfg.bankroll)
    bankroll = cfg.bankroll

    for semana in sorted(semanas):
        jugados = semanas[semana]
        if (not desde or semana >= desde) and (not hasta or semana <= hasta) and bankroll > 0:
            inf.semanas += 1
            piernas, partido_de = [], {}
            for p in jugados:
                est = ligas.get(p.liga)
                if not est or "goles" not in p.valores:
                    continue
                cuotas = cuotas_de(p, cfg)
                for c in cuotas:
                    c.fecha = f"{p.fecha}|{p.liga}"  # para agrupar por liga en el informe
                    partido_de[id(c)] = p
                ps, _ = evaluar(cuotas, est, cfg)
                piernas += ps
            elegidas, _, _ = combinar(piernas, cfg, bankroll)
            elegidas = [c for c in elegidas if c.monto > 0]
            if not elegidas:
                inf.semanas_sin_apuesta += 1
            for comb in elegidas:
                aciertos = []
                for pierna in comb.piernas:
                    p = partido_de[id(pierna.cuota)]
                    ok = acierta(pierna.cuota, p)
                    k = _clave_cierre(pierna.cuota)
                    clv = pierna.cuota.cuota / p.cierre[k] - 1 if k and k in p.cierre else None
                    inf.piernas.append((pierna, ok, clv))
                    aciertos.append(ok)
                gano = all(aciertos)
                res = comb.monto * (comb.cuota - 1) if gano else -comb.monto
                bankroll += res
                inf.apuestas.append(Apuesta(semana, comb, gano, res, bankroll))
        for p in jugados:  # recién ahora se conocen los resultados de la semana
            if p.liga not in ligas:
                ligas[p.liga] = Estadisticas((), cfg.metodo, cfg.peso_liga, cfg.ultimos_partidos,
                                             cfg.forma_partidos, cfg.peso_forma)
            ligas[p.liga].agregar(p)
    return inf


def aplicar_cambios(cfg: ConfigApuestas, cambios: list[str]) -> ConfigApuestas:
    tipos = {f.name: f.type for f in fields(ConfigApuestas)}
    for cambio in cambios:
        clave, valor = cambio.split("=", 1)
        if clave not in tipos:
            raise SystemExit(f"Parámetro desconocido: {clave}")
        actual = getattr(cfg, clave)
        setattr(cfg, clave, type(actual)(valor) if not isinstance(actual, str) else valor)
    return cfg


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Backtest del criterio de combinadas")
    ap.add_argument("--historial", nargs="+", required=True)
    ap.add_argument("--config", default="config_apuestas.json")
    ap.add_argument("--desde", default="", help="primera semana a apostar (yyyy-mm-dd)")
    ap.add_argument("--hasta", default="")
    ap.add_argument("--set", action="append", default=[], metavar="clave=valor")
    ap.add_argument("--csv", help="guarda el detalle de cada combinada")
    a = ap.parse_args(argv)
    cfg = aplicar_cambios(cfg_mod.cargar(a.config), a.set)
    inf = correr(leer_historial(*a.historial), cfg, a.desde, a.hasta)
    print(inf.texto())
    if a.csv:
        inf.guardar_csv(a.csv)


if __name__ == "__main__":
    main()
