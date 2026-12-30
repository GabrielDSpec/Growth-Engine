"""Testes unitários e de integração do Sprint 2.6 (iluminação unlit, casas isoladas, profundidade 2.5D, camera follow e horda)."""

from __future__ import annotations

import ast
import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _load_compute_tile_light_rgb():
    """Carrega apenas a função pura `_compute_tile_light_rgb` de `render_diorama.py` sem importar `bpy`."""
    src_path = REPO_ROOT / "blender_studio" / "render_diorama.py"
    tree = ast.parse(src_path.read_text(encoding="utf-8"), filename=str(src_path))
    fn_node = None
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "_compute_tile_light_rgb":
            fn_node = node
            break
    assert fn_node is not None, "_compute_tile_light_rgb não encontrada em render_diorama.py"
    mod = ast.Module(body=[fn_node], type_ignores=[])
    ns: Dict[str, Any] = {"math": math}
    exec(compile(mod, str(src_path), "exec"), ns)
    return ns["_compute_tile_light_rgb"]


class TestSprint26UnlitLighting(unittest.TestCase):
    def setUp(self):
        self.fn = _load_compute_tile_light_rgb()

    def test_interior_active_independent_of_night(self):
        day = self.fn("interior_active", time_of_day="day", power_out=False)
        night = self.fn("interior_active", time_of_day="night", power_out=False)
        self.assertEqual(day, night)
        self.assertAlmostEqual(night[0], 0.94, places=2)
        self.assertAlmostEqual(night[1], 0.91, places=2)
        self.assertAlmostEqual(night[2], 0.85, places=2)

    def test_interior_active_darkens_when_power_out(self):
        normal = self.fn("interior_active", time_of_day="night", power_out=False)
        outage = self.fn("interior_active", time_of_day="night", power_out=True)
        self.assertLess(outage[0], normal[0] * 0.45)

    def test_interior_other_fog_of_war(self):
        other = self.fn("interior_other", time_of_day="night", power_out=False)
        other_out = self.fn("interior_other", time_of_day="night", power_out=True)
        self.assertAlmostEqual(other[0], 0.42, places=2)
        self.assertLess(other_out[0], other[0])

    def test_exterior_follows_time_of_day(self):
        day = self.fn("exterior", time_of_day="day")
        dusk = self.fn("dusk" and "street", time_of_day="dusk")
        night = self.fn("street", time_of_day="night")
        self.assertGreater(day[0], dusk[0])
        self.assertGreater(dusk[0], night[0])

    def test_fire_glow_contained_to_same_zone(self):
        base_int = self.fn("interior_active", time_of_day="night")
        lit_int = self.fn(
            "interior_active",
            time_of_day="night",
            gx=2,
            gy=2,
            fire_xy=(2, 2),
            fire_zone="interior_active",
            fire_intensity=1.0,
        )
        base_ext = self.fn("exterior", time_of_day="night")
        leak_ext = self.fn(
            "exterior",
            time_of_day="night",
            gx=2,
            gy=2,
            fire_xy=(2, 2),
            fire_zone="interior_active",
            fire_intensity=1.0,
        )
        self.assertGreater(lit_int[0], base_int[0])
        self.assertEqual(base_ext, leak_ext)


class TestSprint26AntiDuplex(unittest.TestCase):
    def _make_region(self, kitchens: int, esc_out=(16, 16), buildings=None):
        rooms = [{"name": "kitchen"} for _ in range(kitchens)]
        rooms.append({"name": "livingroom"})
        if buildings is None:
            buildings = [list(range(len(rooms)))]
        return {
            "coverage": 1.0,
            "size": 32,
            "rooms": rooms,
            "buildings": buildings,
            "features": {
                "street_cells": 140,
                "yard_cells": 260,
                "room_names": ["kitchen", "livingroom"],
                "escape_windows": [
                    {
                        "room_idx": 0,
                        "side": "front",
                        "outside_zone": "exterior",
                        "inside_cell": [esc_out[0], esc_out[1] - 1],
                        "outside_cell": list(esc_out),
                    }
                ],
                "rooms_info": [
                    {
                        "room_idx": 0,
                        "name": "kitchen",
                        "anchors": {"counter": [[1, 1]], "microwave": [[1, 1]]},
                    }
                ],
            },
        }

    def test_rejects_duplex_building(self):
        from core.video_factory.pz_map_prefabs import _score_residential_region

        ok, score = _score_residential_region(self._make_region(kitchens=2))
        self.assertFalse(ok)
        self.assertEqual(score, 0)

    def test_rejects_small_margin_escape_window(self):
        from core.video_factory.pz_map_prefabs import _score_residential_region

        ok, score = _score_residential_region(self._make_region(kitchens=1, esc_out=(16, 28)))
        self.assertFalse(ok)
        self.assertEqual(score, 0)

    def test_accepts_isolated_single_family_house(self):
        from core.video_factory.pz_map_prefabs import _score_residential_region

        ok, score = _score_residential_region(self._make_region(kitchens=1, esc_out=(16, 16)))
        self.assertTrue(ok)
        self.assertGreaterEqual(score, 100)


class TestSprint26AnimCatalog(unittest.TestCase):
    def test_v14_classifies_combat_react_death_and_idle(self):
        from core.video_factory.pz_anim_catalog import CATALOG_VERSION, classify_pz_native_anim

        self.assertEqual(CATALOG_VERSION, "1.5")
        self.assertEqual(classify_pz_native_anim("Zombie_Bite.X", is_zombie_dir=True), "zombie_bite")
        self.assertEqual(classify_pz_native_anim("Zombie_Bite_Success.X", is_zombie_dir=True), "zombie_bite")
        self.assertEqual(classify_pz_native_anim("Zombie_Lunge.X", is_zombie_dir=True), "zombie_attack")
        self.assertEqual(classify_pz_native_anim("Zombie_Idle.X", is_zombie_dir=True), "zombie_idle")
        self.assertEqual(classify_pz_native_anim("Bob_HitReact_01.X", is_zombie_dir=False), "hit_react")
        self.assertEqual(classify_pz_native_anim("Bob_StaggerBack_3m.X", is_zombie_dir=False), "hit_react")
        self.assertEqual(classify_pz_native_anim("Bob_EndDeath.X", is_zombie_dir=False), "death")
        self.assertIsNone(classify_pz_native_anim("Bob_HitDeath_Walking.X", is_zombie_dir=False))

    def test_director_action_picker_supports_new_categories(self):
        from core.video_factory.blender_renderer import _pick_pz_anim_from_director_action

        with tempfile.TemporaryDirectory() as td:
            paths = {}
            for name in ("bite.x", "lunge.x", "hit.x", "death.x"):
                p = os.path.join(td, name)
                Path(p).write_text("xof", encoding="utf-8")
                paths[name] = p
            cat = {
                "categories": {
                    "zombie_bite": [{"path": paths["bite.x"]}],
                    "zombie_attack": [{"path": paths["lunge.x"]}],
                    "hit_react": [{"path": paths["hit.x"]}],
                    "death": [{"path": paths["death.x"]}],
                }
            }
            self.assertEqual(_pick_pz_anim_from_director_action("zombie", "zombie_bite", cat)["path"], paths["bite.x"])
            self.assertEqual(_pick_pz_anim_from_director_action("zombie", "zombie_attack", cat)["path"], paths["lunge.x"])
            self.assertEqual(_pick_pz_anim_from_director_action("survivor", "hit_react", cat)["path"], paths["hit.x"])
            self.assertEqual(_pick_pz_anim_from_director_action("survivor", "death", cat)["path"], paths["death.x"])


class TestSprint26WindowAndLightZones(unittest.TestCase):
    def test_open_window_sprite_prefers_no_glass_plus6(self):
        from core.video_factory.pz_world_region import _open_window_sprite

        sprites = {
            "fixtures_windows_01_24": {},
            "fixtures_windows_01_26": {},
            "fixtures_windows_01_30": {},
        }
        self.assertEqual(_open_window_sprite("fixtures_windows_01_24", sprites), "fixtures_windows_01_30")

    def test_house_exterior_marks_2x2_behind_escape_window_active(self):
        from core.video_factory.pz_world_region import _build_light_zone_map

        class _FakeNav:
            def __init__(self):
                self.cells = {
                    (5, 4): {"zone": "interior"},
                    (4, 4): {"zone": "interior"},
                    (5, 3): {"zone": "interior"},
                    (4, 3): {"zone": "interior"},
                    (2, 2): {"zone": "interior"},
                    (5, 5): {"zone": "exterior"},
                }

            def zone_of(self, cell):
                return self.cells.get(cell, {}).get("zone", "exterior")

        esc = {"inside_cell": [5, 4], "outside_cell": [5, 5], "edge": "S"}
        active, other = _build_light_zone_map(
            tiles={},
            nav=_FakeNav(),
            focus_room=None,
            is_interior_scene=False,
            chosen_esc=esc,
            has_interior_hazard=True,
        )
        self.assertIn((5, 4), active)
        self.assertIn((4, 3), active)
        self.assertIn((2, 2), other)
        self.assertNotIn((5, 5), active)


class TestSprint26HordeAndGates(unittest.TestCase):
    def test_infer_zombie_behavior_across_biomes(self):
        from core.video_factory.script_guard import infer_zombie_behavior

        s_kitchen = {"environment": "safehouse_kitchen", "narration": "A lata soltou faísca no micro-ondas."}
        self.assertEqual(infer_zombie_behavior(s_kitchen, {}), "ambient")

        s_hospital = {"environment": "hospital_ward", "narration": "A horda ouviu o alarme e começou a cercar o corredor."}
        self.assertEqual(infer_zombie_behavior(s_hospital, {}), "converge")

        s_rural = {"environment": "farm_field", "narration": "Os zumbis te alcançam, mordem e você morre cercado."}
        self.assertEqual(infer_zombie_behavior(s_rural, {}), "surround_attack")

        s_explicit = {"environment": "city_street", "narration": "Rua calma.", "director": {"zombie_behavior": "converge"}}
        self.assertEqual(infer_zombie_behavior(s_explicit, s_explicit["director"]), "converge")

    def test_pre_render_gate_distance_rules(self):
        from core.video_factory.scene_gates import validate_pre_render_scenes

        def _make_inputs(z_behavior: str, z_xy):
            plan = {"room_id": "r1", "theme": "city_street", "zombie_behavior": z_behavior}
            scene = {"id": "s1", "environment": "city_street"}
            spec = {
                "duration_frames": 48,
                "zombie_behavior": z_behavior,
                "characters": [
                    {
                        "role": "survivor",
                        "cell": [4, 4],
                        "path_waypoints": [
                            {"frame": 1, "gx": 4, "gy": 4},
                            {"frame": 48, "gx": 5, "gy": 4},
                        ],
                    },
                    {
                        "role": "zombie",
                        "cell": list(z_xy),
                        "path_waypoints": [
                            {"frame": 1, "gx": z_xy[0], "gy": z_xy[1]},
                            {"frame": 48, "gx": z_xy[0], "gy": z_xy[1]},
                        ],
                    },
                ],
            }
            return [plan], [scene], [spec]

        # Distância ~0.55 em surround_attack é PERMITIDA (>= 0.45)
        r_sa = validate_pre_render_scenes(*_make_inputs("surround_attack", (5.55, 4.0)))
        self.assertTrue(r_sa["passed"], r_sa.get("blocking_errors"))

        # Mesma distância em converge é BLOQUEADA (< 0.75)
        r_cv = validate_pre_render_scenes(*_make_inputs("converge", (5.55, 4.0)))
        self.assertFalse(r_cv["passed"])

    def test_post_render_gate_checks_camera_follow_offset(self):
        from core.video_factory.scene_gates import validate_post_render_anchors

        with tempfile.TemporaryDirectory() as td:
            clip_p = os.path.join(td, "scene_01.mp4")
            Path(clip_p).write_bytes(b"mp4")
            am_p = os.path.join(td, "scene_01.mp4.anchor_meta.json")
            Path(am_p).write_text(
                json.dumps(
                    {
                        "camera_follow_enabled": True,
                        "atores": [
                            {
                                "nome": "Diaz",
                                "role": "survivor",
                                "erro_px": 0.0,
                                "min_foot_z": 0.0,
                                "max_foot_z": 0.01,
                                "max_screen_offset_x": 0.42,
                                "door_ratio": 0.76,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            res = validate_post_render_anchors([{"scene_index": 0, "clip_path": clip_p}])
            self.assertFalse(res["passed"])
            self.assertTrue(any("offset_x=" in e for e in res["issues"]))


class TestSprint26CoverCopy(unittest.TestCase):
    def test_cover_copy_preserves_full_9_word_title_and_no_dangling_number(self):
        from core.video_factory.remotion_renderer import _build_thumbnail_copy

        headline, tag = _build_thumbnail_copy(
            {"title": "O erro de 5 segundos que apaga 6 meses"},
            {"nicho": "Project Zomboid"},
        )
        self.assertEqual(headline, "O ERRO DE 5 SEGUNDOS QUE APAGA 6 MESES")
        self.assertEqual(tag, "PROJECT ZOMBOID")

        # Se passar de 12 palavras / 72 chars e cortar antes de um número solto, remove o número final
        long_h, _ = _build_thumbnail_copy(
            {"title": "Como evitar o erro brutal que destrói completamente toda a sua base em 6 meses seguidos de sobrevivência"},
            {"niche": "Project Zomboid"},
        )
        self.assertFalse(long_h.split()[-1].isdigit())


if __name__ == "__main__":
    unittest.main()
