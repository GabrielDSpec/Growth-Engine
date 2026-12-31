"""Continuidade entre cenas, limites do palco, clima, rosto de todo o elenco e taxa dos estilos de console."""

import json
import os
import shutil
import subprocess
import unittest

from core.video_factory import remotion_renderer as renderer
from core.video_factory import script_generator as sg
from core.video_factory import stage_contract as sc
from core.video_factory import stage_director as sd
from core.video_factory import stage_layout_qa as qa
from core.video_factory import story_bible as bible

STUDIO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "remotion_studio")
READY = shutil.which("node") and os.path.isdir(os.path.join(STUDIO, "node_modules", "esbuild"))

STORY = ["O orelhão do beco toca às três da manhã.", "O vigia atende e escuta uma voz no escuro.", "Ele recua com medo da porta."]
BIBLE = bible.normalize_cast_bible([{"actor_id": "vigia", "name": "Vigia noturno", "role": "hero", "appearance": {"top": "jacket", "top_color": "#26355E"}}, {"actor_id": "voz", "name": "Voz"}], " ".join(STORY))


def _answer(actor, **extra):
    return json.dumps({"headline": "Telefone no beco", "stage": {
        "world": "nocturnal_alley", "actors": [{"id": actor, "start_at": "left", **extra}, {"id": "voz", "start_at": "right", "role": "short"}],
        "actions": [{"actor": actor, "do": "wave"}, {"actor": actor, "do": "idle"}], "camera": [{"shot": "wide"}, {"shot": "closeup", "target": actor}],
    }})


class BibleTests(unittest.TestCase):
    def test_voices_get_no_body_and_adults_never_turn_into_children(self):
        self.assertEqual([c["actor_id"] for c in BIBLE], ["vigia"])
        self.assertEqual(bible.normalize_cast_bible([{"actor_id": "vigia", "role": "short"}], "O vigia espera.")[0]["role"], "hero")
        self.assertEqual(bible.normalize_cast_bible([{"actor_id": "bia", "role": "short"}], "A menina espera.")[0]["role"], "short")

    def test_channel_profile_wins(self):
        saved = [{"actor_id": "vigia", "name": "Seu Jorge", "appearance": {"top_color": "#FF0000"}}]
        entry = bible.normalize_cast_bible([{"actor_id": "guarda", "name": "Guarda"}], "O guarda.", saved)[0]
        self.assertEqual((entry["actor_id"], entry["cast_profile"], entry["appearance"]["top_color"]), ("vigia", "vigia", "#FF0000"))

    def test_same_cast_props_and_tone_in_every_scene(self):
        script = {"cast_bible": BIBLE, "key_props": bible.normalize_key_props([], " ".join(STORY)),
                  "scenes": [{"id": f"cena_{i + 1}", "narration": n} for i, n in enumerate(STORY)]}
        self.assertEqual(script["key_props"], ["payphone", "door"])
        answers = [_answer("guarda", shirt_color="red"), _answer("vigia", role="short", scale=0.5), _answer("homem", expression="happy")]
        prompts = []

        def caller(messages):
            prompts.append(messages[-1]["content"])
            return answers[len(prompts) - 1]

        directed = sd.direct_scenes(script, caller)
        self.assertTrue(all("ELENCO FIXO" in p and "`payphone`" in p for p in prompts))
        stages = [sc.normalize_stage(s["visual_elements"]["stage"], s["narration"]) for s in directed["scenes"]]
        casts = [[(a["id"], a["role"], a["scale"], json.dumps(a["appearance"], sort_keys=True)) for a in s["actors"]] for s in stages]
        self.assertEqual(casts[0], casts[1])
        self.assertEqual(casts[1], casts[2])
        self.assertEqual([c[0] for c in casts[0]], ["vigia"])
        for stage in stages:
            self.assertIn("payphone", [p["kind"] for p in stage["props"]])
            self.assertNotIn("wave", [a["do"] for a in stage["actions"]])
        did = {a["do"]: a.get("target_prop") for a in stages[1]["actions"]}
        self.assertEqual((did["answer_phone"], did["listen_closely"]), ("payphone", "payphone"))
        self.assertEqual(stages[0]["actions"][0]["target_prop"] if stages[0]["actions"][0]["do"] == "inspect_prop" else "", "payphone")
        self.assertIn("door", [p["kind"] for p in stages[2]["props"]])
        self.assertTrue(any("fora do elenco" in n for n in directed["direction_issues"]["cena_1"]))

    def test_a_call_stays_at_the_phone_and_happens_once(self):
        raw = {"world": "dim_corridor", "actors": [{"id": "vigia", "start_at": "left"}],
               "actions": [{"actor": "vigia", "do": "walk_to", "to": "center"}, {"actor": "vigia", "do": "listen_closely"}, {"actor": "vigia", "do": "answer_phone"}]}
        stage = bible.enforce_continuity(raw, "Ele pergunta quem fala.", BIBLE, ["payphone"], on_call=True)[0]
        self.assertEqual((stage["world"], stage["actors"][0]["start_at"]), ("nocturnal_alley", "center_right"))
        self.assertEqual([a["do"] for a in stage["actions"]], ["answer_phone"])
        walk = {"world": "nocturnal_alley", "actors": [{"id": "vigia"}], "actions": [{"actor": "vigia", "do": "walk_to", "to": "right"}]}
        action = bible.enforce_continuity(walk, "O vigia se aproxima.", BIBLE, ["payphone"])[0]["actions"][0]
        self.assertEqual((action["target_prop"], "to" in action), ("payphone", False))

    def test_the_payphone_does_not_change_address(self):
        raw = {"world": "street", "actors": [{"id": "vigia"}], "actions": [{"actor": "vigia", "do": "panic"}]}
        stage = bible.enforce_continuity(raw, "Sons de luta na rua.", BIBLE, ["payphone"], home="nocturnal_alley")[0]
        self.assertEqual(stage["world"], "nocturnal_alley")

    def test_scene_without_direction_keeps_the_cast(self):
        script = {"cast_bible": BIBLE, "key_props": ["payphone"], "scenes": [{"id": "c1", "narration": STORY[0]}]}
        stage = sd.direct_scenes(script, lambda _m: "sem json")["scenes"][0]["visual_elements"]["stage"]
        self.assertEqual(stage["actors"][0]["id"], "vigia")

    def test_bible_comes_from_the_story_step_or_from_a_second_call(self):
        script = {"scenes": [{"narration": STORY[0]}]}
        draft = {"cast_bible": [{"actor_id": "vigia"}], "key_props": ["orelhão"]}
        out = bible.attach_bible(script, draft, lambda _m: self.fail("não precisava chamar"))
        self.assertEqual((out["cast_bible"][0]["actor_id"], out["key_props"]), ("vigia", ["payphone"]))
        out = bible.attach_bible(script, {}, lambda _m: json.dumps(draft))
        self.assertEqual(out["cast_bible"][0]["actor_id"], "vigia")
        kept = sg.normalize_script({"scenes": [{"narration": "Oi."}], "cast_bible": out["cast_bible"], "key_props": ["payphone"]})
        self.assertEqual(kept["key_props"], ["payphone"])


class ToneTests(unittest.TestCase):
    def stage(self, narration, expression="neutral", do="wave"):
        losses = []
        out = sc.normalize_stage({"actors": [{"id": "a", "expression": expression}], "actions": [{"actor": "a", "do": do, "to": "right"}]}, narration, losses)
        return out, losses

    def test_tense_lines_and_grim_faces_forbid_waving(self):
        for narration, expression, do, wanted in (
            ("Ele sentiu medo.", "neutral", "wave", "step_back"),
            ("O homem caiu ferido.", "neutral", "wave", "injured_crouch"),
            ("Ele espera.", "sad", "celebrate", "shock"),
        ):
            stage, losses = self.stage(narration, expression, do)
            self.assertEqual(stage["actions"][0]["do"], wanted)
            self.assertTrue(any("ajuste de tom" in x for x in losses))
        stage, _ = self.stage("Um susto na escuridão.", "happy")
        self.assertEqual(stage["actors"][0]["expression"], "scared")

    def test_calm_lines_are_left_alone(self):
        self.assertEqual(self.stage("Ela chegou sorrindo.", "happy")[0]["actions"][0]["do"], "wave")


class BitrateTests(unittest.TestCase):
    def test_only_console_styles_are_rate_limited(self):
        for style in ("ps1", "ps2"):
            self.assertEqual(renderer.encoding_args(style), ["--crf=23", "--max-rate=4M", "--buffer-size=8M"])
        self.assertEqual(renderer.encoding_args("vox"), ["--crf=17"])


def _scene(actors, camera, headline="O telefone que não deveria tocar"):
    return {"id": "c1", "headline": headline, "visual_elements": {"stage": {"world": "nocturnal_alley", "actors": actors, "actions": [], "camera": camera, "fx": []}}}


PAIR = [{"id": "baixo", "scale": 0.55, "start_at": "center_left"}, {"id": "alto", "scale": 1.2, "start_at": "center_right"}]


class HeadQaTests(unittest.TestCase):
    def test_bystander_pushed_under_the_headline_is_seen_and_fixed(self):
        # O vizinho inteiro no quadro: um cortado na borda o close agora tira de vez.
        scene = _scene([PAIR[0], {**PAIR[1], "start_at": "center"}], [{"shot": "closeup", "target": "baixo"}])
        report = qa.face_framing(scene, True)
        tall = [f for f in report if f["actor"] == "alto"]
        self.assertTrue(tall and tall[0]["before_px"] > qa.FACE_SLACK_PX)
        self.assertTrue(all(f["after_px"] <= qa.FACE_SLACK_PX for f in report))
        self.assertIn("c1", qa.framing_adjustments([scene], True))
        self.assertNotIn("face_under_headline", {i["code"] for i in qa.audit_scene_layout(scene, True)})

    def test_open_shot_needs_no_adjustment(self):
        self.assertEqual(qa.framing_adjustments([_scene(PAIR, [{"shot": "wide"}])], True), {})


SCRIPT = """
import { actorAt, laneAt, resolveStage, BODY_MARGIN, MIN_CLEARANCE } from './src/styles/stage/timeline';
import { cameraAt, type CameraRig } from './src/styles/stage/camera';
const geo = { x: 100, w: 880, ground: 1224, actorH: 640, screen: 1080 };
const ppu = geo.actorH / 1.8;
const run = ({ actors, actions = [], props = [], camera = [] }: any) => {
  const plan = resolveStage({ world: 'nocturnal_alley', actors, actions, props, camera, fx: [] } as any, geo, [], 8, 30, 0);
  const frames = Array.from({ length: 240 }, (_, i) => plan.actors.map((a) => ({ x: actorAt(plan.actors, a, i / 30).x, z: laneAt(plan, a, i / 30), u: a.u })));
  const rig: CameraRig = { middle: 540, screen: 1080, zone: { top: 400, bottom: 1268 }, maxZoom: 1.2,
    focus: (id, at) => { const a = plan.actors.find((x) => x.spec.id === id) || plan.actors[0]; return { x: actorAt(plan.actors, a, at).x, y: geo.ground - 76 * a.u }; },
    faces: (at) => plan.actors.map((a) => ({ id: a.spec.id, x: actorAt(plan.actors, a, at).x, top: geo.ground - 100 * a.u, half: 13 * a.u })) };
  const cam = cameraAt(plan, rig, 3);
  const tops = rig.faces!(3).map((f) => ({ x: cam.vx + (f.x - cam.cx) * cam.zoom, y: cam.vy + (f.top - cam.cy) * cam.zoom }));
  return { frames, tops };
};
console.log(JSON.stringify({ cases: JSON.parse(process.argv[2]).map(run), ppu, margin: BODY_MARGIN, clearance: MIN_CLEARANCE }));
"""


@unittest.skipUnless(READY, "requer node e remotion_studio/node_modules")
class StagePhysicsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        duo = [{"id": "a", "start_at": "left"}, {"id": "b", "start_at": "right"}]
        cases = {
            "back": {"actors": [{"id": "a", "start_at": "right"}, {"id": "b", "start_at": "center"}],
                     "actions": [{"actor": "a", "do": "step_back", "at": 0.5}, {"actor": "a", "do": "step_back", "at": 2}]},
            "cross": {"actors": duo, "actions": [{"actor": "a", "do": "walk_to", "to": "right", "at": 0.5}, {"actor": "b", "do": "walk_to", "to": "left", "at": 0.5}]},
            "exit": {"actors": duo, "actions": [{"actor": "a", "do": "run_to", "to": "off_left", "at": 0.5}]},
            "close": {"actors": PAIR, "camera": [{"shot": "closeup", "target": "baixo", "at": 0}]},
        }
        bundle = (
            "const { buildSync } = require('esbuild');"
            "const out = buildSync({ stdin: { contents: require('fs').readFileSync(0, 'utf8'), resolveDir: process.cwd(), loader: 'ts', sourcefile: '_stage_test.ts' },"
            " bundle: true, write: false, platform: 'node', format: 'cjs', jsx: 'automatic', logLevel: 'error' }).outputFiles[0].text;"
            "process.argv = [process.argv[0], 'x', process.argv[1]]; new Function('require', 'module', 'exports', 'process', out)(require, { exports: {} }, {}, process);"
        )
        done = subprocess.run(["node", "-e", bundle, json.dumps(list(cases.values()))], cwd=STUDIO, input=SCRIPT, capture_output=True, text=True, encoding="utf-8", timeout=90)
        assert done.returncode == 0, done.stderr[-2000:]
        data = json.loads(done.stdout)
        cls.ppu, cls.margin, cls.clearance = data["ppu"], data["margin"], data["clearance"]
        cls.cases = dict(zip(cases, data["cases"]))

    def assert_inside(self, frame):
        for actor in frame:
            self.assertGreaterEqual(actor["x"], 100 + self.margin * actor["u"] - 0.5)
            self.assertLessEqual(actor["x"], 980 - self.margin * actor["u"] + 0.5)

    def test_step_back_never_leaves_the_frame(self):
        for frame in self.cases["back"]["frames"]:
            self.assert_inside(frame)

    def test_actors_never_walk_through_each_other(self):
        for name in ("cross", "back"):
            for a, b in self.cases[name]["frames"]:
                gap = ((a["x"] - b["x"]) / self.ppu) ** 2 + (a["z"] - b["z"]) ** 2
                self.assertGreaterEqual(gap ** 0.5, self.clearance - 0.01)
        lanes = [a["z"] for a, _ in self.cases["cross"]["frames"]]
        self.assertLess(max(abs(x - y) for x, y in zip(lanes, lanes[1:])), 0.2, "a faixa lateral muda sem salto")

    def test_scripted_exit_still_leaves(self):
        self.assertLess(self.cases["exit"]["frames"][-1][0]["x"], 0)

    def test_camera_keeps_every_face_below_the_headline(self):
        for head in self.cases["close"]["tops"]:
            if 0 < head["x"] < 1080:
                self.assertGreaterEqual(head["y"], 399)


if __name__ == "__main__":
    unittest.main()
