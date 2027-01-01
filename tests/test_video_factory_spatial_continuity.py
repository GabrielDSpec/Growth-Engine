"""Arquitetura presa à parede, caminhada em profundidade, travelling e continuidade entre cenas."""

import json
import math
import os
import shutil
import subprocess
import unittest

from core.video_factory import stage_telemetry
from core.video_factory import grounding
from core.video_factory import stage_contract as sc

STUDIO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "remotion_studio")
READY = shutil.which("node") and os.path.isdir(os.path.join(STUDIO, "node_modules", "esbuild"))
COAST = {"biome": "coast_lighthouse", "time": "night"}

SCRIPT = """
import { resolveStage, actorAt } from './src/styles/stage/timeline';
import { cameraAt, type CameraRig } from './src/styles/stage/camera';
import { lensOf, spaceOf } from './src/styles/stage3d/camera3d';
const cases = JSON.parse(process.argv[2]);
const geo = { x: 100, w: 880, ground: 1224, actorH: 640, screen: 1080 };
const ppu = 640 / 1.8;
const run = ({ spec, times }: any) => {
  const plan = resolveStage({ fx: [], actions: [], camera: [], ...spec }, geo, [], 8, 30, 0);
  const rig: CameraRig = { middle: 540, zone: { top: 400, bottom: 1268 }, maxZoom: 1.2,
    depth: (at) => plan.actors.reduce((n, a) => n + actorAt(plan.actors, a, at).z, 0) / plan.actors.length,
    focus: (id, at) => {
      const prop = plan.props.find((p) => p.spec.id === id);
      if (prop) return { x: prop.x, y: 900, z: prop.wall?.z ?? prop.shape.z };
      const actor = plan.actors.find((a) => a.spec.id === id) || plan.actors[0];
      const st = actorAt(plan.actors, actor, at);
      return { x: st.x, y: 1224 - 76 * actor.u, z: st.z };
    } };
  return {
    props: plan.props.map((p) => ({ kind: p.spec.kind, x: (p.x - 540) / ppu, z: p.wall?.z ?? p.spec.z ?? p.shape.z, wall: Boolean(p.wall) })),
    frames: times.map((sec: number) => {
      const actors = plan.actors.map((a) => { const s = actorAt(plan.actors, a, sec); return { x: (s.x - 540) / ppu, z: s.z, walked: s.walked }; });
      const cam = cameraAt(plan, rig, sec);
      const view: any = { cam, sec, plan, split: false, free: 400, half: 400 };
      return { actors, cam, lens: lensOf(view, spaceOf(view, 1080), 1080, 1920) };
    }),
  };
};
console.log(JSON.stringify(cases.map(run)));
"""

ARCH = """
import { resolveStage, actorAt, laneAt } from './src/styles/stage/timeline';
import { doorZones, placeDressing, wallSpans, ROOMS, DOOR_CLEAR } from './src/styles/stage/doorway';
import { LIGHTHOUSE_TOWER, PROP_SHAPES } from './src/styles/stage/props';
const geo = { x: 100, w: 880, ground: 1224, actorH: 640, screen: 1080 };
const ppu = 640 / 1.8;
const plan = (spec: any) => resolveStage({ world: 'room', fx: [], actions: [], camera: [], actors: [{ id: 'a', start_at: 'center' }], ...spec }, geo, [], 8, 30, 0);
const rooms: any[] = [];
for (const x of ['left', 'center', 'center_right', 'right']) {
  const scene = plan({ props: [{ id: 'door', kind: 'door', x }, { id: 'clock', kind: 'clock', x }, { id: 'mirror', kind: 'mirror', x }] });
  const zones = doorZones(scene);
  for (const [name, build] of Object.entries(ROOMS)) for (const half of [1.75, 2, 2.3, 2.45, 4]) for (const wet of [false, true]) {
    const items = build(half, wet);
    const at = placeDressing(items, zones, half);
    rooms.push({ name, half, wet, door: zones[0].x, clear: DOOR_CLEAR, spans: wallSpans(-half, half, zones), hole: zones[0].w,
      pieces: items.flatMap((i) => (at[i.id] === null ? [] : [{ id: i.id, x: at[i.id], half: i.half }])),
      wall: scene.props.filter((p) => p.spec.kind !== 'door').map((p) => ({ x: (p.x - 540) / ppu, half: p.shape.w / 2 })) });
  }
}
const bare = placeDressing(ROOMS.set(2.45, false), [], 2.45);
const pair = (actions: any[], starts: string[], props: any[] = []) => {
  const p = plan({ world: 'dark_reveal', set_3d: { biome: 'coast_lighthouse' }, props, actions, actors: starts.map((s, i) => ({ id: 'ab'[i], start_at: s })) });
  return Array.from({ length: 161 }, (_, i) => p.actors.map((a) => { const s = actorAt(p.actors, a, i / 20); return { x: (s.x - 540) / ppu, z: s.z + laneAt(p, a, i / 20) }; }));
};
const walk = (actor: string, extra: any = {}) => ({ actor, do: 'walk_to', to: 0.5, to_z: -4, at: 0.3, duration_sec: 4, ...extra });
console.log(JSON.stringify({
  rooms, untouched: ROOMS.set(2.45, false).every((i) => bare[i.id] === i.x),
  walks: [
    pair([walk('a'), walk('b')], ['center_left', 'center_right']),
    pair([walk('a'), walk('b', { at: 1.5 })], ['center', 'center']),
    pair([{ actor: 'a', do: 'open_door', target_prop: 'door', at: 0.3 }, walk('b', { to: 0.55, to_z: -4.35 })], ['center', 'left'], [{ id: 'door', kind: 'door' }]),
  ],
  tower: LIGHTHOUSE_TOWER, door: PROP_SHAPES.door,
}));
"""


def _node(source, *args):
    bundle = (
        "const { buildSync } = require('esbuild');"
        "const out = buildSync({ stdin: { contents: require('fs').readFileSync(0, 'utf8'), resolveDir: process.cwd(), loader: 'ts', sourcefile: '_spatial_test.ts' },"
        " bundle: true, write: false, platform: 'node', format: 'cjs', jsx: 'automatic', logLevel: 'error' }).outputFiles[0].text;"
        "process.argv = [process.argv[0], 'x', process.argv[1]]; new Function('require', 'module', 'exports', 'process', out)(require, { exports: {} }, {}, process);"
    )
    done = subprocess.run(["node", "-e", bundle, *args], cwd=STUDIO, input=source, capture_output=True, text=True, encoding="utf-8", timeout=90)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout)


def _stage(actions=(), props=(), actors=({"id": "a", "start_at": "center"},), **extra):
    return {"world": extra.pop("world", "room"), "actors": list(actors), "actions": list(actions), "props": list(props), "camera": [], "fx": [], **extra}


@unittest.skipUnless(READY, "requer node e remotion_studio/node_modules")
class SpatialGeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        door = {"id": "door", "kind": "door", "x": "center_right"}
        times = [0.0, 1.0, 1.4, 1.8, 6.0]
        cases = {
            "room": {"spec": _stage(props=[door, {"id": "m", "kind": "mirror", "x": "left"}, {"id": "b", "kind": "bed", "x": "center"}]), "times": [0]},
            "street": {"spec": _stage(world="street", props=[door]), "times": [0]},
            "coast": {"spec": _stage(world="dark_reveal", set_3d=COAST, props=[{**door, "x": "left"}],
                                     actions=[{"actor": "a", "do": "open_door", "target_prop": "door", "at": 0.5}],
                                     camera=[{"shot": "follow", "target": "a", "at": 0}]), "times": times},
            "walk": {"spec": _stage(actions=[{"actor": "a", "do": "walk_to", "to_z": -3, "at": 0.5, "duration_sec": 3}]), "times": times},
            "prop": {"spec": _stage(props=[{"id": "k", "kind": "key", "x": "right"}], camera=[{"shot": "closeup", "target": "k", "at": 0}]), "times": [1]},
        }
        cls.result = dict(zip(cases, _node(SCRIPT, json.dumps(list(cases.values())))))

    def test_architecture_anchors_to_a_wall_in_every_world(self):
        door, mirror, bed = self.result["room"]["props"]
        for prop in (door, mirror, self.result["street"]["props"][0]):
            self.assertEqual((prop["z"], prop["wall"]), (-3.65, True), prop["kind"])
        self.assertFalse(bed["wall"])
        self.assertGreater(abs(bed["x"]), 0.5, "móvel de chão sai do caminho")

    def test_lighthouse_door_sits_at_the_tower_entrance(self):
        door = self.result["coast"]["props"][0]
        self.assertEqual(door["z"], -5)
        self.assertAlmostEqual(door["x"], 0.9, places=3)

    def test_walking_to_the_door_moves_in_x_and_z(self):
        frames = self.result["coast"]["frames"]
        end = frames[-1]["actors"][0]
        self.assertAlmostEqual(end["z"], -5 + 0.45, places=3)
        self.assertGreater(end["x"], 0.2)
        self.assertLess(abs(end["x"] - 0.9), 0.65)
        depths = [f["actors"][0]["z"] for f in frames]
        self.assertEqual(depths, sorted(depths, reverse=True))
        self.assertGreater(frames[-1]["actors"][0]["walked"], 4 * 640 / 1.8, "o passo conta o caminho inteiro")

    def test_tracking_camera_dollies_with_the_actor(self):
        for frame in self.result["coast"]["frames"]:
            self.assertAlmostEqual(frame["cam"]["cz"], frame["actors"][0]["z"], places=3)
            self.assertAlmostEqual(frame["lens"]["target"][2], frame["cam"]["cz"], places=3)
            self.assertGreater(frame["lens"]["position"][2] - frame["actors"][0]["z"], 5, "distância de plano médio")

    def test_depth_can_be_asked_for_directly(self):
        self.assertAlmostEqual(self.result["walk"]["frames"][-1]["actors"][0]["z"], -3, places=3)

    def test_closeup_can_frame_a_prop(self):
        frame = self.result["prop"]["frames"][0]
        self.assertAlmostEqual(frame["cam"]["cz"], self.result["prop"]["props"][0]["z"], places=3)
        self.assertGreater(frame["cam"]["zoom"], 1.85)

    def test_actor_turns_towards_the_depth_it_walks_to(self):
        with open(os.path.join(STUDIO, "src", "styles", "stage3d", "rigs", "Actor3D.tsx"), encoding="utf-8") as handle:
            self.assertIn("Math.atan2((seg.x1 - seg.x0) / space.ppu, seg.z1 - seg.z0)", handle.read())
        # Rumo ao fundo e à direita: mais de 90 graus, de costas para a câmera.
        end = self.result["coast"]["frames"][-1]["actors"][0]
        self.assertGreater(abs(math.degrees(math.atan2(end["x"], end["z"]))), 150)


@unittest.skipUnless(READY, "requer node e remotion_studio/node_modules")
class ArchitectureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = _node(ARCH)

    def test_no_room_dressing_or_wall_prop_overlaps_the_doorway(self):
        for room in self.result["rooms"]:
            where = f"{room['name']} half={room['half']} wet={room['wet']} porta={room['door']:.2f}"
            for piece in room["pieces"]:
                self.assertGreaterEqual(abs(piece["x"] - room["door"]) - piece["half"], room["clear"] - 1e-6, f"{where} {piece['id']}")
            for item in room["wall"]:
                self.assertGreaterEqual(abs(item["x"] - room["door"]) - item["half"], room["clear"] - 1e-6, where)
            for left, right in room["spans"]:
                self.assertTrue(right <= room["door"] - room["hole"] / 2 + 0.03 or left >= room["door"] + room["hole"] / 2 - 0.03, f"{where} parede no vão")
        self.assertTrue(any(room["pieces"] for room in self.result["rooms"]))

    def test_rooms_without_a_door_keep_their_layout(self):
        self.assertTrue(self.result["untouched"])

    def test_lighthouse_dwarfs_its_door(self):
        tower, door = self.result["tower"], self.result["door"]
        self.assertGreaterEqual(tower["radius"] * 2, door["w"] * 3)
        self.assertGreaterEqual(tower["bands"] * tower["step"], door["h"] * 3.5)
        self.assertGreater(tower["lantern"], tower["bands"] * tower["step"])

    def test_actors_walking_in_depth_never_merge(self):
        for walk in self.result["walks"]:
            for a, b in walk:
                self.assertGreaterEqual(abs(a["x"] - b["x"]), 0.9)


class ContractTests(unittest.TestCase):
    def test_depth_fields_are_validated(self):
        stage = sc.normalize_stage({"world": "street", "actors": [{"id": "a", "start_z": -20}], "actions": [{"actor": "a", "do": "walk_to", "to_z": 9}],
                                    "continuous": True}, "andou")
        self.assertEqual((stage["actors"][0]["start_z"], stage["actions"][0]["to_z"], stage["continuous"]), (-8.0, 1.5, True))

    def test_tracking_aliases_and_prop_targets(self):
        stage = sc.normalize_stage({"world": "room", "actors": [{"id": "a"}], "props": [{"kind": "key"}],
                                    "camera": [{"shot": "dolly_in", "target": "a"}, {"shot": "closeup", "target": "key"}]}, "a chave")
        self.assertEqual([(c["shot"], c["target"]) for c in stage["camera"]], [("follow", "a"), ("closeup", "key")])

    def test_cadence_never_hard_cuts_into_a_moving_or_wide_shot(self):
        narration = "um dois três quatro. cinco seis sete, oito nove dez onze doze treze quatorze quinze dezesseis dezessete"
        stage = sc.normalize_stage({"world": "street", "actors": [{"id": "a"}], "camera": [
            {"shot": "closeup", "at_word": 0}, {"shot": "wide", "at_word": 5, "cut": True}, {"shot": "follow", "at_word": 10, "cut": True}]}, narration)
        cues = sc.enrich_cadence(stage, narration)["camera"]
        self.assertFalse([c for c in cues if c["shot"] in ("wide", "follow", "pan") and c.get("cut")])


def _script(*scenes, mode="historia"):
    return {"title": "O farol", "blueprint": {"mode": mode}, "scenes": [
        {"id": f"cena_{i + 1}", "narration": narration, "visual_elements": {"stage": stage}} for i, (narration, stage) in enumerate(scenes)]}


def _linked(*narrations, **first):
    actors = [{"id": "ana", "start_at": "left", "prop_in_hand": "key"}, {"id": "beto", "start_at": "center_left"}]
    bare = [{"id": "ana", "start_at": "center"}, {"id": "beto", "start_at": "center"}]
    script = _script(*((n, {"world": "room", "actors": [dict(a) for a in (bare if i else actors)], "actions": [], "camera": [{"shot": "wide"}], "fx": []}) for i, n in enumerate(narrations)))
    grounding.prepare_sets_3d(script)
    return script, grounding.link_continuous_scenes(script), [s["visual_elements"]["stage"] for s in script["scenes"]]


class ContinuityTests(unittest.TestCase):
    STORY = ("Na beira do penhasco, eles viram o farol.", "Eles caminharam pela ilha até o farol.", "Ana abriu a porta do farol.")

    def test_lighthouse_stays_outdoors_until_the_story_goes_in(self):
        _, _, stages = _linked(*self.STORY, "Dentro da sala, o rádio chiava.")
        self.assertEqual([(s.get("set_3d") or {}).get("biome") for s in stages], ["coast_lighthouse"] * 3 + [None])
        self.assertEqual(stages[3]["world"], "room")

    def test_positions_and_held_props_carry_over(self):
        _, linked, (first, second, third) = _linked(*self.STORY)
        self.assertEqual(linked, ["cena_2", "cena_3"])
        self.assertNotIn("continuous", first)
        walk = {a["actor"]: a for a in second["actions"] if a["do"] == "walk_to"}
        self.assertEqual(set(walk), {"ana", "beto"})
        self.assertLess(walk["ana"]["to_z"], -2.5)
        for actor in third["actors"]:
            self.assertEqual(actor["start_z"], walk[actor["id"]]["to_z"])
        self.assertEqual(second["actors"][0]["prop_in_hand"], "key")
        self.assertTrue(second["continuous"] and third["continuous"])
        # Sem teleporte: o que o motor desenha no fim de uma cena é onde a próxima abre.
        before, after = stage_telemetry.export([{"stage": second, "duration": 4.2}, {"stage": third, "duration": 4.2}])
        for was, now in zip(before["actors"], after["actors"]):
            self.assertAlmostEqual(was["end"]["x"], now["start"]["x"], delta=0.03)
            self.assertAlmostEqual(was["end"]["z"], now["start"]["z"], delta=0.1)

    def test_opening_the_lighthouse_brings_a_real_door_and_a_tracking_camera(self):
        _, _, (_, second, third) = _linked(*self.STORY)
        door = next(p for p in third["props"] if p["kind"] == "door")
        opening = next(a for a in third["actions"] if a["do"] == "open_door")
        self.assertEqual(opening["target_prop"], door["id"])
        self.assertEqual([c["shot"] for c in second["camera"]][:1], ["third_person"])
        self.assertEqual([(c["shot"], c["target"]) for c in third["camera"]], [("third_person", opening["actor"]), ("detail_handle", door["id"])])
        for stage in (second, third):
            self.assertNotIn("cut", stage["camera"][0])

    def test_linked_stages_survive_normalization(self):
        script, _, stages = _linked(*self.STORY)
        for scene, stage in zip(script["scenes"], stages):
            clean = sc.normalize_stage(stage, scene["narration"])
            self.assertEqual([a.get("start_z") for a in clean["actors"]], [a.get("start_z") for a in stage["actors"]])
            self.assertEqual([a.get("to_z") for a in clean["actions"]], [a.get("to_z") for a in stage["actions"]])

    def test_new_time_or_hand_written_script_is_left_alone(self):
        _, linked, _ = _linked("Eles viram o farol.", "No dia seguinte, o farol sumiu.")
        self.assertEqual(linked, [])
        stage = {"world": "room", "actors": [{"id": "a", "start_at": "left"}], "actions": [], "camera": []}
        self.assertEqual(grounding.link_continuous_scenes(_script(("um", dict(stage)), ("dois", dict(stage)), mode="manual")), [])

    def test_shot_follows_the_narration(self):
        stage = {"actors": [{"id": "a"}, {"id": "b"}], "actions": [], "camera": [{"shot": "wide"}]}
        shot = lambda narration, **extra: grounding.semantic_camera({**stage, **extra}, narration)
        self.assertEqual(shot("Ele sussurrou, com medo.")[0]["shot"], "dutch_angle")
        self.assertEqual(shot("Ela perguntou quem era.")[0]["shot"], "over_the_shoulder")
        self.assertEqual(shot("A torre se erguia.")[0]["shot"], "low_angle")
        look = shot("Ela olhou a chave.", actions=[{"actor": "a", "do": "inspect_prop", "target_prop": "key"}])
        self.assertEqual((look[1]["shot"], look[1]["target"]), ("closeup", "key"))


class PurityTests(unittest.TestCase):
    def test_stage_sources_stay_deterministic(self):
        banned = ("Math.random", "Date.now", "new Date", "performance.now", "useState", "useFrame", "setTimeout", "useEffect", "shadowMap", "castShadow")
        for folder in ("stage", "stage2d", "stage3d"):
            for root, _, files in os.walk(os.path.join(STUDIO, "src", "styles", folder)):
                for name in files:
                    with open(os.path.join(root, name), encoding="utf-8") as handle:
                        source = handle.read()
                    self.assertFalse([w for w in banned if w in source], name)


if __name__ == "__main__":
    unittest.main()
