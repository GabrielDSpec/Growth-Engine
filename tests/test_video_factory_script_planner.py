"""Planner de retenção em 4 chamadas, guarda pós-TTS, roteador em produção, close sem meia pessoa e papel de socorrista."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.video_factory import pipeline
from core.video_factory import script_generator as sg
from core.video_factory import script_planner as sp
from core.video_factory import stage_contract as sc
from core.video_factory import stage_director as sd
from core.video_factory import stage_layout_qa as qa
from core.video_factory import style_registry as sr
from core.video_factory.script_guard import validate_script

ROOT = Path(__file__).resolve().parents[1]
STUDIO = ROOT / "remotion_studio"
CHANNEL = {"id": 1, "slug": "canal-teste", "nome": "Canal", "formato": "9:16"}
BLUEPRINT = {
    "title": "O telefone da rua", "mode": "historia", "core_value": "Escutar antes de agir",
    "facts_anchor": [], "open_loop": "quem ligava para o orelhão abandonado", "payoff": "o vigia ligava para proteger a menina",
    "cast_bible": [{"actor_id": "vigia", "name": "Vigia", "role": "hero", "appearance": {}}], "key_props": ["payphone"],
}
RETENTION = [s[0] for s in sp.STEPS["retention_8_steps"]]


def _line(index, words):
    """Fala única por etapa, com o gancho do loop, o payoff e o objeto onde a guarda procura."""
    letter = lambda n: "".join("abcdefghij"[int(d)] for d in str(n))
    head = {3: "Quem ligava para o orelhão abandonado?", 7: "O vigia ligava para proteger a menina."}.get(index, f"O telefone tocou na etapa {letter(index)}.")
    filler = " ".join(f"detalhe{letter(index)}x{letter(i)}" for i in range(words - len(head.split()) - (4 if index == 7 else 0)))
    return f"{head} {filler}." + (" E você atenderia isso?" if index == 7 else "")


def _steps(profile="short_punch", overrides=None):
    budgets = sp.step_budgets("retention_8_steps", profile)
    steps = {f"etapa_{i + 1}": {"narration": _line(i, (low + high) // 2), "headline": f"Manchete {i}", "highlight": "Manchete"} for i, (low, high) in enumerate(budgets)}
    steps.update(overrides or {})
    return steps


class FakeLlm:
    def __init__(self, story=None, retry=None):
        self.calls = []
        self.story = story or [_steps()]
        self.retry = retry or {}

    def __call__(self, messages, temperature, schema):
        prompt = messages[-1]["content"]
        self.calls.append((temperature, prompt, schema))
        props = schema["properties"]
        if "payoff" in props:
            return json.dumps(BLUEPRINT)
        if "etapa_1" in props:
            return json.dumps(self.story.pop(0) if len(self.story) > 1 else self.story[0])
        if "frases" in props:
            return json.dumps(self.retry)
        return json.dumps({scene_id: {
            "world": "nocturnal_alley", "actors": [{"id": "vigia", "role": "hero", "start_at": "left", "expression": "scared"}],
            "actions": [{"actor": "vigia", "do": "walk_to", "to": "center", "at_word": "telefone"}, {"actor": "vigia", "do": "look_down", "at_word": "telefone"}],
            "camera": [{"shot": "wide", "target": "vigia"}, {"shot": "closeup", "target": "vigia"}],
        } for scene_id in props})


class BudgetTests(unittest.TestCase):
    def test_profiles_and_step_budgets(self):
        self.assertEqual(sp.DURATION_PROFILES["short_punch"]["cap_sec"], 58)
        self.assertEqual(sp.DURATION_PROFILES["short_full_8"]["cap_sec"], 170)
        self.assertIsNone(sp.DURATION_PROFILES["long_16_9"]["cap_sec"])
        for profile, (low, high) in (("short_punch", (115, 135)), ("short_full_8", (230, 375)), ("long_16_9", (750, 1500))):
            budgets = sp.step_budgets("retention_8_steps", profile)
            self.assertEqual(len(budgets), 8)
            self.assertAlmostEqual(sum(b[0] for b in budgets), low, delta=4)
            self.assertAlmostEqual(sum(b[1] for b in budgets), high, delta=4)
        self.assertEqual(sum(s[2] for s in sp.STEPS["retention_8_steps"]), 100)
        self.assertEqual(sp.resolve_profile("long_16_9", "short_9_16"), "short_punch")
        self.assertEqual(sp.resolve_profile("short_full_8", "long_16_9"), "long_16_9")

    def test_dead_openings_and_invented_numbers(self):
        for text in ("Olá pessoal, tudo bem?", "No vídeo de hoje eu conto.", "Fala galera!"):
            self.assertTrue(sp.is_dead_opening(text), text)
        self.assertFalse(sp.is_dead_opening("O telefone tocou às três."))
        faults = sp.step_faults(1, "Foram 4721 ligações numa noite só na mesma rua escura daqui.", "retention_8_steps", "short_punch", BLUEPRINT, "tema")
        self.assertTrue(any("número sem fonte" in f for f in faults))

    def test_guard_accepts_the_long_profile_budget(self):
        script = {"duration_profile": "short_full_8", "scenes": [{"narration": _line(i, 40), "step": {"key": k}} for i, k in enumerate(RETENTION)]}
        check = validate_script(script, video_format="short_9_16", template_type="universal_styles")
        self.assertNotIn("duration_overflow", {i["code"] for i in check["issues"]})
        self.assertEqual(check["sanitized_script"]["scenes"][3]["step"]["key"], "loop")
        self.assertEqual(check["sanitized_script"]["duration_profile"], "short_full_8")


class StoryGuardTests(unittest.TestCase):
    def test_two_calls_write_eight_coherent_steps(self):
        llm = FakeLlm()
        script, report = sp.write_story(CHANNEL, "telefone", "retention_8_steps", "short_punch", llm)
        self.assertEqual((len(script["scenes"]), report["llm_calls"], report["warnings"]), (8, 2, []))
        self.assertEqual([c[0] for c in llm.calls], [0.2, 0.65])
        self.assertEqual(script["scenes"][7]["step"]["label"], "8. Resultado")
        self.assertGreaterEqual(report["coherence"]["payoff"], 0.35)

    def test_sentences_repeated_from_earlier_steps_are_dropped(self):
        first, second = _line(0, 10), _line(1, 12)
        self.assertEqual(sp.drop_repeated(f"{first} {second}", [first]), second)
        faults = sp.step_faults(1, f"{first} {second}", "retention_8_steps", "short_punch", BLUEPRINT, earlier=[first])
        self.assertTrue(any("repetiu" in f for f in faults))
        schema = sp.steps_schema("retention_8_steps", "short_full_8")["properties"]
        self.assertEqual([schema[f"etapa_{i}"]["properties"]["frases"]["minItems"] for i in (1, 3, 6)], [2, 4, 5])

    def test_cast_never_named_in_the_narration_leaves_the_stage(self):
        cast = [{"actor_id": "maria", "name": "Maria"}, {"actor_id": "marcelo", "name": "Marcelo"}]
        self.assertEqual([c["actor_id"] for c in sp.spoken_cast(cast, ["Marcelo atende."])], ["marcelo"])
        self.assertEqual(sp.spoken_cast(cast, ["Você atende?"]), cast)

    def test_one_scene_story_is_rejected(self):
        llm = FakeLlm(story=[{"etapa_1": {"narration": "Uma cena só com tudo dentro dela.", "headline": "x", "highlight": "x"}}])
        with self.assertRaisesRegex(ValueError, "ao menos 8"):
            sp.write_story(CHANNEL, "telefone", "retention_8_steps", "short_punch", llm)

    def test_only_the_failing_step_is_retried_with_its_neighbours(self):
        bad = {"etapa_1": {"narration": "Olá pessoal, o telefone tocou aqui na rua de novo ontem à noite.", "headline": "x", "highlight": "x"}}
        llm = FakeLlm(story=[_steps(overrides=bad)], retry={"narration": _line(0, 11), "headline": "Tocou", "highlight": "Tocou"})
        script, report = sp.write_story(CHANNEL, "telefone", "retention_8_steps", "short_punch", llm)
        self.assertEqual(report["llm_calls"], 3)
        self.assertEqual(script["scenes"][0]["headline"], "Tocou")
        prompt = llm.calls[-1][1]
        self.assertIn("SOMENTE a etapa 1. Gancho", prompt)
        self.assertIn(_steps()["etapa_2"]["narration"], prompt)

    def test_condense_takes_slack_from_steps_five_and_six(self):
        scenes = [{"narration": "Primeira frase com algumas palavras a mais aqui mesmo agora. Segunda frase que sobra neste trecho longo.", "step": {"key": k}} for k in RETENTION]
        out, removed = sp.condense(scenes, 12)
        self.assertGreaterEqual(removed, 12)
        changed = [i for i, (a, b) in enumerate(zip(scenes, out)) if a["narration"] != b["narration"]]
        self.assertEqual(changed, [4, 5])


class DirectionTests(unittest.TestCase):
    def test_second_batch_starts_where_the_first_ended(self):
        llm = FakeLlm()
        scenes = [{"id": f"cena_{i}", "narration": "O telefone tocou.", "step": {"key": RETENTION[i - 1]}} for i in range(1, 9)]
        out = sd.direct_batches({"scenes": scenes, "blueprint": {"mode": "educativo"}}, llm)
        self.assertEqual(len(llm.calls), 2)
        self.assertEqual([c[0] for c in llm.calls], [0.15, 0.15])
        self.assertEqual(list(llm.calls[0][2]["properties"]), ["cena_1", "cena_2", "cena_3", "cena_4"])
        self.assertEqual(list(llm.calls[1][2]["properties"]), ["cena_5", "cena_6", "cena_7", "cena_8"])
        self.assertIn("ESTADO NO FIM DA CENA ANTERIOR: `world` nocturnal_alley; `vigia` em `center`", llm.calls[1][1])
        self.assertIn("comment_card", [p["kind"] for p in out["scenes"][4]["visual_elements"]["stage"]["props"]])


class EndToEndScriptTests(unittest.TestCase):
    def test_four_calls_produce_the_full_script(self):
        llm = FakeLlm()
        with mock.patch.object(sg, "call_llm_chat", side_effect=lambda m, temperature, response_schema: llm(m, temperature, response_schema)), \
                mock.patch.object(sg, "list_topic_history", return_value=[]), mock.patch.object(sg, "load_cast", return_value=[]):
            script = sg.generate_script(
                CHANNEL, "telefone", template_type="universal_styles", video_format="short_9_16", style_id="stylized_3d",
                script_structure="retention_8_steps", duration_profile="short_punch",
            )
        self.assertEqual((len(llm.calls), script["guard_report"]["llm_calls"], len(script["scenes"])), (4, 4, 8))
        self.assertEqual(script["duration_profile"], "short_punch")
        self.assertEqual(script["scenes"][0]["visual_elements"]["alert_lottie"], "alert_pulse")
        self.assertEqual(script["scenes"][3]["step"]["key"], "loop")


class RouterWiringTests(unittest.TestCase):
    def test_hooks_alerts_and_editorial_icons_go_through_the_router(self):
        with mock.patch.object(sr, "route_asset", wraps=sr.route_asset) as route:
            hook = sr.normalize_visual_elements({"narration": "x", "step": {"key": "gancho"}, "visual_elements": {"icon": "brain"}})
            plain = sr.normalize_visual_elements({"narration": "x", "visual_elements": {"icon": "lanterna"}})
            moving = sr.normalize_visual_elements({"narration": "x", "visual_elements": {"icon": "clock", "asset_mode": "animated"}})
        self.assertEqual({c.args[1] for c in route.call_args_list}, {"hook", "badge"})
        self.assertEqual(hook["alert_lottie"], "alert_pulse")
        self.assertNotIn("alert_lottie", plain)
        self.assertEqual(list(plain["icon_paths"]), ["flashlight"])
        self.assertEqual(moving["icon_lottie"], "ticking_clock")
        self.assertNotIn("lottieForAlert", (STUDIO / "src" / "styles" / "stage" / "StageHud.tsx").read_text(encoding="utf-8"))


class PostTtsGuardTests(unittest.TestCase):
    def _fit(self, seconds):
        script = {"duration_profile": "short_full_8", "scenes": [{"narration": " ".join(["Uma frase com seis palavras aqui."] * 8), "step": {"key": k}} for k in RETENTION]}
        durations = iter(seconds[1:])
        with tempfile.TemporaryDirectory() as tmp:
            return script, pipeline.fit_audio_to_cap(script, {"total_duration_sec": seconds[0]}, lambda _s: {"total_duration_sec": next(durations)}, os.path.join(tmp, "s.json"))

    def test_audio_over_the_cap_is_condensed_and_narrated_again(self):
        before, (after, tts) = self._fit([190.0, 165.0])
        self.assertEqual(tts["total_duration_sec"], 165.0)
        self.assertGreater(tts["duration_trim_words"], 0)
        self.assertLess(sp.count_words(after["scenes"][4]["narration"]), sp.count_words(before["scenes"][4]["narration"]))
        self.assertEqual(after["scenes"][0]["narration"], before["scenes"][0]["narration"])

    def test_never_renders_above_the_cap(self):
        with self.assertRaisesRegex(RuntimeError, "acima do limite"):
            self._fit([190.0, 185.0, 180.0, 178.0, 176.0])


class RescuerTests(unittest.TestCase):
    def _do(self, narration, actor="policial", do="collapse"):
        stage = sc.normalize_stage({"actors": [{"id": actor, "start_at": "left"}], "actions": [{"actor": actor, "do": do}]}, narration)
        return stage["actions"][0]["do"]

    def test_helper_only_falls_when_the_narration_says_so(self):
        self.assertEqual(self._do("O policial encontrou a moça caída no chão."), "kneel")
        self.assertEqual(self._do("A vítima desmaiou e o vigia correu.", "vigia", "injured_crouch"), "kneel")
        self.assertEqual(self._do("Na escada, o policial caiu de repente."), "collapse")
        self.assertEqual(self._do("O vigia foi ferido no portão.", "vigia", "injured_crouch"), "injured_crouch")
        self.assertEqual(self._do("A moça desmaiou.", "moca"), "collapse")


class BystanderTests(unittest.TestCase):
    CASES = [(540.0, 1.85, 540.0, [(850.0, 60.0)]), (540.0, 1.85, 540.0, [(230.0, 60.0)]), (540.0, 1.85, 540.0, [(1400.0, 60.0)]), (500.0, 1.9, 500.0, [(250.0, 70.0), (780.0, 70.0)])]

    @staticmethod
    def _cut(cx, zoom, others):
        for x, half in others:
            left, right = 540 + (x - half * qa.BODY_HALF - cx) * zoom, 540 + (x + half * qa.BODY_HALF - cx) * zoom
            if left < 0 < right or left < 1080 < right:
                return True
        return False

    def test_neighbours_end_up_whole_or_out(self):
        for cx, zoom, lead, others in self.CASES:
            new_cx, new_zoom = qa.frame_bystanders(lead, others, cx, zoom, 540, 1080)
            self.assertFalse(self._cut(new_cx, new_zoom, others), others)
            self.assertLessEqual(new_zoom, zoom)
            self.assertTrue(270 <= 540 + (lead - new_cx) * new_zoom <= 810)
        self.assertEqual(qa.frame_bystanders(540, [(1400.0, 60.0)], 540, 1.85, 540, 1080), (540, 1.85))

    @unittest.skipUnless((STUDIO / "node_modules").is_dir(), "requer node_modules")
    def test_studio_camera_matches_python(self):
        script = (
            "import { frameBystanders } from './src/styles/stage/camera';"
            "const out = CASES.map(([cx, zoom, lead, others]) => { const rig: any = { middle: 540, screen: 1080, faces: () => [{ id: 'a', x: lead, top: 0, half: 60 },"
            " ...others.map(([x, half], i) => ({ id: 'o' + i, x, top: 0, half }))] }; const f = frameBystanders(rig, 'a', 0, cx, zoom); return [cx + f.dx, zoom * f.scale]; });"
            "console.log(JSON.stringify(out));"
        ).replace("CASES", json.dumps(self.CASES))
        bundle = (
            "const { buildSync } = require('esbuild');"
            "const out = buildSync({ stdin: { contents: require('fs').readFileSync(0, 'utf8'), resolveDir: process.cwd(), loader: 'ts' },"
            " bundle: true, write: false, platform: 'node', format: 'cjs', logLevel: 'error' }).outputFiles[0].text;"
            "new Function('require', 'module', 'exports', out)(require, { exports: {} }, {});"
        )
        done = subprocess.run(["node", "-e", bundle], cwd=STUDIO, input=script, capture_output=True, text=True, encoding="utf-8", timeout=90)
        self.assertEqual(done.returncode, 0, done.stderr[-1500:])
        for (cx, zoom, lead, others), (ts_cx, ts_zoom) in zip(self.CASES, json.loads(done.stdout)):
            py_cx, py_zoom = qa.frame_bystanders(lead, others, cx, zoom, 540, 1080)
            self.assertAlmostEqual(ts_cx, py_cx, places=4)
            self.assertAlmostEqual(ts_zoom, py_zoom, places=4)


if __name__ == "__main__":
    unittest.main()
