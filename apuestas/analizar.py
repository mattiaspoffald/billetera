"""Uso:
    python -m apuestas.analizar --historial apuestas/ejemplo/historial.csv --cuotas apuestas/ejemplo/cuotas.csv
"""
from __future__ import annotations

import argparse

from . import config as cfg_mod
from .combinador import Resultado, armar, leer_cuotas
from .estadisticas import Estadisticas, leer_historial


def _monto(x: float, moneda: str) -> str:
    return f"${x:,.0f}".replace(",", ".") + (f" {moneda}" if moneda != "CLP" else "")


def reporte(res: Resultado, cfg) -> str:
    lineas = [
        f"Bankroll {_monto(cfg.bankroll, cfg.moneda)} | combinadas de {cfg.min_selecciones}-"
        f"{cfg.max_selecciones} partidos, cuota {cfg.cuota_total_min}-{cfg.cuota_total_max} | "
        f"método '{cfg.metodo}', forma {cfg.forma_partidos}p al {cfg.peso_forma:.0%}, "
        f"confianza modelo {cfg.confianza_modelo:.0%}, prioridad {cfg.prioridad}",
        f"Piernas con valor: {len(res.piernas)} | descartadas: {len(res.descartadas)} | "
        f"combinadas en rango con valor: {res.total_combinaciones_en_rango}",
        "",
    ]
    if not res.combinadas:
        lineas.append("❌ Hoy no hay combinada que cumpla tu criterio. No apostar también es una decisión.")
    for n, c in enumerate(res.combinadas, 1):
        lineas.append(f"═══ Combinada {n}: cuota {c.cuota:.2f} | prob. {c.prob:.0%} | "
                      f"edge {c.edge:+.1%} | monto {_monto(c.monto, cfg.moneda)} ═══")
        for p in c.piernas:
            lineas.append(f"  • {p.cuota.partido}: {p.cuota.nombre()} @ {p.cuota.cuota:.2f}  "
                          f"(modelo {p.prob_modelo:.0%} / casa {p.prob_casa:.0%} -> {p.prob:.0%}, "
                          f"edge {p.edge:+.1%})")
            for d in p.desgloses:
                lineas.append(f"      {d.texto()}")
        ganancia = c.monto * (c.cuota - 1)
        lineas.append(f"  Si gana: +{_monto(ganancia, cfg.moneda)} | si pierde: -{_monto(c.monto, cfg.moneda)}")
        lineas.append("")
    for a in res.avisos:
        lineas.append(f"⚠️  {a}")
    if res.descartadas:
        lineas.append("Descartadas:")
        for c, motivo in res.descartadas:
            lineas.append(f"  - {c.partido}: {c.nombre() if c.mercado else c.seleccion} @ {c.cuota:.2f} -> {motivo}")
    return "\n".join(lineas)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Busca combinadas con valor a partir de cuotas de Coolbet")
    ap.add_argument("--historial", required=True, help="CSV de partidos jugados (con tiros y tiros al arco)")
    ap.add_argument("--cuotas", required=True, help="CSV con las cuotas de Coolbet")
    ap.add_argument("--config", default="config_apuestas.json")
    ap.add_argument("--bankroll", type=float, help="sobrescribe el bankroll del config")
    a = ap.parse_args(argv)

    cfg = cfg_mod.cargar(a.config)
    if a.bankroll:
        cfg.bankroll = a.bankroll
    est = Estadisticas(leer_historial(a.historial), cfg.metodo, cfg.peso_liga, cfg.ultimos_partidos,
                       cfg.forma_partidos, cfg.peso_forma)
    print(reporte(armar(leer_cuotas(a.cuotas), est, cfg), cfg))


if __name__ == "__main__":
    main()
