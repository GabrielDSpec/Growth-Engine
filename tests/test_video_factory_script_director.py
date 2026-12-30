"""Testes dos 16 ambientes PZ, continuidade por room_id e schema técnico scene['director']."""

import os
import tempfile
import unittest
from unittest.mock import patch

from core.video_factory import blender_renderer, diorama_layout, pz_pack_reader, script_generator, script_guard


def _fake_extract(tile_names=None, **_kwargs):
    return {
        "tiles": {tn: f"C:/fake/{tn}.png" for tn in (tile_names or [])},
        "extracted_count": 0,
        "cached_count": len(tile_names or []),
    }


def _load_real_or_synthetic_pz_index():
    """Usa pz_index.json real somente leitura se presente; caso contrário, usa índice sintético completo."""
    idx_path = r"I:\PZ-Assets-Blender\pz_index.json"
    if os.path.isfile(idx_path):
        import json

        with open(idx_path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    return {
        "total_tiles": 35,
        "sprites": {
            "floors_interior_tilesandwood_01_0": {"category": "floors", "w": 128, "h": 64, "offX": 0, "offY": 192},
            "floors_interior_tilesandwood_01_1": {"category": "floors", "w": 128, "h": 64, "offX": 0, "offY": 192},
            "floors_exterior_tilesandstone_01_0": {"category": "floors", "w": 128, "h": 64, "offX": 0, "offY": 192},
            "blends_street_01_0": {"category": "street", "w": 128, "h": 64, "offX": 0, "offY": 192},
            "floors_exterior_street_01_16": {"category": "street", "w": 128, "h": 64, "offX": 0, "offY": 192},
            "blends_natural_01_16": {"category": "floors", "w": 128, "h": 64, "offX": 0, "offY": 192},
            "blends_natural_01_64": {"category": "floors", "w": 128, "h": 64, "offX": 0, "offY": 192},
            "walls_exterior_house_01_0": {"category": "walls", "w": 64, "h": 200, "offX": 0, "offY": 30},
            "walls_exterior_house_01_1": {"category": "walls", "w": 64, "h": 200, "offX": 60, "offY": 30},
            "walls_exterior_house_01_2": {"category": "walls", "w": 128, "h": 200, "offX": 0, "offY": 30},
            "walls_exterior_house_01_9": {"category": "walls", "w": 64, "h": 200, "offX": 60, "offY": 30},
            "walls_exterior_house_01_10": {"category": "walls", "w": 64, "h": 200, "offX": 0, "offY": 30},
            "walls_commercial_01_0": {"category": "walls", "w": 64, "h": 200, "offX": 0, "offY": 30},
            "walls_commercial_01_1": {"category": "walls", "w": 64, "h": 200, "offX": 60, "offY": 30},
            "walls_commercial_01_2": {"category": "walls", "w": 128, "h": 200, "offX": 0, "offY": 30},
            "walls_garage_01_0": {"category": "walls", "w": 64, "h": 200, "offX": 0, "offY": 30},
            "walls_garage_01_1": {"category": "walls", "w": 64, "h": 200, "offX": 60, "offY": 30},
            "walls_garage_01_2": {"category": "walls", "w": 128, "h": 200, "offX": 0, "offY": 30},
            "walls_exterior_wooden_01_0": {"category": "walls", "w": 64, "h": 200, "offX": 0, "offY": 30},
            "walls_exterior_wooden_01_1": {"category": "walls", "w": 64, "h": 200, "offX": 60, "offY": 30},
            "walls_exterior_wooden_01_2": {"category": "walls", "w": 128, "h": 200, "offX": 0, "offY": 30},
            "e_dogwood_1_10": {"category": "vegetation", "w": 110, "h": 180, "offX": 10, "offY": 40},
            "e_yellowwood_1_10": {"category": "vegetation", "w": 110, "h": 180, "offX": 10, "offY": 40},
            "vegetation_foliage_01_0": {"category": "vegetation", "w": 80, "h": 80, "offX": 20, "offY": 120},
            "vegetation_ornamental_01_0": {"category": "vegetation", "w": 80, "h": 100, "offX": 20, "offY": 120},
            "vegetation_ornamental_01_1": {"category": "vegetation", "w": 80, "h": 100, "offX": 20, "offY": 120},
            "vegetation_farming_01_1": {"category": "vegetation", "w": 90, "h": 60, "offX": 20, "offY": 150},
            "vegetation_farming_01_10": {"category": "vegetation", "w": 90, "h": 60, "offX": 20, "offY": 150},
            "fencing_01_0": {"category": "walls", "w": 64, "h": 90, "offX": 20, "offY": 120},
            "fencing_01_100": {"category": "walls", "w": 64, "h": 90, "offX": 20, "offY": 120},
            "camping_01_0": {"category": "other", "def": {"custom_name": "Tent", "group_name": "Small"}},
            "camping_01_10": {"category": "other", "def": {"custom_name": "Table", "group_name": "Picknic"}},
            "appliances_misc_01_1": {"category": "appliances", "def": {"custom_name": "Generator", "group_name": "Red"}},
            "location_military_generic_01_0": {"category": "other", "def": {"custom_name": "Crate", "group_name": "Military"}},
            "location_military_generic_01_14": {"category": "other", "def": {"custom_name": "Barrel", "group_name": "Dark Green"}},
            "location_shop_generic_01_1": {"category": "other", "def": {"custom_name": "Shelves", "group_name": "Shop"}},
            "location_community_medical_01_102": {"category": "other", "def": {"custom_name": "Bank", "group_name": "Blood"}},
            "location_shop_gas2go_01_0": {"category": "other", "w": 64, "h": 140},
            "trashcontainers_01_10": {"category": "other", "def": {"custom_name": "Dumpster", "group_name": "Blue"}},
            "street_decoration_01_0": {"category": "street", "w": 40, "h": 160, "offX": 40, "offY": 60},
            "appliances_cooking_01_0": {"category": "appliances", "def": {"custom_name": "Stove", "group_name": "Modern", "facing": "S", "room_tags": ["container:stove"]}},
            "appliances_refrigeration_01_0": {"category": "appliances", "def": {"custom_name": "Fridge", "group_name": "White", "facing": "S", "room_tags": ["container:fridge"]}},
            "fixtures_counters_01_0": {"category": "furniture", "def": {"custom_name": "Counter", "group_name": "Wood", "facing": "S", "room_tags": ["container:counter"]}},
        },
    }


class TestScriptDirectorAnd16Environments(unittest.TestCase):
    def test_sixteen_environments_registered_and_distinct(self):
        self.assertEqual(len(script_guard.VALID_DIRECTOR_ENVIRONMENTS), 16)
        for env in script_guard.VALID_DIRECTOR_ENVIRONMENTS:
            self.assertIn(env, diorama_layout.ENVIRONMENT_FAMILIES)
            self.assertIn(env, script_guard.VALID_ENVIRONMENTS)

    def test_plants_for_nature_bunker_urban_and_residential(self):
        idx = _load_real_or_synthetic_pz_index()
        envs_to_check = (
            "forest_woods",
            "vegetable_garden",
            "bunker_basement",
            "city_street",
            "apartment_building",
            "safehouse_kitchen",
            "farm_barn",
            "hospital_clinic",
            "store_supermarket",
            "military_outpost",
        )
        scenes = [
            {
                "id": f"c_{i}",
                "narration": f"Explorando o local {env} durante a sobrevivência.",
                "director": {
                    "room_id": f"{env}_01",
                    "environment": env,
                    "time_of_day": "day" if env in ("forest_woods", "vegetable_garden", "farm_barn") else "night",
                    "props_tags": ["trees", "crops", "crates", "stop_sign"],
                },
            }
            for i, env in enumerate(envs_to_check)
        ]
        bible = diorama_layout.build_video_director_bible(scenes, index=idx)
        plans = {}
        with patch.object(diorama_layout, "extract_tiles_by_prefixes", side_effect=_fake_extract):
            for i, sc in enumerate(scenes):
                plans[sc["director"]["environment"]] = diorama_layout.build_diorama_plan(
                    sc, index=idx, world_state=bible, scene_index=i
                )

        # Floresta e horta: ZERO paredes domésticas!
        for outdoor_open in ("forest_woods", "vegetable_garden"):
            names = [p["name"] for p in plans[outdoor_open]["placements"]]
            self.assertFalse(any(n.startswith(("Wall_", "Facade_")) for n in names), f"{outdoor_open}: {names}")
            self.assertFalse(plans[outdoor_open]["is_interior"])
        self.assertTrue(any(n.startswith("Tree_") for n in [p["name"] for p in plans["forest_woods"]["placements"]]))
        self.assertTrue(any(n.startswith("Crop_") for n in [p["name"] for p in plans["vegetable_garden"]["placements"]]))

        # Interiores (bunker, prédio, cozinha, hospital, mercado, militar): ZERO árvore, arbusto e placa STOP!
        for indoor_env in ("bunker_basement", "apartment_building", "safehouse_kitchen", "hospital_clinic", "store_supermarket", "military_outpost"):
            pl = plans[indoor_env]
            names = [p["name"] for p in pl["placements"]]
            self.assertTrue(pl["is_interior"], indoor_env)
            for n in names:
                self.assertFalse(n.startswith(("Tree_", "Veg_", "Bush_", "TagProp_trees", "TagProp_bush", "TagProp_stop_sign")), f"{indoor_env}: {n}")
                self.assertNotEqual(n, "Street_Sign", indoor_env)

        # Rua urbana é exterior e tem asfalto/piso real (prefab ou procedural)
        self.assertFalse(plans["city_street"]["is_interior"])
        self.assertTrue(
            any(p["name"].startswith("Floor_") or p.get("kind") == "floor" for p in plans["city_street"]["placements"])
        )

        # Plantas distintas entre mato, horta, bunker e cozinha
        sig_forest = {p["sprite"] for p in plans["forest_woods"]["placements"]}
        sig_garden = {p["sprite"] for p in plans["vegetable_garden"]["placements"]}
        sig_bunker = {p["sprite"] for p in plans["bunker_basement"]["placements"]}
        sig_kitchen = {p["sprite"] for p in plans["safehouse_kitchen"]["placements"]}
        self.assertNotEqual(sig_forest, sig_bunker)
        self.assertNotEqual(sig_garden, sig_kitchen)
        self.assertNotEqual(sig_bunker, sig_kitchen)

    def test_continuity_by_room_id_keeps_identical_layout(self):
        idx = _load_real_or_synthetic_pz_index()
        scenes = [
            {
                "id": "1",
                "narration": "Na horta do quintal, prepare a terra antes de plantar.",
                "director": {
                    "room_id": "garden_01",
                    "environment": "vegetable_garden",
                    "time_of_day": "day",
                    "lighting": "daylight",
                    "camera_framing": "wide_establishing",
                    "character_action": "walk",
                    "character_facing": "camera_3_4",
                    "hand_item": "water_bottle",
                    "focal_object": "crops",
                    "hazard_state": "none",
                    "weather": "none",
                    "props_tags": ["crops", "wooden_fence"],
                    "visual_beats": "Plano aberto da horta com cerca de madeira.",
                },
            },
            {
                "id": "2",
                "narration": "Com chuva de dia, proteja os brotos e evite pisar nos canteiros.",
                "director": {
                    "room_id": "garden_01",
                    "environment": "vegetable_garden",
                    "time_of_day": "day",
                    "lighting": "overcast_outdoor",
                    "camera_framing": "closeup_focal",
                    "character_action": "loot_low",
                    "character_facing": "focal_object",
                    "hand_item": "water_bottle",
                    "focal_object": "crops",
                    "hazard_state": "none",
                    "weather": "rain_day",
                    "props_tags": ["crops", "wooden_fence"],
                    "visual_beats": "Aproximação nos canteiros durante chuva diurna.",
                },
            },
        ]
        bible = diorama_layout.build_video_director_bible(scenes, index=idx)
        with patch.object(diorama_layout, "extract_tiles_by_prefixes", side_effect=_fake_extract):
            p1 = diorama_layout.build_diorama_plan(scenes[0], index=idx, world_state=bible, scene_index=0)
            p2 = diorama_layout.build_diorama_plan(scenes[1], index=idx, world_state=bible, scene_index=1)

        layout1 = [(p["name"], p["sprite"], p["gx"], p["gy"]) for p in p1["placements"]]
        layout2 = [(p["name"], p["sprite"], p["gx"], p["gy"]) for p in p2["placements"]]
        self.assertEqual(p1["room_id"], "garden_01")
        self.assertEqual(p2["room_id"], "garden_01")
        self.assertEqual(layout1, layout2)
        self.assertNotEqual(p1["camera_framing"], p2["camera_framing"])
        self.assertNotEqual(p1["lighting"], p2["lighting"])
        self.assertFalse(p1["effects"]["rain"])
        self.assertTrue(p2["effects"]["rain"])

    def test_script_guard_validates_autocorrects_and_is_backward_compatible(self):
        # 1) Autocorreção de incoerências em scene["director"]
        raw = {
            "title": "Sobrevivendo no Mato",
            "scenes": [
                {
                    "id": "s1",
                    "narration": "No meio da floresta escura você precisa achar abrigo antes da madrugada.",
                    "visual_type": "hook",
                    "headline": "PERDIDO NA FLORESTA",
                    "scene_mood": "urgent",
                    "director": {
                        "room_id": "Forest Main!!",
                        "environment": "forest_woods",
                        "time_of_day": "day",
                        "lighting": "warm_indoor",  # incoerente -> daylight
                        "camera_framing": "invalido",
                        "character_action": "climb_window",  # incoerente sem janela -> run
                        "character_facing": "window",  # incoerente -> camera_3_4
                        "hand_item": "espada_laser",  # inválido -> none
                        "focal_object": "window",  # incoerente -> campfire
                        "hazard_state": "none",
                        "weather": "rain_night",  # incoerente com day -> rain_day
                        "props_tags": ["Trees", "Campfire", "Tag3", "Tag4", "Tag5_Extra"],
                        "visual_beats": "[pausa] Câmera aberta entre árvores.",
                    },
                },
                {
                    "id": "s2",
                    "narration": "No bunker subterrâneo guarde suprimentos secos e mantenha o gerador desligado.",
                    "visual_type": "info",
                    "headline": "ABRIGO NO BUNKER",
                    "scene_mood": "calm",
                    "director": {
                        "room_id": "bunker_01",
                        "environment": "bunker_basement",
                        "time_of_day": "night",
                        "lighting": "daylight",  # incoerente -> flashlight_dark
                        "weather": "rain_night",  # incoerente interior -> none
                        "props_tags": ["trees", "stop_sign", "crates", "generator"],  # remove trees/stop_sign
                    },
                },
            ],
        }
        res = script_guard.validate_and_enrich_script(raw, video_format="short_9_16", template_type="pz_3d_isometric")
        self.assertTrue(res["valid"], res["issues"])
        d1 = res["sanitized_script"]["scenes"][0]["director"]
        d2 = res["sanitized_script"]["scenes"][1]["director"]

        self.assertEqual(len(d1), 14)
        self.assertEqual(d1["room_id"], "forest_main")
        self.assertEqual(d1["lighting"], "daylight")
        self.assertEqual(d1["character_action"], "run")
        self.assertEqual(d1["character_facing"], "camera_3_4")
        self.assertEqual(d1["hand_item"], "none")
        self.assertEqual(d1["focal_object"], "campfire")
        self.assertEqual(d1["weather"], "rain_day")
        self.assertEqual(len(d1["props_tags"]), 4)
        self.assertNotIn("[pausa]", d1["visual_beats"])

        self.assertEqual(d2["lighting"], "flashlight_dark")
        self.assertEqual(d2["weather"], "none")
        self.assertEqual(d2["props_tags"], ["crates", "generator"])

        # 2) Retrocompatibilidade com roteiro legado sem `director`
        legacy = {
            "title": "Teste Legado",
            "scenes": [
                {"id": "1", "narration": "A horta garante comida fresca durante toda a semana.", "headline": "HORTA"}
            ],
        }
        val_legacy = script_guard.validate_script(legacy, video_format="long_16_9")
        self.assertNotIn("director", val_legacy["sanitized_script"]["scenes"][0])
        self.assertEqual(val_legacy["sanitized_script"]["scenes"][0]["environment"], "vegetable_garden")

        # Enrich garante director mesmo em roteiro legado
        enriched_legacy = script_guard.validate_and_enrich_script(legacy, video_format="long_16_9")
        self.assertIn("director", enriched_legacy["sanitized_script"]["scenes"][0])
        self.assertEqual(enriched_legacy["sanitized_script"]["scenes"][0]["director"]["environment"], "vegetable_garden")

    def test_director_priority_over_narration_regex(self):
        idx = _load_real_or_synthetic_pz_index()
        # A narração fala de "cozinha e micro-ondas", mas o `director` manda explicitamente `bunker_basement`!
        sc = {
            "id": "1",
            "narration": "Diferente da cozinha com micro-ondas, aqui embaixo o ar é gelado.",
            "environment": "safehouse_kitchen",
            "director": {
                "room_id": "bunker_override",
                "environment": "bunker_basement",
                "time_of_day": "night",
                "lighting": "flashlight_dark",
                "camera_framing": "low_tension",
                "character_action": "shove",
                "character_facing": "camera_3_4",
                "hand_item": "crowbar",
                "focal_object": "crates",
                "hazard_state": "none",
                "weather": "none",
                "props_tags": ["crates", "generator"],
                "visual_beats": "Sobrevivente empurrando ameaça no bunker.",
            },
        }
        bible = diorama_layout.build_video_director_bible([sc], index=idx)
        with patch.object(diorama_layout, "extract_tiles_by_prefixes", side_effect=_fake_extract):
            pl = diorama_layout.build_diorama_plan(sc, index=idx, world_state=bible, scene_index=0)
        self.assertEqual(pl["theme"], "bunker_basement")
        self.assertEqual(pl["room_id"], "bunker_override")
        self.assertTrue(pl["director_applied"])
        self.assertEqual(pl["lighting"], "flashlight_dark")
        self.assertEqual(pl["hand_item"], "crowbar")

        # Teste helper de ação direta no blender_renderer
        with tempfile.TemporaryDirectory() as tmp:
            fake_push = os.path.join(tmp, "Bob_Shove.X")
            with open(fake_push, "w", encoding="utf-8") as fh:
                fh.write("xof")
            cat = {"categories": {"push": [{"name": "Bob_Shove", "path": fake_push, "category": "push"}]}}
            picked = blender_renderer._pick_pz_anim_from_director_action("survivor", "shove", cat, scene_index=0)
            self.assertEqual(picked["name"], "Bob_Shove")

    def test_demo_script_pz_includes_valid_director(self):
        demo = script_generator.build_demo_script(
            {"nome": "Canal PZ", "formato": "9:16"},
            "Erro na Primeira Noite",
            template_type="pz_3d_isometric",
            video_format="short_9_16",
        )
        self.assertGreaterEqual(len(demo["scenes"]), 2)
        for sc in demo["scenes"]:
            self.assertIn("director", sc)
            self.assertEqual(len(sc["director"]), 14)
            self.assertIn(sc["director"]["environment"], script_guard.VALID_DIRECTOR_ENVIRONMENTS)

    def test_auto_promote_pz_cutscene_wall_wood_window_zombie_count_and_no_glitch(self):
        from core.video_factory import pipeline, remotion_renderer, sfx_organizer, visual_presets

        # 1) Promoção automática para pz_cutscene no template PZ
        self.assertEqual(
            pipeline._resolve_effective_scene_mode("realistic", "pz_3d_isometric", protagonist_character_id="diaz_copia"),
            "pz_cutscene",
        )
        self.assertEqual(
            pipeline._resolve_effective_scene_mode(
                "realistic",
                "pz_3d_isometric",
                script_obj={"scenes": [{"id": "1", "director": {"environment": "safehouse_kitchen"}}]},
            ),
            "pz_cutscene",
        )
        self.assertEqual(
            pipeline._resolve_effective_scene_mode("realistic", "dna_2d", protagonist_character_id="diaz_copia"),
            "realistic",
        )

        # 2) Alias wall_wood -> wall e janela automática por character_facing == 'window'
        idx = _load_real_or_synthetic_pz_index()
        sc_kitchen = {
            "id": "4",
            "narration": "As chamas engolem a madeira.",
            "director": {
                "room_id": "kitchen_01",
                "environment": "safehouse_kitchen",
                "time_of_day": "night",
                "lighting": "fire_glow",
                "camera_framing": "low_tension",
                "character_action": "walk",
                "character_facing": "window",
                "hand_item": "crowbar",
                "focal_object": "wall_wood",
                "hazard_state": "fire_spreading",
                "weather": "none",
                "props_tags": [],
                "visual_beats": "Fogo na parede de madeira.",
            },
        }
        bible = diorama_layout.build_video_director_bible([sc_kitchen], index=idx)
        self.assertIn("window", bible["env_wall_features"]["kitchen_01"])
        with patch.object(diorama_layout, "extract_tiles_by_prefixes", side_effect=_fake_extract):
            pl = diorama_layout.build_diorama_plan(sc_kitchen, index=idx, world_state=bible, scene_index=0)
        self.assertTrue(pl["has_window"])
        self.assertTrue(pl["effects"]["fire"])
        # No mapa real a âncora vem do que existe no tile do perigo; sem região, do objeto focal
        fx = pl["effects"]
        if "fire_prop_depth" in fx:
            self.assertEqual(fx["fire_anchor_type"] == "countertop", fx["fire_prop_depth"] is not None)
            self.assertIn(fx["fire_anchor_type"], ("countertop", "floor"))
        else:
            self.assertEqual(fx["fire_anchor_type"], "wall")

        # 3) Repasse/cálculo de zombie_count em build_remotion_props e pick_sfx_for_video
        props = remotion_renderer.build_remotion_props(
            channel={"nome": "Canal PZ", "formato": "9:16"},
            script={"title": "Teste", "scenes": [{"id": "s1", "narration": "Os zumbis cercam a rua inteira!", "duration_sec": 3.0}]},
            tts_result={"total_duration_sec": 3.0, "captions": []},
            audio_url="http://127.0.0.1/a.wav",
            broll_map={},
            fps=30,
            video_format="short_9_16",
        )
        self.assertGreaterEqual(props["scenes"][0]["zombie_count"], 1)

        with tempfile.TemporaryDirectory() as tmp:
            js_file = os.path.join(tmp, "js.ogg")
            with open(js_file, "wb") as fh:
                fh.write(b"OggS")
            fake_pz_cat = {
                "total": 1,
                "categories": {
                    "pz_jumpscare": [{"id": "js", "name": "js", "category": "pz_jumpscare", "path": js_file, "duration_sec": 0.8}]
                },
            }
            evs = sfx_organizer.pick_sfx_for_video(
                scenes=[{"id": "s1", "narration": "Todos os zumbis da rua vieram!", "start_frame": 0, "duration_frames": 90, "director": {"hazard_state": "none", "character_action": "run"}}],
                fps=30,
                template_type="pz_3d_isometric",
                sfx_dir=tmp,
                scene_mode="pz_cutscene",
                pz_catalog=fake_pz_cat,
                total_duration_frames=90,
            )
            self.assertEqual([e["category"] for e in evs], ["pz_jumpscare"])

        # 4) cutGlitchFrames zerado no pz_dark_isometric
        self.assertEqual(visual_presets.VISUAL_PRESETS["pz_dark_isometric"]["motion"]["cutGlitchFrames"], 0)


if __name__ == "__main__":
    unittest.main()
