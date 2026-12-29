"""Gates determinísticos pré-render e pós-render de física e encenação (Frente 9).

Validações pré-render (antes do Blender):
- continuidade de `region_id` entre cenas do mesmo grupo contínuo (`LOCATION_GROUPS`);
- acessibilidade BFS de protagonista e zumbis (`navgrid_validation`);
- ações dependentes de objeto posicionadas no `use_cell` válido (ou rebaixadas com motivo);
- ações de locomoção (`walk`, `run`, `flee_door`) com caminho real `len >= 2` (sem correr parado);
- janela de fuga com `outside_zone` real (`exterior` ou `street`);
- zero cadeiras órfãs remanescentes.

Validações pós-render (após o Blender):
- leitura de `<clip_path>.anchor_meta.json` validando `erro_px <= 4.0`;
- proporção de altura do personagem contra a porta em `[0.72, 0.80]`;
- métricas consolidadas de tempo de render por cena.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional, Sequence

OBJECT_DEPENDENT_ACTIONS = frozenset({
    "loot_mid",
    "loot_low",
    "pour_water",
    "extinguish",
    "climb_window",
    "climb_window_out",
    "flee_door",
})
LOCOMOTION_ACTIONS = frozenset({"walk", "run", "flee_door"})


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

    spec_list = list(specs or ())
    for idx, plan in enumerate(scene_plans or ()):
        sc = scenes[idx] if idx < len(scenes) and isinstance(scenes[idx], dict) else {}
        sp = spec_list[idx] if idx < len(spec_list) and isinstance(spec_list[idx], dict) else {}
        director = sc.get("director") if isinstance(sc.get("director"), dict) else {}
        theme = str(plan.get("theme") or sc.get("environment") or "").strip().lower()
        region_id = str(plan.get("region_id") or "").strip()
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

        # 2) Acessibilidade BFS de protagonista e zumbis (quando houver navgrid_validation)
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

        # 3) Ação dependente de objeto requer `use_cell` válido (ou rebaixamento registrado)
        if plan.get("action_downgraded_reason"):
            remediations.append(f"Cena {idx + 1}: {plan['action_downgraded_reason']}")
        if region_id and action in OBJECT_DEPENDENT_ACTIONS:
            if plan.get("use_cell") is None:
                s_errors.append(f"Cena {idx + 1}: ação '{action}' sem use_cell válido no NavGrid.")

        # 4) Locomoção requer caminho real (len >= 2) — proibido correr parado
        chars = sp.get("characters") or []
        surv = chars[0] if chars and isinstance(chars[0], dict) else {}
        path_wp = surv.get("path_waypoints") or []
        loco_path = plan.get("locomotion_path") or []
        if region_id and action in LOCOMOTION_ACTIONS:
            if len(path_wp) < 2 and len(loco_path) < 2:
                s_errors.append(f"Cena {idx + 1}: locomoção '{action}' sem caminho real (len < 2).")

        # 5) Travessia de janela de fuga requer `outside_zone` real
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
                "region_id": region_id,
                "action_effective": action,
                "use_cell": plan.get("use_cell"),
                "path_len": max(len(path_wp), len(loco_path)),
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
    """Valida `*.anchor_meta.json` pós-render: `erro_px <= 4.0` e proporção `72%–80%` da porta."""
    issues: List[str] = []
    scene_checks: List[Dict[str, Any]] = []
    max_seen_err = 0.0
    render_times: List[float] = []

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
