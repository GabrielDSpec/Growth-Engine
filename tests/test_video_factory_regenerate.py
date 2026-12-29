"""Testes da função 'Gerar novamente o vídeo' (3 modos, fallbacks, overrides e segurança)."""

import json
import os
import tempfile
import unittest
from unittest import mock

from core.video_factory import blender_renderer as br
from core.video_factory import checkpoints as cp_mod
from core.video_factory import pipeline as pl
from core.video_factory import routes as vf_routes
from core.video_factory import storage as vf_storage


class _FakeHandler:
    def __init__(self, body: dict | None = None):
        raw = json.dumps(body or {}).encode("utf-8")
        self.headers = {"Content-Length": str(len(raw))}
        self.rfile = mock.MagicMock()
        self.rfile.read.return_value = raw
        self.payload = None
        self.status = None

    def _send_json(self, data, status=200):
        self.payload = data
        self.status = status


class RegenerateVideoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.render_root = os.path.join(self.tmp.name, "render")
        os.makedirs(self.render_root, exist_ok=True)
        self.env_patch = mock.patch.dict(os.environ, {"VF_RENDER_DIR": self.render_root})
        self.env_patch.start()
        self.channel_id = vf_storage.create_channel(nome="Canal Regen Test", formato="9:16")
        self.channel = vf_storage.get_channel(self.channel_id, enriched=True)

    def tearDown(self):
        vf_storage.delete_channel(self.channel_id)
        self.env_patch.stop()
        self.tmp.cleanup()

    def _seed_source_job(self, job_id: str, with_script: bool = True, with_audio: bool = True) -> str:
        job_dir = os.path.join(self.render_root, self.channel["slug"], job_id)
        os.makedirs(job_dir, exist_ok=True)
        script = {
            "title": "Vídeo Original",
            "hook": "Gancho inicial.",
            "scenes": [
                {"id": "1", "narration": "Primeira cena de teste.", "visual_type": "hook", "headline": "CENA 1"},
                {"id": "2", "narration": "Segunda cena de teste.", "visual_type": "info", "headline": "CENA 2"},
            ],
        }
        cp = cp_mod.default_checkpoint()
        if with_script:
            sp = os.path.join(job_dir, "script.json")
            with open(sp, "w", encoding="utf-8") as fh:
                json.dump(script, fh, ensure_ascii=False)
            cp["script"] = {"status": "done", "saved_path": sp, "guard_report": {"status": "validado", "valid": True}}
        if with_audio:
            aud_dir = os.path.join(job_dir, "audio")
            os.makedirs(aud_dir, exist_ok=True)
            for idx in range(2):
                ap = os.path.join(aud_dir, f"scene_{idx + 1:02d}.wav")
                with open(ap, "wb") as fh:
                    fh.write(b"RIFFxxxxWAVEdata")
                cp["tts_scenes"][str(idx)] = {
                    "text_hash": "old_hash",
                    "audio_path": ap,
                    "duration_sec": 2.0,
                    "words": [{"word": "teste", "start_sec": 0.1, "end_sec": 0.5}],
                    "provider_used": "edge_tts",
                    "status": "done",
                }
        cp_mod.save_checkpoint(job_dir, cp)
        meta_path = os.path.join(job_dir, "job_meta.json")
        with open(meta_path, "w", encoding="utf-8") as fh:
            json.dump(
                {
                    "job_id": job_id,
                    "channel_id": self.channel_id,
                    "channel_slug": self.channel["slug"],
                    "tema": "Tema Original PZ",
                    "template_type": "pz_3d_isometric",
                    "video_format": "short_9_16",
                    "scene_mode": "realistic",
                    "visual_preset": "pz_dark_isometric",
                    "publish_targets": ["youtube", "instagram"],
                },
                fh,
                ensure_ascii=False,
            )
        vf_storage.create_video_job(
            job_id,
            self.channel_id,
            tipo="pz_3d_isometric",
            status="aguardando_aprovacao",
            progresso=100.0,
            etapa="concluido",
            tema="Tema Original PZ",
            roteiro_json=script if with_script else None,
            checkpoint_json={
                "template_type": "pz_3d_isometric",
                "video_format": "short_9_16",
                "scene_mode": "realistic",
                "visual_preset": "pz_dark_isometric",
                "publish_targets": ["youtube", "instagram"],
                "job_dir": job_dir,
                "job_meta_path": meta_path,
            },
        )
        return job_dir

    def test_regenerate_visual_only_reuses_script_and_audio_with_new_job_id(self):
        src_id = "vid_orig_vis01"
        src_dir = self._seed_source_job(src_id, with_script=True, with_audio=True)

        with mock.patch.object(pl, "_run_video_pipeline_worker") as mock_worker:
            h = _FakeHandler({
                "mode": "visual_only",
                "force_blender": True,
                "scene_mode": "diorama_pz",
                "visual_preset": "cyber_dark_tech",
            })
            handled = vf_routes.handle_video_factory_request(h, "POST", f"/api/video-factory/jobs/{src_id}/regenerate", {})
            self.assertTrue(handled)
            self.assertEqual(h.status, 202)
            self.assertTrue(h.payload["ok"])
            new_id = h.payload["job_id"]
            self.assertNotEqual(new_id, src_id)
            self.assertEqual(h.payload["mode"], "visual_only")
            self.assertTrue(h.payload["force_blender"])
            self.assertEqual(h.payload["job"]["regenerated_from_job_id"], src_id)
            self.assertEqual(h.payload["job"]["scene_mode"], "diorama_pz")
            self.assertEqual(h.payload["job"]["visual_preset"], "cyber_dark_tech")

            # Verifica checkpoint clonado (script e áudios marcados como cached)
            new_dir = h.payload["job"]["checkpoint"]["job_dir"]
            new_cp = cp_mod.load_checkpoint(new_dir)
            self.assertEqual(new_cp["script"]["status"], "done")
            self.assertTrue(new_cp["script"]["cached"])
            self.assertEqual(len(new_cp["tts_scenes"]), 2)
            self.assertTrue(new_cp["tts_scenes"]["0"]["cached"])
            self.assertTrue(os.path.isfile(os.path.join(new_dir, "audio", "scene_01.wav")))

            # Original permanece intacto
            self.assertTrue(os.path.isfile(os.path.join(src_dir, "script.json")))
            self.assertTrue(vf_storage.get_video_job(src_id) is not None)
            self.assertEqual(mock_worker.call_count, 1)

    def test_regenerate_fallbacks_when_missing_audio_or_script(self):
        src_no_audio = "vid_orig_noaud"
        self._seed_source_job(src_no_audio, with_script=True, with_audio=False)
        with mock.patch.object(pl, "_run_video_pipeline_worker"):
            res1 = pl.regenerate_video_job(src_no_audio, mode="visual_only")
            self.assertEqual(res1["mode"], "audio_and_visual")
            self.assertTrue(res1["fallback_reason"])

        src_no_script = "vid_orig_noscr"
        self._seed_source_job(src_no_script, with_script=False, with_audio=False)
        with mock.patch.object(pl, "_run_video_pipeline_worker"):
            res2 = pl.regenerate_video_job(src_no_script, mode="audio_and_visual")
            self.assertEqual(res2["mode"], "full")
            self.assertTrue(res2["fallback_reason"])

    def test_regenerate_full_and_job_detail_aliases(self):
        src_id = "vid_orig_full1"
        self._seed_source_job(src_id, with_script=True, with_audio=True)
        h_get = _FakeHandler()
        vf_routes.handle_video_factory_request(h_get, "GET", f"/api/video-factory/jobs/{src_id}", {})
        self.assertEqual(h_get.status, 200)
        self.assertEqual(h_get.payload["topic"], "Tema Original PZ")
        self.assertEqual(h_get.payload["format"], "short_9_16")
        self.assertEqual(h_get.payload["template"], "pz_3d_isometric")
        self.assertEqual(h_get.payload["scene_mode"], "realistic")
        self.assertIn("youtube", h_get.payload["platforms"])
        self.assertIsInstance(h_get.payload["script"], dict)

        with mock.patch.object(pl, "_run_video_pipeline_worker"):
            res_full = pl.regenerate_video_job(src_id, mode="full", force_blender=False)
            self.assertEqual(res_full["mode"], "full")
            self.assertFalse(res_full["force_blender"])
            new_cp = cp_mod.load_checkpoint(res_full["job"]["checkpoint"]["job_dir"])
            self.assertEqual(new_cp["script"]["status"], "pending")
            self.assertEqual(new_cp["tts_scenes"], {})

    def test_regenerate_blocks_invalid_job_id_and_force_blender_skips_cache(self):
        with self.assertRaises(ValueError):
            pl.regenerate_video_job("../evil", mode="visual_only")
        with self.assertRaises(LookupError):
            pl.regenerate_video_job("vid_inexistente_99", mode="visual_only")

        h_bad = _FakeHandler({"mode": "visual_only"})
        handled = vf_routes.handle_video_factory_request(h_bad, "POST", "/api/video-factory/jobs/vid_nao_existe/regenerate", {})
        self.assertTrue(handled)
        self.assertEqual(h_bad.status, 404)

        # force_blender=True ignora cache existente no blender_renderer
        job_dir = os.path.join(self.render_root, "force_test")
        clips_dir = os.path.join(job_dir, "blender_clips")
        os.makedirs(clips_dir, exist_ok=True)
        out_jpg = os.path.join(clips_dir, "scene_01.jpg")
        with open(out_jpg, "wb") as fh:
            fh.write(b"\xff\xd8\xffOLD")
        called = {"count": 0}

        def _fake_run(cmd, **_kw):
            called["count"] += 1
            return mock.MagicMock(returncode=0, stdout="", stderr="")

        with (
            mock.patch.object(br, "find_blender_executable", return_value="blender.exe"),
            mock.patch.object(br, "prepare_diorama_tile_kit", return_value={"floor_interior": "a.png"}),
            mock.patch.object(br, "resolve_active_3d_models", return_value={}),
            mock.patch.object(br, "scan_mixamo_animations", return_value=[]),
            mock.patch.object(br, "build_diorama_plan", return_value={
                "theme": "safehouse_living", "placements": [], "effects": {"fire": False}, "character_cell": [2, 2], "layout_hash": "h1"
            }),
            mock.patch("subprocess.run", side_effect=_fake_run),
        ):
            res = br.render_scenes_with_blender(
                scenes=[{"id": "c1", "headline": "TESTE", "narration": "Sala.", "duration_frames": 90}],
                job_dir=job_dir,
                width=1080,
                height=1920,
                scene_mode="diorama_pz",
                force_blender=True,
            )
        self.assertEqual(called["count"], 1)
        self.assertEqual(res["cached_scenes"], 0)
        self.assertEqual(res["rendered_scenes"], 1)


if __name__ == "__main__":
    unittest.main()
