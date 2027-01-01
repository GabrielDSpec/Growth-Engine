"""Contrato `visual_elements.stage` e motor de palco 2D."""

import glob
import json
import os
import re
import unittest

from core.video_factory import remotion_renderer, script_generator, script_guard
from core.video_factory import stage_contract as sc
from core.video_factory import style_registry as sr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STYLES = os.path.join(ROOT, "remotion_studio", "src", "styles")
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "stage_abraco_radioativo.json")
T = sr.UNIVERSAL_TEMPLATE_ID


def _read(*parts):
    with open(os.path.join(STYLES, *parts), encoding="utf-8") as handle:
        return handle.read()


def _fixture():
    with open(FIXTURE, encoding="utf-8") as handle:
        return json.load(handle)


class StudioParityTests(unittest.TestCase):
    def test_ids_match_the_studio(self):
        source = _read("stage", "contract.ts")
        for name in ("STAGE_WORLDS", "STAGE_ACTIONS", "STAGE_SHOTS", "STAGE_FX"):
            with self.subTest(name=name):
                block = re.search(rf"{name} = \[(.*?)\] as const", source, re.S).group(1)
                self.assertEqual(tuple(re.findall(r"'(\w+)'", block)), getattr(sc, name))

    def test_every_id_is_drawn(self):
        pose = _read("stage2d", "pose.ts")
        for action in sc.STAGE_ACTIONS:
            if action != "idle":
                self.assertIn(f"case '{action}'", pose)
        drawn = _read("stage2d", "PropsAndFx2D.tsx") + _read("stage2d", "Stage2DEngine.tsx") + _read("stage", "StageHud.tsx")
        for effect in sc.STAGE_FX:
            self.assertIn(effect, drawn)
        worlds = _read("stage2d", "Worlds2D.tsx") + _read("stage2d", "Stage2DEngine.tsx")
        for world in sc.STAGE_WORLDS:
            self.assertIn(world, worlds)
        positions = _read("stage", "contract.ts") + _read("stage", "timeline.ts")
        for position in sc.STAGE_POSITIONS:
            self.assertIn(position, positions)

    def test_stage_code_is_a_pure_function_of_the_frame(self):
        files = glob.glob(os.path.join(STYLES, "stage", "*.ts")) + glob.glob(os.path.join(STYLES, "stage2d", "*.ts*"))
        self.assertGreaterEqual(len(files), 10)
        for path in files:
            with open(path, encoding="utf-8") as handle:
                self.assertNotRegex(handle.read(), r"Math\.random|Date\.now|new Date|performance\.now|useState|useRef|useFrame|setTimeout", path)

    def test_character_family_uses_the_stage_and_keeps_the_old_engine(self):
        for style in sr.list_styles():
            if style["family"] == "character_2d":
                self.assertEqual(style["engine"], "stage2d", style["id"])
        self.assertEqual({s["id"] for s in sr.list_styles() if s.get("stage")}, {"vox", "whiteboard", "hologram_hud"})
        with open(os.path.join(STYLES, "..", "compositions", "UniversalStyleVideo.tsx"), encoding="utf-8") as handle:
            source = handle.read()
        self.assertIn("  character: CharacterEngine,\n", source)
        self.assertIn("  stage2d: Stage2DEngine,\n", source)


class NormalizeStageTests(unittest.TestCase):
    def test_missing_or_useless_stage(self):
        for raw in (None, "street", [], {}, {"world": "lua"}, {"actors": "a", "fx": [1]}):
            self.assertIsNone(sc.normalize_stage(raw, "fala"), raw)
        self.assertNotIn("stage", sr.normalize_visual_elements({"headline": "x", "visual_elements": {"character_pose": "walk"}}))

    def test_unknown_ids_and_ghost_references_are_dropped(self):
        stage = sc.normalize_stage({
            "world": "LUA",
            "actors": [{"id": "Você", "shirt_color": "azul", "glow_color": "url(x)", "prop_in_hand": "bazuca", "scale": 9}, {"id": "Você", "role": "short"}],
            "actions": [
                {"actor": "Você", "do": "voar"}, {"actor": "fantasma", "do": "wave"},
                {"actor": "Você", "do": "hug_cling", "target": "Você"}, {"actor": "Você", "do": "walk_to", "to": "right", "at_word": "inexistente"},
            ],
            "camera": [{"shot": "drone"}, {"shot": "closeup", "target": "Você", "zoom": 99}],
            "fx": [{"type": "laser"}, {"type": "dust", "anchor": "fantasma", "value_to": "nan"}],
            "caption_delay_sec": 50,
        }, "Uma fala curta.")
        self.assertEqual(stage["world"], "studio_paper")
        self.assertEqual([a["id"] for a in stage["actors"]], ["voce", "voce_2"])
        self.assertEqual((stage["actors"][0]["shirt_color"], stage["actors"][0]["scale"], stage["actors"][1]["scale"]), ("#3B82F6", 1.3, 0.55))
        self.assertNotIn("glow_color", stage["actors"][0])
        # O objeto pedido é preservado para o resolver decidir o desenho.
        self.assertEqual(stage["actors"][0]["prop_in_hand"], "bazuca")
        self.assertEqual(stage["actions"], [{"actor": "voce", "do": "hug_cling"}, {"actor": "voce", "do": "walk_to", "to": "right"}])
        self.assertEqual(stage["camera"], [{"shot": "closeup", "target": "voce", "zoom": 2.5}])
        self.assertEqual(stage["fx"], [{"type": "dust"}])
        self.assertEqual(stage["caption_delay_sec"], sc.MAX_CAPTION_DELAY_SEC)

    def test_word_cues_are_matched_against_the_narration(self):
        stage = sc.normalize_stage({"actors": [{"id": "a"}], "actions": [
            {"do": "wave", "at_word": "Abraço!"}, {"do": "shock", "at_word": 99}, {"do": "panic", "at": "1,5"}, {"do": "fall", "at_word": True},
        ]}, "Um abraço, só de longe.")
        self.assertEqual([a.get("at_word", a.get("at")) for a in stage["actions"]], ["abraco", 4, 1.5, None])

    def test_mouth_only_moves_when_the_script_asks(self):
        actors = [{"id": "a"}, {"id": "b", "speaking": False}, {"id": "c", "speaking": True}, {"id": "d", "speaking": "false"}]
        stage = sc.normalize_stage({"actors": actors}, "fala")
        spoken = {a["id"]: a.get("speaking", False) for a in stage["actors"]}
        self.assertEqual(spoken, {a["id"]: a["id"] == "c" for a in stage["actors"]})
        self.assertIn("actor.spec.speaking ? mouth : null", _read("stage2d", "Stage2DEngine.tsx"))
        for scene in _fixture()["scenes"]:
            self.assertFalse(any(a.get("speaking") for a in scene["visual_elements"]["stage"]["actors"]))

    def test_normalization_is_idempotent(self):
        for scene in _fixture()["scenes"]:
            once = sc.normalize_stage(scene["visual_elements"]["stage"], scene["narration"])
            self.assertEqual(sc.normalize_stage(once, scene["narration"]), once, scene["id"])


class PromptTests(unittest.TestCase):
    def test_only_stage_styles_spend_tokens_on_the_contract(self):
        for style, expected in (("stick_figure", True), ("vox", True), ("whiteboard", True), ("ps2", True), ("minecraft", True), ("low_poly", True), ("stylized_3d", True), ("zach_3d_films", True), ("hologram_hud", True), ("map_route", False), ("graph", False)):
            example, rules = sr.universal_scene_prompt(style)
            self.assertEqual('"stage"' in example, expected, style)
            self.assertEqual("`stage`" in rules, expected, style)
            self.assertEqual(example.count("{"), example.count("}"))


class FixtureTests(unittest.TestCase):
    def test_script_survives_the_whole_path_to_the_props(self):
        raw = _fixture()
        checked = script_guard.validate_script(raw, video_format="short_9_16", template_type=T)
        self.assertTrue(checked["valid"], checked["issues"])
        script = script_generator.normalize_script(checked["sanitized_script"], template_type=T, video_format="short_9_16")
        count = len(script["scenes"])
        tts = {"total_duration_sec": 4.0 * count, "scenes_timing": [{"start_sec": 4.0 * i, "duration_sec": 4.0} for i in range(count)], "captions": []}
        props = remotion_renderer.build_remotion_props({"nome": "C"}, script, tts, "", video_format="short_9_16")
        self.assertEqual((count, props["styleId"]), (8, "stick_figure"))
        for before, after in zip(raw["scenes"], props["scenes"]):
            source, stage = before["visual_elements"]["stage"], after["visual_elements"]["stage"]
            self.assertGreaterEqual(len(stage["actors"]), 2)
            for key in ("actors", "actions", "camera", "fx"):
                self.assertEqual(len(stage[key]), len(source.get(key, [])), f"{before['id']}.{key}")
            for old, new in zip(source["actions"] + source["fx"], stage["actions"] + stage["fx"]):
                self.assertEqual("at_word" in old, "at_word" in new, old)
        self.assertEqual(props["scenes"][6]["visual_elements"]["stage"]["caption_delay_sec"], 0.5)


if __name__ == "__main__":
    unittest.main()
