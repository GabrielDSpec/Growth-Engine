"""Sprint 2: fonte única de movimento, continuidade (V4), enquadramento (V3), susto e passos (S1, S2) e caderno."""

import json
import os
import subprocess
import time
import unittest
from unittest import mock

from core.video_factory import action_sfx as fx
from core.video_factory import grounding, logic_gate, stage_telemetry
from core.video_factory.prop_names import canonical_prop

STUDIO = stage_telemetry.STUDIO
NO_LIBRARY = os.path.join(os.path.dirname(__file__), "sem_biblioteca_de_sons")
FPS = 30
ACTORS = [{"id": "macaco", "role": "hero", "start_at": "off_left"}, {"id": "cientista", "start_at": "right"}]


def _stage(actions=(), camera=(), props=(), actors=ACTORS, **extra):
    return {"world": "room", "actors": [dict(a) for a in actors], "actions": list(actions), "camera": list(camera), "props": list(props), "fx": [], **extra}


def _shots(camera, **extra):
    return stage_telemetry.export([{"stage": _stage(camera=camera, **extra), "duration": 12.0}])[0]["shots"]


WALK = {"actor": "macaco", "do": "walk_to", "at": 0.25}


@unittest.skipUnless(stage_telemetry.available(), "requer node e remotion_studio/node_modules")
class TelemetryTests(unittest.TestCase):
    def test_runner_is_fast_and_reports_movement_and_camera(self):
        started = time.monotonic()
        scene = stage_telemetry.export([{"stage": _stage([WALK], [{"shot": "wide", "at": 0}]), "duration": 5.0}] * 8)[0]
        self.assertLess(time.monotonic() - started, 2.0)
        walker, still = scene["actors"]
        self.assertEqual([m["do"] for m in walker["moving"]], ["walk_to"])
        self.assertLess(walker["moving"][0]["end"], 5.0)
        self.assertEqual(still["moving"], [])
        self.assertTrue(scene["shots"][0]["view_height"] > 0 and scene["shots"][0]["zoom"] > 0)

    def test_v4_walk_without_target_does_not_teleport_in_the_next_scene(self):
        script = {"blueprint": {"mode": "historia"}, "scenes": [
            {"id": "cena_1", "narration": "Ele caminha pelo laboratório.", "visual_elements": {"stage": _stage([WALK])}},
            {"id": "cena_2", "narration": "Lembram da pergunta sobre a visão?", "visual_elements": {"stage": _stage(
                actors=[{"id": "macaco", "role": "hero", "start_at": "left"}, {"id": "cientista", "start_at": "right"}])}},
        ]}
        repairs = []
        # "Lembram da pergunta" fala com o espectador: não é flashback.
        self.assertEqual(grounding.link_continuous_scenes(script, repairs), ["cena_2"])
        first, second = (s["visual_elements"]["stage"] for s in script["scenes"])
        before, after = stage_telemetry.export([{"stage": first, "duration": 4.0}, {"stage": second, "duration": 4.0}])
        for was, now in zip(before["actors"], after["actors"]):
            self.assertAlmostEqual(was["end"]["x"], now["start"]["x"], delta=0.03)
        self.assertGreater(after["actors"][0]["start"]["x"], 0.3)
        self.assertEqual([(r["code"], r["scene"]) for r in repairs], [("V4", "cena_2")])

    def test_v4_without_node_still_follows_the_engine_rules(self):
        with mock.patch.object(stage_telemetry, "export", return_value=None):
            ends = grounding._ending(_stage([WALK]))
        self.assertEqual(ends["macaco"]["x"], "right")

    def test_v3_punch_and_closeup_are_strictly_tighter(self):
        for previous in ("wide", "follow", "low_angle", "over_the_shoulder", "closeup"):
            before, punch = _shots([{"shot": previous, "target": "macaco", "at": 0}, {"shot": "zoom_punch", "target": "macaco", "at": 3}])
            self.assertLess(punch["view_height"], before["view_height"] * 0.9, previous)
        wide, low, close = _shots([{"shot": "wide", "at": 0}, {"shot": "low_angle", "target": "macaco", "at": 3}, {"shot": "closeup", "target": "macaco", "at": 6, "zoom": 1.0}])
        self.assertLess(close["view_height"], min(wide["view_height"], low["view_height"]))

    def test_v3_handle_detail_without_door_becomes_closeup(self):
        shots = _shots([{"shot": "wide", "at": 0}, {"shot": "detail_handle", "target": "macaco", "at": 3}])
        self.assertEqual([s["shot"] for s in shots], ["wide", "closeup"])

    def test_s2_no_footstep_outside_the_movement_window(self):
        stage = _stage([WALK])
        scenes = {"scenes": [{"id": "c1", "start_frame": 0, "duration_frames": 150, "narration": "Ele caminha.", "visual_elements": {"stage": stage}}], "captions": []}
        repairs = []
        events = fx.build_action_sfx_events({"scenes": []}, scenes, FPS, sfx_dir=NO_LIBRARY, repairs=repairs)
        window = stage_telemetry.export([{"stage": stage, "duration": 5.0, "words": [("ele", 0), ("caminha", 2.5)]}])[0]["actors"][0]["moving"][0]
        steps = [e for e in events if e["category"] == "footstep"]
        self.assertTrue(steps)
        for step in steps:
            self.assertGreaterEqual(step["fromFrame"], window["start"] * FPS - 1)
            self.assertLessEqual(step["fromFrame"] + step["durationInFrames"], window["end"] * FPS + 5)
        self.assertIn("S2", {r["code"] for r in repairs})


class ScareTests(unittest.TestCase):
    def _stingers(self, narration, actions=()):
        stage = _stage(actions, [{"shot": "zoom_punch", "target": "macaco", "at": 1}])
        scenes = {"scenes": [{"id": "c1", "start_frame": 0, "duration_frames": 150, "narration": narration, "visual_elements": {"stage": stage}}], "captions": []}
        repairs = []
        events = fx.build_action_sfx_events({"scenes": []}, scenes, FPS, sfx_dir=NO_LIBRARY, repairs=repairs)
        return [e for e in events if e["category"] == "stinger"], {r["code"] for r in repairs}

    def test_s1_never_on_calls_to_action_or_neutral_lines(self):
        shock = [{"actor": "macaco", "do": "shock", "at": 1}]
        for line in ("Deixe nos comentários o que pensa.", "Inscreva-se e compartilhe.", "O que você acha disso?", "Comenta aí, sem medo."):
            stingers, codes = self._stingers(line, shock)
            self.assertEqual(stingers, [], line)
            self.assertIn("S1", codes)
        self.assertEqual(self._stingers("A visão é um sentido importante.")[0], [])

    def test_s1_keeps_the_scare_with_a_real_beat(self):
        self.assertTrue(self._stingers("Algo se mexeu.", [{"actor": "macaco", "do": "step_back", "at": 1}])[0])
        self.assertTrue(self._stingers("Ele sentiu medo do barulho.")[0])


class GateAndAliasTests(unittest.TestCase):
    def test_paper_notebooks_are_not_laptops(self):
        for name in ("notebook", "caderno", "bloco de notas", "lab notebook"):
            self.assertEqual(canonical_prop(name), "lab_notebook", name)
        for name in ("laptop", "computador portátil"):
            self.assertEqual(canonical_prop(name), "laptop", name)

    def test_gate_report_records_camera_repairs_once(self):
        script = {"title": "t", "scenes": [{"id": "c1", "narration": "Uma fala qualquer.", "visual_elements": {"stage": _stage(camera=[{"shot": "detail_handle", "target": "macaco"}])}}]}
        repaired, report = logic_gate.run_gate(script)
        self.assertEqual(repaired["scenes"][0]["visual_elements"]["stage"]["camera"][0]["shot"], "closeup")
        self.assertEqual([r["code"] for r in report["repairs"]], ["V3"])
        self.assertEqual(script["scenes"][0]["visual_elements"]["stage"]["camera"][0]["shot"], "detail_handle")
        with __import__("tempfile").TemporaryDirectory() as folder:
            logic_gate.write_report(folder, report)
            extra = {"code": "S1", "action": "R", "scene": "c1", "reason": "susto removido"}
            merged = logic_gate.record_repairs(folder, [extra, extra, report["repairs"][0]])
        self.assertEqual([r["code"] for r in merged["repairs"]], ["V3", "S1"])


@unittest.skipUnless(stage_telemetry.available(), "requer node e remotion_studio/node_modules")
class TransitionTests(unittest.TestCase):
    def test_same_place_is_a_dry_cut_and_flash_is_faint(self):
        script = (
            "const t = require('./tests_support/stage_loader.cjs')('styles/stage/transition.ts');"
            "const s = (world, extra = {}, biome) => ({ visual_elements: { stage: { world, ...extra, ...(biome ? { set_3d: { biome } } : {}) } } });"
            "console.log(JSON.stringify([t.FLASH_MAX, t.transitionFor('flash', s('room'), s('room')), t.transitionFor('flash', s('room'), s('street', { continuous: true })),"
            " t.transitionFor('flash', s('room'), s('street')), t.transitionFor('flash', s('room', {}, 'forest'), s('room', {}, 'cave')), t.transitionFor('flash', {}, s('room'))]));"
        )
        done = subprocess.run(["node", "-e", script], cwd=STUDIO, capture_output=True, text=True, encoding="utf-8", timeout=60, check=True)
        ceiling, *kinds = json.loads(done.stdout)
        self.assertLessEqual(ceiling, 0.18)
        self.assertEqual(kinds, ["cut", "cut", "flash", "flash", "flash"])
        source = (STUDIO / "src" / "styles" / "primitives" / "SceneTransition.tsx").read_text(encoding="utf-8")
        self.assertIn("(1 - t) * FLASH_MAX", source)


if __name__ == "__main__":
    unittest.main()
