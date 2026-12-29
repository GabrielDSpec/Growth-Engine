"""Seleção de regiões contínuas de chunks, recorte dinâmico por cena, cutaway frontal e conjuntos de móveis.

Integra `pz_map_prefabs.py` (regiões `.lotheader`/`.lotpack`), `pz_navgrid.py` (BFS com arestas)
e `blender_studio/iso_math.py` (fonte única da verdade de câmera ortográfica e escala pela porta).
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from core.video_factory.pz_map_prefabs import (
    ROOM_NAME_TO_ENV,
    _FLOOR_PREFIXES,
    _ROOF_PREFIXES,
    _WALL_PREFIXES,
    _WALL_TRIM_PREFIXES,
    _classify_sprite_layer,
    _detect_anchor_keys,
    _is_front_blocking_sprite,
)
from core.video_factory.pz_navgrid import (
    build_navgrid,
    build_path_waypoints,
    classify_wall_edges,
    find_locomotion_path,
    find_object_use_cell,
    process_frames_for_audio,
    survivor_speed_for_action,
)
from core.video_factory.pz_pack_reader import extract_tiles_by_prefixes

_ISO_MATH_MOD = None


def _load_iso_math():
    global _ISO_MATH_MOD
    if _ISO_MATH_MOD is not None:
        return _ISO_MATH_MOD
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    iso_path = os.path.join(root, "blender_studio", "iso_math.py")
    spec = importlib.util.spec_from_file_location("blender_iso_math", iso_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Não foi possível carregar {iso_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _ISO_MATH_MOD = mod
    return mod


LOCATION_GROUPS: Dict[str, Set[str]] = {
    "residential_block": {
        "safehouse_kitchen",
        "safehouse_living",
        "safehouse_bedroom",
        "corridor_interior",
        "house_exterior",
        "city_street",
        "alley_urban",
    },
    "hospital_clinic": {"hospital_clinic"},
    "store_supermarket": {"store_supermarket"},
    "gas_station": {"gas_station"},
    "bunker_basement": {"bunker_basement"},
    "military_outpost": {"military_outpost"},
    "farm_barn": {"farm_barn"},
    "apartment_building": {"apartment_building"},
}

_THEME_TO_GROUP: Dict[str, str] = {
    theme: grp
    for grp, themes in LOCATION_GROUPS.items()
    for theme in themes
}

_THEME_ROOM_NAMES: Dict[str, Tuple[str, ...]] = {
    "safehouse_kitchen": ("kitchen",),
    "safehouse_living": ("livingroom",),
    "safehouse_bedroom": ("bedroom",),
    "corridor_interior": ("hall", "foyer", "corridor"),
    "hospital_clinic": ("medical", "clinic", "hospital", "doctor"),
    "store_supermarket": ("grocery", "supermarket", "conveniencestore", "store"),
    "gas_station": ("gasstore", "gasstation", "garage"),
    "bunker_basement": ("basement", "storage", "storageunit"),
    "military_outpost": ("armory", "gunstore", "policeoffice", "policestation", "security"),
    "farm_barn": ("barn", "farmstorage", "shed"),
    "apartment_building": ("livingroom", "bedroom", "office"),
}

_FACING_DELTA: Dict[str, Tuple[int, int]] = {
    "S": (0, 1),
    "N": (0, -1),
    "E": (1, 0),
    "W": (-1, 0),
}

# Catálogo genérico de auto-posicionamento para `focal_object` ausentes no recorte `.lotpack`.
# `placement`: "countertop" (sobre balcão livre) ou "floor" (célula walkable livre).
_AUTO_FOCAL_SPRITES: Dict[str, Dict[str, Any]] = {
    "microwave": {
        "placement": "countertop",
        "by_facing": {
            "S": "appliances_cooking_01_25",
            "E": "appliances_cooking_01_24",
            "W": "appliances_cooking_01_26",
            "N": "appliances_cooking_01_27",
        },
        "default": "appliances_cooking_01_25",
    },
    "crates": {
        "placement": "floor",
        "default": "carpentry_01_16",
    },
    "campfire": {
        "placement": "floor",
        "default": "camping_01_4",
    },
}


def _open_window_sprite(sprite: str, sprites: Dict[str, Dict[str, Any]]) -> Optional[str]:
    """Mapeia sprite de janela fechada (`fixtures_windows_*_<k>`) para variante aberta (`+2` ou `+6`)."""
    sp = str(sprite or "").strip()
    if not sp.lower().startswith("fixtures_windows_") or "curtains" in sp.lower():
        return None
    if "_" not in sp:
        return None
    prefix, idx_s = sp.rsplit("_", 1)
    if not idx_s.isdigit():
        return None
    idx = int(idx_s)
    mod = idx % 8
    # Em PZ, índices mod 8 em (0, 1) são fechados; (6, 7) sem vidro (vão alpha==0 total!); (2, 3) sash erguido
    if mod in (6, 7):
        return sp
    if mod in (2, 3):
        open_no_glass = f"{prefix}_{idx + 4}"
        return open_no_glass if open_no_glass in sprites else sp
    if mod in (0, 1):
        for delta in (6, 2):
            cand = f"{prefix}_{idx + delta}"
            if cand in sprites:
                return cand
    return None


def _kitchens_by_building(region: Dict[str, Any]) -> Dict[int, int]:
    """Retorna `{building_idx: num_cozinhas}` para diferenciar casas independentes de geminadas."""
    rms = region.get("rooms") or []
    out: Dict[int, int] = {}
    for bi, bld in enumerate(region.get("buildings") or ()):
        out[bi] = sum(
            1 for ri in (bld or ())
            if 0 <= int(ri) < len(rms) and str(rms[int(ri)].get("name") or "").lower() == "kitchen"
        )
    return out


def _room_to_building_idx(region: Dict[str, Any]) -> Dict[int, int]:
    out: Dict[int, int] = {}
    for bi, bld in enumerate(region.get("buildings") or ()):
        for ri in (bld or ()):
            out[int(ri)] = bi
    return out


_SURFACE_INTERACT_ACTIONS = {"loot_mid", "loot_low", "pour_water", "extinguish"}


def _counter_sprite_facing(sprite: str, sprites: Dict[str, Dict[str, Any]]) -> str:
    sdef = ((sprites.get(sprite) or {}).get("def") or {}) if isinstance(sprites.get(sprite), dict) else {}
    fac = str(sdef.get("facing") or "").strip().upper()
    return fac if fac in ("N", "S", "E", "W") else ""


def _cardinal_facing_toward(src_cell: Sequence[float], dst_cell: Sequence[float]) -> str:
    """Retorna a face cardinal (`N`/`S`/`E`/`W`) de `src_cell` apontando diretamente para `dst_cell`."""
    dx = float(dst_cell[0]) - float(src_cell[0])
    dy = float(dst_cell[1]) - float(src_cell[1])
    if abs(dx) >= abs(dy):
        return "E" if dx >= 0 else "W"
    return "S" if dy >= 0 else "N"


def _pick_directional_sprite(
    base_sprite_or_spec: Any,
    target_facing: str,
    sprites: Dict[str, Dict[str, Any]],
) -> str:
    """Seleciona a variante direcional cujo `def.facing` coincide com `target_facing` (qualquer prop 4-vias)."""
    tf = str(target_facing or "").strip().upper()
    if isinstance(base_sprite_or_spec, dict):
        by_fac = base_sprite_or_spec.get("by_facing") or {}
        cand = str(by_fac.get(tf) or base_sprite_or_spec.get("default") or "")
        if cand and cand in sprites:
            return cand
        base_sp = str(base_sprite_or_spec.get("default") or "")
    else:
        base_sp = str(base_sprite_or_spec or "")
    if not base_sp:
        return ""
    meta = sprites.get(base_sp) or {}
    sdef = meta.get("def") if isinstance(meta.get("def"), dict) else {}
    if not tf or str(sdef.get("facing") or "").strip().upper() == tf:
        return base_sp
    cn = str(sdef.get("custom_name") or "").strip().lower()
    gn = str(sdef.get("group_name") or "").strip().lower()
    prefix = base_sp.rsplit("_", 1)[0] + "_" if "_" in base_sp else ""
    best = base_sp
    for sp_k, sp_v in sprites.items():
        if prefix and not str(sp_k).startswith(prefix):
            continue
        d_k = sp_v.get("def") if isinstance(sp_v, dict) and isinstance(sp_v.get("def"), dict) else {}
        if str(d_k.get("facing") or "").strip().upper() != tf:
            continue
        if cn and str(d_k.get("custom_name") or "").strip().lower() != cn:
            continue
        if gn and str(d_k.get("group_name") or "").strip().lower() == gn:
            return str(sp_k)
        best = str(sp_k)
    return best


def _find_best_counter_for_prop(
    focus_room: Dict[str, Any],
    tiles_full: Dict[Tuple[int, int], List[str]],
    sprites: Dict[str, Dict[str, Any]],
    nav: Any,
    prop_spec: Dict[str, Any],
    ignore_busy_prop: str = "",
) -> Optional[Tuple[Tuple[int, int], str, Tuple[int, int]]]:
    """Escolhe o melhor balcão reto (não-quina) com `use_cell` cardinal acessível e prop voltado para ela."""
    r_cells = sorted(_room_cells_set(focus_room))
    if not r_cells:
        return None
    cx_avg = sum(c[0] for c in r_cells) / float(len(r_cells))
    cy_avg = sum(c[1] for c in r_cells) / float(len(r_cells))
    best_rank = None
    best_result = None
    for cell in r_cells:
        stack = tiles_full.get(cell) or []
        counter_sp = next(
            (
                s for s in stack
                if str(s).lower().startswith("fixtures_counters_")
                and "top" not in str(s).lower()
            ),
            None,
        )
        if not counter_sp:
            continue
        busy = any(
            str(s) != ignore_busy_prop
            and str(s).lower().startswith(("fixtures_sinks_", "appliances_cooking_", "appliances_refrigeration_"))
            for s in stack
        )
        if busy:
            continue
        use_c = find_object_use_cell(nav, cell, actor_start_cell=None, prefer_same_zone=True)
        if use_c is None:
            continue
        if abs(use_c[0] - cell[0]) + abs(use_c[1] - cell[1]) != 1:
            continue
        c_def = ((sprites.get(counter_sp) or {}).get("def") or {}) if isinstance(sprites.get(counter_sp), dict) else {}
        is_corner_pen = 1 if bool(c_def.get("is_corner")) else 0
        dir_to_use = _cardinal_facing_toward(cell, use_c)
        c_fac = str(c_def.get("facing") or "").strip().upper()
        facing_mismatch_pen = 0 if (c_fac == dir_to_use) else 1
        cand_sp = _pick_directional_sprite(prop_spec, dir_to_use, sprites)
        if not cand_sp or cand_sp not in sprites:
            continue
        dist_mid = (cell[0] - cx_avg) ** 2 + (cell[1] - cy_avg) ** 2
        rank = (is_corner_pen, facing_mismatch_pen, dist_mid, cell[0] * 100 + cell[1])
        if best_rank is None or rank < best_rank:
            best_rank = rank
            best_result = (cell, cand_sp, use_c)
    return best_result


def _matches_focal_prop_sprite(sprite: str, fk: str, sprites: Dict[str, Dict[str, Any]]) -> bool:
    s_low = str(sprite or "").lower()
    d = ((sprites.get(sprite) or {}).get("def") or {}) if isinstance(sprites.get(sprite), dict) else {}
    cn = str(d.get("custom_name") or "").lower()
    if fk == "microwave":
        return "microwave" in cn or s_low.startswith(tuple(f"appliances_cooking_01_{i}" for i in range(24, 32)))
    return bool(fk) and (fk in cn or fk in s_low)


def _ensure_focal_object_in_room(
    focal_key: str,
    focus_room: Optional[Dict[str, Any]],
    focus_room_idx: int,
    region_id: str,
    tiles_full: Dict[Tuple[int, int], List[str]],
    focus_anchors: Dict[str, List[int]],
    sprites: Dict[str, Dict[str, Any]],
    nav: Any,
    world_state: Optional[Dict[str, Any]] = None,
    is_interior: bool = True,
) -> Optional[Tuple[int, int]]:
    """Auto-posiciona, realoca (se em quina inacessível) e orienta `focal_object` para sua `use_cell`."""
    fk = str(focal_key or "").strip().lower()
    if not fk:
        return None
    spec = _AUTO_FOCAL_SPRITES.get(fk)
    if not spec:
        return None

    inj_cache = world_state.setdefault("injected_focal_objects", {}) if isinstance(world_state, dict) else {}
    ck = f"{region_id}:{focus_room_idx}:{fk}"
    cached = inj_cache.get(ck)
    if isinstance(cached, dict) and cached.get("sprite") and cached.get("cell"):
        rem_from = cached.get("removed_from")
        rem_sp = str(cached.get("removed_sprite") or "")
        if isinstance(rem_from, (list, tuple)) and len(rem_from) == 2 and rem_sp:
            rx, ry = int(rem_from[0]), int(rem_from[1])
            if (rx, ry) in tiles_full and rem_sp in tiles_full[(rx, ry)]:
                tiles_full[(rx, ry)] = [s for s in tiles_full[(rx, ry)] if s != rem_sp]
        cx, cy = int(cached["cell"][0]), int(cached["cell"][1])
        sp_name = str(cached["sprite"])
        if sp_name in sprites:
            stack = tiles_full.setdefault((cx, cy), [])
            if sp_name not in stack:
                stack.append(sp_name)
            focus_anchors[fk] = [cx, cy]
            return (cx, cy)

    placement = str(spec.get("placement") or "floor")

    # Se o prop já existe no `.lotpack`, verifica acessibilidade e orienta frente para `use_cell`!
    if fk in focus_anchors:
        if placement == "countertop" and focus_room is not None:
            ex_c = (int(focus_anchors[fk][0]), int(focus_anchors[fk][1]))
            ex_stack = list(tiles_full.get(ex_c) or ())
            ex_prop_sp = next((s for s in ex_stack if _matches_focal_prop_sprite(s, fk, sprites)), "")
            ex_use = find_object_use_cell(nav, ex_c, actor_start_cell=None, prefer_same_zone=True)
            is_cardinal_use = bool(ex_use is not None and abs(ex_use[0] - ex_c[0]) + abs(ex_use[1] - ex_c[1]) == 1)
            if ex_prop_sp and is_cardinal_use and ex_use is not None:
                dir_to_use = _cardinal_facing_toward(ex_c, ex_use)
                oriented_sp = _pick_directional_sprite(ex_prop_sp, dir_to_use, sprites)
                if oriented_sp and oriented_sp != ex_prop_sp and oriented_sp in sprites:
                    tiles_full[ex_c] = [oriented_sp if s == ex_prop_sp else s for s in ex_stack]
                    inj_cache[ck] = {
                        "cell": [ex_c[0], ex_c[1]],
                        "sprite": oriented_sp,
                        "removed_from": [ex_c[0], ex_c[1]],
                        "removed_sprite": ex_prop_sp,
                    }
                return ex_c
            if ex_prop_sp and not is_cardinal_use:
                # Prop preso em balcão de quina inacessível -> realoca para balcão reto com face livre!
                found = _find_best_counter_for_prop(
                    focus_room, tiles_full, sprites, nav, spec, ignore_busy_prop=ex_prop_sp
                )
                if found is not None:
                    new_c, new_sp, _new_use = found
                    tiles_full[ex_c] = [s for s in ex_stack if s != ex_prop_sp]
                    tiles_full.setdefault(new_c, []).append(new_sp)
                    focus_anchors[fk] = [new_c[0], new_c[1]]
                    inj_cache[ck] = {
                        "cell": [new_c[0], new_c[1]],
                        "sprite": new_sp,
                        "removed_from": [ex_c[0], ex_c[1]],
                        "removed_sprite": ex_prop_sp,
                    }
                    return new_c
        return (int(focus_anchors[fk][0]), int(focus_anchors[fk][1]))

    if placement == "countertop":
        if focus_room is None:
            return None
        found = _find_best_counter_for_prop(focus_room, tiles_full, sprites, nav, spec)
        if found is None:
            return None
        chosen, chosen_sp, _chosen_use = found
        tiles_full.setdefault(chosen, []).append(chosen_sp)
        focus_anchors[fk] = [chosen[0], chosen[1]]
        inj_cache[ck] = {"cell": [chosen[0], chosen[1]], "sprite": chosen_sp}
        return chosen

    # placement == "floor"
    cand_sp = str(spec.get("default") or "")
    if cand_sp not in sprites:
        return None
    if focus_room is not None and is_interior:
        pool = [c for c in sorted(_room_cells_set(focus_room)) if nav.is_walkable(c) and not nav.is_front_occluded(c)]
    else:
        pool = [c for c, info in sorted(nav.cells.items()) if info.get("walkable") and info.get("zone") in ("exterior", "street")]
    if not pool:
        return None
    chosen = pool[len(pool) // 2]
    tiles_full.setdefault(chosen, []).append(cand_sp)
    focus_anchors[fk] = [chosen[0], chosen[1]]
    inj_cache[ck] = {"cell": [chosen[0], chosen[1]], "sprite": cand_sp}
    return chosen


def location_group_for_theme(theme: str) -> str:
    """Retorna o grupo de região contínua para um dos 16 ambientes (ou `""` se sem região)."""
    t = str(theme or "").strip().lower()
    if t == "corridor_panic":
        t = "corridor_interior"
    return _THEME_TO_GROUP.get(t, "")


def _parse_region_tiles(region: Dict[str, Any]) -> Dict[Tuple[int, int], List[str]]:
    out: Dict[Tuple[int, int], List[str]] = {}
    raw = region.get("tiles") or {}
    for k, v in raw.items():
        if isinstance(k, tuple) and len(k) == 2:
            out[(int(k[0]), int(k[1]))] = list(v or ())
            continue
        ks = str(k)
        if "," not in ks:
            continue
        sx, sy = ks.split(",", 1)
        try:
            out[(int(sx), int(sy))] = list(v or ())
        except ValueError:
            continue
    return out


def _region_sprite_coverage(region: Dict[str, Any], sprites: Dict[str, Dict[str, Any]]) -> float:
    raw = region.get("tiles") or {}
    total = 0
    hit = 0
    for stack in raw.values():
        for sp in stack or ():
            if not sp or str(sp).lower().startswith(_ROOF_PREFIXES):
                continue
            total += 1
            if sp in sprites:
                hit += 1
    if total == 0:
        return 0.0
    return hit / float(total)


def select_world_region(
    scenes: Sequence[Dict[str, Any]],
    regions_by_group: Dict[str, List[Dict[str, Any]]],
    sprites: Dict[str, Dict[str, Any]],
    seed: str = "",
    scene_themes: Optional[Sequence[str]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Seleciona deterministicamente uma região de chunks por grupo de local atendendo todo o roteiro."""
    if not regions_by_group or not scenes:
        return {}

    reqs_by_group: Dict[str, Dict[str, Any]] = {}
    for idx, sc in enumerate(scenes):
        if not isinstance(sc, dict):
            continue
        director = sc.get("director") if isinstance(sc.get("director"), dict) else {}
        if scene_themes and idx < len(scene_themes):
            theme = str(scene_themes[idx] or "")
        else:
            theme = str(director.get("environment") or sc.get("environment") or "").strip().lower()
        grp = location_group_for_theme(theme)
        if not grp:
            continue
        req = reqs_by_group.setdefault(
            grp,
            {
                "rooms": set(),
                "needs_yard": False,
                "needs_street": False,
                "needs_escape_window": False,
            },
        )
        if theme in _THEME_ROOM_NAMES:
            req["rooms"].add(_THEME_ROOM_NAMES[theme][0])
        if theme == "house_exterior":
            req["needs_yard"] = True
        if theme in ("city_street", "alley_urban"):
            req["needs_street"] = True
        d_action = str(director.get("character_action") or "").strip().lower()
        d_focal = str(director.get("focal_object") or "").strip().lower()
        if d_action == "climb_window" or d_focal == "window":
            req["needs_escape_window"] = True

    selected: Dict[str, Dict[str, Any]] = {}
    for grp, req in reqs_by_group.items():
        bucket = regions_by_group.get(grp) or []
        if not isinstance(bucket, list) or not bucket:
            continue
        scored: List[Tuple[int, int, str, Dict[str, Any]]] = []
        for reg in bucket:
            if not isinstance(reg, dict):
                continue
            if _region_sprite_coverage(reg, sprites) < 0.95:
                continue
            feats = reg.get("features") or {}
            room_names = set(feats.get("room_names") or ())
            esc = feats.get("escape_windows") or reg.get("escape_windows") or []
            street_cnt = int(feats.get("street_cells") or 0)
            yard_cnt = int(feats.get("yard_cells") or 0)

            met_count = 0
            for needed_r in req["rooms"]:
                if needed_r in room_names:
                    met_count += 1
            if req["needs_yard"] and yard_cnt >= 8:
                met_count += 1
            if req["needs_street"] and street_cnt >= 16:
                met_count += 1
                # Prefere regiões cuja rua atravessa o miolo (longe da borda), evitando empurrar o protagonista fora da tela
                r_sz = int(reg.get("size") or 32)
                if r_sz >= 24:
                    inner_st = 0
                    for tk, tv in (reg.get("tiles") or {}).items():
                        if "," not in str(tk):
                            continue
                        sx, sy = str(tk).split(",", 1)
                        try:
                            ix, iy = int(sx), int(sy)
                        except ValueError:
                            continue
                        if 5 <= ix <= r_sz - 6 and 5 <= iy <= r_sz - 6:
                            if any(str(sp).lower().startswith(("blends_street_", "floors_exterior_street_")) for sp in (tv or ())):
                                inner_st += 1
                    if inner_st >= 16:
                        base_score_bonus = 35
                    else:
                        base_score_bonus = -15
                else:
                    base_score_bonus = 0
            else:
                base_score_bonus = 0
            if req["needs_escape_window"] and len(esc) >= 1:
                met_count += 1

            total_reqs = (
                len(req["rooms"])
                + int(req["needs_yard"])
                + int(req["needs_street"])
                + int(req["needs_escape_window"])
            )
            all_met = 1 if met_count == total_reqs else 0
            base_score = int(reg.get("score") or 0) + base_score_bonus
            if grp == "residential_block":
                r_sz = int(reg.get("size") or 32)
                margin_ok = max(4, min(6, r_sz // 6))
                k_by_bld = _kitchens_by_building(reg)
                r2b = _room_to_building_idx(reg)
                single_blds = {bi for bi, kc in k_by_bld.items() if kc == 1}
                centered_front_ext = [
                    w for w in esc
                    if w.get("side") == "front"
                    and w.get("outside_zone") == "exterior"
                    and margin_ok <= int(w["outside_cell"][0]) <= r_sz - 1 - margin_ok
                    and margin_ok <= int(w["outside_cell"][1]) <= r_sz - 1 - margin_ok
                ]
                has_single_centered_front_ext = any(
                    r2b.get(int(w.get("room_idx", -1)), -1) in single_blds
                    for w in centered_front_ext
                )
                if has_single_centered_front_ext:
                    base_score += 80
                elif centered_front_ext:
                    base_score += 45
                else:
                    base_score -= 35
            if req["needs_escape_window"] and any(w.get("side") == "front" for w in esc):
                base_score += 20
            if (req["needs_yard"] or req["needs_escape_window"]) and any(
                w.get("side") == "front" and w.get("outside_zone") == "exterior" for w in esc
            ):
                base_score += 25
            rid = str(reg.get("id") or "")
            tie = hashlib.sha256(f"{seed}:{rid}".encode("utf-8")).hexdigest()[:12]
            scored.append((all_met * 100 + met_count * 10, base_score, tie, reg))

        if not scored:
            continue
        scored.sort(key=lambda t: (-t[0], -t[1], t[2]))
        selected[grp] = scored[0][3]
    return selected


def zoom_for_framing(camera_framing: str, theme: str = "") -> float:
    """Fator de zoom base para `compute_scene_render_window` por enquadramento."""
    cf = str(camera_framing or "medium_action").strip().lower()
    if cf == "closeup_focal":
        z = 0.78
    elif cf == "medium_action":
        z = 0.94
    elif cf in ("wide_establishing", "low_tension"):
        z = 1.10
    else:
        z = 0.96
    if str(theme or "").strip().lower() == "city_street":
        z += 0.08
    return round(min(1.25, max(0.72, z)), 4)


def compute_scene_render_window(
    region_w: int,
    region_h: int,
    focus_cell: Tuple[float, float],
    action_cells: Sequence[Tuple[float, float]],
    width: int,
    height: int,
    zoom_mult: float = 0.94,
    cutscene: bool = True,
    margin: int = 3,
) -> Dict[str, Any]:
    """Calcula janela dinâmica de tiles cobrindo câmera + ação + margem anti-vazio, clampada na região."""
    iso_math = _load_iso_math()
    rw = max(1, int(region_w))
    rh = max(1, int(region_h))
    fx, fy = float(focus_cell[0]), float(focus_cell[1])
    zm = max(0.72, min(1.25, float(zoom_mult)))
    pad = max(0, int(margin))

    def _vis_bbox(fcx: float, fcy: float, z: float) -> Tuple[float, float, float, float]:
        ortho = iso_math.ortho_scale_for(width, height, zoom_mult=z, cutscene=cutscene)
        u0, u1, v0, v1 = iso_math.visible_screen_rect((fcx, fcy), ortho, width, height)
        corners = [
            iso_math.floor_screen_to_grid(u0, v0),
            iso_math.floor_screen_to_grid(u1, v0),
            iso_math.floor_screen_to_grid(u0, v1),
            iso_math.floor_screen_to_grid(u1, v1),
        ]
        xs = [c[0] for c in corners]
        ys = [c[1] for c in corners]
        return min(xs), min(ys), max(xs), max(ys)

    def _shift_inward(fcx: float, fcy: float, vx0: float, vy0: float, vx1: float, vy1: float) -> Tuple[float, float]:
        guard = 1.0
        nfx, nfy = fcx, fcy
        if vx0 < guard:
            nfx += guard - vx0
        elif vx1 > (rw - 1) - guard:
            nfx -= vx1 - ((rw - 1) - guard)
        if vy0 < guard:
            nfy += guard - vy0
        elif vy1 > (rh - 1) - guard:
            nfy -= vy1 - ((rh - 1) - guard)
        nfx = max(0.0, min(float(rw - 1), nfx))
        nfy = max(0.0, min(float(rh - 1), nfy))
        return nfx, nfy

    vx0, vy0, vx1, vy1 = _vis_bbox(fx, fy, zm)
    if vx0 < 1.0 or vy0 < 1.0 or vx1 > (rw - 2.0) or vy1 > (rh - 2.0):
        fx, fy = _shift_inward(fx, fy, vx0, vy0, vx1, vy1)
        vx0, vy0, vx1, vy1 = _vis_bbox(fx, fy, zm)

    for _ in range(12):
        fits = (vx0 >= 0.0 and vy0 >= 0.0 and vx1 <= float(rw - 1) and vy1 <= float(rh - 1))
        if fits or zm <= 0.7201:
            break
        zm = max(0.72, zm * 0.94)
        vx0, vy0, vx1, vy1 = _vis_bbox(fx, fy, zm)
        if vx0 < 1.0 or vy0 < 1.0 or vx1 > (rw - 2.0) or vy1 > (rh - 2.0):
            fx, fy = _shift_inward(fx, fy, vx0, vy0, vx1, vy1)
            vx0, vy0, vx1, vy1 = _vis_bbox(fx, fy, zm)

    void_risk = bool(vx0 < 0.0 or vy0 < 0.0 or vx1 > float(rw - 1) or vy1 > float(rh - 1))

    import math

    ux0 = int(math.floor(vx0))
    uy0 = int(math.floor(vy0))
    ux1 = int(math.ceil(vx1))
    uy1 = int(math.ceil(vy1))
    for ac in action_cells or ():
        if isinstance(ac, (list, tuple)) and len(ac) == 2:
            ax, ay = int(round(ac[0])), int(round(ac[1]))
            ux0 = min(ux0, ax)
            uy0 = min(uy0, ay)
            ux1 = max(ux1, ax)
            uy1 = max(uy1, ay)

    x0 = max(0, ux0 - pad)
    y0 = max(0, uy0 - pad)
    x1 = min(rw - 1, ux1 + pad)
    y1 = min(rh - 1, uy1 + pad)

    return {
        "x0": int(x0),
        "y0": int(y0),
        "x1": int(x1),
        "y1": int(y1),
        "focus_cell": [round(fx, 2), round(fy, 2)],
        "zoom_mult": round(zm, 4),
        "void_risk": void_risk,
    }


def apply_front_cutaway(
    tiles: Dict[Tuple[int, int], List[str]],
    focus_room: Dict[str, Any],
    rooms_local: Sequence[Dict[str, Any]],
    buildings: Sequence[Sequence[int]],
    sprites: Dict[str, Dict[str, Any]],
) -> Dict[Tuple[int, int], List[str]]:
    """Remove paredes/portas/janelas frontais (S/E) do cômodo foco e do mesmo prédio à frente da câmera."""
    rects = focus_room.get("rects") or ()
    if not rects:
        return {k: list(v) for k, v in tiles.items()}

    rx0 = min(int(r[0]) for r in rects)
    ry0 = min(int(r[1]) for r in rects)
    rx1 = max(int(r[0]) + int(r[2]) - 1 for r in rects)
    ry1 = max(int(r[1]) + int(r[3]) - 1 for r in rects)

    focus_orig_idx = focus_room.get("orig_idx")
    focus_list_idx = -1
    for i, rm in enumerate(rooms_local):
        if rm is focus_room or (focus_orig_idx is not None and rm.get("orig_idx") == focus_orig_idx):
            focus_list_idx = i
            break

    same_building_cells: Set[Tuple[int, int]] = set()
    for bld in buildings or ():
        if focus_list_idx in bld:
            for r_i in bld:
                if 0 <= r_i < len(rooms_local):
                    for rect in rooms_local[r_i].get("rects") or ():
                        bx, by, bw, bh = int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3])
                        for gx in range(bx, bx + bw):
                            for gy in range(by, by + bh):
                                same_building_cells.add((gx, gy))
            break

    out: Dict[Tuple[int, int], List[str]] = {}
    # Pré-calcula a casca exterior frontal do mesmo prédio (parede tijolo/porta/janela do lado S/E)
    front_shell_cells: Set[Tuple[int, int]] = set()
    for (bx, by) in same_building_cells:
        for (sx, sy) in ((bx + 1, by), (bx, by + 1), (bx + 1, by + 1)):
            if (sx, sy) not in same_building_cells and (sx > rx1 or sy > ry1):
                front_shell_cells.add((sx, sy))

    for (gx, gy), stack in tiles.items():
        new_stack: List[str] = []
        is_front_south_border = (gy == ry1 + 1 and rx0 <= gx <= rx1)
        is_front_east_border = (gx == rx1 + 1 and ry0 <= gy <= ry1)
        is_front_corner = (gx == rx1 + 1 and gy == ry1 + 1)
        is_inner_front_edge = (rx0 <= gx <= rx1 and gy == ry1) or (ry0 <= gy <= ry1 and gx == rx1)
        is_ahead_same_building = (gx, gy) in same_building_cells and (gx > rx1 or gy > ry1)
        is_ahead_shell = (gx, gy) in front_shell_cells
        in_front_fence_cone = (
            gx >= rx0 - 1
            and gy >= ry0 - 1
            and (gx > rx1 or gy > ry1)
            and (gx + gy) <= (rx1 + ry1 + 8)
        )

        for sp in stack:
            sp_l = str(sp or "").lower()
            meta = sprites.get(sp) or {}
            sdef = meta.get("def") if isinstance(meta.get("def"), dict) else {}
            if is_inner_front_edge and sp_l.startswith(("curtains_", "fixtures_windows_curtains_")):
                att = str(sdef.get("attached") or sdef.get("facing") or "").strip().upper()
                if not att or att in ("S", "E"):
                    continue
            if in_front_fence_cone and sp_l.startswith("fencing_"):
                continue
            if _is_front_blocking_sprite(sp, sdef):
                if is_ahead_same_building or is_ahead_shell or is_front_corner:
                    continue
                if is_front_south_border:
                    edges = classify_wall_edges(sp, meta)
                    if not edges or "N" in edges:
                        continue
                if is_front_east_border:
                    edges = classify_wall_edges(sp, meta)
                    if not edges or "W" in edges:
                        continue
            # Remove também wall_trim/lighting/overlay presos às paredes frontais removidas
            if (is_ahead_same_building or is_ahead_shell) and sp_l.startswith(
                ("overlay_grime_wall_", "walls_detailing_", "fixtures_doors_", "fixtures_windows_", "lighting_outdoor_", "lighting_indoor_")
            ):
                continue
            new_stack.append(sp)
        out[(gx, gy)] = new_stack
    return out


def apply_exterior_occluder_cutaway(
    tiles: Dict[Tuple[int, int], List[str]],
    actor_path: Sequence[Sequence[float]],
    protected_cells: Set[Tuple[int, int]],
    sprites: Dict[str, Dict[str, Any]],
    rooms_local: Sequence[Dict[str, Any]] = (),
) -> Dict[Tuple[int, int], List[str]]:
    """Remove paredes/janelas/adornos de alas adjacentes que ocluam frontalmente a trajetória externa.

    Quando o corte abre a parede de um cômodo de `rooms_local`, os móveis desse cômodo também são
    ocultados: do lado de fora, o jogo nunca mostra camas, armários ou banheiras através da parede.
    """
    from blender_studio import iso_math

    if not actor_path:
        return {k: list(v) for k, v in tiles.items()}
    actor_pts = []
    for ap in actor_path:
        if len(ap) >= 2:
            ax, ay = float(ap[0]), float(ap[1])
            asx, asy = iso_math.cell_floor_center_screen(ax, ay)
            actor_pts.append((ax, ay, asx, asy))
    if not actor_pts:
        return {k: list(v) for k, v in tiles.items()}

    _OCC_PREFIXES = (
        "walls_",
        "fixtures_windows_",
        "fixtures_doors_",
        "curtains_",
        "fencing_",
        "overlay_grime_wall_",
        "walls_decoration_",
        "walls_detailing_",
        "fixtures_awnings_",
        "roofs_",
        "lighting_outdoor_",
        "lighting_indoor_",
    )
    out: Dict[Tuple[int, int], List[str]] = {}
    opened_cells: Set[Tuple[int, int]] = set()
    for (gx, gy), stack in tiles.items():
        if (int(gx), int(gy)) in protected_cells:
            out[(gx, gy)] = list(stack)
            continue
        tsx, tsy = iso_math.cell_floor_center_screen(float(gx), float(gy))
        occludes = any(
            (float(gx) + float(gy)) > (ax + ay)
            and abs(tsx - asx) <= 1.25
            and (asy - 1.35) <= tsy <= (asy + 0.35)
            for (ax, ay, asx, asy) in actor_pts
        )
        if not occludes:
            out[(gx, gy)] = list(stack)
            continue
        kept: List[str] = []
        for sp in stack:
            sp_l = str(sp or "").lower()
            meta = sprites.get(sp) or {}
            sdef = meta.get("def") if isinstance(meta.get("def"), dict) else {}
            if sp_l.startswith(_OCC_PREFIXES) or _is_front_blocking_sprite(sp, sdef):
                # A aresta N/W do tile separa-o dos vizinhos (x, y-1) e (x-1, y)
                opened_cells.update({(int(gx), int(gy)), (int(gx), int(gy) - 1), (int(gx) - 1, int(gy))})
                continue
            kept.append(sp)
        out[(gx, gy)] = kept

    structure = tuple(p for p in _OCC_PREFIXES if not p.startswith("lighting_")) + (
        "floors_", "blends_", "overlay_", "fixtures_stairs_",
    )
    for room in rooms_local or ():
        cells = _room_cells_set(room)
        if not (cells & opened_cells):
            continue
        # Células protegidas preservam a janela de fuga (estrutura), mas não a mobília
        for cell in cells & set(out):
            out[cell] = [sp for sp in out[cell] if str(sp or "").lower().startswith(structure)]
    return out


def _pick_locomotion_start(
    nav: Any,
    start: Tuple[int, int],
    pool: Set[Tuple[int, int]],
    target: Optional[Tuple[int, int]],
    max_tiles: int,
) -> Tuple[Tuple[int, int], Optional[Tuple[int, int]]]:
    """Escolhe partida e chegada andáveis dentro do cômodo quando o ponto original não permite caminhar.

    A chegada é a célula livre mais próxima de `target` (janela/porta costumam ficar sobre bancadas).
    """
    areas: List[Set[Tuple[int, int]]] = []
    seen: Set[Tuple[int, int]] = set()
    for c in sorted(pool):
        if c in seen or not nav.is_walkable(c):
            continue
        area = nav.component_from(c) & pool
        seen |= area
        if len(area) >= 2:
            areas.append(area)
    if not areas:
        return start, target

    def _d(a: Tuple[int, int], b: Tuple[int, int]) -> int:
        return abs(a[0] - b[0]) + abs(a[1] - b[1])

    ref = target or start
    area = min(areas, key=lambda ar: (min(_d(c, ref) for c in ar) > 2, -min(len(ar), 4), min(_d(c, ref) for c in ar), min(ar)))
    goal = min(area, key=lambda c: (_d(c, ref), c)) if target is not None else None
    if start in area and start != goal:
        return start, goal
    origin = goal or min(area, key=lambda c: (_d(c, start), c))
    reach = {c: len(nav.find_path(c, origin)) - 1 for c in area if c != origin}
    reach = {c: n for c, n in reach.items() if n >= 1}
    if not reach:
        return start, target
    best = max(reach, key=lambda c: (min(reach[c], max_tiles), -_d(c, start), c))
    return best, origin


def _is_chair_sprite(sprite: str, meta: Optional[Dict[str, Any]]) -> bool:
    sp = str(sprite or "").lower()
    sdef = (meta or {}).get("def") if isinstance((meta or {}).get("def"), dict) else {}
    cname = str(sdef.get("custom_name") or "").lower()
    if any(ex in cname for ex in ("couch", "sofa", "loveseat", "armchair", "bench", "ottoman")):
        return False
    if "chair" in cname or "stool" in cname:
        return True
    if sp.startswith("furniture_seating_indoor_") and cname and not any(ex in cname for ex in ("couch", "sofa", "bench")):
        return True
    return False


def _is_table_sprite(sprite: str, meta: Optional[Dict[str, Any]]) -> bool:
    sp = str(sprite or "").lower()
    sdef = (meta or {}).get("def") if isinstance((meta or {}).get("def"), dict) else {}
    cname = str(sdef.get("custom_name") or "").lower()
    if "table" in cname or "desk" in cname:
        return True
    if sp.startswith("furniture_tables_"):
        return True
    return False


def enforce_furniture_sets(
    placements_in_window: Sequence[Dict[str, Any]],
    all_region_tiles: Dict[Tuple[int, int], Sequence[str]],
    window: Dict[str, Any],
    sprites: Dict[str, Dict[str, Any]],
    region_w: int,
    region_h: int,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any], List[Dict[str, Any]]]:
    """Garante integridade cadeira↔mesa: expande janela se mesa existir fora, remove cadeira se órfã."""
    table_cells: Set[Tuple[int, int]] = set()
    for (gx, gy), stack in all_region_tiles.items():
        if any(_is_table_sprite(sp, sprites.get(sp)) for sp in (stack or ())):
            table_cells.add((int(gx), int(gy)))

    upd_win = dict(window)
    kept: List[Dict[str, Any]] = []
    removed: List[Dict[str, Any]] = []

    for pl in placements_in_window:
        sp = str(pl.get("sprite") or "")
        meta = sprites.get(sp)
        if not _is_chair_sprite(sp, meta):
            kept.append(dict(pl))
            continue

        cx, cy = int(pl.get("gx", 0)), int(pl.get("gy", 0))
        sdef = (meta or {}).get("def") if isinstance((meta or {}).get("def"), dict) else {}
        facing = str(sdef.get("facing") or "").strip().upper()
        matched_table: Optional[Tuple[int, int]] = None

        if facing in _FACING_DELTA:
            dx, dy = _FACING_DELTA[facing]
            cand = (cx + dx, cy + dy)
            if cand in table_cells:
                matched_table = cand
        if matched_table is None:
            for tx in range(cx - 1, cx + 2):
                for ty in range(cy - 1, cy + 2):
                    if (tx, ty) in table_cells:
                        matched_table = (tx, ty)
                        break
                if matched_table is not None:
                    break

        if matched_table is None:
            removed.append({"sprite": sp, "gx": cx, "gy": cy, "reason": "no_table_nearby"})
            continue

        tx, ty = matched_table
        if tx < int(upd_win["x0"]):
            upd_win["x0"] = max(0, tx)
        if ty < int(upd_win["y0"]):
            upd_win["y0"] = max(0, ty)
        if tx > int(upd_win["x1"]):
            upd_win["x1"] = min(int(region_w) - 1, tx)
        if ty > int(upd_win["y1"]):
            upd_win["y1"] = min(int(region_h) - 1, ty)
        kept.append(dict(pl))

    return kept, upd_win, removed


def _door_metrics_for_region(
    tiles: Dict[Tuple[int, int], Sequence[str]],
    sprites: Dict[str, Dict[str, Any]],
) -> Tuple[float, float]:
    iso_math = _load_iso_math()
    max_h = 0.0
    for stack in tiles.values():
        for sp in stack or ():
            spl = str(sp or "").lower()
            if spl.startswith("fixtures_doors_frames_") or spl.startswith("fixtures_doors_"):
                meta = sprites.get(sp) or {}
                h_px = float(meta.get("h") or 0.0)
                if h_px >= 150.0 and h_px > max_h:
                    max_h = h_px
    if max_h < 150.0:
        default_px = float(getattr(iso_math, "DEFAULT_DOOR_HEIGHT_PX", 199.0))
        return float(iso_math.DEFAULT_CHARACTER_TARGET_HEIGHT), default_px
    door_screen_h = iso_math.door_screen_height_from_meta(max_h)
    return float(iso_math.character_world_height_for_door(door_screen_h)), float(max_h)


def _door_height_for_region(
    tiles: Dict[Tuple[int, int], Sequence[str]],
    sprites: Dict[str, Dict[str, Any]],
) -> float:
    ch, _px = _door_metrics_for_region(tiles, sprites)
    return ch


def _build_light_zone_map(
    tiles: Dict[Tuple[int, int], Sequence[str]],
    nav: Any,
    focus_room: Optional[Dict[str, Any]],
    is_interior_scene: bool,
    chosen_esc: Optional[Dict[str, Any]] = None,
    has_interior_hazard: bool = False,
) -> Tuple[Set[Tuple[int, int]], Set[Tuple[int, int]]]:
    """Retorna `(interior_active_cells, interior_other_cells)` para iluminação unlit estilo PZ."""
    active: Set[Tuple[int, int]] = set()
    other: Set[Tuple[int, int]] = set()
    if is_interior_scene and focus_room is not None:
        r_cells = _room_cells_set(focus_room)
        active.update(r_cells)
        # Inclui bordas N/W traseiras diretas para a parede traseira receber luz da mesma lâmpada
        for (rx, ry) in list(r_cells):
            active.add((rx, ry - 1))
            active.add((rx - 1, ry))
            active.add((rx - 1, ry - 1))
    elif (not is_interior_scene) and chosen_esc is not None and has_interior_hazard:
        # Preserva 2x2 células internas imediatamente atrás da janela de fuga acesas/em chamas
        wx, wy = int(chosen_esc["inside_cell"][0]), int(chosen_esc["inside_cell"][1])
        ox, oy = int(chosen_esc["outside_cell"][0]), int(chosen_esc["outside_cell"][1])
        dx, dy = ox - wx, oy - wy
        # Expande para dentro e lateralmente
        for a in (0, -1):
            for b in (0, 1, -1):
                if abs(dx) >= abs(dy):
                    cand = (wx + a * (1 if dx >= 0 else -1), wy + b)
                else:
                    cand = (wx + b, wy + a * (1 if dy >= 0 else -1))
                if nav.zone_of(cand) == "interior":
                    active.add(cand)
        active.add((wx, wy))

    for cell, info in nav.cells.items():
        if info.get("zone") == "interior" and cell not in active:
            other.add(cell)
    return active, other
def _placements_from_tiles(
    tiles: Dict[Tuple[int, int], Sequence[str]],
    win: Dict[str, Any],
    sprites: Dict[str, Dict[str, Any]],
    base_x: int,
    base_y: int,
    active_light_cells: Optional[Set[Tuple[int, int]]] = None,
    other_light_cells: Optional[Set[Tuple[int, int]]] = None,
    nav: Any = None,
) -> List[Dict[str, Any]]:
    x0, y0, x1, y1 = int(win["x0"]), int(win["y0"]), int(win["x1"]), int(win["y1"])
    act_set = active_light_cells or set()
    oth_set = other_light_cells or set()
    placements: List[Dict[str, Any]] = []
    for gx in range(x0, x1 + 1):
        for gy in range(y0, y1 + 1):
            stack = tiles.get((gx, gy)) or ()
            if not stack:
                continue
            if (gx, gy) in act_set:
                l_zone = "interior_active"
            elif (gx, gy) in oth_set:
                l_zone = "interior_other"
            elif nav is not None and nav.zone_of((gx, gy)) == "street":
                l_zone = "street"
            else:
                l_zone = "exterior"
            has_counter_below = any(
                "counter" in str(((sprites.get(s) or {}).get("def") or {}).get("custom_name") or "").lower()
                or str(s).lower().startswith("fixtures_counters_")
                for s in stack
                if s in sprites
            )
            for s_idx, sp in enumerate(stack):
                if not sp or str(sp).lower().startswith(_ROOF_PREFIXES):
                    continue
                meta = sprites.get(sp)
                if not meta:
                    continue
                sdef = meta.get("def") if isinstance(meta.get("def"), dict) else {}
                layer, sub_order, depth_bias, kind, _is_blk = _classify_sprite_layer(
                    sp, sdef, s_idx, is_surround=False, has_counter_below=has_counter_below
                )
                if kind == "roof":
                    continue
                placements.append(
                    {
                        "name": f"RG_{gx}_{gy}_{s_idx}",
                        "sprite": sp,
                        "gx": gx - base_x,
                        "gy": gy - base_y,
                        "_reg_gx": gx,
                        "_reg_gy": gy,
                        "layer": round(layer, 3),
                        "sub_order": round(sub_order, 3),
                        "depth_bias": round(depth_bias, 3),
                        "kind": kind,
                        "light_zone": l_zone,
                    }
                )
    return placements


def _pick_room_for_theme(
    theme: str,
    region: Dict[str, Any],
    preferred_escape_win: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    rooms_local = region.get("rooms") or []
    feats = region.get("features") or {}
    rooms_info = feats.get("rooms_info") or []
    target_names = _THEME_ROOM_NAMES.get(theme, ())
    if not target_names:
        return None
    if preferred_escape_win is not None and theme == "safehouse_kitchen":
        r_idx = int(preferred_escape_win.get("room_idx", -1))
        if 0 <= r_idx < len(rooms_local):
            return rooms_local[r_idx]
    for target in target_names:
        for i, rm in enumerate(rooms_local):
            if str(rm.get("name") or "").lower() == target:
                return rm
    for i, ri in enumerate(rooms_info):
        if ROOM_NAME_TO_ENV.get(str(ri.get("name") or "")) == theme and i < len(rooms_local):
            return rooms_local[i]
    return None


def _room_center(rm: Dict[str, Any]) -> Tuple[int, int]:
    rects = rm.get("rects") or ()
    if not rects:
        return (12, 12)
    r = rects[0]
    return (int(r[0]) + int(r[2]) // 2, int(r[1]) + int(r[3]) // 2)


def _room_cells_set(rm: Dict[str, Any]) -> Set[Tuple[int, int]]:
    out: Set[Tuple[int, int]] = set()
    for r in rm.get("rects") or ():
        rx, ry, rw, rh = int(r[0]), int(r[1]), int(r[2]), int(r[3])
        for gx in range(rx, rx + rw):
            for gy in range(ry, ry + rh):
                out.add((gx, gy))
    return out


def _pick_horde_slots(
    nav: Any,
    path: Sequence[Tuple[int, int]],
    candidates: Sequence[Tuple[int, int]],
    count: int,
) -> List[Tuple[int, int]]:
    """Distribui a horda em torno da corrida: atrás (fica para trás), flancos e frente (interceptam)."""
    n = len(path) - 1
    # (posição relativa no trajeto, tipo, distância ideal até a âncora em tiles)
    slots = [
        (0.0, "behind", 2.2),
        (0.35, "flank", 2.0),
        (0.6, "flank", 2.4),
        (0.0, "behind", 3.2),
        (0.85, "flank", 2.8),
        (1.0, "front", 3.2),
    ]
    picked: List[Tuple[int, int]] = []
    last_side = 0
    for frac, kind, ideal in slots[: max(0, int(count))]:
        k = int(round(frac * n))
        ax, ay = path[k]
        bx, by = path[max(0, k - 1)], path[min(n, k + 1)]
        dx, dy = by[0] - bx[0], by[1] - bx[1]
        best: Optional[Tuple[float, Tuple[int, int], int]] = None
        for c in candidates:
            if any(abs(c[0] - z[0]) + abs(c[1] - z[1]) < 2 for z in picked):
                continue
            rx, ry = c[0] - ax, c[1] - ay
            dist = math.hypot(rx, ry)
            if dist > 5.5:
                continue
            along = (rx * dx + ry * dy) / max(1e-6, math.hypot(dx, dy))
            side = 1 if (dx * ry - dy * rx) > 0 else -1
            if (kind == "behind" and along > -0.8) or (kind == "front" and along < 0.8):
                continue
            # Preferência por quem aparece no quadro vertical estreito quando o protagonista passa pela âncora
            off_screen = max(0.0, abs(rx - ry) * 0.5 - 1.7)
            score = abs(dist - ideal) + 2.0 * off_screen
            if kind == "flank":
                score += abs(along) * 0.5 + (0.9 if side == last_side else 0.0)
            if best is None or (score, c) < (best[0], best[1]):
                best = (score, c, side)
        if best is not None:
            picked.append(best[1])
            if kind == "flank":
                last_side = best[2]
    return picked


def build_plan_from_world_region(
    scene: Dict[str, Any],
    director: Optional[Dict[str, Any]],
    theme: str,
    region: Dict[str, Any],
    sprites: Dict[str, Dict[str, Any]],
    width: int = 1080,
    height: int = 1920,
    cutscene: bool = True,
    world_state: Optional[Dict[str, Any]] = None,
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
    index: Optional[Dict[str, Any]] = None,
    room_key: str = "",
    visit_num: int = 1,
    elements: Optional[Dict[str, Any]] = None,
    lighting: str = "warm_indoor",
    time_of_day: str = "night",
    camera_framing: str = "medium_action",
    hand_item: str = "none",
    hazard_state: str = "none",
    has_fire: bool = False,
    has_smoke: bool = False,
    has_rain: bool = False,
    fire_intensity: float = 1.0,
    zombie_count: int = 0,
    is_interior_scene: bool = True,
    family: str = "residential",
    char_facing_deg: float = -125.0,
) -> Dict[str, Any]:
    """Gera plano completo de cena recortado de uma região real de chunks com NavGrid BFS e escala pela porta."""
    region_id = str(region.get("id") or "region")
    size = int(region.get("size") or 32)
    tiles_full = _parse_region_tiles(region)
    rooms_local = list(region.get("rooms") or ())
    buildings = list(region.get("buildings") or ())
    feats = region.get("features") or {}
    rooms_info = list(feats.get("rooms_info") or ())

    nav = build_navgrid(tiles_full, rooms_local, sprites, width=size, height=size)

    # Determina célula foco no espaço da região (evita quinas da região ao escolher a escape window)
    d_focal = str((director or {}).get("focal_object") or "").strip().lower()
    if d_focal == "wall_wood":
        d_focal = "wall"

    # Trava a mesma janela de fuga entre cozinha e house_exterior no `world_state`
    esc_list = list(feats.get("escape_windows") or region.get("escape_windows") or ())
    esc_cache = world_state.setdefault("escape_windows_by_region", {}) if isinstance(world_state, dict) else {}
    chosen_esc: Optional[Dict[str, Any]] = esc_cache.get(region_id)
    if chosen_esc is None and esc_list:
        mid_r = size * 0.5
        margin_esc = max(4, min(6, size // 6))
        k_by_bld = _kitchens_by_building(region)
        r2b = _room_to_building_idx(region)
        single_blds = {bi for bi, kc in k_by_bld.items() if kc == 1}

        def _esc_rank(w: Dict[str, Any]) -> Tuple[int, int, int, int, int, int, int, float, int]:
            ri_idx = int(w.get("room_idx", -1))
            r_anc = (rooms_info[ri_idx].get("anchors") or {}) if 0 <= ri_idx < len(rooms_info) else {}
            wi_c = (int(w["inside_cell"][0]), int(w["inside_cell"][1]))
            wo_c = (int(w["outside_cell"][0]), int(w["outside_cell"][1]))
            ox, oy = wo_c
            has_use = find_object_use_cell(nav, wi_c, actor_start_cell=None, prefer_same_zone=True) is not None
            has_open = any(
                _open_window_sprite(sp_c, sprites) is not None
                for c_chk in (wi_c, wo_c)
                for sp_c in (tiles_full.get(c_chk) or ())
            )
            is_usable = 0 if (has_use and nav.is_walkable(wo_c) and has_open) else 1
            is_centered = 0 if (margin_esc <= ox <= size - 1 - margin_esc and margin_esc <= oy <= size - 1 - margin_esc) else 1
            is_single = 0 if (r2b.get(ri_idx, -1) in single_blds) else 1
            is_ext = 0 if w.get("outside_zone") == "exterior" else 1
            has_mw = 0 if ("microwave" in r_anc) else 1
            has_req = 0 if (d_focal and d_focal in r_anc) else 1
            is_front = 0 if w.get("side") == "front" else 1
            dist_mid = (ox - mid_r) ** 2 + (oy - mid_r) ** 2
            return (is_usable, is_centered, is_front, is_ext, is_single, has_req, has_mw, dist_mid, ri_idx)

        chosen_esc = sorted(esc_list, key=_esc_rank)[0]
        if isinstance(world_state, dict):
            esc_cache[region_id] = chosen_esc

    focus_room = _pick_room_for_theme(theme, region, preferred_escape_win=chosen_esc) if is_interior_scene else None
    focus_room_idx = -1
    focus_anchors: Dict[str, List[int]] = {}
    if focus_room is not None:
        for i, rm in enumerate(rooms_local):
            if rm is focus_room:
                focus_room_idx = i
                break
        if 0 <= focus_room_idx < len(rooms_info):
            focus_anchors = dict(rooms_info[focus_room_idx].get("anchors") or {})

    # Garante acessibilidade e orientação correta de `focal_object` (mesmo se já existir no `.lotpack`)
    if d_focal:
        _ensure_focal_object_in_room(
            focal_key=d_focal,
            focus_room=focus_room,
            focus_room_idx=focus_room_idx,
            region_id=region_id,
            tiles_full=tiles_full,
            focus_anchors=focus_anchors,
            sprites=sprites,
            nav=nav,
            world_state=world_state,
            is_interior=is_interior_scene,
        )
    # Propaga micro-ondas já realocado/orientado/injetado em cenas seguintes do mesmo cômodo
    if d_focal != "microwave" and is_interior_scene and focus_room is not None and (
        "microwave" in focus_anchors
        or (isinstance(world_state, dict) and f"{region_id}:{focus_room_idx}:microwave" in (world_state.get("injected_focal_objects") or {}))
    ):
        _ensure_focal_object_in_room(
            focal_key="microwave",
            focus_room=focus_room,
            focus_room_idx=focus_room_idx,
            region_id=region_id,
            tiles_full=tiles_full,
            focus_anchors=focus_anchors,
            sprites=sprites,
            nav=nav,
            world_state=world_state,
            is_interior=is_interior_scene,
        )

    # Persistência absoluta do foco de perigo (fogo/fumaça) dentro da mesma região/prédio
    hazard_origin_cache = world_state.setdefault("hazard_origin_by_region", {}) if isinstance(world_state, dict) else {}
    saved_hazard_origin = hazard_origin_cache.get(region_id) if is_interior_scene else None

    focus_cell_reg: Tuple[int, int]
    if theme == "house_exterior" and chosen_esc is not None:
        oc = chosen_esc["outside_cell"]
        focus_cell_reg = (int(oc[0]), int(oc[1]))
    elif theme in ("city_street", "alley_urban"):
        if chosen_esc is not None:
            bld_ref = (int(chosen_esc["outside_cell"][0]), int(chosen_esc["outside_cell"][1]))
        else:
            bld_ref = (size // 2, size // 2)
        street_cands = [
            c for c, info in nav.cells.items()
            if info.get("zone") == "street" and info.get("walkable") and not nav.is_front_occluded(c)
        ]
        # Prefere célula de rua aberta (alta densidade de asfalto/calçada ao redor) próxima do prédio e longe da borda
        margin_st = max(4, size // 6)
        inner_street = [
            c for c in street_cands
            if margin_st <= c[0] <= size - 1 - margin_st and margin_st <= c[1] <= size - 1 - margin_st
        ]
        pool_st = inner_street or street_cands
        if pool_st:
            def _street_open_score(c: Tuple[int, int]) -> Tuple[int, int, int]:
                cx_s, cy_s = c
                open_cnt = sum(
                    1
                    for dx_s in range(-3, 4)
                    for dy_s in range(-3, 4)
                    if nav.zone_of((cx_s + dx_s, cy_s + dy_s)) == "street" and nav.is_walkable((cx_s + dx_s, cy_s + dy_s))
                )
                fence_pen = sum(
                    1
                    for dx_f in range(-2, 3)
                    for dy_f in range(-2, 3)
                    if any(str(sp).lower().startswith("fencing_") for sp in (tiles_full.get((cx_s + dx_f, cy_s + dy_f)) or ()))
                )
                dist_bld = (cx_s - bld_ref[0]) ** 2 + (cy_s - bld_ref[1]) ** 2
                return (fence_pen * 3, -open_cnt, dist_bld)

            focus_cell_reg = min(pool_st, key=_street_open_score)
        else:
            focus_cell_reg = (size // 2, size // 2)
    elif focus_room is not None:
        if (
            (has_fire or has_smoke or str(hazard_state) in ("sparks", "fire_small", "fire_spreading"))
            and isinstance(saved_hazard_origin, dict)
            and saved_hazard_origin.get("room_idx") == focus_room_idx
            and isinstance(saved_hazard_origin.get("cell"), (list, tuple))
            and len(saved_hazard_origin["cell"]) == 2
        ):
            focus_cell_reg = (int(saved_hazard_origin["cell"][0]), int(saved_hazard_origin["cell"][1]))
        elif d_focal and d_focal in focus_anchors:
            fc = focus_anchors[d_focal]
            focus_cell_reg = (int(fc[0]), int(fc[1]))
        elif theme == "safehouse_kitchen" and "microwave" in focus_anchors:
            fc = focus_anchors["microwave"]
            focus_cell_reg = (int(fc[0]), int(fc[1]))
        elif theme == "safehouse_kitchen" and "stove" in focus_anchors:
            fc = focus_anchors["stove"]
            focus_cell_reg = (int(fc[0]), int(fc[1]))
        elif theme == "safehouse_kitchen" and "counter" in focus_anchors:
            fc = focus_anchors["counter"]
            focus_cell_reg = (int(fc[0]), int(fc[1]))
        else:
            focus_cell_reg = _room_center(focus_room)
    else:
        focus_cell_reg = (size // 2, size // 2)

    # Fixa a coordenada absoluta do fogo/perigo na primeira cena de interior com perigo nesta região
    hazard_world_cell_reg: Optional[List[int]] = None
    if has_fire or has_smoke or str(hazard_state) in ("sparks", "fire_small", "fire_spreading"):
        if is_interior_scene:
            if (
                isinstance(saved_hazard_origin, dict)
                and isinstance(saved_hazard_origin.get("cell"), (list, tuple))
                and len(saved_hazard_origin["cell"]) == 2
                and (saved_hazard_origin.get("room_idx") == focus_room_idx or d_focal in ("wall", "none", ""))
            ):
                hazard_world_cell_reg = [int(saved_hazard_origin["cell"][0]), int(saved_hazard_origin["cell"][1])]
            else:
                hazard_world_cell_reg = [int(focus_cell_reg[0]), int(focus_cell_reg[1])]
                if isinstance(world_state, dict):
                    hazard_origin_cache[region_id] = {
                        "cell": list(hazard_world_cell_reg),
                        "room_idx": focus_room_idx,
                        "theme": theme,
                    }
        elif chosen_esc is not None and theme == "house_exterior":
            # Fogo interno atrás da janela aberta -> coordenada absoluta é `inside_cell`!
            hazard_world_cell_reg = [int(chosen_esc["inside_cell"][0]), int(chosen_esc["inside_cell"][1])]
        else:
            hazard_world_cell_reg = [int(focus_cell_reg[0]), int(focus_cell_reg[1])]

    # Semântica de horda (ambient | converge | surround_attack)
    try:
        from core.video_factory.script_guard import infer_zombie_behavior

        zombie_behavior = infer_zombie_behavior(scene, director)
    except Exception:
        zombie_behavior = "ambient"
    if zombie_behavior in ("converge", "surround_attack"):
        eff_zombie_count = max(int(zombie_count), 5)
        eff_zombie_count = min(6, eff_zombie_count)
    else:
        eff_zombie_count = int(zombie_count)

    # Continuidade pós-fuga: se a cena anterior na mesma região terminou em exterior/quintal,
    # a cena externa seguinte continua dali em vez de teleportar para uma viela aleatória!
    last_pos_cache = world_state.setdefault("last_actor_region_pos", {}) if isinstance(world_state, dict) else {}
    saved_last_pos = last_pos_cache.get(region_id) if (not is_interior_scene and theme in ("city_street", "alley_urban")) else None
    continued_from_last_pos = False

    # Protagonista: célula walkable válida mais próxima do foco no mesmo lado/cômodo
    if isinstance(saved_last_pos, dict) and saved_last_pos.get("zone") in ("exterior", "street") and isinstance(saved_last_pos.get("cell"), (list, tuple)) and len(saved_last_pos["cell"]) == 2:
        lc = (int(saved_last_pos["cell"][0]), int(saved_last_pos["cell"][1]))
        if nav.is_walkable(lc) and not nav.is_front_occluded(lc):
            prot_cell_reg = lc
            focus_cell_reg = lc
            continued_from_last_pos = True
        else:
            near_cands = [
                c for c, info in nav.cells.items()
                if info.get("zone") in ("exterior", "street") and info.get("walkable") and not nav.is_front_occluded(c)
                and max(abs(c[0] - lc[0]), abs(c[1] - lc[1])) <= 2
            ]
            if near_cands:
                prot_cell_reg = min(near_cands, key=lambda c: (c[0] - lc[0]) ** 2 + (c[1] - lc[1]) ** 2)
                focus_cell_reg = prot_cell_reg
                continued_from_last_pos = True

    if not continued_from_last_pos and is_interior_scene and focus_room is not None:
        room_cells = _room_cells_set(focus_room)
        prot_cands = [
            c for c in room_cells
            if nav.is_walkable(c) and max(abs(c[0] - focus_cell_reg[0]), abs(c[1] - focus_cell_reg[1])) >= 1
        ]
        if not prot_cands:
            prot_cands = [c for c in room_cells if nav.is_walkable(c)]
        prot_cell_reg = (
            min(prot_cands, key=lambda c: (c[0] - focus_cell_reg[0]) ** 2 + (c[1] - focus_cell_reg[1]) ** 2)
            if prot_cands
            else focus_cell_reg
        )
    elif not continued_from_last_pos and theme in ("city_street", "alley_urban"):
        st_cands = [c for c, info in nav.cells.items() if info.get("zone") == "street" and info.get("walkable") and not nav.is_front_occluded(c)]
        prot_cell_reg = (
            min(st_cands, key=lambda c: (c[0] - focus_cell_reg[0]) ** 2 + (c[1] - focus_cell_reg[1]) ** 2)
            if st_cands
            else focus_cell_reg
        )
    elif not continued_from_last_pos:
        ext_cands = [c for c, info in nav.cells.items() if info.get("zone") in ("exterior", "street") and info.get("walkable") and not nav.is_front_occluded(c)]
        prot_cell_reg = (
            min(ext_cands, key=lambda c: (c[0] - focus_cell_reg[0]) ** 2 + (c[1] - focus_cell_reg[1]) ** 2)
            if ext_cands
            else focus_cell_reg
        )

    iso_math = _load_iso_math()
    # Default consistente com a câmera isométrica SE (nunca -35°/-20° virado para parede)
    d_fac_init = str((director or {}).get("character_facing") or "camera_3_4").strip().lower()
    char_facing_deg = float(iso_math.CAMERA_3_4_DEG)
    object_dependent_actions = {
        "loot_mid",
        "loot_low",
        "pour_water",
        "extinguish",
        "climb_window",
        "climb_window_out",
        "flee_door",
    }
    locomotion_actions = {"walk", "run", "flee_door"}
    raw_action = str((director or {}).get("character_action") or "idle_alert").strip().lower()
    action_effective = raw_action
    action_downgraded_reason = ""
    focal_obj_cell_reg: Tuple[int, int] = focus_cell_reg
    use_cell_reg: Optional[Tuple[int, int]] = None
    approach_path_reg: List[Tuple[int, int]] = []
    locomotion_path_reg: List[Tuple[int, int]] = []
    escape_traversal_reg: Optional[Dict[str, Any]] = None
    landing_cells_reg: List[Tuple[int, int]] = []
    window_state_swap_reg: Optional[Dict[str, Any]] = None

    if action_effective in ("climb_window", "climb_window_out") and chosen_esc is not None:
        win_in = (int(chosen_esc["inside_cell"][0]), int(chosen_esc["inside_cell"][1]))
        win_out = (int(chosen_esc["outside_cell"][0]), int(chosen_esc["outside_cell"][1]))
        focal_obj_cell_reg = win_out if not is_interior_scene else win_in
        use_cell_reg = find_object_use_cell(nav, win_in, actor_start_cell=prot_cell_reg, prefer_same_zone=True)
        if use_cell_reg is None:
            use_cell_reg = find_object_use_cell(nav, win_in, actor_start_cell=None, prefer_same_zone=True)
        out_dx = win_out[0] - win_in[0]
        out_dy = win_out[1] - win_in[1]
        # Passos estritamente PARA FORA (inside -> outside) — nunca girar de volta encarando o fogo!
        landing_cells_reg = [win_out] if nav.is_walkable(win_out) else []
        for step_k in range(1, 4):
            nxt_l = (win_out[0] + out_dx * step_k, win_out[1] + out_dy * step_k)
            if nav.in_bounds(nxt_l) and nav.is_walkable(nxt_l) and nav.zone_of(nxt_l) in ("exterior", "street"):
                if not landing_cells_reg or nav.passable(landing_cells_reg[-1], nxt_l, allow_window=False):
                    landing_cells_reg.append(nxt_l)
            else:
                break
        if len(landing_cells_reg) < 2:
            fb_land = find_locomotion_path(
                nav,
                win_out,
                min_tiles=2,
                max_tiles=3,
                zone_whitelist=("exterior", "street"),
                rng_seed=f"{region_id}:land:{scene.get('id') or theme}",
                cell_filter=lambda c: ((c[0] - win_in[0]) * out_dx + (c[1] - win_in[1]) * out_dy) > 0,
            )
            if len(fb_land) >= 2:
                landing_cells_reg = fb_land
        if use_cell_reg is not None:
            prot_cell_reg = use_cell_reg
            focus_cell_reg = (
                ((win_in[0] + win_out[0]) // 2, (win_in[1] + win_out[1]) // 2)
                if not is_interior_scene
                else win_in
            )
            char_facing_deg = iso_math.facing_deg_between(win_in, win_out, default=char_facing_deg)
            escape_traversal_reg = {
                "inside_cell": list(win_in),
                "outside_cell": list(win_out),
                "landing_cells": [list(c) for c in landing_cells_reg],
                "window_edge": str(chosen_esc.get("edge") or "N"),
                "outside_zone": str(chosen_esc.get("outside_zone") or nav.zone_of(win_out)),
                "facing_deg": char_facing_deg,
            }
            # Detecta o sprite fechado real da janela alvo para abrir antes/durante a travessia
            for wc in (win_out, win_in):
                for sp_w in (tiles_full.get(wc) or ()):
                    open_sp = _open_window_sprite(sp_w, sprites)
                    if open_sp and open_sp != sp_w:
                        window_state_swap_reg = {
                            "gx": int(wc[0]),
                            "gy": int(wc[1]),
                            "closed_sprite": str(sp_w),
                            "open_sprite": str(open_sp),
                            "open_frame": 10,
                        }
                        break
                if window_state_swap_reg is not None:
                    break
        else:
            action_effective = "look_around"
            action_downgraded_reason = f"Sem ponto de uso acessível na janela de fuga ({win_in})."
    elif action_effective == "flee_door" and "door" in focus_anchors:
        door_c = (int(focus_anchors["door"][0]), int(focus_anchors["door"][1]))
        focal_obj_cell_reg = door_c
        use_cell_reg = find_object_use_cell(nav, door_c, actor_start_cell=prot_cell_reg, prefer_same_zone=True)
        if use_cell_reg is None:
            use_cell_reg = find_object_use_cell(nav, door_c, actor_start_cell=None, prefer_same_zone=True)
        if use_cell_reg is not None:
            char_facing_deg = iso_math.facing_deg_between(use_cell_reg, door_c, default=char_facing_deg)
        else:
            action_effective = "look_around"
            action_downgraded_reason = f"Sem ponto de uso acessível para a porta ({door_c})."
    elif action_effective in object_dependent_actions or (
        is_interior_scene
        and str((director or {}).get("character_facing") or "").strip().lower() == "focal_object"
        and action_effective not in locomotion_actions
        and d_focal in focus_anchors
    ):
        use_cell_reg = None
        if action_effective in _SURFACE_INTERACT_ACTIONS or (
            str((director or {}).get("character_facing") or "").strip().lower() == "focal_object"
        ):
            _f_stack = tiles_full.get(focus_cell_reg) or ()
            _f_sp = next(
                (s for s in _f_stack if _matches_focal_prop_sprite(s, d_focal, sprites)),
                "",
            )
            _f_fac = _counter_sprite_facing(_f_sp, sprites) if _f_sp else ""
            _f_dv = {"N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0)}.get(_f_fac)
            if _f_dv is not None:
                _front_c = (focus_cell_reg[0] + _f_dv[0], focus_cell_reg[1] + _f_dv[1])
                if nav.in_bounds(_front_c) and nav.is_walkable(_front_c):
                    _c_edges = (nav.get(_front_c) or {}).get("edges") or {}
                    _opp_ek = {"N": "wall_s", "S": "wall_n", "E": "wall_w", "W": "wall_e"}[_f_fac]
                    if str(_c_edges.get(_opp_ek) or "none") != "wall":
                        use_cell_reg = _front_c
        if use_cell_reg is None:
            use_cell_reg = find_object_use_cell(nav, focus_cell_reg, actor_start_cell=prot_cell_reg, prefer_same_zone=True)
        if use_cell_reg is None:
            use_cell_reg = find_object_use_cell(nav, focus_cell_reg, actor_start_cell=None, prefer_same_zone=True)
        if use_cell_reg is not None:
            # Se houver caminho de 1–2 tiles até o use_cell, guarda approach_path para o beat "aproximar -> agir"
            if prot_cell_reg != use_cell_reg:
                ap = nav.find_path(prot_cell_reg, use_cell_reg, allow_window=False, max_steps=8)
                if len(ap) >= 2:
                    approach_path_reg = ap[-4:] if len(ap) > 4 else ap
            prot_cell_reg = use_cell_reg
            char_facing_deg = iso_math.facing_deg_between(use_cell_reg, focus_cell_reg, default=char_facing_deg)
        else:
            action_effective = "look_around"
            action_downgraded_reason = f"Sem ponto de uso acessível para '{d_focal or raw_action}' em {focus_cell_reg}."

    zoom_base = zoom_for_framing(camera_framing, theme=theme)
    action_cells: List[Tuple[float, float]] = [focus_cell_reg, prot_cell_reg, focal_obj_cell_reg]
    if escape_traversal_reg is not None:
        action_cells.append(tuple(escape_traversal_reg["inside_cell"]))
        action_cells.append(tuple(escape_traversal_reg["outside_cell"]))
        action_cells.extend(landing_cells_reg)
    elif chosen_esc is not None and (theme == "house_exterior" or d_focal == "window"):
        action_cells.append(tuple(chosen_esc["inside_cell"]))
        action_cells.append(tuple(chosen_esc["outside_cell"]))

    render_window = compute_scene_render_window(
        region_w=size,
        region_h=size,
        focus_cell=focus_cell_reg,
        action_cells=action_cells,
        width=width,
        height=height,
        zoom_mult=zoom_base,
        cutscene=cutscene,
        margin=3,
    )

    # Garante que o protagonista permaneça VISÍVEL no quadro após qualquer shift anti-vazio da câmera
    eff_ortho = iso_math.ortho_scale_for(width, height, zoom_mult=render_window["zoom_mult"], cutscene=cutscene)
    vu0, vu1, vv0, vv1 = iso_math.visible_screen_rect(
        (render_window["focus_cell"][0], render_window["focus_cell"][1]),
        eff_ortho,
        width,
        height,
    )
    pad_u = 0.45
    pad_v = 0.55

    def _in_visible_frame(cell_xy: Tuple[int, int]) -> bool:
        cu, cv = iso_math.cell_floor_center_screen(cell_xy[0], cell_xy[1])
        return (vu0 + pad_u) <= cu <= (vu1 - pad_u) and (vv0 + pad_v) <= cv <= (vv1 - pad_v)

    def _clear_of_front_building(cell_xy: Tuple[int, int]) -> bool:
        if is_interior_scene:
            return True
        cx_b, cy_b = int(cell_xy[0]), int(cell_xy[1])
        # Evita esconder atores atrás da parede N/W alta de prédio ou cerca imediatamente a S/E
        for dx_b, dy_b in ((0, 1), (1, 0), (1, 1)):
            nb = (cx_b + dx_b, cy_b + dy_b)
            if nav.zone_of(nb) == "interior" or nav.is_front_occluded(nb):
                return False
        return True

    if escape_traversal_reg is None and (not _in_visible_frame(prot_cell_reg) or not _clear_of_front_building(prot_cell_reg)):
        target_zones = ("interior",) if is_interior_scene else (("street",) if theme in ("city_street", "alley_urban") else ("exterior", "street"))
        focus_room_pool = _room_cells_set(focus_room) if (is_interior_scene and focus_room is not None) else None
        vis_cands = [
            c for c, info in nav.cells.items()
            if info.get("walkable")
            and info.get("zone") in target_zones
            and (focus_room_pool is None or c in focus_room_pool)
            and (is_interior_scene or not nav.is_front_occluded(c))
            and _in_visible_frame(c)
            and _clear_of_front_building(c)
        ]
        if not vis_cands and focus_room_pool is None:
            vis_cands = [
                c for c, info in nav.cells.items()
                if info.get("walkable") and info.get("zone") in target_zones and (is_interior_scene or not nav.is_front_occluded(c)) and _in_visible_frame(c)
            ]
        if vis_cands:
            fc_x, fc_y = render_window["focus_cell"]
            prot_cell_reg = min(vis_cands, key=lambda c: (c[0] - fc_x) ** 2 + (c[1] - fc_y) ** 2)
            if use_cell_reg is not None and action_effective in object_dependent_actions:
                use_cell_reg = prot_cell_reg

    # Alinhamento vetorial garantido para ações que olham o objeto focal ou janela (inclusive idle_alert/look_around!)
    if d_fac_init == "window" and chosen_esc is not None:
        win_tgt = (int(chosen_esc["outside_cell"][0]), int(chosen_esc["outside_cell"][1]))
        char_facing_deg = iso_math.facing_deg_between(prot_cell_reg, win_tgt, default=char_facing_deg)
    elif d_fac_init == "focal_object" or action_effective in object_dependent_actions:
        if focal_obj_cell_reg != prot_cell_reg:
            char_facing_deg = iso_math.facing_deg_between(prot_cell_reg, focal_obj_cell_reg, default=char_facing_deg)
    elif d_fac_init == "camera_3_4":
        char_facing_deg = float(iso_math.CAMERA_3_4_DEG)

    # Margem interna mais rígida para evitar que caminhos encostem na borda da tela
    loco_pad_u = 0.72
    loco_pad_v = 0.78

    def _in_inner_frame(cell_xy: Tuple[int, int]) -> bool:
        cu, cv = iso_math.cell_floor_center_screen(cell_xy[0], cell_xy[1])
        return (vu0 + loco_pad_u) <= cu <= (vu1 - loco_pad_u) and (vv0 + loco_pad_v) <= cv <= (vv1 - loco_pad_v)

    # Dimensiona o trajeto pela duração da cena para manter a velocidade real do início ao fim
    est_audio_sec = float(scene.get("duration_sec") or (float(scene.get("duration_frames") or 120) / 30.0) or 5.0)
    est_dur_frames = process_frames_for_audio(est_audio_sec)
    loco_end_cap = max(60, est_dur_frames - 10)
    loco_speed = survivor_speed_for_action(action_effective)
    # `surround_attack` reserva o final do clipe para o cerco com o protagonista já parado
    loco_frames = loco_end_cap - (52 if zombie_behavior == "surround_attack" else 0)
    loco_max_tiles = max(3, min(6 if is_interior_scene else 18, int(math.ceil(loco_frames / 24.0 * loco_speed))))
    cam_half_u = (vu1 - vu0) * 0.5
    cam_half_v = (vv1 - vv0) * 0.5

    def _camera_corners(cell_xy: Tuple[float, float]) -> List[Tuple[float, float]]:
        cu, cv = iso_math.cell_floor_center_screen(cell_xy[0], cell_xy[1])
        return [
            iso_math.floor_screen_to_grid(cu + su * cam_half_u, cv + sv * cam_half_v)
            for su in (-1, 1)
            for sv in (-1, 1)
        ]

    def _camera_inside_region(cell_xy: Tuple[int, int]) -> bool:
        return all(-0.5 <= cx <= size - 0.5 and -0.5 <= cy <= size - 0.5 for cx, cy in _camera_corners(cell_xy))

    if action_effective in locomotion_actions:
        loco_zones = ("interior",) if is_interior_scene else (("street", "exterior") if theme in ("city_street", "alley_urban") else ("exterior", "street"))
        focus_room_loco_pool = _room_cells_set(focus_room) if (is_interior_scene and focus_room is not None) else None
        # Em cena externa contínua (pós-fuga), corre na direção da rua aberta
        target_loco: Optional[Tuple[int, int]] = None
        if action_effective == "flee_door" and use_cell_reg is not None and use_cell_reg != prot_cell_reg:
            target_loco = use_cell_reg
        elif continued_from_last_pos and not is_interior_scene:
            st_targets = [
                c for c, info in nav.cells.items()
                if info.get("zone") == "street" and info.get("walkable") and not nav.is_front_occluded(c)
                and 4 <= abs(c[0] - prot_cell_reg[0]) + abs(c[1] - prot_cell_reg[1]) <= loco_max_tiles + 4
            ]
            if st_targets:
                # Rua aberta à distância que a corrida cobre no clipe, sem a câmera mostrar o vazio da região
                target_loco = min(
                    st_targets,
                    key=lambda c: (
                        not _camera_inside_region(c),
                        abs(abs(c[0] - prot_cell_reg[0]) + abs(c[1] - prot_cell_reg[1]) - loco_max_tiles),
                        c,
                    ),
                )
        elif d_fac_init == "window" and chosen_esc is not None and is_interior_scene:
            target_loco = (int(chosen_esc["inside_cell"][0]), int(chosen_esc["inside_cell"][1]))
        if focus_room_loco_pool is not None:
            prot_cell_reg, target_loco = _pick_locomotion_start(
                nav, prot_cell_reg, focus_room_loco_pool, target_loco, loco_max_tiles
            )
        locomotion_path_reg = find_locomotion_path(
            nav,
            prot_cell_reg,
            target_cell=target_loco,
            min_tiles=2,
            max_tiles=loco_max_tiles,
            zone_whitelist=loco_zones,
            within_rect=None,
            rng_seed=f"{region_id}:loco:{scene.get('id') or theme}",
            cell_filter=(
                (lambda c: c in focus_room_loco_pool) if focus_room_loco_pool is not None else _camera_inside_region
            ),
        )
        if len(locomotion_path_reg) < 3 and focus_room_loco_pool is None:
            locomotion_path_reg = find_locomotion_path(
                nav,
                prot_cell_reg,
                target_cell=target_loco,
                min_tiles=2,
                max_tiles=loco_max_tiles,
                zone_whitelist=loco_zones,
                rng_seed=f"{region_id}:loco_wide:{scene.get('id') or theme}",
            )
        if len(locomotion_path_reg) < 2 and focus_room_loco_pool is not None:
            locomotion_path_reg = find_locomotion_path(
                nav,
                prot_cell_reg,
                target_cell=target_loco,
                min_tiles=2,
                max_tiles=loco_max_tiles,
                zone_whitelist=loco_zones,
                within_rect=None,
                rng_seed=f"{region_id}:loco_fb:{scene.get('id') or theme}",
            )
        if len(locomotion_path_reg) >= 2:
            char_facing_deg = iso_math.facing_deg_between(
                locomotion_path_reg[0],
                locomotion_path_reg[1],
                default=char_facing_deg,
            )
        elif action_effective in ("walk", "run"):
            action_effective = "look_around"
            action_downgraded_reason = "Espaço insuficiente no NavGrid para deslocamento real (rebaixado para look_around)."

    # Corredor exclusivo do protagonista
    prot_active_cells: List[Tuple[int, int]] = [prot_cell_reg]
    if escape_traversal_reg is not None:
        prot_active_cells.append(tuple(escape_traversal_reg["inside_cell"]))
        prot_active_cells.append(tuple(escape_traversal_reg["outside_cell"]))
        prot_active_cells.extend(landing_cells_reg)
    prot_active_cells.extend(approach_path_reg)
    prot_active_cells.extend(locomotion_path_reg)
    protagonist_corridor: Set[Tuple[int, int]] = set()
    for (pcx, pcy) in prot_active_cells:
        protagonist_corridor.add((int(pcx), int(pcy)))
        for dx_c, dy_c in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            protagonist_corridor.add((int(pcx) + dx_c, int(pcy) + dy_c))

    # Spawn de zumbis / horda convergente em direções angulares distintas (zero telhado/parede!)
    z_zones = ("interior",) if is_interior_scene else ("street", "exterior")
    z_seed = f"{region_id}:{scene.get('id') or theme}"
    zombie_cells_reg: List[Tuple[int, int]] = []
    zombie_paths_reg: List[List[Tuple[int, int]]] = []
    if eff_zombie_count > 0:
        import math as _m_h

        target_mid = locomotion_path_reg[len(locomotion_path_reg) // 2] if locomotion_path_reg else prot_cell_reg
        target_end = locomotion_path_reg[-1] if locomotion_path_reg else prot_cell_reg
        prot_comp_z = nav.component_from(prot_cell_reg, allow_window=False)
        strict_prot = {(int(c[0]), int(c[1])) for c in prot_active_cells}
        # Folga mínima até o trajeto: garante que ninguém nasça no caminho do protagonista
        path_clear = 1.0 if zombie_behavior == "surround_attack" else 1.35

        def _clear_of_path(c: Tuple[int, int]) -> bool:
            return all(_m_h.hypot(c[0] - q[0], c[1] - q[1]) >= path_clear for q in strict_prot)

        if zombie_behavior in ("converge", "surround_attack") and len(locomotion_path_reg) >= 5:
            zombie_cells_reg = _pick_horde_slots(
                nav,
                locomotion_path_reg,
                [
                    c for c in sorted(prot_comp_z)
                    if nav.is_walkable(c)
                    and not nav.is_front_occluded(c)
                    and nav.zone_of(c) in z_zones
                    and _clear_of_path(c)
                ],
                eff_zombie_count,
            )
        if zombie_behavior in ("converge", "surround_attack") and len(zombie_cells_reg) < eff_zombie_count:
            # Seleciona zumbis de quadrantes angulares distintos ao redor do trajeto (distância 3..8 tiles)
            quad_buckets: Dict[int, List[Tuple[int, int]]] = {0: [], 1: [], 2: [], 3: []}
            for c in sorted(prot_comp_z):
                if not nav.is_walkable(c) or nav.is_front_occluded(c) or not _clear_of_path(c):
                    continue
                if nav.zone_of(c) not in z_zones:
                    continue
                d_end = _m_h.hypot(c[0] - target_end[0], c[1] - target_end[1])
                d_st = _m_h.hypot(c[0] - prot_cell_reg[0], c[1] - prot_cell_reg[1])
                if d_st < 2.2 or d_end > 9.5 or d_end < 2.0:
                    continue
                ang = _m_h.atan2(c[1] - target_mid[1], c[0] - target_mid[0])
                q_id = int(((ang + _m_h.pi) / (0.5 * _m_h.pi)) % 4)
                quad_buckets[q_id].append(c)
            for q_id in range(4):
                quad_buckets[q_id].sort(key=lambda c: (_m_h.hypot(c[0] - target_mid[0], c[1] - target_mid[1]), c[0], c[1]))
            round_i = 0
            while len(zombie_cells_reg) < eff_zombie_count and round_i < 6:
                added_any = False
                for q_id in range(4):
                    if len(zombie_cells_reg) >= eff_zombie_count:
                        break
                    pool_q = [
                        c for c in quad_buckets[q_id]
                        if c not in zombie_cells_reg
                        and all(abs(c[0] - z[0]) + abs(c[1] - z[1]) >= 2 for z in zombie_cells_reg)
                    ]
                    if pool_q:
                        zombie_cells_reg.append(pool_q[0])
                        added_any = True
                if not added_any:
                    break
                round_i += 1
        if len(zombie_cells_reg) < eff_zombie_count:
            extra_z = nav.pick_spawn_cells(
                protagonist_cell=prot_cell_reg,
                count=eff_zombie_count,
                zone_whitelist=z_zones,
                min_dist=2,
                rng_seed=z_seed,
                blocked_cells=protagonist_corridor | set(zombie_cells_reg),
            )
            for ez in extra_z:
                if ez not in zombie_cells_reg and len(zombie_cells_reg) < eff_zombie_count:
                    zombie_cells_reg.append(ez)

        # Caminhos convergentes reais (nunca sobrepor protagonista em `converge`; cerco em `surround_attack`)
        reserved_z: Set[Tuple[int, int]] = set(strict_prot) if zombie_behavior != "surround_attack" else set()
        used_goals: Set[Tuple[int, int]] = set()
        for zi, zc in enumerate(zombie_cells_reg):
            other_z = {z for j, z in enumerate(zombie_cells_reg) if j != zi}
            if zombie_behavior in ("converge", "surround_attack"):
                # Alvo: adjacente ao protagonista/trajeto sem colidir no modo `converge`
                aim_ref = target_end if (zombie_behavior == "surround_attack" or zi % 2 == 0) else target_mid
                path_block = (set(strict_prot) if zombie_behavior != "surround_attack" else set()) | other_z
                goal_cands = [
                    (aim_ref[0] + dx_g, aim_ref[1] + dy_g)
                    for dx_g, dy_g in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, 1), (1, -1), (-1, -1))
                    if nav.in_bounds((aim_ref[0] + dx_g, aim_ref[1] + dy_g))
                    and nav.is_walkable((aim_ref[0] + dx_g, aim_ref[1] + dy_g))
                    and (aim_ref[0] + dx_g, aim_ref[1] + dy_g) not in path_block
                    and (aim_ref[0] + dx_g, aim_ref[1] + dy_g) not in used_goals
                ]
                zp: List[Tuple[int, int]] = []
                if goal_cands:
                    goal_c = min(goal_cands, key=lambda c: _m_h.hypot(c[0] - zc[0], c[1] - zc[1]))
                    full_zp = nav.find_path(zc, goal_c, allow_window=False, max_steps=18, blocked_cells=path_block)
                    if len(full_zp) >= 2:
                        zp = full_zp[:6]
                        used_goals.add(goal_c)
                if len(zp) < 2:
                    zp = find_locomotion_path(
                        nav,
                        zc,
                        min_tiles=1,
                        max_tiles=4,
                        zone_whitelist=z_zones,
                        rng_seed=f"{z_seed}:horde:{zi}",
                        blocked_cells=path_block,
                        cell_filter=lambda c, z0=zc, ar=aim_ref: _m_h.hypot(c[0] - ar[0], c[1] - ar[1]) <= _m_h.hypot(z0[0] - ar[0], z0[1] - ar[1]) + 0.5,
                    )
            else:
                zp = find_locomotion_path(
                    nav, zc, min_tiles=1, max_tiles=3, zone_whitelist=z_zones,
                    rng_seed=f"{z_seed}:zp:{zi}", blocked_cells=protagonist_corridor | reserved_z | other_z,
                )
            if len(zp) >= 2:
                zombie_paths_reg.append(zp)
                if zombie_behavior not in ("converge", "surround_attack"):
                    reserved_z.update(zp)
            else:
                zombie_paths_reg.append([])

    # Recorte anti-deadlock cobrindo trajeto completo + horda + margem de câmera
    action_cells_full: List[Tuple[float, float]] = [focus_cell_reg, prot_cell_reg, focal_obj_cell_reg]
    action_cells_full.extend(prot_active_cells)
    action_cells_full.extend(zombie_cells_reg)
    zombie_pursuit_wps_reg: List[List[Dict[str, Any]]] = []
    if zombie_behavior in ("converge", "surround_attack") and zombie_cells_reg:
        from core.video_factory.pz_navgrid import simulate_dynamic_pursuit

        if len(locomotion_path_reg) >= 2:
            # Mesma função e parâmetros do renderizador: simulação e clipe andam no mesmo relógio
            surv_wps_reg, _surv_end = build_path_waypoints(
                locomotion_path_reg,
                fps=24,
                tiles_per_sec=loco_speed,
                end_frame_cap=loco_end_cap,
                truncate_at_cap=True,
            )
        else:
            surv_wps_reg = [
                {"frame": 1, "gx": float(prot_cell_reg[0]), "gy": float(prot_cell_reg[1])},
                {"frame": est_dur_frames, "gx": float(prot_cell_reg[0]), "gy": float(prot_cell_reg[1])},
            ]
        zombie_pursuit_wps_reg = simulate_dynamic_pursuit(
            nav=nav,
            survivor_waypoints=surv_wps_reg,
            zombie_starts=zombie_cells_reg,
            fps=24,
            duration_frames=est_dur_frames,
            dt_sec=0.25,
            behavior=zombie_behavior,
            zone_whitelist=z_zones,
        )
        for zwps in zombie_pursuit_wps_reg:
            for zw in zwps:
                action_cells_full.append((float(zw["gx"]), float(zw["gy"])))

    for zp in zombie_paths_reg:
        action_cells_full.extend(zp)
    # Cobre tudo que a câmera em movimento enxerga ao longo do trajeto, não só o enquadramento inicial
    for pc in locomotion_path_reg:
        action_cells_full.extend(
            (max(0.0, min(size - 1.0, cx)), max(0.0, min(size - 1.0, cy))) for cx, cy in _camera_corners(pc)
        )
    if chosen_esc is not None and (theme == "house_exterior" or d_focal == "window"):
        action_cells_full.append(tuple(chosen_esc["inside_cell"]))
        action_cells_full.append(tuple(chosen_esc["outside_cell"]))
    render_window = compute_scene_render_window(
        region_w=size,
        region_h=size,
        focus_cell=prot_cell_reg if (len(locomotion_path_reg) >= 2 or zombie_behavior in ("converge", "surround_attack")) else focus_cell_reg,
        action_cells=action_cells_full,
        width=width,
        height=height,
        zoom_mult=zoom_base,
        cutscene=cutscene,
        margin=6 if (not is_interior_scene) else 5,
    )

    # Salva posição final absoluta do protagonista na região para continuidade pós-fuga!
    end_cell_reg = (
        landing_cells_reg[-1] if (escape_traversal_reg is not None and landing_cells_reg)
        else (locomotion_path_reg[-1] if locomotion_path_reg else prot_cell_reg)
    )
    if isinstance(world_state, dict):
        last_pos_cache[region_id] = {
            "cell": [int(end_cell_reg[0]), int(end_cell_reg[1])],
            "zone": nav.zone_of(end_cell_reg),
            "theme": theme,
        }

    # Cutaway visual em interiores e cutaway de quinas/alas oclusoras em cenas externas (sem alterar NavGrid!)
    if is_interior_scene and focus_room is not None:
        render_tiles = apply_front_cutaway(tiles_full, focus_room, rooms_local, buildings, sprites)
    else:
        render_tiles = {k: list(v) for k, v in tiles_full.items()}
        # Em `house_exterior` com janela de fuga, remove cortinas para o fogo interno aparecer pelo vão alpha==0
        if chosen_esc is not None:
            for wc_c in (
                (int(chosen_esc["inside_cell"][0]), int(chosen_esc["inside_cell"][1])),
                (int(chosen_esc["outside_cell"][0]), int(chosen_esc["outside_cell"][1])),
            ):
                if wc_c in render_tiles:
                    render_tiles[wc_c] = [
                        s for s in render_tiles[wc_c]
                        if not str(s).lower().startswith(("curtains_", "fixtures_windows_curtains_"))
                    ]
        ext_actor_path: List[Tuple[int, int]] = []
        if escape_traversal_reg is not None:
            ext_actor_path.append(tuple(escape_traversal_reg["inside_cell"]))
            ext_actor_path.append(tuple(escape_traversal_reg["outside_cell"]))
            ext_actor_path.extend(landing_cells_reg)
        elif len(locomotion_path_reg) >= 2:
            ext_actor_path.extend(locomotion_path_reg)
        if ext_actor_path:
            prot_ext: Set[Tuple[int, int]] = set()
            if chosen_esc is not None:
                prot_ext.add((int(chosen_esc["inside_cell"][0]), int(chosen_esc["inside_cell"][1])))
                prot_ext.add((int(chosen_esc["outside_cell"][0]), int(chosen_esc["outside_cell"][1])))
            render_tiles = apply_exterior_occluder_cutaway(
                render_tiles, ext_actor_path, prot_ext, sprites, rooms_local=rooms_local
            )

    # Mapa de zonas de luz (lâmpada interna vs fog-of-war vs horário externo)
    active_light_cells, other_light_cells = _build_light_zone_map(
        render_tiles,
        nav=nav,
        focus_room=focus_room,
        is_interior_scene=is_interior_scene,
        chosen_esc=chosen_esc,
        has_interior_hazard=bool(has_fire or has_smoke),
    )

    # Re-base: foco da região -> (2, 2)
    win_focus = render_window["focus_cell"]
    base_x = int(round(win_focus[0])) - 2
    base_y = int(round(win_focus[1])) - 2

    raw_pls = _placements_from_tiles(
        render_tiles,
        render_window,
        sprites,
        base_x=base_x,
        base_y=base_y,
        active_light_cells=active_light_cells,
        other_light_cells=other_light_cells,
        nav=nav,
    )
    # Integridade cadeira↔mesa usando coordenadas da região
    pls_reg_coords = [{**p, "gx": p["_reg_gx"], "gy": p["_reg_gy"]} for p in raw_pls]
    checked_pls, upd_window, removed_orphans = enforce_furniture_sets(
        pls_reg_coords, tiles_full, render_window, sprites, size, size
    )
    if (
        upd_window["x0"] != render_window["x0"]
        or upd_window["y0"] != render_window["y0"]
        or upd_window["x1"] != render_window["x1"]
        or upd_window["y1"] != render_window["y1"]
    ):
        render_window = upd_window
        expanded_pls = _placements_from_tiles(
            render_tiles,
            render_window,
            sprites,
            base_x=base_x,
            base_y=base_y,
            active_light_cells=active_light_cells,
            other_light_cells=other_light_cells,
            nav=nav,
        )
        removed_set = {(int(r["gx"]), int(r["gy"]), str(r["sprite"])) for r in removed_orphans}
        raw_pls = [
            p for p in expanded_pls
            if (int(p["_reg_gx"]), int(p["_reg_gy"]), str(p["sprite"])) not in removed_set
        ]
    else:
        raw_pls = [{**p, "gx": int(p["_reg_gx"]) - base_x, "gy": int(p["_reg_gy"]) - base_y} for p in checked_pls]

    clean_pls: List[Dict[str, Any]] = []
    for p in raw_pls:
        cp = {k: v for k, v in p.items() if not k.startswith("_")}
        clean_pls.append(cp)

    # Extração seletiva de PNGs em cache (inclui sprite de janela aberta se houver swap)
    unique_sprites = sorted(
        {p["sprite"] for p in clean_pls if p.get("sprite")}
        | ({str(window_state_swap_reg["open_sprite"])} if window_state_swap_reg else set())
    )
    extracted = extract_tiles_by_prefixes(
        tile_names=unique_sprites,
        game_dir=game_dir,
        cache_dir=cache_dir,
        index=index,
    )
    tile_paths = extracted.get("tiles") or {}
    final_placements = [{**p, "path": tile_paths[p["sprite"]]} for p in clean_pls if tile_paths.get(p["sprite"])]

    window_state_swap_rebased: Optional[Dict[str, Any]] = None
    if window_state_swap_reg is not None:
        open_path = str(tile_paths.get(window_state_swap_reg["open_sprite"]) or "")
        if open_path:
            window_state_swap_rebased = {
                "gx": int(window_state_swap_reg["gx"]) - base_x,
                "gy": int(window_state_swap_reg["gy"]) - base_y,
                "closed_sprite": window_state_swap_reg["closed_sprite"],
                "open_sprite": window_state_swap_reg["open_sprite"],
                "open_path": open_path,
                "open_frame": int(window_state_swap_reg.get("open_frame") or 10),
            }

    # Âncora de fogo re-baseada (em `house_exterior`, fogo fica ATRÁS da parede externa pelo vão alpha==0!)
    fire_anchor_type = "none"
    fire_light_zone = "interior_active" if is_interior_scene else "exterior"
    fire_wall_depth: Optional[float] = None
    if has_fire:
        if (not is_interior_scene) and chosen_esc is not None and (theme == "house_exterior" or d_focal == "window"):
            fire_anchor_type = "window_interior"
            fire_light_zone = "interior_active"
            wo_x = int(chosen_esc["outside_cell"][0]) - base_x
            wo_y = int(chosen_esc["outside_cell"][1]) - base_y
            fire_wall_depth = round(float(iso_math.tile_depth(wo_x, wo_y, layer=2.0)), 4)
        elif d_focal in ("microwave", "stove", "counter") or (theme == "safehouse_kitchen" and d_focal in ("", "none")):
            fire_anchor_type = "countertop"
        elif d_focal == "window":
            fire_anchor_type = "window"
        elif d_focal == "wall":
            fire_anchor_type = "wall"
        else:
            fire_anchor_type = "floor"

    if (not is_interior_scene) and chosen_esc is not None and fire_anchor_type == "window_interior":
        focal_rebased = [int(chosen_esc["inside_cell"][0]) - base_x, int(chosen_esc["inside_cell"][1]) - base_y]
    elif hazard_world_cell_reg is not None:
        focal_rebased = [int(hazard_world_cell_reg[0]) - base_x, int(hazard_world_cell_reg[1]) - base_y]
    else:
        focal_rebased = [focus_cell_reg[0] - base_x, focus_cell_reg[1] - base_y]
    char_rebased: List[float] = [prot_cell_reg[0] - base_x, prot_cell_reg[1] - base_y]
    interact_step_in = 0.0
    if (
        action_effective in _SURFACE_INTERACT_ACTIONS
        and use_cell_reg is not None
        and focal_obj_cell_reg != use_cell_reg
    ):
        _dx_si = float(focal_obj_cell_reg[0] - use_cell_reg[0])
        _dy_si = float(focal_obj_cell_reg[1] - use_cell_reg[1])
        _mag_si = math.hypot(_dx_si, _dy_si)
        if 0.5 <= _mag_si <= 1.5:
            interact_step_in = 0.28
            char_rebased = [
                round((use_cell_reg[0] - base_x) + (_dx_si / _mag_si) * interact_step_in, 3),
                round((use_cell_reg[1] - base_y) + (_dy_si / _mag_si) * interact_step_in, 3),
            ]
    zombies_rebased = [[z[0] - base_x, z[1] - base_y] for z in zombie_cells_reg]
    zombie_paths_rebased = [
        [[p[0] - base_x, p[1] - base_y] for p in zp]
        for zp in zombie_paths_reg
    ]
    zombie_pursuit_wps_rebased = [
        [
            {
                "frame": int(w["frame"]),
                "gx": round(float(w["gx"]) - base_x, 3),
                "gy": round(float(w["gy"]) - base_y, 3),
                "facing_deg": float(w["facing_deg"]),
            }
            for w in zwps
        ]
        for zwps in zombie_pursuit_wps_reg
    ]
    cam_focus_rebased = [round(win_focus[0] - base_x, 2), round(win_focus[1] - base_y, 2)]

    has_window = bool(chosen_esc is not None or (focus_room_idx >= 0 and focus_room_idx < len(rooms_info) and rooms_info[focus_room_idx].get("windows")))
    window_cell_rebased = None
    fire_window_edge = "N"
    if chosen_esc is not None:
        wc = chosen_esc["outside_cell"] if not is_interior_scene else chosen_esc["inside_cell"]
        window_cell_rebased = [int(wc[0]) - base_x, int(wc[1]) - base_y]
        raw_edge = str(chosen_esc.get("edge") or "N").upper()
        # Borda E do cômodo == aresta W do tile externo; borda S == aresta N do tile externo
        fire_window_edge = "W" if raw_edge in ("E", "W") else "N"

    char_target_height, door_height_px = _door_metrics_for_region(tiles_full, sprites)
    door_ratio_expected = round(
        float(iso_math.door_ratio(char_target_height, iso_math.door_screen_height_from_meta(door_height_px))),
        4,
    )

    use_cell_rebased = [use_cell_reg[0] - base_x, use_cell_reg[1] - base_y] if use_cell_reg is not None else None
    focal_obj_rebased = [focal_obj_cell_reg[0] - base_x, focal_obj_cell_reg[1] - base_y]
    approach_path_rebased = [[c[0] - base_x, c[1] - base_y] for c in approach_path_reg]
    if interact_step_in > 0.0 and approach_path_rebased:
        approach_path_rebased[-1] = list(char_rebased)
    locomotion_path_rebased = [[c[0] - base_x, c[1] - base_y] for c in locomotion_path_reg]
    escape_traversal_rebased = None
    if escape_traversal_reg is not None:
        escape_traversal_rebased = {
            "inside_cell": [escape_traversal_reg["inside_cell"][0] - base_x, escape_traversal_reg["inside_cell"][1] - base_y],
            "outside_cell": [escape_traversal_reg["outside_cell"][0] - base_x, escape_traversal_reg["outside_cell"][1] - base_y],
            "landing_cells": [[c[0] - base_x, c[1] - base_y] for c in landing_cells_reg],
            "window_edge": escape_traversal_reg["window_edge"],
            "outside_zone": escape_traversal_reg["outside_zone"],
            "facing_deg": escape_traversal_reg["facing_deg"],
        }

    # Validação de acessibilidade BFS para o Gate Pré-Render
    prot_comp = nav.component_from(prot_cell_reg, allow_window=False)
    actors_reachable = bool(nav.is_walkable(prot_cell_reg))
    zombies_reachable = all((z in prot_comp) for z in zombie_cells_reg)
    navgrid_validation = {
        "actors_reachable": actors_reachable,
        "zombies_reachable": zombies_reachable,
        "escape_outside_zone": str(chosen_esc.get("outside_zone") or "") if chosen_esc else "",
        "orphan_chairs_remaining": 0,
        "door_ratio_expected": door_ratio_expected,
    }

    effects = {
        **((elements or {}).get("effects") or {}),
        "fire": bool(has_fire),
        "smoke": bool(has_smoke),
        "rain": bool(has_rain),
        "hazard_state": str(hazard_state),
        "fire_intensity": float(fire_intensity),
        "fire_anchor_type": fire_anchor_type,
        "fire_light_zone": fire_light_zone,
        "fire_wall_depth": fire_wall_depth,
        "fire_window_edge": fire_window_edge,
        "focal_gx": int(focal_rebased[0]),
        "focal_gy": int(focal_rebased[1]),
    }
    camera_follow_enabled = bool(
        len(locomotion_path_reg) >= 2
        or escape_traversal_reg is not None
        or len(approach_path_reg) >= 2
    )

    win_w = int(render_window["x1"]) - int(render_window["x0"]) + 1
    win_h = int(render_window["y1"]) - int(render_window["y0"]) + 1

    layout_hash = hashlib.sha256(
        json.dumps(
            {
                "region_id": region_id,
                "render_window": render_window,
                "theme": theme,
                "room_id": room_key,
                "effects": effects,
                "character_cell": char_rebased,
                "zombie_cells": zombies_rebased,
                "char_h": char_target_height,
                "removed_orphans": len(removed_orphans),
            },
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()[:16]

    nav_summary = nav.summary(protagonist_cell=prot_cell_reg)
    nav_summary["zombies_requested"] = int(zombie_count)
    nav_summary["zombies_placed"] = len(zombies_rebased)
    nav_summary["zombies_rejected"] = max(0, int(zombie_count) - len(zombies_rebased))

    return {
        "theme": theme,
        "room_id": room_key or theme,
        "family": family,
        "prefab_source": f"region:{region_id}",
        "region_id": region_id,
        "render_window": render_window,
        "character_target_height": char_target_height,
        "door_height_px": door_height_px,
        "use_cell": use_cell_rebased,
        "focal_object_cell": focal_obj_rebased,
        "approach_path": approach_path_rebased,
        "locomotion_path": locomotion_path_rebased,
        "escape_window_traversal": escape_traversal_rebased,
        "action_effective": action_effective,
        "action_downgraded_reason": action_downgraded_reason,
        "navgrid_validation": navgrid_validation,
        "navgrid_summary": nav_summary,
        "removed_orphan_chairs": removed_orphans,
        "director_applied": bool(director),
        "is_interior": bool(is_interior_scene),
        "visit_num": int(visit_num),
        "time_of_day": str(time_of_day),
        "lighting": str(lighting),
        "camera_framing": str(camera_framing),
        "hand_item": str(hand_item),
        "elements": elements or {},
        "effects": effects,
        "has_window": has_window,
        "window_cell": window_cell_rebased,
        "character_cell": char_rebased,
        "interact_step_in": float(interact_step_in),
        "character_facing_deg": float(char_facing_deg),
        "zombie_cells": zombies_rebased,
        "zombie_paths": zombie_paths_rebased,
        "zombie_pursuit_waypoints": zombie_pursuit_wps_rebased,
        "zombie_count": len(zombies_rebased),
        "hazard_world_cell": hazard_world_cell_reg,
        "window_state_swap": window_state_swap_rebased,
        "camera_follow_enabled": camera_follow_enabled,
        "zombie_behavior": zombie_behavior,
        "power_out": bool(lighting == "flashlight_dark"),
        "camera_focus_cell": cam_focus_rebased,
        "camera_zoom_mult": float(render_window["zoom_mult"]),
        "layout_hash": layout_hash,
        "grid_size": {"width": win_w, "height": win_h, "interior_max": max(win_w, win_h) - 1},
        "placements": final_placements,
        "tiles_used": unique_sprites,
        "extracted_count": int(extracted.get("extracted_count") or 0),
        "cached_count": int(extracted.get("cached_count") or 0),
        "total_tiles_indexed": int((index or {}).get("total_tiles") or 0),
    }
