import io
import json
import os
import struct
import tempfile
import unittest
from io import BytesIO
from unittest import mock

from PIL import Image

from core.video_factory import blender_renderer as br
from core.video_factory import pz_pack_reader as pz
from core.video_factory import routes as vf_routes


class _FakeHandler:
    def __init__(self, headers=None, body: bytes = b""):
        self.headers = headers or {}
        self.rfile = BytesIO(body)
        self.wfile = BytesIO()
        self.status = None
        self.json_body = None

    def _send_json(self, payload, status=200):
        self.status = status
        self.json_body = payload


def _build_synthetic_pack(pack_path: str, pages_spec) -> None:
    """Cria um arquivo `.pack` (`PZPK` v1) sintético minúsculo para testes isolados."""
    os.makedirs(os.path.dirname(pack_path), exist_ok=True)
    with open(pack_path, "wb") as fh:
        fh.write(b"PZPK")
        fh.write(struct.pack("<ii", 1, len(pages_spec)))
        for page_name, entries, atlas_img in pages_spec:
            pb = page_name.encode("utf-8")
            fh.write(struct.pack("<i", len(pb)))
            fh.write(pb)
            fh.write(struct.pack("<ii", len(entries), 1))
            for sname, rect in entries:
                sb = sname.encode("utf-8")
                fh.write(struct.pack("<i", len(sb)))
                fh.write(sb)
                fh.write(struct.pack("<8i", *rect))
            buf = io.BytesIO()
            atlas_img.save(buf, format="PNG")
            png_bytes = buf.getvalue()
            fh.write(struct.pack("<i", len(png_bytes)))
            fh.write(png_bytes)


def _create_fake_pz_game_dir(root: str) -> str:
    tex_dir = os.path.join(root, "media", "texturepacks")
    atlas = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    # Retângulo vermelho em (10, 20, 40, 30) -> floor tile
    for y in range(20, 50):
        for x in range(10, 50):
            atlas.putpixel((x, y), (220, 60, 40, 255))
    # Retângulo verde em (80, 10, 32, 64) -> wall tile
    for y in range(10, 74):
        for x in range(80, 112):
            atlas.putpixel((x, y), (40, 200, 90, 255))

    _build_synthetic_pack(
        os.path.join(tex_dir, "Tiles2x.floor.pack"),
        [
            (
                "FakeFloor0",
                [("floors_test_01_0", (10, 20, 40, 30, 12, 192, 128, 256))],
                atlas,
            )
        ],
    )
    _build_synthetic_pack(
        os.path.join(tex_dir, "Tiles2x.pack"),
        [
            (
                "FakeMain0",
                [("walls_test_01_0", (80, 10, 32, 64, 24, 100, 128, 256))],
                atlas,
            )
        ],
    )
    return root


class PzPackAndDioramaTests(unittest.TestCase):
    def test_parse_index_extract_and_cache(self):
        with tempfile.TemporaryDirectory() as game_tmp, tempfile.TemporaryDirectory() as cache_tmp:
            _create_fake_pz_game_dir(game_tmp)

            idx = pz.build_or_load_pz_index(game_dir=game_tmp, cache_dir=cache_tmp, force_rebuild=True)
            self.assertEqual(idx["total_tiles"], 2)
            self.assertEqual(idx["categories"], {"floors": 1, "walls": 1})
            idx_path = os.path.join(cache_tmp, "pz_index.json")
            self.assertTrue(os.path.isfile(idx_path))

            # Extração seletiva + reconstrução 128x256 respeitando offX/offY
            res1 = pz.extract_tiles_by_prefixes(
                prefixes=["floors_"],
                max_per_category=5,
                game_dir=game_tmp,
                cache_dir=cache_tmp,
            )
            self.assertEqual(res1["extracted_count"], 1)
            self.assertEqual(res1["cached_count"], 0)
            tile_png = res1["tiles"]["floors_test_01_0"]
            self.assertTrue(os.path.isfile(tile_png))
            with Image.open(tile_png) as im:
                self.assertEqual(im.size, (128, 256))
                self.assertEqual(im.mode, "RGBA")
                # Canto superior esquerdo deve ser transparente
                self.assertEqual(im.getpixel((0, 0))[3], 0)
                # Pixel exatamente em (offX=12, offY=192) deve ser opaco vermelho
                self.assertEqual(im.getpixel((12, 192)), (220, 60, 40, 255))
                # Pixel fora do recorte (offX+40=52) deve ser transparente
                self.assertEqual(im.getpixel((52, 192))[3], 0)

            # Segunda chamada reaproveita cache sem re-extrair
            res2 = pz.extract_tiles_by_prefixes(
                tile_names=["floors_test_01_0"],
                game_dir=game_tmp,
                cache_dir=cache_tmp,
            )
            self.assertEqual(res2["extracted_count"], 0)
            self.assertEqual(res2["cached_count"], 1)

            # Status reflete jogo, índice e cache
            st = pz.get_pz_status(game_dir=game_tmp, cache_dir=cache_tmp)
            self.assertTrue(st["game_detected"])
            self.assertTrue(st["index_exists"])
            self.assertEqual(st["total_tiles"], 2)
            self.assertEqual(st["cached_tiles_count"], 1)

    def test_scene_mode_hash_differs_and_fallback_when_game_missing(self):
        scene = [{"id": "s1", "duration_frames": 30}]
        h_real = br.compute_blender_scene_hash(scene[0], {}, {}, "", 1080, 1920, 24, "v1", scene_mode="realistic")
        h_dio = br.compute_blender_scene_hash(scene[0], {}, {}, "", 1080, 1920, 24, "v1", scene_mode="diorama_pz")
        self.assertNotEqual(h_real, h_dio)

        def fake_run(cmd, **kwargs):
            spec_path = cmd[cmd.index("--") + 1]
            with open(spec_path, "r", encoding="utf-8") as fh:
                spec = json.load(fh)
            os.makedirs(os.path.dirname(spec["output_mp4"]), exist_ok=True)
            with open(spec["output_mp4"], "wb") as out:
                out.write(b"mp4")
            if spec.get("clean_cover_jpg"):
                with open(spec["clean_cover_jpg"], "wb") as cov:
                    cov.write(b"jpg")
            return mock.Mock(returncode=0, stdout="", stderr="")

        with (
            tempfile.TemporaryDirectory() as job_tmp,
            mock.patch.object(br, "find_blender_executable", return_value="blender.exe"),
            mock.patch.object(br, "prepare_diorama_tile_kit", side_effect=FileNotFoundError("pasta ausente")),
            mock.patch.object(br, "resolve_active_3d_models", return_value={}),
            mock.patch.object(br, "_resolve_cinematic_assets", return_value={}),
            mock.patch.object(br.subprocess, "run", side_effect=fake_run),
        ):
            res = br.render_scenes_with_blender(
                scene, job_tmp, 1080, 1920, 24, scene_mode="diorama_pz"
            )
            self.assertEqual(res["scene_mode_used"], "realistic")
            self.assertEqual(res["rendered_scenes"], 1)

    def test_pz_routes_status_and_index(self):
        with tempfile.TemporaryDirectory() as game_tmp, tempfile.TemporaryDirectory() as cache_tmp:
            _create_fake_pz_game_dir(game_tmp)
            with mock.patch.dict(os.environ, {"VF_PZ_GAME_DIR": game_tmp, "VF_PZ_ASSETS_CACHE_DIR": cache_tmp}):
                h_st = _FakeHandler()
                self.assertTrue(vf_routes.handle_video_factory_request(h_st, "GET", "/api/video-factory/pz/status", {}))
                self.assertEqual(h_st.status, 200)
                self.assertTrue(h_st.json_body["game_detected"])
                self.assertFalse(h_st.json_body["index_exists"])

                body = json.dumps({"force_rebuild": True}).encode("utf-8")
                h_idx = _FakeHandler(headers={"Content-Length": str(len(body))}, body=body)
                self.assertTrue(vf_routes.handle_video_factory_request(h_idx, "POST", "/api/video-factory/pz/index", {}))
                self.assertEqual(h_idx.status, 200)
                self.assertTrue(h_idx.json_body["ok"])
                self.assertEqual(h_idx.json_body["total_tiles"], 2)
                self.assertTrue(h_idx.json_body["status"]["index_exists"])

        # Erro controlado quando game_dir não existe
        with mock.patch.dict(os.environ, {"VF_PZ_GAME_DIR": r"Z:\nao_existe_pz", "VF_PZ_ASSETS_CACHE_DIR": tempfile.gettempdir()}):
            body = json.dumps({"force_rebuild": True}).encode("utf-8")
            h_err = _FakeHandler(headers={"Content-Length": str(len(body))}, body=body)
            self.assertTrue(vf_routes.handle_video_factory_request(h_err, "POST", "/api/video-factory/pz/index", {}))
            self.assertEqual(h_err.status, 400)


if __name__ == "__main__":
    unittest.main()
