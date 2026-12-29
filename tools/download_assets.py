"""Baixa assets 3D CC0 (Poly Haven + Kenney) para a Biblioteca 3D / HDRIs / texturas PBR.

Uso:
  .venv\\Scripts\\python.exe tools\\download_assets.py [--root I:\\modelos3d] [--res 1k]

Tudo em dom\u00ednio p\u00fablico (CC0). Estrutura gerada em <root>:
  polyhaven\\models\\<id>\\<id>.gltf (+ bin/texturas)   -> usado pelo Blender e Three.js
  polyhaven\\hdri\\<id>_<res>.hdr                         -> ilumina\u00e7\u00e3o de mundo (EEVEE)
  polyhaven\\textures\\<id>\\<mapa>.jpg                    -> materiais PBR (shaders de superf\u00edcie)
  kenney\\<pack>\\...                                       -> personagens/props estilizados
  ATTRIBUTION.md                                          -> origem/licen\u00e7a
"""

import argparse
import json
import os
import re
import sys
import urllib.request
import zipfile

UA = {"User-Agent": "GrowthEngine-AssetFetcher/1.0"}

MODELS = [
    "Shelf_01", "Barrel_01", "Barrel_02", "barrel_03", "barrel_stove", "cardboard_box_01",
    "covered_car", "fire_hydrant", "boombox", "baseball_bat", "crowbar_01", "hatchet",
    "WoodenChair_01", "WoodenTable_01", "Sofa_01", "GothicBed_01", "drawer_cabinet",
    "ammo_box", "dead_tree_trunk_02", "hand_truck", "ladder_sectioned_01", "SchoolDesk_01",
    "Television_01", "GothicCabinet_01", "can_rusted", "Lantern_01", "WetFloorSign_01",
    "industrial_storage_cart", "fir_tree_01", "compost_bag_02",
]
HDRIS = ["dikhololo_night", "kloppenheim_02_puresky", "overcast_soil_puresky", "satara_night_no_lamps", "rainforest_trail"]
TEXTURES = ["dark_wood", "asphalt_02", "concrete_wall_008", "rusty_metal_02", "brick_wall_02", "wood_plank_wall", "gravel_ground_01", "concrete_floor_worn_001"]
# Kenney exige clique manual em "Continue without donating" (sem link direto est\u00e1vel):
# baixe os .zip em kenney.nl/assets e extraia em <root>\kenney\<pack>\ \u2014 a biblioteca varre tudo.
KENNEY_PAGES: list = []


def http_get(url: str, timeout: int = 60) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def download(url: str, dest: str) -> bool:
    if os.path.isfile(dest) and os.path.getsize(dest) > 0:
        return True
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    try:
        data = http_get(url, 180)
    except Exception as exc:
        print(f"  ! falhou {url}: {exc}")
        return False
    with open(dest, "wb") as fh:
        fh.write(data)
    return True


def get_files(asset_id: str):
    return json.loads(http_get(f"https://api.polyhaven.com/files/{asset_id}"))


def fetch_model(root: str, asset_id: str, res: str) -> bool:
    try:
        files = get_files(asset_id)
        node = files["gltf"].get(res) or files["gltf"]["1k"]
        gl = node["gltf"]
    except Exception as exc:
        print(f"[model] {asset_id}: sem gltf ({exc})")
        return False
    base = os.path.join(root, "polyhaven", "models", asset_id)
    ok = download(gl["url"], os.path.join(base, f"{asset_id}.gltf"))
    for rel, info in (gl.get("include") or {}).items():
        ok = download(info["url"], os.path.join(base, rel.replace("/", os.sep))) and ok
    print(f"[model] {asset_id}: {'ok' if ok else 'PARCIAL'}")
    return ok


def fetch_hdri(root: str, asset_id: str, res: str) -> bool:
    try:
        node = get_files(asset_id)["hdri"]
        entry = (node.get(res) or node["1k"])["hdr"]
    except Exception as exc:
        print(f"[hdri] {asset_id}: indispon\u00edvel ({exc})")
        return False
    ok = download(entry["url"], os.path.join(root, "polyhaven", "hdri", f"{asset_id}_{res}.hdr"))
    print(f"[hdri] {asset_id}: {'ok' if ok else 'FALHA'}")
    return ok


def fetch_texture(root: str, asset_id: str, res: str) -> bool:
    try:
        files = get_files(asset_id)
    except Exception as exc:
        print(f"[tex] {asset_id}: indispon\u00edvel ({exc})")
        return False
    ok = True
    got = 0
    for map_name in ("Diffuse", "nor_gl", "Rough", "AO", "Displacement", "arm"):
        node = files.get(map_name)
        if not node:
            continue
        entry = (node.get(res) or node.get("1k") or {}).get("jpg") or (node.get(res) or node.get("1k") or {}).get("png")
        if not entry:
            continue
        ext = os.path.splitext(entry["url"])[1] or ".jpg"
        ok = download(entry["url"], os.path.join(root, "polyhaven", "textures", asset_id, f"{map_name}{ext}")) and ok
        got += 1
    print(f"[tex] {asset_id}: {got} mapas {'ok' if ok else 'PARCIAL'}")
    return ok and got > 0


def fetch_kenney(root: str, slug: str) -> bool:
    try:
        html = http_get(f"https://kenney.nl/assets/{slug}").decode("utf-8", "replace")
    except Exception as exc:
        print(f"[kenney] {slug}: p\u00e1gina indispon\u00edvel ({exc})")
        return False
    m = re.search(r'href="([^"]+\.zip)"', html)
    if not m:
        print(f"[kenney] {slug}: link .zip n\u00e3o encontrado")
        return False
    url = m.group(1)
    if url.startswith("/"):
        url = "https://kenney.nl" + url
    dest_zip = os.path.join(root, "kenney", f"{slug}.zip")
    if not download(url, dest_zip):
        return False
    out_dir = os.path.join(root, "kenney", slug)
    try:
        with zipfile.ZipFile(dest_zip) as zf:
            zf.extractall(out_dir)
        os.remove(dest_zip)
    except zipfile.BadZipFile:
        print(f"[kenney] {slug}: zip inv\u00e1lido")
        return False
    print(f"[kenney] {slug}: ok")
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=r"I:\modelos3d")
    ap.add_argument("--res", default="1k")
    ap.add_argument("--only", choices=["models", "hdri", "textures", "kenney"], default=None)
    args = ap.parse_args()
    os.makedirs(args.root, exist_ok=True)
    if args.only in (None, "models"):
        for a in MODELS:
            fetch_model(args.root, a, args.res)
    if args.only in (None, "hdri"):
        for a in HDRIS:
            fetch_hdri(args.root, a, "2k")
    if args.only in (None, "textures"):
        for a in TEXTURES:
            fetch_texture(args.root, a, args.res)
    if args.only in (None, "kenney"):
        for a in KENNEY_PAGES:
            fetch_kenney(args.root, a)
    with open(os.path.join(args.root, "ATTRIBUTION.md"), "w", encoding="utf-8") as fh:
        fh.write("# Atribui\u00e7\u00e3o\n\n- Poly Haven (https://polyhaven.com): CC0 (dom\u00ednio p\u00fablico).\n- Kenney (https://kenney.nl): CC0.\n")
    print("Conclu\u00eddo.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
