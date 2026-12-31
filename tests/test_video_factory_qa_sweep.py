"""Regressões achadas na varredura visual de todas as famílias de estilo."""

import json
import os
import subprocess
import threading
import sys
import tempfile
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from core.video_factory import llm_resolver
from core.video_factory import remotion_renderer as renderer
from core.video_factory import script_planner as sp
from core.video_factory import style_registry

ROOT = Path(__file__).resolve().parents[1]
STUDIO = ROOT / "remotion_studio"


def run_ts(source: str):
    """Empacota um trecho TypeScript do estúdio e devolve o JSON que ele imprime."""
    bundle = (
        "const { buildSync } = require('esbuild');"
        "const out = buildSync({ stdin: { contents: require('fs').readFileSync(0, 'utf8'), resolveDir: process.cwd(), loader: 'tsx' },"
        " bundle: true, write: false, platform: 'node', format: 'cjs', jsx: 'automatic', logLevel: 'error' }).outputFiles[0].text;"
        "new Function('require', 'module', 'exports', out)(require, { exports: {} }, {});"
    )
    done = subprocess.run(["node", "-e", bundle], cwd=STUDIO, input=source, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stderr[-1500:]
    return json.loads(done.stdout.strip().splitlines()[-1])


@unittest.skipUnless((STUDIO / "node_modules").is_dir(), "requer node_modules")
class InventedDataTests(unittest.TestCase):
    def test_data_layouts_need_data(self):
        picked = run_ts(
            "import {resolveLayoutVariant as r} from './src/components/SceneKit';"
            "const two = [{label: 'a', value: 1}, {label: 'b', value: 2}];"
            "console.log(JSON.stringify([...[0,1,2,3,4,5].map((i) => r({} as any, i)), r({layout_variant: 'big_stat'} as any, 0),"
            " r({layout_variant: 'split_compare', chart_data: two.slice(1)} as any, 0), r({layout_variant: 'split_compare', chart_data: two} as any, 0),"
            " r({stat_callout: {value: '3', label: 'x'}} as any, 0)]));"
        )
        self.assertNotIn("big_stat", picked[:8])
        self.assertNotIn("split_compare", picked[:8])
        self.assertEqual(picked[8:], ["split_compare", "big_stat"])
        source = (STUDIO / "src" / "components" / "SceneKit.tsx").read_text(encoding="utf-8")
        for invented in ("Impacto chave", "Erro comum", "Jeito certo"):
            self.assertNotIn(invented, source)


class HeadlineHaloTests(unittest.TestCase):
    def test_stage_headline_is_outlined_in_every_style(self):
        hud = (STUDIO / "src" / "styles" / "stage" / "StageHud.tsx").read_text(encoding="utf-8")
        self.assertIn("stroke={dark ? '#05070F' : readable('#FFFFFF', ink)}", hud)
        self.assertNotIn("strokeWidth={dark ? fit.size * 0.18 : 0}", hud)
        text = (STUDIO / "src" / "styles" / "primitives" / "text.tsx").read_text(encoding="utf-8")
        self.assertIn("stroke={swipe > 0 ? undefined : stroke}", text)


class BitrateCapTests(unittest.TestCase):
    def test_detailed_and_long_videos_are_capped(self):
        cap = ["--max-rate=3M", "--buffer-size=6M"]
        for style in ("minecraft", "roblox", "sims", "stylized_3d", "zach_3d_films", "hologram_hud"):
            self.assertEqual(renderer.encoding_args(style), ["--crf=20", *cap], style)
        for style in ("vox", "whiteboard", "stick_figure", ""):
            self.assertEqual(renderer.encoding_args(style, 50.0), ["--crf=17"], style)
            self.assertEqual(renderer.encoding_args(style, 160.0), ["--crf=17", *cap], style)
        self.assertEqual(renderer.encoding_args("ps1", 160.0), ["--crf=23", *cap])
        self.assertEqual(renderer.encoding_args("silent_film", 45.0), ["--crf=23", *cap])
        self.assertEqual(renderer.encoding_args("lidar_survey", 45.0), ["--crf=20", *cap])
        # 3 Mbps de vídeo mais o áudio cabem em 65 MB num vídeo de 150 s.
        self.assertLess((3.0 + 0.32) * 150 / 8, 65)


class SoftwareRenderTests(unittest.TestCase):
    def test_light_effects_only_without_a_gpu(self):
        source = (ROOT / "core" / "video_factory" / "remotion_renderer.py").read_text(encoding="utf-8")
        self.assertEqual(renderer.SOFTWARE_GL, ("swangle", "swiftshader"))
        self.assertIn("if used_renderer in SOFTWARE_GL:", source)
        for name in ("primitives/filters.tsx", "primitives/Background.tsx"):
            self.assertIn("LowFxContext", (STUDIO / "src" / "styles" / name).read_text(encoding="utf-8"), name)

    @unittest.skipUnless((STUDIO / "node_modules").is_dir(), "requer node_modules")
    def test_grain_and_noise_filters_turn_off_in_light_mode(self):
        out = run_ts(
            "import React from 'react'; import {renderToStaticMarkup as r} from 'react-dom/server';"
            "import {EdgeFilter, Grain, LowFxContext} from './src/styles/primitives/filters';"
            "const draw = (low: boolean) => r(<LowFxContext.Provider value={low}><svg><EdgeFilter id='a' edge='torn' W={9} H={9} shadow /><Grain id='b' W={9} H={9} opacity={1} /></svg></LowFxContext.Provider>);"
            "console.log(JSON.stringify([draw(false), draw(true)]));"
        )
        self.assertIn("feTurbulence", out[0])
        self.assertNotIn("feTurbulence", out[1])
        self.assertNotIn("feDropShadow", out[1])


class PlannerGroundingTests(unittest.TestCase):
    def test_props_the_story_never_mentions_are_dropped(self):
        blueprint = {"core_value": "como nasceu o bloco adesivo", "payoff": "A cola fraca virou marcador de hinário.", "key_props": ["payphone", "photo"]}
        self.assertEqual(sp.story_props(blueprint, "A cola que não colava e virou o Post-it"), [])
        self.assertEqual(sp.story_props(blueprint, "O orelhão que tocava toda noite"), ["payphone"])

    def test_lesson_step_is_never_replaced_by_filler(self):
        blueprint = {"secret_reveal": "Silver criou um adesivo fraco reutilizável", "spoiler_terms": ["adesivo fraco"]}
        lesson = "Silver criou um adesivo fraco que descolava sem rasgar o papel."
        for mode, expected in (("educativo", lesson), ("historia", "Mas a resposta ainda não apareceu.")):
            narrations = ["Você usa isto todo dia.", "Ele quase foi esquecido.", lesson]
            sp.seal_narrations(narrations, "retention_8_steps", {**blueprint, "mode": mode})
            self.assertEqual(narrations[2], expected)

    def test_sentence_with_an_unsourced_number_is_not_spoken(self):
        narrations = ["Você sabia que foi por acidente? Sao Paulo, 2023", "Em 1968 nasceu a cola.", "Foi em 2023."]
        sp.drop_invented_numbers(narrations, "retention_8_steps", "o adesivo de 1968")
        self.assertEqual(narrations, ["Você sabia que foi por acidente?", "Em 1968 nasceu a cola.", "Foi em 2023."])

    def test_the_announced_takeaway_of_a_lesson_is_not_a_spoiler(self):
        blueprint = {
            "mode": "educativo", "core_value": "Economizar bateria", "secret_reveal": "o brilho automático ajuda a economizar",
            "payoff": "Ative o brilho automático.", "spoiler_terms": ["economizar", "brilho automático"],
        }
        self.assertNotIn("economizar", sp.spoiler_terms(blueprint, "Três hábitos que gastam o celular"))
        self.assertIn("economizar", sp.spoiler_terms({**blueprint, "mode": "historia"}, "Três hábitos que gastam o celular"))


class CommentCardFramingTests(unittest.TestCase):
    def test_zoomed_camera_keeps_the_comment_card_on_screen(self):
        cams = run_ts("""
            import { keepCard } from './src/styles/stage/camera';
            import { ACTOR_HEIGHT } from './src/styles/stage/contract';
            const card = { spec: { id: 'c', kind: 'comment_card' }, shape: { w: 1 }, x: 900 };
            const plan: any = { geo: { actorH: ACTOR_HEIGHT * 240 }, props: [card] };
            const cam: any = { cx: 500, cy: 0, vx: 540, vy: 0, zoom: 1.75 };
            console.log(JSON.stringify([keepCard(cam, plan, 1080), keepCard(cam, { ...plan, props: [] }, 1080)]));
        """)
        framed, untouched = cams
        right = framed["vx"] + (900 - framed["cx"]) * framed["zoom"] + 120 * framed["zoom"]
        self.assertLessEqual(right, 1080)
        self.assertEqual((untouched["zoom"], untouched["cx"]), (1.75, 500))


class GpuMemoryTests(unittest.TestCase):
    def test_local_models_are_released_before_the_gpu_render(self):
        loaded, asked = ["qwen2.5:14b"], []

        class Ollama(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, payload):
                body = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self.reply({"models": [{"name": n} for n in loaded]} if self.path == "/api/ps" else {"models": []})

            def do_POST(self):
                asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                loaded.clear()
                self.reply({})

        server = ThreadingHTTPServer(("127.0.0.1", 0), Ollama)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with mock.patch.dict(os.environ, {"LLM_BASE_URL": f"http://127.0.0.1:{server.server_port}/v1"}):
            self.assertEqual(llm_resolver.release_local_llm(), ["qwen2.5:14b"])
        self.assertEqual(asked, [{"model": "qwen2.5:14b", "keep_alive": 0}])

    def test_remote_endpoint_is_left_alone(self):
        with mock.patch.dict(os.environ, {"LLM_BASE_URL": "https://api.example.com/v1"}), mock.patch.object(llm_resolver.urllib.request, "urlopen") as urlopen:
            self.assertEqual(llm_resolver.release_local_llm(), [])
        urlopen.assert_not_called()


class GpuRetryTests(unittest.TestCase):
    def attempts(self, renderer_name, log):
        with mock.patch.object(renderer, "_run_remotion_cli", side_effect=[(False, log), (True, "")]) as run:
            ok, _ = renderer.render_with_gpu_retry(gl_renderer=renderer_name)
        return ok, run.call_count

    def test_only_a_cut_local_download_retries_on_the_gpu(self):
        hiccup = "Error: Error while downloading http://127.0.0.1:5/narration_full.wav: Error: aborted"
        self.assertEqual(self.attempts("angle", hiccup), (True, 2))
        self.assertEqual(self.attempts("angle", "Error creating WebGL context."), (False, 1))
        self.assertEqual(self.attempts("swiftshader", hiccup), (False, 1))


class RadiationStageTests(unittest.TestCase):
    def worlds(self, narration, world):
        script = {"scenes": [{"id": "c1", "narration": narration, "visual_elements": {"stage": {"world": world, "actors": [], "fx": []}}}]}
        return style_registry.drop_unspoken_facts(script)["scenes"][0]["visual_elements"]["stage"]["world"]

    def test_radiation_stages_need_a_story_about_radiation(self):
        self.assertEqual(self.worlds("A cola fraca quase virou lixo.", "split_diagram"), "studio_paper")
        self.assertEqual(self.worlds("A cola fraca quase virou lixo.", "xray_dark"), "studio_paper")
        self.assertEqual(self.worlds("A partícula alfa para na pele.", "split_diagram"), "split_diagram")
        self.assertEqual(self.worlds("O osso do braço quebrou.", "xray_dark"), "xray_dark")


class RenderStall(unittest.TestCase):
    """Um render congelado não pode prender o job para sempre."""

    def _run(self, child_code, timeout):
        real_popen = subprocess.Popen

        def fake_popen(cmd, **kwargs):
            if cmd[0] != "npx-falso":
                return real_popen(cmd, **kwargs)
            kwargs.pop("cwd", None)
            return real_popen([sys.executable, "-u", "-c", child_code], **kwargs)

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(renderer, "_resolve_npx_executable", return_value="npx-falso"), \
                mock.patch.object(renderer.subprocess, "Popen", side_effect=fake_popen):
            started = time.monotonic()
            ok, log = renderer._run_remotion_cli(
                "Comp", os.path.join(tmp, "v.mp4"), os.path.join(tmp, "p.json"),
                "angle", timeout=timeout,
            )
        return ok, log, time.monotonic() - started

    def test_silent_render_is_killed_with_its_children(self):
        child = (
            "import subprocess, sys, time; print('Rendered 10/20');"
            "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']);"
            "time.sleep(60)"
        )
        ok, log, elapsed = self._run(child, timeout=2)
        self.assertFalse(ok)
        self.assertIn("travada", log)
        # O neto herda o pipe: só termina cedo se a árvore inteira morrer.
        self.assertLess(elapsed, 30)

    def test_slow_render_that_keeps_printing_is_not_cut(self):
        child = "import time\nfor i in range(8):\n    print('Rendered', i); time.sleep(0.5)"
        ok, log, _ = self._run(child, timeout=2)
        self.assertNotIn("travada", log)
        self.assertIn("Rendered 7", log)


if __name__ == "__main__":
    unittest.main()
