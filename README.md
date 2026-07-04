# Momentum BM · Análisis de rachas de balonmano

Dashboard interactivo (Streamlit) para analizar **rachas / momentum** de competiciones
de balonmano publicadas en `resultadosbalonmano.isquad.es` (RFEBM/iSquad).
Identidad visual basada en la paleta de **Eventum** (navy + dorado).

## Instalación
```powershell
pip install -r requirements.txt
```

## Uso de la app interactiva
```powershell
streamlit run app.py
```
- **Selector de competición** (barra lateral) entre las ya descargadas.
- **➕ Añadir competición por URL**: pega la URL de la página de resultados
  (la que contiene `?...&id=...&id_categoria=...&id_competicion=...`) y se descarga
  y cachea automáticamente en `data/`.
- **Pestaña Equipo**: KPIs, evolución del diferencial, parciales de 5' (mini-partidos),
  goles por franja, rachas por intensidad, estado del marcador, diferencial por jornada
  y top goleadores.
- **Pestaña Competición**: clasificación por momentum y ratio de momentum vs % victorias.

## Componentes
| Archivo | Función |
|---------|---------|
| `app.py` | Interfaz Streamlit (tema Eventum). |
| `pbp_core.py` | Descarga del play-by-play + registro local (`data/registry.json`). |
| `analytics.py` | Rachas (scoring runs), KPIs y figuras Plotly. |
| `descargar_pbp.py` | Script batch: vuelca una competición a `playbyplay.csv/json`. |
| `rachas_momentum.py` | Genera `rachas_momentum.xlsx` + panel PNG de rachas. |
| `analisis_equipo.py` | Dashboard PNG detallado de un equipo (parciales de 5'). |

## Definición de racha (scoring run)
Goles consecutivos del mismo equipo sin gol intermedio del rival, longitud ≥ 2:
`Bajo (+2)`, `Moderado (+3)`, `Alto (+4)`, `Muy alto (≥+5)`.
Los partidos con acta de orden no fiable (muchos goles sin minuto) se excluyen del
cálculo de rachas y se avisa en la interfaz.
