# Bot de gastos: Patronic / Personal

Mandas una foto de la boleta (o un texto) por WhatsApp, el bot la lee con IA, te pregunta
**Patronic o Personal** y la guarda. Las boletas de Patronic quedan respaldadas en carpetas
ordenadas por mes, y a fin de mes se hace el calce con las cartolas.

## Estado

| Fase | Qué | Estado |
|---|---|---|
| **1** | Núcleo: cola offline, lectura con IA, clasificación, duplicados, respaldo por mes | ✅ hecho |
| 2 | Google Sheets (planilla) + Google Drive (respaldo de fotos) | pendiente |
| 3 | Conexión a WhatsApp (API de Meta) + servidor | pendiente |
| 4 | Calce de fin de mes con cartolas + PDF de rendición Patronic | pendiente |

## Cómo se usa (desde WhatsApp)

| Mandas | Resultado |
|---|---|
| 📷 foto + `pat` | Gasto Patronic, foto respaldada |
| 📷 foto + `per` | Gasto Personal |
| 📷 foto sola | El bot pregunta con botones **[Patronic] [Personal]** |
| `almuerzo cliente 18500 efectivo pat` | Gasto sin boleta |
| `taxi 7.500 visa ayer per` | Con tarjeta y fecha |
| `pat` citando una foto | Clasifica o corrige esa foto |

Montos: `7500`, `7.500`, `$7.500`, `2 mil`, `18mil`, `3,5 lucas`.
Fechas: `hoy`, `ayer`, `lunes`, `28/11`. Si no pones fecha, se usa la de la boleta o la hora de envío.

## Sin señal

- WhatsApp guarda los mensajes y los manda al volver la señal.
- El bot espera a que termine de llegar el lote y procesa **por hora de envío**, no de llegada.
- Si la IA o internet fallan, el mensaje queda en cola y se reintenta solo (2, 4, 8… hasta 60 min).
- Mensajes repetidos (mismo ID) y fotos repetidas (mismos bytes) se ignoran.
- Si anotas `almuerzo 18500` y después mandas su boleta, el bot ofrece **unirlos**.

## Probar

```bash
pip install -r requirements.txt

python simular.py          # día sin señal simulado (gratis, sin IA)
python -m pytest -q        # pruebas automáticas

export ANTHROPIC_API_KEY=sk-ant-...
python probar_foto.py boleta1.jpg boleta2.jpg   # boletas reales con IA: datos + tokens + costo
```

## Configuración: `config.json`

- `tarjetas`: alias, banco, tipo (`credito`/`debito`) y **solo los últimos 4 dígitos**.
- `clasificaciones`: palabras para cada opción. Para una tercera opción, agrega por ejemplo
  `"compartido": ["compartido", "comp"]`.
- `respaldar_fotos_de`: qué clasificaciones guardan la foto (`["patronic"]` o `["patronic", "personal"]`).
- `ia.modelo` / `ia.esfuerzo` / `ia.lado_maximo_px`: modelo barato, esfuerzo bajo y foto achicada = pocos tokens.

## Estructura

```
gastos/
  procesador.py   cola, orden por hora de envío, clasificación, unión, reintentos
  parser.py       lectura local (sin IA) de textos: monto, fecha, tarjeta, pat/per
  extractor.py    lectura de boletas con Claude Haiku (+ extractor falso para pruebas)
  imagen.py       achicar la foto antes de la IA, hash para detectar repetidas
  respaldo.py     carpetas Patronic/2026/12-Diciembre/2026-12-03_Jumbo_12500.jpg
  reportes.py     resumen del mes y CSV para Sheets/Excel
  db.py           SQLite: tabla de mensajes (cola) y de gastos
```

---

# Agente de combinadas (Coolbet)

Busca combinadas de **2 a 3 partidos con cuota total entre 2,7 y 3,6** usando tu criterio:
promedio de la liga → promedio del equipo → lo que concede el rival → **media de ambos**.
Analiza goles, **tiros totales** y **tiros al arco** (a puerta), resultado, doble oportunidad y ambos marcan.
Solo analiza y sugiere el monto: **la apuesta la colocas tú** en Coolbet.

```bash
python -m apuestas.analizar --historial apuestas/ejemplo/historial.csv --cuotas apuestas/ejemplo/cuotas.csv
```

Los datos de `apuestas/ejemplo/` son **inventados** (equipos ficticios), solo para probar.

## Cómo decide

1. **Valor esperado** de cada equipo: `(promedio del equipo + lo que concede el rival) / 2`, ambos
   según condición (local/visita) y en los últimos `ultimos_partidos`. Con pocos partidos se acerca
   al promedio de la liga (`peso_liga`).
2. **Probabilidad**: goles con Poisson; tiros y tiros al arco con binomial negativa (son más irregulares).
3. **Prudencia**: mezcla el modelo con la casa (`confianza_modelo`), porque ningún modelo es perfecto.
4. **Cada pierna** debe tener valor (`edge_pierna_min`) y probabilidad mínima. Si no, se descarta y se dice por qué.
5. **Combinada**: nunca dos piernas del mismo partido (están relacionadas), cuota total en tu rango.
6. **Monto**: Kelly fraccionado, tope por combinada y tope de exposición diaria. Cada pierna en una sola combinada.

## Archivos de entrada

`historial.csv`: `fecha,local,visita,goles_local,goles_visita,tiros_local,tiros_visita,tiros_arco_local,tiros_arco_visita`
(también lee directo los CSV de football-data.co.uk: HS, AS, HST, AST).

`cuotas.csv` (lo que ofrece Coolbet): `fecha,local,visita,mercado,equipo,seleccion,linea,cuota`

| mercado | seleccion | equipo | linea |
|---|---|---|---|
| `1x2` | `1` / `X` / `2` | | |
| `doble` | `1X` / `X2` / `12` | | |
| `ambos_marcan` | `si` / `no` | | |
| `goles`, `tiros`, `tiros_arco` | `mas` / `menos` | vacío = total del partido, `local`, `visita` | `2.5`, `21.5`… |

Parámetros en `config_apuestas.json` (bankroll, rango de cuota, Kelly, topes, método `media` o `fuerzas`).

## Backtest y criterio

```bash
python -m apuestas.datos_futbol          # historial de ligas (España, Inglaterra, Italia, Alemania) con caché
python -m apuestas.backtest --historial datos/historial/*.csv --desde 2023-08-01
python -m apuestas.backtest ... --set peso_forma=0.8 --set prioridad=valor   # probar variantes
```

Juega el pasado semana a semana usando solo lo que se sabía antes de cada semana, y entrega:
acierto real vs esperado, ROI, rachas, caída máxima, CLV y calibración por tramo.
Decisiones y resultados en **`apuestas/CRITERIO.md`** (la memoria del proyecto).
