"""Preparación de la foto antes de mandarla a la IA (menos píxeles = menos tokens)."""
from __future__ import annotations

import hashlib
import io
from pathlib import Path

from PIL import Image, ImageOps


def preparar_para_ia(ruta: str | Path, lado_maximo: int = 1100) -> tuple[bytes, tuple[int, int]]:
    """Corrige la rotación del celular, achica el lado largo a `lado_maximo` y
    devuelve un JPEG. La foto ORIGINAL no se toca (es la que va al respaldo)."""
    with Image.open(ruta) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((lado_maximo, lado_maximo), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85, optimize=True)
        return buf.getvalue(), img.size


def tokens_estimados(ancho: int, alto: int) -> int:
    return round(ancho * alto / 750)


def hash_archivo(ruta: str | Path) -> str:
    return hashlib.sha256(Path(ruta).read_bytes()).hexdigest()
