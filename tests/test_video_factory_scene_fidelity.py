"""Fidelidade ao jogo: travessia da janela, clipes canônicos, fogo no tile do perigo e gates da cena."""

from __future__ import annotations

import json
import math

import pytest

from blender_studio import iso_math
from core.video_factory.blender_renderer import build_window_traversal_waypoints
from core.video_factory.pz_anim_catalog import is_locomotion_variant
from core.video_factory.pz_world_region import fire_surface_for_cell
from core.video_factory.scene_gates import _fire_depth_errors, _traversal_errors, validate_post_render_anchors


def _traversal(inside, outside, step):
    landing = [[outside[0] + step[0] * i, outside[1] + step[1] * i] for i in range(4)]
    return {
        "inside_cell": inside,
        "outside_cell": outside,
        "landing_cells": landing,
        "facing_deg": -90.0,
        "wall_plane": iso_math.wall_plane_between(inside, outside),
    }


@pytest.mark.parametrize(
    "inside,outside,step",
    [([2, 2], [3, 2], (1, 0)), ([2, 2], [2, 3], (0, 1)), ([5, 5], [4, 5], (-1, 0)), ([5, 5], [5, 4], (0, -1))],
)
def test_window_traversal_is_continuous_and_on_the_right_side(inside, outside, step):
    tr = _traversal(inside, outside, step)
    wps, end = build_window_traversal_waypoints(tr, 120)
    plane = tr["wall_plane"]
    assert end == wps[-1]["frame"]
    assert {w["facing_deg"] for w in wps} == {-90.0}
    assert all(math.hypot(b["gx"] - a["gx"], b["gy"] - a["gy"]) > 0 for a, b in zip(wps, wps[1:]))
    assert _traversal_errors({"wall_plane": plane, "path_waypoints": wps}) == []
    # Antes do cruzamento o recuo vence o alcance do braço mais o degrau do tile vizinho da parede
    before = [w for w in wps if w["frame"] <= 14]
    assert all(abs(w["depth_override"] - plane["depth"]) > 1.5 * iso_math.TILE_DEPTH_STEP for w in before)


def test_traversal_gate_catches_spin_pause_wrong_side_and_bad_clip():
    tr = _traversal([2, 2], [3, 2], (1, 0))
    wps, _ = build_window_traversal_waypoints(tr, 120)

    def errors(change=None, beats=(), at=1):
        copy = [dict(w) for w in wps]
        if change:
            copy[at].update(change)
        return " ".join(_traversal_errors({"wall_plane": tr["wall_plane"], "path_waypoints": copy, "beats": list(beats)}))

    assert errors() == ""
    assert "gira" in errors({"facing_deg": 90.0})
    assert "pausa" in errors({"gx": wps[0]["gx"], "gy": wps[0]["gy"]})
    assert "lado errado" in errors({"depth_override": tr["wall_plane"]["depth"] + 1.0}, at=0)
    assert "incompatível" in errors(
        beats=[{"action": "climb_window_start", "facing_deg": -90.0, "native_anim_path": "Bob_ClimbWindow_GrabIn.X"}]
    )


@pytest.mark.parametrize("name", ["Bob_Walk45L", "Bob_Run45R", "Bob_WalkBack", "Bob_SneakWalk", "Bob_ClimbWindow_GrabIn"])
def test_locomotion_variants_are_blocked(name):
    assert is_locomotion_variant(name)


@pytest.mark.parametrize("name", ["Bob_Walk", "Bob_Run", "Bob_ClimbWindowStart", "Bob_ClimbWindowEnd"])
def test_canonical_locomotion_is_allowed(name):
    assert not is_locomotion_variant(name)


def test_fire_burns_in_front_of_props_of_its_own_tile():
    def prop(sprite, layer, sub, **extra):
        return {"gx": 4, "gy": 5, "sprite": sprite, "kind": "furniture", "layer": layer, "sub_order": sub, "depth_bias": 0.0, **extra}

    props = [prop("balcao", 3.0, 0.0), prop("micro", 3.0, 2.0)]
    sprites = {"balcao": {"offY": 130}, "micro": {"offY": 100}}
    depth, height = fire_surface_for_cell(props, [4, 5], sprites)
    assert depth == pytest.approx(iso_math.tile_depth(4, 5, layer=3.0, sub_order=2.0), abs=1e-3)
    assert height > 0
    assert fire_surface_for_cell(props, [9, 9], sprites) is None

    fx = {"fire": True, "focal_gx": 4, "focal_gy": 5, "fire_prop_depth": depth}
    assert _fire_depth_errors({"effects": fx, "diorama_placements": props}) == []
    assert _fire_depth_errors({"effects": {**fx, "fire_prop_depth": depth - 0.5}, "diorama_placements": props})


def test_post_render_gate_rejects_body_scale_change_between_scenes(tmp_path):
    def run(second_scale):
        metas = []
        for i, scale in enumerate((1.2773, second_scale)):
            clip = tmp_path / f"scene_{i}.mp4"
            clip.write_bytes(b"x")
            actor = {"nome": "s", "role": "survivor", "erro_px": 0.0, "world_ground_err_px": 0.0, "character_scale": scale}
            meta = {"atores": [actor], "door_height_ratio": 0.76, "character_target_height": 1.2547}
            (tmp_path / f"scene_{i}.mp4.anchor_meta.json").write_text(json.dumps(meta), encoding="utf-8")
            metas.append({"clip_path": str(clip), "scene_index": i})
        return validate_post_render_anchors(metas)["passed"]

    assert run(1.2773)
    assert not run(1.55)
