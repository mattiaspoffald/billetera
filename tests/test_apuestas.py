import pytest

from apuestas.combinador import Cuota, armar
from apuestas.config import ConfigApuestas
from apuestas.estadisticas import Estadisticas, Partido
from apuestas.probabilidades import distribucion, prob_mas, probabilidad


def partido(l, v, gl, gv, tl=10, tv=10, al=4, av=4):
    return Partido("", l, v, {"goles": (gl, gv), "tiros": (tl, tv), "tiros_arco": (al, av)})


@pytest.fixture
def liga():
    # A: fuerte de local, mete 3 y tira 15; B, C, D parejos
    ps = [
        partido("A", "B", 3, 0, 15, 6, 7, 2), partido("A", "C", 3, 1, 15, 8, 7, 3),
        partido("A", "D", 3, 0, 15, 7, 7, 2), partido("B", "C", 1, 1, 10, 10, 4, 4),
        partido("C", "D", 1, 1, 10, 10, 4, 4), partido("D", "B", 1, 1, 10, 10, 4, 4),
        partido("B", "A", 1, 1, 9, 11, 3, 4), partido("C", "A", 1, 2, 9, 12, 3, 5),
    ]
    return Estadisticas(ps, metodo="media", peso_liga=0, ultimos_partidos=10)


def test_media_de_equipo_y_rival(liga):
    d = liga.esperado("tiros", "A", "B", "local")
    assert d.a_favor == 15                      # A tira 15 de local
    assert d.rival_en_contra == 12.5            # B de visita concedió 15 (vs A) y 10 (vs D)
    assert d.rival_n == 2
    assert d.esperado == pytest.approx((15 + 12.5) / 2)


def test_peso_liga_acerca_al_promedio(liga):
    liga.peso_liga = 4
    d = liga.esperado("goles", "A", "D", "local")
    assert d.liga < d.a_favor < 3               # 3 partidos metiendo 3 se ajustan hacia la liga


def test_metodo_fuerzas(liga):
    liga.metodo = "fuerzas"
    d = liga.esperado("goles", "A", "B", "local")
    assert d.esperado == pytest.approx(d.a_favor * d.rival_en_contra / d.liga)


def test_distribuciones_suman_uno():
    assert sum(distribucion(1.4, 1.0, 15)) == pytest.approx(1, abs=1e-9)
    assert sum(distribucion(12, 3.0, 70)) == pytest.approx(1, abs=1e-9)


def test_binomial_negativa_es_mas_prudente_en_mas_de():
    poisson = prob_mas(distribucion(12, 1.0, 70), 15.5)
    irregular = prob_mas(distribucion(12, 3.0, 70), 15.5)
    assert irregular > poisson                  # más colas: la línea alta es menos "segura" de fallar
    assert prob_mas(distribucion(12, 3.0, 70), 8.5) < prob_mas(distribucion(12, 1.0, 70), 8.5)


def test_1x2_suma_uno_y_favorito(liga):
    ps = [probabilidad(liga, "A", "B", "1x2", s)[0] for s in "1X2"]
    assert sum(ps) == pytest.approx(1, abs=1e-6)
    assert ps[0] > ps[2]
    assert probabilidad(liga, "A", "B", "doble", "1X")[0] == pytest.approx(ps[0] + ps[1], abs=1e-9)


def test_mercado_tiros_por_equipo_y_total(liga):
    p_local, usados = probabilidad(liga, "A", "B", "tiros", "mas", "local", 10.5)
    p_total, usados_total = probabilidad(liga, "A", "B", "tiros", "mas", "", 10.5)
    assert len(usados) == 1 and len(usados_total) == 2
    assert p_total > p_local
    menos, _ = probabilidad(liga, "A", "B", "tiros_arco", "menos", "local", 5.5)
    mas, _ = probabilidad(liga, "A", "B", "tiros_arco", "mas", "local", 5.5)
    assert menos + mas == pytest.approx(1, abs=1e-6)


def _cfg(**kw):
    base = dict(bankroll=100_000, confianza_modelo=1.0, prob_pierna_min=0.0, edge_pierna_min=0.0,
                cuota_pierna_min=1.0, cuota_pierna_max=10, peso_liga=0, redondeo_monto=1)
    base.update(kw)
    return ConfigApuestas(**base)



def test_combinadas_respetan_rango_y_no_repiten_partido(liga, monkeypatch):
    import apuestas.combinador as comb
    probs = {}
    monkeypatch.setattr(comb, "probabilidad", lambda est, l, v, m, s, e, lin: (probs[(l, v, s)], []))
    cuotas = [Cuota("A", "B", "1x2", "1", 1.7), Cuota("A", "B", "doble", "1X", 1.3),
              Cuota("C", "D", "1x2", "1", 1.8), Cuota("B", "C", "1x2", "2", 1.9),
              Cuota("D", "A", "1x2", "2", 3.0)]
    probs.update({("A", "B", "1"): .65, ("A", "B", "1X"): .85, ("C", "D", "1"): .62,
                  ("B", "C", "2"): .58, ("D", "A", "2"): .40})
    res = armar(cuotas, liga, _cfg(max_usos_por_pierna=3, max_combinadas=10))
    assert res.combinadas
    for c in res.combinadas:
        assert 2.7 <= c.cuota <= 3.6
        assert 2 <= len(c.piernas) <= 3
        assert len({p.cuota.partido for p in c.piernas}) == len(c.piernas)
        assert c.edge > 0
    edges = [c.edge for c in res.combinadas]
    assert edges == sorted(edges, reverse=True)


def test_sin_valor_no_hay_combinada(liga, monkeypatch):
    import apuestas.combinador as comb
    monkeypatch.setattr(comb, "probabilidad", lambda *a: (0.5, []))
    cuotas = [Cuota("A", "B", "1x2", "1", 1.8), Cuota("C", "D", "1x2", "1", 1.8)]  # 0.5*1.8 = -10%
    res = armar(cuotas, liga, _cfg(edge_pierna_min=0.03))
    assert res.combinadas == [] and len(res.descartadas) == 2


def test_gestion_de_riesgo_tope_y_exposicion(liga, monkeypatch):
    import apuestas.combinador as comb
    monkeypatch.setattr(comb, "probabilidad", lambda *a: (0.9, []))   # modelo exageradamente optimista
    cuotas = [Cuota(x, y, "1x2", "1", 1.75) for x, y in [("A", "B"), ("C", "D"), ("B", "C"), ("D", "A"),
                                                          ("A", "C"), ("B", "D")]]
    cfg = _cfg(tope_por_combinada_pct=2.0, exposicion_max_dia_pct=3.0, max_combinadas=3)
    res = armar(cuotas, liga, cfg)
    assert len(res.combinadas) == 3
    assert all(c.monto <= 2_000 for c in res.combinadas)          # tope 2% por combinada
    assert sum(c.monto for c in res.combinadas) <= 3_000 + 1       # exposición 3% del día
    assert res.avisos
    usadas = [id(p) for c in res.combinadas for p in c.piernas]
    assert len(usadas) == len(set(usadas))                         # cada pierna en una sola combinada


def test_confianza_modelo_mezcla_con_la_casa(liga, monkeypatch):
    import apuestas.combinador as comb
    monkeypatch.setattr(comb, "probabilidad", lambda *a: (0.70, []))
    from apuestas.combinador import evaluar
    piernas, _ = evaluar([Cuota("A", "B", "1x2", "1", 2.0)], liga, _cfg(confianza_modelo=0.5))
    assert piernas[0].prob == pytest.approx(0.5 * 0.70 + 0.5 * 0.50)


def test_equipo_sin_historial_se_descarta(liga):
    res = armar([Cuota("A", "Z", "1x2", "1", 1.5)], liga, _cfg())
    assert "sin historial" in res.descartadas[0][1]


def test_config_rechaza_parametros_mal_escritos(tmp_path):
    from apuestas.config import cargar
    ruta = tmp_path / "c.json"
    ruta.write_text('{"bankrol": 1000}')
    with pytest.raises(ValueError):
        cargar(ruta)
