"""O que o modelo local escreve de verdade: apelidos, saídas de cena e dados inventados não somem em silêncio."""

import json
import re
import unittest
from pathlib import Path

from core.video_factory import script_generator as sg
from core.video_factory import stage_contract as sc
from core.video_factory import stage_director as sd
from core.video_factory import style_registry as sr

STAGE3D = Path(__file__).resolve().parents[1] / "remotion_studio" / "src" / "styles" / "stage3d"
SPEECH = "O vigia chegou ao beco e o telefone tocou de novo"


def _stage(losses=None, **parts):
    return sc.normalize_stage({"world": "nocturnal_alley", "actors": [{"id": "a", "start_at": "left"}, {"id": "b", "start_at": "right"}], **parts}, SPEECH, losses)


class LocalModelTests(unittest.TestCase):
    def test_common_names_become_ids_of_the_list(self):
        stage = _stage(world="Beco", actions=[{"actor": "a", "do": "walk"}, {"actor": "b", "do": "Think"}], camera=[{"shot": "close-up"}, {"shot": "Dutch Angle"}, {"shot": "OTS", "target": "b"}])
        self.assertEqual(stage["world"], "nocturnal_alley")
        self.assertEqual([a["do"] for a in stage["actions"]], ["walk_to", "idle"])
        self.assertEqual([c["shot"] for c in stage["camera"]], ["closeup", "dutch_angle", "over_the_shoulder"])

    def test_every_alias_points_to_a_real_id(self):
        for table, ids in ((sc._WORLD_ALIASES, sc.ALL_WORLDS), (sc._ACTION_ALIASES, sc.STAGE_ACTIONS), (sc._SHOT_ALIASES, sc.STAGE_SHOTS)):
            self.assertLessEqual(set(table.values()), set(ids))
            self.assertFalse(set(table) & set(ids))

    def test_what_cannot_be_used_is_reported(self):
        losses = []
        _stage(losses, world="marte", actions=[{"actor": "a", "do": "voar"}, {"actor": "zeca", "do": "wave"}], camera=[{"shot": "drone"}], fx=[{"type": "laser"}, {"type": ""}])
        self.assertEqual(len(losses), 5, losses)
        script = sr.apply_style_to_script({"scenes": [{"id": "c1", "narration": SPEECH, "visual_elements": {"stage": {"world": "street", "actions": [{"do": "voar"}], "actors": [{"id": "a"}]}}}]}, "ps1")
        self.assertEqual(list(script["stage_issues"]), ["c1"])
        self.assertEqual(sr.apply_style_to_script(script, "ps1"), script)

    def test_objects_are_not_cast_as_people(self):
        losses = []
        stage = _stage(losses, actors=[{"id": "vigia"}, {"id": "telefone_publico"}], actions=[{"actor": "telefone_publico", "do": "shock"}, {"actor": "vigia", "do": "hug_cling", "target": "telefone_publico"}])
        self.assertEqual([a["id"] for a in stage["actors"]], ["vigia"])
        self.assertEqual([a["do"] for a in stage["actions"]], ["look_down"])
        self.assertEqual(len(losses), 2)

    def test_trigger_accepts_another_inflection_of_the_spoken_word(self):
        self.assertEqual(_stage(actions=[{"actor": "a", "do": "wave", "at_word": "chega"}])["actions"][0]["at_word"], "chegou")
        self.assertNotIn("at_word", _stage(actions=[{"actor": "a", "do": "wave", "at_word": "helicóptero"}])["actions"][0])

    def test_nobody_stays_off_screen_and_nobody_shares_a_spot(self):
        actors = [{"id": "a", "start_at": "off_left"}, {"id": "b", "start_at": "center"}, {"id": "c", "start_at": "center"}]
        spots = [a["start_at"] for a in _stage(actors=actors, actions=[{"actor": "a", "do": "point"}])["actors"]]
        self.assertEqual(len(set(spots)), 3)
        self.assertFalse([s for s in spots if s.startswith("off_")])

    def test_scene_does_not_open_empty(self):
        stage = _stage(actors=[{"id": "a", "start_at": "off_left"}], actions=[{"actor": "a", "do": "walk_to", "to": "center", "at_word": "tocou"}])
        self.assertEqual(stage["actors"][0]["start_at"], "off_left")
        self.assertEqual(stage["actions"][0], {"actor": "a", "do": "walk_to", "to": "center", "at": 0.0})
        self.assertEqual(sc.normalize_stage(stage, SPEECH), stage)

    def test_last_actor_does_not_leave_the_scene_empty(self):
        leave = [{"actor": "a", "do": "walk_to", "to": "off_left"}, {"actor": "b", "do": "run_to", "to": "off_right"}]
        self.assertEqual([a["to"] for a in _stage(actions=leave)["actions"]], ["off_left", "right"])
        self.assertEqual(_stage(actions=leave[1:])["actions"][0]["to"], "off_right")

    def test_numbers_nobody_said_leave_the_screen(self):
        def metric(narration):
            script = sr.apply_style_to_script({"scenes": [{"id": "c1", "narration": narration, "visual_elements": {"metric": {"value": "10", "label": "Cartas"}}}]}, "ps1")
            return sr.drop_unspoken_facts(script)["scenes"][0]["visual_elements"]["metric"]

        self.assertIsNone(metric("Havia uma caixa cheia de cartas."))
        self.assertTrue(metric("Havia dez cartas."))
        self.assertTrue(metric("Havia 10 cartas."))

    def test_places_nobody_mentioned_leave_the_screen(self):
        def place(label):
            script = sr.apply_style_to_script({"scenes": [{"id": "c1", "narration": "Perto da praça o telefone toca.", "visual_elements": {"map_focus": {"label": label}}}]}, "ps1")
            return sr.drop_unspoken_facts(script)["scenes"][0]["visual_elements"]["map_focus"]

        self.assertIsNone(place("Praça Central"))
        self.assertTrue(place("Praça"))

    def test_radiation_effects_need_a_story_about_radiation(self):
        def fx(narration):
            stage = {"world": "room", "actors": [{"id": "a"}], "fx": [{"type": "particles_bounce"}, {"type": "dust"}]}
            script = sr.apply_style_to_script({"scenes": [{"id": "c1", "narration": narration, "visual_elements": {"stage": stage}}]}, "ps1")
            return [e["type"] for e in sr.drop_unspoken_facts(script)["scenes"][0]["visual_elements"]["stage"]["fx"]]

        self.assertEqual(fx("A fita começa a tocar."), ["dust"])
        self.assertEqual(fx("A partícula alfa bate na pele."), ["particles_bounce", "dust"])

    def test_only_who_holds_something_can_throw_it(self):
        toss = [{"actor": "a", "do": "toss_prop"}]
        self.assertEqual(_stage(actions=toss)["actions"][0]["do"], "point")
        self.assertEqual(_stage(actions=toss, actors=[{"id": "a", "prop_in_hand": "phone"}])["actions"][0]["do"], "toss_prop")
        self.assertEqual(_stage(actions=toss, fx=[{"type": "geiger_dial"}])["actions"][0]["do"], "toss_prop")

    def test_prompt_teaches_when_to_use_each_new_shot_and_world(self):
        for name in ("over_the_shoulder", "shot_reverse_shot", "fixed_cam", "dutch_angle", "low_angle", "cut", "handheld", *sc.PACK_WORLDS):
            self.assertIn(f"`{name}`", sc.STAGE_RULES)


class NarrationLengthTests(unittest.TestCase):
    SHORT = {"video_format": "short_9_16", "template_type": "universal_styles", "scenes": [
        {"id": "cena_1", "narration": "O telefone toca."}, {"id": "cena_2", "narration": "O vigia atende assustado."}, {"id": "cena_3", "narration": "A voz era dele."}]}
    LONG = ["O telefone do beco toca às três da manhã, mesmo com o fio cortado há anos.",
            "O vigia larga a lanterna no chão molhado, respira fundo e tira o fone do gancho.",
            "Do outro lado ele escuta a própria voz, gravada, pedindo para nunca mais atender."]

    def _run(self, answer, script=None):
        calls = []

        def caller(messages):
            calls.append(messages)
            return json.dumps(answer)

        return sg.lengthen_narrations(script or self.SHORT, 20, caller), calls

    def test_short_story_is_expanded_once(self):
        script, calls = self._run({"scenes": [{"id": f"cena_{i + 1}", "narration": t} for i, t in enumerate(self.LONG)]})
        self.assertEqual([s["narration"] for s in script["scenes"]], self.LONG)
        self.assertEqual(self._run({}, script)[1], [])
        self.assertEqual(len(calls), 1)

    def test_useless_answer_keeps_the_original(self):
        self.assertEqual(self._run({"scenes": "nada"})[0], self.SHORT)


RICH = {
    "world": "nocturnal_alley", "actors": [{"id": "vigia", "role": "hero", "start_at": "left"}, {"id": "voz", "role": "partner", "start_at": "right"}],
    "actions": [{"actor": "vigia", "do": "point"}, {"actor": "voz", "do": "step_back"}], "camera": [{"shot": "wide"}, {"shot": "closeup", "target": "voz"}],
}


class DirectorTests(unittest.TestCase):
    def _run(self, answers, count=4):
        prompts, queue = [], list(answers)

        def caller(messages):
            prompts.append(messages[-1]["content"])
            answer = queue.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return json.dumps(answer)

        script = {"scenes": [{"id": f"cena_{i + 1}", "narration": SPEECH, "visual_elements": {"headline": "x"}} for i in range(count)]}
        return sd.direct_scenes(script, caller), prompts

    def test_directs_one_scene_per_call_with_memory_of_the_cast(self):
        script, prompts = self._run([{"stage": RICH}] * 4)
        self.assertEqual([s["visual_elements"]["stage"] for s in script["scenes"]], [RICH] * 4)
        self.assertEqual((script["direction_issues"], len(prompts)), ({}, 4))
        self.assertNotIn("Já dirigido", prompts[0])
        self.assertIn("Inclua `fixed_cam`", prompts[1])
        self.assertIn("cena_3: nocturnal_alley; atores vigia, voz", prompts[3])
        self.assertEqual(script["scenes"][0]["visual_elements"]["headline"], "x")

    def test_poor_scene_gets_one_more_chance_and_is_reported_if_it_stays_poor(self):
        poor = {"stage": {**RICH, "actions": [{"actor": "vigia", "do": "idle"}]}}
        script, prompts = self._run([poor, {"stage": RICH}], 1)
        self.assertIn("foi recusada", prompts[1])
        self.assertEqual(script["direction_issues"], {})
        script, prompts = self._run([poor] * 2, 1)
        self.assertEqual(len(prompts), 2)
        self.assertEqual(list(script["direction_issues"]), ["cena_1"])

    def test_character_keeps_body_and_shirt_across_scenes(self):
        def scene(*actors):
            return {"stage": {**RICH, "actors": [dict(zip(("id", "role", "shirt_color"), a)) for a in actors]}}

        script, _ = self._run([scene(("vigia", "hero", "blue"), ("voz", "hero", "")), scene(("Vigia", "partner", "red"), ("voz", "extra", "gray"))], 2)
        looks = [{a["id"].lower(): (a["role"], a.get("shirt_color")) for a in s["visual_elements"]["stage"]["actors"]} for s in script["scenes"]]
        self.assertEqual(looks[0], {"vigia": ("hero", "blue"), "voz": ("partner", "")})
        self.assertEqual(looks[1]["vigia"], ("hero", "blue"))
        self.assertEqual(looks[1]["voz"][0], "partner")

    def test_missing_headline_comes_from_the_director(self):
        answers = [{"headline": "O fone toca", "stage": RICH}] * 2
        script = {"scenes": [{"id": "cena_1", "narration": SPEECH, "headline": "Cena 1", "visual_elements": {"headline": "Cena 1"}}, {"id": "cena_2", "narration": SPEECH, "visual_elements": {"headline": "Já tem"}}]}
        directed = sd.direct_scenes(script, lambda _m: json.dumps(answers.pop()))
        self.assertEqual([s["visual_elements"]["headline"] for s in directed["scenes"]], ["O fone toca", "Já tem"])

    def test_silent_model_leaves_the_automatic_stage(self):
        script, _ = self._run([RuntimeError("fora do ar"), {"nada": 1}], 1)
        self.assertIsNone(script["scenes"][0]["visual_elements"]["stage"])
        self.assertIn("palco automático", script["direction_issues"]["cena_1"][0])


class ConsoleLookTests(unittest.TestCase):
    def test_ps1_is_registered_without_becoming_a_pilot(self):
        style = sr.get_style("ps1")
        self.assertEqual((style["family"], style["engine"], style["pilot"]), ("webgl_3d", "stage3d", False))

    def test_each_console_has_its_own_limits(self):
        shader = (STAGE3D / "materials" / "retroShader.ts").read_text(encoding="utf-8")
        rows = {m.group(1): m.group(2) for m in re.finditer(r"^  (ps\d): \{(.*)\},$", shader, re.M)}
        self.assertIn("levels: 32", rows["ps1"])
        self.assertIn("dense: true", rows["ps1"])
        self.assertIn("gloss:", rows["ps2"])
        self.assertIn("int bayer[16]", shader)
        engine = (STAGE3D / "Stage3D.tsx").read_text(encoding="utf-8")
        self.assertIn("<fogExp2 ", engine)
        self.assertRegex(engine, r"ps1: \{[^\n]*down: 3")
        self.assertRegex(engine, r"ps2: \{[^\n]*down: 2")


if __name__ == "__main__":
    unittest.main()
