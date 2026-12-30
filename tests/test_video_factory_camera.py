"""Gramática de câmera do palco: contrato em Python e geometria do estúdio, executada de verdade em Node."""

import json
import math
import os
import shutil
import subprocess
import unittest

from core.video_factory import stage_contract as sc

STUDIO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "remotion_studio")
READY = shutil.which("node") and os.path.isdir(os.path.join(STUDIO, "node_modules", "esbuild"))
PAIR = [{"id": "a", "start_at": "center_left"}, {"id": "b", "start_at": "center_right"}]
SPEECH = "um dois três quatro. cinco seis sete, oito nove dez onze doze treze quatorze"


def _camera(cues, actors=PAIR):
    return sc.normalize_stage({"world": "street", "actors": actors, "camera": cues}, SPEECH)["camera"]


class CameraContractTests(unittest.TestCase):
    def test_old_shots_are_unchanged(self):
        cues = [{"shot": s, "target": "a", "at": i} for i, s in enumerate(("wide", "follow", "zoom_punch", "closeup", "pan", "split"))]
        self.assertEqual(_camera(cues), cues)

    def test_dialogue_shots_keep_who_is_seen_and_whose_shoulder(self):
        cue = _camera([{"shot": "over_the_shoulder", "actor": "A", "target_actor": "b", "cut": True, "handheld": "true"}])[0]
        self.assertEqual(cue, {"shot": "over_the_shoulder", "target": "b", "actor": "a", "cut": True, "handheld": True})
        same = _camera([{"shot": "shot_reverse_shot", "actor": "a", "target": "a", "cut": "não"}])[0]
        self.assertEqual(same, {"shot": "shot_reverse_shot", "target": "a"})

    def test_dialogue_with_a_single_actor_becomes_a_closeup(self):
        self.assertEqual(_camera([{"shot": "shot_reverse_shot", "target": "a"}], PAIR[:1])[0]["shot"], "closeup")

    def test_actor_is_accepted_as_the_target_of_the_other_shots(self):
        self.assertEqual(_camera([{"shot": "fixed_cam", "actor": "b"}])[0], {"shot": "fixed_cam", "target": "b"})


SCRIPT = """
import { resolveStage } from './src/styles/stage/timeline';
import { cameraAt, cameraTransform, handheldAt, type CameraRig } from './src/styles/stage/camera';
import { blockingOf, lensOf, spaceOf } from './src/styles/stage3d/camera3d';
import { wobblePath } from './src/styles/stage2d/wobble';
const { cases, speech } = JSON.parse(process.argv[2]);
const words = speech.split(' ').map((word: string, i: number) => ({ word, start: i * 12, end: i * 12 + 11 }));
const geo = { x: 100, w: 880, ground: 1224, actorH: 640, screen: 1080 };
const run = ({ actors, actions = [], camera, times }: any) => {
  const plan = resolveStage({ world: 'street', actors, actions, camera, fx: [] } as any, geo, words, 8, 30, 0);
  const rig: CameraRig = { middle: 540, zone: { top: 400, bottom: 1268 }, maxZoom: 1.2, focus: (id, at) => {
    const a = plan.actors.find((x) => x.spec.id === id) || plan.actors[0];
    const seg = [...a.segs].reverse().find((s) => s.start <= at)!;
    const k = seg.travel ? Math.min(1, Math.max(0, (at - seg.start) / seg.travel)) : 1;
    return { x: seg.x0 + (seg.x1 - seg.x0) * k, y: 1224 - 76 * a.u };
  } };
  return { shots: plan.shots, frames: times.map((sec: number) => {
    const cam = cameraAt(plan, rig, sec);
    const view: any = { cam, sec, plan, split: false, free: 400, half: 400 };
    const space = spaceOf(view, 1080);
    const lens = lensOf(view, space, 1080, 1920);
    return { cam, lens, place: blockingOf(view, space, lens, 1080), svg: cameraTransform(cam, sec) };
  }) };
};
console.log(JSON.stringify({ cases: cases.map(run), hand: Array.from({ length: 300 }, (_, i) => handheldAt(i / 30, 1)), still: handheldAt(3, 0),
  ink: [0, 1, 0].map((take) => wobblePath('M0,0 L300,0 q10,5 20,0 h40 v-30 a5,5 0 0 1 9,9 Z', 2.5, take)), odd: wobblePath('M0,0 S1,2 3,4', 2, 1) }));
"""


@unittest.skipUnless(READY, "requer node e remotion_studio/node_modules")
class CameraGeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def case(*camera, times=(1.0, 3.0), actors=PAIR, actions=()):
            return {"camera": list(camera), "times": list(times), "actors": actors, "actions": list(actions)}

        walk = [{"actor": "a", "do": "walk_to", "to": "right", "at": 0.1, "duration_sec": 3}]
        cls.names = {
            "wide": case({"shot": "wide", "at": 0}),
            "low": case({"shot": "low_angle", "target": "a", "at": 0}),
            "low_short": case({"shot": "low_angle", "target": "a", "at": 0}, actors=[{"id": "a", "scale": 0.55}]),
            "high": case({"shot": "high_angle", "target": "a", "at": 0}),
            "dutch": case({"shot": "dutch_angle", "target": "a", "at": 0}, times=(0, 2, 4, 7)),
            "fixed": case({"shot": "fixed_cam", "target": "a", "at": 0}, times=(0.2, 1.5, 3), actions=walk, actors=PAIR[:1]),
            "over": case({"shot": "over_the_shoulder", "actor": "a", "target": "b", "at": 0}),
            "hug": case({"shot": "over_the_shoulder", "actor": "a", "target": "b", "at": 0}, actions=[{"actor": "a", "do": "hug_cling", "target": "b", "at": 0.1}]),
            "talk": case({"shot": "shot_reverse_shot", "target": "a", "at": 0}),
            "glide": case({"shot": "wide", "at": 0}, {"shot": "high_angle", "target": "a", "at": 2}, times=(1.99, 2.05, 3)),
            "cut": case({"shot": "wide", "at": 0}, {"shot": "high_angle", "target": "a", "at": 2, "cut": True}, times=(1.99, 2.0, 2.05)),
        }
        bundle = (
            "const { buildSync } = require('esbuild');"
            "const out = buildSync({ stdin: { contents: require('fs').readFileSync(0, 'utf8'), resolveDir: process.cwd(), loader: 'ts', sourcefile: '_camera_test.ts' },"
            " bundle: true, write: false, platform: 'node', format: 'cjs', jsx: 'automatic', logLevel: 'error' }).outputFiles[0].text;"
            "process.argv = [process.argv[0], 'x', process.argv[1]]; new Function('require', 'module', 'exports', 'process', out)(require, { exports: {} }, {}, process);"
        )
        payload = json.dumps({"cases": list(cls.names.values()), "speech": SPEECH})
        done = subprocess.run(["node", "-e", bundle, payload], cwd=STUDIO, input=SCRIPT, capture_output=True, text=True, encoding="utf-8", timeout=90)
        assert done.returncode == 0, done.stderr[-2000:]
        cls.data = json.loads(done.stdout)
        cls.result = dict(zip(cls.names, cls.data["cases"]))

    def frames(self, name):
        return self.result[name]["frames"]

    def test_low_and_high_angles_look_up_and_down(self):
        for name in ("low", "low_short"):
            lens = self.frames(name)[0]["lens"]
            self.assertLess(lens["position"][1], lens["target"][1], name)
            self.assertGreater(lens["position"][1], 0.1, "a lente não pode entrar no chão")
        lens = self.frames("high")[0]["lens"]
        self.assertGreater(lens["position"][1] - lens["target"][1], 3)

    def test_dutch_angle_rolls_between_8_and_14_degrees(self):
        for frame in self.frames("dutch"):
            self.assertTrue(8 <= abs(math.degrees(frame["lens"]["roll"])) <= 14)
            self.assertIn("rotate(", frame["svg"])
        self.assertEqual(self.frames("wide")[0]["lens"]["roll"], 0)
        self.assertNotIn("rotate(", self.frames("wide")[0]["svg"])

    def test_fixed_camera_turns_without_leaving_its_corner(self):
        frames = self.frames("fixed")
        for frame in frames[1:]:
            for a, b in zip(frame["lens"]["position"], frames[0]["lens"]["position"]):
                self.assertAlmostEqual(a, b, places=4)
        self.assertGreater(frames[-1]["lens"]["target"][0] - frames[0]["lens"]["target"][0], 0.5)

    def test_shoulder_is_near_the_lens_with_its_back_turned(self):
        frame = self.frames("over")[0]
        z = frame["lens"]["position"][2]
        back, seen = frame["place"]["a"], frame["place"]["b"]
        self.assertTrue(0 < z - back["z"] < z - seen["z"])
        self.assertGreater(abs(back["yaw"]), math.pi / 2)
        self.assertLess(abs(seen["yaw"]), math.pi / 2)
        self.assertLess(back["x"], seen["x"])

    def test_hugging_actors_are_never_pulled_apart(self):
        self.assertEqual(self.frames("hug")[1]["place"], {})

    def test_shot_reverse_shot_cuts_on_the_words(self):
        shots = self.result["talk"]["shots"]
        self.assertGreaterEqual(len(shots), 2)
        starts = {round(i * 0.4, 3) for i in range(len(SPEECH.split()))}
        for i, shot in enumerate(shots):
            self.assertEqual((shot["shot"], shot["target"], shot["actor"]), ("over_the_shoulder", *("ab" if i % 2 == 0 else "ba")))
            self.assertIn(round(shot["start"], 3), starts)
            self.assertTrue(i == 0 or shot["cut"] and shot["start"] - shots[i - 1]["start"] >= 1.3)
        # O primeiro corte espera a frase terminar.
        self.assertEqual(SPEECH.split()[round(shots[1]["start"] / 0.4) - 1][-1], ".")

    def test_cut_is_instant_and_the_default_still_glides(self):
        heights = [f["lens"]["position"][1] for f in self.frames("cut")]
        self.assertGreater(heights[1] - heights[0], 2)
        glide = [f["lens"]["position"][1] for f in self.frames("glide")]
        self.assertTrue(glide[0] < glide[1] < glide[2])
        self.assertLess(glide[1] - glide[0], 0.5)

    def test_handheld_breathes_without_dizziness(self):
        hand = self.data["hand"]
        self.assertLess(max(abs(h["x"]) for h in hand), 0.05)
        self.assertLess(max(math.degrees(abs(h["roll"])) for h in hand), 0.7)
        self.assertGreater(max(h["x"] for h in hand) - min(h["x"] for h in hand), 0.03)
        steps = [abs(a["x"] - b["x"]) for a, b in zip(hand, hand[1:])]
        self.assertLess(max(steps), 0.006)
        self.assertEqual(self.data["still"], {"x": 0, "y": 0, "roll": 0})

    def test_hand_drawn_line_shakes_without_an_image_filter(self):
        first, second, again = self.data["ink"]
        self.assertEqual(first, again)
        self.assertNotEqual(first, second)
        self.assertNotIn("NaN", first)
        self.assertEqual(self.data["odd"], "M0,0 S1,2 3,4", "comando desconhecido passa intacto")
        for name in ("Stage2DEngine.tsx", "skins.ts", "Ink.tsx", "Puppet2D.tsx"):
            with open(os.path.join(STUDIO, "src", "styles", "stage2d", name), encoding="utf-8") as handle:
                self.assertNotIn("<feTurbulence", handle.read(), name)


if __name__ == "__main__":
    unittest.main()
