"""Simula un día SIN SEÑAL: todo se envía entre 12:00 y 17:00 y llega de golpe a las 18:05,
desordenado (textos primero, fotos después), con una foto repetida, un mensaje duplicado,
una falla de la IA y un gasto anotado dos veces (texto + foto).

No usa la API real (usa un extractor falso), así que corre sin costo:
    python simular.py
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw

from gastos import config as cfg
from gastos import reportes
from gastos.extractor import DatosBoleta, ExtractorFalso
from gastos.procesador import Mensaje, Procesador, Respuesta

DEMO = Path(__file__).parent / "demo"
DIA = datetime(2026, 12, 3)


def hora(h: int, m: int, s: int = 0) -> datetime:
    return DIA.replace(hour=h, minute=m, second=s)


def boleta_falsa(ruta: Path, lineas: list[str]) -> Path:
    img = Image.new("RGB", (1200, 2000), "white")
    d = ImageDraw.Draw(img)
    for i, linea in enumerate(lineas):
        d.text((80, 100 + i * 60), linea, fill="black")
    img.save(ruta, quality=90)
    return ruta


def preparar() -> tuple[Procesador, dict[str, Path]]:
    shutil.rmtree(DEMO, ignore_errors=True)
    (DEMO / "entrantes").mkdir(parents=True)
    conf = json.loads((Path(__file__).parent / "config.json").read_text(encoding="utf-8"))
    conf["tarjetas"] = [
        {"alias": "visa", "banco": "Banco X", "tipo": "credito", "ultimos4": "1234"},
        {"alias": "master", "banco": "Banco Y", "tipo": "credito", "ultimos4": "5678"},
        {"alias": "debito", "banco": "Banco Z", "tipo": "debito", "ultimos4": "9012"},
    ]
    conf["rutas"] = {"base_datos": "gastos.db", "fotos_entrantes": "entrantes", "respaldo": "Gastos"}
    (DEMO / "config.json").write_text(json.dumps(conf, indent=2), encoding="utf-8")
    config = cfg.cargar(DEMO / "config.json")

    e = DEMO / "entrantes"
    fotos = {
        "jumbo": boleta_falsa(e / "jumbo.jpg", ["JUMBO", "03/12/2026", "TOTAL $12.500", "VISA ****1234"]),
        "copec": boleta_falsa(e / "copec.jpg", ["COPEC", "03/12/2026", "TOTAL $35.000", "MASTER ****5678"]),
        "resto": boleta_falsa(e / "resto.jpg", ["RESTAURANT EL PUERTO", "03/12/2026", "TOTAL $18.500"]),
        "farmacia": boleta_falsa(e / "farmacia.jpg", ["CRUZ VERDE", "03/12/2026", "TOTAL $8.990", "DEBITO ****9012"]),
    }
    fotos["jumbo_otra_vez"] = e / "jumbo_reenviada.jpg"
    shutil.copy(fotos["jumbo"], fotos["jumbo_otra_vez"])  # mismos bytes = misma foto

    d = lambda **k: DatosBoleta(es_boleta=True, **k)  # noqa: E731
    extractor = ExtractorFalso(
        respuestas={
            "jumbo.jpg": d(fecha="2026-12-03", comercio="Jumbo", monto_total=12500,
                           medio_pago="credito", ultimos4="1234", categoria="supermercado"),
            "copec.jpg": d(fecha="2026-12-03", comercio="Copec", monto_total=35000,
                           medio_pago="credito", ultimos4="5678", categoria="combustible"),
            "resto.jpg": d(fecha="2026-12-03", comercio="Restaurant El Puerto", monto_total=18500,
                           medio_pago="desconocido", ultimos4=None, categoria="restaurante"),
            "farmacia.jpg": d(fecha="2026-12-03", comercio="Cruz Verde", monto_total=8990,
                              medio_pago="debito", ultimos4="9012", categoria="salud"),
        },
        fallar_veces={"copec.jpg": 1},  # la primera vez la IA "no responde"
    )
    return Procesador(config, extractor), fotos


def mostrar(titulo: str, respuestas: list[Respuesta]) -> None:
    print(f"\n━━ {titulo} " + "━" * max(0, 60 - len(titulo)))
    if not respuestas:
        print("   (el bot no responde nada todavía)")
    for r in respuestas:
        print("🤖 " + r.texto.replace("\n", "\n   "))
        if r.botones:
            print("   " + "  ".join(f"[ {b} ]" for b in r.botones))


def main() -> None:
    p, f = preparar()

    # (id, tipo, enviado_en, recibido_en, texto, foto)
    lote = [
        ("t1", "texto",  hora(12, 40), hora(18, 5, 0),  "estacionamiento 2 mil pat", None),
        ("t2", "texto",  hora(13, 16), hora(18, 5, 1),  "pat", None),   # para la foto de Copec
        ("t3", "texto",  hora(14, 0),  hora(18, 5, 2),  "taxi 7500 efectivo per", None),
        ("t4", "texto",  hora(15, 30), hora(18, 5, 3),  "almuerzo cliente 18.500 efectivo pat", None),
        ("t3", "texto",  hora(14, 0),  hora(18, 5, 4),  "taxi 7500 efectivo per", None),  # duplicado
        ("f4", "imagen", hora(16, 0),  hora(18, 6, 10), None, "farmacia"),
        ("f2", "imagen", hora(13, 15), hora(18, 6, 40), None, "copec"),
        ("f1", "imagen", hora(12, 10), hora(18, 7, 5),  "pat", "jumbo"),
        ("f3", "imagen", hora(15, 31), hora(18, 7, 30), None, "resto"),
        ("f5", "imagen", hora(17, 0),  hora(18, 8, 0),  "pat", "jumbo_otra_vez"),
    ]
    print("📵 Sin señal de 12:00 a 17:00. A las 18:05 vuelve la señal y llega todo DESORDENADO:")
    for mid, tipo, env, rec, texto, foto in lote:
        nuevo = p.recibir(Mensaje(mid, tipo, env, rec, texto, str(f[foto]) if foto else None))
        que = f"📷 {foto}" if foto else f"💬 \"{texto}\""
        marca = "" if nuevo else "   ← repetido, ignorado"
        print(f"   llega {rec:%H:%M:%S}  (enviado {env:%H:%M})  {que}{marca}")

    mostrar("18:07 · aún llegan fotos → el bot espera", p.procesar(hora(18, 7, 40)))
    mostrar("18:10 · terminó de llegar → procesa por hora de ENVÍO", p.procesar(hora(18, 10, 30)))

    print("\n👆 Tocas los botones:  'Es el mismo, unir' (sobre el restaurant)  y  'Personal' (farmacia)")
    p.recibir(Mensaje("b1", "texto", hora(18, 12), hora(18, 12), "Es el mismo, unir", responde_a="f3"))
    p.recibir(Mensaje("b2", "texto", hora(18, 12, 30), hora(18, 12, 30), "Personal", responde_a="f4"))
    mostrar("18:15 · respuestas + reintento de Copec", p.procesar(hora(18, 15)))

    print("\n" + reportes.resumen_mes(p.con, 2026, 12))
    print("\n🗂  Planilla del mes:")
    for g in reportes.gastos_del_mes(p.con, 2026, 12):
        print(f"   {g['fecha']}  {(g['clasificacion'] or '¿?'):<9} {(g['comercio'] or g['descripcion'])[:22]:<22}"
              f" {g['monto']:>7,}  {g['medio'] or '':<9} {'📷' if g['con_boleta'] else '✍️ '}".replace(",", "."))
    csv = reportes.exportar_csv(p.con, 2026, 12, DEMO / "gastos_2026-12.csv")
    print(f"\n📄 CSV para Sheets/Excel: {csv}")
    print("\n📁 Respaldo de fotos:")
    for ruta in sorted((DEMO / "Gastos").rglob("*")):
        nivel = len(ruta.relative_to(DEMO / "Gastos").parts)
        print("   " + "   " * (nivel - 1) + ("📄 " if ruta.is_file() else "📁 ") + ruta.name)
    print(f"\n(Llamadas a la IA: {p.extractor.llamadas} — la foto repetida no se envió)")


if __name__ == "__main__":
    main()
