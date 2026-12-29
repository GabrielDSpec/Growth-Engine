"""Testes do Diorama 2.5D dinâmico por cena, moodles contextuais, frame 0, CORS e anti-timeout Blender."""

import io
import os
import tempfile
import unittest
from unittest import mock

from core.video_factory import blender_renderer as br
from core.video_factory import diorama_layout as dl
from core.video_factory import remotion_renderer as rr
from core.video_factory import script_guard as guard


def _make_synthetic_pz_index() -> dict:
    sprites = {
        "floors_interior_tilesandwood_01_0": {"category": "floors", "w": 128, "h": 64, "offX": 0, "offY": 192, "def": None},
        "blends_street_01_0": {"category": "street", "w": 128, "h": 64, "offX": 0, "offY": 192, "def": None},
        "walls_exterior_house_01_0": {"category": "walls", "w": 66, "h": 226, "offX": 0, "offY": 30, "def": None},
        "walls_exterior_house_01_1": {"category": "walls", "w": 66, "h": 226, "offX": 60, "offY": 30, "def": None},
        "walls_exterior_house_01_2": {"category": "walls", "w": 126, "h": 226, "offX": 0, "offY": 30, "def": None},
        "walls_exterior_house_01_9": {"category": "walls", "w": 66, "h": 226, "offX": 60, "offY": 30, "def": None},
        "walls_exterior_house_01_10": {"category": "walls", "w": 66, "h": 226, "offX": 0, "offY": 30, "def": None},
        "fixtures_windows_01_1": {"category": "other", "w": 66, "h": 226, "offX": 60, "offY": 30, "def": {"custom_name": "Window", "facing": "N"}},
        "fixtures_counters_01_11": {
            "category": "other", "w": 66, "h": 128, "offX": 0, "offY": 128,
            "def": {"custom_name": "Counter", "group_name": "White", "facing": "S", "room_tags": ["container:counter"]},
        },
        "appliances_cooking_01_25": {
            "category": "appliances", "w": 60, "h": 80, "offX": 0, "offY": 100,
            "def": {"custom_name": "Microwave", "group_name": "White", "facing": "S", "room_tags": ["container:microwave"]},
        },
        "appliances_cooking_01_1": {
            "category": "appliances", "w": 66, "h": 140, "offX": 0, "offY": 116,
            "def": {"custom_name": "Stove", "group_name": "White", "facing": "S", "room_tags": ["container:stove"]},
        },
        "appliances_refrigeration_01_1": {
            "category": "appliances", "w": 66, "h": 190, "offX": 0, "offY": 66,
            "def": {"custom_name": "Fridge", "group_name": "White", "facing": "S", "room_tags": ["container:fridge"]},
        },
        "furniture_seating_indoor_01_0": {
            "category": "furniture", "w": 66, "h": 120, "offX": 0, "offY": 130,
            "def": {"custom_name": "Couch", "group_name": "Green", "facing": "S", "sprite_grid_pos": [0, 0], "room_tags": ["livingRoom"]},
        },
        "furniture_seating_indoor_01_1": {
            "category": "furniture", "w": 66, "h": 120, "offX": 0, "offY": 130,
            "def": {"custom_name": "Couch", "group_name": "Green", "facing": "S", "sprite_grid_pos": [1, 0], "room_tags": ["livingRoom"]},
        },
        "carpentry_01_16": {
            "category": "other", "w": 66, "h": 120, "offX": 0, "offY": 130,
            "def": {"custom_name": "Crate", "group_name": "", "facing": None, "room_tags": ["container:crate"]},
        },
    }
    return {"total_tiles": len(sprites), "sprites": sprites}


class DynamicDioramaAndMoodlesTests(unittest.TestCase):
    def test_extract_scene_elements_ptbr_semantic(self):
        el_kitchen = dl.extract_scene_elements({
            "headline": "A ARMADILHA DO MICRO-ONDAS",
            "narration": "Panela de metal no micro-ondas solta faísca e incendeia a cozinha inteira.",
            "environment": "safehouse_kitchen",
        })
        self.assertIn("microwave", el_kitchen["objects"])
        self.assertIn("counter", el_kitchen["objects"])
        self.assertIn("stove", el_kitchen["objects"])
        self.assertTrue(el_kitchen["effects"]["fire"])
        self.assertTrue(el_kitchen["effects"]["smoke"])
        self.assertFalse(el_kitchen["effects"]["rain"])

        el_escape = dl.extract_scene_elements({
            "headline": "FUGIR OU PERDER TUDO",
            "narration": "Se o fogo subiu pro corredor, abra a porta e pule a janela na rua chuvosa.",
            "environment": "street_night",
        })
        self.assertIn("window", el_escape["wall_features"])
        self.assertIn("door", el_escape["wall_features"])
        self.assertTrue(el_escape["effects"]["rain"])

    def test_build_diorama_plan_is_scene_specific_and_collision_free(self):
        idx = _make_synthetic_pz_index()

        def _fake_extract(tile_names, **_kw):
            return {"tiles": {name: f"C:/fake/{name}.png" for name in tile_names}, "extracted_count": len(tile_names), "cached_count": 0}

        with mock.patch.object(dl, "extract_tiles_by_prefixes", side_effect=_fake_extract):
            plan_kitchen = dl.build_diorama_plan(
                scene={
                    "headline": "ARMADILHA DO MICRO-ONDAS",
                    "narration": "Metal no micro-ondas solta faísca na cozinha e gera fogo.",
                    "environment": "safehouse_kitchen",
                },
                index=idx,
            )
            plan_escape = dl.build_diorama_plan(
                scene={
                    "headline": "PULE A JANELA",
                    "narration": "Abra a porta do corredor e pule a janela para a sala.",
                    "environment": "safehouse_living",
                },
                index=idx,
            )

        # Micro-ondas posicionado sobre balcão em camada superior (> 3.0)
        mw = [p for p in plan_kitchen["placements"] if p["name"] == "Microwave_0"]
        self.assertEqual(len(mw), 1)
        self.assertGreater(mw[0]["layer"], 3.0)
        self.assertTrue(plan_kitchen["effects"]["fire"])

        # Janela substituindo segmento de parede quando citada na fala
        win_walls = [p for p in plan_escape["placements"] if p["kind"] == "wall_window"]
        self.assertEqual(len(win_walls), 1)

        # Célula do personagem livre (não colide com móveis de chão)
        occ = {(p["gx"], p["gy"]) for p in plan_kitchen["placements"] if p["layer"] >= 3.0 and p["kind"] != "countertop"}
        self.assertNotIn(tuple(plan_kitchen["character_cell"]), occ)

        # Layout hash diferente entre cenas distintas do mesmo roteiro
        self.assertNotEqual(plan_kitchen["layout_hash"], plan_escape["layout_hash"])

    def test_contextual_moodles_filter_false_positives_and_limit_to_two(self):
        # Sem menção -> []
        self.assertEqual(
            guard.filter_contextual_moodles(["panic", "exhausted"], "Tenha água no inventário principal para apagar o fogo.", "TRUQUE DA BASE"),
            [],
        )
        # Sem falso positivo de "dor" em "corredor"/"extintor" e de "sede" em "água para apagar fogo"
        self.assertEqual(
            guard.filter_contextual_moodles(
                ["pain", "thirst"],
                "Pegue o extintor no corredor e use água para apagar o fogo.",
                "CORREDOR EM CHAMAS",
            ),
            [],
        )
        # Mantém apenas os explicitamente citados (máx. 2)
        kept = guard.filter_contextual_moodles(
            ["panic", "bleeding", "exhausted"],
            "Em pânico, o jogador sofre queimaduras e fica exausto.",
            "ALERTA",
            max_moodles=2,
        )
        self.assertEqual(kept, ["panic", "bleeding"])

    def test_build_remotion_props_forces_scene0_at_frame_zero(self):
        props = rr.build_remotion_props(
            channel={"nome": "Canal PZ", "formato": "9:16", "dna_config_json": "{}"},
            script={
                "title": "Teste Frame Zero",
                "scenes": [
                    {"id": "1", "narration": "Abertura imediata.", "visual_type": "hook", "headline": "INÍCIO"},
                    {"id": "2", "narration": "Segunda cena.", "visual_type": "info", "headline": "MEIO"},
                ],
            },
            tts_result={
                "total_duration_sec": 6.0,
                "scenes_timing": [
                    {"start_sec": 0.22, "duration_sec": 2.78},
                    {"start_sec": 3.0, "duration_sec": 3.0},
                ],
                "captions": [],
            },
            audio_url="http://127.0.0.1:9999/audio.wav",
        )
        self.assertEqual(props["scenes"][0]["start_frame"], 0)
        self.assertGreaterEqual(props["scenes"][0]["duration_frames"], 83)

    def test_asset_handler_sends_cors_headers(self):
        captured = {}

        handler = object.__new__(rr._QuietAssetHandler)
        handler._headers_buffer = []
        handler.send_header = lambda k, v: captured.__setitem__(k, v)
        with mock.patch("http.server.SimpleHTTPRequestHandler.end_headers", return_value=None):
            handler.end_headers()
        self.assertEqual(captured.get("Access-Control-Allow-Origin"), "*")
        self.assertIn("GET", captured.get("Access-Control-Allow-Methods", ""))

    def test_blender_renderer_selects_still_vs_loop_and_records_warnings(self):
        with tempfile.TemporaryDirectory() as tmp:
            recorded_specs = []

            def _fake_subproc(cmd, **_kw):
                spec_path = cmd[-1]
                import json
                with open(spec_path, "r", encoding="utf-8") as fh:
                    sp = json.load(fh)
                recorded_specs.append(sp)
                if len(recorded_specs) == 1:
                    # Cena 1 (estática -> still .jpg)
                    target = sp["output_image"]
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    with open(target, "wb") as out:
                        out.write(b"\xff\xd8\xffFAKEJPG")
                    return mock.MagicMock(returncode=0, stdout="", stderr="")
                # Cena 2 falha intencionalmente para validar blender_warnings sem descartar cena 1
                return mock.MagicMock(returncode=1, stdout="", stderr="erro simulado")

            scenes = [
                {"id": "c1", "headline": "SALA LIMPA", "narration": "Uma sala vazia e calma.", "environment": "safehouse_living", "duration_frames": 150},
                {"id": "c2", "headline": "MICRO-ONDAS EM CHAMAS", "narration": "O micro-ondas pegou fogo na cozinha!", "environment": "safehouse_kitchen", "duration_frames": 180},
            ]
            with (
                mock.patch.object(br, "find_blender_executable", return_value="blender.exe"),
                mock.patch.object(br, "prepare_diorama_tile_kit", return_value={"floor_interior": "a.png"}),
                mock.patch.object(br, "resolve_active_3d_models", return_value={}),
                mock.patch.object(br, "scan_mixamo_animations", return_value=[]),
                mock.patch.object(br, "build_diorama_plan", side_effect=[
                    {"theme": "safehouse_living", "placements": [], "effects": {"fire": False, "rain": False}, "character_cell": [2, 2], "layout_hash": "h1"},
                    {"theme": "safehouse_kitchen", "placements": [], "effects": {"fire": True, "rain": False}, "character_cell": [2, 2], "layout_hash": "h2"},
                ]),
                mock.patch("subprocess.run", side_effect=_fake_subproc),
            ):
                res = br.render_scenes_with_blender(
                    scenes=scenes,
                    job_dir=tmp,
                    width=1080,
                    height=1920,
                    fps=30,
                    scene_mode="diorama_pz",
                )

            self.assertEqual(recorded_specs[0]["render_mode"], "still")
            self.assertEqual(recorded_specs[1]["render_mode"], "loop")
            self.assertEqual(recorded_specs[1]["loop_frames"], 36)
            self.assertEqual(len(res["blender_warnings"]), 1)
            self.assertEqual(res["failed_scenes"], [1])
            self.assertIn("c1", res["scene_video_map"])
            self.assertTrue(res["scene_video_map"]["c1"].endswith(".jpg"))


if __name__ == "__main__":
    unittest.main()
