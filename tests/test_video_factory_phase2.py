import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from core.video_factory import remotion_renderer, routes, script_generator, storage, tts_engine


class FakeHandler:
    def __init__(self, body: bytes = b"", headers: dict = None):
        self.headers = dict(headers or {})
        if body and "Content-Length" not in self.headers:
            self.headers["Content-Length"] = str(len(body))
        self.rfile = io.BytesIO(body)
        self.wfile = io.BytesIO()
        self.status = None
        self.response_headers = {}
        self.json_payload = None

    def _send_json(self, payload, status=200):
        self.status = status
        self.json_payload = payload

    def send_response(self, status):
        self.status = status

    def send_header(self, key, value):
        self.response_headers[key] = value

    def end_headers(self):
        pass


class VideoFactoryPhase2Tests(unittest.TestCase):
    def test_templates_catalog_and_demo_scripts(self):
        templates = script_generator.list_templates()
        ids = {t["id"] for t in templates}
        self.assertTrue({"dna_2d", "pz_3d_isometric"}.issubset(ids))

        channel = {"id": 1, "nome": "Canal Sobrevivência", "formato": "16:9"}
        demo_pz = script_generator.build_demo_script(channel, "Noite em Louisville", "pz_3d_isometric")
        self.assertEqual(demo_pz["template_type"], "pz_3d_isometric")
        self.assertGreaterEqual(len(demo_pz["scenes"]), 2)
        self.assertTrue(any(s.get("moodles") for s in demo_pz["scenes"]))
        self.assertTrue(any(s.get("chart_data") for s in demo_pz["scenes"]))

        demo_2d = script_generator.build_demo_script(channel, "Crescimento de Canal", "dna_2d")
        self.assertEqual(demo_2d["template_type"], "dna_2d")
        self.assertGreaterEqual(len(demo_2d["scenes"]), 2)

    def test_normalize_script_validates_scenes(self):
        with self.assertRaises(ValueError):
            script_generator.normalize_script({"title": "Sem cenas", "scenes": []})
        with self.assertRaises(ValueError):
            script_generator.normalize_script({"title": "Sem fala", "scenes": [{"headline": "A"}]})

    def test_tts_engine_mocked_concat_and_timestamps(self):
        scenes = [
            {"id": "cena_1", "narration": "Primeira cena de teste."},
            {"id": "cena_2", "narration": "Segunda cena com dados."},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            def fake_synth(text, out_mp3, voice, rate):
                with open(out_mp3, "wb") as handle:
                    handle.write(b"ID3FAKEAUDIO")
                return [
                    {"word": "Teste", "start_sec": 0.1, "end_sec": 0.6},
                    {"word": "ok", "start_sec": 0.7, "end_sec": 1.4},
                ]

            def fake_concat(ffmpeg, mp3s, out_mp3):
                with open(out_mp3, "wb") as handle:
                    handle.write(b"ID3MERGED")
                return out_mp3

            with (
                patch.object(tts_engine, "localizar_ferramentas", return_value=("ffmpeg", "ffprobe")),
                patch.object(tts_engine, "_synthesize_single_scene", side_effect=fake_synth),
                patch.object(
                    tts_engine,
                    "probe_audio_duration",
                    side_effect=[2.0, 2.5, 4.5 + tts_engine.LEAD_IN_SILENCE_SEC + tts_engine.SCENE_GAP_SILENCE_SEC],
                ),
                patch.object(tts_engine, "concat_audio_files", side_effect=fake_concat),
            ):
                result = tts_engine.synthesize_script_audio(scenes, tmp, voice="pt-BR-AntonioNeural", rate="+8%")

            expected_total = 4.5 + tts_engine.LEAD_IN_SILENCE_SEC + tts_engine.SCENE_GAP_SILENCE_SEC
            expected_s2_start = tts_engine.LEAD_IN_SILENCE_SEC + 2.0 + tts_engine.SCENE_GAP_SILENCE_SEC
            self.assertAlmostEqual(result["total_duration_sec"], expected_total, places=2)
            self.assertEqual(len(result["scenes_timing"]), 2)
            self.assertAlmostEqual(result["scenes_timing"][0]["start_sec"], tts_engine.LEAD_IN_SILENCE_SEC, places=2)
            self.assertAlmostEqual(result["scenes_timing"][1]["start_sec"], expected_s2_start, places=2)
            self.assertEqual(len(result["captions"]), 2)
            self.assertGreaterEqual(result["captions"][1]["start_sec"], expected_s2_start)
            self.assertTrue(os.path.isfile(result["timestamps_path"]))

    def test_build_remotion_props_frame_alignment(self):
        channel = {"nome": "Canal PZ", "formato": "9:16", "dna_config_json": '{"paleta_cores": {"destaque": "#B7F34D"}}'}
        script = script_generator.build_demo_script(channel, "Teste Props", "pz_3d_isometric")
        tts_res = {
            "total_duration_sec": 5.0,
            "scenes_timing": [
                {"id": "cena_1", "start_sec": 0.0, "duration_sec": 2.4, "end_sec": 2.4},
                {"id": "cena_2", "start_sec": 2.4, "duration_sec": 2.6, "end_sec": 5.0},
            ],
            "captions": [
                {"text": "Cena um", "start_sec": 0.0, "end_sec": 2.3, "words": [{"word": "Cena", "start_sec": 0.0, "end_sec": 1.0}]},
            ],
        }
        props = remotion_renderer.build_remotion_props(channel, script, tts_res, "http://127.0.0.1:9999/audio.mp3")
        self.assertEqual(props["aspectRatio"], "9:16")
        self.assertEqual(props["fps"], 30)
        self.assertEqual(props["durationInFrames"], 150)
        self.assertEqual(props["scenes"][0]["start_frame"], 0)
        self.assertEqual(props["scenes"][1]["start_frame"], 72)
        self.assertEqual(props["captions"][0]["words"][0]["end_frame"], 30)

    def test_phase2_routes_templates_jobs_and_range_streaming(self):
        # 1. GET /api/video-factory/templates
        h_tpl = FakeHandler()
        handled = routes.handle_video_factory_request(h_tpl, "GET", "/api/video-factory/templates", {})
        self.assertTrue(handled)
        self.assertEqual(h_tpl.status, 200)
        self.assertGreaterEqual(len(h_tpl.json_payload["templates"]), 2)

        # 2. Cria canal temporário + job fake com MP4/PNG e valida rotas de detalhe, stream Range 206, preview e delete
        channel_id = storage.create_channel(nome="Canal Unit Test Fase 2", formato="16:9")
        job_id = "vid_unittest_p2"
        with tempfile.TemporaryDirectory() as tmp_render:
            mp4_path = os.path.join(tmp_render, "video.mp4")
            png_path = os.path.join(tmp_render, "preview_0.png")
            with open(mp4_path, "wb") as f:
                f.write(b"0123456789ABCDEFGHIJ")
            with open(png_path, "wb") as f:
                f.write(b"\x89PNG\r\n\x1a\nFAKEPNG")

            try:
                storage.create_video_job(
                    job_id,
                    channel_id,
                    tipo="pz_3d_isometric",
                    status="aguardando_aprovacao",
                    progresso=100.0,
                    etapa="concluido",
                    caminho_mp4=mp4_path,
                    caminho_thumb=png_path,
                    tema="Tema Unit",
                    checkpoint_json={"template_type": "pz_3d_isometric", "previews": [png_path]},
                )

                # GET /api/video-factory/jobs/<job_id>
                h_get = FakeHandler()
                routes.handle_video_factory_request(h_get, "GET", f"/api/video-factory/jobs/{job_id}", {})
                self.assertEqual(h_get.status, 200)
                self.assertTrue(h_get.json_payload["has_video"])
                self.assertEqual(h_get.json_payload["preview_urls"], [f"/api/video-factory/media/{job_id}/preview/0"])

                # GET /api/video-factory/media/<job_id>/video com Range e /preview/0
                with patch.dict(os.environ, {"VF_RENDER_DIR": tmp_render}):
                    h_vid = FakeHandler(headers={"Range": "bytes=0-9"})
                    routes.handle_video_factory_request(h_vid, "GET", f"/api/video-factory/media/{job_id}/video", {})
                    self.assertEqual(h_vid.status, 206)
                    self.assertEqual(h_vid.response_headers.get("Content-Range"), "bytes 0-9/20")
                    self.assertEqual(h_vid.wfile.getvalue(), b"0123456789")

                    h_png = FakeHandler()
                    routes.handle_video_factory_request(h_png, "GET", f"/api/video-factory/media/{job_id}/preview/0", {})
                    self.assertEqual(h_png.status, 200)
                    self.assertEqual(h_png.response_headers.get("Content-Type"), "image/png")
                    self.assertTrue(h_png.wfile.getvalue().startswith(b"\x89PNG"))

                # POST /api/video-factory/jobs/<job_id>/delete
                h_del = FakeHandler(body=b"{}", headers={"Content-Type": "application/json"})
                routes.handle_video_factory_request(h_del, "POST", f"/api/video-factory/jobs/{job_id}/delete", {})
                self.assertEqual(h_del.status, 200)
                self.assertTrue(h_del.json_payload["deleted"])
                self.assertIsNone(storage.get_video_job(job_id))
            finally:
                storage.delete_channel(channel_id, remove_files=True)


if __name__ == "__main__":
    unittest.main()
