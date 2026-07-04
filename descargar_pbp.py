#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Descarga el play-by-play (acta minuto a minuto) de TODA una competicion de
balonmano publicada en resultadosbalonmano.isquad.es (RFEBM) y lo vuelca en un
unico listado plano (CSV + JSON), una fila por evento.

Uso:
    python descargar_pbp.py

Configura la competicion en la seccion CONFIG (los parametros salen de la URL
de la pagina de resultados: competicion.php?...&id=...&id_categoria=...&id_competicion=...).
"""

import re
import csv
import json
import html
import time
import sys
from urllib.parse import urlencode

import requests
from requests.adapters import HTTPAdapter
try:
    from urllib3.util.retry import Retry
except Exception:  # pragma: no cover
    from requests.packages.urllib3.util.retry import Retry

# --------------------------------------------------------------------------- #
# CONFIG
# --------------------------------------------------------------------------- #
BASE = "https://resultadosbalonmano.isquad.es"
API = "https://balonmano.isquad.es"

# Parametros que identifican la competicion/grupo (copiados de la URL publica).
COMPETICION = {
    "seleccion": "0",
    "id": "1031584",
    "id_ambito": "0",
    "id_territorial": "21",
    "id_superficie": "1",
    "iframe": "0",
    "id_categoria": "2608",
    "id_competicion": "209539",
}

OUT_CSV = "playbyplay.csv"
OUT_JSON = "playbyplay.json"
PAUSA = 0.4          # segundos entre peticiones (cortesia)
SOLO_JORNADAS = None  # p.ej. [1, 2] para limitar; None = todas
# --------------------------------------------------------------------------- #

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) PBP-scraper/1.0",
    "Accept-Language": "es-ES,es;q=0.9",
}


def make_session():
    s = requests.Session()
    retry = Retry(
        total=5, connect=5, read=5, backoff_factor=0.8,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET", "POST"]),
    )
    ad = HTTPAdapter(max_retries=retry)
    s.mount("https://", ad)
    s.mount("http://", ad)
    s.headers.update(HEADERS)
    return s


def clean(s):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


# --------------------------------------------------------------------------- #
# 1) Descubrir metadatos de la competicion y lista de jornadas
# --------------------------------------------------------------------------- #
def url_competicion(jornada):
    params = dict(COMPETICION)
    params["jornada"] = str(jornada)
    return f"{BASE}/competicion.php?{urlencode(params)}"


def get_meta_y_jornadas(sess):
    """Devuelve (dict_nombres, lista_jornadas) leyendo la jornada 1."""
    r = sess.get(url_competicion(1), timeout=30)
    r.raise_for_status()
    d = r.text

    nombres = {}
    for m in re.finditer(r"<option value='([^']*)'\s+selected>\s*(.*?)</option>", d, re.S):
        txt = clean(m.group(2))
        if txt:
            nombres[m.group(1)] = txt

    jornadas = sorted({
        int(m.group(1))
        for m in re.finditer(r"capa_jornada[^>]*>\s*<a href='[^']*jornada=(\d+)", d)
    })
    meta = {
        "categoria": nombres.get(COMPETICION["id_categoria"], ""),
        "competicion": nombres.get(COMPETICION["id_competicion"], ""),
        "grupo": nombres.get(COMPETICION["id"], ""),
        "temporada": next((v for k, v in nombres.items() if "Temporada" in v), ""),
    }
    return meta, (jornadas or [1])


# --------------------------------------------------------------------------- #
# 2) Parsear los partidos de una jornada
# --------------------------------------------------------------------------- #
def parse_partidos(d):
    partidos = []
    # localizar cada fila <tr class="partido" ...>
    marcas = [m for m in re.finditer(
        r'class="partido"\s+data-id="(\d+)"\s+data-estado="([^"]*)"', d)]
    for i, m in enumerate(marcas):
        ini = m.start()
        fin = marcas[i + 1].start() if i + 1 < len(marcas) else ini + 6000
        block = d[ini:fin]

        # nombres + id de equipos (anclas con texto, no las de escudo)
        equipos = re.findall(
            r"<a[^>]*equipo\.php\?id_equipo=(\d+)[^>]*>\s*([^<][^>]*?)\s*</a>", block)
        if len(equipos) < 2:
            continue
        (idl, nl), (idv, nv) = equipos[0], equipos[1]

        # marcador
        rl = re.search(r"local'>\s*(\d+)?\s*</span>", block)
        rv = re.search(r"visitante'>\s*(\d+)?\s*</span>", block)
        res_l = rl.group(1) if rl and rl.group(1) else ""
        res_v = rv.group(1) if rv and rv.group(1) else ""

        # fecha / hora
        fh = re.search(r"<div class='negrita'>\s*([\d/]+)\s*</div>\s*<div>\s*([\d:]+)", block)
        fecha = fh.group(1) if fh else ""
        hora = fh.group(2) if fh else ""

        # campo
        cp = re.search(r'col-lugar.*?<span>\s*(.*?)\s*</span>', block, re.S)
        campo = clean(cp.group(1)) if cp else ""

        partidos.append({
            "match_id": m.group(1),
            "estado": m.group(2),
            "id_equipo_local": idl,
            "id_equipo_visitante": idv,
            "equipo_local": clean(nl),
            "equipo_visitante": clean(nv),
            "resultado_local": res_l,
            "resultado_visitante": res_v,
            "fecha": fecha,
            "hora": hora,
            "campo": campo,
        })
    return partidos


# --------------------------------------------------------------------------- #
# 3) Obtener el acta (token + eventos) de un partido
# --------------------------------------------------------------------------- #
def get_acta_token(sess, match_id):
    r = sess.get(f"{BASE}/acta.php?id_partido={match_id}", timeout=30)
    r.raise_for_status()
    m = re.search(r'data-token="([^"]+)"', r.text)
    return m.group(1) if m else None


def get_eventos(sess, match_id, token):
    url = f"{API}/json/api/call.php/resultados/actaLive?id_partido={match_id}&token={token}"
    r = sess.get(url, timeout=30)
    r.raise_for_status()
    try:
        js = r.json()
    except json.JSONDecodeError:
        return None, []
    if not js.get("status"):
        return None, []
    data = js.get("data", {})
    return data.get("partido"), data.get("eventos", [])


# --------------------------------------------------------------------------- #
# MAIN
# --------------------------------------------------------------------------- #
def main():
    sess = make_session()
    print("Leyendo metadatos de la competicion...")
    meta, jornadas = get_meta_y_jornadas(sess)
    print(f"  Categoria : {meta['categoria']}")
    print(f"  Competicion: {meta['competicion']}")
    print(f"  Grupo     : {meta['grupo']}")
    print(f"  Temporada : {meta['temporada']}")
    print(f"  Jornadas  : {jornadas[0]}..{jornadas[-1]} ({len(jornadas)})")

    if SOLO_JORNADAS:
        jornadas = [j for j in jornadas if j in SOLO_JORNADAS]

    filas = []
    n_part = 0
    for j in jornadas:
        try:
            r = sess.get(url_competicion(j), timeout=30)
            r.raise_for_status()
            partidos = parse_partidos(r.text)
        except Exception as e:
            print(f"  [J{j}] ERROR pagina jornada: {e}")
            continue
        print(f"  [J{j}] {len(partidos)} partidos")
        time.sleep(PAUSA)

        for p in partidos:
            n_part += 1
            match_name = f"{p['equipo_local']} - {p['equipo_visitante']}"
            base_row = {
                "temporada": meta["temporada"],
                "categoria": meta["categoria"],
                "competicion": meta["competicion"],
                "grupo": meta["grupo"],
                "jornada": j,
                "match_id": p["match_id"],
                "match_name": match_name,
                "fecha": p["fecha"],
                "hora": p["hora"],
                "campo": p["campo"],
                "estado": p["estado"],
                "equipo_local": p["equipo_local"],
                "equipo_visitante": p["equipo_visitante"],
                "id_equipo_local": p["id_equipo_local"],
                "id_equipo_visitante": p["id_equipo_visitante"],
                "resultado_local": p["resultado_local"],
                "resultado_visitante": p["resultado_visitante"],
            }

            token = None
            eventos = []
            try:
                token = get_acta_token(sess, p["match_id"])
                time.sleep(PAUSA)
                if token:
                    _, eventos = get_eventos(sess, p["match_id"], token)
            except Exception as e:
                print(f"    [{p['match_id']}] ERROR acta: {e}")
            time.sleep(PAUSA)

            if not eventos:
                # partido sin acta (no jugado / sin datos): 1 fila resumen
                row = dict(base_row)
                row.update({
                    "event_index": "", "minuto": "", "bloque": "",
                    "tipo_evento": "", "id_tipo_evento": "",
                    "jugador": "", "id_jugador": "",
                    "event_id_equipo": "", "event_side": "", "event_equipo": "",
                    "marcador_local": "", "marcador_visitante": "",
                })
                filas.append(row)
                continue

            gl = gv = 0
            for idx, e in enumerate(eventos):
                ide = e.get("id_equipo")
                side = ""
                equipo = ""
                if str(ide) == p["id_equipo_local"]:
                    side, equipo = "local", p["equipo_local"]
                elif str(ide) == p["id_equipo_visitante"]:
                    side, equipo = "visitante", p["equipo_visitante"]
                if e.get("tipo_evento") == "Gol":
                    if side == "local":
                        gl += 1
                    elif side == "visitante":
                        gv += 1
                row = dict(base_row)
                row.update({
                    "event_index": idx,
                    "minuto": e.get("minuto", ""),
                    "bloque": e.get("bloque", ""),
                    "tipo_evento": e.get("tipo_evento", ""),
                    "id_tipo_evento": e.get("id_tipo_evento", ""),
                    "jugador": (e.get("jugador") or "").strip(),
                    "id_jugador": e.get("id_jugador") or "",
                    "event_id_equipo": ide or "",
                    "event_side": side,
                    "event_equipo": equipo,
                    "marcador_local": gl,
                    "marcador_visitante": gv,
                })
                filas.append(row)
            print(f"    [{p['match_id']}] {match_name} -> {len(eventos)} eventos")

    # --- guardar ---
    campos = [
        "temporada", "categoria", "competicion", "grupo", "jornada",
        "match_id", "match_name", "fecha", "hora", "campo", "estado",
        "equipo_local", "equipo_visitante", "id_equipo_local", "id_equipo_visitante",
        "resultado_local", "resultado_visitante",
        "event_index", "minuto", "bloque", "tipo_evento", "id_tipo_evento",
        "jugador", "id_jugador", "event_id_equipo", "event_side", "event_equipo",
        "marcador_local", "marcador_visitante",
    ]
    with open(OUT_CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        w.writerows(filas)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(filas, f, ensure_ascii=False, indent=1)

    print(f"\nHecho: {n_part} partidos, {len(filas)} filas.")
    print(f"  -> {OUT_CSV}")
    print(f"  -> {OUT_JSON}")


if __name__ == "__main__":
    main()
