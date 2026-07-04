#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Capa de analitica: carga de eventos, deteccion de rachas (scoring runs) y
generacion de figuras Plotly con la identidad visual de Eventum.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go

# ---- Paleta Eventum ----
NAVY = "#0a2440"
NAVY2 = "#0e3a6b"
CARD = "#0f3056"
CARD2 = "#143a63"
GOLD = "#fec200"
GOLD2 = "#ffd700"
BLUE = "#114f9b"
NEG = "#f87171"   # negativo / en contra / perdiendo (coral, alto contraste)
WHITE = "#ffffff"
GREY = "#8fa3bf"
GREEN = "#4ade80"
RED = "#f87171"
FONT = "Inter, system-ui, sans-serif"

PLOT_BG = "rgba(0,0,0,0)"


def _layout(fig, title=None, height=340):
    fig.update_layout(
        title=dict(text=title, font=dict(color=WHITE, size=15, family=FONT)) if title else None,
        paper_bgcolor=PLOT_BG, plot_bgcolor=PLOT_BG,
        font=dict(color=WHITE, family=FONT, size=12),
        margin=dict(l=10, r=10, t=40 if title else 10, b=10),
        height=height,
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=GREY)),
        xaxis=dict(gridcolor="rgba(255,255,255,0.08)", zerolinecolor="rgba(255,255,255,0.2)",
                   linecolor="rgba(255,255,255,0.15)"),
        yaxis=dict(gridcolor="rgba(255,255,255,0.08)", zerolinecolor="rgba(255,255,255,0.2)",
                   linecolor="rgba(255,255,255,0.15)"),
    )
    return fig


# --------------------------------------------------------------------------- #
def to_seconds(minuto, bloque):
    if not isinstance(minuto, str) or ":" not in minuto:
        return np.nan
    try:
        mm, ss = minuto.split(":")
        base = 0
        b = (bloque or "").lower()
        if "segunda" in b:
            base = 1800
        elif "prorroga" in b or "prórroga" in b:
            base = 3600
        return base + int(mm) * 60 + int(ss)
    except Exception:
        return np.nan


def classify(n):
    return "Bajo (+2)" if n == 2 else "Moderado (+3)" if n == 3 else \
        "Alto (+4)" if n == 4 else "Muy alto (>=+5)"


def score_state(a, b):
    return "winning" if a > b else "drawing" if a == b else "losing"


def load_events(csv_path) -> pd.DataFrame:
    ev = pd.read_csv(csv_path, dtype=str).fillna("")
    ev["jornada"] = pd.to_numeric(ev["jornada"], errors="coerce")
    ev["event_index"] = pd.to_numeric(ev["event_index"], errors="coerce")
    ev["marcador_local"] = pd.to_numeric(ev["marcador_local"], errors="coerce")
    ev["marcador_visitante"] = pd.to_numeric(ev["marcador_visitante"], errors="coerce")
    ev["is_goal"] = (ev["tipo_evento"] == "Gol").astype(int)
    ev["seconds"] = [to_seconds(m, b) for m, b in zip(ev["minuto"], ev["bloque"])]
    return ev


def teams_of(ev) -> list:
    return sorted(set(ev["equipo_local"]) | set(ev["equipo_visitante"]) - {""})


def unreliable_matches(ev, thr=0.30) -> set:
    g = ev[ev["is_goal"] == 1].copy()
    g["nomin"] = g["seconds"].isna()
    frac = g.groupby("match_id")["nomin"].mean()
    return set(frac[frac > thr].index)


def build_matches(ev) -> pd.DataFrame:
    rows = []
    for mid, g in ev.groupby("match_id", sort=False):
        r0 = g.iloc[0]
        hg = pd.to_numeric(r0["resultado_local"], errors="coerce")
        ag = pd.to_numeric(r0["resultado_visitante"], errors="coerce")
        if pd.isna(hg):
            hg = g["marcador_local"].max()
        if pd.isna(ag):
            ag = g["marcador_visitante"].max()
        hg, ag = int(hg or 0), int(ag or 0)
        home, away = r0["equipo_local"], r0["equipo_visitante"]
        rows.append({"match_id": mid, "jornada": int(r0["jornada"]) if pd.notna(r0["jornada"]) else 0,
                     "home_team": home, "away_team": away, "home_goals": hg, "away_goals": ag,
                     "winner": home if hg > ag else (away if ag > hg else None)})
    return pd.DataFrame(rows)


def build_scoring_runs(ev, matches, excluded, min_goals=2) -> pd.DataFrame:
    jmax = ev["jornada"].max()
    mid_j = (jmax + 1) // 2 if pd.notna(jmax) else 13
    goals = ev[(ev["is_goal"] == 1) & (~ev["match_id"].isin(excluded))].copy()
    goals = goals.sort_values(["match_id", "event_index"]).reset_index(drop=True)
    runs = []
    for mid, g in goals.groupby("match_id", sort=False):
        g = g.sort_values("event_index").reset_index(drop=True)
        home, away = g.iloc[0]["equipo_local"], g.iloc[0]["equipo_visitante"]
        jr = int(g.iloc[0]["jornada"]) if pd.notna(g.iloc[0]["jornada"]) else 0
        i = 0
        while i < len(g):
            team = g.loc[i, "event_equipo"]
            side = g.loc[i, "event_side"]
            opp = away if side == "local" else home
            s = e = i
            while e + 1 < len(g) and g.loc[e + 1, "event_equipo"] == team:
                e += 1
            L = e - s + 1
            if L >= min_goals:
                start, end = g.loc[s], g.loc[e]
                if side == "local":
                    stp = int(start["marcador_local"]) - 1; sop = int(start["marcador_visitante"])
                else:
                    stp = int(start["marcador_visitante"]) - 1; sop = int(start["marcador_local"])
                ss, es = start["seconds"], end["seconds"]
                dur = max(0, int(es) - int(ss)) if pd.notna(ss) and pd.notna(es) else np.nan
                runs.append({"match_id": mid, "jornada": jr,
                             "phase": "Primera vuelta" if jr <= mid_j else "Segunda vuelta",
                             "team": team, "opponent": opp, "home_away": side,
                             "goals_consecutive": L, "type_momentum": classify(L),
                             "duration_seconds": dur,
                             "score_state_start": score_state(stp, sop)})
            i = e + 1
    return pd.DataFrame(runs)


# --------------------------------------------------------------------------- #
# Metricas de competicion / equipo
# --------------------------------------------------------------------------- #
def team_kpis(ev, matches, runs, team) -> dict:
    m = matches[(matches["home_team"] == team) | (matches["away_team"] == team)]
    pj = len(m); pg = pe = pp = gf = gc = 0
    for _, r in m.iterrows():
        hg, ag = int(r["home_goals"]), int(r["away_goals"])
        if r["home_team"] == team:
            gf += hg; gc += ag; d = hg - ag
        else:
            gf += ag; gc += hg; d = ag - hg
        pg += d > 0; pe += d == 0; pp += d < 0
    fav = runs[runs["team"] == team]; con = runs[runs["opponent"] == team]
    return {
        "PJ": pj, "PG": pg, "PE": pe, "PP": pp,
        "Win_pct": round(pg / pj * 100, 1) if pj else 0,
        "GF": gf, "GC": gc, "DifG": gf - gc,
        "GF_avg": round(gf / pj, 1) if pj else 0, "GC_avg": round(gc / pj, 1) if pj else 0,
        "rachas_fav": len(fav), "rachas_con": len(con),
        "ratio": round(len(fav) / len(con), 2) if len(con) else None,
        "racha_max": int(fav["goals_consecutive"].max()) if len(fav) else 0,
    }


# ---- Figuras de EQUIPO ----
FRANJAS = [f"{i}-{i+5}'" for i in range(0, 60, 5)]


def _franja(min_):
    idx = min(int(min_ // 5), 11)
    return FRANJAS[idx]


def fig_rachas_intensidad(runs, team):
    fav = runs[runs["team"] == team]; con = runs[runs["opponent"] == team]
    cats = [(2, "+2"), (3, "+3"), (4, "+4"), (5, ">=+5")]
    fv = [int((fav["goals_consecutive"] == c).sum()) if c < 5 else int((fav["goals_consecutive"] >= 5).sum()) for c, _ in cats]
    cv = [int((con["goals_consecutive"] == c).sum()) if c < 5 else int((con["goals_consecutive"] >= 5).sum()) for c, _ in cats]
    lab = [l for _, l in cats]
    fig = go.Figure()
    fig.add_bar(x=lab, y=fv, name="A favor", marker_color=GOLD)
    fig.add_bar(x=lab, y=cv, name="En contra", marker_color=NEG)
    return _layout(fig, "Rachas por intensidad")


def fig_goles_franja(ev, team):
    mids = ev[(ev["equipo_local"] == team) | (ev["equipo_visitante"] == team)]["match_id"].unique()
    g = ev[(ev["match_id"].isin(mids)) & (ev["is_goal"] == 1)].dropna(subset=["seconds"]).copy()
    g["favor"] = g["event_equipo"] == team
    g["franja"] = (g["seconds"] / 60).apply(_franja)
    gf = g[g["favor"]].groupby("franja").size().reindex(FRANJAS).fillna(0)
    gc = g[~g["favor"]].groupby("franja").size().reindex(FRANJAS).fillna(0)
    fig = go.Figure()
    fig.add_bar(x=FRANJAS, y=gf.values, name="A favor", marker_color=GOLD)
    fig.add_bar(x=FRANJAS, y=gc.values, name="En contra", marker_color=NEG)
    return _layout(fig, "Goles por franja de 5 minutos")


def fig_evolucion(ev, team):
    mids = ev[(ev["equipo_local"] == team) | (ev["equipo_visitante"] == team)]["match_id"].unique()
    g = ev[(ev["match_id"].isin(mids)) & (ev["is_goal"] == 1)].dropna(subset=["seconds"]).copy()
    g["is_local"] = g["equipo_local"] == team
    g["diff"] = np.where(g["is_local"], g["marcador_local"] - g["marcador_visitante"],
                         g["marcador_visitante"] - g["marcador_local"])
    cps = np.arange(5, 65, 5)
    rows = []
    for mid, gg in g.groupby("match_id"):
        gg = gg.sort_values("seconds")
        rows.append([(gg[gg["seconds"] <= c * 60]["diff"].iloc[-1]
                      if len(gg[gg["seconds"] <= c * 60]) else 0) for c in cps])
    arr = np.array(rows, float)
    mean = arr.mean(0); std = arr.std(0)
    fig = go.Figure()
    fig.add_scatter(x=cps, y=mean + std, mode="lines", line=dict(width=0), showlegend=False,
                    hoverinfo="skip")
    fig.add_scatter(x=cps, y=mean - std, mode="lines", line=dict(width=0), fill="tonexty",
                    fillcolor="rgba(254,194,0,0.12)", name="±1σ", hoverinfo="skip")
    fig.add_scatter(x=cps, y=mean, mode="lines+markers", line=dict(color=GOLD, width=3),
                    marker=dict(size=7, color=GOLD2), name="Diferencial medio")
    fig.add_hline(y=0, line=dict(color="rgba(255,255,255,0.3)", width=1))
    return _layout(fig, f"Evolución del diferencial de gol (media {len(mids)} partidos)")


def fig_parciales(ev, team):
    """Diferencia media de gol por parcial de 5' (mini-partido)."""
    mids = ev[(ev["equipo_local"] == team) | (ev["equipo_visitante"] == team)]["match_id"].unique()
    g = ev[(ev["match_id"].isin(mids)) & (ev["is_goal"] == 1)].dropna(subset=["seconds"]).copy()
    g["favor"] = g["event_equipo"] == team
    g["franja"] = (g["seconds"] / 60).apply(_franja)
    tg = pd.crosstab(g.loc[g["favor"], "match_id"], g.loc[g["favor"], "franja"]).reindex(index=mids, columns=FRANJAS, fill_value=0)
    og = pd.crosstab(g.loc[~g["favor"], "match_id"], g.loc[~g["favor"], "franja"]).reindex(index=mids, columns=FRANJAS, fill_value=0)
    seg = tg - og
    mean_seg = seg.mean(0).reindex(FRANJAS)
    colors = [GOLD if v > 0 else (NEG if v < 0 else GREY) for v in mean_seg.values]
    fig = go.Figure()
    fig.add_bar(x=FRANJAS, y=mean_seg.values, marker_color=colors,
                text=[f"{v:+.2f}" for v in mean_seg.values], textposition="outside",
                textfont=dict(size=10))
    fig.add_hline(y=0, line=dict(color="rgba(255,255,255,0.3)", width=1))
    won = int((seg > 0).sum().sum()); drew = int((seg == 0).sum().sum()); lost = int((seg < 0).sum().sum())
    _layout(fig, "Diferencia media por parcial de 5' (mini-partido)")
    return fig, (won, drew, lost)


def fig_donut_parciales(won, drew, lost):
    fig = go.Figure(go.Pie(labels=["Ganados", "Empatados", "Perdidos"], values=[won, drew, lost],
                           hole=0.55, marker=dict(colors=[GOLD, GREY, NEG]),
                           textinfo="label+percent", textfont=dict(color=NAVY, size=12)))
    return _layout(fig, f"Reparto de parciales de 5' ({won+drew+lost})")


def fig_diff_jornada(ev, matches, team):
    m = matches[(matches["home_team"] == team) | (matches["away_team"] == team)].copy()
    m["diff"] = np.where(m["home_team"] == team, m["home_goals"] - m["away_goals"],
                         m["away_goals"] - m["home_goals"])
    m = m.sort_values("jornada")
    colors = [GOLD if d > 0 else (NEG if d < 0 else GREY) for d in m["diff"]]
    fig = go.Figure()
    fig.add_bar(x=m["jornada"].astype(str), y=m["diff"], marker_color=colors)
    fig.add_hline(y=0, line=dict(color="rgba(255,255,255,0.3)", width=1))
    return _layout(fig, "Diferencial final por jornada")


def fig_top_scorers(ev, team, n=10):
    mids = ev[(ev["equipo_local"] == team) | (ev["equipo_visitante"] == team)]["match_id"].unique()
    g = ev[(ev["match_id"].isin(mids)) & (ev["is_goal"] == 1) &
           (ev["event_equipo"] == team) & (ev["jugador"] != "")]
    top = g["jugador"].str.strip().str.title().value_counts().head(n)[::-1]
    fig = go.Figure(go.Bar(x=top.values, y=top.index, orientation="h", marker_color=GOLD,
                           text=top.values, textposition="outside", textfont=dict(size=11)))
    return _layout(fig, "Top goleadores del equipo", height=380)


def fig_estado_marcador(runs, team):
    fav = runs[runs["team"] == team]
    ss = fav["score_state_start"].value_counts().reindex(["winning", "drawing", "losing"]).fillna(0)
    fig = go.Figure(go.Bar(x=["Ganando", "Empate", "Perdiendo"], y=ss.values,
                           marker_color=[GOLD, GREY, NEG],
                           text=[int(v) for v in ss.values], textposition="outside"))
    return _layout(fig, "Rachas a favor según marcador")


# ---- Figuras de COMPETICION ----
def competition_table(ev, matches, runs) -> pd.DataFrame:
    teams = sorted(set(matches["home_team"]) | set(matches["away_team"]))
    rows = []
    for t in teams:
        k = team_kpis(ev, matches, runs, t)
        rows.append({"Equipo": t, "PJ": k["PJ"], "PG": k["PG"], "PE": k["PE"], "PP": k["PP"],
                     "GF": k["GF"], "GC": k["GC"], "Dif": k["DifG"], "Win%": k["Win_pct"],
                     "Rachas+": k["rachas_fav"], "Rachas-": k["rachas_con"], "Ratio": k["ratio"]})
    df = pd.DataFrame(rows).sort_values(["PG", "Dif"], ascending=False).reset_index(drop=True)
    df.index = df.index + 1
    return df


def fig_ratio_winrate(ev, matches, runs):
    df = competition_table(ev, matches, runs).dropna(subset=["Ratio"])
    fig = go.Figure(go.Scatter(
        x=df["Ratio"], y=df["Win%"], mode="markers+text", text=df["Equipo"],
        textposition="top center", textfont=dict(size=9, color=GREY),
        marker=dict(size=14, color=df["Win%"], colorscale=[[0, NEG], [1, GOLD]],
                    line=dict(width=1, color=WHITE))))
    fig.add_vline(x=1.0, line=dict(color="rgba(255,255,255,0.25)", dash="dash"))
    _layout(fig, "Ratio de momentum vs % victorias", height=420)
    fig.update_xaxes(title="Ratio rachas (favor / contra)")
    fig.update_yaxes(title="% victorias")
    return fig
