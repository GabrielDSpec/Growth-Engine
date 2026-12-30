"""Clipes do Wan 2.2: pedido ao ComfyUI (simulado), cache, falhas silenciosas e contrato de `brollMap`."""

import io
import json
import os
import re
import tempfile
import unittest
import urllib.error
from unittest import mock

from core.video_factory import wan_provider as wan
from core.video_factory.checkpoints import compute_render_fingerprint
from core.video_factory.remotion_renderer import build_remotion_props, measure_broll_frames

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MP4 = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 64
SCENES = [
    {"id": "cena_1", "headline": "O abraço", "narration": "Ele correu.", "broll_tag": ""},
    {"id": "cena_2", "headline": "Rua", "narration": "Uma rua vazia.", "broll_tag": "rua"},
    {"id": "cena_3", "headline": "Fim", "narration": "Acabou."},
]


class FakeComfy:
    """Responde como o ComfyUI: fila, uma consulta ainda sem resultado, histórico e arquivo."""

    def __init__(self, blob=MP4, entry=None):
        self.calls, self.blob, self.polls = [], blob, 0
        self.entry = entry if entry is not None else {"status": {"completed": True}, "outputs": {"58": {"images": [{"filename": "wan22_1.mp4", "subfolder": "growth_engine", "type": "output"}], "animated": [True]}}}

    def __call__(self, request, timeout=None):
        path = request.full_url.split("8188", 1)[1]
        self.calls.append((path, json.loads(request.data) if request.data else None))
        if path.startswith("/view"):
            return io.BytesIO(self.blob)
        if path == "/prompt":
            return io.BytesIO(b'{"prompt_id": "abc"}')
        if path.startswith("/history"):
            self.polls += 1
            return io.BytesIO(json.dumps({"abc": self.entry} if self.polls > 1 else {}).encode())
        return io.BytesIO(b"{}")


class WanProviderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = {k: v for k, v in os.environ.items() if not k.startswith("VF_WAN_")}
        patcher = mock.patch.dict(os.environ, {**env, "VF_WAN_ENABLED": "1"}, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def provider(self, mode=None):
        return wan.Wan22Provider(mode=mode, cache_dir=self.tmp.name, poll_sec=0)

    def fill(self, server, mode=None, style="anthropic", files=None):
        with mock.patch.object(wan.urllib.request, "urlopen", side_effect=server) as urlopen:
            result = self.provider(mode).fill_broll(SCENES, style, "9:16", files or {})
        return result["files"], result["report"], urlopen

    def test_off_by_default_and_never_calls_the_network(self):
        for value in ("0", ""):
            with mock.patch.dict(os.environ, {"VF_WAN_ENABLED": value}):
                files, report, urlopen = self.fill(FakeComfy(), files={"rua": "x.mp4"})
            self.assertEqual((files, report["status"]), ({"rua": "x.mp4"}, "desligado"))
            urlopen.assert_not_called()

    def test_job_choice_overrides_the_server(self):
        self.assertFalse(self.provider("off").enabled)
        with mock.patch.dict(os.environ, {"VF_WAN_ENABLED": "0"}):
            chosen = self.provider("broll_scenes")
        self.assertEqual((chosen.enabled, chosen.mode), (True, "broll_scenes"))
        self.assertEqual(wan.normalize_wan_mode("qualquer"), "")

    def test_success_queues_polls_and_downloads_the_hook(self):
        server = FakeComfy()
        files, report, _ = self.fill(server)
        self.assertEqual((report["status"], report["clips"], list(files)), ("ok", ["cena_1"], ["scene_cena_1"]))
        with open(files["scene_cena_1"], "rb") as handle:
            self.assertEqual(handle.read(), MP4)
        self.assertEqual([c[0].split("?")[0].split("/")[1] for c in server.calls], ["system_stats", "prompt", "history", "history", "view"])
        graph = server.calls[1][1]["prompt"]
        self.assertNotRegex(json.dumps(graph), r"%[A-Z]+%")
        latent = graph["55"]["inputs"]
        self.assertEqual((latent["width"], latent["height"], (latent["length"] - 1) % 4), (704, 1280, 0))
        self.assertEqual(graph["37"]["inputs"]["unet_name"], "wan2.2_ti2v_5b_fp8.safetensors")
        self.assertEqual(graph["8"]["class_type"], "VAEDecodeTiled")
        self.assertIn("O abraço", graph["6"]["inputs"]["text"])

    def test_cache_hit_does_not_use_the_network(self):
        first, _, _ = self.fill(FakeComfy())
        again, report, urlopen = self.fill(AssertionError("não deveria chamar"))
        self.assertEqual((again, report["status"]), (first, "ok"))
        urlopen.assert_not_called()

    def test_cache_key_depends_on_prompt_style_and_aspect(self):
        provider = self.provider()
        keys = {provider.cache_key(*args) for args in (("a", "vox", "9:16"), ("b", "vox", "9:16"), ("a", "graph", "9:16"), ("a", "vox", "16:9"))}
        self.assertEqual(len(keys), 4)

    def test_failures_keep_the_normal_render(self):
        broken = {"status": {"status_str": "error"}, "outputs": {}}
        http_400 = urllib.error.HTTPError("http://x", 400, "bad", {}, io.BytesIO(b"node missing"))
        cases = {
            "offline": urllib.error.URLError("recusado"),
            "timeout de rede": TimeoutError("timed out"),
            "http": http_400,
            "erro no fluxo": FakeComfy(entry=broken),
            "arquivo inválido": FakeComfy(blob=b"<html>erro</html>"),
        }
        for name, server in cases.items():
            with self.subTest(name):
                files, report, _ = self.fill(server, files={"rua": "x.mp4"})
                self.assertEqual((files, report["status"]), ({"rua": "x.mp4"}, "sem_clipe"))
                self.assertTrue(report["warning"])
                self.assertEqual(os.listdir(self.tmp.name), [])

    def test_deadline_gives_up_and_leaves_the_queue(self):
        server = FakeComfy()
        clock = iter([0.0, 1.0, 9999.0, 9999.0])
        with mock.patch.object(wan.time, "monotonic", side_effect=lambda: next(clock)):
            _, report, _ = self.fill(server)
        self.assertIn("tempo esgotado", report["warning"])
        self.assertEqual(server.calls[-1], ("/queue", {"delete": ["abc"]}))

    def test_scene_selection_respects_mode_and_channel_clips(self):
        def picked(mode, style, files=None):
            return [i for i, _ in self.provider(mode).scenes_to_generate(SCENES, style, files or {})]

        self.assertEqual(picked("hook_only", "anthropic"), [0])
        self.assertEqual(picked("broll_scenes", "anthropic"), [0, 1, 2])
        self.assertEqual(picked("broll_scenes", "stylized_3d"), [0, 1])
        self.assertEqual(picked("broll_scenes", "stylized_3d", {"rua": "rua.mp4"}), [0])


class BrollContractTests(unittest.TestCase):
    def _read(self, *parts):
        with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
            return handle.read()

    def test_props_only_change_when_there_are_clips(self):
        script = {"template_type": "universal_styles", "style_id": "vox", "scenes": SCENES}
        args = ({"nome": "Canal"}, script, {"total_duration_sec": 9}, "a.wav")
        plain = build_remotion_props(*args)
        self.assertEqual(plain["brollMap"], {})
        self.assertFalse({"brollFramesMap", "brollMode"} & set(plain))
        full = build_remotion_props(*args, broll_map={"rua": "u"}, broll_frames={"rua": 89}, broll_mode="hook")
        self.assertEqual((full["brollMap"], full["brollFramesMap"], full["brollMode"]), ({"rua": "u"}, {"rua": 89}, "hook"))

    def test_clips_change_the_render_fingerprint(self):
        def fingerprint(**extra):
            return compute_render_fingerprint({"scenes": SCENES}, "", "universal_styles", "short_9_16", **extra)

        self.assertEqual(fingerprint(), fingerprint(scene_clips=[]))
        self.assertNotEqual(fingerprint(), fingerprint(scene_clips=["a.mp4"]))

    def test_unreadable_clip_has_no_duration(self):
        self.assertEqual(measure_broll_frames({"rua": "nao_existe.mp4", "foto": "foto.png"}), {})

    def test_layer_is_muted_looped_and_deterministic(self):
        layer = self._read("remotion_studio", "src", "styles", "primitives", "BrollLayer.tsx")
        for part in ("<OffthreadVideo", " muted ", "<Loop", "objectFit: 'cover'"):
            self.assertIn(part, layer)
        self.assertIsNone(re.search(r"Math\.random|Date\.now|useState|useEffect", layer))

    def test_panel_offers_every_mode(self):
        panel = self._read("frontend", "video_factory.js")
        for mode in (*wan.WAN_MODES, "off"):
            self.assertIn(f"['{mode}'", panel)


if __name__ == "__main__":
    unittest.main()
