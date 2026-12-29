"""Extrator de Prefabs Reais do Mapa do Project Zomboid (`.lotheader`/`.lotpack` B42/B41 e `.tbx`).

Recursos:
- Leitor binário somente leitura de `.lotheader` e `.lotpack` (Build 42 `LOTH`/`LOTP` e legado Build 41);
- Leitor XML opcional de arquivos `.tbx` do BuildingEd em `I:\\PZ-Assets-Blender\\custom_tbx\\`;
- Pós-processamento inteligente para Diorama 2.5D isométrico:
  1. Wall Cutaway automático nas bordas frontais (Sul/Leste) em interiores;
  2. Filtro estrito de andar `z` (sem teto `z+1` tampando o cômodo);
  3. Detecção automática de `anchors` (`microwave`, `stove`, `fridge`, `counter`, `sink`,
     `window`, `door`, `table`, `couch`, `bed`, `crates`, `crops`, `campfire`, `wall`, `car`)
     e `walkable_cells` livres de móveis/paredes;
  4. Verificação de cobertura contra `pz_index.json` (>= 90%).
- Construtor de catálogo curado gravado em `I:\\PZ-Assets-Blender\\pz_prefabs_cache.json`.
"""

import json
import os
import re
import struct
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from core.video_factory.pz_pack_reader import (
    build_or_load_pz_index,
    get_pz_cache_dir,
    get_pz_game_dir,
)

PREFABS_CACHE_VERSION = "1.0"
PREFABS_CACHE_FILENAME = "pz_prefabs_cache.json"

ALL_16_ENVIRONMENTS: Tuple[str, ...] = (
    "safehouse_kitchen",
    "safehouse_living",
    "safehouse_bedroom",
    "corridor_interior",
    "city_street",
    "alley_urban",
    "apartment_building",
    "store_supermarket",
    "hospital_clinic",
    "gas_station",
    "house_exterior",
    "bunker_basement",
    "military_outpost",
    "forest_woods",
    "farm_barn",
    "vegetable_garden",
)

EXTERIOR_ENVIRONMENTS: Set[str] = {
    "city_street",
    "alley_urban",
    "gas_station",
    "house_exterior",
    "forest_woods",
    "farm_barn",
    "vegetable_garden",
}

ROOM_NAME_TO_ENV: Dict[str, str] = {
    "kitchen": "safehouse_kitchen",
    "restaurantkitchen": "safehouse_kitchen",
    "dinerkitchen": "safehouse_kitchen",
    "livingroom": "safehouse_living",
    "diningroom": "safehouse_living",
    "motelroom": "safehouse_bedroom",
    "bedroom": "safehouse_bedroom",
    "kidsbedroom": "safehouse_bedroom",
    "hall": "corridor_interior",
    "hallway": "corridor_interior",
    "lobby": "apartment_building",
    "office": "apartment_building",
    "breakroom": "apartment_building",
    "grocery": "store_supermarket",
    "conveniencestore": "store_supermarket",
    "supermarket": "store_supermarket",
    "cornerstore": "store_supermarket",
    "generalstore": "store_supermarket",
    "liquorstore": "store_supermarket",
    "gigamart": "store_supermarket",
    "medical": "hospital_clinic",
    "clinic": "hospital_clinic",
    "hospital": "hospital_clinic",
    "pharmacy": "hospital_clinic",
    "doctor": "hospital_clinic",
    "medicalstorage": "hospital_clinic",
    "gasstore": "gas_station",
    "gasstation": "gas_station",
    "barn": "farm_barn",
    "farmstorage": "farm_barn",
    "farm": "farm_barn",
    "shed": "farm_barn",
    "basement": "bunker_basement",
    "cellar": "bunker_basement",
    "storageunit": "bunker_basement",
    "garage": "bunker_basement",
    "garage_storage": "bunker_basement",
    "garagestorage": "bunker_basement",
    "laundry": "bunker_basement",
    "gunstore": "military_outpost",
    "armory": "military_outpost",
    "policeoffice": "military_outpost",
    "policelocker": "military_outpost",
    "policestorage": "military_outpost",
    "security": "military_outpost",
}

_FLOOR_PREFIXES = ("floors_interior_", "floors_exterior_", "blends_natural_", "blends_street_")
_FLOOR_OVERLAY_PREFIXES = ("overlay_grime_floor_", "street_curbs_", "street_trafficlines_", "floors_rugs_", "blends_grassoverlays_")
_WALL_PREFIXES = ("walls_interior_", "walls_exterior_", "walls_commercial_", "walls_garage_", "walls_house_", "walls_logs_")
_WALL_TRIM_PREFIXES = ("walls_interior_detailing_", "overlay_grime_wall_", "fixtures_windows_", "fixtures_doors_", "curtains_", "walls_decoration_")
_ROOF_PREFIXES = ("roofs_", "industry_roofs_")


def get_prefabs_cache_path(cache_dir: Optional[str] = None) -> str:
    return os.path.join(get_pz_cache_dir(cache_dir), PREFABS_CACHE_FILENAME)


def get_custom_tbx_dir(custom_tbx_dir: Optional[str] = None) -> str:
    if custom_tbx_dir:
        return str(custom_tbx_dir).strip().strip('"')
    env_dir = os.environ.get("VF_PZ_CUSTOM_TBX_DIR", "").strip().strip('"')
    if env_dir:
        return env_dir
    return os.path.join(get_pz_cache_dir(), "custom_tbx")


def _atomic_write_json(path: str, payload: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def parse_lotheader(lotheader_path: str) -> Dict[str, Any]:
    """Lê um `.lotheader` (Build 42 `LOTH` ou legado Build 41) em modo somente leitura."""
    with open(lotheader_path, "rb") as fh:
        raw = fh.read()
    pos = 0
    is_b42 = raw[:4] == b"LOTH"
    if is_b42:
        pos += 4
    ver = struct.unpack_from("<I", raw, pos)[0]
    pos += 4
    tile_count = struct.unpack_from("<I", raw, pos)[0]
    pos += 4
    tiles: List[str] = []
    for _ in range(tile_count):
        nl = raw.index(b"\n", pos)
        tiles.append(raw[pos:nl].decode("utf-8", errors="replace").rstrip("\r"))
        pos = nl + 1

    if not is_b42 and ver == 0:
        pos += 1
    chunk_w, chunk_h = struct.unpack_from("<ii", raw, pos)
    pos += 8
    if is_b42:
        min_level, max_level = struct.unpack_from("<ii", raw, pos)
        pos += 8
    else:
        min_level = 0
        levels = struct.unpack_from("<i", raw, pos)[0]
        pos += 4
        max_level = max(0, levels - 1)

    num_rooms = struct.unpack_from("<i", raw, pos)[0]
    pos += 4
    rooms: List[Dict[str, Any]] = []
    for _ in range(max(0, num_rooms)):
        nl = raw.index(b"\n", pos)
        rname = raw[pos:nl].decode("utf-8", errors="replace").rstrip("\r")
        pos = nl + 1
        level, num_rects = struct.unpack_from("<ii", raw, pos)
        pos += 8
        rects: List[Tuple[int, int, int, int]] = []
        for _ in range(max(0, num_rects)):
            rx, ry, rw, rh = struct.unpack_from("<iiii", raw, pos)
            pos += 16
            rects.append((rx, ry, rw, rh))
        num_meta = struct.unpack_from("<i", raw, pos)[0]
        pos += 4 + max(0, num_meta) * 12
        rooms.append({"name": rname, "level": level, "rects": rects})

    return {
        "is_b42": is_b42,
        "ver": ver,
        "chunk_w": chunk_w,
        "chunk_h": chunk_h,
        "min_level": min_level,
        "max_level": max_level,
        "tiles": tiles,
        "rooms": rooms,
    }


def decode_lotpack_region(
    lotpack_path: str,
    header: Dict[str, Any],
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    target_z: int = 0,
) -> Dict[Tuple[int, int], List[str]]:
    """Decodifica apenas os chunks (1–4) de um `.lotpack` que cobrem `[x0..x1] × [y0..y1]`."""
    cw = max(1, int(header["chunk_w"]))
    ch = max(1, int(header["chunk_h"]))
    min_l = int(header["min_level"])
    max_l = int(header["max_level"])
    tiles_table: List[str] = header["tiles"]
    if target_z < min_l or target_z > max_l:
        return {}

    cell_size = 256 if header.get("is_b42") else 300
    x0c = max(0, min(cell_size - 1, int(x0)))
    y0c = max(0, min(cell_size - 1, int(y0)))
    x1c = max(0, min(cell_size - 1, int(x1)))
    y1c = max(0, min(cell_size - 1, int(y1)))
    if x1c < x0c or y1c < y0c:
        return {}

    out: Dict[Tuple[int, int], List[str]] = {}
    with open(lotpack_path, "rb") as fh:
        head_sig = fh.read(4)
        is_b42 = head_sig == b"LOTP"
        if is_b42:
            _ver = struct.unpack("<I", fh.read(4))[0]
            num_chunks = struct.unpack("<I", fh.read(4))[0]
            table_pos = 12
        else:
            num_chunks = struct.unpack("<I", head_sig)[0]
            table_pos = 4
        cps = max(1, int(round(num_chunks ** 0.5)))

        cx0, cx1 = x0c // cw, x1c // cw
        cy0, cy1 = y0c // ch, y1c // ch
        for cx in range(max(0, cx0), min(cps - 1, cx1) + 1):
            for cy in range(max(0, cy0), min(cps - 1, cy1) + 1):
                fh.seek(table_pos + (cx * cps + cy) * 8)
                off_bytes = fh.read(8)
                if len(off_bytes) < 8:
                    continue
                off = struct.unpack("<Q", off_bytes)[0]
                fh.seek(off)
                skip = 0
                for z in range(min_l, max_l + 1):
                    for lx in range(cw):
                        wx = cx * cw + lx
                        for ly in range(ch):
                            wy = cy * ch + ly
                            if skip > 0:
                                skip -= 1
                                continue
                            cnt_b = fh.read(4)
                            if len(cnt_b) < 4:
                                break
                            cnt = struct.unpack("<i", cnt_b)[0]
                            if cnt == -1:
                                sk_b = fh.read(4)
                                if len(sk_b) < 4:
                                    break
                                skip = max(0, struct.unpack("<i", sk_b)[0] - 1)
                                continue
                            if cnt > 1:
                                buf = fh.read(cnt * 4)
                                if len(buf) < cnt * 4:
                                    break
                                if z == target_z and x0c <= wx <= x1c and y0c <= wy <= y1c:
                                    ints = struct.unpack(f"<{cnt}i", buf)
                                    # ints[0] = room_id; ints[1:] = sprite IDs
                                    sq_tiles = [
                                        tiles_table[tid]
                                        for tid in ints[1:]
                                        if 0 <= tid < len(tiles_table)
                                    ]
                                    if sq_tiles:
                                        out[(wx, wy)] = sq_tiles
    return out


def _classify_sprite_layer(sprite: str, sdef: Dict[str, Any], stack_idx: int, is_surround: bool, has_counter_below: bool) -> Tuple[float, float, float, str, bool]:
    """Retorna `(layer, sub_order, depth_bias, kind, is_blocking_floor_obj)`."""
    sp = sprite.lower()
    move_type = str(sdef.get("move_type") or "")
    cname = str(sdef.get("custom_name") or "").lower()
    gname = str(sdef.get("group_name") or "").lower()
    rtags = " ".join(str(t).lower() for t in (sdef.get("room_tags") or ()))

    if sp.startswith(_FLOOR_PREFIXES):
        if is_surround:
            return (-0.2, 0.0, 0.0, "floor_exterior_surround", False)
        return (0.0, 0.01 * stack_idx, 0.0, "floor", False)
    if sp.startswith(_FLOOR_OVERLAY_PREFIXES):
        return (0.25 + 0.03 * stack_idx, 0.1, 0.0, "floor_overlay", False)
    if sp.startswith(_WALL_PREFIXES):
        if sp.startswith("walls_interior_detailing_"):
            return (2.25 + 0.03 * stack_idx, 0.2, 0.02, "wall_trim", False)
        return (2.0 + 0.03 * stack_idx, 0.1, 0.0, "wall", False)
    if sp.startswith("fixtures_windows_"):
        return (2.30, 0.25, 0.02, "window_overlay", False)
    if sp.startswith("fixtures_doors_"):
        return (2.28, 0.24, 0.02, "door_leaf", False)
    if sp.startswith(_WALL_TRIM_PREFIXES) or move_type == "WallObject":
        return (2.75 + 0.03 * stack_idx, 0.35, 0.05, "wall_object", False)
    if sp.startswith(_ROOF_PREFIXES):
        return (9.0, 0.0, 0.0, "roof", False)

    # Itens de bancada (micro-ondas, pia, torradeira sobre balcão)
    if has_counter_below and (
        "microwave" in cname
        or "sink" in cname
        or "toaster" in cname
        or "coffee" in cname
        or sp.startswith("fixtures_sinks_")
    ):
        return (3.60, 0.45, 0.06, "countertop", True)

    if "counter" in cname or "container:counter" in rtags or sp.startswith("fixtures_counters_"):
        return (3.0 + 0.05 * stack_idx, 0.2, 0.0, "counter", True)
    if sp.startswith("appliances_"):
        return (3.0 + 0.05 * stack_idx, 0.25, 0.0, "appliance", True)
    if sp.startswith("trashcontainers_") or sp.startswith("street_decoration_"):
        return (3.0 + 0.05 * stack_idx, 0.25, 0.0, "street", True)
    if sp.startswith("vegetation_farming_") or sp.startswith("vegetation_gardening_"):
        return (1.5, 0.2, 0.0, "crop", False)
    if sp.startswith("vegetation_") or sp.startswith("e_"):
        if "grass" in gname or "overlay" in sp:
            return (0.4, 0.1, 0.0, "floor_overlay", False)
        return (3.0 + 0.05 * stack_idx, 0.25, 0.0, "vegetation", True)
    if sp.startswith("fencing_"):
        return (3.0 + 0.05 * stack_idx, 0.2, 0.0, "fence", True)
    return (3.0 + 0.05 * stack_idx, 0.2, 0.0, "furniture", True)


def _is_front_blocking_sprite(sprite: str, sdef: Dict[str, Any]) -> bool:
    sp = sprite.lower()
    if sp.startswith(_WALL_PREFIXES) or sp.startswith(_WALL_TRIM_PREFIXES):
        return True
    if sp.startswith("fixtures_doors_") or sp.startswith("fixtures_windows_"):
        return True
    if str(sdef.get("move_type") or "") == "WallObject":
        return True
    return False


def _detect_anchor_keys(sprite: str, sdef: Dict[str, Any]) -> List[str]:
    keys: List[str] = []
    sp = sprite.lower()
    cname = str(sdef.get("custom_name") or "").lower()
    gname = str(sdef.get("group_name") or "").lower()
    rtags = " ".join(str(t).lower() for t in (sdef.get("room_tags") or ()))
    blob = f"{cname} {gname} {rtags}"

    if "microwave" in blob:
        keys.append("microwave")
    if "stove" in blob or "oven" in blob or sp.startswith("appliances_cooking_01_"):
        if "microwave" not in blob:
            keys.append("stove")
    if "fridge" in blob or "freezer" in blob or sp.startswith("appliances_refrigeration_"):
        keys.append("fridge")
    if "sink" in blob or sp.startswith("fixtures_sinks_"):
        keys.append("sink")
    if "counter" in blob or sp.startswith("fixtures_counters_"):
        keys.append("counter")
    if sp.startswith("fixtures_windows_"):
        keys.append("window")
    if sp.startswith("fixtures_doors_"):
        keys.append("door")
    if "table" in blob:
        keys.append("table")
    if "couch" in blob or "sofa" in blob:
        keys.append("couch")
    if "bed" in blob and "bedroom" not in cname:
        keys.append("bed")
    if "crate" in blob:
        keys.append("crates")
    if sp.startswith("vegetation_farming_") or sp.startswith("vegetation_gardening_"):
        keys.append("crops")
    if "campfire" in blob:
        keys.append("campfire")
    if sp.startswith(_WALL_PREFIXES) and not sp.startswith("walls_interior_detailing_"):
        keys.append("wall")
    return keys


def postprocess_prefab_region(
    region_tiles: Dict[Tuple[int, int], List[str]],
    origin_x: int,
    origin_y: int,
    crop_w: int,
    crop_h: int,
    env: str,
    pz_sprites: Dict[str, Dict[str, Any]],
    prefab_id: str,
    source: str = "lotpack",
    surround_pad: int = 2,
    apply_cutaway: bool = True,
) -> Optional[Dict[str, Any]]:
    """Normaliza coordenadas `(0,0)`, aplica wall cutaway frontal, calcula `anchors` e `walkable_cells`."""
    is_exterior = env in EXTERIOR_ENVIRONMENTS
    total_sprites = 0
    indexed_sprites = 0
    placements: List[Dict[str, Any]] = []
    anchors: Dict[str, List[int]] = {}
    has_floor_cells: Set[Tuple[int, int]] = set()
    blocked_cells: Set[Tuple[int, int]] = set()
    wall_cells: Set[Tuple[int, int]] = set()

    for (wx, wy), stack in sorted(region_tiles.items()):
        gx = int(wx) - int(origin_x)
        gy = int(wy) - int(origin_y)
        if gx < -surround_pad or gy < -surround_pad or gx >= crop_w or gy >= crop_h:
            continue

        is_surround = (not is_exterior) and (gx < 0 or gy < 0)
        is_front_edge = (not is_exterior) and apply_cutaway and (gx == crop_w - 1 or gy == crop_h - 1)

        has_counter_below = any(
            "counter" in str(((pz_sprites.get(s) or {}).get("def") or {}).get("custom_name") or "").lower()
            or s.lower().startswith("fixtures_counters_")
            for s in stack
            if s in pz_sprites
        )

        for s_idx, sp in enumerate(stack):
            if not sp or sp.lower().startswith(_ROOF_PREFIXES):
                continue
            total_sprites += 1
            meta = pz_sprites.get(sp)
            if not meta:
                continue
            indexed_sprites += 1
            sdef = meta.get("def") or {}
            if not isinstance(sdef, dict):
                sdef = {}

            # Wall Cutaway: remove paredes/portas/janelas frontais (S/L) em interiores
            if is_front_edge and _is_front_blocking_sprite(sp, sdef):
                continue
            # Atrás das paredes N/W, mantém apenas pisos/vegetação (sem cômodo vizinho nem pia/cadeira vazando no fundo!)
            if is_surround:
                if _is_front_blocking_sprite(sp, sdef):
                    continue
                if not sp.lower().startswith(_FLOOR_PREFIXES) and not sp.lower().startswith(("vegetation_", "e_")):
                    continue

            layer, sub_order, depth_bias, kind, is_blocking = _classify_sprite_layer(
                sp, sdef, s_idx, is_surround=is_surround, has_counter_below=has_counter_below
            )
            if kind == "roof":
                continue

            if kind in ("floor", "floor_exterior_surround"):
                has_floor_cells.add((gx, gy))
            if kind in ("wall", "wall_window", "wall_door"):
                wall_cells.add((gx, gy))
            if is_blocking:
                blocked_cells.add((gx, gy))

            if not is_surround:
                for ak in _detect_anchor_keys(sp, sdef):
                    anchors.setdefault(ak, [gx, gy])

            placements.append(
                {
                    "name": f"PF_{gx}_{gy}_{s_idx}",
                    "sprite": sp,
                    "gx": gx,
                    "gy": gy,
                    "layer": round(layer, 3),
                    "sub_order": round(sub_order, 3),
                    "depth_bias": round(depth_bias, 3),
                    "kind": kind,
                }
            )

    if total_sprites == 0 or not placements:
        return None
    coverage = indexed_sprites / float(max(1, total_sprites))
    if coverage < 0.85:
        return None

    walkable_cells: List[List[int]] = []
    for gx in range(crop_w):
        for gy in range(crop_h):
            if (gx, gy) in has_floor_cells and (gx, gy) not in blocked_cells:
                walkable_cells.append([gx, gy])

    if len(walkable_cells) < 3:
        return None

    # Filtros mínimos de riqueza por ambiente
    anchor_keys = set(anchors.keys())
    if env == "safehouse_kitchen":
        if "counter" not in anchor_keys or not ({"stove", "fridge", "microwave", "sink"} & anchor_keys):
            return None
    elif env == "safehouse_living":
        if not ({"couch", "table"} & anchor_keys):
            return None
    elif env == "safehouse_bedroom":
        if "bed" not in anchor_keys:
            return None
    elif env in ("house_exterior", "city_street", "gas_station"):
        if "wall" not in anchor_keys:
            return None

    # Score de qualidade para priorizar os recortes mais ricos e bonitos
    score = len(anchor_keys) * 10 + min(len(walkable_cells), 12) + int(coverage * 20)
    if "window" in anchor_keys:
        score += 12
    if "door" in anchor_keys:
        score += 8
    if "microwave" in anchor_keys:
        score += 10

    return {
        "id": prefab_id,
        "env": env,
        "source": source,
        "coverage": round(coverage, 3),
        "score": int(score),
        "grid_size": {"width": crop_w, "height": crop_h, "interior_max": max(crop_w, crop_h) - 1},
        "placements": placements,
        "anchors": anchors,
        "walkable_cells": walkable_cells,
    }


def parse_tbx_file(
    tbx_path: str,
    pz_sprites: Dict[str, Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Converte um `.tbx` (XML do BuildingEd) em um prefab normalizado."""
    try:
        tree = ET.parse(tbx_path)
        root = tree.getroot()
    except (ET.ParseError, OSError):
        return None

    width = max(1, int(root.attrib.get("width") or 5))
    height = max(1, int(root.attrib.get("height") or 5))

    # Tabela 1-based de tile_entries
    tile_table: Dict[int, str] = {}
    used_idx = 1
    for entry in root.findall(".//tile_entry"):
        cat = str(entry.attrib.get("category") or "")
        for tile_el in entry.findall("tile"):
            tname = str(tile_el.attrib.get("tile") or "").strip()
            if tname:
                tile_table[used_idx] = tname
                used_idx += 1
        if not entry.findall("tile") and entry.attrib.get("tile"):
            tile_table[used_idx] = str(entry.attrib["tile"]).strip()
            used_idx += 1
        _ = cat

    floor_el = root.find("floor")
    if floor_el is None:
        return None

    region: Dict[Tuple[int, int], List[str]] = {}
    layer_order = ("Floor", "FloorGrime", "Walls", "Walls2", "WallOverlay", "Curtains", "Doors", "Windows", "Furniture", "Furniture2")
    layer_map = {str(t.attrib.get("layer") or ""): t for t in floor_el.findall("tiles")}
    ordered_els = [layer_map[l] for l in layer_order if l in layer_map] + [
        el for k, el in layer_map.items() if k not in layer_order
    ]

    for el in ordered_els:
        raw_csv = (el.text or "").strip()
        if not raw_csv:
            continue
        vals = [v.strip() for v in raw_csv.replace("\n", ",").split(",") if v.strip()]
        for i, val in enumerate(vals):
            try:
                tid = int(val)
            except ValueError:
                continue
            if tid <= 0:
                continue
            sp = tile_table.get(tid) or ""
            if not sp:
                continue
            x = i % width
            y = i // width
            if y < height:
                region.setdefault((x, y), []).append(sp)

    stem = os.path.splitext(os.path.basename(tbx_path))[0].lower()
    env = "safehouse_living"
    for kw, mapped in (
        ("kitchen", "safehouse_kitchen"),
        ("cozinha", "safehouse_kitchen"),
        ("bedroom", "safehouse_bedroom"),
        ("quarto", "safehouse_bedroom"),
        ("bunker", "bunker_basement"),
        ("porao", "bunker_basement"),
        ("street", "city_street"),
        ("rua", "city_street"),
        ("store", "store_supermarket"),
        ("market", "store_supermarket"),
        ("hospital", "hospital_clinic"),
        ("barn", "farm_barn"),
        ("garden", "vegetable_garden"),
        ("forest", "forest_woods"),
    ):
        if kw in stem:
            env = mapped
            break

    return postprocess_prefab_region(
        region_tiles=region,
        origin_x=0,
        origin_y=0,
        crop_w=min(width, 6),
        crop_h=min(height, 6),
        env=env,
        pz_sprites=pz_sprites,
        prefab_id=f"tbx:{stem}",
        source="tbx",
        surround_pad=0,
        apply_cutaway=(env not in EXTERIOR_ENVIRONMENTS),
    )


def build_pz_prefabs_catalog(
    game_dir: Optional[str] = None,
    cache_path: Optional[str] = None,
    custom_tbx_dir: Optional[str] = None,
    max_per_env: int = 4,
    max_cells_scan: int = 120,
) -> Dict[str, Any]:
    """Constrói `I:\\PZ-Assets-Blender\\pz_prefabs_cache.json` com recortes reais do mapa + `.tbx`."""
    eff_game = get_pz_game_dir(game_dir)
    eff_cache_path = cache_path or get_prefabs_cache_path()
    eff_tbx_dir = get_custom_tbx_dir(custom_tbx_dir)
    pz_idx = build_or_load_pz_index(game_dir=eff_game)
    pz_sprites: Dict[str, Dict[str, Any]] = pz_idx.get("sprites") or {}

    by_env: Dict[str, List[Dict[str, Any]]] = {env: [] for env in ALL_16_ENVIRONMENTS}

    def _add_candidate(pf: Optional[Dict[str, Any]]) -> None:
        if not pf:
            return
        env_k = pf["env"]
        bucket = by_env.setdefault(env_k, [])
        if any(x["id"] == pf["id"] for x in bucket):
            return
        bucket.append(pf)
        bucket.sort(key=lambda x: (-int(x.get("score") or 0), x["id"]))
        if len(bucket) > max_per_env:
            del bucket[max_per_env:]

    # 1. Prefabs customizados .tbx (BuildingEd)
    if eff_tbx_dir and os.path.isdir(eff_tbx_dir):
        for fname in sorted(os.listdir(eff_tbx_dir)):
            if fname.lower().endswith(".tbx"):
                _add_candidate(parse_tbx_file(os.path.join(eff_tbx_dir, fname), pz_sprites))

    # 2. Recortes reais de Muldraugh, KY (.lotheader + .lotpack)
    muld_dir = os.path.join(eff_game, "media", "maps", "Muldraugh, KY") if eff_game else ""
    if muld_dir and os.path.isdir(muld_dir):
        lh_files = [
            os.path.join(muld_dir, fn)
            for fn in os.listdir(muld_dir)
            if fn.endswith(".lotheader")
        ]
        lh_files.sort(key=lambda p: os.path.getsize(p), reverse=True)
        # Amostra híbrida: células urbanas grandes + suburbanas médias + rurais
        n_total = len(lh_files)
        selected: List[str] = []
        selected.extend(lh_files[: min(45, max_cells_scan // 2)])
        mid_start = max(0, n_total // 4)
        selected.extend(lh_files[mid_start : mid_start + 35])
        rural_start = max(0, (n_total * 2) // 3)
        selected.extend(lh_files[rural_start : rural_start + 40])
        seen_lh: Set[str] = set()
        scan_list = []
        for p in selected:
            if p not in seen_lh:
                seen_lh.add(p)
                scan_list.append(p)
            if len(scan_list) >= max_cells_scan:
                break

        for lh_path in scan_list:
            if all(len(by_env[e]) >= max_per_env for e in ("safehouse_kitchen", "safehouse_living", "safehouse_bedroom", "corridor_interior", "store_supermarket", "hospital_clinic", "bunker_basement", "military_outpost", "house_exterior", "city_street")):
                break
            cell_stem = os.path.splitext(os.path.basename(lh_path))[0]
            lp_path = os.path.join(muld_dir, f"world_{cell_stem}.lotpack")
            if not os.path.isfile(lp_path):
                continue
            try:
                header = parse_lotheader(lh_path)
            except Exception:
                continue

            for r_idx, room in enumerate(header["rooms"]):
                if room["level"] != 0 or not room["rects"]:
                    continue
                rname = str(room["name"] or "").strip().lower()
                mapped_env = ROOM_NAME_TO_ENV.get(rname)
                if not mapped_env:
                    continue
                rx, ry, rw, rh = room["rects"][0]
                if rw < 3 or rh < 3:
                    continue

                if len(by_env[mapped_env]) < max_per_env:
                    crop_w = min(rw, 5)
                    crop_h = min(rh, 5)
                    try:
                        reg = decode_lotpack_region(
                            lp_path, header, rx - 2, ry - 2, rx + crop_w - 1, ry + crop_h - 1, target_z=0
                        )
                    except Exception:
                        reg = {}
                    pf = postprocess_prefab_region(
                        reg, rx, ry, crop_w, crop_h, mapped_env, pz_sprites,
                        prefab_id=f"muld:{cell_stem}:r{r_idx}:{rname}",
                        source="lotpack",
                        surround_pad=2,
                        apply_cutaway=True,
                    )
                    _add_candidate(pf)

                # Extrai fachadas exteriores reais (somente se gy>=1 for 100% rua/quintal real, sem cômodo/escada interna!)
                def _is_true_outdoor_front(ext_pf: Optional[Dict[str, Any]]) -> bool:
                    if not ext_pf:
                        return False
                    front_floors = [
                        p for p in ext_pf["placements"]
                        if p["kind"] == "floor" and int(p.get("gy", 0)) >= 1
                    ]
                    if len(front_floors) < 12:
                        return False
                    if any(
                        p["sprite"].startswith(("floors_interior_", "fixtures_bathroom_", "fixtures_stairs_"))
                        for p in ext_pf["placements"]
                        if int(p.get("gy", 0)) >= 1
                    ):
                        return False
                    outdoor_floors = sum(
                        1 for p in front_floors
                        if p["sprite"].startswith(("blends_natural_", "blends_street_", "floors_exterior_street_", "floors_exterior_natural_"))
                    )
                    return (outdoor_floors / float(len(front_floors))) >= 0.70

                if rname in ("livingroom", "kitchen") and len(by_env["house_exterior"]) < max_per_env:
                    fy = ry + rh - 1
                    fx = rx
                    try:
                        ext_reg = decode_lotpack_region(
                            lp_path, header, fx, fy, fx + 5, fy + 5, target_z=0
                        )
                    except Exception:
                        ext_reg = {}
                    ext_pf = postprocess_prefab_region(
                        ext_reg, fx, fy, 6, 6, "house_exterior", pz_sprites,
                        prefab_id=f"muld:{cell_stem}:ext_h{r_idx}",
                        source="lotpack",
                        surround_pad=0,
                        apply_cutaway=False,
                    )
                    if _is_true_outdoor_front(ext_pf):
                        _add_candidate(ext_pf)

                if rname in ("grocery", "conveniencestore", "supermarket", "policeoffice", "office") and len(by_env["city_street"]) < max_per_env:
                    fy = ry + rh - 1
                    fx = rx
                    try:
                        st_reg = decode_lotpack_region(
                            lp_path, header, fx, fy, fx + 5, fy + 5, target_z=0
                        )
                    except Exception:
                        st_reg = {}
                    st_pf = postprocess_prefab_region(
                        st_reg, fx, fy, 6, 6, "city_street", pz_sprites,
                        prefab_id=f"muld:{cell_stem}:ext_s{r_idx}",
                        source="lotpack",
                        surround_pad=0,
                        apply_cutaway=False,
                    )
                    if _is_true_outdoor_front(st_pf) and any(
                        p["sprite"].startswith(("blends_street_", "floors_exterior_street_"))
                        for p in st_pf["placements"]
                    ):
                        _add_candidate(st_pf)

    total_prefabs = sum(len(v) for v in by_env.values())
    counts = {k: len(v) for k, v in by_env.items()}
    catalog = {
        "version": PREFABS_CACHE_VERSION,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "total_prefabs": total_prefabs,
        "counts": counts,
        "prefabs": by_env,
    }
    _atomic_write_json(eff_cache_path, catalog)
    return catalog


def count_cached_prefabs(cache_dir: Optional[str] = None) -> int:
    path = get_prefabs_cache_path(cache_dir)
    if not os.path.isfile(path):
        return 0
    try:
        data = json.loads(open(path, "r", encoding="utf-8").read())
        return int(data.get("total_prefabs") or sum(len(v) for v in (data.get("prefabs") or {}).values()))
    except (OSError, ValueError):
        return 0
