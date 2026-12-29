"""Testes de regressão para as 6 frentes definitivas do Diorama 2.5D, câmera, chuva, itens e legendas."""

import os
import re
import unittest
from pathlib import Path
from unittest import mock

from core.video_factory import blender_renderer
from core.video_factory.diorama_layout import (
    _validate_layout_integrity,
    build_diorama_plan,
    build_video_director_bible,
)
from core.video_factory.script_guard import (
    enforce_semantic_item_and_escape_coherence,
    normalize_scene_director,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _synthetic_pz_index():
    """Índice sintético com os sprites reais usados nos invariantes arquiteturais."""
    sprites = {}

    def _add(name, category, w=126, h=64, off_x=0, off_y=192, sdef=None):
        entry = {
            "pack_file": "Tiles2x.pack",
            "page_index": 0,
            "page_name": "Tiles2x0",
            "x": 0,
            "y": 0,
            "w": w,
            "h": h,
            "offX": off_x,
            "offY": off_y,
            "origW": 128,
            "origH": 256,
            "category": category,
        }
        if sdef:
            entry["def"] = sdef
        sprites[name] = entry

    # Pisos
    for nm in (
        "floors_interior_tilesandwood_01_0",
        "floors_interior_tilesandwood_01_1",
        "blends_street_01_0",
        "floors_exterior_street_01_16",
        "blends_natural_01_16",
        "blends_natural_01_64",
    ):
        cat = "street" if "street" in nm else "floors"
        _add(nm, cat)

    # Paredes residenciais + tijolo sólido
    for base in ("walls_exterior_house_01", "walls_exterior_house_02"):
        _add(f"{base}_0", "walls", w=66, h=226, off_x=0, off_y=0)
        _add(f"{base}_1", "walls", w=66, h=226, off_x=60, off_y=0)
        _add(f"{base}_2", "walls", w=126, h=226, off_x=0, off_y=0)
        _add(f"{base}_9", "walls", w=66, h=226, off_x=60, off_y=0)
        _add(f"{base}_10", "walls", w=66, h=226, off_x=0, off_y=0)
        _add(f"{base}_11", "walls", w=66, h=226, off_x=60, off_y=0)

    # Parede comercial vazada antiga (NÃO deve ser usada em city_street quando há house_02)
    _add("walls_commercial_01_1", "walls", w=66, h=226, off_x=60, off_y=0)

    # Folhas de porta + janela
    _add("fixtures_doors_01_0", "appliances", w=50, h=179, off_x=8, off_y=44, sdef={"attached": "W", "custom_name": "Door"})
    _add("fixtures_doors_01_1", "appliances", w=50, h=179, off_x=68, off_y=44, sdef={"attached": "N", "custom_name": "Door"})
    _add("fixtures_windows_01_1", "other", w=66, h=120, off_x=60, off_y=40)

    # Cozinha completa
    _add("fixtures_counters_01_12", "appliances", sdef={"facing": "S", "group_name": "Wooden Corner", "custom_name": "Counter", "is_corner": True, "room_tags": ["container:counter"]})
    _add("fixtures_counters_01_13", "appliances", sdef={"facing": "S", "group_name": "Wooden", "custom_name": "Counter", "room_tags": ["container:counter"]})
    _add("fixtures_counters_01_11", "appliances", sdef={"facing": "E", "group_name": "Wooden", "custom_name": "Counter", "room_tags": ["container:counter"]})
    _add("fixtures_counters_01_146", "appliances", sdef={"facing": "S", "move_type": "WallObject", "group_name": "Oak Floating", "custom_name": "Counter", "room_tags": ["container:counter"]})
    _add("fixtures_counters_01_147", "appliances", sdef={"facing": "E", "move_type": "WallObject", "group_name": "Oak Floating", "custom_name": "Counter", "room_tags": ["container:counter"]})
    _add("fixtures_sinks_01_2", "appliances", sdef={"facing": "S", "group_name": "White", "custom_name": "Sink"})
    _add("appliances_cooking_01_0", "appliances", sdef={"facing": "S", "group_name": "Modern", "custom_name": "Microwave", "room_tags": ["container:microwave"]})
    _add("appliances_cooking_01_1", "appliances", sdef={"facing": "S", "group_name": "Green", "custom_name": "Stove", "room_tags": ["container:stove"]})
    _add("appliances_refrigeration_01_0", "appliances", sdef={"facing": "S", "group_name": "White", "custom_name": "Fridge", "room_tags": ["container:fridge"]})
    _add("furniture_tables_high_01_6", "furniture", sdef={"custom_name": "Oak Round Table"})
    _add("furniture_seating_indoor_02_0", "furniture", sdef={"facing": "S", "group_name": "Dark Wooden", "custom_name": "Chair"})
    _add("furniture_seating_indoor_02_1", "furniture", sdef={"facing": "E", "group_name": "Dark Wooden", "custom_name": "Chair"})
    _add("furniture_shelving_01_9", "furniture", sdef={"facing": "S", "group_name": "Big Wall", "custom_name": "Shelves", "room_tags": ["container:shelves"]})

    # Comercial (proibido em residencial)
    _add("location_shop_generic_01_1", "other", sdef={"facing": "S", "group_name": "Shop", "custom_name": "Shelves"})

    # Urbano + lixeira 2-tile
    _add("trashcontainers_01_0", "other", sdef={"facing": "S", "group_name": "Wheelie", "custom_name": "Bin"})
    _add("trashcontainers_01_10", "other", sdef={"facing": "S", "sprite_grid_pos": [0, 0], "group_name": "Blue", "custom_name": "Dumpster"})
    _add("trashcontainers_01_11", "other", sdef={"facing": "S", "sprite_grid_pos": [1, 0], "group_name": "Blue", "custom_name": "Dumpster"})
    _add("street_curbs_01_8", "street", w=77, h=39, off_x=0, off_y=217)
    _add("street_trafficlines_01_14", "street", w=70, h=35, off_x=0, off_y=220)
    _add("lighting_outdoor_01_0", "other", w=32, h=234, off_x=47, off_y=0)
    _add("lighting_outdoor_01_24", "other", sdef={"facing": "S", "move_type": "WallObject", "attached": "N", "custom_name": "Outdoor Lamp"})
    _add("street_decoration_01_8", "street", sdef={"facing": "S", "group_name": "Public Mail", "custom_name": "Box"})
    _add("fencing_01_100", "other")
    _add("vegetation_foliage_01_0", "vegetation")

    return {"total_tiles": len(sprites), "sprites": sprites}


class TestVideoFactoryDiorama6Frentes(unittest.TestCase):
    def test_validate_layout_integrity_invariants(self):
        idx = _synthetic_pz_index()
        sprites = idx["sprites"]
        palette = {
            "wall_n": "walls_exterior_house_01_1",
            "wall_w": "walls_exterior_house_01_0",
            "door_leaf_w": "fixtures_doors_01_0",
            "door_leaf_n": "fixtures_doors_01_1",
        }
        placements = [
            # Multi-tile órfão (deve ser removido)
            {"name": "HalfDumpster", "sprite": "trashcontainers_01_10", "gx": 1, "gy": 1, "layer": 3.0, "kind": "street"},
            # Comercial proibido em interior residencial (deve ser removido)
            {"name": "ComicShelf", "sprite": "location_shop_generic_01_1", "gx": 2, "gy": 0, "layer": 3.0, "kind": "shelf"},
            # Porta bloqueada pela geladeira (deve virar parede sólida)
            {"name": "Wall_Door_N_3_0", "sprite": "walls_exterior_house_01_11", "gx": 3, "gy": 0, "layer": 2.0, "kind": "wall_door"},
            {"name": "Fridge_0", "sprite": "appliances_refrigeration_01_0", "gx": 3, "gy": 0, "layer": 3.0, "kind": "appliance"},
            # Porta livre válida (deve receber folha fixtures_doors_01_0)
            {"name": "Wall_Door_W_0_3", "sprite": "walls_exterior_house_01_10", "gx": 0, "gy": 3, "layer": 2.0, "kind": "wall_door"},
        ]
        cleaned = _validate_layout_integrity(placements, sprites, palette, is_interior=True, family="residential")
        names = {p["name"] for p in cleaned}
        sprites_out = {p["sprite"] for p in cleaned}

        self.assertNotIn("HalfDumpster", names)
        self.assertNotIn("ComicShelf", names)
        self.assertNotIn("location_shop_generic_01_1", sprites_out)
        # Porta atrás da geladeira virou parede sólida
        fridge_wall = next(p for p in cleaned if p["gx"] == 3 and p["gy"] == 0 and p["layer"] == 2.0)
        self.assertEqual(fridge_wall["kind"], "wall")
        # Porta livre recebeu folha correta para parede Oeste
        leaf = next(p for p in cleaned if p["kind"] == "door_leaf" and p["gx"] == 0 and p["gy"] == 3)
        self.assertEqual(leaf["sprite"], "fixtures_doors_01_0")

    def test_kitchen_has_surround_upper_cabinets_dining_and_door_leaf(self):
        idx = _synthetic_pz_index()
        sc = {
            "id": "k1",
            "headline": "COZINHA",
            "narration": "Confira o micro-ondas na cozinha.",
            "scene_mood": "calm",
            "director": {
                "room_id": "kitchen_01",
                "environment": "safehouse_kitchen",
                "props_tags": ["shelves"],
            },
        }
        bible = build_video_director_bible([sc], index=idx)
        fake_extract = lambda tile_names=None, **kw: {
            "tiles": {t: f"C:/fake/{t}.png" for t in (tile_names or [])},
            "extracted_count": 0,
            "cached_count": len(tile_names or []),
        }
        with mock.patch("core.video_factory.diorama_layout.extract_tiles_by_prefixes", side_effect=fake_extract):
            plan = build_diorama_plan(scene=sc, index=idx, world_state=bible, scene_index=0)

        pls = plan["placements"]
        sprites_used = {p["sprite"] for p in pls}
        self.assertTrue(any(p["gx"] < 0 or p["gy"] < 0 for p in pls if p["kind"] == "floor_exterior_surround"))
        self.assertIn("fixtures_counters_01_147", sprites_used)
        self.assertIn("fixtures_sinks_01_2", sprites_used)
        self.assertIn("furniture_tables_high_01_6", sprites_used)
        self.assertIn("fixtures_doors_01_0", sprites_used)
        self.assertNotIn("location_shop_generic_01_1", sprites_used)

    def test_city_street_uses_solid_brick_and_complete_dumpster(self):
        idx = _synthetic_pz_index()
        sc = {
            "id": "s1",
            "headline": "RUA",
            "narration": "Dois zumbis na rua perto da lixeira.",
            "scene_mood": "tense",
            "director": {"room_id": "street_01", "environment": "city_street", "weather": "rain_night"},
        }
        bible = build_video_director_bible([sc], index=idx)
        fake_extract = lambda tile_names=None, **kw: {
            "tiles": {t: f"C:/fake/{t}.png" for t in (tile_names or [])},
            "extracted_count": 0,
            "cached_count": len(tile_names or []),
        }
        with mock.patch("core.video_factory.diorama_layout.extract_tiles_by_prefixes", side_effect=fake_extract):
            plan = build_diorama_plan(scene=sc, index=idx, world_state=bible, scene_index=0)

        sprites_used = {p["sprite"] for p in plan["placements"]}
        self.assertNotIn("walls_commercial_01_1", sprites_used)
        self.assertIn("walls_exterior_house_02_1", sprites_used)
        self.assertIn("trashcontainers_01_10", sprites_used)
        self.assertIn("trashcontainers_01_11", sprites_used)
        self.assertNotIn("fencing_01_100", sprites_used)
        # Distância mínima >= 2 entre protagonista e zumbis
        cx, cy = plan["character_cell"]
        for zx, zy in plan["zombie_cells"]:
            self.assertGreaterEqual(abs(zx - cx) + abs(zy - cy), 2)

    def test_negation_weapon_and_exterior_escape_guards(self):
        sc_neg = {
            "headline": "SEM EXTINTOR",
            "narration": "Sem um extintor de incêndio na mão, abandone a base imediatamente.",
        }
        act, _fac, hi = enforce_semantic_item_and_escape_coherence(
            sc_neg, env="safehouse_kitchen", action="walk", facing="camera_3_4", hand_item="crowbar", hazard="fire_small"
        )
        self.assertEqual(hi, "none")
        self.assertEqual(act, "run")

        sc_pos = {
            "headline": "APAGUE O FOGO",
            "narration": "Use o extintor direto no micro-ondas em chamas.",
        }
        _act2, fac2, hi2 = enforce_semantic_item_and_escape_coherence(
            sc_pos, env="safehouse_kitchen", action="idle_alert", facing="camera_3_4", hand_item="none", hazard="fire_small"
        )
        self.assertEqual(hi2, "extinguisher")
        self.assertEqual(fac2, "focal_object")

        d_ext = normalize_scene_director(
            {"environment": "house_exterior", "character_action": "climb_window", "hazard_state": "fire_small"},
            {"headline": "FUGA", "narration": "A casa está em chamas!"},
        )
        self.assertEqual(d_ext["character_action"], "run")
        self.assertEqual(d_ext["character_facing"], "camera_3_4")

        ext_gear = blender_renderer._resolve_director_hand_item_gear("extinguisher", {"hair": {"id": "h"}})
        self.assertEqual(ext_gear["hand_item"]["procedural"], "extinguisher")
        cleared_gear = blender_renderer._resolve_director_hand_item_gear("none", ext_gear)
        self.assertNotIn("hand_item", cleared_gear)

    def test_render_diorama_static_camera_linear_rain_and_scale(self):
        src = (REPO_ROOT / "blender_studio" / "render_diorama.py").read_text(encoding="utf-8")
        m_h = re.search(r"PZ_CHARACTER_TARGET_HEIGHT\s*=\s*([0-9.]+)", src)
        self.assertIsNotNone(m_h)
        self.assertGreaterEqual(float(m_h.group(1)), 1.20)
        self.assertNotIn('keyframe_insert(data_path="ortho_scale"', src)
        self.assertIn('kp.interpolation = "CONSTANT"', src)
        rain_block = src.split("def _build_rain_streaks", 1)[1].split("def _make_procedural_fire_material", 1)[0]
        self.assertNotIn("math.cos", rain_block)

    def test_scenekit_caption_bar_symmetric_centering(self):
        src = (REPO_ROOT / "remotion_studio" / "src" / "components" / "SceneKit.tsx").read_text(encoding="utf-8")
        cap = src.split("export const KineticCaptionBar", 1)[1][:2800]
        self.assertIn("left: isVertical ? 88 : 96", cap)
        self.assertIn("right: isVertical ? 88 : 96", cap)
        self.assertIn("textAlign: 'center'", cap)
        self.assertIn("justifyContent: 'center'", cap)


if __name__ == "__main__":
    unittest.main()
