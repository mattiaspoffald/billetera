from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from PIL import Image

from gastos import db
from gastos.config import Config, Tarjeta
from gastos.extractor import DatosBoleta, ExtractorFalso
from gastos.parser import analizar
from gastos.procesador import Mensaje, Procesador

JUEVES = datetime(2026, 12, 3, 12, 0)


@pytest.fixture
def config(tmp_path):
    return Config(
        moneda="CLP",
        clasificaciones={"patronic": ["patronic", "pat", "empresa"], "personal": ["personal", "per"]},
        respaldar_fotos_de=["patronic"],
        tarjetas=[Tarjeta("visa", "X", "credito", "1234"), Tarjeta("debito", "Z", "debito", "9012")],
        categorias={"transporte": ["taxi"], "otros": []},
        espera_lote_segundos=120,
        respaldo=tmp_path / "Gastos",
    )


def foto(tmp_path, nombre, color="white"):
    ruta = tmp_path / nombre
    Image.new("RGB", (50, 80), color).save(ruta)
    return str(ruta)


def boleta(monto, comercio="Jumbo", ultimos4="1234"):
    return DatosBoleta(es_boleta=True, fecha="2026-12-03", comercio=comercio, monto_total=monto,
                       medio_pago="credito", ultimos4=ultimos4, categoria="otros")


def proc(config, respuestas, fallar=None):
    return Procesador(config, ExtractorFalso(respuestas, fallar), db.conectar(":memory:"))


def gastos(p):
    return p.con.execute("SELECT * FROM gastos WHERE estado!='fusionado' ORDER BY id").fetchall()


# ---------------------------------------------------------------- parser
@pytest.mark.parametrize("texto,monto", [
    ("taxi 7500", 7500), ("feria 18.500", 18500), ("estacionamiento 2 mil", 2000),
    ("almuerzo 18mil", 18000), ("super $12.000", 12000), ("cafe 3,5 lucas", 3500),
])
def test_montos(config, texto, monto):
    assert analizar(texto, JUEVES, config).monto == monto


@pytest.mark.parametrize("palabra,esperado", [
    ("hoy", date(2026, 12, 3)), ("ayer", date(2026, 12, 2)),
    ("lunes", date(2026, 11, 30)), ("28/11", date(2026, 11, 28)), ("28/12", date(2025, 12, 28)),
])
def test_fechas(config, palabra, esperado):
    assert analizar(f"taxi 7500 {palabra}", JUEVES, config).fecha == esperado


def test_texto_completo(config):
    a = analizar("Almuerzo cliente 18.500 efectivo PAT", JUEVES, config)
    assert (a.monto, a.medio, a.clasificacion, a.descripcion) == (18500, "efectivo", "patronic",
                                                                   "Almuerzo cliente")


def test_modificador(config):
    a = analizar("per visa", JUEVES, config)
    assert a.es_solo_modificador and a.clasificacion == "personal" and a.medio == "credito"


def test_boton_unir(config):
    assert analizar("Es el mismo, unir", JUEVES, config).comando == "unir"


# ------------------------------------------------------------ procesador
def test_mensaje_repetido_se_ignora(config):
    p = proc(config, {})
    m = Mensaje("x", "texto", JUEVES, JUEVES, "taxi 7500 per")
    assert p.recibir(m) is True
    assert p.recibir(m) is False


def test_espera_que_termine_el_lote(config):
    p = proc(config, {})
    p.recibir(Mensaje("t", "texto", JUEVES, JUEVES, "taxi 7500 per"))
    assert p.procesar(JUEVES + timedelta(seconds=30)) == []
    assert p.procesar(JUEVES + timedelta(minutes=3))
    assert gastos(p)[0]["clasificacion"] == "personal"


def test_pat_suelto_llega_antes_que_su_foto(config, tmp_path):
    p = proc(config, {"a.jpg": boleta(1000, "A"), "b.jpg": boleta(2000, "B")})
    llegada = JUEVES + timedelta(hours=5)
    # Orden de ENVÍO: foto A, "per", foto B, "pat".  Llegan al revés.
    p.recibir(Mensaje("pat", "texto", JUEVES + timedelta(minutes=3), llegada, "pat"))
    p.recibir(Mensaje("per", "texto", JUEVES + timedelta(minutes=1), llegada, "per"))
    p.recibir(Mensaje("fb", "imagen", JUEVES + timedelta(minutes=2), llegada, None, foto(tmp_path, "b.jpg")))
    p.recibir(Mensaje("fa", "imagen", JUEVES, llegada, None, foto(tmp_path, "a.jpg", "gray")))
    p.procesar(llegada + timedelta(minutes=3))
    por_comercio = {g["comercio"]: g["clasificacion"] for g in gastos(p)}
    assert por_comercio == {"A": "personal", "B": "patronic"}


def test_reintento_si_falla_la_ia(config, tmp_path):
    p = proc(config, {"a.jpg": boleta(1000)}, fallar={"a.jpg": 1})
    p.recibir(Mensaje("f", "imagen", JUEVES, JUEVES, "pat", foto(tmp_path, "a.jpg")))
    assert p.procesar(JUEVES + timedelta(minutes=3)) == []          # falla silenciosa
    assert gastos(p) == []
    assert p.procesar(JUEVES + timedelta(minutes=4)) == []          # aún no toca reintentar
    p.procesar(JUEVES + timedelta(minutes=6))                       # reintento OK
    assert gastos(p)[0]["monto"] == 1000


def test_foto_repetida_no_se_cobra_dos_veces(config, tmp_path):
    p = proc(config, {"a.jpg": boleta(1000)})
    ruta = foto(tmp_path, "a.jpg")
    p.recibir(Mensaje("f1", "imagen", JUEVES, JUEVES, "pat", ruta))
    p.recibir(Mensaje("f2", "imagen", JUEVES + timedelta(minutes=1), JUEVES, "pat", ruta))
    p.procesar(JUEVES + timedelta(minutes=5))
    assert len(gastos(p)) == 1 and p.extractor.llamadas == 1


def test_respaldo_ordenado_por_mes(config, tmp_path):
    p = proc(config, {"a.jpg": boleta(12500, "Jumbo")})
    p.recibir(Mensaje("f", "imagen", JUEVES, JUEVES, "pat", foto(tmp_path, "a.jpg")))
    p.procesar(JUEVES + timedelta(minutes=5))
    ruta = Path(gastos(p)[0]["respaldo_path"])
    assert ruta.relative_to(config.respaldo).as_posix() == \
        "Patronic/2026/12-Diciembre/2026-12-03_Jumbo_12500.jpg"
    assert ruta.exists()


def test_tarjeta_por_ultimos4(config, tmp_path):
    p = proc(config, {"a.jpg": boleta(1000, ultimos4="9012")})
    p.recibir(Mensaje("f", "imagen", JUEVES, JUEVES, "per", foto(tmp_path, "a.jpg")))
    p.procesar(JUEVES + timedelta(minutes=5))
    g = gastos(p)[0]
    assert (g["tarjeta"], g["medio"]) == ("debito", "debito")


def test_texto_y_foto_del_mismo_gasto_se_unen(config, tmp_path):
    p = proc(config, {"a.jpg": boleta(18500, "Resto", ultimos4=None)})
    p.recibir(Mensaje("t", "texto", JUEVES, JUEVES, "almuerzo 18500 pat"))
    p.recibir(Mensaje("f", "imagen", JUEVES + timedelta(minutes=1), JUEVES, None, foto(tmp_path, "a.jpg")))
    r = p.procesar(JUEVES + timedelta(minutes=5))
    assert any("Es el mismo, unir" in x.botones for x in r)
    p.recibir(Mensaje("b", "texto", JUEVES + timedelta(minutes=6), JUEVES + timedelta(minutes=6),
                      "Es el mismo, unir", responde_a="f"))
    p.procesar(JUEVES + timedelta(minutes=10))
    (g,) = gastos(p)
    assert (g["monto"], g["clasificacion"], g["con_boleta"], g["comercio"]) == (18500, "patronic", 1, "Resto")
    assert Path(g["respaldo_path"]).exists()


def test_correccion_mueve_el_respaldo(config, tmp_path):
    p = proc(config, {"a.jpg": boleta(1000)})
    p.recibir(Mensaje("f", "imagen", JUEVES, JUEVES, "pat", foto(tmp_path, "a.jpg")))
    p.procesar(JUEVES + timedelta(minutes=5))
    respaldo_viejo = Path(gastos(p)[0]["respaldo_path"])
    p.recibir(Mensaje("c", "texto", JUEVES + timedelta(minutes=6), JUEVES + timedelta(minutes=6),
                      "per", responde_a="f"))
    r = p.procesar(JUEVES + timedelta(minutes=10))
    g = gastos(p)[0]
    assert g["clasificacion"] == "personal" and not respaldo_viejo.exists()
    assert "Corregido" in r[0].texto
