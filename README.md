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
