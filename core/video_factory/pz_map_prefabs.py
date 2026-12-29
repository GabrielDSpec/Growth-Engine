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

PREFABS_CACHE_VERSION = "2.2"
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


def _group_adjacent_rooms(rooms: Sequence[Dict[str, Any]]) -> List[List[int]]:
    """Agrupa cômodos de nível 0 que se tocam ou sobrepõem em prédios (union-find)."""
    n = len(rooms)
    if n == 0:
        return []
    parent = list(range(n))

    def _find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def _union(a: int, b: int) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[rb] = ra

    def _rects_touch(r1: Sequence[int], r2: Sequence[int]) -> bool:
        x1, y1, w1, h1 = r1
        x2, y2, w2, h2 = r2
        # Compartilham aresta (não apenas vértice diagonal) ou sobrepõem
        overlap_x = x1 < x2 + w2 and x2 < x1 + w1
        overlap_y = y1 < y2 + h2 and y2 < y1 + h1
        touch_x = (x1 + w1 == x2 or x2 + w2 == x1) and overlap_y
        touch_y = (y1 + h1 == y2 or y2 + h2 == y1) and overlap_x
        return (overlap_x and overlap_y) or touch_x or touch_y

    for i in range(n):
        ri = rooms[i].get("rects") or ()
        for j in range(i + 1, n):
            rj = rooms[j].get("rects") or ()
            if any(_rects_touch(a, b) for a in ri for b in rj):
                _union(i, j)

    groups: Dict[int, List[int]] = {}
    for i in range(n):
        groups.setdefault(_find(i), []).append(i)
    return list(groups.values())


def _clip_room_rects_local(
    header_rooms: Sequence[Dict[str, Any]],
    x0: int,
    y0: int,
    size: int,
) -> List[Dict[str, Any]]:
    """Recorta cômodos de nível 0 que intersectam `[x0..x0+size-1]×[y0..y0+size-1]`."""
    x1 = x0 + size
    y1 = y0 + size
    out: List[Dict[str, Any]] = []
    for r_idx, room in enumerate(header_rooms or ()):
        if int(room.get("level", -1)) != 0:
            continue
        rname = str(room.get("name") or "").strip().lower()
        clipped: List[List[int]] = []
        for rect in room.get("rects") or ():
            if not isinstance(rect, (list, tuple)) or len(rect) != 4:
                continue
            rx, ry, rw, rh = int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3])
            ix0 = max(rx, x0)
            iy0 = max(ry, y0)
            ix1 = min(rx + rw, x1)
            iy1 = min(ry + rh, y1)
            if ix1 > ix0 and iy1 > iy0:
                clipped.append([ix0 - x0, iy0 - y0, ix1 - ix0, iy1 - iy0])
        if clipped:
            out.append({"name": rname, "orig_idx": r_idx, "rects": clipped})
    return out


def extract_world_region(
    lotheader_path: str,
    lotpack_path: str,
    header: Dict[str, Any],
    center_x: int,
    center_y: int,
    size: int = 32,
    pz_sprites: Optional[Dict[str, Dict[str, Any]]] = None,
    region_id: str = "",
    allow_fallback_24: bool = True,
) -> Optional[Dict[str, Any]]:
    """Extrai região contínua de chunks (`32×32` ou fallback `24×24`) com cômodos, prédios e janelas de fuga."""
    from core.video_factory.pz_navgrid import build_navgrid, find_object_use_cell

    cell_size = 256 if header.get("is_b42") else 300
    sprites_map = pz_sprites or {}

    eff_size = max(16, int(size))
    edge_guard = max(14, eff_size // 2 + 2)  # 18 para 32×32, 14 para 24×24
    cx, cy = int(center_x), int(center_y)
    if (
        cx < edge_guard
        or cy < edge_guard
        or cx > cell_size - edge_guard
        or cy > cell_size - edge_guard
    ):
        if allow_fallback_24 and eff_size > 24:
            eff_size = 24
            edge_guard = 14
            if (
                cx < edge_guard
                or cy < edge_guard
                or cx > cell_size - edge_guard
                or cy > cell_size - edge_guard
            ):
                return None
        else:
            return None

    half = eff_size // 2
    x0 = cx - half
    y0 = cy - half
    x1 = x0 + eff_size - 1
    y1 = y0 + eff_size - 1
    if x0 < 0 or y0 < 0 or x1 >= cell_size or y1 >= cell_size:
        return None

    raw_tiles = decode_lotpack_region(lotpack_path, header, x0, y0, x1, y1, target_z=0)
    if not raw_tiles:
        return None

    local_tiles_tuple: Dict[Tuple[int, int], List[str]] = {}
    tiles_compact: Dict[str, List[str]] = {}
    total_sprites = 0
    indexed_sprites = 0
    for (wx, wy), stack in sorted(raw_tiles.items()):
        lx = int(wx) - x0
        ly = int(wy) - y0
        if not (0 <= lx < eff_size and 0 <= ly < eff_size):
            continue
        kept: List[str] = []
        for sp in stack or ():
            if not sp or str(sp).lower().startswith(_ROOF_PREFIXES):
                continue
            kept.append(str(sp))
            total_sprites += 1
            if sp in sprites_map:
                indexed_sprites += 1
        if kept:
            local_tiles_tuple[(lx, ly)] = kept
            tiles_compact[f"{lx},{ly}"] = kept

    if total_sprites == 0 or not local_tiles_tuple:
        return None
    coverage = indexed_sprites / float(total_sprites)
    if coverage < 0.90:
        return None

    rooms_local = _clip_room_rects_local(header.get("rooms") or (), x0, y0, eff_size)
    buildings = _group_adjacent_rooms(rooms_local)

    nav = build_navgrid(
        tiles=local_tiles_tuple,
        rooms_rects_local=rooms_local,
        sprites=sprites_map,
        width=eff_size,
        height=eff_size,
    )

    street_cells = 0
    yard_cells = 0
    for (gx, gy), cinfo in nav.cells.items():
        zone = cinfo.get("zone")
        if zone == "street":
            street_cells += 1
        elif zone == "exterior":
            stack = local_tiles_tuple.get((gx, gy)) or ()
            if any(str(s).lower().startswith("blends_natural_01_") or (str(s).lower().startswith("blends_natural_") and not str(s).lower().startswith("blends_natural_02_")) for s in stack):
                yard_cells += 1

    # Extrai âncoras e janelas por cômodo
    rooms_info: List[Dict[str, Any]] = []
    escape_windows: List[Dict[str, Any]] = []
    room_names_set: Set[str] = set()
    edge_offsets = (
        ("wall_s", 0, 1, "S", "front"),
        ("wall_e", 1, 0, "E", "front"),
        ("wall_n", 0, -1, "N", "back"),
        ("wall_w", -1, 0, "W", "back"),
    )

    for r_i, rm in enumerate(rooms_local):
        rname = rm["name"]
        room_names_set.add(rname)
        r_anchors: Dict[str, List[int]] = {}
        r_windows: List[Dict[str, Any]] = []
        seen_cells: Set[Tuple[int, int]] = set()
        for rect in rm["rects"]:
            rx, ry, rw, rh = rect
            for gx in range(rx, rx + rw):
                for gy in range(ry, ry + rh):
                    if (gx, gy) in seen_cells:
                        continue
                    seen_cells.add((gx, gy))
                    stack = local_tiles_tuple.get((gx, gy)) or ()
                    for sp in stack:
                        meta = sprites_map.get(sp)
                        sdef = (meta or {}).get("def") or {}
                        if not isinstance(sdef, dict):
                            sdef = {}
                        for ak in _detect_anchor_keys(sp, sdef):
                            r_anchors.setdefault(ak, [gx, gy])
                    cinfo = nav.cells.get((gx, gy))
                    edges = (cinfo or {}).get("edges") or {}
                    for ek, dx, dy, edge_lbl, side_lbl in edge_offsets:
                        if edges.get(ek) != "window":
                            continue
                        ox, oy = gx + dx, gy + dy
                        if not nav.in_bounds((ox, oy)):
                            continue
                        oz = nav.zone_of((ox, oy))
                        has_use_win = find_object_use_cell(nav, (gx, gy), actor_start_cell=None, prefer_same_zone=True) is not None
                        has_win_sp = any(
                            str(sp_c).lower().startswith("fixtures_windows_01_")
                            for c_chk in ((gx, gy), (ox, oy))
                            for sp_c in (local_tiles_tuple.get(c_chk) or ())
                        )
                        is_usable_win = bool(has_use_win and nav.is_walkable((ox, oy)) and has_win_sp)
                        win_entry = {
                            "room_idx": r_i,
                            "room_name": rname,
                            "inside_cell": [gx, gy],
                            "outside_cell": [ox, oy],
                            "edge": edge_lbl,
                            "side": side_lbl,
                            "outside_zone": oz,
                            "usable": is_usable_win,
                        }
                        r_windows.append(win_entry)
                        if rname == "kitchen" and oz in ("exterior", "street"):
                            escape_windows.append(win_entry)
        rooms_info.append(
            {
                "room_idx": r_i,
                "name": rname,
                "anchors": r_anchors,
                "windows": r_windows,
            }
        )

    cell_stem = os.path.splitext(os.path.basename(lotheader_path))[0]
    eff_id = region_id or f"reg:{cell_stem}:{x0}_{y0}_{eff_size}"
    return {
        "id": eff_id,
        "source": "lotpack_region",
        "cell": cell_stem,
        "origin": [x0, y0],
        "size": eff_size,
        "coverage": round(coverage, 4),
        "rooms": rooms_local,
        "buildings": buildings,
        "tiles": tiles_compact,
        "features": {
            "room_names": sorted(room_names_set),
            "rooms_info": rooms_info,
            "street_cells": int(street_cells),
            "yard_cells": int(yard_cells),
            "escape_windows": escape_windows,
        },
        "escape_windows": escape_windows,
    }


def _score_residential_region(region: Dict[str, Any]) -> Tuple[bool, int]:
    """Valida e pontua região `residential_block`: apenas casas isoladas (anti-duplex) com margem >= 6."""
    if float(region.get("coverage") or 0.0) < 0.95:
        return False, 0
    feats = region.get("features") or {}
    size = int(region.get("size") or 32)
    street_cells = int(feats.get("street_cells") or 0)
    yard_cells = int(feats.get("yard_cells") or 0)
    if street_cells < 24 or yard_cells < 40:
        return False, 0
    esc = feats.get("escape_windows") or []
    if not esc:
        return False, 0
    rooms = region.get("rooms") or []
    buildings = region.get("buildings") or []
    r2b: Dict[int, int] = {int(ri): bi for bi, b in enumerate(buildings) for ri in (b or ())}
    k_by_bld: Dict[int, int] = {
        bi: sum(
            1 for ri in (b or ())
            if 0 <= int(ri) < len(rooms) and str(rooms[int(ri)].get("name") or "").lower() == "kitchen"
        )
        for bi, b in enumerate(buildings)
    }
    # Anti-duplex: exige ao menos 1 janela frontal de fuga de prédio unifamiliar (1 cozinha) com margem >= 6
    margin = 6
    single_front_esc = [
        w for w in esc
        if w.get("side") == "front"
        and w.get("outside_zone") in ("exterior", "street")
        and bool(w.get("usable", True))
        and k_by_bld.get(r2b.get(int(w.get("room_idx", -1)), -1), 99) == 1
        and margin <= int(w["outside_cell"][0]) <= size - 1 - margin
        and margin <= int(w["outside_cell"][1]) <= size - 1 - margin
    ]
    if not single_front_esc:
        return False, 0
    rooms_info = feats.get("rooms_info") or []
    single_blds = {bi for bi, kc in k_by_bld.items() if kc == 1}
    kitchen_ok = False
    has_microwave = False
    has_table = False
    for ri in rooms_info:
        anc = set((ri.get("anchors") or {}).keys())
        if "table" in anc:
            has_table = True
        if ri.get("name") == "kitchen" and r2b.get(int(ri.get("room_idx", -1)), -1) in single_blds:
            if "counter" in anc and ({"stove", "fridge", "microwave", "sink"} & anc):
                kitchen_ok = True
            if "microwave" in anc:
                has_microwave = True
    if not kitchen_ok:
        return False, 0
    room_names = set(feats.get("room_names") or ())
    score = 40
    if any(w.get("outside_zone") == "exterior" for w in single_front_esc):
        score += 20
    if len(buildings) <= 2:
        score += 35
    elif len(buildings) <= 4:
        score += 15
    if yard_cells >= 200:
        score += 25
    if street_cells >= 100:
        score += 20
    if has_microwave:
        score += 12
    if "livingroom" in room_names:
        score += 8
    if "bedroom" in room_names:
        score += 5
    if has_table:
        score += 5
    return True, score


def _score_themed_region(region: Dict[str, Any], target_env: str) -> Tuple[bool, int]:
    """Valida e pontua regiões de outros grupos (hospital, loja, bunker, fazenda, etc.)."""
    if float(region.get("coverage") or 0.0) < 0.95:
        return False, 0
    feats = region.get("features") or {}
    rooms_info = feats.get("rooms_info") or []
    matching = [ri for ri in rooms_info if ROOM_NAME_TO_ENV.get(str(ri.get("name") or "")) == target_env]
    if not matching:
        return False, 0
    score = len(matching) * 10 + min(int(feats.get("street_cells") or 0), 40) + min(int(feats.get("yard_cells") or 0), 20)
    for ri in matching:
        score += len(ri.get("anchors") or {}) * 4
    return True, score


def build_pz_prefabs_catalog(
    game_dir: Optional[str] = None,
    cache_path: Optional[str] = None,
    custom_tbx_dir: Optional[str] = None,
    max_per_env: int = 4,
    max_cells_scan: int = 120,
    max_residential_regions: int = 12,
    max_other_regions: int = 3,
) -> Dict[str, Any]:
    """Constrói `I:\\PZ-Assets-Blender\\pz_prefabs_cache.json` com prefabs e regiões reais de chunks."""
    eff_game = get_pz_game_dir(game_dir)
    eff_cache_path = cache_path or get_prefabs_cache_path()
    eff_tbx_dir = get_custom_tbx_dir(custom_tbx_dir)
    pz_idx = build_or_load_pz_index(game_dir=eff_game)
    pz_sprites: Dict[str, Dict[str, Any]] = pz_idx.get("sprites") or {}

    by_env: Dict[str, List[Dict[str, Any]]] = {env: [] for env in ALL_16_ENVIRONMENTS}
    other_region_groups = (
        "hospital_clinic",
        "store_supermarket",
        "gas_station",
        "bunker_basement",
        "military_outpost",
        "farm_barn",
        "apartment_building",
    )
    world_regions: Dict[str, List[Dict[str, Any]]] = {
        "residential_block": [],
        **{g: [] for g in other_region_groups},
    }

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

    def _add_region(group: str, reg: Optional[Dict[str, Any]], score: int, cap: int) -> None:
        if not reg:
            return
        reg["score"] = int(score)
        bucket = world_regions.setdefault(group, [])
        if any(x["id"] == reg["id"] for x in bucket):
            return
        bucket.append(reg)
        bucket.sort(key=lambda x: (-int(x.get("score") or 0), x["id"]))
        if len(bucket) > cap:
            del bucket[cap:]

    # 1. Prefabs customizados .tbx (BuildingEd)
    if eff_tbx_dir and os.path.isdir(eff_tbx_dir):
        for fname in sorted(os.listdir(eff_tbx_dir)):
            if fname.lower().endswith(".tbx"):
                _add_candidate(parse_tbx_file(os.path.join(eff_tbx_dir, fname), pz_sprites))

    # 2. Recortes e regiões reais de Muldraugh, KY (.lotheader + .lotpack)
    muld_dir = os.path.join(eff_game, "media", "maps", "Muldraugh, KY") if eff_game else ""
    if muld_dir and os.path.isdir(muld_dir):
        lh_files = [
            os.path.join(muld_dir, fn)
            for fn in os.listdir(muld_dir)
            if fn.endswith(".lotheader")
        ]
        lh_files.sort(key=lambda p: os.path.getsize(p), reverse=True)
        # Amostra híbrida: prioriza células suburbanas (casas isoladas!) + urbanas + rurais
        n_total = len(lh_files)
        selected: List[str] = []
        selected.extend(lh_files[15:95])
        selected.extend(lh_files[: min(15, n_total)])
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
            if len(scan_list) >= max(max_cells_scan, 160):
                break

        for lh_path in scan_list:
            prefabs_done = all(
                len(by_env[e]) >= max_per_env
                for e in (
                    "safehouse_kitchen",
                    "safehouse_living",
                    "safehouse_bedroom",
                    "corridor_interior",
                    "store_supermarket",
                    "hospital_clinic",
                    "bunker_basement",
                    "military_outpost",
                    "house_exterior",
                    "city_street",
                )
            )
            regions_done = (
                len(world_regions["residential_block"]) >= max_residential_regions
                and all(len(world_regions[g]) >= max_other_regions for g in other_region_groups)
            )
            if prefabs_done and regions_done:
                break
            cell_stem = os.path.splitext(os.path.basename(lh_path))[0]
            lp_path = os.path.join(muld_dir, f"world_{cell_stem}.lotpack")
            if not os.path.isfile(lp_path):
                continue
            try:
                header = parse_lotheader(lh_path)
            except Exception:
                continue

            res_in_cell = 0
            other_in_cell: Dict[str, int] = {}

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

                # Região residencial contínua de chunks centrada na cozinha
                if rname == "kitchen" and res_in_cell < 4 and len(world_regions["residential_block"]) < max_residential_regions:
                    cx_r = rx + rw // 2
                    cy_r = ry + rh // 2
                    try:
                        reg = extract_world_region(
                            lh_path, lp_path, header, cx_r, cy_r, size=32, pz_sprites=pz_sprites,
                            region_id=f"reg:{cell_stem}:res_r{r_idx}",
                        )
                    except Exception:
                        reg = None
                    if reg is not None:
                        ok, sc_val = _score_residential_region(reg)
                        if ok:
                            _add_region("residential_block", reg, sc_val, max_residential_regions)
                            res_in_cell += 1

                # Regiões contínuas para demais grupos temáticos
                if (
                    mapped_env in other_region_groups
                    and other_in_cell.get(mapped_env, 0) < 2
                    and len(world_regions[mapped_env]) < max_other_regions
                ):
                    cx_r = rx + rw // 2
                    cy_r = ry + rh // 2
                    try:
                        reg_o = extract_world_region(
                            lh_path, lp_path, header, cx_r, cy_r, size=32, pz_sprites=pz_sprites,
                            region_id=f"reg:{cell_stem}:{mapped_env}_r{r_idx}",
                        )
                    except Exception:
                        reg_o = None
                    if reg_o is not None:
                        ok_o, sc_o = _score_themed_region(reg_o, mapped_env)
                        if ok_o:
                            _add_region(mapped_env, reg_o, sc_o, max_other_regions)
                            other_in_cell[mapped_env] = other_in_cell.get(mapped_env, 0) + 1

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

    # Guarda contra JSON > 25 MB (reduz regiões residenciais para 8 se necessário)
    total_prefabs = sum(len(v) for v in by_env.values())
    counts = {k: len(v) for k, v in by_env.items()}
    wr_counts = {k: len(v) for k, v in world_regions.items()}
    catalog = {
        "version": PREFABS_CACHE_VERSION,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "total_prefabs": total_prefabs,
        "counts": counts,
        "prefabs": by_env,
        "world_regions_counts": wr_counts,
        "world_regions": world_regions,
    }
    est_bytes = len(json.dumps(catalog, ensure_ascii=False).encode("utf-8"))
    if est_bytes > 25 * 1024 * 1024 and len(world_regions.get("residential_block") or []) > 8:
        world_regions["residential_block"] = world_regions["residential_block"][:8]
        catalog["world_regions_counts"] = {k: len(v) for k, v in world_regions.items()}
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
