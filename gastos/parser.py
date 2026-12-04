"""Lectura local (sin IA, gratis) de los textos que escribes.

Entiende cosas como:
    "pat"                          -> solo clasificación
    "pat visa"                     -> clasificación + tarjeta
    "almuerzo cliente 18500 efectivo pat"
    "taxi 7.500 ayer"   "estacionamiento 2 mil lunes"   "feria $12.000 debito 28/11"
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from .config import Config

MEDIOS = {
    "efectivo": ["efectivo", "efect", "efe", "cash"],
    "transferencia": ["transferencia", "transf", "transfer", "tef"],
    "debito": ["debito", "deb"],
    "credito": ["credito", "cred"],
}
COMANDOS = {  # incluye el texto exacto de los botones
    "unir": ["unir", "si", "mismo", "es el mismo", "es el mismo unir", "son el mismo"],
    "separar": ["distintos", "distinto", "no", "separar", "son distintos"],
}
DIAS = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]
PALABRAS_MIL = {"mil", "lucas", "luca", "k"}


def normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn").strip()


@dataclass
class Analisis:
    clasificacion: str | None = None
    tarjeta: str | None = None
    medio: str | None = None
    monto: int | None = None
    fecha: date | None = None
    fecha_explicita: bool = False
    descripcion: str = ""
    comando: str | None = None
    palabras: list[str] = field(default_factory=list)

    @property
    def es_solo_modificador(self) -> bool:
        """'pat', 'per visa', 'efectivo'... sin monto ni descripción."""
        return self.monto is None and not self.descripcion and bool(
            self.clasificacion or self.tarjeta or self.medio
        )

    @property
    def es_gasto(self) -> bool:
        return self.monto is not None


def _monto(token: str) -> int | None:
    t = token.replace("$", "")
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
        return int(t.replace(".", ""))
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)(mil|k|lucas?)", t)
    if m:
        return int(float(m.group(1).replace(",", ".")) * 1000)
    if re.fullmatch(r"\d+", t) and int(t) >= 50:
        return int(t)
    return None


def _fecha(token: str, base: date) -> date | None:
    if token == "hoy":
        return base
    if token == "ayer":
        return base - timedelta(days=1)
    if token == "anteayer":
        return base - timedelta(days=2)
    if token in DIAS:
        atras = (base.weekday() - DIAS.index(token)) % 7
        return base - timedelta(days=atras)
    m = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?", token)
    if m:
        d, mes = int(m.group(1)), int(m.group(2))
        anio = int(m.group(3)) if m.group(3) else base.year
        if anio < 100:
            anio += 2000
        try:
            f = date(anio, mes, d)
        except ValueError:
            return None
        if not m.group(3) and f > base:  # "28/12" escrito en enero = año anterior
            f = date(anio - 1, mes, d)
        return f
    return None


def analizar(texto: str | None, enviado_en: datetime, config: Config) -> Analisis:
    a = Analisis()
    if not texto:
        return a
    norm = normalizar(texto)

    frase = " ".join(re.sub(r"[^\w\s]", " ", norm).split())
    for cmd, variantes in COMANDOS.items():
        if frase in variantes:
            a.comando = cmd
            return a

    tokens = re.sub(r",(?!\d)", " ", norm).split()  # "3,5 lucas" conserva su coma
    alias_clasif = {v: k for k, vs in config.clasificaciones.items() for v in vs}
    alias_medio = {v: k for k, vs in MEDIOS.items() for v in vs}
    alias_tarjeta = {t.alias.lower(): t for t in config.tarjetas}
    resto: list[str] = []

    i = 0
    while i < len(tokens):
        tok = tokens[i]
        sig = tokens[i + 1] if i + 1 < len(tokens) else None
        if tok in alias_clasif and a.clasificacion is None:
            a.clasificacion = alias_clasif[tok]
        elif tok in alias_tarjeta and a.tarjeta is None:
            tarjeta = alias_tarjeta[tok]
            a.tarjeta = tarjeta.alias
            a.medio = a.medio or tarjeta.tipo
        elif tok in alias_medio and a.medio is None:
            a.medio = alias_medio[tok]
        elif a.monto is None and re.fullmatch(r"\$?\d+([.,]\d+)?", tok) and sig in PALABRAS_MIL:
            a.monto = int(float(tok.replace("$", "").replace(",", ".")) * 1000)
            i += 1
        elif a.monto is None and _monto(tok) is not None:
            a.monto = _monto(tok)
        elif a.fecha is None and _fecha(tok, enviado_en.date()) is not None:
            a.fecha = _fecha(tok, enviado_en.date())
            a.fecha_explicita = True
        elif tok not in {"de", "en", "el", "la", "con", "por", "y", "$"}:
            resto.append(tok)
        i += 1

    a.palabras = resto
    a.descripcion = " ".join(resto).capitalize()
    return a


def categoria_por_texto(texto: str, config: Config) -> str:
    norm = normalizar(texto)
    for categoria, claves in config.categorias.items():
        if any(re.search(rf"\b{re.escape(c)}\b", norm) for c in claves):
            return categoria
    return "otros"
