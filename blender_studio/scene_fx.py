"""Contrato genérico dos efeitos visuais de cena (`scene_fx`), sem dependência do Blender.

Cada efeito é um dicionário com `type`, `cell`, janela de quadros e intensidade. Qualquer cena, de
qualquer bioma, pode combinar os oito tipos; os campos antigos de `effects` são convertidos aqui.
"""

from typing import Any, Dict, List, Optional, Sequence

SCENE_FX_TYPES = (
    "fire",
    "sparks",
    "smoke",
    "water_stream",
    "muzzle_flash",
    "blood_splat",
    "dust_puff",
    "rain",
)

_FX_ALIASES = {
    "fogo": "fire", "flames": "fire", "chamas": "fire",
    "faiscas": "sparks", "spark": "sparks", "electric_sparks": "sparks",
    "fumaca": "smoke", "steam": "smoke", "smoke_only": "smoke",
    "agua": "water_stream", "water": "water_stream", "pour_water": "water_stream",
    "disparo": "muzzle_flash", "gunshot": "muzzle_flash", "shot": "muzzle_flash",
    "sangue": "blood_splat", "blood": "blood_splat",
    "poeira": "dust_puff", "dust": "dust_puff",
    "chuva": "rain", "rain_day": "rain", "rain_night": "rain",
}

# Efeitos intrínsecos da própria ação (o tiro sempre tem clarão; cavar sempre levanta poeira).
_FX_BY_ACTION = {
    "firearm_shoot": "muzzle_flash",
    "farm_dig": "dust_puff",
    "chop_tree": "dust_puff",
    "carpentry_build": "dust_puff",
}

MAX_SCENE_FX = 8


def normalize_fx_type(raw: Any) -> str:
    """Nome canônico do efeito, ou `""` quando desconhecido."""
    key = str(raw or "").strip().lower().replace(" ", "_").replace("-", "_")
    key = _FX_ALIASES.get(key, key)
    return key if key in SCENE_FX_TYPES else ""


def _cell(raw: Any, fallback: Sequence[float]) -> List[float]:
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        try:
            return [float(raw[0]), float(raw[1])]
        except (TypeError, ValueError):
            pass
    return [float(fallback[0]), float(fallback[1])]


def _num(raw: Any, default: float) -> float:
    try:
        return float(raw) if raw is not None else float(default)
    except (TypeError, ValueError):
        return float(default)


def normalize_scene_fx(
    raw_list: Any,
    duration_frames: int,
    default_cell: Sequence[float] = (2.0, 2.0),
) -> List[Dict[str, Any]]:
    """Valida e completa a lista `scene_fx` (aceita nomes simples ou dicionários)."""
    dur = max(1, int(duration_frames))
    items = raw_list if isinstance(raw_list, (list, tuple)) else ([raw_list] if raw_list else [])
    out: List[Dict[str, Any]] = []
    for idx, raw in enumerate(items):
        entry = raw if isinstance(raw, dict) else {"type": raw}
        kind = normalize_fx_type(entry.get("type"))
        if not kind:
            continue
        cell = _cell(entry.get("cell"), default_cell)
        # `at` (0..1) é o mesmo relógio relativo usado nos beats do roteiro
        start = entry.get("start_frame")
        if start is None:
            start = 1 + round(max(0.0, min(0.95, _num(entry.get("at"), 0.0))) * (dur - 1))
        sf = max(1, min(dur, int(_num(start, 1))))
        ef = max(sf, min(dur, int(_num(entry.get("end_frame"), dur))))
        fx: Dict[str, Any] = {
            "type": kind,
            "cell": cell,
            "target_cell": _cell(entry.get("target_cell"), cell),
            "start_frame": sf,
            "end_frame": ef,
            "intensity": max(0.2, min(2.0, _num(entry.get("intensity"), 1.0))),
            "facing_deg": _num(entry.get("facing_deg"), 0.0),
            "seed": int(_num(entry.get("seed"), 101 + idx * 17)),
        }
        if isinstance(entry.get("params"), dict):
            fx["params"] = dict(entry["params"])
        out.append(fx)
        if len(out) >= MAX_SCENE_FX:
            break
    return out


def fx_from_beats(beats: Any, cell: Sequence[float], duration_frames: int) -> List[Dict[str, Any]]:
    """Efeitos que decorrem diretamente das ações encenadas (tiro, escavação, corte, carpintaria)."""
    valid = [b for b in (beats or ()) if isinstance(b, dict)]
    out: List[Dict[str, Any]] = []
    for i, beat in enumerate(valid):
        kind = _FX_BY_ACTION.get(str(beat.get("action") or "").strip().lower())
        if not kind:
            continue
        nxt = valid[i + 1].get("start_frame") if i + 1 < len(valid) else None
        out.append(
            {
                "type": kind,
                "cell": [float(cell[0]), float(cell[1])],
                "start_frame": int(beat.get("start_frame") or 1),
                "end_frame": int(nxt) - 1 if nxt else int(duration_frames),
                "facing_deg": float(beat.get("facing_deg") or 0.0),
            }
        )
    return out


def collect_scene_fx(spec: Dict[str, Any], duration_frames: int) -> List[Dict[str, Any]]:
    """Unifica os efeitos antigos (`effects.*`) e os declarados em `scene_fx` em uma única lista."""
    effects = spec.get("effects") if isinstance(spec.get("effects"), dict) else {}
    chars = [c for c in (spec.get("characters") or ()) if isinstance(c, dict)]
    lead: Dict[str, Any] = chars[0] if chars else {}
    lead_cell = _cell(lead.get("cell"), _cell(spec.get("character_cell"), (2, 2)))
    focal = [_num(effects.get("focal_gx"), 1.0), _num(effects.get("focal_gy"), 0.0)]
    dur = max(1, int(duration_frames))

    legacy: List[Dict[str, Any]] = []
    hazard = str(effects.get("hazard_state") or "none").strip().lower()
    timeline: Optional[list] = effects.get("hazard_timeline") or None
    only_sparks = hazard == "sparks" and (
        not timeline or all(str(h.get("hazard") or "none").lower() in ("none", "sparks", "smoke_only") for h in timeline)
    )
    if only_sparks:
        legacy.append({"type": "sparks", "cell": focal})
    elif effects.get("fire") or timeline:
        legacy.append(
            {
                "type": "fire",
                "cell": focal,
                "intensity": effects.get("fire_intensity") or 1.0,
                "params": {
                    "sprite_paths": effects.get("fire_sprite_paths") or [],
                    "anchor_type": str(effects.get("fire_anchor_type") or "countertop"),
                    "hazard_timeline": timeline,
                    "window_edge": str(effects.get("fire_window_edge") or "N"),
                    "wall_depth": effects.get("fire_wall_depth"),
                    "prop_depth": effects.get("fire_prop_depth"),
                    "cover_height": effects.get("fire_cover_height"),
                },
            }
        )
    elif hazard == "smoke_only":
        legacy.append({"type": "smoke", "cell": focal})

    pour = effects.get("pour_water_fx") if isinstance(effects.get("pour_water_fx"), dict) else None
    if pour is None:
        for beat in lead.get("beats") or ():
            if isinstance(beat, dict) and str(beat.get("action") or "").lower() == "pour_water":
                start = int(beat.get("start_frame") or 1)
                pour = {
                    "start_frame": start,
                    "end_frame": min(dur, max(start + 24, int(dur * 0.72))),
                    "actor_cell": lead_cell,
                    "target_cell": spec.get("focal_object_cell") or focal,
                }
                break
    if pour is not None:
        legacy.append(
            {
                "type": "water_stream",
                "cell": pour.get("actor_cell") or lead_cell,
                "target_cell": pour.get("target_cell") or focal,
                "start_frame": pour.get("start_frame") or 1,
                "end_frame": pour.get("end_frame") or dur,
            }
        )
    if effects.get("rain"):
        legacy.append({"type": "rain", "cell": lead_cell})

    declared = normalize_scene_fx(spec.get("scene_fx"), dur, default_cell=lead_cell)
    base = normalize_scene_fx(legacy, dur, default_cell=lead_cell)
    # Fogo e chuva já montados pelo cenário não são duplicados pela lista declarada
    taken = {fx["type"] for fx in base if fx["type"] in ("fire", "rain", "water_stream", "sparks")}
    return (base + [fx for fx in declared if fx["type"] not in taken])[:MAX_SCENE_FX]
