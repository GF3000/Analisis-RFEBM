import pbp_core as core, time, sys
ids=["1031241","1031242","1031243","1031244","1031245","1031246"]
flat={g["id"]:g for g in core.flatten_tree(core.get_competition_tree("9999"),"9999")}
t0=time.time()
for gid in ids:
    g=flat[gid]; params=g["params"]
    def prog(f,txt): 
        pass
    ta=time.time()
    meta,filas=core.download_competition(params, pausa=0.25)
    core.save_competition(params,meta,filas)
    try: core.download_escudos(params)
    except Exception as e: print("  escudos err",e)
    npart=len({r["match_id"] for r in filas})
    print(f"[{gid}] {g['grupo']}: {npart} partidos, {len(filas)} filas en {time.time()-ta:.0f}s", flush=True)
print(f"TOTAL 6 grupos en {(time.time()-t0)/60:.1f} min", flush=True)
