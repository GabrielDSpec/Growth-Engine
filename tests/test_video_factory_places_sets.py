"""Sprint 5: lugares por dados (casca, paleta, âncoras), C1/C2 de cenário e os consertos de quadrúpede e prop no 2D."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.video_factory import asset_resolver as ar
from core.video_factory import logic_gate, places, species as sp
from core.video_factory.grounding import prepare_sets_3d
from core.video_factory.stage_contract import normalize_stage

ROOT = Path(__file__).resolve().parents[1]
STUDIO = ROOT / "remotion_studio"
STYLES = STUDIO / "src" / "styles"
MODEL = {"glb": "assets/props_cache/research-microscope-77ce04.glb", "size": [0.3, 0.4, 0.3]}
LAB = "O macaco cego segura o tubo de ensaio no laboratório."
SUB = "O macaco espera dentro do submarino."


def script(narration, manifest_place=None, **stage):
    base = {"world": "room", "actors": [{"id": "macaco", "start_at": "center"}], "actions": [{"actor": "macaco", "do": "explain"}], "camera": [], "fx": []}
    done = normalize_stage({**base, **stage}, narration)
    out = {"title": "t", "scenes": [{"id": "c1", "narration": narration, "visual_elements": {"stage": done}}]}
    if manifest_place:
        out["semantic_manifest"] = [{"scene": "c1", "place": manifest_place}]
    return out


def built(narration, **stage):
    done, report = logic_gate.run_gate(script(narration, **stage))
    return done["scenes"][0]["visual_elements"]["stage"], report


def codes(findings):
    return [f["code"] for f in findings]


class TableTests(unittest.TestCase):
    def test_every_place_is_complete_data(self):
        for name, row in places.table().items():
            self.assertIn(row["shell"], places.SHELLS, name)
            self.assertIn(row["lighting"], places.LIGHTING, name)
            self.assertEqual(tuple(row["palette"]), places.PALETTE_KEYS, name)
            self.assertTrue(3 <= len(row["anchors"]) <= 6, name)
            for kind, slot in row["anchors"]:
                self.assertIn(kind, places.ANCHOR_KINDS, name)
                self.assertIn(slot, places.SLOTS, name)

    def test_the_studio_draws_every_anchor(self):
        source = (STYLES / "stage" / "places.ts").read_text(encoding="utf-8")
        drawn = re.findall(r"^  (\w+): shape\(", source, re.M)
        self.assertEqual(sorted(drawn), sorted(places.ANCHOR_KINDS))

    def test_llm_cannot_send_coordinates_or_colors(self):
        raw = {"place": "laboratory", "shell": "outdoor_terrain", "palette": {"wall": "#000000"}, "anchors": [{"id": "lab_bench_1", "x": 99}]}
        stage, _ = built("O macaco observa.", set_3d=raw)
        self.assertEqual(stage["set_3d"], places.set_for("laboratory"))


class ResolutionTests(unittest.TestCase):
    def test_lab_is_clinical_with_anchors_and_no_sofa(self):
        stage, report = built(LAB)
        scenery = stage["set_3d"]
        self.assertEqual((scenery["place"], scenery["shell"], scenery["lighting"]), ("laboratory", "room", "bright_clinical"))
        kinds = [a["kind"] for a in scenery["anchors"]]
        self.assertTrue({"lab_bench", "microscope", "test_tube_rack"} <= set(kinds))
        self.assertNotIn("sofa", json.dumps(scenery))
        self.assertGreaterEqual(len(places.resolved_anchors(scenery)), places.MIN_ANCHORS)
        self.assertEqual(report["status"], "ok")

    def test_submarine_is_a_hull_with_portholes_pipes_and_panel(self):
        stage, _ = built(SUB)
        self.assertEqual(stage["set_3d"]["shell"], "hull_tunnel")
        self.assertTrue({"porthole", "pipe", "control_panel"} <= {a["kind"] for a in stage["set_3d"]["anchors"]})
        # O cenário montado não é trocado pelo bioma do mar no render 3D.
        scenes = {"title": "t", "blueprint": {"mode": "historia"}, "scenes": [{"id": "c1", "narration": "O submarino desce no mar.", "visual_elements": {"stage": stage}}]}
        self.assertEqual(prepare_sets_3d(scenes), [{"scene": "c1", "biome": "submarine"}])
        self.assertEqual(stage["set_3d"]["place"], "submarine")

    def test_the_place_carries_over_and_domestic_words_end_it(self):
        scenes = [script(text)["scenes"][0] for text in (LAB, "O macaco anota no caderno.", "Depois ele voltou para casa.")]
        done = logic_gate.run_gate({"title": "t", "scenes": scenes})[0]["scenes"]
        found = [(s["visual_elements"]["stage"].get("set_3d") or {}).get("place") for s in done]
        self.assertEqual(found, ["laboratory", "laboratory", None])

    def test_living_room_and_lesson_board_stay_as_they_were(self):
        self.assertNotIn("set_3d", built("O macaco senta na sala.")[0])
        self.assertNotIn("set_3d", built(LAB, world="studio_paper")[0])

    def test_style_priority_and_credits(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"VF_ASSET_REGISTRY": str(Path(folder) / "r.json")}):
            sources = {}
            for style in ("ps2", "minecraft", "stick_figure"):
                stage, _ = built(LAB)
                scenes = [{"visual_elements": {"stage": stage}}]
                with mock.patch.object(ar, "fetch_prop", return_value=MODEL):
                    self.assertEqual(ar.prepare_places(scenes, style), ["laboratory"])
                sources[style] = {a["kind"]: a["source"] for a in stage["set_3d"]["anchors"]}
                text = ar.write_credits(folder, scenes)
                if style == "ps2":
                    self.assertIn("CC BY 4.0", text)
                    self.assertTrue((Path(folder) / "credits.txt").exists())
                else:
                    self.assertEqual(text, "", style)
        self.assertEqual(sources["ps2"]["lab_bench"], "polyfork")
        self.assertEqual(set(sources["minecraft"].values()), {"native"})
        self.assertEqual(set(sources["stick_figure"].values()), {"native"})


class GateTests(unittest.TestCase):
    def test_silent_living_room_is_blocked(self):
        found = logic_gate.place_findings(script(LAB))
        self.assertEqual(codes(found), ["C1"])
        self.assertIn("sala doméstica", found[0]["reason"])

    def test_unknown_place_from_the_manifest_is_blocked(self):
        _, report = logic_gate.run_gate(script("O macaco entra na padaria.", {"name": "padaria", "shell": "interior", "evidence": "padaria"}))
        self.assertEqual(report["status"], "blocked")
        self.assertIn("C1", codes(report["blocks"]))
        for name in ("sala de estar", "casa", "floresta"):
            _, fine = logic_gate.run_gate(script("O macaco espera.", {"name": name, "shell": "interior", "evidence": "x"}))
            self.assertEqual(fine["status"], "ok", name)

    def test_fewer_than_two_anchors_is_blocked(self):
        poor = script(LAB)
        scenery = places.set_for("laboratory")
        scenery["anchors"] = scenery["anchors"][:1]
        poor["scenes"][0]["visual_elements"]["stage"]["set_3d"] = scenery
        _, report = logic_gate.run_gate(poor)
        self.assertIn("C2", codes(report["blocks"]))
        self.assertIn("laboratório", logic_gate.describe(report["blocks"]))


NODE = shutil.which("node") and (STUDIO / "node_modules" / "esbuild").exists()
HARNESS = """
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { Quadruped2D } from './src/styles/stage2d/Creature2D';
import { PropGlyph } from './src/styles/stage2d/Puppet2D';
import { creatureOf } from './src/styles/stage/creature';
import { quadShape } from './src/styles/stage/quadruped';
import { placeAnchors } from './src/styles/stage/places';
const specs = SPECS;
const pose = { paws: [[0, 0], [0, 0], [0, 0], [0, 0]], bob: 0, lift: 0, head: 0, tilt: 0, sit: 0, lie: 0, paw: 0, tail: 0, walking: false };
const wear = { face: {} };
const out = {};
for (const [name, spec] of Object.entries(specs)) {
  out[name] = renderToStaticMarkup(<svg><Quadruped2D quad={quadShape(spec)} pose={pose} creature={creatureOf(spec)} wear={wear} line="#111111" sign={1} shut={false} blink={false} mouthOpen={0}
    collar={true} snout={spec.parts.snout} robust={false} held={<g data-held="1" />} heldKind={name === 'dog' ? 'book' : 'key'} /></svg>);
}
out.glyph = renderToStaticMarkup(<svg><PropGlyph id="key" color="#333333" line="#111111" paper="#FFFFFF" /></svg>);
const anchors = LAB_ANCHORS;
out.open = placeAnchors(anchors, 1.5, [], 'room').map((p) => [p.anchor.kind, p.fx]);
const door = { fx: 0, half: 0.25 };
out.door = placeAnchors(anchors, 1.5, [door], 'room').map((p) => [p.anchor.kind, p.fx, p.anchor.slot]);
process.stdout.write(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "sem Node/esbuild")
class DrawingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        specs = {name: {"id": name, "body_plan": "quadruped", **{k: v for k, v in sp.normalize_character({"species": name}).items() if k in ("parts", "size_class")}}
                 for name in ("dog", "cow", "horse")}
        source = HARNESS.replace("SPECS", json.dumps(specs)).replace("LAB_ANCHORS", json.dumps(places.set_for("laboratory")["anchors"]))
        runner = (
            "const b = require('esbuild').buildSync({ stdin: { contents: require('fs').readFileSync(0, 'utf8'), resolveDir: process.cwd(), loader: 'tsx' },"
            " bundle: true, write: false, platform: 'node', format: 'cjs', jsx: 'automatic', logLevel: 'silent' }); new Function('require', b.outputFiles[0].text)(require);"
        )
        done = subprocess.run([shutil.which("node"), "-e", runner], input=source, cwd=STUDIO, capture_output=True, text=True, encoding="utf-8", timeout=120)
        assert done.returncode == 0, done.stderr[-2000:]
        cls.out = json.loads(done.stdout)

    def test_collar_is_drawn_under_the_head_and_legs_are_layered(self):
        dog = self.out["dog"]
        order = [dog.index(f'data-layer="{name}"') for name in ("patas_fundo", "tronco", "patas_frente", "coleira")]
        self.assertEqual(order, sorted(order))
        # A cabeça (círculo de raio 13) vem depois da coleira.
        self.assertGreater(dog.index('r="13"'), order[-1])
        far = dog[order[0]:order[1]]
        near = dog[order[2]:order[3]]
        self.assertNotEqual(re.findall(r'stroke="(#\w{6})"', far)[1], re.findall(r'stroke="(#\w{6})"', near)[1])

    def test_book_is_a_real_object_in_the_mouth_and_glyphs_have_no_badge(self):
        self.assertIn('data-prop="book"', self.out["dog"])
        self.assertNotIn('data-held="1"', self.out["dog"])
        self.assertNotIn('r="62"', self.out["glyph"])
        self.assertNotIn("<circle", self.out["glyph"])

    def test_cow_is_spotted_and_hoofed(self):
        self.assertIn('data-pattern="spot"', self.out["cow"])
        self.assertNotIn('data-pattern="spot"', self.out["dog"])
        for name in ("cow", "horse"):
            self.assertIn('data-foot="hoof"', self.out[name])
        self.assertNotIn('data-foot="hoof"', self.out["dog"])

    def test_anchors_leave_the_door_zone(self):
        self.assertIn(["lab_bench", 0], self.out["open"])
        self.assertTrue(self.out["door"])
        for kind, fx, slot in self.out["door"]:
            if slot != "ceiling":
                self.assertGreater(abs(fx), 0.25, kind)


class SpeciesDataTests(unittest.TestCase):
    def test_pattern_and_proportions_are_data(self):
        cow = sp.normalize_character({"species": "cow"})["parts"]
        self.assertEqual((cow["pattern"], cow["feet"]), ("spotted", "hoof"))
        self.assertTrue(cow["pattern_color"].startswith("#"))
        self.assertEqual(sp.normalize_character({"species": "fox"})["parts"]["leg_length"], "medium")

    def test_2d_closeups_have_no_caption_band(self):
        engine = (STYLES / "stage2d" / "Stage2DEngine.tsx").read_text(encoding="utf-8")
        self.assertIn("const band = Boolean(backdrop) || split || (!set && cam.zoom <= 1.06);", engine)
        self.assertIn("{band ? <rect x={0} y={strip}", engine)


if __name__ == "__main__":
    unittest.main()
