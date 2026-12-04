"""Prueba la lectura de boletas REALES con Claude Haiku y muestra tokens y costo.

    export ANTHROPIC_API_KEY=sk-ant-...
    python probar_foto.py boleta1.jpg boleta2.jpg
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

from gastos import config as cfg
from gastos import imagen
from gastos.extractor import ExtractorClaude
from gastos.procesador import pesos

PRECIO_ENTRADA = 0.10 / 1_000_000   # US$ por token, Claude Haiku 5.5
PRECIO_SALIDA = 0.50 / 1_000_000


def main(rutas: list[str]) -> None:
    if not rutas:
        sys.exit(__doc__)
    config = cfg.cargar(Path(__file__).parent / "config.json")
    ext = ExtractorClaude(list(config.categorias), config.modelo, config.esfuerzo, config.lado_maximo_px)
    total = 0.0
    for ruta in map(Path, rutas):
        _, (ancho, alto) = imagen.preparar_para_ia(ruta, config.lado_maximo_px)
        datos, uso = ext.leer_boleta(ruta, datetime.now())
        tarjeta = config.tarjeta_por_ultimos4(datos.ultimos4)
        costo = uso.tokens_entrada * PRECIO_ENTRADA + uso.tokens_salida * PRECIO_SALIDA
        total += costo
        print(f"\n📷 {ruta.name}  (enviada a la IA en {ancho}×{alto}px)")
        if not datos.es_boleta:
            print("   🤔 No parece una boleta")
        print(f"   Fecha:     {datos.fecha}")
        print(f"   Comercio:  {datos.comercio}")
        print(f"   Total:     {pesos(datos.monto_total)}")
        print(f"   Medio:     {datos.medio_pago}  ****{datos.ultimos4 or '----'}"
              + (f"  → tu tarjeta '{tarjeta.alias}'" if tarjeta else ""))
        print(f"   Categoría: {datos.categoria}")
        print(f"   Tokens:    {uso.tokens_entrada} entrada + {uso.tokens_salida} salida"
              f"  ≈ US${costo:.5f}")
    if len(rutas) > 1:
        n = len(rutas)
        print(f"\nPromedio por foto: US${total / n:.5f}  →  100 fotos/día ≈ "
              f"US${total / n * 3000:.2f} al mes")


if __name__ == "__main__":
    main(sys.argv[1:])
