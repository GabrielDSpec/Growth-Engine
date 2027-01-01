"""Texturas e sprites do ComfyUI (simulado): fallback, ordem da VRAM, cache determinístico, recorte e limpeza."""

import copy
import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from PIL import Image

from core.video_factory import comfy_assets, wan_provider
from scripts import clean_generated_assets as cleaner


def _png(mode, size=(512, 512), cut=True):
    image = Image.new(mode, size, (200, 60, 40, 255) if mode == "RGBA" else (200, 60, 40))
    if mode == "RGBA" and cut:
        image = Image.new(mode, size, (0, 0, 0, 0))
        image.paste((200, 60, 40, 255), (128, 128, 384, 448))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


class FakeServers:
    """ComfyUI e Ollama no mesmo `urlopen`, anotando a ordem das chamadas."""

    def __init__(self, offline=False, sprite=None, fail=False):
        self.calls, self.loaded, self.graphs = [], ["modelo:4b"], []
        self.offline, self.sprite, self.fail = offline, sprite or _png("RGBA"), fail

    def __call__(self, request, timeout=None):
        url = request if isinstance(request, str) else request.full_url
        body = json.loads(request.data) if not isinstance(request, str) and request.data else None
        path = "/" + url.split("/", 3)[3]
        self.calls.append(path.split("?")[0])
        if "11434" in url:
            if path == "/api/tags":
                return io.BytesIO(b'{"models": [{"name": "modelo:4b"}]}')
            if path == "/api/ps":
                return io.BytesIO(json.dumps({"models": [{"name": n} for n in self.loaded]}).encode())
            if path == "/api/generate":
                assert body["keep_alive"] == 0
                self.loaded = []
            return io.BytesIO(b"{}")
        if self.offline:
            raise urllib.error.URLError("recusada")
        if path == "/prompt":
            self.graphs.append(body["prompt"])
            return io.BytesIO(json.dumps({"prompt_id": f"p{len(self.graphs)}"}).encode())
        if path.startswith("/history/"):
            prompt_id = path.rsplit("/", 1)[1]
            if self.fail:
                return io.BytesIO(json.dumps({prompt_id: {"status": {"status_str": "error"}}}).encode())
            kind = "sprite" if "11" in self.graphs[int(prompt_id[1:]) - 1] else "texture"
            item = {"filename": f"{kind}.png", "subfolder": "growth_engine", "type": "output"}
            return io.BytesIO(json.dumps({prompt_id: {"status": {"completed": True}, "outputs": {"7": {"images": [item]}}}}).encode())
        if path.startswith("/view"):
            return io.BytesIO(self.sprite if "sprite" in path else _png("RGB", (768, 768)))
        return io.BytesIO(b"{}")


def _scenes():
    anchors = [
        {"id": "a1", "kind": "window", "slot": "wall_mount", "surface_detail": "stars"},
        {"id": "a2", "kind": "crate", "slot": "left_side", "texture": "assets/generated/textures/velha.png"},
    ]
    props = [{"id": "p1", "kind": "astrolabe", "source": "svg_icon"}, {"id": "p2", "kind": "chair", "source": "native", "sprite": "x.png"}]
    stage = {"set_3d": {"anchors": anchors, "place": "observatorio", "lighting": "moonlit"}, "props": props}
    return [{"id": "cena_1", "visual_elements": {"stage": stage}}, {"id": "cena_2", "visual_elements": {"stage": copy.deepcopy(stage)}}]


def _stage(scenes, index=0):
    return scenes[index]["visual_elements"]["stage"]


class ComfyAssetsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "textures"
        env = {k: v for k, v in os.environ.items() if not k.startswith(("VF_COMFY_", "VF_WAN_", "LLM_", "FCC_"))}
        env.update(VF_COMFY_ASSETS="1", VF_GENERATED_DIR=tmp.name, LLM_BASE_URL="http://127.0.0.1:11434/v1", LLM_MODEL="modelo:4b")
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_with(self, server, style="flat_vector", scenes=None):
        scenes = scenes or _scenes()
        with mock.patch.object(wan_provider.urllib.request, "urlopen", side_effect=server):
            report = comfy_assets.prepare_comfy_assets(scenes, style)
        return scenes, report

    def test_disabled_never_calls_and_drops_stale_links(self):
        os.environ["VF_COMFY_ASSETS"] = "0"
        server = FakeServers()
        scenes, report = self.run_with(server)
        self.assertEqual((server.calls, report["textures"], report["warning"]), ([], 0, ""))
        self.assertNotIn("texture", _stage(scenes)["set_3d"]["anchors"][1])
        self.assertNotIn("sprite", _stage(scenes)["props"][1])

    def test_offline_falls_back_without_touching_ollama(self):
        server = FakeServers(offline=True)
        scenes, report = self.run_with(server)
        self.assertEqual(server.calls, ["/system_stats"])
        self.assertIn("indisponível", report["warning"])
        self.assertNotIn("texture", _stage(scenes)["set_3d"]["anchors"][0])
        self.assertEqual(_stage(scenes)["set_3d"]["anchors"][0]["surface_detail"], "stars")

    def test_online_order_cache_and_second_run_without_calls(self):
        server = FakeServers()
        scenes, report = self.run_with(server)
        self.assertEqual((report["generated"], report["textures"], report["sprites"], report["warning"]), (2, 2, 2, ""))
        calls = server.calls
        self.assertEqual(calls[0], "/system_stats")
        self.assertLess(calls.index("/api/generate"), calls.index("/prompt"))
        self.assertEqual((calls[-1], calls.count("/free"), calls.count("/prompt")), ("/free", 1, 2))
        anchor = _stage(scenes)["set_3d"]["anchors"][0]
        with Image.open(self.folder / Path(anchor["texture"]).name) as image:
            self.assertEqual(image.size, (512, 512))
        with Image.open(self.folder / Path(_stage(scenes, 1)["props"][0]["sprite"]).name) as image:
            self.assertEqual((image.mode, image.size), ("RGBA", (256, 320)))
        latent = server.graphs[0]["4"]["inputs"]
        self.assertEqual((latent["width"], latent["height"]), (512, 512))
        self.assertNotRegex(json.dumps(server.graphs), r"%[A-Z_]+%")

        again = FakeServers()
        second, report = self.run_with(again)
        self.assertEqual((again.calls, report["generated"]), ([], 0))
        self.assertEqual(_stage(second)["set_3d"]["anchors"][0]["texture"], anchor["texture"])

    def test_pixel_styles_get_small_textures_and_3d_gets_no_sprite(self):
        scenes, report = self.run_with(FakeServers(), style="minecraft")
        self.assertEqual((report["textures"], report["sprites"]), (2, 0))
        with Image.open(self.folder / Path(_stage(scenes)["set_3d"]["anchors"][0]["texture"]).name) as image:
            self.assertEqual(image.size, (64, 64))

    def test_key_depends_on_prompt_model_and_style(self):
        base = comfy_assets.request("texture", "céu", "ps2")
        self.assertEqual(base, comfy_assets.request("texture", "céu", "ps2"))
        os.environ["VF_COMFY_MODEL"] = "outro.safetensors"
        other_model = comfy_assets.request("texture", "céu", "ps2")
        keys = {base["key"], other_model["key"], comfy_assets.request("texture", "mar", "ps2")["key"], comfy_assets.request("texture", "céu", "ps1")["key"]}
        self.assertEqual(len(keys), 4)

    def test_failed_cutout_and_execution_error_still_free_the_vram(self):
        for server in (FakeServers(sprite=_png("RGBA", cut=False)), FakeServers(fail=True)):
            scenes, report = self.run_with(server)
            self.assertTrue(report["warning"])
            self.assertEqual(server.calls[-1], "/free")
            self.assertNotIn("sprite", _stage(scenes)["props"][0])

    def test_wan_releases_only_after_queueing(self):
        server = FakeServers()
        provider = wan_provider.Wan22Provider()
        with mock.patch.object(wan_provider.urllib.request, "urlopen", side_effect=server):
            provider.release()
            provider.queue({})
            provider.release()
        self.assertEqual(server.calls, ["/prompt", "/free"])

    def _record(self, name, status, mtime, image=True):
        self.folder.mkdir(parents=True, exist_ok=True)
        if image:
            (self.folder / f"{name}.png").write_bytes(b"x" * 600_000)
        meta = self.folder / f"{name}.json"
        meta.write_text(json.dumps({"status": status}), encoding="utf-8")
        os.utime(meta, (mtime, mtime))

    def test_clean_keeps_approved_and_respects_dry_run_and_ceiling(self):
        self._record("aprovado", "approved", 1)
        self._record("velho", "draft", 2)
        self._record("novo", "draft", 3)
        self._record("sem_imagem", "draft", 4, image=False)
        (self.folder / "solta.png").write_bytes(b"x")
        before = sorted(os.listdir(self.folder))
        with mock.patch("builtins.print"):
            cleaner.main(["--dry-run"])
            self.assertEqual(sorted(os.listdir(self.folder)), before)
            cleaner.main(["--max-mb", "1.2"])
            self.assertEqual(sorted(os.listdir(self.folder)), ["aprovado.json", "aprovado.png", "novo.json", "novo.png"])
            cleaner.main([])
        self.assertEqual(sorted(os.listdir(self.folder)), ["aprovado.json", "aprovado.png"])

    def test_loader_stays_out_of_the_pure_stage_folders(self):
        source = Path(__file__).resolve().parents[1] / "remotion_studio" / "src"
        self.assertIn("delayRender", (source / "components" / "textureLoader.ts").read_text(encoding="utf-8"))
        for folder in ("stage", "stage2d", "stage3d"):
            for path in (source / "styles" / folder).rglob("*.ts*"):
                self.assertNotRegex(path.read_text(encoding="utf-8"), r"TextureLoader\(\)\.load|useLoader|Suspense", path.name)


if __name__ == "__main__":
    unittest.main()
