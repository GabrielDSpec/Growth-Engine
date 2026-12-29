"""Testes unitários e de integração do Sprint 2.7 (orientação direcional, sombra radial PZ, água/vapor, cutaway externo e perseguição dinâmica)."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


class TestSprint27DirectionalProps(unittest.TestCase):
    def test_cardinal_facing_toward_all_4_dirs(self):
        from core.video_factory.pz_world_region import _cardinal_facing_toward

        self.assertEqual(_cardinal_facing_toward((2, 2), (3, 2)), "E")
        self.assertEqual(_cardinal_facing_toward((2, 2), (1, 2)), "W")
        self.assertEqual(_cardinal_facing_toward((2, 2), (2, 3)), "S")
        self.assertEqual(_cardinal_facing_toward((2, 2), (2, 1)), "N")

    def test_pick_directional_sprite_works_generically(self):
        from core.video_factory.pz_world_region import _pick_directional_sprite

        sprites = {
            "appliances_cooking_01_24": {"def": {"facing": "E", "custom_name": "Microwave", "group_name": "White"}},
            "appliances_cooking_01_25": {"def": {"facing": "S", "custom_name": "Microwave", "group_name": "White"}},
            "appliances_cooking_01_26": {"def": {"facing": "W", "custom_name": "Microwave", "group_name": "White"}},
            "appliances_cooking_01_27": {"def": {"facing": "N", "custom_name": "Microwave", "group_name": "White"}},
            "location_hospitality_01_10": {"def": {"facing": "S", "custom_name": "Monitor", "group_name": "Clinic"}},
            "location_hospitality_01_11": {"def": {"facing": "E", "custom_name": "Monitor", "group_name": "Clinic"}},
        }
        self.assertEqual(_pick_directional_sprite("appliances_cooking_01_25", "E", sprites), "appliances_cooking_01_24")
        self.assertEqual(_pick_directional_sprite("appliances_cooking_01_25", "N", sprites), "appliances_cooking_01_27")
        self.assertEqual(_pick_directional_sprite("location_hospitality_01_10", "E", sprites), "location_hospitality_01_11")

    def test_relocates_unreachable_corner_microwave_to_straight_counter(self):
        from core.video_factory.pz_navgrid import build_navgrid
        from core.video_factory.pz_world_region import _ensure_focal_object_in_room

        sprites = {
            "floors_interior_tilesandwood_01_0": {"def": {}},
            "fixtures_counters_01_68": {"def": {"facing": "S", "is_corner": True, "custom_name": "Counter"}},
            "fixtures_counters_01_69": {"def": {"facing": "S", "is_corner": False, "custom_name": "Counter"}},
            "fixtures_counters_01_67": {"def": {"facing": "E", "is_corner": False, "custom_name": "Counter"}},
            "appliances_cooking_01_24": {"def": {"facing": "E", "custom_name": "Microwave", "group_name": "White"}},
            "appliances_cooking_01_25": {"def": {"facing": "S", "custom_name": "Microwave", "group_name": "White"}},
            "appliances_cooking_01_26": {"def": {"facing": "W", "custom_name": "Microwave", "group_name": "White"}},
            "appliances_cooking_01_27": {"def": {"facing": "N", "custom_name": "Microwave", "group_name": "White"}},
        }
        # Cozinha em L: quina (0,0) cercada por balcões (1,0) e (0,1); balcão (1,0) abre para o Sul (1,1)
        tiles = {
            (0, 0): ["floors_interior_tilesandwood_01_0", "fixtures_counters_01_68", "appliances_cooking_01_27"],
            (1, 0): ["floors_interior_tilesandwood_01_0", "fixtures_counters_01_69"],
            (0, 1): ["floors_interior_tilesandwood_01_0", "fixtures_counters_01_67"],
            (1, 1): ["floors_interior_tilesandwood_01_0"],
            (2, 1): ["floors_interior_tilesandwood_01_0"],
            (2, 0): ["floors_interior_tilesandwood_01_0"],
        }
        rooms = [{"name": "kitchen", "orig_idx": 0, "rects": [[0, 0, 3, 2]]}]
        nav = build_navgrid(tiles, rooms, sprites, 3, 2)
        focus_anchors = {"microwave": [0, 0]}
        ws = {}
        new_c = _ensure_focal_object_in_room(
            focal_key="microwave",
            focus_room=rooms[0],
            focus_room_idx=0,
            region_id="test_r",
            tiles_full=tiles,
            focus_anchors=focus_anchors,
            sprites=sprites,
            nav=nav,
            world_state=ws,
            is_interior=True,
        )
        self.assertEqual(new_c, (1, 0))
        self.assertEqual(focus_anchors["microwave"], [1, 0])
        self.assertNotIn("appliances_cooking_01_27", tiles[(0, 0)])
        self.assertIn("appliances_cooking_01_25", tiles[(1, 0)])  # facing='S' para (1,1)
        self.assertEqual(ws["injected_focal_objects"]["test_r:0:microwave"]["removed_from"], [0, 0])


class TestSprint27ShadowAndWaterFX(unittest.TestCase):
    def test_render_diorama_uses_pz_radial_shadow_and_water_fx(self):
        src = (REPO_ROOT / "blender_studio" / "render_diorama.py").read_text(encoding="utf-8")
        self.assertRegex(src, r'SCRIPT_VERSION = "5\.[1-9]\d*"')
        self.assertIn("QUADRATIC_SPHERE", src)
        self.assertIn("opacity=0.42", src)
        self.assertNotIn("PZCastShadowDir", src)
        self.assertIn("def _build_water_pour_fx(", src)
        self.assertIn("PZWaterPourMat", src)
        self.assertIn("PZSteamMat", src)


class TestSprint27StepInAndPreGate(unittest.TestCase):
    def test_interact_step_in_passes_pre_render_gate_hospital_biome(self):
        from core.video_factory.scene_gates import validate_pre_render_scenes

        # Bioma hospitalar: ator dá step-in 0.28 tile em direção ao balcão/focal
        plan = {
            "room_id": "hosp_01",
            "theme": "hospital_clinic",
            "focal_object_cell": [2, 2],
            "character_cell": [2.0, 2.72],
            "interact_step_in": 0.28,
            "character_facing_deg": 0.0,
        }
        scene = {
            "id": "s1",
            "environment": "hospital_clinic",
            "director": {"character_action": "loot_mid", "character_facing": "focal_object"},
        }
        spec = {
            "duration_frames": 96,
            "focal_object_cell": [2, 2],
            "characters": [
                {
                    "role": "survivor",
                    "cell": [2.0, 2.72],
                    "facing_deg": 0.0,
                    "beats": [{"start_frame": 1, "action": "loot_mid"}],
                }
            ],
        }
        res = validate_pre_render_scenes([plan], [scene], [spec])
        self.assertTrue(res["passed"], res.get("blocking_errors"))
        self.assertLessEqual(abs(2.72 - 3.0), 0.5)


class TestSprint27ExteriorCutaway(unittest.TestCase):
    def test_strips_l_corner_occluders_and_preserves_escape_window(self):
        from core.video_factory.pz_world_region import apply_exterior_occluder_cutaway

        sprites = {
            "walls_exterior_house_04_12": {"def": {}},
            "fixtures_windows_01_48": {"def": {}},
            "walls_interior_house_01_49": {"def": {}},
            "walls_decoration_02_66": {"def": {}},
            "blends_natural_01_16": {"def": {}},
        }
        tiles = {
            (3, 2): ["blends_natural_01_16", "walls_exterior_house_04_12", "fixtures_windows_01_48"],
            (3, 4): ["blends_natural_01_16", "walls_interior_house_01_49", "walls_decoration_02_66"],
            (4, 4): ["blends_natural_01_16", "walls_interior_house_01_49"],
            (5, 4): ["blends_natural_01_16", "walls_interior_house_01_49"],
            (5, 5): ["blends_natural_01_16", "walls_interior_house_01_49"],
        }
        actor_path = [(2, 2), (3, 2), (4, 2), (5, 2), (6, 2)]
        out = apply_exterior_occluder_cutaway(tiles, actor_path, {(2, 2), (3, 2)}, sprites)
        # Janela de fuga protegida
        self.assertIn("walls_exterior_house_04_12", out[(3, 2)])
        self.assertIn("fixtures_windows_01_48", out[(3, 2)])
        # Quina em L oclusora removida mantendo grama/chão intactos
        self.assertNotIn("walls_interior_house_01_49", out[(3, 4)])
        self.assertNotIn("walls_decoration_02_66", out[(3, 4)])
        self.assertIn("blends_natural_01_16", out[(3, 4)])
        self.assertNotIn("walls_interior_house_01_49", out[(4, 4)])
        self.assertNotIn("walls_interior_house_01_49", out[(5, 4)])


class TestSprint27DynamicPursuit(unittest.TestCase):
    def _build_open_grid(self, w: int = 12, h: int = 12, floor_sp: str = "blends_street_01_0"):
        from core.video_factory.pz_navgrid import build_navgrid

        sprites = {floor_sp: {"def": {}}}
        tiles = {(x, y): [floor_sp] for x in range(w) for y in range(h)}
        return build_navgrid(tiles, [], sprites, w, h)

    def test_pursuit_tracks_90deg_turn_in_urban_street_converge(self):
        from core.video_factory.pz_navgrid import simulate_dynamic_pursuit

        nav = self._build_open_grid(12, 12, "blends_street_01_0")
        # Protagonista corre para Leste e faz curva de 90° para o Sul
        surv_wps = [
            {"frame": 1, "gx": 3.0, "gy": 2.0},
            {"frame": 48, "gx": 7.0, "gy": 2.0},
            {"frame": 120, "gx": 7.0, "gy": 8.0},
        ]
        z_starts = [(1, 2), (9, 2), (7, 0)]
        trajs = simulate_dynamic_pursuit(
            nav, surv_wps, z_starts, fps=24, duration_frames=120, dt_sec=0.5, behavior="converge"
        )
        self.assertEqual(len(trajs), 3)
        for tr in trajs:
            self.assertGreaterEqual(len(tr), 4)
            # Distância até o alvo final deve diminuir claramente comparado ao início
            d_init = math.hypot(tr[0]["gx"] - 7.0, tr[0]["gy"] - 8.0)
            d_end = math.hypot(tr[-1]["gx"] - 7.0, tr[-1]["gy"] - 8.0)
            self.assertLess(d_end, d_init)
            # Nunca viola distância mínima de segurança em converge (0.85)
            for wp in tr:
                f = wp["frame"]
                # Interpola survivor
                if f <= 48:
                    t = (f - 1) / 47.0
                    sx, sy = 3.0 + 4.0 * t, 2.0
                else:
                    t = (f - 48) / 72.0
                    sx, sy = 7.0, 2.0 + 6.0 * t
                self.assertGreaterEqual(math.hypot(wp["gx"] - sx, wp["gy"] - sy), 0.84)

    def test_pursuit_surround_attack_in_farm_biome(self):
        from core.video_factory.pz_navgrid import simulate_dynamic_pursuit

        nav = self._build_open_grid(10, 10, "blends_natural_01_16")
        surv_wps = [
            {"frame": 1, "gx": 5.0, "gy": 5.0},
            {"frame": 96, "gx": 5.0, "gy": 5.0},
        ]
        trajs = simulate_dynamic_pursuit(
            nav, surv_wps, [(1, 5), (9, 5)], fps=24, duration_frames=96, dt_sec=0.5, behavior="surround_attack"
        )
        for tr in trajs:
            self.assertLess(
                math.hypot(tr[-1]["gx"] - 5.0, tr[-1]["gy"] - 5.0),
                math.hypot(tr[0]["gx"] - 5.0, tr[0]["gy"] - 5.0),
            )
            for wp in tr:
                self.assertGreaterEqual(math.hypot(wp["gx"] - 5.0, wp["gy"] - 5.0), 0.61)

    def test_pursuit_head_on_never_collides_on_any_integer_frame(self):
        from core.video_factory.pz_navgrid import _interp_survivor_pos, simulate_dynamic_pursuit

        nav = self._build_open_grid(12, 12, "blends_street_01_0")
        surv_wps = [
            {"frame": 1, "gx": 5.0, "gy": 2.0},
            {"frame": 90, "gx": 5.0, "gy": 8.0},
        ]
        trajs = simulate_dynamic_pursuit(
            nav, surv_wps, [(5, 10)], fps=24, duration_frames=120, dt_sec=0.25, behavior="converge"
        )
        tr = trajs[0]
        for f in range(1, 121):
            sx, sy = _interp_survivor_pos(surv_wps, float(f))
            zx, zy = _interp_survivor_pos(tr, float(f))
            self.assertGreaterEqual(math.hypot(sx - zx, sy - zy), 0.85, f"colisão head-on no frame {f}")

    def test_pursuit_exterior_zombie_never_enters_interior_room(self):
        from core.video_factory.pz_navgrid import build_navgrid, simulate_dynamic_pursuit

        sprites = {
            "blends_natural_01_16": {"def": {}},
            "floors_interior_tilesandwood_01_0": {"def": {}},
        }
        tiles = {}
        for x in range(8):
            for y in range(6):
                is_int = (2 <= x <= 4 and 1 <= y <= 3)
                tiles[(x, y)] = ["floors_interior_tilesandwood_01_0"] if is_int else ["blends_natural_01_16"]
        rooms = [{"name": "bedroom", "orig_idx": 0, "rects": [[2, 1, 3, 3]]}]
        nav = build_navgrid(tiles, rooms, sprites, 8, 6)
        surv_wps = [
            {"frame": 1, "gx": 5.0, "gy": 2.0},
            {"frame": 48, "gx": 5.0, "gy": 4.0},
        ]
        trajs = simulate_dynamic_pursuit(
            nav,
            surv_wps,
            [(5, 1)],
            fps=24,
            duration_frames=72,
            dt_sec=0.25,
            behavior="converge",
            zone_whitelist=("exterior", "street"),
        )
        for wp in trajs[0]:
            c = (int(round(wp["gx"])), int(round(wp["gy"])))
            self.assertIn(nav.zone_of(c), ("exterior", "street"), f"zumbi invadiu interior em {c} ({wp})")


if __name__ == "__main__":
    unittest.main()
