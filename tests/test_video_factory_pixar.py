"""Estilo `pixar_3d`: SFW fixo, raiz no HD externo, ComfyUI simulado e o `opentelemetry` do estúdio."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from core.video_factory import pipeline, pixar_provider as pixar, remotion_renderer, routes, storage
from core.video_factory import style_registry as sr
from core.video_factory.wan_provider import WanError

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "local_modules" / "pixar_studio" / "vendor"


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (8, 8), "#336699").save(out, "PNG")
    return out.getvalue()


class FakeComfy:
    """ComfyUI em memória; `fail_at` derruba o serviço na enésima imagem."""

    url, timeout = "http://127.0.0.1:8188", 5.0

    def __init__(self, calls, online=True, fail_at=0, checkpoints=(pixar.CHECKPOINT,)):
        self.calls, self.online, self.fail_at, self.checkpoints = calls, online, fail_at, list(checkpoints)
        self.workflows = []

    def _json(self, path, body=None, timeout=0):
        if not self.online:
            raise WanError("offline")
        if path == "/system_stats":
            return {"devices": [{"name": "AMD Radeon RX 9060 XT"}]}
        return {"CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": [self.checkpoints]}}}}

    def queue(self, workflow):
        if len(self.workflows) + 1 == self.fail_at:
            raise WanError("ComfyUI caiu")
        self.workflows.append(workflow)
        self.calls.append("queue")
        return str(len(self.workflows))

    def _wait(self, prompt_id, deadline):
        return {"filename": f"{prompt_id}.png"}

    def download(self, item):
        return _png()

    def release(self):
        self.calls.append("free")


def _llm(messages, response_schema=None):
    count = len(json.loads(messages[1]["content"].split("in order: ")[1].split("\n")[0]))
    return json.dumps({
        "characters": [{"name": "Lia", "look": "a little girl, 7 years old, curly red hair, yellow raincoat"}],
        "scenes": [{"prompt": f"child finds a puppy in the garden, moment {i}", "characters": ["Lia"]} for i in range(count)],
    })


def _script(count=3):
    return {
        "title": "O cachorrinho perdido",
        "scenes": [{"id": f"cena_{i + 1}", "narration": f"A menina procura o bichinho, parte {i}.", "headline": "Criança e filhote"} for i in range(count)],
    }


class _Disk(unittest.TestCase):
    """HD externo de mentira: marcador, raiz `pixar_3d`, temporários e a raiz comum, todos em pastas temporárias."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.marker = base / "hd" / ".estudio_hd"
        self.marker.parent.mkdir()
        self.marker.write_text("ok")
        self.pixar_root, self.common_root = base / "hd" / "fabrica-pixar", base / "c"
        env = mock.patch.dict(os.environ, {
            "VF_PIXAR_MARKER": str(self.marker), "VF_PIXAR_RENDER_DIR": str(self.pixar_root),
            "VF_PIXAR_TEMP_DIR": str(base / "hd" / "tmp"), "VF_RENDER_DIR": str(self.common_root),
        })
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(self.tmp.cleanup)
        self.calls = []

    def comfy(self, **kwargs):
        fake = FakeComfy(self.calls, **kwargs)
        patcher = mock.patch.object(pixar, "client", return_value=fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        release = mock.patch.object(pixar, "release_local_llm", side_effect=lambda: self.calls.append("ollama"))
        release.start()
        self.addCleanup(release.stop)
        return fake


class RegistryAndWorkflowTests(unittest.TestCase):
    def test_style_is_listed_with_the_others(self):
        style = sr.get_style("pixar_3d")
        self.assertEqual((style["engine"], style["image_source"], style["full_frame"]), ("cinema", "comfy_sfw", True))
        self.assertFalse(sr.supports_stage("pixar_3d"))
        self.assertIn("pixar_3d", [s["id"] for f in sr.list_families() for s in f["styles"]])

    def test_workflow_is_fixed_and_validated(self):
        graph = json.loads(pixar.WORKFLOW_PATH.read_text(encoding="utf-8"))
        self.assertEqual(graph["1"]["inputs"]["ckpt_name"], pixar.CHECKPOINT)
        sampler = graph["5"]["inputs"]
        self.assertEqual((sampler["steps"], sampler["cfg"], sampler["sampler_name"], sampler["scheduler"]), (8, 2.0, "euler_ancestral", "karras"))
        self.assertNotIn("Lora", pixar.WORKFLOW_PATH.read_text(encoding="utf-8"))
        self.assertIn("nsfw", pixar.NEGATIVE_PROMPT)

    def test_seed_comes_from_job_and_scene(self):
        self.assertEqual(pixar.seed_for("vid_a", 0), pixar.seed_for("vid_a", 0))
        self.assertEqual(pixar.seed_for("vid_a", 1), (pixar.seed_for("vid_a", 0) + 1) % 2**32)
        self.assertNotEqual(pixar.seed_for("vid_a", 0), pixar.seed_for("vid_b", 0))


class SafetyTests(unittest.TestCase):
    def test_children_stories_are_never_blocked(self):
        for text in (
            "a little boy and a small puppy playing in the park", "uma criança e o menino com o bichinho",
            "a baby fox, a 5 years old girl and a teen at elementary school", "na sexta-feira o menino foi à escola",
        ):
            with self.subTest(text=text):
                self.assertEqual(pixar.check_safe(text, "cena 1"), text)

    def test_sexual_terms_are_blocked(self):
        for text in ("nude figure", "a sexy pose", "lingerie", "pessoa nua"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                pixar.check_safe(text, "cena 1")

    def test_factory_never_loads_the_private_studio(self):
        code = (
            "import sys; from core.video_factory import pixar_provider as p; p.check_safe('a puppy', 'x'); "
            "assert not any('pixar_studio' in x for x in sys.path); "
            "loaded = {m for m in sys.modules if m.startswith('local_modules.pixar_studio.')}; "
            "assert loaded <= {'local_modules.pixar_studio.core', 'local_modules.pixar_studio.core.safety'}, loaded"
        )
        subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True)


class ImageTests(_Disk):
    def _prepare(self, job_dir, script=None, llm=_llm, job_id="vid_abc"):
        return pixar.prepare_scene_images(script or _script(), job_id, str(job_dir), "short_9_16", llm=llm)

    def test_vram_order_output_on_external_drive_and_cache(self):
        fake = self.comfy()
        job_dir = self.pixar_root / "canal" / "vid_abc"
        first = self._prepare(job_dir)
        self.assertEqual(self.calls, ["ollama", "queue", "queue", "queue", "free"])
        self.assertEqual(sorted(first["files"]), ["scene_cena_1", "scene_cena_2", "scene_cena_3"])
        self.assertTrue(all(Path(f).is_relative_to(self.pixar_root) and os.path.getsize(f) for f in first["files"].values()))
        latent = fake.workflows[0]["4"]["inputs"]
        self.assertEqual((latent["width"], latent["height"]), (768, 1344))
        self.assertIn("yellow raincoat", fake.workflows[0]["2"]["inputs"]["text"])
        self.calls.clear()
        again = self._prepare(job_dir, llm=mock.Mock(side_effect=AssertionError("descrições já salvas")))
        self.assertEqual(again["files"], first["files"])
        self.assertEqual((self.calls, again["report"]["generated"]), ([], 0))

    def test_generic_appearance_is_not_sent_to_the_llm(self):
        self.comfy()
        script = _script(1)
        script["cast_bible"] = [
            {"name": "Pingo", "appearance": {"top": "shirt"}},
            {"name": "Nina", "cast_profile": "nina", "appearance": {"hair_color": "#AA3300"}},
        ]
        llm = mock.Mock(side_effect=_llm)
        self._prepare(self.pixar_root / "y", script=script, llm=llm)
        asked = llm.call_args.args[0][1]["content"]
        self.assertNotIn('"shirt"', asked)
        self.assertIn("#AA3300", asked)

    def test_each_look_replaces_its_own_name(self):
        looks = {"nina": "a girl in a pink dress", "pingo": "a brown puppy"}
        self.assertEqual(pixar._cast_in("Nina runs after Pingo.", ["Nina", "Pingo"], looks), "a girl in a pink dress runs after a brown puppy")
        self.assertEqual(pixar._cast_in("a sunny park", ["Pingo"], looks), "a sunny park and a brown puppy")

    def test_failure_keeps_finished_images_and_resume_completes(self):
        job_dir = self.pixar_root / "canal" / "vid_abc"
        self.comfy(fail_at=2)
        with self.assertRaisesRegex(RuntimeError, "subir_comfyui_amd"):
            self._prepare(job_dir)
        self.assertEqual(len(list((job_dir / "pixar").glob("*.png"))), 1)
        self.assertEqual(self.calls[-1], "free")
        self.comfy()
        self.assertEqual(self._prepare(job_dir)["report"]["generated"], 2)

    def test_sexual_prompt_stops_before_the_gpu(self):
        self.comfy()
        script = _script(1)
        script["scenes"][0]["image_prompt"] = "nude person"
        with self.assertRaisesRegex(ValueError, "cena 1"):
            self._prepare(self.pixar_root / "x", script=script)
        self.assertEqual(self.calls, [])

    def test_missing_drive_writes_nothing(self):
        self.comfy()
        self.marker.unlink()
        with self.assertRaisesRegex(ValueError, "HD externo"):
            remotion_renderer.get_job_render_dir("canal", "vid_abc", "pixar_3d")
        with self.assertRaisesRegex(ValueError, "HD externo"):
            self._prepare(self.pixar_root / "x")
        self.assertFalse(self.pixar_root.exists())
        self.assertFalse(self.common_root.exists())

    def test_availability_explains_each_problem(self):
        self.comfy(online=False)
        state = pixar.availability()
        self.assertFalse(state["available"])
        self.assertIn(pixar.START_HINT, " ".join(state["reasons"]))
        status = pixar.styles_status()
        self.assertTrue(status["styles"]["ps2"]["available"])
        self.assertEqual(status["styles"]["pixar_3d"]["requirements"], {"gpu": True, "comfyui": True, "external_drive": True})
        self.assertFalse(status["styles"]["pixar_3d"]["available"])
        self.comfy(checkpoints=["outro.safetensors"])
        self.assertIn(pixar.CHECKPOINT, " ".join(pixar.availability()["reasons"]))

    def test_media_roots_and_temp_follow_the_external_drive(self):
        self.assertIn(self.pixar_root.resolve(), routes._allowed_media_roots())
        self.assertEqual(remotion_renderer._remotion_env("pixar_3d")["TEMP"], os.environ["VF_PIXAR_TEMP_DIR"])
        self.assertNotEqual(remotion_renderer._remotion_env("ps2").get("TEMP"), os.environ["VF_PIXAR_TEMP_DIR"])


class JobTests(_Disk):
    def setUp(self):
        super().setUp()
        self.channel_id = storage.create_channel(nome="Canal Pixar Teste", formato="9:16", default_template=sr.UNIVERSAL_TEMPLATE_ID)
        self.addCleanup(storage.delete_channel, self.channel_id)

    def _run(self, **kwargs):
        rendered = {}

        def fake_render(**render_kwargs):
            rendered.update(render_kwargs)
            raise ValueError("fim do teste")

        audio = os.path.join(self.tmp.name, "a.wav")
        Path(audio).write_bytes(b"x")
        tts = {
            "total_duration_sec": 12.0, "audio_path": audio, "scene_hashes": [], "captions": [],
            "scenes_timing": [{"start_sec": 4.0 * i, "duration_sec": 4.0} for i in range(8)],
        }
        with mock.patch.object(pipeline, "synthesize_script_audio", return_value=tts), mock.patch.object(
            pipeline, "mix_and_normalize_audio", return_value={"audio_path": audio, "duration_sec": 12.0, "bgm_used": "", "normalized_lufs": -14}
        ), mock.patch.object(pipeline, "render_video_with_remotion", side_effect=fake_render), mock.patch.object(
            pipeline, "_discover_channel_broll", return_value={"default": audio}
        ), mock.patch.object(pipeline, "prepare_backdrops", side_effect=AssertionError("sem cenário pintado")):
            job_id = pipeline.start_video_production(
                self.channel_id, "Filhote", template_type=sr.UNIVERSAL_TEMPLATE_ID, style_id="pixar_3d", modo_teste_rapido=True, sync=True, **kwargs,
            )
        self.addCleanup(storage.delete_video_job, job_id)
        return job_id, rendered

    def test_job_lives_on_the_external_drive_and_renders_the_images(self):
        self.comfy()
        job_id, rendered = self._run()
        job_dir = Path(rendered["job_dir"])
        self.assertTrue(job_dir.is_relative_to(self.pixar_root))
        self.assertTrue(rendered["broll_files"])
        self.assertTrue(all(k.startswith("scene_") and v.endswith(".png") for k, v in rendered["broll_files"].items()))
        self.assertFalse(self.common_root.exists() and any(self.common_root.rglob(job_id)))
        self.assertTrue(storage.delete_video_job(job_id))
        self.assertFalse(job_dir.exists())

    def test_offline_comfyui_refuses_the_job_without_creating_it(self):
        self.comfy(online=False)
        before = len(storage.list_video_jobs(channel_id=self.channel_id))
        with self.assertRaisesRegex(ValueError, "subir_comfyui_amd"):
            self._run()
        self.assertEqual(len(storage.list_video_jobs(channel_id=self.channel_id)), before)
        self.assertFalse(self.pixar_root.exists())


@unittest.skipUnless((VENDOR / "fastapi").is_dir(), "dependências do estúdio não instaladas (vendor/)")
class OpenTelemetryTests(unittest.TestCase):
    """O pacote é dividido entre pastas: só pode existir a versão do .venv."""

    def test_vendor_has_no_opentelemetry(self):
        self.assertFalse(list(VENDOR.glob("opentelemetry*")))
        requirements = (VENDOR.parent / "requirements-studio.txt").read_text(encoding="utf-8")
        self.assertNotIn("\nopentelemetry", requirements)

    def test_studio_imports_before_and_after_the_venv_opentelemetry(self):
        otel = "import opentelemetry.trace, opentelemetry.context, opentelemetry.environment_variables; "
        studio = "from local_modules.pixar_studio.web.router import create_app; create_app(); "
        for label, code in (("estúdio depois", otel + studio), ("estúdio antes", studio + otel)):
            with self.subTest(label):
                done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stderr[-1500:])


if __name__ == "__main__":
    unittest.main()
