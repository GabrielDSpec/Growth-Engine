"""Sprint 4.5: plano corporal quadrúpede — porte por dados, marcha diagonal, boca como encaixe e câmera na altura do bicho."""

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from core.video_factory import logic_gate, species as sp
from core.video_factory import stage_layout_qa as qa
from core.video_factory.stage_contract import normalize_stage

ROOT = Path(__file__).resolve().parents[1]
STUDIO = ROOT / "remotion_studio"
STYLES = STUDIO / "src" / "styles"

HARNESS = """
import { resolveStage, actorAt } from './src/styles/stage/timeline';
import { rigFor } from './src/styles/stage/rig';
import { cameraAt } from './src/styles/stage/camera';
import { quadPose, socketOf } from './src/styles/stage/quadruped';

const geo = { x: 100, w: 880, ground: 1220, actorH: 600, screen: 1080 };
const stage = (actors, actions, camera) => resolveStage({ world: 'room', actors, actions, camera, fx: [] }, geo, [], 5, 30, 0);
const cat = { id: 'bicho', species: 'cat', body_plan: 'quadruped', size_class: 'small', start_at: 'left', prop_in_hand: 'book' };
const man = { id: 'homem', start_at: 'center' };
const out = { gait: {}, focus: {} };
for (const action of ['walk_to', 'run_to']) {
  const plan = stage([cat], [{ actor: 'bicho', do: action, to: 'right', at: 0, duration_sec: 3 }], []);
  const at = (sec) => quadPose(plan.actors[0], actorAt(plan.actors, plan.actors[0], sec), sec);
  out.gait[action] = { mid: [at(0.9), at(1.2), at(1.5)], again: at(1.2), after: at(4.5) };
}
for (const [name, actor] of [['bicho', cat], ['homem', man]]) {
  const plan = stage([{ ...actor, start_at: 'center' }], [], [{ shot: 'closeup', target: name, at: 0 }]);
  const rig = rigFor(plan, { free: 500, strip: 1264, ground: 1220, split: false, wet: false, crown: 114, screen: 1080 });
  const cam = cameraAt(plan, rig, 2);
  out.focus[name] = { height: geo.ground - cam.cy, zoom: cam.zoom };
}
out.sockets = [socketOf(cat), socketOf(man)];
process.stdout.write(JSON.stringify(out));
"""


def gate(narration, *ids):
    stage = {"world": "room", "actors": [{"id": a, "start_at": "left"} for a in ids], "actions": [{"actor": ids[0], "do": "explain"}], "camera": [], "fx": []}
    done, report = logic_gate.run_gate({"title": "t", "scenes": [{"id": "c1", "narration": narration, "visual_elements": {"stage": normalize_stage(stage, narration)}}]})
    return {a["id"]: a for a in done["scenes"][0]["visual_elements"]["stage"]["actors"]}, report


class SpeciesTests(unittest.TestCase):
    def test_animals_are_quadrupeds_with_their_own_size_and_pass_c1(self):
        sizes = {}
        for word, name in (("gato", "cat"), ("cachorro", "dog"), ("raposa", "fox"), ("cavalo", "horse"), ("rato", "rat")):
            cast, report = gate(f"O {word} entra na sala.", word)
            actor = cast[word]
            self.assertEqual((actor["species"], actor["body_plan"]), (name, "quadruped"), word)
            self.assertNotIn("C1", [b["code"] for b in report["blocks"]], word)
            sizes[name] = actor["size_class"]
        self.assertEqual(sizes, {"cat": "small", "dog": "medium", "fox": "medium", "horse": "large", "rat": "tiny"})
        self.assertEqual(sp.normalize_character({"species": "mouse"})["size_class"], "tiny")
        for word, size in (("elefante", "huge"), ("leão", "large"), ("capivara", "medium"), ("lobo", "medium"), ("vaca", "large")):
            self.assertEqual(sp.characters([f"Um {word} aparece."], [])[0]["body_plan"], "quadruped", word)
            self.assertEqual(sp.table()[sp.species_of(word)]["size_class"], size, word)

    def test_octopus_is_still_blocked(self):
        cast, report = gate("O polvo juiz bate o martelo.", "polvo")
        self.assertEqual((cast["polvo"]["body_plan"], report["status"]), ("tentacled", logic_gate.BLOCKED_STATUS))

    def test_upright_only_when_the_story_asks(self):
        cast, _ = gate("O gato antropomórfico de coleira anda em duas patas.", "gato")
        self.assertEqual(cast["gato"]["body_plan"], "animal_biped")
        # Em pé o bicho mantém o porte: o gato segue menor que um adulto.
        self.assertEqual(cast["gato"]["size_class"], "small")
        self.assertIn("collar", cast["gato"]["traits"])
        self.assertEqual(sp.normalize_character({"species": "monkey"})["body_plan"], "animal_biped")
        # Roteiro salvo antes da mudança: o gato volta para as quatro patas.
        self.assertEqual(sp.normalize_character({"species": "cat", "body_plan": "animal_biped"})["body_plan"], "quadruped")

    def test_ts_and_python_share_the_size_tables(self):
        source = (STYLES / "stage" / "quadruped.ts").read_text(encoding="utf-8")

        def block(name):
            return re.search(rf"(?:export )?const {name}\b[^=]*= \{{(.*?)\}};", source).group(1)

        for name, values in (("QUAD_SIZES", sp.QUAD_SIZES), ("TORSO", sp.QUAD_TORSO)):
            found = {k: (float(a), float(b)) for k, a, b in re.findall(r"(\w+): \[([\d.]+), ([\d.]+)\]", block(name))}
            self.assertEqual(found, {k: (float(a), float(b)) for k, (a, b) in values.items()}, name)
        self.assertEqual({k: float(v) for k, v in re.findall(r"(\w+): ([\d.]+)", block("NECK"))}, sp.QUAD_NECK)
        self.assertEqual(re.findall(r"'(\w+)'", re.search(r"SIZE_CLASSES = \[(.*?)\]", source).group(1)), list(sp.SIZE_CLASSES))

    def test_python_framing_aims_at_the_animal_head(self):
        cat = {"body_plan": "quadruped", "size_class": "small"}
        self.assertLess(qa.head_metrics(cat)[1], 40)
        self.assertEqual(qa.head_metrics({})[1], 76)
        self.assertGreater(qa.stand_height({"body_plan": "quadruped", "size_class": "huge"}), 1.5)
        self.assertEqual(sp.hold_socket(cat), "mouth")


@unittest.skipUnless(shutil.which("node") and (STUDIO / "node_modules" / "esbuild").exists(), "sem Node/esbuild")
class MotionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        runner = (
            "const b = require('esbuild').buildSync({ stdin: { contents: require('fs').readFileSync(0, 'utf8'), resolveDir: process.cwd(), loader: 'ts' },"
            " bundle: true, write: false, platform: 'node', format: 'cjs', logLevel: 'silent' }); new Function('require', b.outputFiles[0].text)(require);"
        )
        done = subprocess.run([shutil.which("node"), "-e", runner], input=HARNESS, cwd=STUDIO, capture_output=True, text=True, encoding="utf-8", timeout=120)
        assert done.returncode == 0, done.stderr[-2000:]
        cls.out = json.loads(done.stdout)

    def test_four_legs_cycle_in_diagonal_and_stop_at_rest(self):
        for action, data in self.out["gait"].items():
            self.assertEqual(data["mid"][1], data["again"], action)
            self.assertTrue(any(any(abs(v) > 0.5 for paw in p["paws"] for v in paw) for p in data["mid"]), action)
            for pose in data["mid"]:
                front_left, front_right, hind_left, hind_right = pose["paws"]
                self.assertEqual((front_left, front_right), (hind_right, hind_left), action)
            self.assertTrue(any(p["paws"][0] != p["paws"][1] for p in data["mid"]), action)
            self.assertFalse(data["after"]["walking"], action)
            self.assertEqual(data["after"]["paws"], [[0, 0]] * 4, action)

    def test_mouth_socket_and_closeup_at_the_cat_height(self):
        self.assertEqual(self.out["sockets"], ["mouth", "hand"])
        cat, man = self.out["focus"]["bicho"], self.out["focus"]["homem"]
        self.assertLess(cat["height"], man["height"] * 0.45)
        self.assertGreater(cat["zoom"], man["zoom"])


class PurityTests(unittest.TestCase):
    def test_quadruped_stages_stay_pure(self):
        banned = re.compile(r"Math\.random|Date\.now|\buseState\b|\buseFrame\b|\buseEffect\b|\bshadowMap\b|\bcastShadow\b")
        for folder in ("stage", "stage2d", "stage3d"):
            for path in (STYLES / folder).rglob("*.ts*"):
                self.assertIsNone(banned.search(path.read_text(encoding="utf-8")), path.name)


if __name__ == "__main__":
    unittest.main()
