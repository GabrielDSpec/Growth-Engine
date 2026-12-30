"""Testes unitários do Sprint 1: iso_math, pz_navgrid, regiões reais de chunks, janela dinâmica e móveis."""

from __future__ import annotations

import importlib.util
import os
import unittest
from typing import Any, Dict, List
from unittest.mock import patch

from core.video_factory.pz_navgrid import build_navgrid, classify_wall_edges
from core.video_factory.pz_wall_cutaway import HIDDEN, plan_wall_cutaway
from core.video_factory.pz_world_region import (
    build_plan_from_world_region,
    compute_scene_render_window,
    enforce_furniture_sets,
    select_world_region,
    zoom_for_framing,
)


def _load_iso_math():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, "blender_studio", "iso_math.py")
    spec = importlib.util.spec_from_file_location("test_iso_math", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _synthetic_sprites() -> Dict[str, Dict[str, Any]]:
    return {
        "floors_interior_tilesandwood_01_0": {"w": 126, "h": 64, "offX": 0, "offY": 192, "origW": 128, "origH": 256},
        "blends_natural_01_16": {"w": 126, "h": 64, "offX": 0, "offY": 192, "origW": 128, "origH": 256},
        "blends_street_01_0": {"w": 126, "h": 64, "offX": 0, "offY": 192, "origW": 128, "origH": 256},
        "walls_exterior_house_01_0": {"w": 66, "h": 226, "offX": 0, "offY": 0, "origW": 128, "origH": 256},
        "walls_exterior_house_01_1": {"w": 66, "h": 226, "offX": 60, "offY": 0, "origW": 128, "origH": 256},
        "walls_exterior_house_01_2": {"w": 126, "h": 226, "offX": 0, "offY": 0, "origW": 128, "origH": 256},
        "walls_exterior_house_01_3": {"w": 6, "h": 196, "offX": 60, "offY": 0, "origW": 128, "origH": 256},
        "fixtures_doors_frames_01_3": {"w": 63, "h": 199, "offX": 61, "offY": 27, "origW": 128, "origH": 256},
        "fixtures_doors_01_0": {"w": 50, "h": 179, "offX": 8, "offY": 44, "origW": 128, "origH": 256, "def": {"attached": "W", "custom_name": "Door"}},
        "fixtures_doors_01_1": {"w": 50, "h": 179, "offX": 60, "offY": 44, "origW": 128, "origH": 256, "def": {"attached": "N", "custom_name": "Door"}},
        "fixtures_windows_01_0": {"w": 39, "h": 93, "offX": 14, "offY": 54, "origW": 128, "origH": 256, "def": {"attached": "W", "move_type": "Window", "custom_name": "Window"}},
        "fixtures_windows_01_1": {"w": 39, "h": 93, "offX": 64, "offY": 54, "origW": 128, "origH": 256, "def": {"attached": "N", "move_type": "Window", "custom_name": "Window"}},
        "fixtures_counters_01_0": {"w": 80, "h": 120, "offX": 20, "offY": 120, "origW": 128, "origH": 256, "def": {"custom_name": "Counter"}},
        "appliances_cooking_01_28": {"w": 50, "h": 60, "offX": 30, "offY": 140, "origW": 128, "origH": 256, "def": {"custom_name": "Microwave"}},
        "furniture_seating_indoor_02_5": {"w": 72, "h": 101, "offX": 29, "offY": 142, "origW": 128, "origH": 256, "def": {"facing": "S", "custom_name": "Chair"}},
        "furniture_tables_high_01_0": {"w": 119, "h": 122, "offX": 7, "offY": 133, "origW": 128, "origH": 256, "def": {"facing": "S", "custom_name": "Table"}},
    }


def _synthetic_region_24() -> Dict[str, Any]:
    tiles: Dict[str, List[str]] = {}
    for x in range(24):
        for y in range(24):
            if 18 <= y <= 21:
                tiles[f"{x},{y}"] = ["blends_street_01_0"]
            elif 8 <= x <= 12 and 8 <= y <= 11:
                tiles[f"{x},{y}"] = ["floors_interior_tilesandwood_01_0"]
            elif 13 <= x <= 16 and 8 <= y <= 11:
                tiles[f"{x},{y}"] = ["floors_interior_tilesandwood_01_0"]
            else:
                tiles[f"{x},{y}"] = ["blends_natural_01_16"]

    # Paredes do prédio (cozinha [8..12, 8..11], sala [13..16, 8..11])
    for x in range(8, 17):
        tiles[f"{x},8"].append("walls_exterior_house_01_1")
        tiles[f"{x},12"].append("walls_exterior_house_01_1")
    for y in range(8, 12):
        tiles[f"8,{y}"].append("walls_exterior_house_01_0")
        tiles[f"13,{y}"].append("walls_exterior_house_01_0")
        tiles[f"17,{y}"].append("walls_exterior_house_01_0")

    # Porta cozinha -> sala na parede W de (13, 10)
    tiles["13,10"].append("fixtures_doors_frames_01_3")
    tiles["13,10"].append("fixtures_doors_01_0")
    # Janela frontal da cozinha para o quintal na borda N de (10, 12) = borda S de (10, 11)
    tiles["10,12"].append("fixtures_windows_01_1")
    # Balcão + micro-ondas em (9, 8)
    tiles["9,8"].append("fixtures_counters_01_0")
    tiles["9,8"].append("appliances_cooking_01_28")

    esc_win = {
        "room_idx": 0,
        "room_name": "kitchen",
        "inside_cell": [10, 11],
        "outside_cell": [10, 12],
        "edge": "S",
        "side": "front",
        "outside_zone": "exterior",
    }
    return {
        "id": "reg:synth:res_01",
        "source": "lotpack_region",
        "size": 24,
        "coverage": 1.0,
        "score": 80,
        "rooms": [
            {"name": "kitchen", "orig_idx": 1, "rects": [[8, 8, 5, 4]]},
            {"name": "livingroom", "orig_idx": 2, "rects": [[13, 8, 4, 4]]},
        ],
        "buildings": [[0, 1]],
        "tiles": tiles,
        "features": {
            "room_names": ["kitchen", "livingroom"],
            "rooms_info": [
                {
                    "room_idx": 0,
                    "name": "kitchen",
                    "anchors": {"counter": [9, 8], "microwave": [9, 8], "window": [10, 11]},
                    "windows": [esc_win],
                },
                {
                    "room_idx": 1,
                    "name": "livingroom",
                    "anchors": {},
                    "windows": [],
                },
            ],
            "street_cells": 96,
            "yard_cells": 200,
            "escape_windows": [esc_win],
        },
        "escape_windows": [esc_win],
    }


class TestIsoMath(unittest.TestCase):
    def test_floor_center_and_roundtrip(self) -> None:
        iso = _load_iso_math()
        self.assertEqual(iso.cell_floor_center_screen(0, 0), (0.0, -0.75))
        for gx, gy in [(0, 0), (3, 7), (12, 5), (-2, 4)]:
            sx, sy = iso.tile_screen_xy(gx, gy)
            rx, ry = iso.screen_to_grid(sx, sy)
            self.assertAlmostEqual(rx, gx, places=6)
            self.assertAlmostEqual(ry, gy, places=6)
            fx, fy = iso.cell_floor_center_screen(gx, gy)
            frx, fry = iso.floor_screen_to_grid(fx, fy)
            self.assertAlmostEqual(frx, gx, places=6)
            self.assertAlmostEqual(fry, gy, places=6)

    def test_door_height_ratio_and_clamp(self) -> None:
        iso = _load_iso_math()
        door_sh = iso.door_screen_height_from_meta(199.0)
        ch = iso.character_world_height_for_door(door_sh)
        ratio = iso.door_ratio(ch, door_sh)
        self.assertGreaterEqual(ratio, 0.72)
        self.assertLessEqual(ratio, 0.80)
        self.assertEqual(iso.clamp_character_height(0.5), 1.10)
        self.assertEqual(iso.clamp_character_height(2.5), 1.45)


class TestNavGrid(unittest.TestCase):
    def test_classify_wall_edges_geometry(self) -> None:
        sprites = _synthetic_sprites()
        self.assertEqual(classify_wall_edges("walls_exterior_house_01_0", sprites["walls_exterior_house_01_0"]), {"W"})
        self.assertEqual(classify_wall_edges("walls_exterior_house_01_1", sprites["walls_exterior_house_01_1"]), {"N"})
        self.assertEqual(classify_wall_edges("walls_exterior_house_01_2", sprites["walls_exterior_house_01_2"]), {"W", "N"})
        self.assertEqual(classify_wall_edges("walls_exterior_house_01_3", sprites["walls_exterior_house_01_3"]), set())
        self.assertEqual(classify_wall_edges("fixtures_doors_01_0", sprites["fixtures_doors_01_0"]), {"W"})
        self.assertEqual(classify_wall_edges("fixtures_windows_01_1", sprites["fixtures_windows_01_1"]), {"N"})

    def test_bfs_blocks_solid_wall_allows_door_and_optional_window(self) -> None:
        sprites = _synthetic_sprites()
        tiles = {}
        for x in range(8):
            for y in range(8):
                tiles[(x, y)] = ["floors_interior_tilesandwood_01_0"]
        # Parede W em x=3 para toda a coluna (bloqueia 2,y <-> 3,y)
        for y in range(8):
            tiles[(3, y)].append("walls_exterior_house_01_0")
        # Porta em (3, 5), janela em (3, 2)
        tiles[(3, 5)].append("fixtures_doors_01_0")
        tiles[(3, 2)].append("fixtures_windows_01_0")
        # Remove piso em (0, 0) para testar vazio
        tiles[(0, 0)] = []

        nav = build_navgrid(tiles, [{"name": "kitchen", "rects": [[0, 0, 8, 8]]}], sprites, 8, 8)
        self.assertFalse(nav.passable((2, 3), (3, 3), allow_window=False))
        self.assertFalse(nav.passable((2, 3), (3, 3), allow_window=True))
        self.assertTrue(nav.passable((2, 5), (3, 5), allow_window=False))
        self.assertFalse(nav.passable((2, 2), (3, 2), allow_window=False))
        self.assertTrue(nav.passable((2, 2), (3, 2), allow_window=True))
        self.assertFalse(nav.is_walkable((0, 0)))

    def test_spawn_rejects_behind_wall_front_occluded_and_void(self) -> None:
        sprites = _synthetic_sprites()
        tiles = {}
        for x in range(8):
            for y in range(8):
                tiles[(x, y)] = ["blends_street_01_0"]
        # Isola completamente a faixa y=0 atrás de uma parede sólida N em y=1
        for x in range(8):
            tiles[(x, 1)].append("walls_exterior_house_01_1")
        # Célula (0, 0) sem piso
        tiles[(0, 0)] = []

        nav = build_navgrid(tiles, [], sprites, 8, 8)
        # (2, 0) tem borda S = wall (ocluída pela frente!) e está em outro componente de (4, 4)
        self.assertTrue(nav.is_front_occluded((2, 0)))
        self.assertNotIn((2, 0), nav.component_from((4, 4)))

        spawns = nav.pick_spawn_cells(
            protagonist_cell=(4, 4),
            count=4,
            zone_whitelist=("street",),
            within_rect=(0, 0, 7, 7),
            min_dist=2,
            rng_seed="test",
        )
        self.assertEqual(len(spawns), 4)
        for sp in spawns:
            self.assertGreaterEqual(sp[1], 1)
            self.assertNotEqual(sp, (0, 0))
            self.assertFalse(nav.is_front_occluded(sp))
            self.assertIn(sp, nav.component_from((4, 4)))


class TestWorldRegionAndFurniture(unittest.TestCase):
    def test_select_shared_region_and_window_reuse(self) -> None:
        sprites = _synthetic_sprites()
        reg = _synthetic_region_24()
        scenes = [
            {
                "id": "1",
                "environment": "safehouse_kitchen",
                "director": {"environment": "safehouse_kitchen", "focal_object": "microwave", "camera_framing": "closeup_focal"},
            },
            {
                "id": "2",
                "environment": "house_exterior",
                "director": {"environment": "house_exterior", "character_action": "climb_window", "focal_object": "window", "camera_framing": "medium_action"},
            },
            {
                "id": "3",
                "environment": "city_street",
                "narration": "Os zumbis da rua aparecem.",
                "director": {"environment": "city_street", "camera_framing": "wide_establishing"},
            },
        ]
        selected = select_world_region(scenes, {"residential_block": [reg]}, sprites, seed="teste-cozinha")
        self.assertIn("residential_block", selected)
        self.assertEqual(selected["residential_block"]["id"], reg["id"])

        ws: Dict[str, Any] = {"escape_windows_by_region": {}}
        fake_extract = lambda tile_names=None, **kw: {
            "tiles": {t: f"I:/fake/{t}.png" for t in (tile_names or [])},
            "extracted_count": 0,
            "cached_count": len(tile_names or []),
        }
        with patch("core.video_factory.pz_world_region.extract_tiles_by_prefixes", side_effect=fake_extract):
            p1 = build_plan_from_world_region(
                scenes[0], scenes[0]["director"], "safehouse_kitchen", reg, sprites,
                world_state=ws, camera_framing="closeup_focal",
            )
            p2 = build_plan_from_world_region(
                scenes[1], scenes[1]["director"], "house_exterior", reg, sprites,
                world_state=ws, camera_framing="medium_action", is_interior_scene=False,
            )
            p3 = build_plan_from_world_region(
                scenes[2], scenes[2]["director"], "city_street", reg, sprites,
                world_state=ws, camera_framing="wide_establishing", is_interior_scene=False, zombie_count=2,
            )

        self.assertEqual(p1["region_id"], p2["region_id"])
        self.assertEqual(p2["region_id"], p3["region_id"])
        # Janela de fuga deve ser a mesma (10,11) -> (10,12) e centrada no quadro de travessia
        self.assertEqual(ws["escape_windows_by_region"][reg["id"]]["outside_cell"], [10, 12])
        self.assertIn(p2["window_cell"], ([2, 2], [2, 3]))
        self.assertEqual(p2["escape_window_traversal"]["outside_cell"], p2["window_cell"])
        self.assertGreaterEqual(p1["character_target_height"], 1.10)
        self.assertLessEqual(p1["character_target_height"], 1.45)

    def test_compute_scene_render_window_sizes_and_clamping(self) -> None:
        w_close = compute_scene_render_window(32, 32, (16, 16), [(16, 16)], 1080, 1920, zoom_mult=zoom_for_framing("closeup_focal"), cutscene=True)
        w_med = compute_scene_render_window(32, 32, (16, 16), [(16, 16)], 1080, 1920, zoom_mult=zoom_for_framing("medium_action"), cutscene=True)
        w_wide = compute_scene_render_window(32, 32, (16, 16), [(16, 16)], 1080, 1920, zoom_mult=zoom_for_framing("wide_establishing", "city_street"), cutscene=True)

        area = lambda w: (w["x1"] - w["x0"] + 1) * (w["y1"] - w["y0"] + 1)
        self.assertLess(area(w_close), area(w_med))
        self.assertLess(area(w_med), area(w_wide))
        self.assertFalse(w_close["void_risk"])
        self.assertFalse(w_med["void_risk"])
        self.assertFalse(w_wide["void_risk"])

        # Vertical 9:16 vs Horizontal 16:9 produzem janelas distintas
        w_vert = compute_scene_render_window(32, 32, (16, 16), [], 1080, 1920, zoom_mult=0.78, cutscene=True)
        w_horiz = compute_scene_render_window(32, 32, (16, 16), [], 1920, 1080, zoom_mult=0.78, cutscene=True)
        self.assertNotEqual((w_vert["x1"] - w_vert["x0"], w_vert["y1"] - w_vert["y0"]), (w_horiz["x1"] - w_horiz["x0"], w_horiz["y1"] - w_horiz["y0"]))

        # Foco na borda (0,0) é deslocado para dentro sem sair dos limites
        w_edge = compute_scene_render_window(32, 32, (0, 0), [(0, 0)], 1080, 1920, zoom_mult=0.94, cutscene=True)
        self.assertGreater(w_edge["focus_cell"][0], 0.0)
        self.assertGreater(w_edge["focus_cell"][1], 0.0)
        self.assertGreaterEqual(w_edge["x0"], 0)
        self.assertGreaterEqual(w_edge["y0"], 0)
        self.assertLessEqual(w_edge["x1"], 31)
        self.assertLessEqual(w_edge["y1"], 31)

    def test_enforce_furniture_sets_expand_remove_and_keep(self) -> None:
        sprites = _synthetic_sprites()
        all_tiles = {
            (5, 5): ["furniture_seating_indoor_02_5"],  # cadeira com facing S, mesa fora da janela em (5, 6)
            (5, 6): ["furniture_tables_high_01_0"],
            (10, 10): ["furniture_seating_indoor_02_5"],  # cadeira órfã sem mesa
            (2, 2): ["furniture_seating_indoor_02_5"],  # cadeira com mesa dentro em (2, 3)
            (2, 3): ["furniture_tables_high_01_0"],
        }
        pls = [
            {"name": "C1", "sprite": "furniture_seating_indoor_02_5", "gx": 5, "gy": 5},
            {"name": "C_orphan", "sprite": "furniture_seating_indoor_02_5", "gx": 10, "gy": 10},
            {"name": "C_ok", "sprite": "furniture_seating_indoor_02_5", "gx": 2, "gy": 2},
        ]
        win = {"x0": 0, "y0": 0, "x1": 12, "y1": 5}
        kept, upd_win, removed = enforce_furniture_sets(pls, all_tiles, win, sprites, 20, 20)
        self.assertEqual(upd_win["y1"], 6)
        self.assertEqual(len(removed), 1)
        self.assertEqual(removed[0]["gx"], 10)
        kept_names = {p["name"] for p in kept}
        self.assertEqual(kept_names, {"C1", "C_ok"})

    def test_wall_cutaway_keeps_back_wall_and_lowers_front(self) -> None:
        sprites = _synthetic_sprites()
        sprites["fixtures_windows_curtains_01_0"] = {"w": 40, "h": 90, "offX": 20, "offY": 50, "origW": 128, "origH": 256, "def": {"facing": "S"}}
        sprites["curtains_01_1"] = {"w": 40, "h": 90, "offX": 20, "offY": 50, "origW": 128, "origH": 256}
        reg = _synthetic_region_24()
        tiles = {tuple(map(int, k.split(","))): list(v) for k, v in reg["tiles"].items()}
        tiles[(10, 11)].append("fixtures_windows_curtains_01_0")
        tiles[(11, 11)].append("curtains_01_1")
        room = [
            (x, y)
            for rx, ry, rw, rh in reg["rooms"][0]["rects"]
            for x in range(rx, rx + rw)
            for y in range(ry, ry + rh)
        ]
        cuts = plan_wall_cutaway(tiles, room, sprites)
        # Parede de fundo N em (9, 8) inteira
        self.assertNotIn((9, 8, "walls_exterior_house_01_1"), cuts)
        # Parede frontal em (10, 12) vira rodapé e as cortinas presas nela somem do desenho
        self.assertEqual(cuts[(10, 12, "walls_exterior_house_01_1")], "NW")
        self.assertEqual(cuts[(10, 11, "fixtures_windows_curtains_01_0")], HIDDEN)
        self.assertEqual(cuts[(11, 11, "curtains_01_1")], HIDDEN)

    def test_wall_stub_keeps_lower_fifth_of_wall(self) -> None:
        iso = _load_iso_math()
        self.assertTrue(0.20 <= iso.WALL_STUB_RATIO <= 0.25)
        left, right = iso.wall_cut_faces("N")
        self.assertEqual(max(v for _u, v in left), 1.0)
        self.assertLess(max(v for _u, v in right), 0.5)


if __name__ == "__main__":
    unittest.main()
