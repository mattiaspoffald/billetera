"""Procesador central.

Flujo:
  1. recibir(mensaje)  -> lo guarda en la cola (si el ID ya existe, lo ignora).
  2. procesar(ahora)   -> cuando ya no llegan mensajes nuevos por un rato (lote),
                          procesa TODO lo pendiente ordenado por la hora en que TÚ
                          lo enviaste, no por la hora en que llegó.
  3. Si algo falla (sin internet, IA caída), el mensaje queda en la cola y se
     reintenta solo más tarde. Nunca se pierde.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from . import db, imagen, respaldo
from .config import Config
from .extractor import ErrorPermanente, ErrorTemporal, Extractor
from .parser import analizar, categoria_por_texto

ESPERA_MAX_MODIFICADOR = timedelta(minutes=30)


@dataclass
class Mensaje:
    id: str
    tipo: str                     # "imagen" | "texto"
    enviado_en: datetime
    recibido_en: datetime
    texto: str | None = None
    imagen_path: str | None = None
    responde_a: str | None = None


@dataclass
class Respuesta:
    texto: str
    botones: list[str] = field(default_factory=list)
    responde_a: str | None = None   # ID del mensaje al que el bot responde (citándolo)
    pregunta_gasto: int | None = None  # si es la pregunta "¿Patronic o Personal?" de un gasto


def pesos(monto: int | None) -> str:
    return "$?" if monto is None else "$" + f"{monto:,}".replace(",", ".")


class Procesador:
    def __init__(self, config: Config, extractor: Extractor, con: sqlite3.Connection | None = None):
        self.config = config
        self.extractor = extractor
        self.con = con or db.conectar(config.base_datos)
        self.botones_clasif = [c.capitalize() for c in config.clasificaciones]

    # ------------------------------------------------------------------ cola
    def recibir(self, m: Mensaje) -> bool:
        """Guarda el mensaje en la cola. Devuelve False si ya había llegado antes."""
        cur = self.con.execute(
            "INSERT OR IGNORE INTO mensajes (id, tipo, texto, imagen_path, responde_a, enviado_en, recibido_en)"
            " VALUES (?,?,?,?,?,?,?)",
            (m.id, m.tipo, m.texto, m.imagen_path, m.responde_a,
             m.enviado_en.isoformat(), m.recibido_en.isoformat()))
        self.con.commit()
        return cur.rowcount == 1

    def procesar(self, ahora: datetime) -> list[Respuesta]:
        en_cola = self.con.execute(
            "SELECT * FROM mensajes WHERE estado='en_cola' ORDER BY enviado_en, id").fetchall()
        if not en_cola:
            return []
        # Esperar a que termine de llegar el lote (las fotos suelen llegar después que los textos).
        ultimo = max(datetime.fromisoformat(r["recibido_en"]) for r in en_cola)
        if ahora - ultimo < timedelta(seconds=self.config.espera_lote_segundos):
            return []

        respuestas: list[Respuesta] = []
        procesados = 0
        for fila in en_cola:
            if fila["proximo_intento"] and datetime.fromisoformat(fila["proximo_intento"]) > ahora:
                continue
            m = Mensaje(fila["id"], fila["tipo"], datetime.fromisoformat(fila["enviado_en"]),
                        datetime.fromisoformat(fila["recibido_en"]), fila["texto"],
                        fila["imagen_path"], fila["responde_a"])
            try:
                if m.tipo == "imagen":
                    salida = self._procesar_imagen(m)
                else:
                    salida = self._procesar_texto(m, ahora)
            except ErrorTemporal as e:
                respuestas += self._reintentar_mas_tarde(fila, ahora, str(e))
                continue
            except ErrorPermanente as e:
                self._marcar(m.id, "error", str(e))
                respuestas.append(Respuesta(f"⚠️ No pude leer esta foto ({e}). "
                                            "Escribe el gasto a mano, ej: 'almuerzo 18500 efectivo pat'.",
                                            responde_a=m.id))
                continue
            if salida is None:  # modificador esperando su foto
                continue
            self._marcar(m.id, "procesado")
            procesados += 1
            respuestas += salida

        # Las preguntas van al final y solo si el gasto sigue pendiente
        # (un "pat" que venía más atrás en el mismo lote ya pudo haberlo clasificado).
        preguntas = [r for r in respuestas if r.pregunta_gasto]
        respuestas = [r for r in respuestas if not r.pregunta_gasto]
        for r in preguntas:
            if self._gasto(r.pregunta_gasto)["estado"] == "pendiente_clasificar":
                respuestas.append(r)

        if procesados >= 4:
            pendientes = self.con.execute(
                "SELECT COUNT(*) FROM gastos WHERE estado IN ('pendiente_clasificar','pendiente_union')"
            ).fetchone()[0]
            extra = ""
            if pendientes:
                extra = f" ({pendientes} pendiente{'s' if pendientes > 1 else ''} por responder)"
            respuestas.append(Respuesta(f"🔄 Sincronizados {procesados} mensajes{extra}."))
        return respuestas

    def _marcar(self, mensaje_id: str, estado: str, error: str | None = None) -> None:
        self.con.execute("UPDATE mensajes SET estado=?, error=? WHERE id=?", (estado, error, mensaje_id))
        self.con.commit()

    def _reintentar_mas_tarde(self, fila: sqlite3.Row, ahora: datetime, error: str) -> list[Respuesta]:
        intentos = fila["intentos"] + 1
        if intentos >= self.config.max_intentos:
            self.con.execute("UPDATE mensajes SET estado='error', intentos=?, error=? WHERE id=?",
                             (intentos, error, fila["id"]))
            self.con.commit()
            return [Respuesta("⚠️ No pude procesar este mensaje después de varios intentos. "
                              "Quedó guardado; revísalo en el calce.", responde_a=fila["id"])]
        espera = timedelta(minutes=min(2 ** intentos, 60))  # 2, 4, 8, ... hasta 60 min
        self.con.execute("UPDATE mensajes SET intentos=?, proximo_intento=?, error=? WHERE id=?",
                         (intentos, (ahora + espera).isoformat(), error, fila["id"]))
        self.con.commit()
        return []  # silencioso: no molestar por fallas que se arreglan solas

    # ---------------------------------------------------------------- imagen
    def _procesar_imagen(self, m: Mensaje) -> list[Respuesta]:
        ruta = Path(m.imagen_path)
        hash_ = imagen.hash_archivo(ruta)
        repetida = self.con.execute(
            "SELECT id FROM gastos WHERE foto_hash=? AND estado!='fusionado'", (hash_,)).fetchone()
        if repetida:
            return [Respuesta("ℹ️ Esta foto ya estaba registrada, no la anoto de nuevo.", responde_a=m.id)]

        datos, uso = self.extractor.leer_boleta(ruta, m.enviado_en)
        if not datos.es_boleta:
            return [Respuesta("🤔 No parece una boleta. Si es un gasto, escríbelo: "
                              "'almuerzo 18500 efectivo pat'.", responde_a=m.id)]

        pie = analizar(m.texto, m.enviado_en, self.config)
        fecha = self._fecha_boleta(datos.fecha, m.enviado_en.date())
        tarjeta = (self.config.tarjeta_por_alias(pie.tarjeta)
                   or self.config.tarjeta_por_ultimos4(datos.ultimos4))
        medio = pie.medio or (tarjeta.tipo if tarjeta else None)
        if medio is None and datos.medio_pago != "desconocido":
            medio = datos.medio_pago

        gasto_id = self._insertar_gasto(
            mensaje_id=m.id, fecha=fecha, comercio=datos.comercio, descripcion=pie.descripcion,
            monto=datos.monto_total, medio=medio, tarjeta=tarjeta.alias if tarjeta else None,
            ultimos4=datos.ultimos4, categoria=datos.categoria, clasificacion=pie.clasificacion,
            con_boleta=1, foto_original=str(ruta), foto_hash=hash_,
            tokens_entrada=uso.tokens_entrada, tokens_salida=uso.tokens_salida)
        return self._despues_de_crear(gasto_id, m.id)

    @staticmethod
    def _fecha_boleta(texto: str | None, enviado: date) -> date:
        try:
            f = date.fromisoformat(texto) if texto else None
        except ValueError:
            f = None
        # Fecha ilegible o absurda (futuro / muy antigua) -> usar la fecha de envío
        if f is None or f > enviado + timedelta(days=1) or f < enviado - timedelta(days=400):
            return enviado
        return f

    # ----------------------------------------------------------------- texto
    def _procesar_texto(self, m: Mensaje, ahora: datetime) -> list[Respuesta] | None:
        a = analizar(m.texto, m.enviado_en, self.config)

        if a.comando:
            return self._resolver_union(m, a.comando)

        if a.es_gasto:
            tarjeta = self.config.tarjeta_por_alias(a.tarjeta)
            gasto_id = self._insertar_gasto(
                mensaje_id=m.id, fecha=a.fecha or m.enviado_en.date(), comercio=None,
                descripcion=a.descripcion or "Gasto", monto=a.monto,
                medio=a.medio or "efectivo", tarjeta=tarjeta.alias if tarjeta else None,
                ultimos4=tarjeta.ultimos4 if tarjeta else None,
                categoria=categoria_por_texto(a.descripcion, self.config),
                clasificacion=a.clasificacion, con_boleta=0)
            return self._despues_de_crear(gasto_id, m.id)

        if a.es_solo_modificador:
            objetivo = self._buscar_objetivo(m)
            if objetivo is None:
                if ahora - m.recibido_en < ESPERA_MAX_MODIFICADOR:
                    return None  # la foto todavía puede venir en camino: esperar
                return [Respuesta("🤔 No encontré a qué gasto aplicar esto. "
                                  "Responde citando la foto (desliza el mensaje hacia la derecha).",
                                  responde_a=m.id)]
            return self._aplicar_modificador(objetivo, a, m.id)

        return [Respuesta("No entendí 🙈. Ejemplos:\n• foto + 'pat'\n"
                          "• 'almuerzo 18500 efectivo per'\n• 'taxi 7500 visa ayer pat'",
                          responde_a=m.id)]

    def _buscar_objetivo(self, m: Mensaje) -> sqlite3.Row | None:
        # 1) Respuesta citada: exacto.
        if m.responde_a:
            fila = self.con.execute(
                "SELECT * FROM gastos WHERE mensaje_id=?", (m.responde_a,)).fetchone()
            if fila and fila["estado"] == "fusionado":
                fila = self._gasto(fila["duplicado_de"])
            if fila:
                return fila
        # 2) La foto pendiente enviada justo ANTES de este texto (según hora de envío).
        desde = m.enviado_en - timedelta(minutes=self.config.ventana_clasificacion_minutos)
        fila = self.con.execute(
            "SELECT g.* FROM gastos g JOIN mensajes ms ON ms.id = g.mensaje_id "
            "WHERE g.clasificacion IS NULL AND g.estado != 'fusionado' "
            "AND ms.enviado_en <= ? AND ms.enviado_en >= ? "
            "ORDER BY ms.enviado_en DESC LIMIT 1",
            (m.enviado_en.isoformat(), desde.isoformat())).fetchone()
        if fila:
            return fila
        # 3) Si hay UN solo gasto pendiente en total, es ese.
        pendientes = self.con.execute(
            "SELECT * FROM gastos WHERE clasificacion IS NULL AND estado != 'fusionado'").fetchall()
        return pendientes[0] if len(pendientes) == 1 else None

    def _aplicar_modificador(self, g: sqlite3.Row, a, mensaje_id: str) -> list[Respuesta]:
        cambios = {}
        if a.clasificacion:
            cambios["clasificacion"] = a.clasificacion
        if a.tarjeta:
            t = self.config.tarjeta_por_alias(a.tarjeta)
            cambios.update(tarjeta=t.alias, medio=t.tipo, ultimos4=t.ultimos4)
        elif a.medio:
            cambios["medio"] = a.medio
        self._actualizar(g["id"], **cambios)

        g = self._gasto(g["id"])
        if g["estado"] == "pendiente_union":
            return []  # se terminará al resolver la unión
        if g["estado"] == "completo" and g["respaldo_path"] and "clasificacion" in cambios:
            Path(g["respaldo_path"]).unlink(missing_ok=True)  # corrección: mover el respaldo
            self._actualizar(g["id"], respaldo_path=None)
        if g["clasificacion"]:
            return self._finalizar(g["id"], g["mensaje_id"], corregido=g["estado"] == "completo")
        return []

    # ------------------------------------------------------------ duplicados
    def _buscar_duplicado(self, g: sqlite3.Row) -> sqlite3.Row | None:
        """Gasto del tipo opuesto (foto vs. texto) con mismo monto y fecha ±1 día."""
        if g["monto"] is None:
            return None
        f = date.fromisoformat(g["fecha"])
        return self.con.execute(
            "SELECT * FROM gastos WHERE id != ? AND con_boleta != ? AND monto = ? "
            "AND fecha BETWEEN ? AND ? AND estado IN ('completo','pendiente_clasificar') "
            "ORDER BY id LIMIT 1",
            (g["id"], g["con_boleta"], g["monto"],
             (f - timedelta(days=1)).isoformat(), (f + timedelta(days=1)).isoformat())).fetchone()

    def _resolver_union(self, m: Mensaje, comando: str) -> list[Respuesta]:
        g = None
        if m.responde_a:
            g = self.con.execute("SELECT * FROM gastos WHERE mensaje_id=? AND estado='pendiente_union'",
                                 (m.responde_a,)).fetchone()
        g = g or self.con.execute(
            "SELECT * FROM gastos WHERE estado='pendiente_union' ORDER BY id DESC LIMIT 1").fetchone()
        if g is None:
            return [Respuesta("No hay nada pendiente de unir 👍", responde_a=m.id)]

        if comando == "separar":
            self._actualizar(g["id"], duplicado_de=None,
                             estado="pendiente_clasificar" if not g["clasificacion"] else "completo")
            g = self._gasto(g["id"])
            if g["clasificacion"]:
                return self._finalizar(g["id"], g["mensaje_id"])
            return [self._pregunta(g)]

        # Unir: sobrevive el gasto anterior; la boleta aporta foto, comercio, fecha y tarjeta.
        viejo = self._gasto(g["duplicado_de"])
        boleta, texto = (g, viejo) if g["con_boleta"] else (viejo, g)
        sobrevive, sobra = viejo, g
        clasif = viejo["clasificacion"] or g["clasificacion"]
        self._actualizar(
            sobrevive["id"], fecha=boleta["fecha"], comercio=boleta["comercio"],
            descripcion=texto["descripcion"] or boleta["descripcion"],
            medio=boleta["medio"] or texto["medio"], tarjeta=boleta["tarjeta"] or texto["tarjeta"],
            ultimos4=boleta["ultimos4"] or texto["ultimos4"], categoria=boleta["categoria"],
            clasificacion=clasif, con_boleta=1, foto_original=boleta["foto_original"],
            foto_hash=boleta["foto_hash"],
            tokens_entrada=viejo["tokens_entrada"] + g["tokens_entrada"],
            tokens_salida=viejo["tokens_salida"] + g["tokens_salida"])
        self._actualizar(sobra["id"], estado="fusionado", duplicado_de=sobrevive["id"], foto_hash=None)
        if sobrevive["respaldo_path"]:  # se rehace el respaldo con la foto y el nombre nuevos
            Path(sobrevive["respaldo_path"]).unlink(missing_ok=True)
            self._actualizar(sobrevive["id"], respaldo_path=None)
        if clasif:
            salida = self._finalizar(sobrevive["id"], m.id)
            salida[0].texto = "🔗 Unidos. " + salida[0].texto
            return salida
        self._actualizar(sobrevive["id"], estado="pendiente_clasificar")
        return [Respuesta("🔗 Unidos.", responde_a=m.id), self._pregunta(self._gasto(sobrevive["id"]))]

    # ------------------------------------------------------------- comunes
    def _insertar_gasto(self, *, fecha: date, **campos) -> int:
        cur = self.con.execute(
            "INSERT INTO gastos (fecha, moneda, estado, creado_en, " + ", ".join(campos) + ")"
            " VALUES (?,?,?,?," + ",".join("?" * len(campos)) + ")",
            (fecha.isoformat(), self.config.moneda, "nuevo", datetime.now().isoformat(),
             *campos.values()))
        self.con.commit()
        return cur.lastrowid

    def _despues_de_crear(self, gasto_id: int, mensaje_id: str) -> list[Respuesta]:
        g = self._gasto(gasto_id)
        dup = self._buscar_duplicado(g)
        if dup:
            self._actualizar(gasto_id, estado="pendiente_union", duplicado_de=dup["id"])
            otro = dup["descripcion"] or dup["comercio"]
            return [Respuesta(
                f"🔁 {self._resumen(g)}\nParece el mismo gasto que \"{otro}\" "
                f"({pesos(dup['monto'])}, {date.fromisoformat(dup['fecha']):%d/%m}) que ya anotaste.",
                botones=["Es el mismo, unir", "Son distintos"], responde_a=mensaje_id)]
        if g["clasificacion"]:
            return self._finalizar(gasto_id, mensaje_id)
        self._actualizar(gasto_id, estado="pendiente_clasificar")
        return [self._pregunta(self._gasto(gasto_id))]

    def _finalizar(self, gasto_id: int, mensaje_id: str, corregido: bool = False) -> list[Respuesta]:
        g = self._gasto(gasto_id)
        cambios = {"estado": "completo"}
        linea_respaldo = ""
        if (g["con_boleta"] and g["foto_original"] and not g["respaldo_path"]
                and g["clasificacion"] in self.config.respaldar_fotos_de):
            destino = respaldo.guardar_foto(
                Path(g["foto_original"]), self.config.respaldo, g["clasificacion"],
                date.fromisoformat(g["fecha"]), g["comercio"] or g["descripcion"], g["monto"])
            cambios["respaldo_path"] = str(destino)
            linea_respaldo = f"\n📁 {destino.parent.relative_to(self.config.respaldo)}"
        self._actualizar(gasto_id, **cambios)
        g = self._gasto(gasto_id)
        verbo = "Corregido" if corregido else "Guardado"
        sin_boleta = "" if g["con_boleta"] else " (sin boleta)"
        return [Respuesta(f"✅ {verbo}{sin_boleta}: {self._resumen(g)} → "
                          f"{g['clasificacion'].capitalize()}{linea_respaldo}",
                          responde_a=g["mensaje_id"] or mensaje_id)]

    def _pregunta(self, g: sqlite3.Row) -> Respuesta:
        return Respuesta(f"🧾 {self._resumen(g)}\n¿De quién es este gasto?",
                         botones=self.botones_clasif, responde_a=g["mensaje_id"],
                         pregunta_gasto=g["id"])

    def _resumen(self, g: sqlite3.Row) -> str:
        partes = [g["comercio"] or g["descripcion"] or "Gasto", pesos(g["monto"]),
                  date.fromisoformat(g["fecha"]).strftime("%d/%m")]
        if g["tarjeta"]:
            partes.append(f"{g['tarjeta'].capitalize()} ****{g['ultimos4'] or ''}".rstrip("*"))
        elif g["medio"]:
            partes.append(g["medio"].capitalize())
        return " · ".join(partes)

    def _gasto(self, gasto_id: int) -> sqlite3.Row:
        return self.con.execute("SELECT * FROM gastos WHERE id=?", (gasto_id,)).fetchone()

    def _actualizar(self, gasto_id: int, **campos) -> None:
        if not campos:
            return
        self.con.execute("UPDATE gastos SET " + ", ".join(f"{k}=?" for k in campos) + " WHERE id=?",
                         (*campos.values(), gasto_id))
        self.con.commit()
