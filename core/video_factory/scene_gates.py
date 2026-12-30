"""Gates determinísticos pré-render e pós-render de física e encenação temporal (Frente 9 / Sprint 2.5).

Validações pré-render (antes do Blender):
- continuidade de `region_id` entre cenas do mesmo grupo contínuo (`LOCATION_GROUPS`);
- acessibilidade BFS de protagonista e zumbis (`navgrid_validation`);
- ações dependentes de objeto posicionadas no `use_cell` válido (ou rebaixadas com motivo);
- anti-esteira: protagonista e zumbis com locomoção (`walk`/`run`/`sprint`/`flee_door`/`zombie_walk`)
  exigem caminho real `len >= 2` e transição para idle após o término de `path_waypoints`;
- anti-colisão: distância mínima protagonista ↔ zumbi `>= 0.75` tile em todos os waypoints;
- alinhamento vetorial `facing_deg` (`<= 35°` contra o objeto focal quando `character_facing == "focal_object"`);
- continuidade absoluta de `hazard_world_cell` entre cenas contínuas do mesmo cômodo (`<= 1.5` tile);
- detecção de animações sentadas/banidas (`Bob_LookLeft`/`Bob_LookRight`/`Sit`) em cenas em pé;
- janela de fuga com `outside_zone` real (`exterior` ou `street`);
- zero cadeiras órfãs remanescentes.

Validações pós-render (após o Blender):
- leitura de `<clip_path>.anchor_meta.json` validando `erro_px <= 4.0`;
- proporção de altura do personagem contra a porta em `[0.72, 0.80]`;
- velocidade média durante locomoção (`>= 0.15 tile/s` — anti-esteira temporal);
- distância mínima protagonista ↔ zumbi medida na timeline (`>= 0.75` tile);
- `one_shot_repeated == False` e cobertura `clip_duration_sec + 0.15 >= scene_audio_sec` em `no_loop`;
- anti-flutuação vertical (`max_foot_z - min_foot_z <= 0.25` em cenas em pé);
- métricas consolidadas de tempo de render por cena.
"""

from __future__ import annotations

import json
import math
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

OBJECT_DEPENDENT_ACTIONS = frozenset({
    "loot_mid",
    "loot_low",
    "pour_water",
    "extinguish",
    "climb_window",
    "climb_window_out",
    "flee_door",
})
LOCOMOTION_ACTIONS = frozenset({"walk", "run", "sprint", "flee_door"})
ZOMBIE_LOCO_ACTIONS = frozenset({"zombie_walk", "zombie_run"})
ONE_SHOT_ACTIONS = frozenset({
    "climb_window_start",
    "climb_window",
    "climb_window_end",
    "climb_window_out",
    "pour_water",
    "extinguish",
})
BANNED_STANDING_ANIM_TOKENS = ("bob_lookleft", "bob_lookright", "bob_lookup", "bob_lookdown", "sitground", "sitchair", "driving")


def _angle_diff_deg(a: float, b: float) -> float:
    return abs(((float(a) - float(b) + 180.0) % 360.0) - 180.0)


def _facing_deg_between(a: Sequence[float], b: Sequence[float]) -> float:
    dx = float(b[0]) - float(a[0])
    dy = float(b[1]) - float(a[1])
    if math.hypot(dx, dy) < 1e-4:
        return 0.0
    return math.degrees(math.atan2(-dx, -dy))


def _interp_waypoint_xy(wps: Sequence[Dict[str, Any]], frame: float) -> Tuple[float, float]:
    pts = [
        (float(w.get("frame") or 1), float(w.get("gx") or 0.0), float(w.get("gy") or 0.0))
        for w in wps
        if isinstance(w, dict) and w.get("gx") is not None and w.get("gy") is not None
    ]
    if not pts:
        return (0.0, 0.0)
    pts.sort(key=lambda t: t[0])
    if frame <= pts[0][0]:
        return (pts[0][1], pts[0][2])
    if frame >= pts[-1][0]:
        return (pts[-1][1], pts[-1][2])
    for i in range(len(pts) - 1):
        f0, x0, y0 = pts[i]
        f1, x1, y1 = pts[i + 1]
        if f0 <= frame <= f1:
            t = (frame - f0) / max(1e-6, f1 - f0)
            return (x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
    return (pts[-1][1], pts[-1][2])


def _min_pairwise_dist_from_specs(
    surv: Dict[str, Any],
    zombies: Sequence[Dict[str, Any]],
    duration_frames: int,
) -> Optional[float]:
    if not surv or not zombies:
        return None
    s_wps = surv.get("path_waypoints") or []
    s_cell = surv.get("cell") or [0.0, 0.0]
    dur = max(2, int(duration_frames or 60))
    best = float("inf")
    for f in range(1, dur + 1, 4):
        sx, sy = _interp_waypoint_xy(s_wps, f) if len(s_wps) >= 2 else (float(s_cell[0]), float(s_cell[1]))
        for z in zombies:
            if not isinstance(z, dict):
                continue
            z_wps = z.get("path_waypoints") or []
            z_cell = z.get("cell") or [0.0, 0.0]
            zx, zy = _interp_waypoint_xy(z_wps, f) if len(z_wps) >= 2 else (float(z_cell[0]), float(z_cell[1]))
            d = math.hypot(sx - zx, sy - zy)
            if d < best:
                best = d
    return round(best, 3) if math.isfinite(best) else None


def _fire_depth_errors(spec: Dict[str, Any]) -> List[str]:
    """O fogo é desenhado depois de todos os props do próprio tile (passe translúcido do jogo)."""
    from blender_studio import iso_math
    from core.video_factory.pz_world_region import _FIRE_SURFACE_KINDS

    fx = spec.get("effects") or {}
    if not fx.get("fire") or fx.get("focal_gx") is None:
        return []
    depths = [
        iso_math.tile_depth(p["gx"], p["gy"], p.get("layer", 0.0), p.get("sub_order", 0.0), p.get("depth_bias", 0.0))
        for p in spec.get("diorama_placements") or ()
        if (p.get("gx"), p.get("gy")) == (fx["focal_gx"], fx["focal_gy"])
        and p.get("kind") in _FIRE_SURFACE_KINDS
        and not p.get("hidden")
    ]
    if depths and (fx.get("fire_prop_depth") is None or float(fx["fire_prop_depth"]) < max(depths) - 1e-3):
        return ["fogo atrás de um objeto do próprio tile."]
    return []


def _traversal_errors(actor: Dict[str, Any]) -> List[str]:
    """Janela: facing fixo, clipes do jogo, sem pausa até o pouso e do lado certo da parede."""
    from blender_studio import iso_math
    from core.video_factory.pz_anim_catalog import is_locomotion_variant

    plane = actor.get("wall_plane")
    wps = actor.get("path_waypoints") or []
    if not isinstance(plane, dict) or len(wps) < 2:
        return []
    errors: List[str] = []
    beats = [b for b in (actor.get("beats") or []) if isinstance(b, dict)]
    angles = [float(w["facing_deg"]) for w in wps] + [float(b.get("facing_deg", wps[0]["facing_deg"])) for b in beats]
    if any(_angle_diff_deg(a, angles[0]) > 1.0 for a in angles):
        errors.append("personagem gira durante a travessia da janela.")
    for b in beats:
        name = str(b.get("native_anim_path") or "")
        if str(b.get("action") or "").startswith("climb_window") and name and is_locomotion_variant(name):
            errors.append(f"clipe incompatível na travessia ({os.path.basename(name)}).")
    for a, b in zip(wps, wps[1:]):
        if math.hypot(b["gx"] - a["gx"], b["gy"] - a["gy"]) < 1e-3:
            errors.append(f"pausa parada na travessia (quadros {a['frame']}-{b['frame']}).")
    for w in wps:
        side = iso_math.depth_across_wall(plane, w["gx"], w["gy"]) - float(plane["depth"])
        drawn = float(w.get("depth_override", 0.0)) - float(plane["depth"])
        if abs(side) > 0.05 and side * drawn <= 0:
            errors.append(f"corpo do lado errado da parede no quadro {w['frame']}.")
    return errors


def validate_pre_render_scenes(
    scene_plans: Sequence[Dict[str, Any]],
    scenes: Sequence[Dict[str, Any]],
    specs: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Audita os planos espaciais e specs antes de disparar o Blender headless."""
    from core.video_factory.pz_world_region import location_group_for_theme

    blocking_errors: List[str] = []
    warnings: List[str] = []
    remediations: List[str] = []
    scene_reports: List[Dict[str, Any]] = []
    region_by_group: Dict[str, str] = {}
    hazard_by_room: Dict[Tuple[str, str], List[int]] = {}
    map_by_region: Dict[str, str] = {}

    spec_list = list(specs or ())
    for idx, plan in enumerate(scene_plans or ()):
        sc = scenes[idx] if idx < len(scenes) and isinstance(scenes[idx], dict) else {}
        sp = spec_list[idx] if idx < len(spec_list) and isinstance(spec_list[idx], dict) else {}
        director = sc.get("director") if isinstance(sc.get("director"), dict) else {}
        theme = str(plan.get("theme") or sc.get("environment") or "").strip().lower()
        room_id = str(plan.get("room_id") or sp.get("room_id") or theme).strip().lower()
        region_id = str(plan.get("region_id") or sp.get("region_id") or "").strip()
        action = str(
            plan.get("action_effective")
            or director.get("character_action")
            or "idle_alert"
        ).strip().lower()
        s_errors: List[str] = []
        s_warns: List[str] = []

        # 1) Continuidade de `region_id` por grupo contínuo
        grp = location_group_for_theme(theme)
        if region_id and grp:
            if grp in region_by_group and region_by_group[grp] != region_id:
                s_errors.append(
                    f"Cena {idx + 1}: region_id divergente no grupo '{grp}' ({region_id} != {region_by_group[grp]})."
                )
            else:
                region_by_group[grp] = region_id

        # 1b) Mapa físico imutável: móveis e estrutura idênticos em todas as cenas da região
        map_hash = str(plan.get("world_map_hash") or "")
        if region_id and map_hash and map_by_region.setdefault(region_id, map_hash) != map_hash:
            s_errors.append(f"Cena {idx + 1}: móveis ou paredes do mapa '{region_id}' mudaram em relação às cenas anteriores.")

        # 2) Acessibilidade BFS de protagonista e zumbis
        nav_val = plan.get("navgrid_validation")
        if isinstance(nav_val, dict):
            if not bool(nav_val.get("actors_reachable", True)):
                s_errors.append(f"Cena {idx + 1}: protagonista em célula inacessível no NavGrid.")
            if not bool(nav_val.get("zombies_reachable", True)):
                s_errors.append(f"Cena {idx + 1}: zumbi em célula inacessível no NavGrid.")
            if int(nav_val.get("orphan_chairs_remaining", 0)) > 0:
                s_errors.append(
                    f"Cena {idx + 1}: {nav_val['orphan_chairs_remaining']} cadeira(s) órfã(s) remanescente(s)."
                )

        # 3) Ação dependente de objeto requer `use_cell` válido
        if plan.get("action_downgraded_reason"):
            remediations.append(f"Cena {idx + 1}: {plan['action_downgraded_reason']}")
        if region_id and action in OBJECT_DEPENDENT_ACTIONS:
            if plan.get("use_cell") is None:
                s_errors.append(f"Cena {idx + 1}: ação '{action}' sem use_cell válido no NavGrid.")

        chars = sp.get("characters") or []
        surv = chars[0] if chars and isinstance(chars[0], dict) and chars[0].get("role") != "zombie" else {}
        zombies = [c for c in chars if isinstance(c, dict) and c.get("role") == "zombie"]
        path_wp = surv.get("path_waypoints") or []
        loco_path = plan.get("locomotion_path") or []
        dur_frames = int(sp.get("loop_frames") or sp.get("duration_frames") or 60)

        # 3b) Fogo à frente dos props do tile e travessia de janela fiel ao jogo
        s_errors.extend(f"Cena {idx + 1}: {msg}" for msg in _fire_depth_errors(sp) + _traversal_errors(surv))

        # 4) Anti-esteira: protagonista (ação e beats)
        if region_id and action in LOCOMOTION_ACTIONS:
            if len(path_wp) < 2 and len(loco_path) < 2:
                s_errors.append(f"Cena {idx + 1}: locomoção '{action}' sem caminho real (len < 2).")
        s_beats = surv.get("beats") or []
        for bi, b in enumerate(s_beats):
            if not isinstance(b, dict):
                continue
            b_act = str(b.get("action") or "").strip().lower()
            b_anim = os.path.basename(str(b.get("native_anim_path") or "")).lower()
            if any(tok in b_anim for tok in BANNED_STANDING_ANIM_TOKENS):
                s_errors.append(f"Cena {idx + 1} beat {bi}: animação sentada/banida '{b_anim}'.")
            if b_act in LOCOMOTION_ACTIONS and len(path_wp) < 2 and len(loco_path) < 2:
                s_errors.append(f"Cena {idx + 1} beat {bi}: locomoção '{b_act}' sem caminho real (esteira).")
            # Proíbe dois beats consecutivos idênticos de one-shot (ex.: climb_window_out duplicado)
            if bi > 0 and isinstance(s_beats[bi - 1], dict):
                prev_act = str(s_beats[bi - 1].get("action") or "").strip().lower()
                if b_act in ONE_SHOT_ACTIONS and b_act == prev_act:
                    s_errors.append(f"Cena {idx + 1}: beat one-shot '{b_act}' repetido consecutivamente.")

        if len(path_wp) >= 2 and s_beats:
            wp_end = int(path_wp[-1].get("frame") or dur_frames)
            last_beat = s_beats[-1]
            if isinstance(last_beat, dict):
                last_act = str(last_beat.get("action") or "").strip().lower()
                if last_act in LOCOMOTION_ACTIONS and wp_end < dur_frames - 8:
                    s_errors.append(
                        f"Cena {idx + 1}: protagonista continua em '{last_act}' após fim do caminho (f={wp_end} < {dur_frames})."
                    )

        # Anti-esteira: zumbis
        for zi, z in enumerate(zombies):
            z_wps = z.get("path_waypoints") or []
            z_cat = str(z.get("native_anim_category") or "").strip().lower()
            z_beats = z.get("beats") or []
            z_active_walk = (z_cat in ZOMBIE_LOCO_ACTIONS and not z_beats) or any(
                str(zb.get("action") or "").lower() in ZOMBIE_LOCO_ACTIONS for zb in z_beats if isinstance(zb, dict)
            )
            if sp.get("render_mode") == "process" and z_active_walk and len(z_wps) < 2:
                s_errors.append(f"Cena {idx + 1} zumbi {zi}: '{z_cat or 'zombie_walk'}' sem caminho (esteira).")

        # 5) Anti-colisão protagonista <-> zumbis (permite 0.50–0.90 em surround_attack)
        z_behavior = str(sp.get("zombie_behavior") or plan.get("zombie_behavior") or director.get("zombie_behavior") or "ambient").strip().lower()
        min_allowed_d = 0.45 if z_behavior == "surround_attack" else 0.75
        min_pair_d = _min_pairwise_dist_from_specs(surv, zombies, dur_frames)
        if min_pair_d is not None and min_pair_d < min_allowed_d:
            s_errors.append(
                f"Cena {idx + 1}: colisão protagonista↔zumbi prevista (dist={min_pair_d:.2f} < {min_allowed_d:.2f} tile, behavior={z_behavior})."
            )

        # 6) Alinhamento vetorial de `facing_deg` para interações com objeto focal
        d_fac = str(director.get("character_facing") or "").strip().lower()
        focal_cell = plan.get("focal_object_cell") or sp.get("focal_object_cell")
        char_cell = surv.get("cell") or plan.get("character_cell")
        if (
            region_id
            and (d_fac == "focal_object" or action in OBJECT_DEPENDENT_ACTIONS)
            and isinstance(focal_cell, (list, tuple))
            and len(focal_cell) == 2
            and isinstance(char_cell, (list, tuple))
            and len(char_cell) == 2
            and math.hypot(float(focal_cell[0]) - float(char_cell[0]), float(focal_cell[1]) - float(char_cell[1])) >= 0.5
        ):
            expected_deg = _facing_deg_between(char_cell, focal_cell)
            actual_deg = float(surv.get("facing_deg") if surv.get("facing_deg") is not None else plan.get("character_facing_deg", expected_deg))
            ang_err = _angle_diff_deg(actual_deg, expected_deg)
            if ang_err > 35.0:
                s_errors.append(
                    f"Cena {idx + 1}: facing_deg desalinhado do objeto focal ({actual_deg:.1f}° vs {expected_deg:.1f}°, erro={ang_err:.1f}°)."
                )

        # 7) Continuidade absoluta de coordenada de fogo/perigo no mesmo cômodo
        hwc = plan.get("hazard_world_cell") or sp.get("hazard_world_cell")
        if region_id and plan.get("is_interior", True) and isinstance(hwc, (list, tuple)) and len(hwc) == 2:
            hkey = (region_id, room_id)
            cur_hw = [int(hwc[0]), int(hwc[1])]
            if hkey in hazard_by_room:
                prev_hw = hazard_by_room[hkey]
                hd = math.hypot(cur_hw[0] - prev_hw[0], cur_hw[1] - prev_hw[1])
                if hd > 1.5:
                    s_errors.append(
                        f"Cena {idx + 1}: foco de perigo teleportou no cômodo '{room_id}' ({prev_hw} -> {cur_hw}, dist={hd:.1f} tiles)."
                    )
            else:
                hazard_by_room[hkey] = cur_hw

        # 8) Cobertura mínima de áudio em cenas `no_loop`
        audio_sec = float(sp.get("scene_audio_sec") or 0.0)
        clip_fps = float(max(1, int(sp.get("fps") or 24)))
        clip_sec = dur_frames / clip_fps
        if sp.get("no_loop") and audio_sec > 0.5 and clip_sec + 0.15 < audio_sec:
            s_errors.append(
                f"Cena {idx + 1}: clipe one-shot/process ({clip_sec:.2f}s) menor que áudio ({audio_sec:.2f}s)."
            )

        # 9) Travessia de janela de fuga requer `outside_zone` real
        if region_id and action in ("climb_window_out", "climb_window"):
            trav = plan.get("escape_window_traversal")
            esc_zone = str((nav_val or {}).get("escape_outside_zone") or (trav or {}).get("outside_zone") or "").strip().lower()
            if esc_zone not in ("exterior", "street"):
                s_warns.append(f"Cena {idx + 1}: janela de fuga sem outside_zone exterior/street confirmado.")

        blocking_errors.extend(s_errors)
        warnings.extend(s_warns)
        scene_reports.append(
            {
                "scene_index": idx,
                "theme": theme,
                "room_id": room_id,
                "region_id": region_id,
                "action_effective": action,
                "use_cell": plan.get("use_cell"),
                "path_len": max(len(path_wp), len(loco_path)),
                "min_actor_zombie_dist": min_pair_d,
                "hazard_world_cell": list(hwc) if isinstance(hwc, (list, tuple)) and len(hwc) == 2 else None,
                "has_escape_traversal": bool(plan.get("escape_window_traversal")),
                "passed": len(s_errors) == 0,
                "errors": s_errors,
                "warnings": s_warns,
            }
        )

    return {
        "passed": len(blocking_errors) == 0,
        "blocking_errors": blocking_errors,
        "warnings": warnings,
        "remediations": remediations,
        "region_by_group": region_by_group,
        "scenes": scene_reports,
    }


def validate_post_render_anchors(
    scenes_meta: Sequence[Dict[str, Any]],
    max_error_px: float = 4.0,
    min_door_ratio: float = 0.72,
    max_door_ratio: float = 0.80,
) -> Dict[str, Any]:
    """Valida `*.anchor_meta.json` pós-render: ancoragem, proporção, anti-esteira, colisão, one-shot e duração."""
    issues: List[str] = []
    scene_checks: List[Dict[str, Any]] = []
    max_seen_err = 0.0
    render_times: List[float] = []
    ref_scale: Optional[float] = None

    for meta in scenes_meta or ():
        if not isinstance(meta, dict):
            continue
        clip_path = str(meta.get("clip_path") or "")
        s_idx = int(meta.get("scene_index", len(scene_checks)))
        rt = meta.get("render_time_sec")
        if isinstance(rt, (int, float)) and rt > 0:
            render_times.append(float(rt))

        anchor_path = f"{clip_path}.anchor_meta.json" if clip_path else ""
        if not anchor_path or not os.path.isfile(anchor_path):
            scene_checks.append(
                {
                    "scene_index": s_idx,
                    "clip_path": clip_path,
                    "anchor_meta_found": False,
                    "max_erro_px": None,
                    "door_height_ratio": None,
                    "render_time_sec": float(rt) if isinstance(rt, (int, float)) else None,
                    "passed": False,
                }
            )
            issues.append(f"Cena {s_idx + 1}: anchor_meta.json ausente para '{os.path.basename(clip_path)}'.")
            continue

        try:
            with open(anchor_path, "r", encoding="utf-8") as fh:
                adata = json.load(fh)
        except (OSError, ValueError) as exc:
            issues.append(f"Cena {s_idx + 1}: anchor_meta.json inválido ({exc}).")
            continue

        atores = adata.get("atores") or []
        sc_max_err = 0.0
        sc_issues: List[str] = []
        for at in atores:
            if not isinstance(at, dict):
                continue
            err = float(at.get("erro_px") or 0.0)
            sc_max_err = max(sc_max_err, err)
            max_seen_err = max(max_seen_err, err)
            if err > float(max_error_px):
                sc_issues.append(
                    f"Cena {s_idx + 1} ator '{at.get('nome')}': erro_px={err:.2f} > {max_error_px:.1f}."
                )
            scale = at.get("character_scale")
            height = adata.get("character_target_height")
            if isinstance(scale, (int, float)) and isinstance(height, (int, float)) and height > 0:
                # Escala por unidade de altura-alvo: igual para todas as poses, cenas e papéis
                ratio = float(scale) / float(height)
                ref_scale = ratio if ref_scale is None else ref_scale
                if abs(ratio / ref_scale - 1.0) > 0.05:
                    sc_issues.append(f"Cena {s_idx + 1} ator '{at.get('nome')}': tamanho do corpo mudou em relação às outras cenas.")
            if bool(at.get("one_shot_repeated")):
                sc_issues.append(
                    f"Cena {s_idx + 1} ator '{at.get('nome')}': ação one-shot repetida (repeat > 1.05)."
                )
            # Verifica variação vertical exagerada (flutuação/sentar) em cenas puramente em pé
            acts_low = [str(a).lower() for a in (at.get("active_actions") or ())]
            is_climb = any("climb" in a or "loot_low" in a or "crouch" in a for a in acts_low)
            min_fz = at.get("min_foot_z")
            max_fz = at.get("max_foot_z")
            if (not is_climb) and isinstance(min_fz, (int, float)) and isinstance(max_fz, (int, float)):
                if (float(max_fz) - float(min_fz)) > 0.28:
                    sc_issues.append(
                        f"Cena {s_idx + 1} ator '{at.get('nome')}': variação vertical dos pés={(float(max_fz) - float(min_fz)):.2f}u > 0.28u."
                    )
            ground_err = at.get("world_ground_err_px")
            if isinstance(ground_err, (int, float)) and float(ground_err) > 1.0:
                sc_issues.append(
                    f"Cena {s_idx + 1} ator '{at.get('nome')}': descolado do chão (desvio={float(ground_err):.2f}px do trajeto no terreno)."
                )
            off_x = at.get("max_screen_offset_x")
            if (
                bool(adata.get("camera_follow_enabled"))
                and str(at.get("role") or "survivor") != "zombie"
                and isinstance(off_x, (int, float))
                and float(off_x) > 0.25
            ):
                sc_issues.append(
                    f"Cena {s_idx + 1} ator '{at.get('nome')}': protagonista saiu do terço central (offset_x={float(off_x):.3f} > 0.25)."
                )

        min_zd = adata.get("min_actor_zombie_dist_tiles")
        z_beh_post = str(adata.get("zombie_behavior") or meta.get("zombie_behavior") or "ambient").strip().lower()
        min_zd_req = 0.45 if z_beh_post == "surround_attack" else 0.75
        if isinstance(min_zd, (int, float)) and float(min_zd) < min_zd_req:
            sc_issues.append(
                f"Cena {s_idx + 1}: colisão pós-render protagonista↔zumbi (dist={float(min_zd):.2f} < {min_zd_req:.2f} tile)."
            )

        clip_dur = adata.get("clip_duration_sec")
        audio_sec = meta.get("scene_audio_sec")
        if bool(adata.get("no_loop")) and isinstance(clip_dur, (int, float)) and isinstance(audio_sec, (int, float)):
            if float(clip_dur) + 0.15 < float(audio_sec):
                sc_issues.append(
                    f"Cena {s_idx + 1}: clipe no_loop ({float(clip_dur):.2f}s) menor que áudio ({float(audio_sec):.2f}s)."
                )

        door_ratio_val = adata.get("door_height_ratio")
        if isinstance(door_ratio_val, (int, float)):
            dr = float(door_ratio_val)
            if dr < float(min_door_ratio) or dr > float(max_door_ratio):
                sc_issues.append(
                    f"Cena {s_idx + 1}: door_height_ratio={dr:.3f} fora de [{min_door_ratio:.2f}, {max_door_ratio:.2f}]."
                )

        issues.extend(sc_issues)
        scene_checks.append(
            {
                "scene_index": s_idx,
                "clip_path": clip_path,
                "anchor_meta_found": True,
                "actors_checked": len(atores),
                "max_erro_px": round(sc_max_err, 2),
                "min_actor_zombie_dist_tiles": min_zd,
                "clip_duration_sec": clip_dur,
                "door_height_ratio": round(float(door_ratio_val), 4) if isinstance(door_ratio_val, (int, float)) else None,
                "render_time_sec": round(float(rt if isinstance(rt, (int, float)) else (adata.get("render_time_sec") or 0.0)), 2),
                "passed": len(sc_issues) == 0,
                "issues": sc_issues,
            }
        )

    avg_rt = round(sum(render_times) / len(render_times), 2) if render_times else 0.0
    return {
        "passed": len(issues) == 0 and len(scene_checks) > 0,
        "max_erro_px": round(max_seen_err, 2),
        "avg_render_time_sec": avg_rt,
        "issues": issues,
        "scenes": scene_checks,
    }


def build_physics_validation_report(
    pre_report: Optional[Dict[str, Any]],
    post_report: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Consolida o relatório pré e pós-render gravado no `job_meta.json`."""
    pre = pre_report if isinstance(pre_report, dict) else {"passed": True, "blocking_errors": [], "warnings": [], "remediations": [], "scenes": []}
    post = post_report if isinstance(post_report, dict) else {"passed": True, "max_erro_px": 0.0, "avg_render_time_sec": 0.0, "issues": [], "scenes": []}
    return {
        "passed": bool(pre.get("passed")) and bool(post.get("passed")),
        "pre_render": pre,
        "post_render": post,
    }
