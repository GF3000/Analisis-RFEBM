#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Dashboard interactivo de rachas y momentum de balonmano (datos RFEBM/iSquad).
Identidad visual Eventum. Ejecutar con:

    streamlit run app.py
"""

import os
import streamlit as st
import pandas as pd

import pbp_core as core
import analytics as an

st.set_page_config(page_title="Momentum · Balonmano", page_icon="🤾",
                   layout="wide", initial_sidebar_state="expanded")

# --------------------------------------------------------------------------- #
# CSS Eventum
# --------------------------------------------------------------------------- #
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

:root{
  --navy:#0a2440; --navy2:#0e3a6b; --card:#0f3056; --card2:#143a63;
  --gold:#fec200; --gold2:#ffd700; --blue:#114f9b; --muted:#8fa3bf;
}
html, body, [class*="css"]  { font-family:'Inter',sans-serif; }
.stApp{
  background:linear-gradient(180deg,#0e3a6b 0%,#0a2440 100%);
  background-attachment:fixed;
}
#MainMenu, header, footer {visibility:hidden;}
[data-testid="stSidebar"]{
  background:#081c33; border-right:1px solid rgba(254,194,0,0.15);
}
[data-testid="stSidebar"] * { color:#e7eefb; }

/* Hero */
.hero{
  display:flex; align-items:center; gap:18px; padding:18px 24px; margin-bottom:8px;
  background:linear-gradient(135deg,rgba(15,48,86,0.9),rgba(20,58,99,0.6));
  border:1px solid rgba(254,194,0,0.25); border-radius:18px;
}
.hero .badge{
  width:56px;height:56px;border-radius:14px;flex:none;
  background:linear-gradient(135deg,var(--gold),var(--gold2));
  display:flex;align-items:center;justify-content:center;font-size:30px;
  box-shadow:0 6px 18px rgba(254,194,0,0.35);
}
.hero h1{margin:0;font-size:1.55rem;font-weight:800;color:#fff;letter-spacing:-.5px;}
.hero p{margin:2px 0 0;color:var(--muted);font-size:.92rem;font-weight:500;}
.hero .gold{color:var(--gold);}

/* KPI cards */
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px;margin:6px 0 4px;}
.kpi{
  background:linear-gradient(160deg,var(--card),#0c274a);
  border:1px solid rgba(255,255,255,0.06); border-radius:16px; padding:16px 18px;
  position:relative; overflow:hidden;
}
.kpi:before{content:"";position:absolute;left:0;top:0;bottom:0;width:4px;background:var(--gold);}
.kpi .l{color:var(--muted);font-size:.72rem;text-transform:uppercase;letter-spacing:.08em;font-weight:600;}
.kpi .v{color:#fff;font-size:1.7rem;font-weight:800;line-height:1.1;margin-top:4px;}
.kpi .s{color:var(--gold);font-size:.8rem;font-weight:600;}

.sec-title{color:#fff;font-weight:700;font-size:1.05rem;margin:18px 0 2px;
  border-left:3px solid var(--gold);padding-left:10px;}

/* Team header con escudo */
.team-head{display:flex;align-items:center;gap:16px;margin:6px 0 2px;}
.team-head img{width:64px;height:64px;object-fit:contain;
  background:#fff;border-radius:14px;padding:6px;
  box-shadow:0 4px 14px rgba(0,0,0,0.35);}
.team-head .tn{color:#fff;font-size:1.35rem;font-weight:800;letter-spacing:-.3px;}
.escudo-strip{display:flex;flex-wrap:wrap;gap:8px;margin:6px 0 2px;}
.escudo-strip img{width:34px;height:34px;object-fit:contain;background:#fff;
  border-radius:8px;padding:3px;opacity:.9;}

[data-testid="stDataFrame"]{border-radius:12px;overflow:hidden;}
div[data-baseweb="select"]>div{background:var(--card)!important;border-color:rgba(254,194,0,0.25)!important;}
.stButton>button{
  background:linear-gradient(135deg,var(--gold),var(--gold2));color:#0a2440;
  font-weight:700;border:none;border-radius:10px;
}
.stButton>button:hover{filter:brightness(1.05);color:#0a2440;}
</style>
""", unsafe_allow_html=True)

PLOTLY_CFG = {"displayModeBar": False}


# --------------------------------------------------------------------------- #
@st.cache_data(show_spinner=False)
def load_comp(csv_path, mtime):
    ev = an.load_events(csv_path)
    matches = an.build_matches(ev)
    excluded = an.unreliable_matches(ev)
    runs = an.build_scoring_runs(ev, matches, excluded)
    return ev, matches, runs, excluded


def kpi(label, value, sub=""):
    return f'<div class="kpi"><div class="l">{label}</div><div class="v">{value}</div><div class="s">{sub}</div></div>'


# --------------------------------------------------------------------------- #
# SIDEBAR: seleccion / descarga de competiciones
# --------------------------------------------------------------------------- #
with st.sidebar:
    st.markdown("### 🤾 Momentum BM")
    st.caption("Análisis de rachas · datos RFEBM/iSquad")

    reg = core.list_competitions()
    st.markdown("#### Competición")
    if reg:
        def _opt_label(v):
            fed = v.get("federacion", "")
            return f"[{fed}] {v['label']}" if fed else v["label"]
        options = {_opt_label(v): gid for gid, v in sorted(
            reg.items(), key=lambda kv: (kv[1].get("federacion", ""), kv[1]["label"]))}
        sel_label = st.selectbox("Selecciona competición", list(options.keys()),
                                 label_visibility="collapsed")
        gid = options[sel_label]
    else:
        gid = None
        st.info("No hay competiciones. Añade una desde el desplegable de abajo.")

    with st.expander("➕ Añadir competición"):
        st.caption("Explora por federación y descarga un grupo.")
        fed_names = core.FEDERACIONES
        fed_label = st.selectbox(
            "Federación", list(fed_names.values()),
            index=list(fed_names.keys()).index("21") if "21" in fed_names else 0)
        fed_id = [k for k, v in fed_names.items() if v == fed_label][0]

        @st.cache_data(show_spinner="Cargando competiciones...")
        def _tree(fid):
            return core.flatten_tree(core.get_competition_tree(fid), fid)

        try:
            grupos = _tree(fed_id)
        except Exception as e:
            grupos = []
            st.error(f"No se pudo cargar el árbol: {e}")

        if grupos:
            glabels = {g["label"]: g for g in grupos}
            sel_g = st.selectbox(f"Competición ({len(grupos)} grupos)", list(glabels.keys()))
            chosen = glabels[sel_g]
            if st.button("Descargar", use_container_width=True):
                params = chosen["params"]
                pbar = st.progress(0.0, text="Iniciando...")
                def _p(f, t): pbar.progress(min(f, 1.0), text=t)
                try:
                    meta, filas = core.download_competition(params, progress=_p)
                    core.save_competition(params, meta, filas)
                    pbar.progress(1.0, text="Escudos...")
                    try:
                        core.download_escudos(params)
                    except Exception:
                        pass
                    st.success(f"Descargada: {meta.get('competicion')} ({len(filas)} filas)")
                    st.cache_data.clear()
                    st.rerun()
                except Exception as e:
                    st.error(f"Error: {e}")

    with st.expander("🔗 …o por URL"):
        url = st.text_input("URL de resultadosbalonmano.isquad.es",
                            placeholder="https://resultadosbalonmano.isquad.es/competicion.php?...&id=...")
        if st.button("Descargar URL", use_container_width=True):
            if url and "id=" in url:
                params = core.parse_params_from_url(url)
                pbar = st.progress(0.0, text="Iniciando...")
                def _p2(f, t): pbar.progress(min(f, 1.0), text=t)
                try:
                    meta, filas = core.download_competition(params, progress=_p2)
                    core.save_competition(params, meta, filas)
                    try:
                        core.download_escudos(params)
                    except Exception:
                        pass
                    st.success(f"Descargada: {meta.get('competicion')} ({len(filas)} filas)")
                    st.cache_data.clear()
                    st.rerun()
                except Exception as e:
                    st.error(f"Error: {e}")
            else:
                st.warning("Pega una URL válida con parámetro id=")

if not gid:
    st.stop()

info = reg[gid]
csv_path = core.competition_csv(gid)
ev, matches, runs, excluded = load_comp(csv_path, os.path.getmtime(csv_path))
teams = sorted(set(matches["home_team"]) | set(matches["away_team"]))

# mapa nombre_equipo -> id_equipo (para escudos)
tid_map = {}
for _, r in ev.iterrows():
    if r["equipo_local"]:
        tid_map.setdefault(r["equipo_local"], str(r["id_equipo_local"]))
    if r["equipo_visitante"]:
        tid_map.setdefault(r["equipo_visitante"], str(r["id_equipo_visitante"]))


def escudo_uri(team_name):
    tid = tid_map.get(team_name)
    return core.escudo_data_uri(gid, tid) if tid else None

meta = info.get("meta", {})
comp_name = meta.get("competicion", info["label"])
grupo = meta.get("grupo", "")
temporada = meta.get("temporada", "")

# --------------------------------------------------------------------------- #
# HERO
# --------------------------------------------------------------------------- #
st.markdown(f"""
<div class="hero">
  <div class="badge">🤾</div>
  <div>
    <h1>{comp_name}</h1>
    <p><span class="gold">{grupo}</span> · {temporada} · {info['n_partidos']} partidos · {len(teams)} equipos</p>
  </div>
</div>
""", unsafe_allow_html=True)

# tira de escudos de la competicion
_strip = "".join(f'<img src="{escudo_uri(t)}" title="{t}"/>'
                 for t in teams if escudo_uri(t))
if _strip:
    st.markdown(f'<div class="escudo-strip">{_strip}</div>', unsafe_allow_html=True)

tab_eq, tab_comp = st.tabs(["👤 Equipo", "🏆 Competición"])

# =========================== TAB EQUIPO =================================== #
with tab_eq:
    team = st.selectbox("Equipo", teams, key="team_sel")
    _uri = escudo_uri(team)
    _img = f'<img src="{_uri}"/>' if _uri else ""
    st.markdown(f'<div class="team-head">{_img}<span class="tn">{team}</span></div>',
                unsafe_allow_html=True)
    k = an.team_kpis(ev, matches, runs, team)

    st.markdown('<div class="kpis">' + "".join([
        kpi("Balance", f"{k['PG']}-{k['PE']}-{k['PP']}", f"{k['Win_pct']}% victorias"),
        kpi("Goles favor", k["GF"], f"{k['GF_avg']} / partido"),
        kpi("Goles contra", k["GC"], f"{k['GC_avg']} / partido"),
        kpi("Diferencia", f"{k['DifG']:+d}", "temporada"),
        kpi("Rachas", f"{k['rachas_fav']} / {k['rachas_con']}", f"ratio {k['ratio']}"),
        kpi("Racha máx.", f"+{k['racha_max']}", "goles seguidos"),
    ]) + '</div>', unsafe_allow_html=True)

    st.markdown('<div class="sec-title">Evolución y parciales de 5 minutos</div>', unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    c1.plotly_chart(an.fig_evolucion(ev, team), use_container_width=True, config=PLOTLY_CFG)
    fig_par, (w, d, l) = an.fig_parciales(ev, team)
    c2.plotly_chart(fig_par, use_container_width=True, config=PLOTLY_CFG)

    c3, c4 = st.columns([2, 1])
    c3.plotly_chart(an.fig_goles_franja(ev, team), use_container_width=True, config=PLOTLY_CFG)
    c4.plotly_chart(an.fig_donut_parciales(w, d, l), use_container_width=True, config=PLOTLY_CFG)

    st.markdown('<div class="sec-title">Rachas y rendimiento</div>', unsafe_allow_html=True)
    c5, c6, c7 = st.columns(3)
    c5.plotly_chart(an.fig_rachas_intensidad(runs, team), use_container_width=True, config=PLOTLY_CFG)
    c6.plotly_chart(an.fig_estado_marcador(runs, team), use_container_width=True, config=PLOTLY_CFG)
    c7.plotly_chart(an.fig_diff_jornada(ev, matches, team), use_container_width=True, config=PLOTLY_CFG)

    st.plotly_chart(an.fig_top_scorers(ev, team), use_container_width=True, config=PLOTLY_CFG)

# =========================== TAB COMPETICION ============================== #
with tab_comp:
    st.markdown('<div class="sec-title">Clasificación por momentum</div>', unsafe_allow_html=True)
    table = an.competition_table(ev, matches, runs)
    table.insert(0, "", [escudo_uri(t) for t in table["Equipo"]])
    st.dataframe(
        table, use_container_width=True, height=460,
        column_config={"": st.column_config.ImageColumn("", width="small")})
    st.plotly_chart(an.fig_ratio_winrate(ev, matches, runs), use_container_width=True, config=PLOTLY_CFG)
    if excluded:
        st.caption(f"⚠️ {len(excluded)} partido(s) excluido(s) del cálculo de rachas por acta con orden no fiable.")
