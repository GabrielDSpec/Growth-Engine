"""Regressões achadas na varredura visual de todas as famílias de estilo."""

import json
import subprocess
import unittest
from pathlib import Path

from core.video_factory import remotion_renderer as renderer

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


if __name__ == "__main__":
    unittest.main()
