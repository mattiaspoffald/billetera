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
    return Estadisticas(ps, metodo="media", peso_liga=0, ultimos_partidos=10, peso_forma=0)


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
    base = dict(bankroll=100_000, confianza_modelo=1.0, min_partidos_equipo=0, edge_pierna_max=9, prioridad="valor", prob_pierna_min=0.0, edge_pierna_min=0.0,
                cuota_pierna_min=1.0, cuota_pierna_max=10, peso_liga=0, redondeo_monto=1)
    base.update(kw)
    return ConfigApuestas(**base)



def test_combinadas_respetan_rango_y_no_repiten_partido(liga, monkeypatch):
    import apuestas.combinador as comb
    probs = {}
    monkeypatch.setattr(comb, "probabilidad", lambda est, l, v, m, s, *a: (probs[(l, v, s)], []))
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


# --- forma y backtest ---

def test_forma_pesa_los_ultimos_partidos():
    ps = [partido("A", f"R{i}", 0, 0, 5, 10, 1, 4) for i in range(6)]       # 6 partidos malos de local
    ps += [partido(f"R{i}", "A", 0, 0, 10, 20, 4, 8) for i in range(5)]     # 5 últimos muy buenos de visita
    ps += [partido("R9", "R0", 1, 1, 10, 10, 4, 4)]
    sin = Estadisticas(ps, peso_liga=0, peso_forma=0).esperado("tiros", "A", "R9", "local")
    con = Estadisticas(ps, peso_liga=0, peso_forma=0.5, forma_partidos=5).esperado("tiros", "A", "R9", "local")
    assert con.forma_favor > sin.a_favor
    assert con.esperado > sin.esperado


def test_sospechosa_y_pocos_partidos(liga, monkeypatch):
    import apuestas.combinador as comb
    from apuestas.combinador import evaluar
    monkeypatch.setattr(comb, "probabilidad", lambda *a: (0.9, []))
    _, desc = evaluar([Cuota("A", "B", "1x2", "1", 2.0)], liga, _cfg(edge_pierna_max=0.15))
    assert "sospechosa" in desc[0][1]
    _, desc = evaluar([Cuota("A", "B", "1x2", "1", 2.0)], liga, _cfg(min_partidos_equipo=50))
    assert "pocos partidos" in desc[0][1]


def test_prioridad_probabilidad_prefiere_cuotas_bajas(liga, monkeypatch):
    import apuestas.combinador as comb
    probs = {("A", "B"): .80, ("C", "D"): .80, ("B", "C"): .60, ("D", "A"): .60}
    monkeypatch.setattr(comb, "probabilidad", lambda est, l, v, *a: (probs[(l, v)], []))
    # 3 x 1.45 = 3.05 (prob .51, edge +56%) vs 1.45 x 2.40 = 3.48 (prob .48, edge +67%)
    cuotas = [Cuota("A", "B", "1x2", "1", 1.45), Cuota("C", "D", "1x2", "1", 1.45),
              Cuota("B", "C", "1x2", "1", 2.40), Cuota("D", "A", "1x2", "1", 2.40),
              Cuota("A", "C", "1x2", "1", 1.45)]
    probs[("A", "C")] = .80
    r = armar(cuotas, liga, _cfg(prioridad="probabilidad", max_combinadas=1, min_selecciones=2))
    assert all(p.cuota.cuota == 1.45 for p in r.combinadas[0].piernas)
    r = armar(cuotas, liga, _cfg(prioridad="valor", max_combinadas=1, min_selecciones=2))
    assert any(p.cuota.cuota == 2.40 for p in r.combinadas[0].piernas)


def test_backtest_no_mira_el_futuro_y_liquida_bien():
    from apuestas.backtest import acierta, correr, cuotas_de
    import datetime as dt
    base = dt.date(2024, 1, 1)
    ps, equipos = [], ["A", "B", "C", "D", "E", "F"]
    for s in range(12):  # 12 semanas, 3 partidos por semana
        for k in range(3):
            l, v = equipos[(s + k) % 6], equipos[(s + k + 3) % 6]
            p = partido(l, v, 2, 0) if l < v else partido(l, v, 0, 1)
            p.fecha = (base + dt.timedelta(weeks=s, days=k)).isoformat()
            p.liga = "X"
            p.cuotas = {"1": 2.0, "X": 3.4, "2": 3.8, "mas_2.5": 2.0, "menos_2.5": 1.8}
            ps.append(p)
    p0 = ps[0]
    assert acierta(Cuota(p0.local, p0.visita, "doble", "1X", 1.3), p0) == (p0.valores["goles"][0] >= p0.valores["goles"][1])
    assert any(c.mercado == "doble" for c in cuotas_de(p0, _cfg(margen_doble_estimado=0.06)))
    cfg = _cfg(min_partidos_equipo=2, confianza_modelo=0.7, edge_pierna_min=0.0, prob_pierna_min=0.0,
               tope_por_combinada_pct=2, exposicion_max_dia_pct=5, redondeo_monto=1)
    inf = correr(ps, cfg)
    assert inf.semanas == 12
    for a in inf.apuestas:   # la primera semana no puede apostar: no hay historial previo
        assert a.semana > ps[0].fecha
    total = cfg.bankroll + sum(a.resultado for a in inf.apuestas)
    assert inf.resumen()["bankroll_final"] == pytest.approx(total)


def test_poda_encuentra_lo_mismo_que_fuerza_bruta(monkeypatch):
    import random
    from itertools import combinations
    from apuestas.combinador import Pierna, _candidatas
    random.seed(3)
    piernas = []
    for i in range(30):
        q = round(random.uniform(1.25, 2.4), 2)
        p = 1 / q * random.uniform(0.95, 1.15)
        piernas.append(Pierna(Cuota(f"L{i // 2}", f"V{i // 2}", "1x2", "1", q), p, 1 / q, p, []))
    cfg = _cfg()
    rapido = {frozenset(map(id, c.piernas)) for c in _candidatas(piernas, cfg)}
    bruto = set()
    for n in (2, 3):
        for g in combinations(piernas, n):
            q = 1
            for x in g:
                q *= x.cuota.cuota
            pr = 1
            for x in g:
                pr *= x.prob
            if len({x.cuota.partido for x in g}) == n and 2.7 <= q <= 3.6 and pr * q > 1:
                bruto.add(frozenset(map(id, g)))
    assert rapido == bruto and rapido
