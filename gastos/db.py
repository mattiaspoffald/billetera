"""Base de datos local (SQLite): la cola de mensajes y la tabla de gastos.

Todo mensaje se guarda PRIMERO en la cola y recién después se procesa,
así nada se pierde aunque falle la IA, Drive o el propio servidor.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS mensajes (
    id              TEXT PRIMARY KEY,      -- ID único de WhatsApp (evita duplicados)
    tipo            TEXT NOT NULL,         -- 'imagen' | 'texto'
    texto           TEXT,                  -- pie de foto o cuerpo del mensaje
    imagen_path     TEXT,
    responde_a      TEXT,                  -- ID del mensaje citado (respuesta citada)
    enviado_en      TEXT NOT NULL,         -- hora en que TÚ lo enviaste
    recibido_en     TEXT NOT NULL,         -- hora en que llegó al servidor
    estado          TEXT NOT NULL DEFAULT 'en_cola',  -- en_cola | procesado | error
    intentos        INTEGER NOT NULL DEFAULT 0,
    proximo_intento TEXT,
    error           TEXT
);

CREATE TABLE IF NOT EXISTS gastos (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    mensaje_id      TEXT UNIQUE,
    fecha           TEXT,                  -- fecha del gasto (boleta o envío)
    comercio        TEXT,
    descripcion     TEXT,
    monto           INTEGER,
    moneda          TEXT,
    medio           TEXT,                  -- credito | debito | efectivo | transferencia
    tarjeta         TEXT,                  -- alias de la tarjeta
    ultimos4        TEXT,
    categoria       TEXT,
    clasificacion   TEXT,                  -- patronic | personal | ... | NULL = pendiente
    estado          TEXT NOT NULL,         -- pendiente_clasificar | pendiente_union | completo | fusionado
    con_boleta      INTEGER NOT NULL DEFAULT 0,
    foto_original   TEXT,
    foto_hash       TEXT,
    respaldo_path   TEXT,
    duplicado_de    INTEGER,
    tokens_entrada  INTEGER DEFAULT 0,
    tokens_salida   INTEGER DEFAULT 0,
    creado_en       TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_mensajes_estado ON mensajes(estado, recibido_en);
CREATE INDEX IF NOT EXISTS idx_gastos_fecha ON gastos(fecha);
"""


def conectar(ruta: str | Path) -> sqlite3.Connection:
    ruta = Path(ruta)
    if str(ruta) != ":memory:":
        ruta.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(ruta)
    con.row_factory = sqlite3.Row
    con.executescript(ESQUEMA)
    return con
