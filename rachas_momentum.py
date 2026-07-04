#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Analisis de RACHAS (scoring runs / momentum) para una competicion de balonmano,
recreando la estrategia usada en el proyecto EHF CL de Sergio, pero a partir del
play-by-play descargado con descargar_pbp.py (playbyplay.csv).

Definicion operativa de momentum (identica a la del modelo original):
    Racha = goles consecutivos de un mismo equipo sin gol intermedio del rival.
    Se registran rachas de longitud >= 2 goles.
        Bajo (+2) | Moderado (+3) | Alto (+4) | Muy alto (>=+5)

Genera:
    rachas_momentum.xlsx  -> hojas MATCHES, EVENTS, SCORING_RUNS, TEAM_SUMMARY, QC
    graficos/*.png        -> panel_momentum, momentum_vs_winrate,
                             heatmap_intensidad, top_goleadores
"""

from __future__ import annotations

import os
import unicodedata

import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns

sns.set_theme(style="whitegrid", palette="deep")

BASE = r"C:\Users\algog\Downloads\Rachas RFEBM"
CSV = os.path.join(BASE, "playbyplay.csv")
OUT_XLSX = os.path.join(BASE, "rachas_momentum.xlsx")
OUTDIR = os.path.join(BASE, "graficos")
os.makedirs(OUTDIR, exist_ok=True)

MIN_GOALS = 2


# --------------------------------------------------------------------------- #
# Utilidades
# --------------------------------------------------------------------------- #
def de(s):
    return unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()


# Nombres cortos para los graficos (solo display)
SHORT = {
    "CASA ALVAREZ CIUDAD IMPERIAL": "Casa Alvarez",
    "HELVETIA MONTEQUINTO": "Helvetia Montequinto",
    "CLUB BALONMANO ALCOBENDAS": "Alcobendas",
    "UCAM BM MURCIA": "UCAM Murcia",
    "MELILLA CIUDAD DEL DEPORTE BM T- MARAVILLA": "Melilla",
    "GESTORIA BRAVO COLEGIO SAN FRANCISCO DE ASIS MIJAS": "SFco. Asis Mijas",
    "CLUB BM ESTUDIANTES": "Estudiantes",
    "CASERIO CIUDAD REAL": "Caserio C. Real",
    "C.D URCI ALMERIA": "Urci Almeria",
    "MADRID BASE VILLAVERDE": "Madrid Base Villaverde",
    "DEZA CBM": "Deza CBM",
    "BM TORREJON": "BM Torrejon",
    "AYTO CARRION - BM POZUELO DE CVA.": "Pozuelo de Cva.",
    "AGRINOVA ALMERIA ACTIVA ROQUETAS": "Roquetas",
    # Segunda Division Nacional Masculina - Grupo A
    "BM.CARBONERAS": "Carboneras",
    "CLUB BALONMANO CANTERA SUR": "Cantera Sur",
    "CRESTANEVADA BM DOMCA CULLAR VEGA": "Crestanevada Cullar",
    "ONE EDEN COLEGIO SAN FRANCISCO DE ASIS MIJAS": "One Eden Mijas",
    "BM. CIUDAD DE GRANADA": "Cdad. de Granada",
    "SANO ANTEQUERA BM TORCAL": "Antequera Torcal",
    "C.D AGRINOVA BM VICAR": "Agrinova Vicar",
    "MOMENTO BALONMANO MARACENA": "Maracena",
}


def short(name):
    return SHORT.get(str(name), de(name))


def classify_momentum(n: int) -> str:
    if n == 2:
        return "Bajo (+2)"
    if n == 3:
        return "Moderado (+3)"
    if n == 4:
        return "Alto (+4)"
    if n >= 5:
        return "Muy alto (>=+5)"
    return "No momentum"


def score_state(a: int, b: int) -> str:
    if a > b:
        return "winning"
    if a == b:
        return "drawing"
    return "losing"


def to_seconds(minuto: str, bloque: str):
    """Convierte mm:ss + parte en segundos absolutos de partido."""
    if not isinstance(minuto, str) or ":" not in minuto:
        return None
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
        return None


# --------------------------------------------------------------------------- #
# Carga y normalizacion de eventos
# --------------------------------------------------------------------------- #
def load_events() -> pd.DataFrame:
    df = pd.read_csv(CSV, dtype=str).fillna("")
    df["jornada"] = pd.to_numeric(df["jornada"], errors="coerce")
    df["event_index"] = pd.to_numeric(df["event_index"], errors="coerce")
    df["marcador_local"] = pd.to_numeric(df["marcador_local"], errors="coerce")
    df["marcador_visitante"] = pd.to_numeric(df["marcador_visitante"], errors="coerce")
    df["is_goal"] = (df["tipo_evento"] == "Gol").astype(int)
    df["seconds"] = [to_seconds(m, b) for m, b in zip(df["minuto"], df["bloque"])]
    jmax = df["jornada"].max()
    mid = (jmax + 1) // 2 if pd.notna(jmax) else 13
    df["phase"] = df["jornada"].apply(
        lambda j: "Primera vuelta" if pd.notna(j) and j <= mid else "Segunda vuelta")
    return df


# --------------------------------------------------------------------------- #
# MATCHES (resultado final, ganador, fase)
# --------------------------------------------------------------------------- #
def build_matches(ev: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for mid, g in ev.groupby("match_id", sort=False):
        r0 = g.iloc[0]
        hg = pd.to_numeric(r0["resultado_local"], errors="coerce")
        ag = pd.to_numeric(r0["resultado_visitante"], errors="coerce")
        # respaldo: ultimo marcador acumulado
        if pd.isna(hg):
            hg = g["marcador_local"].max()
        if pd.isna(ag):
            ag = g["marcador_visitante"].max()
        hg, ag = int(hg), int(ag)
        home, away = r0["equipo_local"], r0["equipo_visitante"]
        winner = home if hg > ag else (away if ag > hg else None)
        rows.append({
            "match_id": mid,
            "jornada": int(r0["jornada"]),
            "phase": r0["phase"],
            "fecha": r0["fecha"],
            "home_team": home,
            "away_team": away,
            "home_goals": hg,
            "away_goals": ag,
            "winner": winner,
            "draw": int(hg == ag),
            "goal_difference_abs": abs(hg - ag),
        })
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# SCORING RUNS (rachas de goles consecutivos)
# --------------------------------------------------------------------------- #
def unreliable_matches(ev: pd.DataFrame, thr=0.30) -> set:
    """Partidos cuyos goles no tienen orden cronologico fiable.

    Si una fraccion alta de goles carece de minuto, el orden por event_index
    puede agrupar todos los goles de un equipo (racha ficticia). Se excluyen
    del calculo de rachas y se registran en QC.
    """
    g = ev[ev["is_goal"] == 1].copy()
    g["nomin"] = g["seconds"].isna()
    frac = g.groupby("match_id")["nomin"].mean()
    return set(frac[frac > thr].index)


def build_scoring_runs(ev: pd.DataFrame, matches: pd.DataFrame, excluded: set,
                       min_goals=MIN_GOALS) -> pd.DataFrame:
    phase_map = dict(zip(matches["match_id"], matches["phase"]))
    jor_map = dict(zip(matches["match_id"], matches["jornada"]))

    goals = ev[(ev["is_goal"] == 1) & (~ev["match_id"].isin(excluded))].copy()
    goals = goals.sort_values(["match_id", "event_index"]).reset_index(drop=True)

    runs = []
    for mid, g in goals.groupby("match_id", sort=False):
        g = g.sort_values("event_index").reset_index(drop=True)
        home = g.iloc[0]["equipo_local"]
        away = g.iloc[0]["equipo_visitante"]
        i, rc = 0, 0
        while i < len(g):
            team = g.loc[i, "event_equipo"]
            side = g.loc[i, "event_side"]
            opp = away if side == "local" else home
            s = e = i
            while e + 1 < len(g) and g.loc[e + 1, "event_equipo"] == team:
                e += 1
            L = e - s + 1
            if L >= min_goals:
                rc += 1
                start, end = g.loc[s], g.loc[e]
                # marcador del equipo de la racha antes/despues
                if side == "local":
                    stp = int(start["marcador_local"]) - 1
                    sop = int(start["marcador_visitante"])
                    etp = int(end["marcador_local"])
                    eop = int(end["marcador_visitante"])
                else:
                    stp = int(start["marcador_visitante"]) - 1
                    sop = int(start["marcador_local"])
                    etp = int(end["marcador_visitante"])
                    eop = int(end["marcador_local"])
                ss, es = start["seconds"], end["seconds"]
                dur = max(0, int(es) - int(ss)) if pd.notna(ss) and pd.notna(es) else None
                runs.append({
                    "run_id": f"{mid}_SR{rc:03d}",
                    "match_id": mid,
                    "jornada": jor_map.get(mid),
                    "phase": phase_map.get(mid),
                    "team": team,
                    "opponent": opp,
                    "home_away": side,
                    "start_time": start["minuto"],
                    "end_time": end["minuto"],
                    "start_bloque": start["bloque"],
                    "end_bloque": end["bloque"],
                    "start_seconds": ss,
                    "end_seconds": es,
                    "duration_seconds": dur,
                    "goals_consecutive": L,
                    "differential_run": L,
                    "type_momentum": classify_momentum(L),
                    "score_team_pre": stp,
                    "score_opponent_pre": sop,
                    "score_team_post": etp,
                    "score_opponent_post": eop,
                    "score_diff_start": stp - sop,
                    "score_diff_end": etp - eop,
                    "score_state_start": score_state(stp, sop),
                    "score_state_end": score_state(etp, eop),
                    "end_reason": "opponent_goal" if e + 1 < len(g) else "end_match",
                })
            i = e + 1
    return pd.DataFrame(runs)


# --------------------------------------------------------------------------- #
# TEAM SUMMARY
# --------------------------------------------------------------------------- #
def build_team_summary(runs: pd.DataFrame, matches: pd.DataFrame) -> pd.DataFrame:
    teams = sorted(set(runs["team"].dropna()) | set(runs["opponent"].dropna()))
    rows = []
    for team in teams:
        pos = runs[runs["team"] == team]
        neg = runs[runs["opponent"] == team]
        mp, mn = len(pos), len(neg)
        m = matches[(matches["home_team"] == team) | (matches["away_team"] == team)]
        pj = len(m)
        pg = pe = pp = gf = gc = 0
        for _, r in m.iterrows():
            hg, ag = int(r["home_goals"]), int(r["away_goals"])
            if r["home_team"] == team:
                gf += hg; gc += ag; res = hg - ag
            else:
                gf += ag; gc += hg; res = ag - hg
            pg += res > 0; pe += res == 0; pp += res < 0
        rows.append({
            "team": team,
            "PJ": pj, "PG": pg, "PE": pe, "PP": pp,
            "Win_pct": round(pg / pj * 100, 2) if pj else None,
            "GF": gf, "GC": gc, "DifG": gf - gc,
            "Momentum_Pos": mp, "Momentum_Neg": mn,
            "Ratio_Momentum": round(mp / mn, 3) if mn else None,
            "Mom_Bajo_Pos": int((pos["goals_consecutive"] == 2).sum()),
            "Mom_Moderado_Pos": int((pos["goals_consecutive"] == 3).sum()),
            "Mom_Alto_Pos": int((pos["goals_consecutive"] == 4).sum()),
            "Mom_MuyAlto_Pos": int((pos["goals_consecutive"] >= 5).sum()),
            "Mom_Bajo_Neg": int((neg["goals_consecutive"] == 2).sum()),
            "Mom_Moderado_Neg": int((neg["goals_consecutive"] == 3).sum()),
            "Mom_Alto_Neg": int((neg["goals_consecutive"] == 4).sum()),
            "Mom_MuyAlto_Neg": int((neg["goals_consecutive"] >= 5).sum()),
            "Intensity_Mean_Pos": round(pos["goals_consecutive"].mean(), 3) if mp else None,
            "Intensity_Max_Pos": int(pos["goals_consecutive"].max()) if mp else None,
            "Duration_Mean_Pos_Seg": round(pos["duration_seconds"].dropna().mean(), 1) if pos["duration_seconds"].notna().any() else None,
            "ScoringRuns_per_match": round(mp / pj, 3) if pj else None,
        })
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# GRAFICOS
# --------------------------------------------------------------------------- #
def graficos(runs, team, ev, titulo):
    runs = runs.copy()
    team = team.copy()
    runs["team"] = runs["team"].map(de)
    runs["opponent"] = runs["opponent"].map(de)
    team["team"] = team["team"].map(short)

    # ---- Panel resumen 2x3 ----
    fig, axes = plt.subplots(2, 3, figsize=(22, 12))
    fig.suptitle(f"Rachas / momentum competitivo - {titulo}", fontsize=17, fontweight="bold")

    t = team.sort_values("Momentum_Pos", ascending=True)
    axes[0, 0].barh(t["team"], t["Momentum_Pos"], color=sns.color_palette("crest", len(t)))
    axes[0, 0].set_title("Rachas A FAVOR por equipo")
    axes[0, 0].set_xlabel("N.o de scoring runs")

    order = ["Bajo (+2)", "Moderado (+3)", "Alto (+4)", "Muy alto (>=+5)"]
    vc = runs["type_momentum"].value_counts().reindex(order).fillna(0)
    axes[0, 1].bar(range(len(vc)), vc.values, color=sns.color_palette("flare", len(vc)))
    axes[0, 1].set_xticks(range(len(vc)))
    axes[0, 1].set_xticklabels(["+2", "+3", "+4", ">=+5"])
    axes[0, 1].set_title("Distribucion de intensidad de racha")
    axes[0, 1].set_ylabel("N.o de rachas")
    for i, v in enumerate(vc.values):
        axes[0, 1].text(i, v, str(int(v)), ha="center", va="bottom")

    t2 = team.dropna(subset=["Ratio_Momentum"]).sort_values("Ratio_Momentum")
    colors = ["#c0392b" if r < 1 else "#27ae60" for r in t2["Ratio_Momentum"]]
    axes[0, 2].barh(t2["team"], t2["Ratio_Momentum"], color=colors)
    axes[0, 2].axvline(1.0, color="black", ls="--", lw=1)
    axes[0, 2].set_title("Ratio momentum (a favor / en contra)")
    axes[0, 2].set_xlabel("Ratio (>1 = domina)")

    ss = runs["score_state_start"].value_counts().reindex(["winning", "drawing", "losing"]).fillna(0)
    axes[1, 0].bar(["Ganando", "Empate", "Perdiendo"], ss.values,
                   color=["#2980b9", "#95a5a6", "#e67e22"])
    axes[1, 0].set_title("Estado del marcador al INICIAR la racha")
    axes[1, 0].set_ylabel("N.o de rachas")
    for i, v in enumerate(ss.values):
        axes[1, 0].text(i, v, str(int(v)), ha="center", va="bottom")

    pc = runs["phase"].map(de).value_counts()
    axes[1, 1].bar(range(len(pc)), pc.values, color=sns.color_palette("mako", len(pc)))
    axes[1, 1].set_xticks(range(len(pc)))
    axes[1, 1].set_xticklabels(pc.index, rotation=20, ha="right", fontsize=8)
    axes[1, 1].set_title("Rachas por fase de la competicion")
    axes[1, 1].set_ylabel("N.o de rachas")

    dur = runs["duration_seconds"].dropna()
    axes[1, 2].hist(dur, bins=30, color="#8e44ad", alpha=0.8)
    axes[1, 2].set_title("Duracion de las rachas (segundos)")
    axes[1, 2].set_xlabel("Segundos")
    axes[1, 2].set_ylabel("Frecuencia")
    if len(dur):
        axes[1, 2].axvline(dur.median(), color="red", ls="--",
                           label=f"mediana={dur.median():.0f}s")
        axes[1, 2].legend()

    plt.tight_layout(rect=[0, 0, 1, 0.96], w_pad=3.0, h_pad=3.5)
    plt.savefig(os.path.join(OUTDIR, "panel_momentum.png"), dpi=130)
    plt.close()
    print("panel_momentum.png")

    # ---- Ratio momentum vs Win% ----
    fig, ax = plt.subplots(figsize=(11, 7))
    sns.scatterplot(data=team, x="Ratio_Momentum", y="Win_pct", s=140,
                    hue="team", legend=False, ax=ax)
    for _, r in team.iterrows():
        ax.annotate(r["team"], (r["Ratio_Momentum"], r["Win_pct"]),
                    fontsize=8, xytext=(4, 4), textcoords="offset points")
    ax.axvline(1.0, color="grey", ls="--")
    ax.set_title("Ratio de momentum vs % de victorias")
    ax.set_xlabel("Ratio de momentum (a favor / en contra)")
    ax.set_ylabel("% de victorias")
    plt.tight_layout()
    plt.savefig(os.path.join(OUTDIR, "momentum_vs_winrate.png"), dpi=130)
    plt.close()
    print("momentum_vs_winrate.png")

    # ---- Heatmap intensidad ----
    cols = ["Mom_Bajo_Pos", "Mom_Moderado_Pos", "Mom_Alto_Pos", "Mom_MuyAlto_Pos"]
    h = team.set_index("team")[cols].sort_values("Mom_MuyAlto_Pos", ascending=False)
    h.columns = ["+2", "+3", "+4", ">=+5"]
    fig, ax = plt.subplots(figsize=(9, 9))
    sns.heatmap(h, annot=True, fmt="d", cmap="YlOrRd", ax=ax, cbar_kws={"label": "N.o rachas"})
    ax.set_title("Rachas a favor por intensidad y equipo")
    ax.set_ylabel("")
    plt.tight_layout()
    plt.savefig(os.path.join(OUTDIR, "heatmap_intensidad.png"), dpi=130)
    plt.close()
    print("heatmap_intensidad.png")

    # ---- Top goleadoras ----
    goles = ev[(ev["is_goal"] == 1) & (ev["jugador"] != "")].copy()
    goles["jugador"] = goles["jugador"].map(de).str.strip()
    top = goles["jugador"].value_counts().head(15)[::-1]
    fig, ax = plt.subplots(figsize=(11, 8))
    ax.barh(top.index, top.values, color=sns.color_palette("viridis", len(top)))
    ax.set_title("Top 15 goleadoras de la competicion")
    ax.set_xlabel("Goles")
    for i, v in enumerate(top.values):
        ax.text(v, i, " " + str(int(v)), va="center")
    plt.tight_layout()
    plt.savefig(os.path.join(OUTDIR, "top_goleadores.png"), dpi=130)
    plt.close()
    print("top_goleadores.png")


# --------------------------------------------------------------------------- #
def main():
    print("Cargando play-by-play...")
    ev = load_events()
    titulo = f"{ev.iloc[0]['competicion']} - {ev.iloc[0]['grupo']} {ev.iloc[0]['temporada']}"

    matches = build_matches(ev)
    excluded = unreliable_matches(ev)
    runs = build_scoring_runs(ev, matches, excluded)
    team = build_team_summary(runs, matches)
    team = team.sort_values("Momentum_Pos", ascending=False).reset_index(drop=True)

    qc = pd.DataFrame([
        {"metric": "Partidos", "value": matches["match_id"].nunique()},
        {"metric": "Partidos excluidos (orden no fiable)", "value": len(excluded)},
        {"metric": "Eventos", "value": len(ev)},
        {"metric": "Goles", "value": int(ev["is_goal"].sum())},
        {"metric": "Scoring runs (>=2)", "value": len(runs)},
        {"metric": "Racha maxima", "value": int(runs["goals_consecutive"].max())},
        {"metric": "Goles medios/racha", "value": round(runs["goals_consecutive"].mean(), 2)},
    ])
    if excluded:
        qc = pd.concat([qc, pd.DataFrame(
            [{"metric": "  -> match_id excluido", "value": m} for m in sorted(excluded)]
        )], ignore_index=True)

    with pd.ExcelWriter(OUT_XLSX, engine="openpyxl") as w:
        matches.to_excel(w, "MATCHES", index=False)
        ev.to_excel(w, "EVENTS", index=False)
        runs.to_excel(w, "SCORING_RUNS", index=False)
        team.to_excel(w, "TEAM_SUMMARY", index=False)
        qc.to_excel(w, "QC", index=False)
    print("Excel:", OUT_XLSX)
    print(qc.to_string(index=False))

    print("\nGenerando graficos...")
    graficos(runs, team, ev, de(titulo))
    print("\nGraficos en:", OUTDIR)


if __name__ == "__main__":
    main()
