import os
import tempfile
import unittest

from core.video_factory import diorama_layout as dl
from core.video_factory import pz_pack_reader as pz


def _sample_sprites_for_layout():
    return {
        "floors_wood_01_0": {"category": "floors", "w": 126, "h": 64, "offX": 0, "offY": 192, "def": {}},
        "blends_street_01_0": {"category": "street", "w": 126, "h": 64, "offX": 0, "offY": 192, "def": {}},
        "walls_house_01_0": {"category": "walls", "w": 66, "h": 226, "offX": 0, "offY": 0, "def": {}},
        "walls_house_01_1": {"category": "walls", "w": 66, "h": 226, "offX": 60, "offY": 0, "def": {}},
        "walls_house_01_2": {"category": "walls", "w": 126, "h": 226, "offX": 0, "offY": 0, "def": {}},
        # Objeto de parede de canto
        "furniture_shelving_01_0": {
            "category": "furniture",
            "def": {
                "move_type": "WallObject",
                "attached": "N",
                "facing": "S",
                "group_name": "Hardwood Wall Corner",
                "custom_name": "Shelves",
                "is_corner": True,
            },
        },
        # Prateleira reta Norte
        "furniture_shelving_01_1": {
            "category": "furniture",
            "def": {
                "move_type": "WallObject",
                "attached": "N",
                "facing": "S",
                "group_name": "Hardwood Wall",
                "custom_name": "Shelves",
            },
        },
        # Prateleira reta Oeste
        "furniture_shelving_01_2": {
            "category": "furniture",
            "def": {
                "move_type": "WallObject",
                "attached": "W",
                "facing": "E",
                "group_name": "Hardwood Wall",
                "custom_name": "Shelves",
            },
        },
        # Sofá 2x1 COMPLETO (partes 0,0 e 1,0)
        "furniture_seating_indoor_01_0": {
            "category": "furniture",
            "def": {
                "facing": "S",
                "group_name": "Red Comfy",
                "custom_name": "Couch",
                "sprite_grid_pos": [0, 0],
                "room_tags": ["livingRoom"],
            },
        },
        "furniture_seating_indoor_01_1": {
            "category": "furniture",
            "def": {
                "facing": "S",
                "group_name": "Red Comfy",
                "custom_name": "Couch",
                "sprite_grid_pos": [1, 0],
                "room_tags": ["livingRoom"],
            },
        },
        # Cama 2x1 INCOMPLETA (falta 1,0 -> DEVE ser descartada!)
        "furniture_bedding_01_0": {
            "category": "furniture",
            "def": {
                "facing": "S",
                "group_name": "Broken Bed",
                "custom_name": "Bed",
                "sprite_grid_pos": [0, 0],
            },
        },
        # Geladeira 1x1 standalone
        "appliances_refrigeration_01_0": {
            "category": "appliances",
            "def": {
                "facing": "S",
                "group_name": "White",
                "custom_name": "Fridge",
                "room_tags": ["container:fridge"],
            },
        },
    }


class DioramaSpatialLayoutTests(unittest.TestCase):
    def test_streaming_tiledef_parser_filters_only_indexed_sprites(self):
        with tempfile.TemporaryDirectory() as tmp:
            td_dir = os.path.join(tmp, "media", "tile_definitions")
            os.makedirs(td_dir, exist_ok=True)
            txt = (
                "version = 1\n"
                "tileset\n{\n"
                "    file = furniture_shelving_01\n"
                "    size = 8,8\n"
                "    tile\n    {\n"
                "        xy = 0,0\n"
                "        Facing = S\n"
                "        MoveType = WallObject\n"
                "        attachedN = \n"
                "        GroupName = Hardwood Wall Corner\n"
                "        CustomName = Shelves\n"
                "        container = shelves\n"
                "    }\n"
                "    tile\n    {\n"
                "        xy = 1,0\n"
                "        Facing = S\n"
                "        MoveType = WallObject\n"
                "        attachedN = \n"
                "        GroupName = Hardwood Wall\n"
                "        CustomName = Shelves\n"
                "    }\n"
                "}\n"
            )
            with open(os.path.join(td_dir, "newtiledefinitions.tiles.txt"), "w", encoding="utf-8") as fh:
                fh.write(txt)

            # Só permite o sprite _0 -> _1 NÃO deve entrar
            defs = pz._parse_tile_definitions_streaming(tmp, {"furniture_shelving_01_0"})
            self.assertEqual(set(defs.keys()), {"furniture_shelving_01_0"})
            d0 = defs["furniture_shelving_01_0"]
            self.assertEqual(d0["facing"], "S")
            self.assertEqual(d0["move_type"], "WallObject")
            self.assertEqual(d0["attached"], "N")
            self.assertTrue(d0["is_corner"])
            self.assertIn("container:shelves", d0["room_tags"])

    def test_multi_tile_validation_rejects_incomplete_and_accepts_complete(self):
        catalog = dl.build_furniture_catalog(_sample_sprites_for_layout())
        # Sofá 2x1 completo entra em floor_multi_s
        self.assertEqual(len(catalog["floor_multi_s"]), 1)
        couch = catalog["floor_multi_s"][0]
        self.assertEqual(couch["custom_name"], "Couch")
        self.assertEqual(len(couch["parts"]), 2)
        self.assertEqual([p["sprite"] for p in couch["parts"]], ["furniture_seating_indoor_01_0", "furniture_seating_indoor_01_1"])

        # Cama incompleta NÃO entra em lugar nenhum
        all_multi_names = [m["custom_name"] for m in catalog["floor_multi_s"] + catalog["floor_multi_e"]]
        all_single_names = [m["custom_name"] for m in catalog["floor_single_s"] + catalog["floor_single_e"]]
        self.assertNotIn("Bed", all_multi_names)
        self.assertNotIn("Bed", all_single_names)

        # Objetos de parede separados por tipo
        self.assertEqual(len(catalog["wall_objects_corner"]), 1)
        self.assertEqual(len(catalog["wall_objects_n"]), 1)
        self.assertEqual(len(catalog["wall_objects_w"]), 1)

    def test_wall_object_rules_depth_bias_and_collision_grid(self):
        grid = dl.DioramaGrid(width=6, height=6, interior_max=3)

        # Corner só é aceito em (0, 0)
        self.assertFalse(grid.place_wall_object("bad_corner", "s", 2, 0, attached="N", is_corner=True))
        self.assertTrue(grid.place_wall_object("ok_corner", "s", 0, 0, attached="N", is_corner=True))
        # Segunda ocupação no mesmo canto é bloqueada
        self.assertFalse(grid.place_wall_object("dup_corner", "s", 0, 0, attached="N", is_corner=False))

        # attachedN só em gy=0; attachedW só em gx=0
        self.assertFalse(grid.place_wall_object("bad_n", "s", 1, 2, attached="N"))
        self.assertTrue(grid.place_wall_object("ok_n", "s", 2, 0, attached="N"))
        self.assertFalse(grid.place_wall_object("bad_w", "s", 2, 1, attached="W"))
        self.assertTrue(grid.place_wall_object("ok_w", "s", 0, 2, attached="W"))

        # Todos os WallObject têm depth_bias positivo contra z-fighting
        for pl in grid.placements:
            self.assertGreater(pl["depth_bias"], 0.0)

        # Móvel multi-tile ocupa as 2 células e bloqueia colisão
        couch_parts = [
            {"dx": 0, "dy": 0, "sprite": "c0"},
            {"dx": 1, "dy": 0, "sprite": "c1"},
        ]
        self.assertTrue(grid.place_floor_item("couch", 1, 2, couch_parts, zone="interior"))
        self.assertFalse(grid.place_floor_item("overlap", 2, 2, [{"dx": 0, "dy": 0, "sprite": "x"}], zone="interior"))
        # Item interior rejeitado fora da sala
        self.assertFalse(grid.place_floor_item("outside", 4, 4, [{"dx": 0, "dy": 0, "sprite": "x"}], zone="interior"))
        # Item exterior rejeitado dentro da sala
        self.assertFalse(grid.place_floor_item("veg_in", 1, 1, [{"dx": 0, "dy": 0, "sprite": "v"}], zone="exterior"))

    def test_theme_selection_offline(self):
        self.assertEqual(dl.select_diorama_theme({"headline": "Gerenciar comida e geladeira"}), "safehouse_kitchen")
        self.assertEqual(dl.select_diorama_theme({"headline": "Correr da horda na avenida"}), "street_exterior")
        self.assertEqual(dl.select_diorama_theme({"headline": "Organize sua base inicial"}), "safehouse_living")


if __name__ == "__main__":
    unittest.main()
