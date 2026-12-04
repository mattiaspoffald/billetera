"""Resumen del mes y exportación a CSV (se abre en Excel / Google Sheets)."""
from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

from .procesador import pesos

COLUMNAS = ["fecha", "clasificacion", "comercio", "descripcion", "monto", "medio", "tarjeta",
            "categoria", "con_boleta", "estado", "respaldo_path"]


def gastos_del_mes(con: sqlite3.Connection, anio: int, mes: int) -> list[sqlite3.Row]:
    return con.execute(
        "SELECT * FROM gastos WHERE estado != 'fusionado' AND substr(fecha,1,7)=? "
        "ORDER BY fecha, id", (f"{anio}-{mes:02d}",)).fetchall()


def resumen_mes(con: sqlite3.Connection, anio: int, mes: int) -> str:
    filas = gastos_del_mes(con, anio, mes)
    totales: dict[str, list[int]] = {}
    for g in filas:
        clave = (g["clasificacion"] or "pendiente").capitalize()
        totales.setdefault(clave, []).append(g["monto"] or 0)
    lineas = [f"📊 Gastos {mes:02d}/{anio}"]
    for clave, montos in sorted(totales.items()):
        lineas.append(f"  {clave:<11} {pesos(sum(montos)):>12}  ({len(montos)} gastos)")
    efectivo = [g["monto"] or 0 for g in filas if g["medio"] == "efectivo"]
    if efectivo:
        lineas.append(f"  💵 En efectivo: {pesos(sum(efectivo))} ({len(efectivo)} gastos)")
    sin_boleta = [g for g in filas if not g["con_boleta"] and g["clasificacion"] == "patronic"]
    if sin_boleta:
        lineas.append(f"  ⚠️ Patronic sin boleta: {len(sin_boleta)}")
    tokens = sum(g["tokens_entrada"] + g["tokens_salida"] for g in filas)
    lineas.append(f"  🤖 Tokens IA usados: {tokens:,}".replace(",", "."))
    return "\n".join(lineas)


def exportar_csv(con: sqlite3.Connection, anio: int, mes: int, destino: Path) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    with destino.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(COLUMNAS)
        for g in gastos_del_mes(con, anio, mes):
            w.writerow([g[c] for c in COLUMNAS])
    return destino
