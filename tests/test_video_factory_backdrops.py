"""Cenário sob demanda: cache, cascata Gemini → servidor local → desenho, detecção do lugar e guarda de arquivo ausente."""

import base64
import io
import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from PIL import Image

from core.video_factory import backdrop_generator as bg
from core.video_factory import grounding, pipeline, script_planner, storage, style_registry as sr

PROMPT = "lone lighthouse on a rocky island at night"


def _png(color=(10, 20, 200), size=(90, 160)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, "PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


class _Cache(unittest.TestCase):
    """Cache numa pasta temporária, sem chave nem servidor configurados."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        keys = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "VF_LOCAL_IMAGE_URL", "VF_LOCAL_IMAGE_MODEL", "VF_GEMINI_IMAGE_MODEL", "VF_BACKDROP_PROVIDER")
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for key in keys:
            os.environ.pop(key, None)
        patch = mock.patch.object(bg, "PUBLIC_DIR", self.tmp.name)
        patch.start()
        self.addCleanup(patch.stop)

    def path(self, result):
        return os.path.join(self.tmp.name, *result["image"].split("/"))


class CascadeTests(_Cache):
    def test_cache_hit_never_calls_a_generator_again(self):
        first = bg.generate_backdrop(PROMPT, "minecraft")
        self.assertEqual(first["tier"], "procedural")
        self.assertRegex(first["image"], r"^assets/worlds_cache/lone-lighthouse[a-z0-9-]*_[0-9a-f]{8}\.jpg$")
        os.environ["GEMINI_API_KEY"] = "k"
        with mock.patch.object(bg, "_gemini") as gemini, mock.patch.object(bg, "draw_scenery") as draw:
            again = bg.generate_backdrop("  " + PROMPT.upper(), "minecraft")
        self.assertEqual(again, {"image": first["image"], "tier": "cache"})
        gemini.assert_not_called()
        draw.assert_not_called()
        self.assertEqual(bg._manifest()[os.path.basename(first["image"])]["style"], "voxel")

    def test_style_and_aspect_have_their_own_files_and_empty_file_is_not_a_hit(self):
        names = {bg.generate_backdrop(PROMPT, style, vertical)["image"] for style, vertical in (("minecraft", True), ("vox", True), ("minecraft", False))}
        self.assertEqual(len(names), 3)
        first = bg.generate_backdrop(PROMPT, "vox")
        open(self.path(first), "wb").close()
        self.assertEqual(bg.generate_backdrop(PROMPT, "vox")["tier"], "procedural")

    def test_gemini_success_sends_key_in_header_and_prompt_forbids_text_and_people(self):
        os.environ["GEMINI_API_KEY"] = "segredo"
        seen = {}

        def fake(request, timeout):
            seen.update(url=request.full_url, key=request.get_header("X-goog-api-key"), body=json.loads(request.data), timeout=timeout)
            answer = {"candidates": [{"content": {"parts": [{"inlineData": {"data": _png()}}]}}]}
            return io.BytesIO(json.dumps(answer).encode())

        with mock.patch.object(bg.urllib.request, "urlopen", fake):
            out = bg.generate_backdrop(PROMPT, "ps1")
        self.assertEqual(out["tier"], "gemini")
        self.assertEqual(seen["key"], "segredo")
        self.assertNotIn("segredo", seen["url"])
        self.assertLessEqual(seen["timeout"], 45)
        self.assertEqual(seen["body"]["generationConfig"]["imageConfig"], {"aspectRatio": "16:9"})
        text = seen["body"]["contents"][0]["parts"][0]["text"]
        for piece in (PROMPT, "PlayStation 1", "NO text", "NO people", "lowest quarter"):
            self.assertIn(piece, text)
        with Image.open(self.path(out)) as image:
            self.assertEqual(image.size, (1920, 1080))

    def test_imagen_model_uses_predict_endpoint(self):
        os.environ.update(GEMINI_API_KEY="k", VF_GEMINI_IMAGE_MODEL="models/imagen-x")
        with mock.patch.object(bg, "_post_json", return_value={"predictions": [{"bytesBase64Encoded": _png()}]}) as post:
            self.assertEqual(bg.generate_backdrop(PROMPT, "vox", False)["tier"], "gemini")
        self.assertTrue(post.call_args.args[0].endswith("/models/imagen-x:predict"))
        self.assertEqual(post.call_args.args[1]["parameters"]["aspectRatio"], "16:9")

    def test_3d_stage_asks_for_wide_images_and_2d_follows_the_video(self):
        for style, vertical, aspect in (("minecraft", True, "16x9"), ("minecraft", False, "21x9"), ("vox", True, "9x16"), ("vox", False, "16x9")):
            self.assertEqual(bg.aspect_bucket(style, vertical), aspect, style)
        with Image.open(self.path(bg.generate_backdrop(PROMPT, "minecraft", False))) as image:
            self.assertEqual(image.size, (2520, 1080))

    def test_gemini_error_or_empty_answer_falls_through_with_warning(self):
        os.environ["GEMINI_API_KEY"] = "k"
        for number, effect in enumerate(({"side_effect": OSError("HTTP 429")}, {"return_value": {"candidates": []}})):
            with mock.patch.object(bg, "_post_json", **effect), mock.patch.object(bg, "registrar_log") as log:
                out = bg.generate_backdrop(f"{PROMPT} {number}", "vox")
            self.assertEqual(out["tier"], "procedural")
            self.assertIn("falhou", log.call_args_list[0].args[0])

    def test_local_server_is_used_after_releasing_the_llm(self):
        order = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                order.append(self.path)
                self.rfile.read(int(self.headers["Content-Length"]))
                body = json.dumps({"data": [{"b64_json": _png()}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        os.environ.update(GEMINI_API_KEY="k", VF_LOCAL_IMAGE_URL=f"http://127.0.0.1:{server.server_port}")
        with mock.patch.object(bg, "_gemini", side_effect=OSError("cota")), mock.patch.object(bg, "release_local_llm", side_effect=lambda: order.append("release")):
            out = bg.generate_backdrop(PROMPT, "stylized_3d")
        self.assertEqual((out["tier"], order), ("local", ["release", "/v1/images/generations"]))

    def test_local_failure_and_forced_providers(self):
        os.environ.update(GEMINI_API_KEY="k", VF_LOCAL_IMAGE_URL="file:///etc/passwd")
        with mock.patch.object(bg, "release_local_llm") as release:
            os.environ["VF_BACKDROP_PROVIDER"] = "local"
            self.assertEqual(bg.generate_backdrop(PROMPT, "vox")["tier"], "procedural")
        release.assert_not_called()
        os.environ["VF_BACKDROP_PROVIDER"] = "procedural"
        self.assertEqual(bg._tiers(), ["procedural"])

    def test_procedural_is_deterministic_fast_and_follows_the_setting(self):
        palette = {"floor_color": "#203040", "ambient_color": "#9FB2E0", "fog_color": "#1B2748"}
        seen = set()
        for setting in ("lighthouse", "ship", "sea", "forest", "mountain", "desert", "cave", "hospital", "lab", "office", "train", "generic"):
            for bucket, aspect in (("voxel", "9x16"), ("painterly", "16x9"), ("voxel", "21x9")):
                started = time.monotonic()
                image = bg.draw_scenery(setting, bucket, aspect, palette, "s")
                self.assertLess(time.monotonic() - started, 0.5, setting)
                self.assertEqual(image.size, bg.SIZES[aspect])
            data = bg.draw_scenery(setting, "painterly", "9x16", palette, "s").tobytes()
            self.assertEqual(data, bg.draw_scenery(setting, "painterly", "9x16", palette, "s").tobytes())
            seen.add(data)
        self.assertEqual(len(seen), 12)


class DetectionTests(unittest.TestCase):
    def test_places_the_stage_does_not_have(self):
        cases = {
            "O farol da ilha acendia sozinho.": "lighthouse", "O navio sumiu no cais.": "ship", "Caminhou pela praia vazia.": "sea",
            "Ela se perdeu na floresta.": "forest", "Subiu a montanha.": "mountain", "Só areia no deserto.": "desert",
            "A caverna era funda.": "cave", "O hospital estava vazio.": "hospital", "O último trem partiu.": "train",
        }
        for text, setting in cases.items():
            self.assertEqual(grounding.backdrop_setting(text).get("setting"), setting, text)
        for text in ("Ele mata o tempo na sala.", "Parou no farol vermelho.", "Use o celular com calma."):
            self.assertEqual(grounding.backdrop_setting(text), {}, text)

    def test_indoor_narration_keeps_the_room(self):
        plan = grounding.backdrop_setting("O farol da ilha")
        self.assertTrue(grounding.wants_backdrop("dark_reveal", "Ninguém responde.", plan))
        self.assertTrue(grounding.wants_backdrop("room", "O farol piscava na noite.", plan))
        self.assertFalse(grounding.wants_backdrop("room", "Dentro do farol, as portas trancadas.", plan))
        self.assertFalse(grounding.wants_backdrop("room", "Ele esperou em silêncio.", plan))
        self.assertFalse(grounding.wants_backdrop("studio_paper", "O farol.", plan))

    def test_blueprint_schema_asks_for_the_setting(self):
        fields = script_planner.blueprint_schema()["properties"]["setting_backdrop"]["properties"]
        self.assertEqual(set(fields), {"needed", "prompt", "floor_color", "ambient_color", "fog_color"})


def _story(mode="historia", narrations=("O farol da ilha nunca apaga.", "Dentro da casa, a porta rangeu."), **blueprint):
    return {
        "title": "Mistério", "blueprint": {"mode": mode, **blueprint},
        "scenes": [{"id": f"cena_{i + 1}", "narration": n, "visual_elements": {"stage": {"world": "room", "actors": [], "props": [], "actions": []}}} for i, n in enumerate(narrations)],
    }


def _backdrops(script):
    return [s["visual_elements"]["stage"].get("backdrop") for s in script["scenes"]]


class PrepareTests(_Cache):
    def test_outdoor_scenes_get_the_backdrop_and_indoor_stays(self):
        script = _story()
        used = bg.prepare_backdrops(script, "minecraft")
        outdoor, indoor = _backdrops(script)
        self.assertIsNone(indoor)
        self.assertTrue(bg.backdrop_exists(outdoor["image"]))
        self.assertEqual((outdoor["floor_color"], outdoor["prompt"][:4]), ("#2B2A36", "lone"))
        self.assertEqual([(u["scene"], u["tier"]) for u in used], [("cena_1", "procedural")])
        self.assertEqual(bg.prepare_backdrops(script, "minecraft")[0]["tier"], "cache")

    def test_blueprint_prompt_wins_and_lessons_or_editorial_styles_get_none(self):
        wanted = {"needed": True, "prompt": "frozen research base", "fog_color": "#101010", "floor_color": "branco"}
        script = _story(narrations=("A neve não parava.",), setting_backdrop=wanted)
        bg.prepare_backdrops(script, "minecraft")
        self.assertEqual({k: v for k, v in _backdrops(script)[0].items() if k != "image"}, {"prompt": "frozen research base", "fog_color": "#101010"})
        for script, style in ((_story("educativo"), "minecraft"), (_story(), "dan_koe")):
            self.assertFalse(sr.supports_stage("dan_koe"))
            self.assertEqual(bg.prepare_backdrops(script, style), [])
            self.assertEqual(_backdrops(script), [None, None])

    def test_style_change_repaints_the_saved_backdrop(self):
        script = _story()
        bg.prepare_backdrops(script, "minecraft")
        before = _backdrops(script)[0]["image"]
        bg.prepare_backdrops(script, "vox")
        self.assertNotEqual(_backdrops(script)[0]["image"], before)

    def test_missing_file_is_regenerated_or_stripped(self):
        script = _story("educativo")
        stages = [s["visual_elements"]["stage"] for s in script["scenes"]]
        stages[0]["backdrop"] = {"image": "assets/worlds_cache/sumiu.jpg", "prompt": PROMPT}
        stages[1]["backdrop"] = {"image": "assets/worlds_cache/sumiu.jpg"}
        with mock.patch.object(bg, "registrar_log") as log:
            used = bg.prepare_backdrops(script, "minecraft")
        first, second = _backdrops(script)
        self.assertTrue(bg.backdrop_exists(first["image"]))
        self.assertIsNone(second)
        self.assertEqual(len(used), 1)
        self.assertTrue(any("segue sem cenário" in c.args[0] for c in log.call_args_list))

    def test_traversal_never_counts_as_existing(self):
        self.assertFalse(bg.backdrop_exists("assets/worlds_cache/../../x.jpg"))


class PipelineTests(_Cache):
    def test_worker_hands_the_renderer_only_existing_backdrops(self):
        os.environ["VF_RENDER_DIR"] = os.path.join(self.tmp.name, "render")
        channel = storage.create_channel(nome="Canal Cenário Teste", formato="9:16")
        self.addCleanup(storage.delete_channel, channel)
        audio = os.path.join(self.tmp.name, "a.wav")
        open(audio, "wb").write(b"x")
        tts = {
            "total_duration_sec": 4.0, "audio_path": audio, "scene_hashes": [], "captions": [],
            "scenes_timing": [{"start_sec": 0.0, "duration_sec": 4.0}],
        }
        manual = {"title": "Farol", "scenes": [{"id": "a", "narration": "O farol da ilha nunca apaga.", "headline": "Farol", "visual_elements": {"stage": {
            "world": "dark_reveal", "actors": [{"id": "joao"}], "backdrop": {"image": "assets/worlds_cache/apagado.jpg", "prompt": PROMPT}}}}]}
        rendered = {}

        def fake_render(**kwargs):
            rendered.update(kwargs)
            raise ValueError("fim do teste")

        with mock.patch.object(pipeline, "synthesize_script_audio", return_value=tts), mock.patch.object(
            pipeline, "mix_and_normalize_audio", return_value={"audio_path": audio, "duration_sec": 4.0, "bgm_used": "", "normalized_lufs": -14}
        ), mock.patch.object(pipeline, "render_video_with_remotion", side_effect=fake_render):
            job = pipeline.start_video_production(
                channel, "Farol", template_type=sr.UNIVERSAL_TEMPLATE_ID, style_id="stick_figure", roteiro_manual=manual, sync=True, auto_resume=False)
        self.addCleanup(storage.delete_video_job, job)
        self.assertIn("script", rendered, storage.get_video_job(job)["erro"])
        backdrop = rendered["script"]["scenes"][0]["visual_elements"]["stage"]["backdrop"]
        self.assertNotIn("apagado", backdrop["image"])
        self.assertTrue(bg.backdrop_exists(backdrop["image"]))


if __name__ == "__main__":
    unittest.main()
