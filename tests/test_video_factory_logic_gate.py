"""Trava de lógica T1–T4: regressão do roteiro real de `vid_1f02fe7b861a` e bloqueio sem retomada automática."""

import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from core import database
from core.video_factory import logic_gate as gate
from core.video_factory import pipeline, storage, tts_engine
from core.video_factory import script_planner as sp

BROKEN = Path(__file__).parent / "fixtures" / "video_factory_roteiro_quebrado.json"


def _broken():
    return json.loads(BROKEN.read_text(encoding="utf-8"))


def _codes(findings, scene=None):
    return {f["code"] for f in findings if scene is None or f["scene"] == scene}


# --- T1 ---------------------------------------------------------------------


@pytest.mark.parametrize("text", [
    "O Dr. Cientista anota tudo.", "A Dra. Ana e o Sr. Rui saíram.", "A Sra. Lima e o Prof. Caio chegaram.",
    "A Profa. Bia mora na Av. Brasil.", "O bar fica em St. Louis.", "Mr. Fox chamou Mrs. Fox.",
    "Vieram cães, gatos etc. para a rua.", "A casa nº. 10 caiu.", "Use algo leve, p.ex. uma pena.",
    "Use algo leve, p. ex. uma pena.", "O autor J. R. Silva negou.",
])
def test_t1_abbreviations_never_end_a_sentence(text):
    assert sp._sentences(text) == [text]


def test_t1_still_splits_real_sentences():
    assert sp._sentences("O Dr. Rui chegou. Ninguém falou! E agora?") == ["O Dr. Rui chegou.", "Ninguém falou!", "E agora?"]


def test_t1_sealing_never_leaves_a_fragment():
    blueprint = {"spoiler_terms": ["sentidos"]}
    line = "Dr. Cientista percebe que outros sentidos guiam o macaco. O tubo caiu no chão."
    narrations = ["a", "b", "c", "d", "e", line, "g", "h fim."]
    sp.seal_narrations(narrations, "retention_8_steps", blueprint)
    assert narrations[5] == "O tubo caiu no chão."
    narrations[5] = line
    notes = sp.seal_narrations(narrations, "retention_8_steps", blueprint, [10] * 8)
    assert narrations[5] == line
    assert any("spoiler mantido" in note for note in notes)


# --- regressão com o roteiro real -------------------------------------------


def test_real_broken_script_is_rejected_on_every_invariant():
    original = _broken()
    repaired, report = gate.run_gate(original)

    assert report["status"] == "blocked"
    assert all(b["action"] == "B" for b in report["blocks"])
    assert {"T1", "T2"} <= _codes(report["blocks"], "cena_6")
    assert "T2" in _codes(report["blocks"], "cena_5")
    assert "T3" in _codes(report["blocks"], "cena_8")
    assert {r["scene"] for r in report["repairs"]} == {"cena_4", "cena_5", "cena_7", "cena_8"}
    assert not any(gate.headline_is_internal(s["headline"]) for s in repaired["scenes"])
    # O reparo não mexe no roteiro recebido nem nas falas.
    assert original == _broken()
    assert [s["narration"] for s in repaired["scenes"]] == [s["narration"] for s in original["scenes"]]


# --- T3 e T4 ----------------------------------------------------------------


def test_t3_passes_when_the_ending_states_a_blueprint_fact():
    script = _broken()
    script["scenes"][7]["narration"] = "O macaco descobriu a importância dos outros sentidos e achou o tubo pelo som. E você, faria o quê?"
    assert gate.answer_faults(script) == []


def test_t3_questions_and_calls_to_action_do_not_answer():
    script = _broken()
    script["scenes"][5]["narration"] = ""
    script["scenes"][7]["narration"] = "Qual a importância dos outros sentidos do macaco? Deixe nos comentários sobre os outros sentidos."
    assert len(gate.answer_faults(script)) == 2


@pytest.mark.parametrize("headline", [
    "Loop Aberto", "Ponte de Reflexão", "Entrega Final", "Objetivo", "Gancho", "Clímax", "CTA", "Chamada Final",
    "Objetivo Questionado", "6. O clímax", "Desfecho", "Introdução",
])
def test_t4_internal_labels_never_reach_the_screen(headline):
    clean = gate.sanitize_headline(headline, "O telefone tocou sozinho na rua vazia.", "O telefone")
    assert clean and not gate.headline_is_internal(clean)


def test_t4_keeps_legitimate_headlines_and_strips_label_prefixes():
    assert gate.sanitize_headline("Telefone fora do gancho", "x y z", "t") == "Telefone fora do gancho"
    assert gate.sanitize_headline("Gancho: o telefone tocou", "x y z", "t") == "o telefone tocou"


def test_steps_prompt_does_not_leak_internal_labels():
    blueprint = {"cast_bible": [], "key_props": []}
    prompt = sp._steps_prompt({"nome": "Canal"}, "tema", blueprint, "retention_8_steps", "short_punch")
    assert "etapa_4: " in prompt
    assert "etapa_4 —" not in prompt


# --- G: regeração focada ----------------------------------------------------

_BLUEPRINT = {
    "title": "O telefone da rua", "mode": "historia", "facts_anchor": [], "open_loop": "quem ligava para o orelhão",
    "payoff": "o vigia ligava para proteger a menina", "secret_reveal": "um alarme de gás escondido no porão",
    "cast_bible": [{"actor_id": "vigia", "name": "Vigia", "role": "hero", "appearance": {}}], "key_props": [],
}


def _words(index, count):
    return " ".join(f"detalhe{'abcdefgh'[index]}{'abcdefghij'[i // 10]}{'abcdefghij'[i % 10]}" for i in range(count)) + "."


def _planner_llm(fix):
    budgets = sp.step_budgets("retention_8_steps", "short_punch")
    story = {f"etapa_{i + 1}": {"narration": _words(i, (lo + hi) // 2), "headline": "Loop Aberto"} for i, (lo, hi) in enumerate(budgets)}
    story["etapa_8"]["narration"] = "O vigia ligava para proteger a menina. " + _words(7, budgets[7][1] - 8)
    prompts = []

    def llm(messages, temperature, schema):
        prompt = messages[-1]["content"]
        prompts.append(prompt)
        props = schema["properties"]
        if "payoff" in props:
            return json.dumps(_BLUEPRINT)
        if "etapa_1" in props:
            return json.dumps(story)
        return json.dumps(fix if "fato concreto" in prompt else {})

    return llm, prompts


def test_planner_regenerates_only_the_failing_scene_twice_then_reports_invalid():
    llm, prompts = _planner_llm({})
    script, report = sp.write_story({"nome": "Canal"}, "tema", "retention_8_steps", "short_punch", llm)
    assert sum("fato concreto" in p for p in prompts) == gate.MAX_GATE_RETRIES
    assert report["valid"] is False and report["status"] == "bloqueado"
    assert _codes(report["gate_blocks"]) == {"T3"}
    assert not any(gate.headline_is_internal(s["headline"]) for s in script["scenes"])


def test_planner_accepts_the_focused_rewrite():
    high = sp.step_budgets("retention_8_steps", "short_punch")[7][1]
    fix = {"frases": ["O vigia ligava porque havia um alarme de gás escondido no porão.", _words(6, high - 12)], "headline": "Alarme no porão"}
    llm, _ = _planner_llm(fix)
    script, report = sp.write_story({"nome": "Canal"}, "tema", "retention_8_steps", "short_punch", llm)
    assert report["valid"] is True
    assert "alarme de gás" in script["scenes"][7]["narration"]
    assert script["scenes"][7]["headline"] == "Alarme no porão"


# --- bloqueio no pipeline ---------------------------------------------------


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "gate.db"))
    monkeypatch.setattr(storage, "STORAGE_ROOT", str(tmp_path / "media"))
    monkeypatch.setattr(storage, "_TABLES_ENSURED", False)
    monkeypatch.setenv("VF_RENDER_DIR", str(tmp_path / "render"))
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:1/v1")
    storage.ensure_vf_tables()


def test_blocked_job_stops_before_voice_and_only_renders_when_forced(isolated_env):
    channel_id = storage.create_channel(nome="Canal Trava", aprovacao_manual=1)
    manual = {"title": "O cientista", "scenes": [
        {"id": "cena_1", "narration": "O cientista entrou no laboratório escuro.", "headline": "Loop Aberto"},
        {"id": "cena_2", "narration": "Dr.", "headline": "Entrega Final"},
    ]}
    voiced = []

    def fake_synth(*args, **kwargs):
        voiced.append(args)
        raise RuntimeError("voz simulada")

    def job():
        return storage.enrich_video_job(storage.get_video_job(job_id))

    with (
        patch.object(tts_engine, "localizar_ferramentas", return_value=("ffmpeg", "ffprobe")),
        patch.object(tts_engine, "_synthesize_single_scene", side_effect=fake_synth),
    ):
        job_id = pipeline.start_video_production(channel_id=channel_id, tema="Trava", roteiro_manual=manual, sync=True)
        blocked = job()
        assert blocked["status"] == "blocked"
        assert blocked["etapa"] == "bloqueado_logica"
        assert "T1 cena_2" in blocked["mensagem"]
        assert not blocked.get("erro")
        assert blocked["job_meta"]["guard_report"]["valid"] is False
        assert not voiced
        job_dir = blocked["checkpoint"]["job_dir"]
        with open(os.path.join(job_dir, gate.REPORT_FILENAME), encoding="utf-8") as handle:
            saved = json.load(handle)
        assert saved["status"] == "blocked" and saved["repairs"]

        pipeline.recover_and_auto_resume_vf_jobs(sync=True)
        assert job()["status"] == "blocked"
        pipeline.resume_video_production(job_id, sync=True)
        assert job()["status"] == "blocked"
        assert not voiced

        pipeline.resume_video_production(job_id, sync=True, force_render=True)
        assert voiced
        assert job()["status"] != "blocked"
        assert job()["job_meta"]["gate_report"]["forced"] is True
        assert job()["job_meta"]["guard_report"]["valid"] is False


def test_forced_approval_expires_when_the_text_changes():
    script = _broken()
    approved = gate.fingerprint(script)
    script["scenes"][0]["narration"] += " Outra frase."
    assert gate.fingerprint(script) != approved
