"""Sprint 6: enquadramento da ação, blueprint validado, geração sob demanda com cache e regra de som (S3)."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.video_factory import action_sfx, asset_registry, blueprint, logic_gate, on_demand, places, species
from core.video_factory import asset_resolver as ar
from core.video_factory.stage_contract import normalize_stage

STUDIO = Path(__file__).resolve().parents[1] / "remotion_studio"
STYLES = STUDIO / "src" / "styles"


def part(shape="box", at=(0, 0.5, 0), size=(0.4, 1, 0.4), color="#8B5A2B", turn=(0, 0, 0)):
    return {"shape": shape, "at": list(at), "size": list(size), "turn": list(turn), "color": color}


def raw_blueprint(parts=None, size_class="furniture", socket="floor"):
    return {"label": "telescópio", "size_class": size_class, "socket": socket, "grip_point": [0, 0.5, 0],
            "parts": parts or [part(), part("cylinder", (0, 1.15, 0), (0.35, 0.9, 0.35), "#444A55", (0, 0, 55))]}


PLACE = {"label": "observatório", "shell": "room", "lighting": "moonlit",
         "palette": {"wall": "#3A4A7A", "floor": "#4A2A16", "ceiling": "#C9D2DC", "accent": "#E0B04A", "trim": "#C9D2DC"},
         "anchors": [{"concept": "telescope", "slot": "back_wall"}, {"concept": "desk", "slot": "right_side"}, {"concept": "window", "slot": "wall_mount"}]}
SHEET = {"body_plan": "animal_biped", "parts": {"ears": "round_side", "head_shape": "rounded", "snout": "short_snout", "fur_color": "#F2F2F2", "pattern": "spotted", "pattern_color": "#202020"}}


class FakeLlm:
    def __init__(self):
        self.calls = []

    def __call__(self, messages):
        system = messages[0]["content"]
        self.calls.append(system[:30])
        if system.startswith("Leia a fala"):
            return json.dumps({"place": "observatório", "animals": ["lontra"]})
        if system.startswith("Você descreve um cenário"):
            return json.dumps(PLACE)
        if system.startswith("Você preenche"):
            return json.dumps(SHEET)
        return json.dumps(raw_blueprint())


def script(narration, actors, **stage):
    base = {"world": "room", "actors": actors, "actions": [{"actor": actors[0]["id"], "do": "explain"}], "camera": [], "fx": []}
    done = normalize_stage({**base, **stage}, narration)
    return {"title": "t", "scenes": [{"id": "c1", "narration": narration, "visual_elements": {"stage": done}}]}


class Isolated(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch.dict(os.environ, {"VF_GENERATED_DIR": self.tmp.name, "VF_ASSET_REGISTRY": str(Path(self.tmp.name) / "registry.json"), "VF_ASSETS_OFFLINE": "1"})
        patch.start()
        self.addCleanup(patch.stop)


class BlueprintTests(Isolated):
    def test_rejects_malformed_oversized_unknown_and_floating(self):
        self.assertEqual(blueprint.validate("{isto não é json")[0], None)
        for bad, why in (
            (raw_blueprint([part()] * 25), "1 a 24"),
            (raw_blueprint([part("pyramid")]), "primitiva desconhecida"),
            (raw_blueprint([part(), part(at=(5, 0.5, 0))]), "flutuando"),
            (raw_blueprint([part(color="red")]), "cor"),
            (raw_blueprint([part("torus")] * 20), "triângulos"),
            (raw_blueprint(socket="sky"), "socket"),
        ):
            payload, errors = blueprint.validate(bad)
            self.assertIsNone(payload)
            self.assertIn(why, " ".join(errors))

    def test_valid_blueprint_is_normalized_and_idempotent(self):
        payload, errors = blueprint.validate(raw_blueprint())
        self.assertEqual(errors, [])
        self.assertAlmostEqual(max(payload["size"]), blueprint.SIZE_CLASSES["furniture"], places=3)
        again = blueprint.validate(payload)[0]
        for a, b in zip(again["size"], payload["size"]):
            self.assertAlmostEqual(a, b, places=2)

    def test_two_focused_retries_then_gives_up(self):
        replies = []

        def broken(messages):
            replies.append(messages[-1]["content"])
            return "nada"

        self.assertIsNone(blueprint.obtain("astrolabe", broken))
        self.assertEqual(len(replies), 1 + blueprint.MAX_RETRIES)
        self.assertIn("Recusado", replies[-1])
        self.assertIsNone(asset_registry.get("prop_blueprint", "astrolabe"))

    def test_tampered_entry_is_ignored(self):
        blueprint.obtain("telescope", FakeLlm())
        path = Path(self.tmp.name) / "prop_blueprint" / "telescope.json"
        entry = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual((entry["concept_key"], entry["category"], entry["status"], entry["layer"]), ("telescope", "prop_blueprint", "draft", "blueprint"))
        entry["payload"]["parts"][0]["color"] = "#000000"
        path.write_text(json.dumps(entry), encoding="utf-8")
        self.assertIsNone(blueprint.cached("telescope"))

    def test_style_order(self):
        llm = FakeLlm()
        for style in ("minecraft", "ps2", "stick_figure"):
            self.assertEqual(ar.resolve_prop("astrolabe", style, llm=llm)["layer"], "blueprint", style)
        self.assertEqual(len(llm.calls), 1)
        # Receita nativa continua na frente de gerar.
        self.assertEqual(ar.resolve_prop("test_tube", "minecraft", llm=llm)["layer"], "native")
        self.assertEqual(len(llm.calls), 1)

    def test_renderers_are_pure(self):
        for name in ("stage/blueprint.ts", "stage/span.ts", "stage2d/BlueprintProp2D.tsx", "stage3d/props/BlueprintMesh3D.tsx"):
            source = (STYLES / name).read_text(encoding="utf-8")
            for banned in ("Math.random", "Date.now", "useState", "useFrame", "useEffect", "shadowMap", "castShadow"):
                self.assertNotIn(banned, source, f"{name}: {banned}")


class OnDemandTests(Isolated):
    NARRATION = "Onde os astrônomos olham as estrelas, a lontra explica o céu."

    def run_once(self, llm):
        base = script(self.NARRATION, [{"id": "lontra", "species": "lontra", "start_at": "center"}])
        done, report = logic_gate.run_gate(on_demand.ensure_assets(base, llm))
        ar.prepare_places(done["scenes"], "minecraft")
        return done["scenes"][0]["visual_elements"]["stage"], report

    def test_new_place_prop_and_species_then_zero_calls(self):
        llm = FakeLlm()
        stage, report = self.run_once(llm)
        self.assertEqual(report["status"], "ok", report["blocks"])
        self.assertEqual(stage["set_3d"]["place"], "observatorio")
        telescope = next(a for a in stage["set_3d"]["anchors"] if a["kind"] == "telescope")
        # O móvel característico sai de trás do elenco.
        self.assertEqual((telescope["slot"], telescope["source"]), ("left_side", "blueprint"))
        self.assertEqual((stage["actors"][0]["species"], stage["actors"][0]["body_plan"]), ("lontra", "animal_biped"))
        for category, name in (("place", "observatorio"), ("species", "lontra"), ("prop_blueprint", "telescope")):
            self.assertIsNotNone(asset_registry.get(category, name), category)
        first = len(llm.calls)
        again, _ = self.run_once(llm)
        self.assertGreater(first, 0)
        self.assertEqual(len(llm.calls), first)
        self.assertEqual(again["set_3d"], stage["set_3d"])

    def test_place_without_contrast_is_not_saved(self):
        flat = {**PLACE, "palette": {k: "#808080" for k in places.PALETTE_KEYS}}
        self.assertEqual(on_demand.ensure_place("planetário", lambda m: json.dumps(flat)), "")

    def test_open_plans_are_never_generated_and_stay_blocked(self):
        llm = FakeLlm()
        for animal, narration in (("polvo", "O polvo juiz bate o martelo."), ("coruja", "A coruja professora explica a lição.")):
            self.assertEqual(on_demand.ensure_species(animal, llm), species.species_of(animal))
            done = script(narration, [{"id": animal, "species": animal, "start_at": "center"}])
            report = logic_gate.run_gate(on_demand.ensure_assets(done))[1]
            self.assertIn("C1", [f["code"] for f in report["blocks"]], animal)
        self.assertEqual(llm.calls, [])
        # Mesmo que o modelo responda com plano aberto para um nome fora da lista, nada é guardado.
        self.assertEqual(on_demand.ensure_species("quimera", lambda m: json.dumps({**SHEET, "body_plan": "tentacled"})), "")


class SoundTests(Isolated):
    def test_library_then_synth_then_silence(self):
        library = Path(self.tmp.name) / "lib"
        library.mkdir()
        (library / "thunder.wav").write_bytes(b"x" * 100)
        index = {"target_dir": str(library), "items": [{"rel_path": "thunder.wav", "duration_sec": 2.0, "tags": []}]}
        self.assertEqual(action_sfx.resolve_sound("thunder", index=index), os.path.join(str(library), "thunder.wav"))
        made = action_sfx.resolve_sound("explosion", index={"items": []})
        self.assertEqual(Path(made).parent, Path(self.tmp.name) / "sfx")
        self.assertGreater(Path(made).stat().st_size, 1000)
        self.assertEqual(asset_registry.get("sfx", "explosion")["layer"], "synth")
        with self.assertRaises(ValueError):
            action_sfx.resolve_sound("scream", index={"items": []})

    def test_missing_sound_is_silent_and_reported(self):
        scene = {"id": "c1", "start_frame": 0, "duration_frames": 90, "narration": "Um grito.",
                 "visual_elements": {"stage": {"world": "room", "actors": [], "actions": [], "camera": [], "fx": []}}}
        told = {"scenes": [scene], "semantic_manifest": [{"scene": "c1", "sounds": [{"name": "scream", "trigger_word": "grito"}]}]}
        missing = []
        with mock.patch.object(action_sfx.stage_telemetry, "export", return_value=None):
            events = action_sfx.build_action_sfx_events(told, {"scenes": [scene]}, 30, sfx_dir=self.tmp.name, missing=missing)
        self.assertEqual(missing, ["scream"])
        self.assertNotIn("scream", [e["name"] for e in events])
        report = logic_gate.record_missing_sfx(self.tmp.name, missing)
        self.assertEqual(report["missing_sfx"], ["scream"])


@unittest.skipUnless(shutil.which("node"), "sem node")
class FramingTests(unittest.TestCase):
    """Resolve o palco pelas funções do motor e mede onde rosto, mão e objeto caem no quadro 9:16."""

    SCRIPT = """
const load = require('./tests_support/stage_loader.cjs');
const { resolveStage, actorAt, ARM_REACH, MATE_HALF } = load('styles/stage/timeline.ts');
const { rigFor } = load('styles/stage/rig.ts');
const { cameraAt } = load('styles/stage/camera.ts');
const { spanAt } = load('styles/stage/span.ts');
const out = [];
for (const flat of [false, true]) for (const shot of ['closeup', 'zoom_punch']) {
  const stage = { world: 'room', actors: [
      { id: 'macaco', start_at: 'center_left', prop_in_hand: 'test_tube', body_plan: 'animal_biped', species: 'monkey' },
      { id: 'cientista', start_at: 'center_right' }],
    actions: [{ actor: 'macaco', do: 'inspect_prop', at: 0.2 }], camera: [{ shot, target: 'macaco', at: 0 }], fx: [], props: [] };
  const geo = { x: 40, w: 1000, ground: 1500, actorH: 640, screen: 1080, flat };
  const plan = resolveStage(stage, geo, [], 4, 30, 0);
  const rig = rigFor(plan, { free: 400, strip: 1550, ground: 1500, split: false, wet: false, crown: 114, screen: 1080 });
  const sec = 2.5;
  const cam = cameraAt(plan, rig, sec);
  const box = spanAt(plan, plan.actors[0], sec);
  const [m, c] = plan.actors.map((a) => actorAt(plan.actors, a, sec));
  out.push({ flat, shot, zoom: cam.zoom, left: cam.vx + (box.left - cam.cx) * cam.zoom, right: cam.vx + (box.right - cam.cx) * cam.zoom,
    gap: Math.abs(c.x - m.x), need: ARM_REACH.inspect_prop * plan.actors[0].u + MATE_HALF * plan.actors[1].u });
}
process.stdout.write(JSON.stringify(out));
"""

    def test_closeups_keep_face_and_prop_and_leave_room_for_the_arm(self):
        done = subprocess.run([shutil.which("node"), "-e", self.SCRIPT], cwd=STUDIO, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        rows = json.loads(done.stdout)
        self.assertEqual(len(rows), 4)
        for row in rows:
            self.assertGreaterEqual(row["left"], 0, row)
            self.assertLessEqual(row["right"], 1080, row)
            self.assertGreater(row["zoom"], 1.2, row)
            self.assertGreaterEqual(row["gap"], row["need"] - 1, row)

    def test_2d_close_keeps_the_set(self):
        source = (STYLES / "stage2d" / "Places2D.tsx").read_text(encoding="utf-8")
        self.assertNotIn("1 - close", source)
        self.assertNotIn("opacity={cut", source)


if __name__ == "__main__":
    unittest.main()
