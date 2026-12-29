"""Testes unitários do estilo visual `pz_cutscene` (skins reais, extrator .X->.OBJ, layout e rotas)."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from core.video_factory import blender_renderer, diorama_layout, pz_pack_reader, pz_skin_compositor, storage

BLENDER_STUDIO_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "blender_studio"))
if BLENDER_STUDIO_DIR not in sys.path:
    sys.path.insert(0, BLENDER_STUDIO_DIR)
import mixamo_utils  # noqa: E402


def _make_synthetic_game_dir(root: Path) -> Path:
    body_dir = root / "media" / "textures" / "Body"
    shirts_dir = root / "media" / "textures" / "Clothes" / "Shirt_Tshirt_Textures"
    pants_dir = root / "media" / "textures" / "Clothes" / "SuitTrousers"
    blood_dir = root / "media" / "textures" / "BloodTextures"
    skinned_dir = root / "media" / "models_X" / "Skinned"
    for d in (body_dir, shirts_dir, pants_dir, blood_dir, skinned_dir):
        d.mkdir(parents=True, exist_ok=True)

    # Animais que DEVEM ser ignorados pelo filtro
    Image.new("RGBA", (256, 256), (120, 80, 60, 255)).save(body_dir / "Bull_Body01.png")
    Image.new("RGBA", (256, 256), (255, 255, 255, 255)).save(body_dir / "Cow_Holstein.png")

    # Corpos humanos e zumbi válidos
    Image.new("RGBA", (256, 256), (220, 180, 150, 255)).save(body_dir / "MaleBody01.png")
    Image.new("RGBA", (256, 256), (130, 155, 120, 255)).save(body_dir / "M_ZedBody01.png")

    # Camisa e calça com alfa transparente (parte inferior / superior)
    shirt = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    shirt.paste((40, 90, 190, 255), (40, 40, 200, 120))
    shirt.save(shirts_dir / "Tshirt_Blue.png")

    pants = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    pants.paste((60, 55, 50, 255), (50, 130, 200, 240))
    pants.save(pants_dir / "TrousersMesh_SuitDark.png")

    # Máscara de sangue em modo P/L (fundo preto, mancha clara)
    blood_mask = Image.new("L", (256, 256), 0)
    blood_mask.paste(220, (80, 70, 150, 130))
    blood_mask.save(blood_dir / "BloodMaskChest.png")

    # Arquivo .X ASCII sintético com template Mesh antes do bloco Mesh real + quad + UV
    sample_x = """xof 0303txt 0032
template Mesh {
 <3d82ab44-62da-11cf-ab39-0020af71e433>
 DWORD nVertices;
 array Vector vertices[nVertices];
}
template MeshTextureCoords {
 <f6f23f40-7686-11cf-8f52-0040333594a3>
 DWORD nTextureCoords;
 array Coords2d textureCoords[nTextureCoords];
}
Frame Scene_Root {
 Mesh Body {
  4;
  0.000000;0.000000;0.000000;,
  1.000000;0.000000;0.000000;,
  1.000000;1.000000;0.000000;,
  0.000000;1.000000;0.000000;;
  1;
  4;0,1,2,3;;
  MeshTextureCoords c1 {
   4;
   0.100000;0.200000;,
   0.900000;0.200000;,
   0.900000;0.800000;,
   0.100000;0.800000;;
  }
 }
}
"""
    (skinned_dir / "MaleBody.x").write_text(sample_x, encoding="latin-1")
    return root


class TestPzSkinCompositorAndExporter(unittest.TestCase):
    def test_scan_filters_animals_and_counts_clothes(self):
        with tempfile.TemporaryDirectory() as tmp:
            game_dir = _make_synthetic_game_dir(Path(tmp) / "pz")
            res = pz_skin_compositor.scan_pz_character_textures(game_dir=str(game_dir))
            self.assertTrue(res["game_detected"])
            self.assertEqual(len(res["human_bodies"]), 1)
            self.assertEqual(len(res["zombie_bodies"]), 1)
            self.assertEqual(len(res["shirts"]), 1)
            self.assertEqual(len(res["pants"]), 1)
            self.assertEqual(len(res["blood_overlays"]), 1)
            self.assertEqual(res["total_body_textures"], 2)
            self.assertEqual(res["total_clothes_textures"], 2)

    def test_build_skin_composition_difference_and_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            game_dir = _make_synthetic_game_dir(Path(tmp) / "pz")
            cache_dir = Path(tmp) / "cache"
            surv_path = pz_skin_compositor.build_pz_character_skin(
                role="survivor", variant=0, bloody=False, game_dir=str(game_dir), cache_dir=str(cache_dir)
            )
            zom_path = pz_skin_compositor.build_pz_character_skin(
                role="zombie", variant=0, bloody=True, game_dir=str(game_dir), cache_dir=str(cache_dir)
            )
            self.assertIsNotNone(surv_path)
            self.assertIsNotNone(zom_path)
            assert surv_path and zom_path
            self.assertTrue(os.path.isfile(surv_path))
            self.assertTrue(os.path.isfile(zom_path))

            with Image.open(surv_path) as sim, Image.open(zom_path) as zim:
                self.assertEqual(sim.mode, "RGBA")
                self.assertEqual(sim.size, (256, 256))
                self.assertEqual(zim.size, (256, 256))
                # Área do rosto/pele não coberta por roupa deve diferir entre survivor e zombie
                self.assertNotEqual(sim.getpixel((10, 10)), zim.getpixel((10, 10)))
                # Máscara de sangue (80..150, 70..130) deve deixar tom avermelhado no zumbi
                sr, sg, sb, _ = sim.getpixel((100, 100))
                zr, zg, zb, _ = zim.getpixel((100, 100))
                self.assertNotEqual((sr, sg, sb), (zr, zg, zb))
                self.assertGreater(zr, zg)

            # Hit de cache na 2ª chamada (mesmo caminho e mtime)
            mtime_before = os.stat(surv_path).st_mtime_ns
            surv_path_2 = pz_skin_compositor.build_pz_character_skin(
                role="survivor", variant=0, bloody=False, game_dir=str(game_dir), cache_dir=str(cache_dir)
            )
            self.assertEqual(surv_path, surv_path_2)
            self.assertEqual(mtime_before, os.stat(surv_path_2).st_mtime_ns)

    def test_build_skin_missing_game_dir_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "nao_existe"
            res = pz_skin_compositor.build_pz_character_skin(
                role="survivor", game_dir=str(missing), cache_dir=str(Path(tmp) / "cache")
            )
            self.assertIsNone(res)

    def test_parse_and_export_directx_ascii_to_obj(self):
        with tempfile.TemporaryDirectory() as tmp:
            game_dir = _make_synthetic_game_dir(Path(tmp) / "pz")
            out_dir = Path(tmp) / "meshes"
            res = pz_skin_compositor.export_pz_body_to_obj(game_dir=str(game_dir), out_dir=str(out_dir))
            self.assertTrue(res["ok"])
            self.assertTrue(os.path.isfile(res["male_obj"]))
            obj_text = Path(res["male_obj"]).read_text(encoding="utf-8")
            # Quad deve ser triangulado em 2 faces; UV deve inverter V (1.0 - 0.2 = 0.8)
            self.assertIn("v 0.000000 0.000000 0.000000", obj_text)
            self.assertIn("vt 0.100000 0.800000", obj_text)
            self.assertIn("f 1/1 2/2 3/3", obj_text)
            self.assertIn("f 1/1 3/3 4/4", obj_text)

    def test_reject_binary_directx_x(self):
        with self.assertRaises(ValueError):
            pz_skin_compositor.parse_directx_ascii_mesh("xof 0303bin 0032\x00\x01")

    def test_detect_pz_rigged_meshes(self):
        with tempfile.TemporaryDirectory() as tmp:
            extra_root = Path(tmp) / "modelos3d"
            chars_dir = extra_root / "mixamo" / "characters"
            chars_dir.mkdir(parents=True, exist_ok=True)
            fake_fbx = chars_dir / "pz_male_base.fbx"
            fake_fbx.write_bytes(b"0" * 16384)
            detected = pz_skin_compositor.detect_pz_rigged_meshes(extra_root=str(extra_root))
            self.assertEqual(detected["male"], str(fake_fbx))
            self.assertEqual(detected["any"], str(fake_fbx))

    def test_scene_mode_pz_cutscene_and_cache_hash(self):
        self.assertEqual(blender_renderer.normalize_scene_mode("pz_cutscene"), "pz_cutscene")
        self.assertTrue(blender_renderer.is_diorama_scene_mode("pz_cutscene"))
        h_dio = blender_renderer.compute_blender_scene_hash(
            scene_spec={"id": "s1"},
            preset={"id": "pz"},
            model_paths={},
            hdri_path="",
            width=1080,
            height=1920,
            fps=24,
            script_version="2.3",
            scene_mode="diorama_pz",
        )
        h_cut = blender_renderer.compute_blender_scene_hash(
            scene_spec={"id": "s1"},
            preset={"id": "pz"},
            model_paths={},
            hdri_path="",
            width=1080,
            height=1920,
            fps=24,
            script_version="2.3",
            scene_mode="pz_cutscene",
        )
        self.assertNotEqual(h_dio, h_cut)

    def test_diorama_zombie_cells_distinct_from_survivor(self):
        # Spawn estritamente fiel ao roteiro: pânico/fogo/fuga sem citar zumbi => 0 zumbis
        self.assertEqual(diorama_layout._detect_zombie_count({"narration": "Apenas uma geladeira calma."}), 0)
        self.assertEqual(diorama_layout._detect_zombie_count({"narration": "Fuga em pânico no corredor com fogo!"}), 0)
        self.assertEqual(diorama_layout._detect_zombie_count({"narration": "Um zumbi apareceu na janela."}), 1)
        self.assertEqual(diorama_layout._detect_zombie_count({"narration": "Uma horda de zumbis cercou a casa."}), 2)

        with tempfile.TemporaryDirectory() as tmp:
            fake_idx = {
                "total_tiles": 2,
                "sprites": {
                    "floors_interior_tilesandwood_01_0": {"category": "floors", "w": 128, "h": 256, "offX": 0, "offY": 0},
                    "blends_street_01_0": {"category": "street", "w": 128, "h": 256, "offX": 0, "offY": 0},
                },
            }
            with patch.object(
                diorama_layout,
                "extract_tiles_by_prefixes",
                return_value={"tiles": {}, "extracted_count": 0, "cached_count": 0},
            ):
                plan = diorama_layout.build_diorama_plan(
                    scene={"narration": "Uma horda de zumbis cercou a cozinha!", "scene_mood": "urgent"},
                    cache_dir=tmp,
                    index=fake_idx,
                )
            surv = tuple(plan["character_cell"])
            z_cells = [tuple(c) for c in plan["zombie_cells"]]
            self.assertEqual(len(z_cells), 2)
            self.assertNotIn(surv, z_cells)
            self.assertEqual(len(set(z_cells)), len(z_cells))

    def test_video_world_state_keeps_same_kitchen_and_protagonist(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_idx = {
                "total_tiles": 6,
                "sprites": {
                    "floors_interior_tilesandwood_01_1": {"category": "floors", "w": 128, "h": 256, "offX": 0, "offY": 0},
                    "blends_street_01_0": {"category": "street", "w": 128, "h": 256, "offX": 0, "offY": 0},
                    "walls_exterior_house_01_1": {"category": "walls", "w": 64, "h": 220, "offX": 64, "offY": 0},
                    "appliances_cooking_01_0": {"category": "appliances", "w": 64, "h": 128, "offX": 0, "offY": 0, "def": {"facing": "S", "custom_name": "Microwave", "room_tags": ["container:microwave"]}},
                    "appliances_cooking_01_1": {"category": "appliances", "w": 64, "h": 128, "offX": 0, "offY": 0, "def": {"facing": "S", "custom_name": "Counter", "room_tags": ["container:counter"]}},
                    "appliances_refrigeration_01_0": {"category": "appliances", "w": 64, "h": 128, "offX": 0, "offY": 0, "def": {"facing": "S", "custom_name": "Fridge", "room_tags": ["container:fridge"]}},
                },
            }
            sc1 = {"id": "1", "environment": "safehouse_kitchen", "scene_mood": "urgent", "narration": "Uma lata destruiu meses na cozinha."}
            sc2 = {"id": "2", "environment": "safehouse_kitchen", "scene_mood": "tense", "narration": "O micro-ondas solta faísca e pega fogo em pânico!"}
            ws = diorama_layout.build_video_world_state([sc1, sc2], index=fake_idx)
            self.assertEqual(ws["protagonist_variant"], 0)
            with patch.object(
                diorama_layout,
                "extract_tiles_by_prefixes",
                side_effect=lambda tile_names=(), **kw: {"tiles": {n: f"{n}.png" for n in tile_names}, "extracted_count": 0, "cached_count": 0},
            ):
                p1 = diorama_layout.build_diorama_plan(scene=sc1, cache_dir=tmp, index=fake_idx, world_state=ws, scene_index=0)
                p2 = diorama_layout.build_diorama_plan(scene=sc2, cache_dir=tmp, index=fake_idx, world_state=ws, scene_index=1)
            coords1 = [(p["name"], p["sprite"], p["gx"], p["gy"]) for p in p1["placements"]]
            coords2 = [(p["name"], p["sprite"], p["gx"], p["gy"]) for p in p2["placements"]]
            self.assertEqual(coords1, coords2)
            self.assertEqual(p1["zombie_count"], 0)
            self.assertEqual(p2["zombie_count"], 0)
            self.assertFalse(p1["effects"]["fire"])
            self.assertTrue(p2["effects"]["fire"])
            self.assertEqual((p2["effects"]["focal_gx"], p2["effects"]["focal_gy"]), (1, 0))
            self.assertLess(p2["camera_zoom_mult"], p1["camera_zoom_mult"])

    def test_strip_root_motion_rescales_vertical_bob_rotated_armature(self):
        class _FakeKP:
            def __init__(self, x, y):
                self.co = [x, y]
                self.handle_left = [x, y]
                self.handle_right = [x, y]

        class _FakeFC:
            def __init__(self, dp, idx, vals):
                self.data_path = dp
                self.array_index = idx
                self.keyframe_points = [_FakeKP(i + 1, v) for i, v in enumerate(vals)]

            def update(self):
                pass

        class _FakeAction:
            def __init__(self, fcs):
                self.fcurves = fcs

        class _FakeBone:
            def __init__(self, name, h, t):
                self.name = name
                self.head_local = h
                self.tail_local = t

        class _FakeArm:
            def __init__(self):
                self.data = type("D", (), {"bones": [_FakeBone("mixamorig:Hips", (0, 0, 0), (0, 1.0, 0))]})()

        # Simula Armature rotacionada 90° em X (eixo vertical local = 1) com bob gigante (7.6 em rig de 1.0)
        fc_x = _FakeFC('pose.bones["mixamorig:Hips"].location', 0, [0.5, 2.0, 3.5])
        fc_y = _FakeFC('pose.bones["mixamorig:Hips"].location', 1, [-17.1, -9.5, -17.1])
        fc_z = _FakeFC('pose.bones["mixamorig:Hips"].location', 2, [1.0, 4.0, 9.0])
        act = _FakeAction([fc_x, fc_y, fc_z])
        with patch.object(mixamo_utils, "detect_vertical_local_axis", return_value=1):
            locked = mixamo_utils.strip_root_motion_xy(act, armature=_FakeArm())
        self.assertEqual(locked, 2)
        self.assertEqual([kp.co[1] for kp in fc_x.keyframe_points], [0.5, 0.5, 0.5])
        self.assertEqual([kp.co[1] for kp in fc_z.keyframe_points], [1.0, 1.0, 1.0])
        y_vals = [kp.co[1] for kp in fc_y.keyframe_points]
        self.assertLessEqual(max(y_vals) - min(y_vals), 0.05)

    def test_remotion_cli_uses_h264_yuv420p_bt709_flags(self):
        src = Path("core/video_factory/remotion_renderer.py").read_text(encoding="utf-8")
        for flag in ("--codec=h264", "--pixel-format=yuv420p", "--crf=17", "--color-space=bt709"):
            self.assertIn(flag, src)

    def test_mixamo_utils_noop_outside_blender(self):
        info = mixamo_utils.apply_pz_cutscene_style([], role="zombie", is_pz_native_mesh=False)
        self.assertEqual(info["mode"], "noop")
        self.assertEqual(info["tier"], 2)
        self.assertEqual(info["role"], "zombie")

    def test_pz_status_and_export_route_helpers(self):
        with tempfile.TemporaryDirectory() as tmp:
            game_dir = _make_synthetic_game_dir(Path(tmp) / "pz")
            cache_dir = Path(tmp) / "cache"
            st = pz_pack_reader.get_pz_status(game_dir=str(game_dir), cache_dir=str(cache_dir))
            self.assertIn("has_pz_rigged_mesh", st)
            self.assertIn("skin_textures_count", st)
            self.assertEqual(st["body_textures_count"], 2)
            self.assertEqual(st["clothes_textures_count"], 2)
            self.assertEqual(st["skin_textures_count"], 4)

    def test_routes_pz_export_base_mesh(self):
        from core.video_factory import routes as vf_routes

        captured = {}

        class DummyHandler:
            def _send_json(self, payload, status=200):
                captured["status"] = status
                captured["payload"] = payload

        with patch.object(
            vf_routes,
            "export_pz_body_to_obj",
            return_value={"ok": True, "male_obj": r"I:\PZ-Assets-Blender\meshes\pz_male_base.obj", "exported": []},
        ), patch.object(vf_routes, "get_pz_status", return_value={"has_pz_rigged_mesh": False}):
            handled = vf_routes.handle_video_factory_request(
                DummyHandler(), "POST", "/api/video-factory/pz/export-base-mesh", {}
            )
        self.assertTrue(handled)
        self.assertEqual(captured["status"], 200)
        self.assertTrue(captured["payload"]["ok"])
        self.assertIn("male_obj", captured["payload"])

    def test_storage_accepts_pz_cutscene_channel(self):
        with tempfile.TemporaryDirectory() as tmp:
            st_root = Path(tmp) / "vf_media"
            with patch.object(storage, "STORAGE_ROOT", str(st_root)):
                cid = storage.create_channel("Canal Cutscene Teste", scene_mode="pz_cutscene")
                try:
                    ch = storage.get_channel(cid, enriched=True)
                    assert ch is not None
                    self.assertEqual(ch["scene_mode"], "pz_cutscene")
                finally:
                    storage.delete_channel(cid)


class TestPzCutsceneRegressions(unittest.TestCase):
    def test_storage_normalize_scene_mode_centralized(self):
        self.assertEqual(storage.normalize_scene_mode("pz_cutscene"), "pz_cutscene")
        self.assertEqual(storage.normalize_scene_mode("diorama_pz"), "diorama_pz")
        self.assertEqual(storage.normalize_scene_mode("PZ_CUTSCENE"), "pz_cutscene")
        self.assertEqual(storage.normalize_scene_mode("invalido"), "realistic")
        self.assertEqual(storage.normalize_scene_mode(None), "realistic")

    def test_pipeline_preserves_pz_cutscene_at_render_call(self):
        # Confirma que pipeline.py não contém mais o filtro hardcoded que anulava pz_cutscene
        pipeline_src = Path("core/video_factory/pipeline.py").read_text(encoding="utf-8")
        self.assertNotIn('if eff_scene_mode not in {"realistic", "diorama_pz"}:', pipeline_src)
        self.assertIn("normalize_scene_mode", pipeline_src)

    def test_scene_video_map_no_collision_for_numeric_scene_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            job_dir = Path(tmp) / "job"
            clips_dir = job_dir / "blender_clips"
            clips_dir.mkdir(parents=True, exist_ok=True)
            scenes = [{"id": str(i + 1), "narration": f"Cena {i + 1}", "duration_frames": 90} for i in range(5)]

            def _fake_run(cmd, **kwargs):
                spec_path = cmd[-1]
                spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
                out_mp4 = Path(spec["output_mp4"])
                out_mp4.write_bytes(b"MP4" * 100)
                Path(f"{out_mp4}.loop_meta.json").write_text(
                    json.dumps({"rendered_frames": 36, "fps": 24, "loop_frames_30fps": 45}),
                    encoding="utf-8",
                )

                class _Res:
                    returncode = 0
                    stdout = ""
                    stderr = ""

                return _Res()

            with patch.object(blender_renderer, "find_blender_executable", return_value="blender.exe"), \
                 patch.object(blender_renderer, "resolve_active_3d_models", return_value={}), \
                 patch.object(blender_renderer, "scan_mixamo_animations", return_value=[]), \
                 patch.object(blender_renderer.subprocess, "run", side_effect=_fake_run):
                res = blender_renderer.render_scenes_with_blender(
                    scenes=scenes,
                    job_dir=str(job_dir),
                    width=1080,
                    height=1920,
                    fps=24,
                    scene_mode="realistic",
                    force_blender=True,
                )

            vmap = res["scene_video_map"]
            fmap = res["scene_clip_frames_map"]
            for i in range(5):
                expected_name = f"scene_{i + 1:02d}.mp4"
                self.assertTrue(vmap[f"idx_{i}"].endswith(expected_name))
                self.assertTrue(vmap[f"id_{i + 1}"].endswith(expected_name))
                self.assertTrue(vmap[str(i + 1)].endswith(expected_name))
                self.assertEqual(fmap[f"idx_{i}"], 45)

    def test_pick_mixamo_animation_avoids_backwards_and_catwalk(self):
        pool = [
            {"name": "Run Backwards", "path": r"I:\m\Run Backwards.fbx", "category": blender_renderer.classify_mixamo_animation_name("Run Backwards"), "is_mixamo": True},
            {"name": "Backward Walking Turn", "path": r"I:\m\Backward Walking Turn.fbx", "category": blender_renderer.classify_mixamo_animation_name("Backward Walking Turn"), "is_mixamo": True},
            {"name": "Catwalk Walk Forward HighKnees", "path": r"I:\m\Catwalk.fbx", "category": blender_renderer.classify_mixamo_animation_name("Catwalk Walk Forward HighKnees"), "is_mixamo": True},
            {"name": "Running", "path": r"I:\m\Running.fbx", "category": blender_renderer.classify_mixamo_animation_name("Running"), "is_mixamo": True},
            {"name": "walking", "path": r"I:\m\walking.fbx", "category": blender_renderer.classify_mixamo_animation_name("walking"), "is_mixamo": True},
            {"name": "Idle", "path": r"I:\m\Idle.fbx", "category": blender_renderer.classify_mixamo_animation_name("Idle"), "is_mixamo": True},
            {"name": "Drunk Walk", "path": r"I:\m\Drunk Walk.fbx", "category": blender_renderer.classify_mixamo_animation_name("Drunk Walk"), "is_mixamo": True},
            {"name": "Zombie Neck Bite", "path": r"I:\m\Zombie Neck Bite.fbx", "category": blender_renderer.classify_mixamo_animation_name("Zombie Neck Bite"), "is_mixamo": True},
        ]
        self.assertEqual(blender_renderer.classify_mixamo_animation_name("Run Backwards"), "other")
        self.assertEqual(blender_renderer.classify_mixamo_animation_name("Backward Walking Turn"), "other")
        self.assertEqual(blender_renderer.classify_mixamo_animation_name("Catwalk Walk Forward HighKnees"), "other")
        self.assertEqual(blender_renderer.classify_mixamo_animation_name("Drunk Walk"), "zombie_walk")

        self.assertEqual(
            blender_renderer.pick_mixamo_animation("survivor", {"scene_mood": "urgent"}, pool),
            r"I:\m\Running.fbx",
        )
        self.assertEqual(
            blender_renderer.pick_mixamo_animation("survivor", {"scene_mood": "calm"}, pool),
            r"I:\m\walking.fbx",
        )
        self.assertEqual(
            blender_renderer.pick_mixamo_animation("zombie", {"scene_mood": "urgent", "headline": "Perigo no corredor"}, pool),
            r"I:\m\Drunk Walk.fbx",
        )
        self.assertEqual(
            blender_renderer.pick_mixamo_animation("zombie", {"scene_mood": "urgent", "headline": "Ataque e mordida"}, pool),
            r"I:\m\Zombie Neck Bite.fbx",
        )

    def test_pz_male_base_priority_over_xbot_and_procedural(self):
        fake_assets = [
            {"name": "X Bot(1)", "path": r"I:\m\mixamo\X Bot(1).fbx", "rel_path": "mixamo/X Bot(1).fbx", "ext": ".fbx", "threejs_compatible": False},
            {"name": "zombie", "path": r"I:\m\procedural\zombie.glb", "rel_path": "procedural/zombie.glb", "ext": ".glb", "threejs_compatible": True},
            {"name": "pz_male_base", "path": r"I:\m\mixamo\characters\pz_male_base.fbx", "rel_path": "mixamo/characters/pz_male_base.fbx", "ext": ".fbx", "threejs_compatible": False},
        ]
        with patch.object(blender_renderer, "list_3d_models", return_value={r: [] for r in blender_renderer.VALID_3D_ROLES}), \
             patch.object(blender_renderer, "scan_extra_library", return_value=fake_assets):
            resolved = blender_renderer.resolve_active_3d_models(for_threejs=False)
        self.assertEqual(resolved["survivor"], r"I:\m\mixamo\characters\pz_male_base.fbx")
        self.assertEqual(resolved["zombie"], r"I:\m\mixamo\characters\pz_male_base.fbx")

    def test_compute_cyclic_loop_frames(self):
        # 33 frames (0..32) -> descarta último frame duplicado = 31 (dentro de 24..48)
        self.assertEqual(mixamo_utils.compute_cyclic_loop_frames((0.0, 32.0)), 31)
        # 17 frames (1..17) -> ciclo 15 -> multiplica por 2 = 30
        self.assertEqual(mixamo_utils.compute_cyclic_loop_frames((1.0, 17.0)), 30)
        # Muito longo (120 frames) -> teto 48
        self.assertEqual(mixamo_utils.compute_cyclic_loop_frames((0.0, 120.0)), 48)
        self.assertEqual(mixamo_utils.compute_cyclic_loop_frames(None, fallback=36), 36)

    def test_street_exterior_has_no_interior_furniture_and_skin_filters_junk(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_idx = {
                "total_tiles": 3,
                "sprites": {
                    "floors_interior_tilesandwood_01_0": {"category": "floors", "w": 128, "h": 256, "offX": 0, "offY": 0},
                    "blends_street_01_0": {"category": "street", "w": 128, "h": 256, "offX": 0, "offY": 0},
                    "walls_exterior_house_01_1": {"category": "walls", "w": 64, "h": 220, "offX": 64, "offY": 0},
                    "appliances_refrigeration_01_0": {"category": "appliances", "w": 64, "h": 128, "offX": 0, "offY": 0, "def": {"facing": "S", "room_tags": ["container:fridge"]}},
                    "furniture_seating_01_0": {"category": "furniture", "w": 64, "h": 128, "offX": 0, "offY": 0, "def": {"facing": "S", "custom_name": "Couch"}},
                },
            }
            with patch.object(
                diorama_layout,
                "extract_tiles_by_prefixes",
                side_effect=lambda tile_names=(), **kw: {"tiles": {n: f"{n}.png" for n in tile_names}, "extracted_count": 0, "cached_count": 0},
            ):
                plan = diorama_layout.build_diorama_plan(
                    scene={"environment": "street_night", "narration": "Fugindo pela rua escura."},
                    cache_dir=tmp,
                    index=fake_idx,
                )
            names = [p["name"] for p in plan["placements"]]
            self.assertEqual(plan["theme"], "street_exterior")
            self.assertFalse(any("Fridge" in n or "Stove" in n or "Couch" in n or "Counter" in n for n in names))

            game = Path(tmp) / "pz_junk"
            sdir = game / "media" / "textures" / "Clothes" / "Shirt_Tshirt_Textures"
            bdir = game / "media" / "textures" / "Body"
            sdir.mkdir(parents=True, exist_ok=True)
            bdir.mkdir(parents=True, exist_ok=True)
            Image.new("RGBA", (256, 256), (200, 170, 140, 255)).save(bdir / "MaleBody01.png")
            Image.new("RGBA", (256, 256), (0, 0, 0, 0)).save(sdir / "Vest_GarbageBags.png")
            Image.new("RGBA", (256, 256), (0, 0, 0, 0)).save(sdir / "Hoodie_CamoTree_UP.png")
            Image.new("RGBA", (256, 256), (0, 0, 0, 0)).save(sdir / "Hoodie_Olive_DOWN.png")
            scanned = pz_skin_compositor.scan_pz_character_textures(game_dir=str(game))
            shirt_names = [os.path.basename(p) for p in scanned["shirts"]]
            self.assertEqual(shirt_names, ["Hoodie_Olive_DOWN.png"])


if __name__ == "__main__":
    unittest.main()
