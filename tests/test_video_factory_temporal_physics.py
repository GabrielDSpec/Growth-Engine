"""Testes de regressão da física temporal e encenação (Sprint 2.5 — motor genérico)."""

from __future__ import annotations

import json
import math
import os
import tempfile
import unittest

from blender_studio import iso_math
from core.video_factory.pz_anim_catalog import classify_pz_native_anim
from core.video_factory.pz_navgrid import build_navgrid, find_locomotion_path
from core.video_factory.pz_world_region import (
    _ensure_focal_object_in_room,
    _open_window_sprite,
    apply_front_cutaway,
)
from core.video_factory.scene_gates import (
    validate_post_render_anchors,
    validate_pre_render_scenes,
)
from core.video_factory.script_guard import (
    normalize_director_beats,
    synthesize_director_beats,
)


def _mock_sprites() -> dict:
    return {
        "floors_interior_tilesandwood_01_0": {"w": 128, "h": 64, "def": {}},
        "floors_exterior_street_01_16": {"w": 128, "h": 64, "def": {}},
        "walls_exterior_house_01_16": {"w": 128, "h": 256, "def": {"facing": "W"}},
        "walls_exterior_house_01_17": {"w": 128, "h": 256, "def": {"facing": "N"}},
        "fixtures_windows_01_24": {"w": 39, "h": 94, "def": {"facing": "W", "move_type": "Window", "attached": "W"}},
        "fixtures_windows_01_26": {"w": 40, "h": 94, "def": {"facing": "W", "move_type": "Window", "attached": "W"}},
        "fixtures_windows_01_25": {"w": 39, "h": 94, "def": {"facing": "N", "move_type": "Window", "attached": "N"}},
        "fixtures_windows_01_27": {"w": 39, "h": 94, "def": {"facing": "N", "move_type": "Window", "attached": "N"}},
        "fixtures_counters_01_9": {"w": 128, "h": 160, "def": {"facing": "S", "custom_name": "Counter"}},
        "appliances_cooking_01_25": {"w": 64, "h": 96, "def": {"facing": "S", "custom_name": "Microwave"}},
        "carpentry_01_16": {"w": 128, "h": 160, "def": {"custom_name": "Wooden Crate"}},
        "camping_01_4": {"w": 128, "h": 128, "def": {"custom_name": "Campfire"}},
        "fencing_01_8": {"w": 128, "h": 200, "def": {"facing": "W"}},
    }


class TestTemporalPhysicsAndStaging(unittest.TestCase):
    def test_facing_roundtrip_cardinals_and_diagonals(self) -> None:
        deltas = {
            "N": (0, -1),
            "E": (1, 0),
            "S": (0, 1),
            "W": (-1, 0),
            "SE": (1, 1),
            "NW": (-1, -1),
            "NE": (1, -1),
            "SW": (-1, 1),
        }
        for label, (dx, dy) in deltas.items():
            deg = iso_math.facing_deg_between((5, 5), (5 + dx, 5 + dy))
            vx, vy = iso_math.facing_vec_grid(deg)
            norm = math.hypot(dx, dy)
            dot = (vx * dx + vy * dy) / norm
            self.assertGreater(dot, 0.999, f"Direção {label} divergiu: deg={deg}, vec=({vx},{vy})")
            self.assertLessEqual(iso_math.angle_diff_deg(deg, deg + 360.0), 0.01)
        self.assertAlmostEqual(iso_math.angle_diff_deg(170.0, -170.0), 20.0, places=2)

    def test_anim_catalog_bans_seated_look_and_eating_zombie(self) -> None:
        self.assertIsNone(classify_pz_native_anim("Bob_LookLeft.x", is_zombie_dir=False))
        self.assertIsNone(classify_pz_native_anim("Bob_LookRight.x", is_zombie_dir=False))
        self.assertIsNone(classify_pz_native_anim("Bob_SitGround_Idle.X", is_zombie_dir=False))
        self.assertIsNone(classify_pz_native_anim("Bob_IdleDriving.X", is_zombie_dir=False))
        self.assertEqual(classify_pz_native_anim("Bob_IdleExt01.X", is_zombie_dir=False), "look_around")
        self.assertEqual(classify_pz_native_anim("Bob_IdleExt03.X", is_zombie_dir=False), "look_around")
        self.assertIsNone(classify_pz_native_anim("Zombie_IdleEating.X", is_zombie_dir=True))
        self.assertIsNone(classify_pz_native_anim("Zombie_IdleAgainstWall.X", is_zombie_dir=True))
        self.assertIsNone(classify_pz_native_anim("Zombie_Idle_FloorOnBack.x", is_zombie_dir=True))
        self.assertIsNone(classify_pz_native_anim("Zombie_WalkStumble.X", is_zombie_dir=True))
        self.assertEqual(classify_pz_native_anim("Zombie_Idle.X", is_zombie_dir=True), "zombie_idle")

    def test_beats_preserve_progression_without_clobber(self) -> None:
        sc_win = {
            "headline": "Fuga pela janela",
            "narration": "Quando não houver saída, você precisa pular a janela imediatamente.",
        }
        base_win = {
            "environment": "safehouse_kitchen",
            "character_action": "climb_window_out",
            "character_facing": "window",
            "hazard_state": "fire_small",
            "hand_item": "none",
        }
        synth_win = synthesize_director_beats(base_win, sc_win)
        norm_win = normalize_director_beats(synth_win, base_win, sc_win)
        self.assertEqual(
            [b["action"] for b in norm_win],
            ["climb_window_start", "climb_window", "climb_window_end"],
        )

        sc_water = {
            "headline": "Use a água",
            "narration": "Se tiver garrafa de água, tente jogar água no fogo antes de fugir.",
        }
        base_water = {
            "environment": "hospital_clinic",
            "character_action": "pour_water",
            "character_facing": "focal_object",
            "hazard_state": "fire_small",
            "hand_item": "water_bottle",
        }
        synth_water = synthesize_director_beats(base_water, sc_water, has_approach_path=False)
        norm_water = normalize_director_beats(synth_water, base_water, sc_water)
        self.assertEqual([b["action"] for b in norm_water], ["pour_water", "look_around"])

    def test_open_window_sprite_and_auto_focal_across_biomes(self) -> None:
        sprites = _mock_sprites()
        self.assertEqual(_open_window_sprite("fixtures_windows_01_24", sprites), "fixtures_windows_01_26")
        self.assertEqual(_open_window_sprite("fixtures_windows_01_25", sprites), "fixtures_windows_01_27")
        self.assertEqual(_open_window_sprite("fixtures_windows_01_26", sprites), "fixtures_windows_01_26")

        ws = {}
        # Bioma 1: residencial (microwave sobre balcão livre)
        tiles_res = {
            (x, y): ["floors_interior_tilesandwood_01_0"]
            for x in range(6)
            for y in range(6)
        }
        tiles_res[(2, 1)].append("fixtures_counters_01_9")
        rm_res = {"name": "kitchen", "rects": [[1, 1, 4, 4]]}
        nav_res = build_navgrid(tiles_res, [rm_res], sprites, 6, 6)
        anc_res: dict = {}
        placed_mw = _ensure_focal_object_in_room(
            "microwave", rm_res, 0, "reg:res", tiles_res, anc_res, sprites, nav_res, world_state=ws, is_interior=True
        )
        self.assertEqual(placed_mw, (2, 1))
        self.assertIn("appliances_cooking_01_25", tiles_res[(2, 1)])

        # Bioma 2: loja/supermercado (crates em piso livre)
        tiles_store = {(x, y): ["floors_interior_tilesandwood_01_0"] for x in range(6) for y in range(6)}
        rm_store = {"name": "grocery", "rects": [[1, 1, 4, 4]]}
        nav_store = build_navgrid(tiles_store, [rm_store], sprites, 6, 6)
        anc_store: dict = {}
        placed_cr = _ensure_focal_object_in_room(
            "crates", rm_store, 0, "reg:store", tiles_store, anc_store, sprites, nav_store, world_state=ws, is_interior=True
        )
        self.assertIsNotNone(placed_cr)
        self.assertIn("carpentry_01_16", tiles_store[placed_cr])

    def test_navgrid_blocked_cells_prevent_zombie_collision(self) -> None:
        sprites = _mock_sprites()
        tiles = {(x, y): ["floors_exterior_street_01_16"] for x in range(8) for y in range(8)}
        nav = build_navgrid(tiles, [], sprites, 8, 8)
        prot_path = [(2, 2), (3, 2), (4, 2), (5, 2)]
        corridor = {(x + dx, y + dy) for (x, y) in prot_path for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))}
        z_cells = nav.pick_spawn_cells((2, 2), count=2, blocked_cells=corridor, min_dist=2, rng_seed="street_t")
        for zc in z_cells:
            self.assertNotIn(zc, corridor)
            zp = find_locomotion_path(nav, zc, min_tiles=1, max_tiles=3, blocked_cells=corridor, rng_seed="zp_t")
            for p in zp:
                self.assertNotIn(p, corridor)

    def test_apply_front_cutaway_removes_shell_and_front_fences(self) -> None:
        sprites = _mock_sprites()
        tiles = {(x, y): ["floors_interior_tilesandwood_01_0"] for x in range(10) for y in range(10)}
        tiles[(1, 1)].append("walls_exterior_house_01_17")  # parede traseira N (deve FICAR)
        tiles[(6, 3)].append("walls_exterior_house_01_16")  # parede frontal do mesmo prédio (deve SAIR)
        tiles[(7, 3)].append("walls_exterior_house_01_16")  # casca exterior frontal (deve SAIR)
        tiles[(5, 5)].append("fencing_01_8")  # cerca no cone frontal (deve SAIR)
        rm_focus = {"name": "medical", "orig_idx": 1, "rects": [[1, 1, 3, 3]]}
        rm_adj = {"name": "hall", "orig_idx": 2, "rects": [[4, 1, 3, 4]]}
        res = apply_front_cutaway(tiles, rm_focus, [rm_focus, rm_adj], [[0, 1]], sprites)
        self.assertIn("walls_exterior_house_01_17", res[(1, 1)])
        self.assertNotIn("walls_exterior_house_01_16", res[(6, 3)])
        self.assertNotIn("walls_exterior_house_01_16", res[(7, 3)])
        self.assertNotIn("fencing_01_8", res[(5, 5)])

    def test_temporal_gates_catch_all_six_defects(self) -> None:
        # 1) Esteira protagonista + 2) anim banida + 3) one-shot duplicado
        bad_pre_1 = validate_pre_render_scenes(
            scene_plans=[
                {
                    "theme": "safehouse_kitchen",
                    "room_id": "kitchen_01",
                    "region_id": "reg:1",
                    "action_effective": "run",
                    "locomotion_path": [],
                    "is_interior": True,
                }
            ],
            scenes=[{"director": {"character_action": "run"}}],
            specs=[
                {
                    "render_mode": "process",
                    "fps": 24,
                    "loop_frames": 96,
                    "no_loop": True,
                    "scene_audio_sec": 6.0,
                    "characters": [
                        {
                            "role": "survivor",
                            "cell": [3, 2],
                            "path_waypoints": [],
                            "beats": [
                                {"action": "run", "native_anim_path": "Bob_LookLeft.x"},
                                {"action": "climb_window_out", "native_anim_path": "Bob_ClimbWindow.X"},
                                {"action": "climb_window_out", "native_anim_path": "Bob_ClimbWindow.X"},
                            ],
                        }
                    ],
                }
            ],
        )
        self.assertFalse(bad_pre_1["passed"])
        blob = " | ".join(bad_pre_1["blocking_errors"])
        self.assertIn("sem caminho real", blob)
        self.assertIn("banida", blob)
        self.assertIn("repetido consecutivamente", blob)
        self.assertIn("menor que áudio", blob)

        # 4) Colisão protagonista<->zumbi + 5) facing_deg desalinhado + 6) fogo teleportado
        bad_pre_2 = validate_pre_render_scenes(
            scene_plans=[
                {
                    "theme": "safehouse_kitchen",
                    "room_id": "kitchen_01",
                    "region_id": "reg:1",
                    "action_effective": "pour_water",
                    "use_cell": [3, 2],
                    "focal_object_cell": [2, 2],
                    "character_cell": [3, 2],
                    "character_facing_deg": -20.0,  # esperado +90.0 (erro 110°)
                    "hazard_world_cell": [14, 19],
                    "is_interior": True,
                },
                {
                    "theme": "safehouse_kitchen",
                    "room_id": "kitchen_01",
                    "region_id": "reg:1",
                    "action_effective": "idle_alert",
                    "hazard_world_cell": [15, 15],  # teleportou 4.1 tiles!
                    "is_interior": True,
                },
            ],
            scenes=[
                {"director": {"character_action": "pour_water", "character_facing": "focal_object"}},
                {"director": {"character_action": "idle_alert"}},
            ],
            specs=[
                {
                    "render_mode": "process",
                    "fps": 24,
                    "loop_frames": 96,
                    "characters": [
                        {"role": "survivor", "cell": [3, 2], "facing_deg": -20.0, "path_waypoints": []},
                        {"role": "zombie", "cell": [3, 2], "native_anim_category": "zombie_walk", "path_waypoints": []},
                    ],
                },
                {"render_mode": "process", "fps": 24, "loop_frames": 96, "characters": []},
            ],
        )
        self.assertFalse(bad_pre_2["passed"])
        blob2 = " | ".join(bad_pre_2["blocking_errors"])
        self.assertIn("colisão protagonista↔zumbi", blob2)
        self.assertIn("facing_deg desalinhado", blob2)
        self.assertIn("teleportou", blob2)
        self.assertIn("esteira", blob2)

        # Gate pós-render temporal
        with tempfile.TemporaryDirectory() as tmp:
            clip = os.path.join(tmp, "scene_01.mp4")
            with open(f"{clip}.anchor_meta.json", "w", encoding="utf-8") as fh:
                json.dump(
                    {
                        "atores": [
                            {
                                "nome": "surv",
                                "erro_px": 0.5,
                                "one_shot_repeated": True,
                                "active_actions": ["idle_alert"],
                                "min_foot_z": 0.0,
                                "max_foot_z": 0.5,
                            }
                        ],
                        "door_height_ratio": 0.76,
                        "clip_duration_sec": 3.0,
                        "no_loop": True,
                        "min_actor_zombie_dist_tiles": 0.4,
                    },
                    fh,
                )
            bad_post = validate_post_render_anchors(
                [{"scene_index": 0, "clip_path": clip, "scene_audio_sec": 5.5}]
            )
            self.assertFalse(bad_post["passed"])
            p_blob = " | ".join(bad_post["issues"])
            self.assertIn("one-shot repetida", p_blob)
            self.assertIn("variação vertical", p_blob)
            self.assertIn("colisão pós-render", p_blob)
            self.assertIn("menor que áudio", p_blob)


if __name__ == "__main__":
    unittest.main()
