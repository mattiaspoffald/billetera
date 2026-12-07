"""Descarga historiales de liga de football-data.co.uk con caché.

Temporadas pasadas se bajan UNA vez (no cambian). La temporada en curso se renueva
solo si el archivo tiene más de `max_horas`. Así no se repite trabajo ni consultas.

    python -m apuestas.datos_futbol --ligas SP1 E0 I1 D1 --temporadas 2425 2526 2627
"""
from __future__ import annotations

import argparse
import time
import urllib.request
from pathlib import Path

URL = "https://www.football-data.co.uk/mmz4281/{temporada}/{liga}.csv"
LIGAS = {"SP1": "España", "SP2": "España 2", "E0": "Inglaterra", "E1": "Inglaterra 2", "I1": "Italia",
         "D1": "Alemania", "F1": "Francia", "N1": "Países Bajos", "P1": "Portugal", "B1": "Bélgica",
         "T1": "Turquía", "SC0": "Escocia"}


def descargar(ligas, temporadas, carpeta="datos/historial", en_curso="", max_horas=12) -> list[Path]:
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    en_curso = en_curso or max(temporadas)
    rutas = []
    for t in temporadas:
        for liga in ligas:
            ruta = carpeta / f"{liga}_{t}.csv"
            fresco = ruta.exists() and ruta.stat().st_size > 0 and (
                t != en_curso or time.time() - ruta.stat().st_mtime < max_horas * 3600)
            if not fresco:
                with urllib.request.urlopen(URL.format(temporada=t, liga=liga), timeout=60) as r:
                    ruta.write_bytes(r.read())
                print(f"descargado {ruta}")
            rutas.append(ruta)
    return rutas


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--ligas", nargs="+", default=["SP1", "E0", "I1", "D1"])
    ap.add_argument("--temporadas", nargs="+", default=["2324", "2425", "2526", "2627"])
    ap.add_argument("--carpeta", default="datos/historial")
    ap.add_argument("--max-horas", type=float, default=12)
    a = ap.parse_args(argv)
    descargar(a.ligas, a.temporadas, a.carpeta, max_horas=a.max_horas)


if __name__ == "__main__":
    main()
