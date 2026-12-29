"""Testes automatizados do Sprint 2: motor genérico multi-ambiente (Frentes 3, 4, 5, 8 e 9 + zumbis)."""

from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
from typing import Any, Dict, List
from unittest.mock import patch

from core.video_factory import pz_anim_catalog, pz_outfit_catalog, scene_gates, script_guard
from core.video_factory.pz_navgrid import build_navgrid, find_locomotion_path, find_object_use_cell


def _load_iso_math():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, "blender_studio", "iso_math.py")
    spec = importlib.util.spec_from_file_location("test_s2_iso_math", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sprites() -> Dict[str, Dict[str, Any]]:
    return {
        "floors_interior_tilesandwood_01_0": {"w": 126, "h": 64, "offX": 0, "offY": 192, "origW": 128, "origH": 256},
        "blends_natural_01_16": {"w": 126, "h": 64, "offX": 0, "offY": 192, "origW": 128, "origH": 256},
        "blends_street_01_0": {"w": 126, "h": 64, "offX": 0, "offY": 192, "origW": 128, "origH": 256},
        "walls_exterior_house_01_0": {"w": 66, "h": 226, "offX": 0, "offY": 0, "origW": 128, "origH": 256},
        "walls_exterior_house_01_1": {"w": 66, "h": 226, "offX": 60, "offY": 0, "origW": 128, "origH": 256},
        "fixtures_doors_01_0": {"w": 50, "h": 179, "offX": 8, "offY": 44, "origW": 128, "origH": 256, "def": {"attached": "W", "custom_name": "Door"}},
        "fixtures_windows_01_0": {"w": 39, "h": 93, "offX": 14, "offY": 54, "origW": 128, "origH": 256, "def": {"attached": "W", "move_type": "Window", "custom_name": "Window"}},
        "fixtures_counters_01_0": {"w": 80, "h": 120, "offX": 20, "offY": 120, "origW": 128, "origH": 256, "def": {"custom_name": "Counter"}},
        "location_shop_generic_01_1": {"w": 80, "h": 120, "offX": 20, "offY": 120, "origW": 128, "origH": 256, "def": {"custom_name": "Shelf"}},
        "carpentry_01_16": {"w": 80, "h": 120, "offX": 20, "offY": 120, "origW": 128, "origH": 256, "def": {"custom_name": "Crate"}},
    }


def _make_grid_with_wall(room_name: str, obj_sprite: str, obj_cell=(4, 2)):
    sprites = _sprites()
    tiles: Dict[tuple, List[str]] = {}
    for x in range(10):
        for y in range(10):
            tiles[(x, y)] = ["blends_street_01_0" if room_name == "street" else "floors_interior_tilesandwood_01_0"]
    # Parede W em x=5 (separa x<=4 de x>=5), com porta em (5,5) e janela em (5,2)
    for y in range(10):
        tiles[(5, y)].append("walls_exterior_house_01_0")
    tiles[(5, 5)].append("fixtures_doors_01_0")
    tiles[(5, 2)].append("fixtures_windows_01_0")
    if obj_sprite:
        tiles[obj_cell].append(obj_sprite)
    rooms = [] if room_name == "street" else [{"name": room_name, "rects": [[0, 0, 5, 10]]}]
    nav = build_navgrid(tiles, rooms, sprites, 10, 10)
    return nav


class TestSprint2FacingAndNavGrid(unittest.TestCase):
    def test_facing_deg_between_and_shortest_angle(self) -> None:
        iso = _load_iso_math()
        self.assertAlmostEqual(iso.facing_deg_between((2, 2), (2, 1)), 0.0, places=2)      # N
        self.assertAlmostEqual(iso.facing_deg_between((2, 2), (3, 2)), -90.0, places=2)    # E
        self.assertAlmostEqual(iso.facing_deg_between((2, 2), (3, 3)), -135.0, places=2)   # SE
        self.assertAlmostEqual(abs(iso.facing_deg_between((2, 2), (2, 3))), 180.0, places=2)  # S
        self.assertAlmostEqual(iso.facing_deg_between((2, 2), (1, 2)), 90.0, places=2)     # W
        # Menor arco entre +170 e -170 deve andar +20° (não -340°)
        self.assertAlmostEqual(iso.shortest_angle_deg(170.0, -170.0), 190.0, places=2)

    def test_use_cell_and_pathfinding_multi_biome(self) -> None:
        iso = _load_iso_math()
        # 3 ambientes distintos: residencial (kitchen), comercial (grocery), rural (barn)
        cases = (
            ("kitchen", "fixtures_counters_01_0", (3, 1)),
            ("grocery", "location_shop_generic_01_1", (4, 3)),
            ("barn", "carpentry_01_16", (4, 4)),
        )
        for room_name, sprite, obj_cell in cases:
            nav = _make_grid_with_wall(room_name, sprite, obj_cell=obj_cell)
            # Ator dentro do mesmo cômodo em (1, 2) encontra use_cell adjacente válido sem atravessar parede
            use_c = find_object_use_cell(nav, obj_cell, actor_start_cell=(1, 2))
            self.assertIsNotNone(use_c, f"Falha use_cell em {room_name}")
            assert use_c is not None
            self.assertLessEqual(use_c[0], 4)  # nunca atrás da parede x=5
            fdeg = iso.facing_deg_between(use_c, obj_cell)
            self.assertTrue(-180.0 <= fdeg <= 180.0)

            # Caminho de (1, 2) até (7, 2) sem janela precisa contornar pela porta (5, 5)
            path_door = nav.find_path((1, 2), (7, 2), allow_window=False)
            self.assertGreaterEqual(len(path_door), 2)
            self.assertIn((5, 5), path_door)
            # Com allow_window=True pode cruzar pela janela (5, 2) (menor caminho!)
            path_win = nav.find_path((1, 2), (7, 2), allow_window=True)
            self.assertLess(len(path_win), len(path_door))

            # Locomoção real nunca retorna caminho degenerado
            loco = find_locomotion_path(nav, (1, 2), min_tiles=2, max_tiles=4, rng_seed=room_name)
            self.assertGreaterEqual(len(loco), 3)


class TestSprint2SemanticActionsAndAutoBeats(unittest.TestCase):
    def test_anim_catalog_classifies_new_actions(self) -> None:
        self.assertEqual(pz_anim_catalog.classify_pz_native_anim("Bob_IdlePour_Bottle.x"), "pour_water")
        self.assertEqual(pz_anim_catalog.classify_pz_native_anim("Bob_Water_GardenSpray.X"), "extinguish")
        self.assertEqual(pz_anim_catalog.classify_pz_native_anim("Bob_ClimbWindowStart.X"), "climb_window_start")
        self.assertEqual(pz_anim_catalog.classify_pz_native_anim("Bob_ClimbWindowEnd.X"), "climb_window_end")
        self.assertEqual(pz_anim_catalog.classify_pz_native_anim("Bob_IdleExt01.X"), "look_around")
        self.assertEqual(pz_anim_catalog.classify_pz_native_anim("Bob_IdleExt02.X"), "look_around")
        self.assertIsNone(pz_anim_catalog.classify_pz_native_anim("Bob_LookLeft.x"))
        self.assertIsNone(pz_anim_catalog.classify_pz_native_anim("Bob_LookRight.x"))

    def test_semantic_coherence_and_negation_guards(self) -> None:
        # 1) Água positiva -> pour_water + water_bottle (funciona em horta/hospital/residencial)
        act, fac, hi = script_guard.enforce_semantic_item_and_escape_coherence(
            {"headline": "SÓ ÁGUA", "narration": "Tente jogar água com a garrafa para conter o fogo."},
            env="safehouse_kitchen", action="idle_alert", facing="camera_3_4", hand_item="none", hazard="fire_small",
        )
        self.assertEqual((act, fac, hi), ("pour_water", "focal_object", "water_bottle"))

        # 2) Negação de água -> NÃO equipa garrafa nem pour_water
        act, _fac, hi = script_guard.enforce_semantic_item_and_escape_coherence(
            {"headline": "SEM ÁGUA", "narration": "Sem água na garrafa, não dá para conter nada."},
            env="hospital_clinic", action="idle_alert", facing="camera_3_4", hand_item="none", hazard="fire_small",
        )
        self.assertNotEqual(act, "pour_water")
        self.assertNotEqual(hi, "water_bottle")

        # 3) Extintor positivo -> extinguish + extinguisher
        act, fac, hi = script_guard.enforce_semantic_item_and_escape_coherence(
            {"headline": "USE EXTINTOR", "narration": "Apague o incêndio com extintor agora."},
            env="store_supermarket", action="walk", facing="camera_3_4", hand_item="none", hazard="fire_small",
        )
        self.assertEqual((act, fac, hi), ("extinguish", "focal_object", "extinguisher"))

        # 4) Extintor negado + porta bloqueada -> NÃO chama flee_door nem equipa extintor
        act, _fac, hi = script_guard.enforce_semantic_item_and_escape_coherence(
            {"headline": "SEM EXTINTOR", "narration": "Sem extintor, as chamas bloqueiam a porta, abandone a base."},
            env="safehouse_kitchen", action="walk", facing="focal_object", hand_item="extinguisher", hazard="fire_spreading",
        )
        self.assertEqual(hi, "none")
        self.assertEqual(act, "run")

        # 5) Pular pela janela -> climb_window_out (mesmo em house_exterior!)
        act, fac, _hi = script_guard.enforce_semantic_item_and_escape_coherence(
            {"headline": "FUGA", "narration": "A única saída é pular a janela antes da fumaça."},
            env="house_exterior", action="run", facing="camera_3_4", hand_item="none", hazard="fire_small",
        )
        self.assertEqual((act, fac), ("climb_window_out", "window"))

        # 6) Fugir pela porta (quando livre) -> flee_door
        act, fac, _hi = script_guard.enforce_semantic_item_and_escape_coherence(
            {"headline": "SAÍDA", "narration": "Hora de fugir pela porta do celeiro."},
            env="farm_barn", action="walk", facing="camera_3_4", hand_item="none", hazard="none",
        )
        self.assertEqual((act, fac), ("flee_door", "focal_object"))

    def test_auto_beats_and_visual_only_preserves_narration(self) -> None:
        raw_script = {
            "title": "Teste Genérico",
            "scenes": [
                {
                    "id": "1",
                    "headline": "DESPEJE ÁGUA",
                    "narration": "Despeje água com a garrafa no foco de calor do depósito.",
                    "environment": "store_supermarket",
                    "director": {"environment": "store_supermarket", "character_action": "idle_alert", "focal_object": "counter"},
                },
                {
                    "id": "2",
                    "headline": "FUJA PELA PORTA",
                    "narration": "Depois, é só fugir pela porta até a rua.",
                    "environment": "store_supermarket",
                    "director": {"environment": "store_supermarket", "character_action": "walk", "focal_object": "door"},
                },
            ],
        }
        renorm = script_guard.renormalize_script_for_visual_only(raw_script, video_format="short_9_16", template_type="pz_3d_isometric")
        self.assertEqual(renorm["scenes"][0]["narration"], raw_script["scenes"][0]["narration"])
        self.assertEqual(renorm["scenes"][1]["narration"], raw_script["scenes"][1]["narration"])
        self.assertEqual(renorm["scenes"][0]["director"]["character_action"], "pour_water")
        self.assertEqual(renorm["scenes"][1]["director"]["character_action"], "flee_door")
        self.assertGreaterEqual(len(renorm["scenes"][0]["director"].get("beats") or []), 2)
        self.assertGreaterEqual(len(renorm["scenes"][1]["director"].get("beats") or []), 2)


class TestSprint2SceneGatesAndZombies(unittest.TestCase):
    def test_pre_and_post_render_gates(self) -> None:
        plans_ok = [
            {
                "theme": "safehouse_kitchen",
                "region_id": "reg:1",
                "action_effective": "pour_water",
                "use_cell": [2, 2],
                "navgrid_validation": {"actors_reachable": True, "zombies_reachable": True, "orphan_chairs_remaining": 0},
            },
            {
                "theme": "city_street",
                "region_id": "reg:1",
                "action_effective": "run",
                "locomotion_path": [[1, 1], [2, 1], [3, 1]],
                "navgrid_validation": {"actors_reachable": True, "zombies_reachable": True, "orphan_chairs_remaining": 0},
            },
        ]
        pre_ok = scene_gates.validate_pre_render_scenes(plans_ok, [{}, {}], [{}, {}])
        self.assertTrue(pre_ok["passed"], pre_ok)

        # Falha: correr parado (sem locomotion_path) + região divergente
        plans_bad = [
            {"theme": "safehouse_kitchen", "region_id": "reg:1", "action_effective": "run", "locomotion_path": [[2, 2]]},
            {"theme": "city_street", "region_id": "reg:2", "action_effective": "idle_alert"},
        ]
        pre_bad = scene_gates.validate_pre_render_scenes(plans_bad, [{}, {}], [{}, {}])
        self.assertFalse(pre_bad["passed"])
        self.assertGreaterEqual(len(pre_bad["blocking_errors"]), 2)

        with tempfile.TemporaryDirectory() as td:
            clip_ok = os.path.join(td, "s1.mp4")
            clip_bad = os.path.join(td, "s2.mp4")
            with open(f"{clip_ok}.anchor_meta.json", "w", encoding="utf-8") as fh:
                json.dump({"atores": [{"nome": "A", "erro_px": 0.4}], "door_height_ratio": 0.76, "render_time_sec": 12.5}, fh)
            with open(f"{clip_bad}.anchor_meta.json", "w", encoding="utf-8") as fh:
                json.dump({"atores": [{"nome": "B", "erro_px": 18.2}], "door_height_ratio": 0.55, "render_time_sec": 15.0}, fh)
            post_ok = scene_gates.validate_post_render_anchors([{"clip_path": clip_ok, "scene_index": 0, "render_time_sec": 12.5}])
            self.assertTrue(post_ok["passed"])
            post_bad = scene_gates.validate_post_render_anchors([{"clip_path": clip_bad, "scene_index": 1, "render_time_sec": 15.0}])
            self.assertFalse(post_bad["passed"])

    def test_zombie_variety_and_no_beard_on_female_nurse(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            hair_m = os.path.join(td, "hm.x")
            hair_f = os.path.join(td, "hf.x")
            beard_x = os.path.join(td, "b.x")
            for p in (hair_m, hair_f, beard_x):
                open(p, "w", encoding="utf-8").close()

            fake_cat = {
                "zone_mappings": {
                    "hospital_clinic": ["Nurse"],
                    "city_street": ["Generic01", "Generic02"],
                },
                "outfits": {
                    "male": {
                        "Nurse": {"items": []},
                        "Generic01": {"items": []},
                        "Generic02": {"items": []},
                    },
                    "female": {
                        "Nurse": {"items": []},
                    },
                },
                "hair_styles": {
                    "male": [
                        {"name": "Short", "model_path": hair_m, "texture_path": "", "zombie_allowed": True},
                        {"name": "Long", "model_path": hair_f, "texture_path": "", "zombie_allowed": True},
                    ],
                    "female": [
                        {"name": "Ponytail", "model_path": hair_f, "texture_path": "", "zombie_allowed": True},
                    ],
                },
                "beard_styles": [
                    {"name": "Full", "model_path": beard_x, "texture_path": ""},
                ],
            }
            with patch.object(pz_outfit_catalog, "load_pz_outfit_catalog", return_value=fake_cat), \
                 patch.object(pz_outfit_catalog, "build_pz_character_skin", return_value="fake.png"):
                # Nurse nunca deve receber barba (mesmo com gender='male' no catálogo misto!)
                for s_i in range(8):
                    nurse = pz_outfit_catalog.pick_zombie_outfit_for_environment("hospital_clinic", seed_idx=s_i, scene_idx=s_i)
                    self.assertIsNotNone(nurse)
                    self.assertNotIn("beard", nurse["gear"])
                    self.assertEqual(nurse["gender"], "female")

                # Variedade real entre combinações de environment/scene_idx/seed_idx
                seen_combos = set()
                for env in ("city_street", "farm_barn"):
                    for s_i in range(6):
                        z = pz_outfit_catalog.pick_zombie_outfit_for_environment(env, seed_idx=s_i, scene_idx=s_i * 2)
                        seen_combos.add((z["outfit_name"], (z["gear"].get("hair") or {}).get("id"), bool(z["gear"].get("beard"))))
                self.assertGreaterEqual(len(seen_combos), 3)


if __name__ == "__main__":
    unittest.main()
