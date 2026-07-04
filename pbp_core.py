#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Nucleo reutilizable para descargar el play-by-play de una competicion de
balonmano de resultadosbalonmano.isquad.es. Usado por la app de Streamlit y
por los scripts batch.
"""

from __future__ import annotations

import re
import json
import html
import time
import os
from urllib.parse import urlencode, urlparse, parse_qs

import requests
from requests.adapters import HTTPAdapter
try:
    from urllib3.util.retry import Retry
except Exception:  # pragma: no cover
    from requests.packages.urllib3.util.retry import Retry

BASE = "https://resultadosbalonmano.isquad.es"
API = "https://balonmano.isquad.es"

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
REGISTRY = os.path.join(DATA_DIR, "registry.json")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) PBP-scraper/1.0",
    "Accept-Language": "es-ES,es;q=0.9",
}

PARAM_KEYS = ["seleccion", "id", "id_ambito", "id_territorial",
              "id_superficie", "iframe", "id_categoria", "id_competicion"]


def make_session() -> requests.Session:
    s = requests.Session()
    retry = Retry(total=5, connect=5, read=5, backoff_factor=0.8,
                  status_forcelist=(429, 500, 502, 503, 504),
                  allowed_methods=frozenset(["GET", "POST"]))
    ad = HTTPAdapter(max_retries=retry)
    s.mount("https://", ad)
    s.mount("http://", ad)
    s.headers.update(HEADERS)
    return s


def clean(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def parse_params_from_url(url: str) -> dict:
    """Extrae los parametros de competicion de una URL de la web."""
    q = parse_qs(urlparse(url).query)
    params = {k: (q[k][0] if k in q else "") for k in PARAM_KEYS}
    if not params.get("seleccion"):
        params["seleccion"] = "0"
    if not params.get("iframe"):
        params["iframe"] = "0"
    return params


def url_competicion(params: dict, jornada: int) -> str:
    p = {k: params.get(k, "") for k in PARAM_KEYS}
    p["jornada"] = str(jornada)
    return f"{BASE}/competicion.php?{urlencode(p)}"


def get_meta_y_jornadas(sess, params) -> tuple[dict, list]:
    r = sess.get(url_competicion(params, 1), timeout=30)
    r.raise_for_status()
    d = r.text
    nombres = {}
    for m in re.finditer(r"<option value='([^']*)'\s+selected>\s*(.*?)</option>", d, re.S):
        txt = clean(m.group(2))
        if txt:
            nombres[m.group(1)] = txt
    jornadas = sorted({int(m.group(1)) for m in re.finditer(
        r"capa_jornada[^>]*>\s*<a href='[^']*jornada=(\d+)", d)})
    meta = {
        "categoria": nombres.get(params.get("id_categoria"), ""),
        "competicion": nombres.get(params.get("id_competicion"), ""),
        "grupo": nombres.get(params.get("id"), ""),
        "temporada": next((v for k, v in nombres.items() if "Temporada" in v), ""),
    }
    return meta, (jornadas or [1])


def parse_partidos(d: str) -> list:
    partidos = []
    marcas = list(re.finditer(
        r'class="partido"\s+data-id="(\d+)"\s+data-estado="([^"]*)"', d))
    for i, m in enumerate(marcas):
        ini = m.start()
        fin = marcas[i + 1].start() if i + 1 < len(marcas) else ini + 6000
        block = d[ini:fin]
        equipos = re.findall(
            r"<a[^>]*equipo\.php\?id_equipo=(\d+)[^>]*>\s*([^<][^>]*?)\s*</a>", block)
        if len(equipos) < 2:
            continue
        (idl, nl), (idv, nv) = equipos[0], equipos[1]
        rl = re.search(r"local'>\s*(\d+)?\s*</span>", block)
        rv = re.search(r"visitante'>\s*(\d+)?\s*</span>", block)
        fh = re.search(r"<div class='negrita'>\s*([\d/]+)\s*</div>\s*<div>\s*([\d:]+)", block)
        cp = re.search(r'col-lugar.*?<span>\s*(.*?)\s*</span>', block, re.S)
        partidos.append({
            "match_id": m.group(1), "estado": m.group(2),
            "id_equipo_local": idl, "id_equipo_visitante": idv,
            "equipo_local": clean(nl), "equipo_visitante": clean(nv),
            "resultado_local": rl.group(1) if rl and rl.group(1) else "",
            "resultado_visitante": rv.group(1) if rv and rv.group(1) else "",
            "fecha": fh.group(1) if fh else "", "hora": fh.group(2) if fh else "",
            "campo": clean(cp.group(1)) if cp else "",
        })
    return partidos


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
        return []
    if not js.get("status"):
        return []
    return js.get("data", {}).get("eventos", [])


def download_competition(params: dict, pausa: float = 0.35, progress=None) -> tuple[dict, list]:
    """Descarga todas las jornadas. Devuelve (meta, filas). progress(frac, txt)."""
    sess = make_session()
    meta, jornadas = get_meta_y_jornadas(sess, params)
    filas = []
    total = len(jornadas)
    for ji, j in enumerate(jornadas):
        try:
            r = sess.get(url_competicion(params, j), timeout=30)
            r.raise_for_status()
            partidos = parse_partidos(r.text)
        except Exception:
            continue
        if progress:
            progress(ji / total, f"Jornada {j}/{jornadas[-1]}  ({len(partidos)} partidos)")
        time.sleep(pausa)
        for p in partidos:
            base = {
                "temporada": meta["temporada"], "categoria": meta["categoria"],
                "competicion": meta["competicion"], "grupo": meta["grupo"],
                "jornada": j, "match_id": p["match_id"],
                "match_name": f"{p['equipo_local']} - {p['equipo_visitante']}",
                "fecha": p["fecha"], "hora": p["hora"], "campo": p["campo"],
                "estado": p["estado"],
                "equipo_local": p["equipo_local"], "equipo_visitante": p["equipo_visitante"],
                "id_equipo_local": p["id_equipo_local"],
                "id_equipo_visitante": p["id_equipo_visitante"],
                "resultado_local": p["resultado_local"],
                "resultado_visitante": p["resultado_visitante"],
            }
            eventos = []
            try:
                tok = get_acta_token(sess, p["match_id"])
                time.sleep(pausa)
                if tok:
                    eventos = get_eventos(sess, p["match_id"], tok)
            except Exception:
                pass
            time.sleep(pausa)
            if not eventos:
                filas.append({**base, "event_index": "", "minuto": "", "bloque": "",
                              "tipo_evento": "", "id_tipo_evento": "", "jugador": "",
                              "id_jugador": "", "event_id_equipo": "", "event_side": "",
                              "event_equipo": "", "marcador_local": "", "marcador_visitante": ""})
                continue
            gl = gv = 0
            for idx, e in enumerate(eventos):
                ide = e.get("id_equipo")
                side = equipo = ""
                if str(ide) == p["id_equipo_local"]:
                    side, equipo = "local", p["equipo_local"]
                elif str(ide) == p["id_equipo_visitante"]:
                    side, equipo = "visitante", p["equipo_visitante"]
                if e.get("tipo_evento") == "Gol":
                    if side == "local":
                        gl += 1
                    elif side == "visitante":
                        gv += 1
                filas.append({**base, "event_index": idx, "minuto": e.get("minuto", ""),
                              "bloque": e.get("bloque", ""), "tipo_evento": e.get("tipo_evento", ""),
                              "id_tipo_evento": e.get("id_tipo_evento", ""),
                              "jugador": (e.get("jugador") or "").strip(),
                              "id_jugador": e.get("id_jugador") or "", "event_id_equipo": ide or "",
                              "event_side": side, "event_equipo": equipo,
                              "marcador_local": gl, "marcador_visitante": gv})
    if progress:
        progress(1.0, "Completado")
    return meta, filas


# --------------------------------------------------------------------------- #
# Registro local de competiciones descargadas
# --------------------------------------------------------------------------- #
def _load_registry() -> dict:
    if os.path.exists(REGISTRY):
        with open(REGISTRY, encoding="utf-8") as f:
            return json.load(f)
    return {}


def _save_registry(reg: dict):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(REGISTRY, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=2)


def list_competitions() -> dict:
    return _load_registry()


def save_competition(params: dict, meta: dict, filas: list) -> str:
    import pandas as pd
    os.makedirs(DATA_DIR, exist_ok=True)
    gid = params.get("id") or params.get("id_competicion")
    path = os.path.join(DATA_DIR, f"{gid}.csv")
    pd.DataFrame(filas).to_csv(path, index=False, encoding="utf-8-sig")
    reg = _load_registry()
    label = " - ".join([x for x in [meta.get("competicion"), meta.get("grupo")] if x]) \
        or f"Competicion {gid}"
    reg[gid] = {
        "label": label, "params": params, "meta": meta,
        "federacion": FEDERACIONES.get(str(params.get("id_territorial")), ""),
        "csv": os.path.basename(path), "n_filas": len(filas),
        "n_partidos": len({r["match_id"] for r in filas}),
    }
    _save_registry(reg)
    return gid


def competition_csv(gid: str) -> str:
    return os.path.join(DATA_DIR, f"{gid}.csv")


# --------------------------------------------------------------------------- #
# Escudos de equipo
# --------------------------------------------------------------------------- #
_ESCUDO_RE = re.compile(
    r"equipo\.php\?id_equipo=(\d+)[^>]*class=\"escudo-(?:local|visitante)-wrap\">\s*<img src='([^']+)'",
    re.S)
_NOMBRE_RE = re.compile(
    r"<a[^>]*equipo\.php\?id_equipo=(\d+)[^>]*>\s*([^<][^>]*?)\s*</a>")


def download_escudos(params: dict, sess=None, progress=None) -> dict:
    """Descarga los escudos de todos los equipos de un grupo.

    Recorre jornadas hasta cubrir todos los equipos, extrae id_equipo -> URL de
    escudo, y guarda cada imagen en data/escudos/<gid>/<id_equipo>.<ext>.
    Devuelve {id_equipo: {"nombre", "url", "file"}}.
    """
    sess = sess or make_session()
    gid = params.get("id") or params.get("id_competicion")
    outdir = os.path.join(DATA_DIR, "escudos", str(gid))
    os.makedirs(outdir, exist_ok=True)

    _, jornadas = get_meta_y_jornadas(sess, params)
    escudos, nombres = {}, {}
    for j in jornadas:
        try:
            d = sess.get(url_competicion(params, j), timeout=30).text
        except Exception:
            continue
        for m in _ESCUDO_RE.finditer(d):
            escudos.setdefault(m.group(1), html.unescape(m.group(2)))
        for m in _NOMBRE_RE.finditer(d):
            nombres.setdefault(m.group(1), clean(m.group(2)))
        time.sleep(0.25)
        if len(escudos) >= 2 and j >= 3:  # normalmente ya estan todos
            break

    result = {}
    for i, (tid, url) in enumerate(escudos.items()):
        if progress:
            progress(i / max(1, len(escudos)), nombres.get(tid, tid))
        ext = os.path.splitext(url.split("?")[0])[1] or ".jpg"
        fpath = os.path.join(outdir, f"{tid}{ext}")
        try:
            r = sess.get(url, timeout=30)
            r.raise_for_status()
            with open(fpath, "wb") as f:
                f.write(r.content)
            result[tid] = {"nombre": nombres.get(tid, ""), "url": url,
                           "file": os.path.relpath(fpath, DATA_DIR)}
        except Exception:
            result[tid] = {"nombre": nombres.get(tid, ""), "url": url, "file": None}

    # actualizar registro
    reg = _load_registry()
    if str(gid) in reg:
        reg[str(gid)]["escudos"] = result
        _save_registry(reg)
    with open(os.path.join(outdir, "escudos.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    try:
        optimize_escudos(str(gid))
    except Exception:
        pass
    if progress:
        progress(1.0, "Completado")
    return result


def escudo_path(gid: str, id_equipo: str) -> str | None:
    reg = _load_registry().get(str(gid), {})
    info = reg.get("escudos", {}).get(str(id_equipo))
    if info and info.get("file"):
        p = os.path.join(DATA_DIR, info["file"])
        return p if os.path.exists(p) else None
    return None


def optimize_escudos(gid: str, size: int = 128) -> dict:
    """Genera miniaturas PNG (size x size) de los escudos de un grupo.

    Guarda en data/escudos/<gid>/thumb/<id>.png y anota el campo 'thumb' en el
    registro. Devuelve el dict de escudos actualizado.
    """
    from PIL import Image
    reg = _load_registry()
    entry = reg.get(str(gid), {})
    escudos = entry.get("escudos", {})
    outdir = os.path.join(DATA_DIR, "escudos", str(gid), "thumb")
    os.makedirs(outdir, exist_ok=True)
    for tid, info in escudos.items():
        src = os.path.join(DATA_DIR, info["file"]) if info.get("file") else None
        if not src or not os.path.exists(src):
            continue
        dst = os.path.join(outdir, f"{tid}.png")
        try:
            im = Image.open(src).convert("RGBA")
            im.thumbnail((size, size), Image.LANCZOS)
            canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            canvas.paste(im, ((size - im.width) // 2, (size - im.height) // 2), im)
            canvas.save(dst, "PNG", optimize=True)
            info["thumb"] = os.path.relpath(dst, DATA_DIR)
        except Exception:
            info["thumb"] = None
    entry["escudos"] = escudos
    reg[str(gid)] = entry
    _save_registry(reg)
    return escudos


def escudo_thumb_path(gid: str, id_equipo: str) -> str | None:
    info = _load_registry().get(str(gid), {}).get("escudos", {}).get(str(id_equipo))
    if info and info.get("thumb"):
        p = os.path.join(DATA_DIR, info["thumb"])
        return p if os.path.exists(p) else None
    return escudo_path(gid, id_equipo)


def escudo_data_uri(gid: str, id_equipo: str) -> str | None:
    """Devuelve un data URI base64 (PNG) de la miniatura para incrustar en HTML."""
    import base64
    p = escudo_thumb_path(gid, id_equipo)
    if not p:
        return None
    ext = os.path.splitext(p)[1].lstrip(".").lower() or "png"
    mime = "png" if ext == "png" else "jpeg"
    with open(p, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    return f"data:image/{mime};base64,{b64}"


# --------------------------------------------------------------------------- #
# Catalogo: federaciones territoriales y arbol de competiciones
# --------------------------------------------------------------------------- #
FEDERACIONES = {
    "9999": "Real Federación Española", "16": "Castilla-La Mancha",
    "28": "Principado de Asturias", "25": "Melillense", "26": "Andaluza",
    "27": "Aragón", "18": "Vasca", "21": "Madrileña", "20": "Gallega",
    "29": "Balear", "19": "Extremeña", "37": "Canarias", "35": "Cántabra",
    "36": "Castilla y León", "31": "Navarra", "32": "Riojana",
    "22": "Región de Murcia", "24": "Ceuta", "17": "Catalana",
    "33": "Comunidad Valenciana",
}


def get_federacion_context(id_territorial: str, sess=None) -> tuple[str, str]:
    """Devuelve (ambitos, token) para una federación territorial."""
    sess = sess or make_session()
    url = (f"{BASE}/competicion.php?seleccion=0"
           f"&id_territorial={id_territorial}&id_superficie=1")
    d = sess.get(url, timeout=30).text
    amb = re.search(r'ambitos\s*=\s*"([\d,]*)"', d)
    tok = re.search(r'\btoken\s*=\s*"([0-9a-f]{32})"', d)
    return (amb.group(1) if amb else ""), (tok.group(1) if tok else "")


def get_competition_tree(id_territorial: str, id_temporada: str = "2526",
                         sess=None) -> list:
    """Árbol de campeonatos → competiciones → torneos (grupos) de una federación.

    Cada torneo trae la info necesaria para construir los parámetros de descarga:
    id (grupo), id_competicion, id_campeonato (=id_categoria).
    """
    sess = sess or make_session()
    ambitos, token = get_federacion_context(id_territorial, sess)
    if not token:
        return []
    r = sess.post(
        f"{API}/json/api/call.php/resultados/campeonato/tree?token={token}",
        data={"ambitos": ambitos, "seleccion": "0", "id_superficie": "1",
              "id_temporada": id_temporada}, timeout=30)
    try:
        return r.json()
    except json.JSONDecodeError:
        return []


def torneo_to_params(id_territorial: str, torneo: dict) -> dict:
    """Construye los parámetros de descarga a partir de un torneo del árbol."""
    return {
        "seleccion": "0",
        "id": str(torneo["id"]),
        "id_ambito": "0",
        "id_territorial": str(id_territorial),
        "id_superficie": "1",
        "iframe": "0",
        "id_categoria": str(torneo.get("id_campeonato", "")),
        "id_competicion": str(torneo.get("id_competicion", "")),
    }


def flatten_tree(tree: list, id_territorial: str) -> list:
    """Aplana el árbol a una lista de grupos descargables con etiquetas legibles."""
    out = []
    for camp in tree:
        cname = camp.get("nombre", "")
        for comp in camp.get("competiciones", []):
            compname = comp.get("nombre", "")
            for tor in comp.get("torneos", []):
                out.append({
                    "id": str(tor["id"]),
                    "campeonato": cname,
                    "competicion": compname,
                    "grupo": f"{tor.get('nombre_fase', '')} - {tor.get('grupo', '')}".strip(" -"),
                    "inscritos": tor.get("inscritos"),
                    "label": f"{compname} · {tor.get('nombre_fase','')} {tor.get('grupo','')}".strip(),
                    "params": torneo_to_params(id_territorial, tor),
                })
    return out
