"""Porta que abre de verdade (portal, maçaneta, câmeras) e o foley preso à ação."""

import json
import os
import re
import tempfile
import unittest
import wave

from core.video_factory import action_sfx as fx
from core.video_factory import grounding
from core.video_factory import stage_contract as sc
from tests.test_video_factory_spatial_continuity import READY, STUDIO, _node

FPS = 30
NO_LIBRARY = os.path.join(tempfile.gettempdir(), "vf_sem_biblioteca_sfx")


def _scenes(*stages, narration="Ana abriu a porta.", seconds=4.5):
    frames = int(seconds * FPS)
    return {"durationInFrames": frames * len(stages), "captions": [], "scenes": [
        {"id": f"cena_{i + 1}", "narration": narration, "start_frame": i * frames, "duration_frames": frames,
         "visual_elements": {"stage": stage}} for i, stage in enumerate(stages)]}


def _stage(actions=(), props=(), world="room", **extra):
    return {"world": world, "actors": [{"id": "ana", "start_at": "left"}], "actions": list(actions), "props": list(props), "camera": [], "fx": [], **extra}


DOOR = {"id": "door", "kind": "door", "x": "center_right"}
OPEN = {"actor": "ana", "do": "open_door", "target_prop": "door", "at": 0.3}

SCRIPT = """
import { resolveStage, actorAt } from './src/styles/stage/timeline';
import { doorPose, doorBeat } from './src/styles/stage/door';
import { propMotion } from './src/styles/stage/propMotion';
import { cameraAt } from './src/styles/stage/camera';
const stage = JSON.parse(process.argv[2]);
const geo = { x: 100, w: 928, ground: 1224, actorH: 640, screen: 1080 };
const plan = resolveStage(stage, geo, [], 4.5, 30, 0);
const rig: any = { middle: 540, zone: { top: 400, bottom: 1268 }, maxZoom: 1.2, depth: () => 0,
  focus: (id: any, at: number) => { const s = actorAt(plan.actors, plan.actors[0], at); return { x: s.x, y: 900, z: s.z }; } };
const door = plan.props[0];
const seg = plan.actors[0].segs.find((s) => s.do === 'open_door')!;
console.log(JSON.stringify({
  beat: doorBeat(plan, door), start: seg.start, travel: seg.travel,
  curves: Array.from({ length: 40 }, (_, i) => doorPose(i * 0.05)),
  motion: [0.2, 0.5, 1.6].map((t) => propMotion(plan, door, seg.beat! + t)),
  shots: plan.shots.map((s) => ({ shot: s.shot, at: s.start - seg.beat!, cut: Boolean(s.cut) })),
  cams: [0.1, 0.5, 1.2].map((t) => cameraAt(plan, rig, seg.beat! + t)),
}));
"""


@unittest.skipUnless(READY, "requer node e remotion_studio/node_modules")
class DoorChoreographyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stage = _stage([OPEN], [DOOR], camera=[{"shot": "third_person", "target": "ana", "at": 0}, {"shot": "detail_handle", "target": "door"}])
        cls.result = _node(SCRIPT, json.dumps(cls.stage))

    def test_reach_then_handle_then_swing_never_go_back(self):
        curves = self.result["curves"]
        for key in ("reach", "turn", "swing"):
            values = [c[key] for c in curves]
            self.assertEqual(values, sorted(values), key)
            self.assertEqual((values[0], values[-1]), (0, 1), key)
        first = lambda key: next(c["t"] for c in curves if c[key] > 0)
        self.assertLess(first("reach"), first("turn"))
        self.assertLess(first("turn"), first("swing"))
        reach, turn, swing = self.result["motion"]
        self.assertEqual((reach["handle"], reach["open"]), (0, 0))
        self.assertGreater(turn["handle"], 0.3)
        self.assertEqual((turn["open"], swing["handle"], swing["open"]), (0, 1, 1))

    def test_detail_insert_sits_on_the_handle_turn(self):
        shots = {s["shot"]: s for s in reversed(self.result["shots"])}
        self.assertEqual([s["shot"] for s in self.result["shots"]], ["third_person", "detail_handle", "third_person"])
        self.assertAlmostEqual(shots["detail_handle"]["at"], 0.15, places=3)
        self.assertAlmostEqual(self.result["shots"][-1]["at"] - self.result["shots"][1]["at"], 0.7, places=3)
        self.assertTrue(shots["detail_handle"]["cut"])
        before, detail, after = self.result["cams"][0], self.result["cams"][1], self.result["cams"][2]
        self.assertEqual((before["detail"], detail["detail"], after["detail"], after["third"]), (0, 1, 0, 1))
        self.assertGreater(detail["zoom"], 3)

    def test_python_timeline_matches_the_stage(self):
        beat = next(b for b in fx.scene_beats(self.stage, [], 4.5) if b["do"] == "open_door")
        self.assertAlmostEqual(beat["start"], self.result["start"], places=3)
        self.assertAlmostEqual(beat["beat"], self.result["beat"], places=3)
        self.assertAlmostEqual(beat["travel"], self.result["travel"], places=3)
        with open(os.path.join(STUDIO, "src", "styles", "stage", "door.ts"), encoding="utf-8") as handle:
            numbers = dict(re.findall(r"export const (\w+) = ([\d.]+);", handle.read()))
        self.assertEqual([float(numbers[k]) for k in ("DOOR_APPROACH", "DOOR_APPROACH_MIN", "DOOR_TAIL", "DOOR_TURN")],
                         [fx.DOOR_APPROACH, fx.DOOR_APPROACH_MIN, fx.DOOR_TAIL, fx.CREAK_AT])


PORTAL_DOOR = {**DOOR, "portal": {"target_world": "room", "preview_prop": "lamp"}}

ENTRY = """
import { resolveStage, actorAt } from './src/styles/stage/timeline';
import { doorPose } from './src/styles/stage/door';
import { project2DDepth, door2DBox } from './src/styles/stage/depth';
import { lighthouse2D, room2D } from './src/styles/stage2d/layout2d';
const cases = JSON.parse(process.argv[2]);
const geo = { x: 100, w: 928, ground: 1224, actorH: 640, screen: 1080, flat: true };
const ppu = 640 / 1.8;
console.log(JSON.stringify(cases.map((stage: any) => {
  const plan = resolveStage(stage, geo, [], 4.5, 30, 0);
  const me = plan.actors[0];
  const door = plan.props.find((p) => p.spec.kind === 'door')!;
  const open = me.segs.find((s) => s.do === 'open_door')!;
  const box = door2DBox(plan, door);
  const stand = project2DDepth(geo, open.z1);
  const room = room2D(plan, false);
  const tower = lighthouse2D(plan);
  return {
    beat: open.beat, steps: me.segs.some((s) => s.do === 'step_through'), doorZ: box.z,
    curves: Array.from({ length: 60 }, (_, i) => doorPose(i * 0.05)),
    z: Array.from({ length: 30 }, (_, i) => actorAt(plan.actors, me, open.beat! + i * 0.1).z),
    threshold: box.y - project2DDepth(geo, box.z).groundY,
    ratio: [box.h / (geo.actorH * project2DDepth(geo, box.z).scale), box.h / (geo.actorH * stand.scale)],
    tower: [tower.width / tower.doorWidth, tower.height / tower.doorHeight, tower.x - door.x],
    opening: { x: box.x, half: box.w / 2 },
    pieces: room.pieces,
    loose: plan.props.filter((p) => !p.wall).map((p) => ({ x: p.x, half: (p.shape.w * ppu) / 2 })),
  };
})));
"""


@unittest.skipUnless(READY, "requer node e remotion_studio/node_modules")
class DoorEntryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lamp = {"id": "lamp", "kind": "lamp", "x": "center_right"}
        cls.cases = [
            _stage([OPEN], [PORTAL_DOOR, lamp]),
            _stage([OPEN, {"actor": "ana", "do": "shock", "at": 2.6}], [PORTAL_DOOR]),
            _stage([OPEN, {"actor": "ana", "do": "step_back", "at": 3.0}], [PORTAL_DOOR]),
            _stage([OPEN], [PORTAL_DOOR], world="dark_reveal", set_3d={"biome": "coast_lighthouse", "time": "night"}),
        ]
        cls.plain, cls.shock, cls.back, cls.coast = _node(ENTRY, json.dumps(cls.cases))

    def test_four_phases_end_inside_the_room(self):
        for key in ("reach", "turn", "swing", "step"):
            values = [c[key] for c in self.plain["curves"]]
            self.assertEqual(values, sorted(values), key)
            self.assertEqual((values[0], values[-1]), (0, 1), key)
        first = [next(c["t"] for c in self.plain["curves"] if c[k] > 0) for k in ("reach", "turn", "swing", "step")]
        self.assertEqual(first, sorted(first))
        self.assertTrue(self.plain["steps"])
        self.assertGreater(self.plain["z"][0], self.plain["doorZ"])
        self.assertAlmostEqual(self.plain["z"][-1], self.plain["doorZ"] - 1.45, places=3)

    def test_recoil_keeps_the_actor_outside(self):
        for case in (self.shock, self.back):
            self.assertFalse(case["steps"])
            self.assertGreater(min(case["z"][:14]), case["doorZ"])

    def test_python_agrees_on_who_enters_and_when(self):
        for stage, result in zip(self.cases, (self.plain, self.shock, self.back, self.coast)):
            beat = next(b for b in fx.scene_beats(stage, [], 4.5) if b["do"] == "open_door")
            self.assertEqual(beat["steps"], result["steps"])
            self.assertAlmostEqual(beat["beat"], result["beat"], places=3)

    def test_door_stands_on_the_actor_ground_line_at_human_scale(self):
        for case in (self.plain, self.coast):
            self.assertAlmostEqual(case["threshold"], 0, places=3)
            for ratio in case["ratio"]:
                self.assertTrue(1.18 <= ratio <= 1.38, ratio)

    def test_lighthouse_dwarfs_its_door(self):
        width, height, offset = self.coast["tower"]
        self.assertGreaterEqual(width, 2.8)
        self.assertGreaterEqual(height, 3.2)
        self.assertAlmostEqual(offset, 0, places=3)

    def test_nothing_in_the_room_crosses_the_doorway(self):
        opening = self.plain["opening"]
        self.assertTrue(self.plain["pieces"])
        for piece in self.plain["pieces"] + self.plain["loose"]:
            self.assertGreaterEqual(abs(piece["x"] - opening["x"]), piece["half"] + opening["half"], piece)
        self.assertNotIn("floorLamp", [p["id"] for p in self.plain["pieces"]])


class PortalTests(unittest.TestCase):
    def _linked(self, *narrations):
        script = {"title": "O farol", "blueprint": {"mode": "historia"}, "scenes": [
            {"id": f"cena_{i + 1}", "narration": n, "visual_elements": {"stage": {"world": "room", "actors": [{"id": "ana"}], "actions": [], "camera": [{"shot": "wide"}], "fx": []}}}
            for i, n in enumerate(narrations)]}
        grounding.prepare_sets_3d(script)
        grounding.link_continuous_scenes(script)
        return [s["visual_elements"]["stage"] for s in script["scenes"]]

    def test_door_shows_the_next_scene(self):
        _, door_scene, _ = self._linked("Eles viram o farol.", "Ana abriu a porta do farol.", "Dentro da sala havia uma chave.")
        portal = next(p for p in door_scene["props"] if p["kind"] == "door")["portal"]
        self.assertEqual((portal["target_world"], portal["preview_prop"]), ("room", "key"))
        self.assertRegex(portal["light_color"], r"^#[0-9A-F]{6}$")

    def test_portal_survives_normalization(self):
        _, door_scene = self._linked("Eles viram o farol.", "Ana abriu a porta do farol.")
        clean = sc.normalize_stage(door_scene, "Ana abriu a porta do farol.")
        self.assertEqual(clean["props"][0]["portal"], door_scene["props"][0]["portal"])
        self.assertEqual([c["shot"] for c in clean["camera"]], ["third_person", "detail_handle"])
        self.assertEqual(clean["camera"][1]["target"], clean["props"][0]["id"])


class FoleyTests(unittest.TestCase):
    def setUp(self):
        self.cache = tempfile.TemporaryDirectory()
        self.addCleanup(self.cache.cleanup)

    def _build(self, data):
        return fx.build_action_sfx_events({"scenes": []}, data, FPS, sfx_dir=NO_LIBRARY, cache_dir=self.cache.name)

    def test_door_foley_lands_on_the_gesture_frames(self):
        events = self._build(_scenes(_stage([OPEN], [DOOR])))
        beat = 0.3 + 1.6
        at = {e["name"]: e["fromFrame"] for e in events}
        self.assertEqual(at["door_handle_click"], round((beat + 0.38) * FPS))
        self.assertEqual(at["door_creak_open"], round((beat + 0.65) * FPS))
        self.assertTrue([e for e in events if e["name"] == "footstep_wood" and e["fromFrame"] < beat * FPS])

    def test_entry_footsteps_use_the_surface_behind_the_door(self):
        for target, surface in (({"target_world": "room"}, "footstep_wood"), ({"target_world": "dim_corridor"}, "footstep_tile")):
            stage = _stage([OPEN], [{**DOOR, "portal": target}], world="dark_reveal", set_3d={"biome": "coast_lighthouse"})
            events = self._build(_scenes(stage))
            beat = next(b for b in fx.scene_beats(stage, [], 4.5) if b["do"] == "open_door")["beat"]
            inside = [e for e in events if e["category"] == "footstep" and e["fromFrame"] > beat * FPS]
            self.assertEqual([e["name"] for e in inside], [surface] * 2)
            # Um quadro de folga: a janela vem do motor, arredondada em milissegundos.
            for event, at in zip(inside, (0.25, 0.65)):
                self.assertAlmostEqual(event["fromFrame"], (beat + 1.45 + at) * FPS, delta=1)
            self.assertLessEqual(max(e["volume"] for e in inside), 0.16)

    def test_footsteps_follow_the_surface_and_the_pace(self):
        for world, biome, surface in (("dark_reveal", "coast_lighthouse", "stone"), ("room", "", "wood"), ("street", "forest", "foliage"), ("street", "", "tile")):
            walk = {"actor": "ana", "do": "walk_to", "to": "right", "at": 0.5, "duration_sec": 2.1}
            stage = _stage([walk], world=world, **({"set_3d": {"biome": biome}} if biome else {}))
            steps = [e["fromFrame"] for e in self._build(_scenes(stage)) if e["category"] == "footstep"]
            names = {e["name"] for e in self._build(_scenes(stage)) if e["category"] == "footstep"}
            self.assertEqual(names, {f"footstep_{surface}"})
            self.assertEqual(steps[0], round(0.65 * FPS))
            self.assertLessEqual(max(b - a for a, b in zip(steps, steps[1:])), 13)

    def test_ringing_stops_when_answered(self):
        phone = {"id": "p", "kind": "payphone", "x": "right", "anim": "ringing"}
        events = self._build(_scenes(_stage([{"actor": "ana", "do": "answer_phone", "target_prop": "p", "at": 0.5}], [phone], world="street")))
        ring = next(e for e in events if e["name"] == "phone_ring")
        pickup = next(e for e in events if e["name"] == "phone_pickup")
        self.assertEqual(ring["fromFrame"] + ring["durationInFrames"], pickup["fromFrame"])

    def test_volume_and_voice_caps(self):
        noisy = _stage([{"actor": "ana", "do": "run_to", "to": "right", "at": 0.2}, {"actor": "ana", "do": "shock", "at": 0.4}, OPEN],
                       [DOOR, {"id": "f", "kind": "fire", "x": "left"}], vfx=["rain"])
        events = fx.mix_sfx(self._build(_scenes(noisy, noisy)) + [{"category": "impact", "fromFrame": 20, "durationInFrames": 40, "volume": 0.9}])
        for frame in range(0, 280):
            self.assertLessEqual(sum(e["fromFrame"] <= frame < e["fromFrame"] + e["durationInFrames"] for e in events), 3, frame)
        caps = {"footstep": 0.16, "door": 0.28, "prop": 0.28, "ambience": 0.07}
        for event in events:
            self.assertLessEqual(event["volume"], caps.get(event["category"], 0.28))

    def test_offline_fallbacks_are_real_and_deterministic_wavs(self):
        for name in ("footstep_stone", "door_handle_click", "door_creak_open", "phone_ring", "ambience_ocean_wind", "stinger_shock"):
            path = fx.resolve_sound(name, NO_LIBRARY, cache_dir=self.cache.name)
            with wave.open(path, "rb") as handle:
                data = handle.readframes(handle.getnframes())
            self.assertGreater(len(data), 2000, name)
            self.assertGreater(max(data), 0, name)
            self.assertEqual(data, open(fx.synth_wav(name, os.path.join(self.cache.name, "outra")), "rb").read()[44:], name)


if __name__ == "__main__":
    unittest.main()
