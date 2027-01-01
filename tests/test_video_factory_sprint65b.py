"""Sprint 6.5B: impressão do gerador no cache, esquema e conserto do blueprint, tabela de reserva do objeto,
regra de postura com porte, e os consertos de palco (câmera, parede, objeto principal)."""

import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from core.video_factory import asset_registry, blueprint, grounding, on_demand, places, script_generator, species
from core.video_factory import asset_resolver as ar

STUDIO = Path(__file__).resolve().parents[1] / "remotion_studio"
READY = shutil.which("node") and (STUDIO / "node_modules" / "esbuild").is_dir()


def part(shape="box", at=(0, 0.5, 0), size=(0.4, 1, 0.4), color="#8B5A2B", turn=(0, 0, 0)):
    return {"shape": shape, "at": list(at), "size": list(size), "turn": list(turn), "color": color}


def raw(parts=None):
    return {"size_class": "tabletop", "socket": "table", "grip_point": [0, 0.5, 0], "parts": parts or [part(), part(at=(0, 1.1, 0), size=(0.6, 0.2, 0.6), color="#E0B04A")]}


PLACE = {"label": "observatório", "shell": "room", "lighting": "moonlit",
         "palette": {"wall": "#C9D8F0", "floor": "#4A2A16", "ceiling": "#C9D2DC", "accent": "#E0B04A", "trim": "#C9D2DC"},
         "anchors": [{"concept": "desk", "slot": "left_side"}, {"concept": "bookshelf", "slot": "right_side"}, {"concept": "window", "slot": "wall_mount"}]}


class Isolated(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch.dict(os.environ, {"VF_GENERATED_DIR": self.tmp.name, "VF_ASSET_REGISTRY": str(Path(self.tmp.name) / "registry.json"), "VF_ASSETS_OFFLINE": "1"})
        patch.start()
        self.addCleanup(patch.stop)


class CacheTests(Isolated):
    def test_impression_follows_prompt_version_and_approved_is_never_redone(self):
        one = asset_registry.impression("pedido A")
        self.assertNotEqual(one, asset_registry.impression("pedido B"))
        with mock.patch.object(asset_registry, "GENERATOR_VERSION", "outra"):
            self.assertNotEqual(one, asset_registry.impression("pedido A"))
        self.assertTrue(asset_registry.stale({"status": "draft"}, one))
        self.assertFalse(asset_registry.stale({"status": "draft", "generator": one}, one))
        self.assertFalse(asset_registry.stale({"status": "approved"}, one))

    def test_old_draft_is_redone_and_survives_a_failed_attempt(self):
        asset_registry.put("prop_blueprint", "ampulheta", raw(), "blueprint", generator="antigo")

        def offline(messages):
            raise RuntimeError("sem LLM")

        self.assertIsNotNone(blueprint.obtain("ampulheta", offline))
        calls = []
        self.assertIsNotNone(blueprint.obtain("ampulheta", lambda m: calls.append(m) or json.dumps(raw())))
        self.assertEqual(len(calls), 1)
        blueprint.obtain("ampulheta", lambda m: calls.append(m) or "")
        self.assertEqual(len(calls), 1)


class BlueprintRepairTests(Isolated):
    def test_llm_schema_is_capped_and_only_sent_to_who_accepts_it(self):
        self.assertEqual(blueprint.SCHEMA["properties"]["parts"]["maxItems"], 8)
        self.assertEqual(blueprint.MAX_PARTS, 24)
        seen = {}

        def modern(messages, response_schema=None):
            seen["schema"] = response_schema
            return "{}"

        blueprint.call(modern, [], blueprint.SCHEMA)
        self.assertIs(seen["schema"], blueprint.SCHEMA)
        self.assertEqual(blueprint.call(lambda messages: "ok", [], blueprint.SCHEMA), "ok")

    def test_floating_part_is_snapped_and_monochrome_is_repaired(self):
        loose = raw([part(), part(at=(3, 0.5, 0))])
        self.assertIsNone(blueprint.validate(loose)[0])
        self.assertIsNotNone(blueprint.validate(blueprint.snap(loose))[0])
        flat = blueprint.validate(raw([part(), part(at=(0, 1.1, 0))]))[0]
        colors = [p["color"] for p in blueprint.contrasted(flat)["parts"]]
        self.assertGreaterEqual(blueprint.color_gap(*colors), blueprint.MIN_COLOR_GAP)

    def test_fallback_without_schema_is_logged(self):
        class Reply(io.BytesIO):
            def __exit__(self, *args):
                return False

        def send(request, timeout=None):
            if "response_format" in json.loads(request.data):
                raise urllib.error.HTTPError(request.full_url, 400, "não", {}, io.BytesIO(b""))
            return Reply(json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode())

        with mock.patch.object(script_generator, "_resolve_llm_config", return_value=("http://127.0.0.1:1/v1", "m", "")), \
                mock.patch.object(script_generator.urllib.request, "urlopen", send), \
                mock.patch.object(script_generator, "registrar_log") as log:
            self.assertEqual(script_generator.call_llm_chat([], response_schema={"type": "object"}), "ok")
        self.assertIn("HTTP 400", log.call_args[0][0])


class PropFallbackTests(Isolated):
    def test_small_thing_with_icon_does_not_spend_the_model(self):
        calls = []
        with mock.patch.object(ar, "resolve_icon", return_value={"d": "M0 0"}):
            found = ar.resolve_prop("amuleto", "stick_figure", llm=lambda m: calls.append(m) or json.dumps(raw()), role="small")
        self.assertEqual((found["layer"], calls), ("svg_icon", []))

    def test_decoration_without_drawing_leaves_and_focus_stays(self):
        stage = {"props": [{"id": "a", "kind": "trambolho"}, {"id": "b", "kind": "geringonca", "focus": True}]}
        with mock.patch.object(ar, "resolve_icon", return_value=None):
            ar.prepare_props([{"visual_elements": {"stage": stage}}], "stick_figure")
        self.assertEqual([p["id"] for p in stage["props"]], ["b"])

    def test_pocket_watch_is_curated_and_never_doubled_by_a_wall_clock(self):
        watch = blueprint.cached("pocket_watch")
        self.assertGreaterEqual(len(watch["parts"]), 4)
        stage = {"actors": [{"id": "a"}], "props": [{"id": "clock", "kind": "pocket_watch"}], "actions": []}
        done = grounding.ground_objects(stage, "O castor olha o relógio quebrado.")
        self.assertEqual([p.get("kind") for p in done["props"]], ["pocket_watch"])
        self.assertEqual(done["actions"][0]["target_prop"], "clock")


class StanceTests(unittest.TestCase):
    def test_five_levels_decide_the_body(self):
        def plan(name, text="", traits=(), jobs=()):
            return species.stance(name, "quadruped", text, traits, jobs)[0]

        self.assertEqual(plan("dog", "anda de quatro patas e cozinha", ["anthropomorphic"]), "quadruped")
        self.assertEqual(plan("dog", "", ["anthropomorphic"]), "animal_biped")
        self.assertEqual(plan("beaver", "", jobs=["watchmaker"]), "animal_biped")
        self.assertEqual(plan("dog", "um cão de guarda", jobs=["guard"]), "quadruped")
        self.assertEqual(plan("beaver", "ele tenta consertar a peça"), "animal_biped")
        self.assertEqual(plan("dog", "o cachorro corre"), "quadruped")

    def test_biped_animal_is_smaller_than_an_adult(self):
        self.assertLess(species.biped_scale({"body_plan": "animal_biped", "size_class": "small"}), 1)
        self.assertEqual(species.biped_scale({"body_plan": "quadruped", "size_class": "small"}), 1)


class PlaceTests(Isolated):
    def test_wall_items_get_a_surface_decided_by_code(self):
        self.assertEqual(places.surface_detail("porthole", "wall_mount", "dim_industrial", "estação espacial"), "stars")
        self.assertEqual(places.surface_detail("window", "wall_mount", "daylight", "sala"), "window_panes")
        self.assertEqual(places.surface_detail("monitor", "back_wall", "daylight", "sala"), "gauges")
        self.assertEqual(places.surface_detail("mapa_estelar", "wall_mount", "daylight", "sala"), "frame_art")
        self.assertEqual(places.surface_detail("crate", "left_side", "daylight", "sala"), "")
        for name in ("caverna_de_gelo", "estacao_espacial"):
            self.assertIn(name, places.table())

    def test_place_outside_the_table_is_generated_once_and_darkened(self):
        calls = []

        def llm(messages):
            calls.append(messages)
            return json.dumps(PLACE)

        key = on_demand.ensure_place("planetário", llm)
        self.assertNotIn(key, places.table())
        built = places.set_for(key)
        self.assertLess(on_demand._luminance(built["palette"]["wall"]), 0.31)
        self.assertEqual({a["kind"]: a.get("surface_detail") for a in built["anchors"]}["window"], "stars")
        self.assertEqual((on_demand.ensure_place("planetário", llm), len(calls)), (key, 1))


SCRIPT = """
import { heightOf } from './src/styles/stage/appearance';
import { cameraAt } from './src/styles/stage/camera';
import { outlines } from './src/styles/stage/blueprint';
import { headClearanceZone, HEAD_CLEARANCE, placeAnchors, surfaceParts } from './src/styles/stage/places';
import { shapeOf } from './src/styles/stage/props';
import { rigFor } from './src/styles/stage/rig';
import { resolveStage } from './src/styles/stage/timeline';
import { skeleton3D, VOXEL_SHAPE } from './src/styles/stage3d/skeleton3d';
import { poseAt2D } from './src/styles/stage2d/pose';
import { actorAt } from './src/styles/stage/timeline';

const geo = { x: 100, w: 880, ground: 1224, actorH: 640, screen: 1080, flat: true };
const words = Array.from({ length: 20 }, (_, i) => ({ word: 'w' + i, start: i * 12, end: i * 12 + 11 }));
const planOf = (stage: any) => resolveStage({ world: 'room', actions: [], camera: [], fx: [], ...stage }, geo, words as never, 8, 30, 0);
const rigOf = (plan: any) => rigFor(plan, { free: 400, strip: 1268, ground: 1224, split: false, wet: false, crown: 114, screen: 1080 });

const robot = { id: 'r', body_plan: 'robot_biped', start_at: 'center', parts: { ears: 'antennae', head_shape: 'angular_bot' } };
const closePlan = planOf({ actors: [robot], camera: [{ shot: 'closeup', target: 'r', at: 0 }] });
const closeRig = rigOf(closePlan);
const close = cameraAt(closePlan, closeRig, 2);
const face = closeRig.faces!(2)[0];
const human = planOf({ actors: [{ id: 'r', start_at: 'center' }] });

const punchPlan = planOf({
  actors: [{ id: 'a', start_at: 'center_left', prop_in_hand: 'hammer' }, { id: 'b', start_at: 'center_right' }],
  actions: [{ actor: 'a', do: 'point', at: 2 }],
  camera: [{ shot: 'closeup', target: 'b', at: 0 }, { shot: 'zoom_punch', target: 'a', at: 2, cut: true }],
});
const punchRig = rigOf(punchPlan);

const hang = (n: number) => Array.from({ length: n }, (_, i) => ({ id: 'w' + i, kind: 'window', slot: 'wall_mount', surface_detail: 'stars' }));
const walls = [1, 2, 3].map((n) => placeAnchors(hang(n), 1.6, [], 'room').map((p) => ({ fx: p.fx, detail: p.detail.length })));

const focused = planOf({ actors: [{ id: 'a', start_at: 'center' }], props: [{ id: 'f', kind: 'flower', x: 'center', focus: true }] });
const idle = planOf({ actors: [{ id: 'a', start_at: 'center' }] });
const st = actorAt(idle.actors, idle.actors[0], 1);
const arm = skeleton3D(poseAt2D(idle.actors[0], st, 1), 1, 1, VOXEL_SHAPE).arms[1];

console.log(JSON.stringify({
  topOnScreen: close.vy + (face.top - close.cy) * close.zoom,
  antennae: closeRig.faces!(2)[0].top, plain: rigOf(human).faces!(2)[0].top,
  before: cameraAt(punchPlan, punchRig, 1.9).zoom, punch: cameraAt(punchPlan, punchRig, 3).zoom,
  walls, band: HEAD_CLEARANCE.half, tight: headClearanceZone(0, 0.9, 0, []),
  surfaces: ['frame_art', 'gauges', 'window_panes', 'stars', ''].map((d) => surfaceParts(d, { w: 1, h: 1, d: 0.1, parts: [] }).length),
  heights: [heightOf({ id: 'a' }), heightOf({ id: 'b', body_plan: 'animal_biped', size_class: 'small' }), heightOf({ id: 'c', body_plan: 'quadruped', size_class: 'small' })],
  gap: Math.abs(focused.props[0].x - geo.screen / 2) - (focused.props[0].shape.w * geo.actorH) / 3.6,
  flower: [shapeOf({ id: 'f', kind: 'flower', x: 0.5, size: [0.05, 0.2, 0.05], source: 'polyfork' }), shapeOf({ id: 'f', kind: 'flower', x: 0.5, size: [0.05, 0.2, 0.05], source: 'polyfork', focus: true })].map((s) => Math.max(s.w, s.h)),
  splay: (Math.atan2(Math.abs(arm.end[0]) - Math.abs(arm.root[0]), arm.root[1] - arm.end[1]) * 180) / Math.PI,
  watch: outlines({ size_class: 'handheld', socket: 'table', grip_point: [0, 0, 0], size: [1, 1, 1], parts: [
    { shape: 'cylinder', at: [0, 0, 0], size: [1, 0.2, 1], turn: [90, 0, 0], color: 'case' },
    { shape: 'cylinder', at: [0, 0, 0.1], size: [0.8, 0.1, 0.8], turn: [90, 0, 0], color: 'face' },
  ] } as never).map((o) => o.color),
}));
"""


@unittest.skipUnless(READY, "node e esbuild do estúdio")
class StageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        runner = (
            "const esbuild=require('esbuild');"
            "const b=esbuild.buildSync({stdin:{contents:require('fs').readFileSync(0,'utf8'),resolveDir:process.cwd(),loader:'ts'},"
            "bundle:true,write:false,platform:'node',format:'cjs',logLevel:'error'});"
            "new Function('require',b.outputFiles[0].text)(require);"
        )
        done = subprocess.run(["node", "-e", runner], input=SCRIPT, cwd=STUDIO, capture_output=True, text=True, encoding="utf-8")
        if done.returncode:
            raise AssertionError(done.stderr[-2000:])
        cls.out = json.loads(done.stdout)

    def test_antennae_count_for_the_headline(self):
        self.assertLess(self.out["antennae"], self.out["plain"])
        self.assertGreaterEqual(self.out["topOnScreen"], 399)

    def test_zoom_punch_always_closes_over_the_previous_shot(self):
        self.assertGreaterEqual(self.out["punch"], self.out["before"] * 1.19)

    def test_wall_items_leave_the_head_band_without_being_dropped(self):
        for count, walls in zip((1, 2, 3), self.out["walls"]):
            self.assertEqual(len(walls), count)
            for item in walls:
                self.assertGreater(abs(item["fx"]), self.out["band"])
                self.assertGreater(item["detail"], 0)
        self.assertLessEqual(abs(self.out["tight"]), 1.02 - 0.9 + 1e-9)

    def test_surfaces_biped_height_and_idle_voxel_arms(self):
        self.assertEqual([n > 0 for n in self.out["surfaces"]], [True, True, True, True, False])
        adult, biped, quad = self.out["heights"]
        self.assertTrue(biped < adult == quad)
        self.assertTrue(4 < self.out["splay"] <= 12, self.out["splay"])

    def test_focus_object_is_big_enough_beside_the_actor_and_its_face_shows(self):
        plain, focus = self.out["flower"]
        self.assertGreaterEqual(focus, max(plain, 0.57))
        self.assertGreater(self.out["gap"], 0)
        self.assertEqual(self.out["watch"], ["case", "face"])


if __name__ == "__main__":
    unittest.main()
