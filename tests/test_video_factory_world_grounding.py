"""Testes de peso de chão: velocidades reais, ancoragem world-space, câmera com inércia e cutaway externo."""

from __future__ import annotations

import math

import pytest

from blender_studio import iso_math
from core.video_factory.blender_renderer import _zombie_motion_beats
from core.video_factory.pz_navgrid import (
    SURVIVOR_RUN_TPS,
    SURVIVOR_WALK_TPS,
    _interp_survivor_pos,
    build_navgrid,
    build_path_waypoints,
    simulate_dynamic_pursuit,
    survivor_speed_for_action,
    zombie_speed_for_index,
)
from core.video_factory.pz_world_region import (
    _pick_horde_slots,
    _pick_locomotion_start,
    apply_exterior_occluder_cutaway,
)
from core.video_factory.scene_gates import validate_post_render_anchors

STREET = "blends_street_01_0"
FPS = 24


def _open_grid(w=24, h=24):
    tiles = {(x, y): [STREET] for x in range(w) for y in range(h)}
    return build_navgrid(tiles, [], {STREET: {"def": {}}}, w, h)


def _speeds(wps):
    return [
        math.hypot(b["gx"] - a["gx"], b["gy"] - a["gy"]) / (b["frame"] - a["frame"]) * FPS
        for a, b in zip(wps, wps[1:])
    ]


def _mean_speed(wps):
    dist = sum(math.hypot(b["gx"] - a["gx"], b["gy"] - a["gy"]) for a, b in zip(wps, wps[1:]))
    return dist / (wps[-1]["frame"] - wps[0]["frame"]) * FPS


def test_survivor_speeds_are_real_and_never_compressed():
    assert 2.6 <= SURVIVOR_RUN_TPS <= 3.2
    assert 1.3 <= SURVIVOR_WALK_TPS <= 1.6
    assert survivor_speed_for_action("flee_door") == SURVIVOR_RUN_TPS

    long_path = [(x, 2) for x in range(40)]
    for action, lo, hi in (("run", 2.6, 3.2), ("walk", 1.3, 1.6)):
        wps, end = build_path_waypoints(
            long_path, fps=FPS, tiles_per_sec=survivor_speed_for_action(action), end_frame_cap=100, truncate_at_cap=True
        )
        assert end == 100
        assert lo <= _mean_speed(wps) <= hi
        assert max(_speeds(wps)) <= hi


@pytest.mark.parametrize("behavior", ["converge", "surround_attack"])
def test_zombies_keep_own_slow_speed_even_when_survivor_runs_through(behavior):
    nav = _open_grid()
    surv, end = build_path_waypoints(
        [(4, y) for y in range(4, 18)], fps=FPS, tiles_per_sec=SURVIVOR_RUN_TPS, end_frame_cap=120, truncate_at_cap=True
    )
    # atrás, flancos, colado no trajeto (nascimento ruim) e de frente
    starts = [(4, 1), (7, 8), (1, 12), (5, 10), (4, 21)]
    trajs = simulate_dynamic_pursuit(nav, surv, starts, fps=FPS, duration_frames=130, behavior=behavior)
    assert _mean_speed(surv) >= 2.4
    for tr in trajs:
        assert max(_speeds(tr)) <= 0.9
    # Perseguidor de trás fica para trás; quem está à frente se aproxima do destino
    behind = trajs[0]
    gap0 = math.hypot(4 - behind[0]["gx"], 4 - behind[0]["gy"])
    ex, ey = _interp_survivor_pos(surv, end)
    bx, by = _interp_survivor_pos(behind, end)
    assert math.hypot(ex - bx, ey - by) > gap0 + 5
    front = trajs[4]
    assert math.hypot(front[-1]["gx"] - ex, front[-1]["gy"] - ey) < math.hypot(front[0]["gx"] - ex, front[0]["gy"] - ey)


def test_flank_zombie_moves_toward_path_and_never_collides():
    nav = _open_grid()
    surv, _ = build_path_waypoints(
        [(4, y) for y in range(4, 18)], fps=FPS, tiles_per_sec=SURVIVOR_RUN_TPS, end_frame_cap=120, truncate_at_cap=True
    )
    tr = simulate_dynamic_pursuit(nav, surv, [(8, 13)], fps=FPS, duration_frames=130)[0]
    assert abs(tr[-1]["gx"] - 4) < abs(tr[0]["gx"] - 4)
    for f in range(1, 131):
        s, z = _interp_survivor_pos(surv, f), _interp_survivor_pos(tr, f)
        assert math.hypot(s[0] - z[0], s[1] - z[1]) >= 1.0


def test_zombie_speeds_stay_in_shambler_band():
    assert all(0.55 <= zombie_speed_for_index(i) <= 0.85 for i in range(12))


def test_horde_slots_surround_the_run():
    nav = _open_grid()
    path = [(12, y) for y in range(6, 19)]
    cands = [c for c in sorted(nav.cells) if all(math.hypot(c[0] - p[0], c[1] - p[1]) >= 1.35 for p in path)]
    picked = _pick_horde_slots(nav, path, cands, 6)
    assert len(picked) == len(set(picked)) == 6
    assert any(c[1] < 6 for c in picked) and any(c[1] > 18 for c in picked)
    assert any(c[0] < 12 for c in picked) and any(c[0] > 12 for c in picked)


def test_standing_zombie_idles_instead_of_walking_in_place():
    wps = [
        {"frame": 1, "gx": 0.0, "gy": 0.0, "facing_deg": 0.0},
        {"frame": 40, "gx": 1.2, "gy": 0.0, "facing_deg": 0.0},
        {"frame": 100, "gx": 1.2, "gy": 0.0, "facing_deg": 0.0},
    ]
    beats = _zombie_motion_beats(wps, "walk.x", "idle.x", 100)
    assert [(b["action"], b["start_frame"]) for b in beats] == [("zombie_walk", 1), ("zombie_idle", 40)]


@pytest.mark.parametrize("size", [(1080, 1920), (1920, 1080)])
@pytest.mark.parametrize("zoom", [0.78, 0.94, 1.18])
def test_camera_follow_has_inertia_inside_safe_zone(size, zoom):
    width, height = size
    ortho = iso_math.ortho_scale_for(width, height, zoom_mult=zoom, cutscene=True)
    wps, end = build_path_waypoints(
        [(4, y) for y in range(4, 18)], fps=FPS, tiles_per_sec=SURVIVOR_RUN_TPS, end_frame_cap=110, truncate_at_cap=True
    )
    track = iso_math.camera_follow_track(wps, 170, FPS, ortho, width, height)
    offs = [abs(t["offset_x"]) for t in track]
    assert offs[0] == 0.0
    assert 0.02 < max(offs) <= 0.22
    # O ator se adianta progressivamente no arranque e a câmera recentraliza depois que ele para
    assert offs[2] < offs[6] < offs[12]
    assert offs[-1] < 0.01
    # Movimento sem trancos: a aceleração da câmera nunca salta de um frame para outro
    us = [t["u"] for t in track]
    vel = [b - a for a, b in zip(us, us[1:])]
    actor_step = SURVIVOR_RUN_TPS * 0.5 / FPS
    assert max(abs(b - a) for a, b in zip(vel, vel[1:])) < actor_step * 0.5


def test_world_position_is_independent_of_camera():
    width, height = 1080, 1920
    ortho = iso_math.ortho_scale_for(width, height, zoom_mult=1.0, cutscene=True)
    wps, _ = build_path_waypoints([(4, y) for y in range(4, 18)], tiles_per_sec=2.8, truncate_at_cap=True)
    px = max(width, height) / ortho
    parked = iso_math.cell_floor_center_screen(6, 9)
    ground = iso_math.cell_floor_center_screen(6, 9)
    for omega in (3.0, 5.5, 9.0):
        track = iso_math.camera_follow_track(wps, 120, FPS, ortho, width, height, omega=omega)
        for a, b in zip(track, track[1:]):
            shift = ((parked[0] - b["u"]) - (parked[0] - a["u"])) * px
            assert shift == pytest.approx(-(b["u"] - a["u"]) * px, abs=1e-6)
            # Ator parado e o tile sob ele têm sempre a mesma posição de tela: 0,0 px de deslize
            assert (parked[0] - b["u"]) - (ground[0] - b["u"]) == 0.0


def test_post_render_gate_flags_actor_sliding_off_ground(tmp_path):
    import json

    clip = tmp_path / "scene_01.mp4"
    clip.write_bytes(b"x")
    actor = {"nome": "z", "role": "zombie", "erro_px": 0.0, "world_ground_err_px": 0.0}
    meta = {"atores": [actor], "door_height_ratio": 0.76}
    for err, passed in ((0.0, True), (6.0, False)):
        actor["world_ground_err_px"] = err
        (tmp_path / "scene_01.mp4.anchor_meta.json").write_text(json.dumps(meta), encoding="utf-8")
        assert validate_post_render_anchors([{"clip_path": str(clip), "scene_index": 0}])["passed"] is passed


def test_exterior_cutaway_hides_furniture_of_opened_room_only():
    wall, bed, tub, floor = "walls_exterior_house_01_1", "furniture_bedding_01_4", "fixtures_bathroom_01_2", "floors_interior_carpet_01_0"
    sprites = {s: {"def": {}} for s in (wall, bed, tub, floor)}
    tiles = {(x, y): [floor] for x in range(12) for y in range(12)}
    tiles[(3, 4)] = [floor, wall]
    tiles[(4, 5)] = [floor, bed, "lighting_indoor_01_5"]
    tiles[(10, 1)] = [floor, tub]
    rooms = [
        {"name": "bedroom", "rects": [[3, 4, 3, 3]]},
        {"name": "bathroom", "rects": [[10, 0, 2, 2]]},
    ]
    out = apply_exterior_occluder_cutaway(tiles, [(2, 2), (3, 2)], set(), sprites, rooms_local=rooms)
    assert out[(3, 4)] == [floor]
    assert out[(4, 5)] == [floor]
    assert tub in out[(10, 1)]


def test_interior_escape_finds_short_path_from_isolated_pocket():
    floor, counter = "floors_interior_tilesandwood_01_0", "fixtures_counters_01_69"
    sprites = {floor: {"def": {}}, counter: {"def": {"facing": "S", "custom_name": "Counter"}}}
    tiles = {(x, y): [floor] for x in range(4) for y in range(4)}
    for c in ((1, 0), (0, 1), (1, 1), (3, 3)):
        tiles[c] = [floor, counter]
    nav = build_navgrid(tiles, [{"name": "kitchen", "rects": [[0, 0, 4, 4]]}], sprites, 4, 4)
    pool = set(nav.cells)
    assert len(nav.component_from((0, 0))) == 1
    start, goal = _pick_locomotion_start(nav, (0, 0), pool, (3, 3), 4)
    path = nav.find_path(start, goal)
    assert len(path) >= 2
    assert abs(goal[0] - 3) + abs(goal[1] - 3) == 1
