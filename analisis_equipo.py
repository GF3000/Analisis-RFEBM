#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Dashboard analitico de un equipo concreto a partir del play-by-play
(playbyplay.csv) y las rachas (rachas_momentum.xlsx -> SCORING_RUNS).

Genera graficos/analisis_<equipo>.png con:
    1. Rachas por intensidad: a favor vs en contra
    2. Goles por franja de 5 min: a favor vs en contra
    3. Evolucion del diferencial medio de gol (cada 5 min)
    4. Rachas a favor segun estado del marcador
    5. Top goleadores del equipo
    6. Diferencial final por jornada (V/E/D)
"""

import os
import re
import unicodedata

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns

sns.set_theme(style="whitegrid", palette="deep")

BASE = r"C:\Users\algog\Downloads\Rachas RFEBM"
CSV = os.path.join(BASE, "playbyplay.csv")
XLSX = os.path.join(BASE, "rachas_momentum.xlsx")
OUTDIR = os.path.join(BASE, "graficos")

TEAM = "CORAZONISTAS 2NM"              # equipo a analizar
TEAM_LABEL = "Corazonistas 2NM"        # titulo bonito

FAV = "#27ae60"     # a favor
CON = "#c0392b"     # en contra


def de(s):
    return unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()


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


def main():
    ev = pd.read_csv(CSV, dtype=str).fillna("")
    ev["seconds"] = [to_seconds(m, b) for m, b in zip(ev["minuto"], ev["bloque"])]
    ev["jornada"] = pd.to_numeric(ev["jornada"], errors="coerce")
    ev["marcador_local"] = pd.to_numeric(ev["marcador_local"], errors="coerce")
    ev["marcador_visitante"] = pd.to_numeric(ev["marcador_visitante"], errors="coerce")

    mids = ev[(ev["equipo_local"] == TEAM) | (ev["equipo_visitante"] == TEAM)]["match_id"].unique()
    tev = ev[ev["match_id"].isin(mids)].copy()
    tev["is_local"] = tev["equipo_local"] == TEAM

    # diferencial desde la perspectiva del equipo tras cada evento
    tev["diff_team"] = np.where(
        tev["is_local"],
        tev["marcador_local"] - tev["marcador_visitante"],
        tev["marcador_visitante"] - tev["marcador_local"])

    goals = tev[tev["tipo_evento"] == "Gol"].copy()
    goals["favor"] = goals["event_equipo"] == TEAM

    # ---------- SCORING RUNS ----------
    runs = pd.read_excel(XLSX, "SCORING_RUNS")
    fav_runs = runs[runs["team"] == TEAM]
    con_runs = runs[runs["opponent"] == TEAM]

    fig, axes = plt.subplots(3, 3, figsize=(22, 17))
    fig.suptitle(f"Análisis de rachas y momentum - {TEAM_LABEL}  (Temporada 2025/26)",
                 fontsize=18, fontweight="bold")

    # 1) Rachas por intensidad a favor vs en contra
    cats = [2, 3, 4, 5]
    labels = ["+2", "+3", "+4", ">=+5"]

    def dist(r):
        return [int((r["goals_consecutive"] == 2).sum()),
                int((r["goals_consecutive"] == 3).sum()),
                int((r["goals_consecutive"] == 4).sum()),
                int((r["goals_consecutive"] >= 5).sum())]

    fav_d, con_d = dist(fav_runs), dist(con_runs)
    x = np.arange(len(labels))
    w = 0.4
    axes[0, 0].bar(x - w / 2, fav_d, w, label="A favor", color=FAV)
    axes[0, 0].bar(x + w / 2, con_d, w, label="En contra", color=CON)
    axes[0, 0].set_xticks(x)
    axes[0, 0].set_xticklabels(labels)
    axes[0, 0].set_title("Rachas por intensidad")
    axes[0, 0].set_ylabel("N.º de rachas")
    axes[0, 0].legend()
    for i, (a, b) in enumerate(zip(fav_d, con_d)):
        axes[0, 0].text(i - w / 2, a, str(a), ha="center", va="bottom", fontsize=9)
        axes[0, 0].text(i + w / 2, b, str(b), ha="center", va="bottom", fontsize=9)

    # 2) Goles por franja de 5 min (a favor vs en contra)
    bins = np.arange(0, 60 + 5, 5)
    blabels = [f"{bins[i]}-{bins[i+1]}'" for i in range(len(bins) - 1)]
    gm = goals.dropna(subset=["seconds"]).copy()
    gm["min"] = gm["seconds"] / 60.0
    gm["franja"] = pd.cut(gm["min"], bins=bins, labels=blabels, right=False, include_lowest=True)
    gf = gm[gm["favor"]].groupby("franja", observed=False).size().reindex(blabels).fillna(0)
    gc = gm[~gm["favor"]].groupby("franja", observed=False).size().reindex(blabels).fillna(0)
    x2 = np.arange(len(blabels))
    axes[0, 1].bar(x2 - w / 2, gf.values, w, label="A favor", color=FAV)
    axes[0, 1].bar(x2 + w / 2, gc.values, w, label="En contra", color=CON)
    axes[0, 1].set_xticks(x2)
    axes[0, 1].set_xticklabels(blabels, rotation=45, ha="right", fontsize=8)
    axes[0, 1].set_title("Goles por franja de 5 minutos")
    axes[0, 1].set_ylabel("Goles (total temporada)")
    axes[0, 1].legend()

    # 3) Evolucion del diferencial medio cada 5 min
    checkpoints = np.arange(5, 60 + 5, 5)  # minutos
    per_match = []
    for mid, g in goals.dropna(subset=["seconds"]).groupby("match_id"):
        g = g.sort_values("seconds")
        row = []
        for cp in checkpoints:
            sub = g[g["seconds"] <= cp * 60]
            row.append(sub["diff_team"].iloc[-1] if len(sub) else 0)
        per_match.append(row)
    per_match = np.array(per_match, dtype=float)
    mean_diff = per_match.mean(axis=0)
    std_diff = per_match.std(axis=0)
    axes[0, 2].axhline(0, color="black", lw=1)
    axes[0, 2].plot(checkpoints, mean_diff, "-o", color="#2c3e50", lw=2, label="Diferencial medio")
    axes[0, 2].fill_between(checkpoints, mean_diff - std_diff, mean_diff + std_diff,
                            color="#2c3e50", alpha=0.15, label="±1 desv. típica")
    axes[0, 2].axvline(30, color="grey", ls="--", lw=1)
    axes[0, 2].set_title(f"Evolución del diferencial de gol (media de {len(mids)} partidos)")
    axes[0, 2].set_xlabel("Minuto de partido")
    axes[0, 2].set_ylabel("Goles (equipo - rival)")
    axes[0, 2].set_xticks(checkpoints)
    axes[0, 2].legend()

    # 4) Rachas a favor segun estado del marcador al iniciar
    ss = fav_runs["score_state_start"].value_counts().reindex(["winning", "drawing", "losing"]).fillna(0)
    axes[1, 0].bar(["Ganando", "Empate", "Perdiendo"], ss.values,
                   color=["#2980b9", "#95a5a6", "#e67e22"])
    axes[1, 0].set_title("Rachas A FAVOR según estado del marcador")
    axes[1, 0].set_ylabel("N.º de rachas")
    for i, v in enumerate(ss.values):
        axes[1, 0].text(i, v, str(int(v)), ha="center", va="bottom")

    # 5) Top goleadores del equipo
    gg = goals[goals["favor"] & (goals["jugador"] != "")].copy()
    gg["jugador"] = gg["jugador"].map(de).str.strip()
    top = gg["jugador"].value_counts().head(10)[::-1]
    axes[1, 1].barh(top.index, top.values, color=sns.color_palette("viridis", len(top)))
    axes[1, 1].set_title("Top 10 goleadores del equipo")
    axes[1, 1].set_xlabel("Goles")
    for i, v in enumerate(top.values):
        axes[1, 1].text(v, i, " " + str(int(v)), va="center", fontsize=9)

    # 6) Diferencial final por jornada (V/E/D)
    res = []
    for mid, g in tev.groupby("match_id"):
        r0 = g.iloc[0]
        hl = pd.to_numeric(r0["resultado_local"], errors="coerce")
        hv = pd.to_numeric(r0["resultado_visitante"], errors="coerce")
        if pd.isna(hl):
            hl = g["marcador_local"].max()
        if pd.isna(hv):
            hv = g["marcador_visitante"].max()
        is_local = r0["equipo_local"] == TEAM
        gfv = hl if is_local else hv
        gcv = hv if is_local else hl
        res.append({"jornada": int(r0["jornada"]), "diff": int(gfv - gcv),
                    "rival": r0["equipo_visitante"] if is_local else r0["equipo_local"]})
    rdf = pd.DataFrame(res).sort_values("jornada")
    colors = [FAV if d > 0 else (CON if d < 0 else "#95a5a6") for d in rdf["diff"]]
    axes[1, 2].bar(rdf["jornada"].astype(str), rdf["diff"], color=colors)
    axes[1, 2].axhline(0, color="black", lw=1)
    axes[1, 2].set_title("Diferencial final por jornada (verde=victoria)")
    axes[1, 2].set_xlabel("Jornada")
    axes[1, 2].set_ylabel("Diferencia de goles")
    pg = int((rdf["diff"] > 0).sum()); pe = int((rdf["diff"] == 0).sum()); pp = int((rdf["diff"] < 0).sum())
    axes[1, 2].text(0.02, 0.95, f"{pg}V - {pe}E - {pp}D", transform=axes[1, 2].transAxes,
                    fontsize=11, fontweight="bold", va="top",
                    bbox=dict(boxstyle="round", fc="white", ec="grey"))

    # ---- PARCIALES DE 5 MIN COMO MINI-PARTIDOS ----
    # Diferencia de goles del equipo en cada franja de 5 min de cada partido.
    tg = pd.crosstab(gm.loc[gm["favor"], "match_id"], gm.loc[gm["favor"], "franja"])
    og = pd.crosstab(gm.loc[~gm["favor"], "match_id"], gm.loc[~gm["favor"], "franja"])
    tg = tg.reindex(index=mids, columns=blabels, fill_value=0)
    og = og.reindex(index=mids, columns=blabels, fill_value=0)
    seg_diff = (tg - og)  # filas=partidos, columnas=franjas

    # 7) Diferencia media de gol por parcial de 5 min (mini-partido)
    mean_seg = seg_diff.mean(axis=0)
    scolors = [FAV if v > 0 else (CON if v < 0 else "#95a5a6") for v in mean_seg.values]
    axes[2, 0].bar(range(len(blabels)), mean_seg.values, color=scolors)
    axes[2, 0].axhline(0, color="black", lw=1)
    axes[2, 0].set_xticks(range(len(blabels)))
    axes[2, 0].set_xticklabels(blabels, rotation=45, ha="right", fontsize=8)
    axes[2, 0].set_title("Diferencia de gol media por parcial de 5' (mini-partido)")
    axes[2, 0].set_ylabel("Goles (equipo - rival)")
    for i, v in enumerate(mean_seg.values):
        axes[2, 0].text(i, v, f"{v:+.2f}", ha="center",
                        va="bottom" if v >= 0 else "top", fontsize=7)

    # 8) Balance de parciales ganados / empatados / perdidos por franja
    won = (seg_diff > 0).sum(axis=0)
    drew = (seg_diff == 0).sum(axis=0)
    lost = (seg_diff < 0).sum(axis=0)
    xb = np.arange(len(blabels))
    axes[2, 1].bar(xb, won.values, color=FAV, label="Ganado")
    axes[2, 1].bar(xb, drew.values, bottom=won.values, color="#95a5a6", label="Empatado")
    axes[2, 1].bar(xb, lost.values, bottom=(won.values + drew.values), color=CON, label="Perdido")
    axes[2, 1].set_xticks(xb)
    axes[2, 1].set_xticklabels(blabels, rotation=45, ha="right", fontsize=8)
    axes[2, 1].set_title("Balance de parciales de 5' (todos los partidos)")
    axes[2, 1].set_ylabel("N.º de parciales")
    axes[2, 1].legend(fontsize=8)

    # 9) Reparto global de mini-partidos (parciales) ganados/emp/perdidos
    tot_w, tot_d, tot_l = int(won.sum()), int(drew.sum()), int(lost.sum())
    tot = tot_w + tot_d + tot_l
    axes[2, 2].pie([tot_w, tot_d, tot_l],
                   labels=[f"Ganados\n{tot_w} ({tot_w/tot*100:.0f}%)",
                           f"Empatados\n{tot_d} ({tot_d/tot*100:.0f}%)",
                           f"Perdidos\n{tot_l} ({tot_l/tot*100:.0f}%)"],
                   colors=[FAV, "#95a5a6", CON], autopct="", startangle=90,
                   wedgeprops=dict(width=0.42, edgecolor="white"))
    axes[2, 2].set_title(f"Reparto de parciales de 5' ({tot} en total)")

    plt.tight_layout(rect=[0, 0, 1, 0.97], w_pad=3.0, h_pad=3.5)
    out = os.path.join(OUTDIR, f"analisis_{de(TEAM).replace(' ', '_').replace('.', '')}.png")
    plt.savefig(out, dpi=130)
    plt.close()
    print("Generado:", out)
    print(f"Resumen {TEAM_LABEL}: {pg}V {pe}E {pp}D | "
          f"rachas favor={len(fav_runs)} contra={len(con_runs)} | "
          f"diff medio min60={mean_diff[-1]:.2f}")


if __name__ == "__main__":
    main()
