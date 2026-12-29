import json
import os
import tempfile
import threading
import time
import unittest
from io import BytesIO
from unittest import mock

from PIL import Image

from core.video_factory import blender_renderer as br
from core.video_factory import routes as vf_routes
from core.video_factory import spritesheet as ss


class _FakeHandler:
    def __init__(self, headers=None, body: bytes = b""):
        self.headers = headers or {}
        self.rfile = BytesIO(body)
        self.wfile = BytesIO()
        self.status = None
        self.json_body = None
        self.sent_headers = []

    def _send_json(self, payload, status=200):
        self.status = status
        self.json_body = payload

    def send_response(self, status):
        self.status = status

    def send_header(self, key, val):
        self.sent_headers.append((key, val))

    def end_headers(self):
        pass


def _make_sprite_png(path: str, w: int = 40, h: int = 80, color=(200, 80, 60, 255)) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for y in range(h):
        for x in range(w):
            img.putpixel((x, y), color)
    img.save(path, format="PNG")


class SpritesheetAndCacheTests(unittest.TestCase):
    def test_normalize_iso_directions(self):
        self.assertEqual(br.normalize_iso_directions(None), ["S", "W", "N", "E"])
        self.assertEqual(br.normalize_iso_directions(4), ["S", "W", "N", "E"])
        self.assertEqual(br.normalize_iso_directions("4"), ["S", "W", "N", "E"])
        self.assertEqual(
            br.normalize_iso_directions(8),
            ["S", "SW", "W", "NW", "N", "NE", "E", "SE"],
        )
        self.assertEqual(
            br.normalize_iso_directions("8"),
            ["S", "SW", "W", "NW", "N", "NE", "E", "SE"],
        )
        self.assertEqual(br.normalize_iso_directions(["n", "SE", "n"]), ["N", "SE"])
        with self.assertRaises(ValueError):
            br.normalize_iso_directions(6)
        with self.assertRaises(ValueError):
            br.normalize_iso_directions(["INVALID"])

    def test_build_spritesheet_8_columns_128x256_and_offsets(self):
        dirs = ["S", "SW", "W", "NW", "N", "NE", "E", "SE"]
        with tempfile.TemporaryDirectory() as tmp:
            entries = []
            for idx, d in enumerate(dirs):
                fname = f"hero_{d}.png"
                fpath = os.path.join(tmp, fname)
                _make_sprite_png(fpath, w=32, h=64, color=(30 * idx % 255, 180, 90, 255))
                entries.append(
                    {
                        "name": "hero",
                        "file": fname,
                        "path": fpath,
                        "direction": d,
                        "frame": 1,
                        "w": 32,
                        "h": 64,
                        "offX": 10 + idx,
                        "offY": 20 + idx,
                        "origW": 960,
                        "origH": 540,
                    }
                )
            with open(os.path.join(tmp, "manifest.json"), "w", encoding="utf-8") as fh:
                json.dump([{"name": "hero", "origW": 960, "origH": 540, "entries": entries}], fh)

            res = ss.build_spritesheet(tmp, cell_width=128, cell_height=256, columns=8)
            self.assertEqual((res["sheet_width"], res["sheet_height"]), (1024, 256))
            self.assertEqual(res["rows"], 1)
            self.assertTrue(os.path.isfile(res["sheet_path"]))
            self.assertTrue(os.path.isfile(res["contact_sheet_path"]))
            self.assertTrue(os.path.isfile(res["atlas_path"]))

            with Image.open(res["sheet_path"]) as sheet_img:
                self.assertEqual(sheet_img.size, (1024, 256))
                self.assertEqual(sheet_img.mode, "RGBA")
                # Topo esquerdo da célula 0 deve ser transparente (alinhado pela base)
                self.assertEqual(sheet_img.getpixel((0, 0))[3], 0)
                # Base centralizada da célula 0 deve ter pixels opacos
                self.assertEqual(sheet_img.getpixel((64, 251))[3], 255)

            with open(res["atlas_path"], "r", encoding="utf-8") as fh:
                atlas = json.load(fh)
            self.assertEqual(atlas["count"], 8)
            self.assertEqual([s["direction"] for s in atlas["sprites"]], dirs)
            self.assertEqual(atlas["sprites"][3]["offX"], 13)
            self.assertEqual(atlas["sprites"][3]["offY"], 23)
            self.assertEqual(atlas["sprites"][3]["origW"], 960)
            self.assertEqual(atlas["sprites"][3]["origH"], 540)
            self.assertEqual(atlas["sprites"][3]["col"], 3)
            self.assertEqual(atlas["sprites"][3]["row"], 0)
            self.assertEqual(atlas["sprites"][3]["x"], 384)
            self.assertEqual(atlas["sprites"][3]["y"], 0)

    def test_build_spritesheet_wraps_to_second_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(10):
                _make_sprite_png(os.path.join(tmp, f"mob_S_f{i + 1:02d}.png"), w=20, h=40)
            res = ss.build_spritesheet(tmp, cell_width=128, cell_height=256, columns=8)
            self.assertEqual((res["sheet_width"], res["sheet_height"]), (1024, 512))
            self.assertEqual(res["rows"], 2)
            self.assertEqual(res["atlas"]["sprites"][8]["col"], 0)
            self.assertEqual(res["atlas"]["sprites"][8]["row"], 1)
            self.assertEqual(res["atlas"]["sprites"][8]["y"], 256)

    def test_blender_scene_cache_hit_miss_and_invalidation(self):
        with tempfile.TemporaryDirectory() as tmp:
            model_file = os.path.join(tmp, "survivor.glb")
            with open(model_file, "wb") as fh:
                fh.write(b"glb-v1")

            calls = []

            def fake_run(cmd, **kwargs):
                calls.append((cmd, kwargs))
                spec_path = cmd[cmd.index("--") + 1]
                with open(spec_path, "r", encoding="utf-8") as fh:
                    spec = json.load(fh)
                os.makedirs(os.path.dirname(spec["output_mp4"]), exist_ok=True)
                with open(spec["output_mp4"], "wb") as out:
                    out.write(b"mp4-data")
                if spec.get("clean_cover_jpg"):
                    with open(spec["clean_cover_jpg"], "wb") as cov:
                        cov.write(b"jpg-data")
                return mock.Mock(returncode=0, stdout="ok", stderr="")

            scene = [{"id": "c1", "duration_frames": 30, "narration": "oi"}]
            with (
                mock.patch.object(br, "find_blender_executable", return_value="blender.exe"),
                mock.patch.object(br, "resolve_active_3d_models", return_value={"survivor": model_file}),
                mock.patch.object(br, "_resolve_cinematic_assets", return_value={}),
                mock.patch.object(br.subprocess, "run", side_effect=fake_run),
            ):
                r1 = br.render_scenes_with_blender(scene, tmp, 1080, 1920, 24, {"name": "a"})
                self.assertEqual(len(calls), 1)
                self.assertEqual(r1["rendered_scenes"], 1)
                self.assertEqual(r1["cached_scenes"], 0)
                meta_path = os.path.join(tmp, "blender_clips", "scene_01.meta.json")
                self.assertTrue(os.path.isfile(meta_path))

                # Segunda execução idêntica -> cache HIT (não chama subprocess)
                r2 = br.render_scenes_with_blender(scene, tmp, 1080, 1920, 24, {"name": "a"})
                self.assertEqual(len(calls), 1)
                self.assertEqual(r2["rendered_scenes"], 0)
                self.assertEqual(r2["cached_scenes"], 1)
                self.assertTrue(r2["scenes_meta"][0]["cached"])

                # Preset diferente -> cache MISS (renderiza de novo)
                r3 = br.render_scenes_with_blender(scene, tmp, 1080, 1920, 24, {"name": "b"})
                self.assertEqual(len(calls), 2)
                self.assertEqual(r3["rendered_scenes"], 1)

                # Modifica tamanho/conteúdo do modelo -> cache MISS
                with open(model_file, "wb") as fh:
                    fh.write(b"glb-v2-changed-size")
                r4 = br.render_scenes_with_blender(scene, tmp, 1080, 1920, 24, {"name": "b"})
                self.assertEqual(len(calls), 3)
                self.assertEqual(r4["rendered_scenes"], 1)

    def test_blender_timeout_priority_and_lock_serialization(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("VF_BLENDER_TIMEOUT_SEC", None)
            self.assertGreaterEqual(br.get_blender_timeout_sec(), 300)
        with mock.patch.dict(os.environ, {"VF_BLENDER_TIMEOUT_SEC": "420"}):
            self.assertEqual(br.get_blender_timeout_sec(), 420)
        if os.name == "nt":
            kwargs = br._blender_subprocess_kwargs()
            self.assertIn("creationflags", kwargs)
            self.assertTrue(kwargs["creationflags"] & 0x00004000)  # BELOW_NORMAL_PRIORITY_CLASS

        # Confirma serialização real pelo _BLENDER_RENDER_LOCK
        active = 0
        max_active = 0
        guard = threading.Lock()

        def fake_run(cmd, **kwargs):
            nonlocal active, max_active
            with guard:
                active += 1
                max_active = max(max_active, active)
            time.sleep(0.08)
            spec_path = cmd[cmd.index("--") + 1]
            with open(spec_path, "r", encoding="utf-8") as fh:
                spec = json.load(fh)
            os.makedirs(os.path.dirname(spec["output_mp4"]), exist_ok=True)
            with open(spec["output_mp4"], "wb") as out:
                out.write(b"ok")
            with guard:
                active -= 1
            return mock.Mock(returncode=0, stdout="", stderr="")

        with (
            tempfile.TemporaryDirectory() as tmp1,
            tempfile.TemporaryDirectory() as tmp2,
            mock.patch.object(br, "find_blender_executable", return_value="blender.exe"),
            mock.patch.object(br, "resolve_active_3d_models", return_value={}),
            mock.patch.object(br, "_resolve_cinematic_assets", return_value={}),
            mock.patch.object(br.subprocess, "run", side_effect=fake_run),
        ):
            t1 = threading.Thread(target=br.render_scenes_with_blender, args=([{"id": "a", "duration_frames": 20}], tmp1, 540, 960, 24))
            t2 = threading.Thread(target=br.render_scenes_with_blender, args=([{"id": "b", "duration_frames": 20}], tmp2, 540, 960, 24))
            t1.start()
            t2.start()
            t1.join(timeout=5)
            t2.join(timeout=5)
        self.assertEqual(max_active, 1)

    def test_routes_sheet_and_anti_path_traversal(self):
        with tempfile.TemporaryDirectory() as iso_root:
            batch_dir = os.path.join(iso_root, "lote_teste")
            os.makedirs(batch_dir, exist_ok=True)
            _make_sprite_png(os.path.join(batch_dir, "barrel_S.png"), w=24, h=48)
            _make_sprite_png(os.path.join(batch_dir, "barrel_N.png"), w=24, h=48)

            with mock.patch.dict(os.environ, {"VF_ISO_SPRITES_DIR": iso_root}):
                # POST /api/video-factory/3d/iso-sprites/sheet
                body = json.dumps({"batch": "lote_teste", "cell_width": 128, "cell_height": 256, "columns": 8}).encode("utf-8")
                h_sheet = _FakeHandler(headers={"Content-Length": str(len(body))}, body=body)
                handled = vf_routes.handle_video_factory_request(h_sheet, "POST", "/api/video-factory/3d/iso-sprites/sheet", {})
                self.assertTrue(handled)
                self.assertEqual(h_sheet.status, 200)
                self.assertTrue(h_sheet.json_body["ok"])
                self.assertEqual(h_sheet.json_body["sheet"]["sheet_url"], "/api/video-factory/3d/iso-sprites/lote_teste/file/sheet.png")

                # GET válido de PNG e atlas.json
                h_png = _FakeHandler()
                handled = vf_routes.handle_video_factory_request(h_png, "GET", "/api/video-factory/3d/iso-sprites/lote_teste/file/sheet.png", {})
                self.assertTrue(handled)
                self.assertEqual(h_png.status, 200)
                self.assertGreater(len(h_png.wfile.getvalue()), 0)

                h_json = _FakeHandler()
                handled = vf_routes.handle_video_factory_request(h_json, "GET", "/api/video-factory/3d/iso-sprites/lote_teste/file/atlas.json", {})
                self.assertTrue(handled)
                self.assertEqual(h_json.status, 200)
                parsed_atlas = json.loads(h_json.wfile.getvalue().decode("utf-8"))
                self.assertEqual(parsed_atlas["count"], 2)

                # Tentativas de path traversal bloqueadas
                for bad_path in (
                    "/api/video-factory/3d/iso-sprites/lote_teste/file/../secret.png",
                    "/api/video-factory/3d/iso-sprites/lote_teste/file/%2e%2e%2fsecret.png",
                    "/api/video-factory/3d/iso-sprites/../other/file/sheet.png",
                    "/api/video-factory/3d/iso-sprites/lote_teste/file/script.py",
                ):
                    h_bad = _FakeHandler()
                    handled = vf_routes.handle_video_factory_request(h_bad, "GET", bad_path, {})
                    self.assertTrue(handled, msg=f"Rota não tratada: {bad_path}")
                    self.assertEqual(h_bad.status, 400, msg=f"Traversal não bloqueado: {bad_path}")


if __name__ == "__main__":
    unittest.main()
