"""Ritmo proporcional à fala, anti-spoiler, payoff concreto, modelo de direção, corte pós-TTS e refazer parcial."""

import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import database
from core.video_factory import pipeline
from core.video_factory import script_generator as sg
from core.video_factory import script_planner as sp
from core.video_factory import stage_contract as sc
from core.video_factory import stage_director as sd
from core.video_factory.script_guard import validate_script
from core.video_factory.storage import create_channel, ensure_vf_tables, enrich_video_job, get_video_job
from tests.test_video_factory_script_planner import BLUEPRINT, RETENTION, FakeLlm, _line, _steps

SECRET_BLUEPRINT = {
    **BLUEPRINT,
    "secret_reveal": "o vigia Osvaldo ligava porque perdeu a filha atropelada",
    "spoiler_terms": ["Osvaldo", "filha atropelada"],
}
LONG_NARRATION = (
    "O telefone tocou na rua vazia, e ninguém quis atender. Marina parou diante do orelhão, respirou fundo e encostou a mão no vidro. "
    "A voz do outro lado repetia o nome dela, devagar. Ela olhou para trás, sentiu o frio subir pelas costas e deu um passo."
)


def _stage(**extra):
    return {
        "world": "nocturnal_alley",
        "actors": [{"id": "marina", "role": "hero", "start_at": "left"}],
        "actions": [{"actor": "marina", "do": "walk_to", "to": "center", "at_word": 2}],
        "camera": [{"shot": "wide", "target": "marina"}],
        **extra,
    }


class PacingTests(unittest.TestCase):
    def test_minimums_follow_the_spoken_duration(self):
        self.assertEqual(sc.pacing_minimums("O telefone tocou."), (2, 2))
        shots, actions = sc.pacing_minimums(" ".join(["palavra"] * 60))  # 25 s
        self.assertEqual((shots, actions), (5, 4))
        self.assertEqual(sc.pacing_minimums(" ".join(["palavra"] * 400)), (sc.MAX_SHOTS, 6))
        total = sum(sc.pacing_minimums(" ".join(["palavra"] * 45))[0] for _ in range(8))  # ~150 s em 8 etapas
        self.assertGreaterEqual(total, 22)

    def test_sparse_scene_is_reported_and_enriched_without_llm(self):
        stage = sc.normalize_stage(_stage(), LONG_NARRATION)
        self.assertTrue(sd.missing_in(stage, LONG_NARRATION))
        out = sc.enrich_cadence(stage, LONG_NARRATION)
        min_shots, min_actions = sc.pacing_minimums(LONG_NARRATION)
        self.assertGreaterEqual(len(out["camera"]), min_shots)
        self.assertLessEqual(len(out["camera"]), sc.MAX_SHOTS)
        self.assertGreaterEqual(len([a for a in out["actions"] if a["do"] != "idle"]), min_actions)
        shots = [c["shot"] for c in out["camera"]]
        self.assertFalse([a for a, b in zip(shots, shots[1:]) if a == b], shots)
        self.assertNotIn("over_the_shoulder", shots)  # um ator só
        words = len(LONG_NARRATION.split())
        cues = [c["at_word"] for c in out["camera"] if isinstance(c.get("at_word"), int)]
        self.assertTrue(cues and all(0 <= c < words for c in cues))
        edges = [0, *sorted(cues), words]
        self.assertLessEqual(max(b - a for a, b in zip(edges, edges[1:])) / 2.4, 7.0)

    def test_bunched_shots_never_hold_the_frame_too_long(self):
        narration = " ".join(f"palavra{'abcdefghij'[n % 10]}" + ("." if n % 9 == 8 else "") for n in range(34))
        for camera in ([("wide", 9), ("closeup", 28), ("dutch_angle", 33)], [("wide", 8), ("closeup", 9), ("pan", 10), ("low_angle", 11), ("zoom_punch", 12), ("follow", 13), ("high_angle", 14), ("fixed_cam", 15)][: sc.MAX_SHOTS]):
            stage = sc.normalize_stage(_stage(camera=[{"shot": s, "target": "marina", "at_word": w} for s, w in camera]), narration)
            cues = [c["at_word"] for c in sc.enrich_cadence(stage, narration)["camera"]]
            edges = sorted({0, *cues, 34})
            self.assertEqual(cues[0], 0)
            self.assertLessEqual(max(b - a for a, b in zip(edges, edges[1:])), 16, cues)

    def test_director_retries_sparse_scenes_once_with_the_exact_counts(self):
        prompts = []

        def llm(messages, temperature, schema):
            prompts.append(messages[-1]["content"])
            return json.dumps({k: _stage() for k in schema["properties"]})

        scenes = [{"id": "cena_1", "narration": LONG_NARRATION, "step": {"key": "gancho"}}]
        out = sd.direct_batches({"scenes": scenes, "blueprint": {}}, llm)
        self.assertEqual(len(prompts), 2)
        min_shots, _ = sc.pacing_minimums(LONG_NARRATION)
        self.assertIn(str(min_shots), prompts[0])
        self.assertIn("recusada", prompts[1])
        self.assertGreaterEqual(len(out["scenes"][0]["visual_elements"]["stage"]["camera"]), min_shots)


class SpoilerAndPayoffTests(unittest.TestCase):
    def _faults(self, index, text):
        return sp.step_faults(index, text, "retention_8_steps", "short_punch", SECRET_BLUEPRINT)

    def test_no_step_before_the_last_may_tell_the_secret(self):
        leak = "No fim das contas era o Osvaldo que discava aquele número toda noite, sozinho."
        for index in range(7):
            self.assertTrue(any("spoiler" in f for f in self._faults(index, leak)), index)
        self.assertFalse(any("spoiler" in f for f in self._faults(7, leak)))
        self.assertEqual(sp.spoiler_leaks("Quem ligava para o orelhão abandonado?", SECRET_BLUEPRINT), [])
        script = {"scenes": [{"narration": leak}, {"narration": "Tudo certo por aqui hoje."}], "blueprint": SECRET_BLUEPRINT}
        self.assertIn("spoiler_leak", {i["code"] for i in validate_script(script, template_type="universal_styles")["issues"]})

    def test_vague_ending_is_refused_unless_it_tells_the_answer(self):
        vague = "Era alguém do passado, e isso mudou tudo. E você, atenderia?"
        self.assertTrue(any("final vago" in f for f in self._faults(7, vague)))
        concrete = "Ninguém esperava: o vigia Osvaldo ligava porque perdeu a filha atropelada. E você?"
        self.assertFalse(any("final vago" in f for f in self._faults(7, concrete)))

    def test_leaking_step_is_rewritten_alone_and_the_retry_hides_the_secret(self):
        bad = {"etapa_3": {"narration": "O telefone tocou e era o Osvaldo, aquele vigia da esquina, chamando outra vez.", "headline": "x", "highlight": "x"}}

        class Secretive(FakeLlm):
            def __call__(self, messages, temperature, schema):
                if "payoff" in schema["properties"]:
                    self.calls.append((temperature, messages[-1]["content"], schema))
                    return json.dumps(SECRET_BLUEPRINT)
                return super().__call__(messages, temperature, schema)

        llm = Secretive(story=[_steps(overrides=bad)], retry={"narration": _line(2, 18), "headline": "Tocou", "highlight": "Tocou"})
        script, _report = sp.write_story({"nome": "Canal"}, "telefone", "retention_8_steps", "short_punch", llm)
        self.assertNotIn("Osvaldo", " ".join(s["narration"] for s in script["scenes"][:7]))
        retries = [prompt for _t, prompt, _s in llm.calls if "SOMENTE a etapa 3." in prompt]
        self.assertTrue(retries)
        self.assertNotIn("perdeu a filha", retries[0])
        self.assertEqual(script["blueprint"]["secret_reveal"], SECRET_BLUEPRINT["secret_reveal"])

    def test_seal_is_the_last_resort_without_llm(self):
        narrations = [_line(i, 12) for i in range(8)]
        narrations[2] = "O telefone tocou outra vez. Era o Osvaldo chamando."
        narrations[7] = "Era alguém do passado. E você, atenderia?"
        sp.seal_narrations(narrations, "retention_8_steps", SECRET_BLUEPRINT)
        self.assertNotIn("Osvaldo", narrations[2])
        self.assertIn("perdeu a filha", narrations[7])
        self.assertTrue(narrations[7].endswith("?"))


    def test_terms_must_come_from_the_secret_and_nothing_follows_the_question(self):
        blueprint = {
            "secret_reveal": "Maria acredita que o marido continua a falar com ela", "payoff": "Maria ligava para ouvir o marido",
            "open_loop": "quem liga para o orelhão", "spoiler_terms": ["voz do além", "orelhão mágico"], "key_props": ["payphone"],
            "cast_bible": [{"actor_id": "maria", "name": "Maria", "role": "hero"}],
        }
        self.assertEqual(sp.spoiler_terms(blueprint, "o orelhão que tocava"), ["marido"])
        narrations = [_line(i, 12) for i in range(8)]
        narrations[7] = "O vigia Osvaldo ligava. E você, atenderia? Ela guarda a caixa, pensando..."
        sp.seal_narrations(narrations, "retention_8_steps", SECRET_BLUEPRINT)
        self.assertEqual(narrations[7], "O vigia Osvaldo ligava. E você, atenderia?")


    def test_schema_fields_never_reach_the_voice_and_the_ending_always_asks(self):
        spoken = ["Orelhão toca toda noite. headline: Curiosidade, highlight: Orelhão", "Ninguém atende. (highlight: Noite)", "A manchete do jornal sumiu."]
        self.assertEqual(sp._narration_of({"frases": spoken}), "Orelhão toca toda noite. Ninguém atende. A manchete do jornal sumiu.")
        narrations = [_line(i, 12) for i in range(8)]
        narrations[7] = "O vigia Osvaldo ligava porque perdeu a filha atropelada."
        sp.seal_narrations(narrations, "retention_8_steps", SECRET_BLUEPRINT)
        self.assertTrue(narrations[7].endswith("E você, faria o quê?"))


class DirectorModelTests(unittest.TestCase):
    def _run(self, env, failing=()):
        used = []

        def chat(messages, temperature=0.5, response_schema=None, model_override=""):
            used.append(model_override)
            if model_override in failing:
                raise RuntimeError("404 model not found")
            return "{}"

        logs = []
        with mock.patch.dict(os.environ), mock.patch.object(sg, "call_llm_chat", side_effect=chat), \
                mock.patch.object(sg, "registrar_log", side_effect=logs.append):
            os.environ.pop("VF_DIRECTOR_LLM_MODEL", None)
            os.environ.update(env)
            llm = sg._director_llm()
            llm([], 0.15, {})
            llm([], 0.15, {})
        return used, logs

    def test_unset_uses_the_main_model(self):
        self.assertEqual(self._run({})[0], ["", ""])

    def test_override_reaches_the_direction_calls(self):
        self.assertEqual(self._run({"VF_DIRECTOR_LLM_MODEL": "qwen2.5:7b"})[0], ["qwen2.5:7b", "qwen2.5:7b"])

    def test_unavailable_model_falls_back_and_warns_once(self):
        used, logs = self._run({"VF_DIRECTOR_LLM_MODEL": "nao-existe"}, failing=("nao-existe",))
        self.assertEqual(used, ["nao-existe", "", ""])
        self.assertEqual(len(logs), 1)
        self.assertIn("indisponível", logs[0])


def _spoken_story():
    """8 etapas no tamanho do perfil longo, em frases curtas como o modelo devolve."""
    steps = {}
    for i, (low, high) in enumerate(sp.step_budgets("retention_8_steps", "short_full_8")):
        head = {3: "Quem ligava para o orelhão abandonado?", 7: "O vigia ligava para proteger a menina."}.get(i, "O telefone tocou na rua.")
        total = (low + high) // 2
        body = [f"Detalhe{'abcdefgh'[i]}{'abcdefghij'[n]} aparece no orelhão enquanto a noite avança devagar." for n in range(max(2, total // 9))]
        tail = ["E você atenderia isso?"] if i == 7 else []
        steps[f"etapa_{i + 1}"] = {"narration": " ".join([head, *body, *tail]), "headline": f"Manchete {i}", "highlight": "Manchete"}
    return steps


class _RewritingLlm(FakeLlm):
    """Cada reescrita devolve fala própria da etapa pedida; a última entrega o payoff."""

    def __call__(self, messages, temperature, schema):
        if "frases" not in schema["properties"]:
            return super().__call__(messages, temperature, schema)
        prompt = messages[-1]["content"]
        self.calls.append((temperature, prompt, schema))
        number = int(re.search(r"SOMENTE a etapa (\d)", prompt).group(1))
        text = _line(7, 20) if number == 8 else f"Versão nova {'abcdefgh'[number - 1]}: o telefone tocou de novo e a rua inteira ficou calada."
        return json.dumps({"frases": [text], "headline": f"Nova {number}", "highlight": "Nova"})


class JobFlowTests(unittest.TestCase):
    """`start_video_production` de verdade, com banco temporário e sem LLM, TTS nem Remotion."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self._patch(mock.patch.object(database, "DB_PATH", str(root / "flow.db")))
        self._patch(mock.patch.dict(os.environ, {"VF_RENDER_DIR": str(root / "render")}))
        database.init_db()
        ensure_vf_tables()
        self.channel_id = create_channel(nome="Canal Fluxo", slug="canal-fluxo")
        self.llm = _RewritingLlm(story=[_spoken_story()])
        self._patch(mock.patch.object(sg, "call_llm_chat", side_effect=lambda m, temperature=0.5, response_schema=None, **kw: self.llm(m, temperature, response_schema)))

    def _patch(self, patcher):
        patcher.start()
        self.addCleanup(patcher.stop)

    def _start(self, **kwargs):
        return pipeline.start_video_production(
            self.channel_id, "o telefone da rua", template_type="universal_styles", video_format="short_9_16", style_id="stylized_3d",
            script_structure="retention_8_steps", duration_profile="short_full_8", wan_mode="off", sync=True, **kwargs,
        )

    def test_audio_over_170s_condenses_slack_steps_before_rendering(self):
        narrated, rendered = [], {}

        def narrate(scenes, **_kwargs):
            words = [sp.count_words(s["narration"]) for s in scenes]
            narrated.append([s["narration"] for s in scenes])
            seconds = 190.0 * sum(words) / sum(sp.count_words(t) for t in narrated[0])
            return {"total_duration_sec": seconds, "audio_path": "n.mp3", "scene_hashes": [str(len(narrated))], "scenes_timing": [], "captions": []}

        def render(**kwargs):
            rendered.update(kwargs)
            out = Path(kwargs["job_dir"]) / "video.mp4"
            out.write_bytes(b"mp4")
            return {"output_mp4": str(out), "previews": [], "props_json_path": str(out.with_name("props.json")), "fps": 30, "aspect_ratio": "9:16", "gl_renderer": "teste"}

        seo = {k: "" for k in ("yt_title", "yt_description", "ig_caption", "fb_caption", "tiktok_caption", "kwai_caption")} | {"yt_tags": []}
        fakes = {
            "synthesize_script_audio": narrate,
            "mix_and_normalize_audio": lambda **kw: {"audio_path": kw["output_mp3"], "bgm_used": "", "normalized_lufs": -14, "duration_sec": kw["duration_sec"]},
            "render_video_with_remotion": render,
            "generate_multiplatform_metadata": lambda **_kw: seo,
            "audit_final_video_multimodal": lambda *_a, **_kw: {"status": "skipped"},
            "prepare_props": lambda _scenes, _style=None, _llm=None: [],
            "prepare_packs": lambda *_a: [],
        }
        for name, fake in fakes.items():
            self._patch(mock.patch.object(pipeline, name, side_effect=fake))

        job_id = self._start()
        job = enrich_video_job(get_video_job(job_id))
        self.assertTrue(rendered, f"{job.get('status')}: {job.get('erro')}")
        self.assertEqual(len(narrated), 2)
        final = rendered["script"]["scenes"]
        self.assertLessEqual(rendered["tts_result"]["total_duration_sec"], 170.0)
        self.assertIsNone(job.get("erro"))
        self.assertGreater(job["job_meta"]["guard_report"]["duration_trim_words"], 0)
        changed = [i for i, (before, scene) in enumerate(zip(narrated[0], final)) if before != scene["narration"]]
        self.assertTrue(changed and set(changed) <= {1, 2, 4, 5, 6}, changed)
        self.assertIn(4, changed)
        self.assertEqual([s["step"]["key"] for s in final], RETENTION)
        saved = json.loads(Path(job["job_meta"]["script_path"]).read_text(encoding="utf-8"))
        self.assertEqual([s["narration"] for s in saved["scenes"]], [s["narration"] for s in final])
        for scene in final:
            stage = scene["visual_elements"]["stage"]
            for cue in [*stage["camera"], *stage["actions"]]:
                if isinstance(cue.get("at_word"), int):
                    self.assertLess(cue["at_word"], sp.count_words(scene["narration"]))

    def test_redo_from_step_five_keeps_blueprint_cast_and_payoff(self):
        job_id = self._start(pause_after_script=True)
        before = enrich_video_job(get_video_job(job_id))["roteiro"]
        self.assertEqual(len(before["scenes"]), 8)

        result = pipeline.regenerate_job_script_from_scene(job_id, 4)
        after = result["script"]
        for key in ("cast_bible", "key_props", "blueprint", "script_structure", "duration_profile"):
            self.assertEqual(after[key], before[key], key)
        narrations = lambda script: [s["narration"] for s in script["scenes"]]
        self.assertEqual(narrations(after)[:4], narrations(before)[:4])
        self.assertTrue(all(a != b for a, b in zip(narrations(after)[4:7], narrations(before)[4:7])))
        self.assertGreaterEqual(sp.coherence(narrations(after)[7], BLUEPRINT["payoff"]), 0.35)
        self.assertEqual([s["step"]["key"] for s in after["scenes"]], RETENTION)
        self.assertEqual(
            [s["visual_elements"]["stage"] for s in after["scenes"][:4]], [s["visual_elements"]["stage"] for s in before["scenes"][:4]]
        )
        for scene in after["scenes"][4:]:
            self.assertTrue(scene["visual_elements"]["stage"]["actors"])
        stored = enrich_video_job(get_video_job(job_id))["roteiro"]
        self.assertEqual(narrations(stored), narrations(after))


if __name__ == "__main__":
    unittest.main()
