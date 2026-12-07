# Bitácora del criterio

Memoria del proyecto: decisiones tomadas y resultados de backtest. **Leer esto antes de
recalcular nada.** Cada cambio de criterio se prueba con backtest y se anota aquí.

## Reglas vigentes

| Regla | Por qué |
|---|---|
| Solo partidos de **liga** (sin copas ni torneos internacionales) | Rotaciones y motivación distintas: datos anómalos |
| Valor esperado = media(equipo, lo que concede el rival), por condición local/visita | Criterio base de Mattias |
| Temporada (últimos 10 por condición) mezclada 50/50 con **forma** (últimos 5 de liga) | 5 solos es ruido (3 de local + 2 de visita); la mezcla quedó mejor que cada extremo |
| Pocos partidos -> se acerca al promedio de la liga (`peso_liga` = 4) | Evita que 2 partidos raros manden |
| Menos de 4 partidos de liga -> no se analiza | Ascendidos y primeras fechas |
| Cada pierna con valor propio (edge ≥ 3%) y edge ≤ 15% | Edge enorme = el modelo no ve algo (lesión, rotación) |
| Prioridad **probabilidad**: entre combinadas con valor, la de cuotas más bajas | Rachas; en backtest valor puro fue peor |
| Nunca dos piernas del mismo partido | Están correlacionadas |
| Kelly ¼, tope 2% por combinada, 5% por semana | Sobrevivir a rachas malas |

## Resultados de backtest

Datos: football-data.co.uk, ligas SP1, E0, I1, D1, 2022-23 a 2026-27 (hasta 03/12/2026).
Cuotas: promedio de casas previo al partido (Coolbet no tiene historial público).
Doble oportunidad: cuota **estimada** desde el 1X2 con 6% de margen.

### 2026-12-07 — versión 1 (config actual)

- Ago 2023 -> hoy: 359 combinadas, acierto 31% (modelo esperaba 41%), **ROI -11,9%**,
  peor racha 23 perdidas, caída máx 57%, CLV -0,4%.
- **El modelo es sobreconfiado**: dice 64% y se cumple 53%.
- 12 variantes probadas en 2023-25: todas con ROI negativo y CLV negativo.
- La "mejor" (fuerzas + forma 10 + edge máx 8% + sin doble) dio -4,7% en entrenamiento
  y **-28,7% en validación** (ago 2025 -> hoy): sobreajuste. **No se adopta.**

**Conclusión v1:** con promedios simples no se le gana al mercado en 1X2 y goles de las
4 ligas grandes: son los mercados más eficientes. El CLV negativo lo confirma.

## Próximos pasos

1. Mercados menos eficientes: **tiros y tiros al arco** (las líneas son más débiles).
   No hay cuotas históricas: guardar cada día las líneas de Coolbet vía OddsPapi y
   jugar "en papel" 6-8 semanas antes de poner plata.
2. Ligas menos seguidas (Chile, 2ª divisiones) donde la casa ajusta peor.
3. Calibrar: corregir la probabilidad del modelo con lo observado (60-70% -> ~53%).
4. Días de descanso / partido de copa a mitad de semana como **ajuste**, no como dato.

## Cómo probar un cambio

```bash
python -m apuestas.datos_futbol                                        # baja/actualiza (con caché)
python -m apuestas.backtest --historial datos/historial/*.csv --desde 2023-08-01 --hasta 2025-07-01 --set peso_forma=0.7
# solo si mejora claro en entrenamiento, UNA prueba en validación:
python -m apuestas.backtest --historial datos/historial/*.csv --desde 2025-08-01 --set peso_forma=0.7
```
Regla: con ~200 combinadas, diferencias de ±10% de ROI son ruido. Mirar CLV y calibración.

## Auditoría de código — 2026-12-07

Medido antes y después, con resultado del backtest idéntico (ROI -11,87%, 359 combinadas):

| Qué | Antes | Después | Cambio |
|---|---|---|---|
| Backtest 4 ligas, 3 temporadas | 1,26 s | 0,35 s | Modelo de cada partido calculado 1 vez, no 1 por mercado |
| Combinar 150 piernas | 0,47 s | 0,13 s | Poda por cuota ordenada + cuota/prob calculadas una vez |
| Sinónimos más/menos | 2 lugares | 1 | `probabilidades.MAS/MENOS` |
| Liga en backtest | escondida en `fecha` | campo `Cuota.liga` | |
| Monto Kelly | multiplicaba y dividía bankroll | recibe el bankroll | |
