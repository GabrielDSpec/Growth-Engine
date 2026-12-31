"""Regressões achadas na varredura visual de todas as famílias de estilo."""

import json
import subprocess
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
