"""Respaldo ordenado de fotos:  Gastos/Patronic/2026/12-Diciembre/2026-12-01_Jumbo_12500.jpg

Por ahora en una carpeta local; en la fase 2 la misma estructura se sube a Google Drive.
"""
from __future__ import annotations

import re
import shutil
from datetime import date
from pathlib import Path

from .parser import normalizar

MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio",
         "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]


def carpeta_mes(raiz: Path, clasificacion: str, fecha: date) -> Path:
    return raiz / clasificacion.capitalize() / f"{fecha.year}" / f"{fecha.month:02d}-{MESES[fecha.month - 1]}"


def nombre_archivo(fecha: date, comercio: str | None, monto: int | None, extension: str,
                   sin_boleta: bool = False) -> str:
    comercio_limpio = re.sub(r"[^a-z0-9]+", "-", normalizar(comercio or "gasto")).strip("-")[:30]
    partes = [fecha.isoformat(), comercio_limpio.title() or "Gasto", str(monto or 0)]
    if sin_boleta:
        partes.append("SIN-BOLETA")
    return "_".join(partes) + extension


def guardar_foto(origen: Path, raiz: Path, clasificacion: str, fecha: date,
                 comercio: str | None, monto: int | None) -> Path:
    destino_dir = carpeta_mes(raiz, clasificacion, fecha)
    destino_dir.mkdir(parents=True, exist_ok=True)
    extension = Path(origen).suffix.lower() or ".jpg"
    destino = destino_dir / nombre_archivo(fecha, comercio, monto, extension)
    n = 2
    while destino.exists():  # dos gastos iguales el mismo día
        destino = destino.with_name(f"{destino.stem.rsplit('__', 1)[0]}__{n}{extension}")
        n += 1
    shutil.copy2(origen, destino)
    return destino
