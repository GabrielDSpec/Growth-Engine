import io
import json
import os
from unittest.mock import patch

import pytest

from core import database
from core.video_factory import (
    checkpoints,
    pipeline,
    remotion_renderer,
    routes,
    script_guard,
    social_publishers,
    storage,
    tts_engine,
)


class _FakeHandler:
    def __init__(self, body: bytes = b"", headers=None):
        self.rfile = io.BytesIO(body)
        self.wfile = io.BytesIO()
        hdrs = dict(headers or {})
        if body and "Content-Length" not in hdrs:
            hdrs["Content-Length"] = str(len(body))
        self.headers = hdrs
        self.status = 200
        self.response_headers = {}
        self.json_body = None

    def _send_json(self, data, status=200):
        self.status = status
        self.json_body = data

    def send_response(self, status):
        self.status = status

    def send_header(self, key, val):
        self.response_headers[key] = val

    def end_headers(self):
        return


@pytest.fixture()
def isolated_env(tmp_path, monkeypatch):
    db_path = tmp_path / "test_vf_p6.db"
    storage_root = tmp_path / "media_vf"
    render_root = tmp_path / "render_vf"
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    monkeypatch.setattr(storage, "STORAGE_ROOT", str(storage_root))
    monkeypatch.setattr(storage, "_TABLES_ENSURED", False)
    monkeypatch.setenv("VF_RENDER_DIR", str(render_root))
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:1/v1")
    storage.ensure_vf_tables()
    return {
        "tmp_path": tmp_path,
        "db_path": db_path,
        "storage_root": storage_root,
        "render_root": render_root,
    }


def test_1_anti_hallucination_json_repair_rubricas_loops_lang_and_shorts_cap():
    # Extração com <think>, markdown e vírgula sobrando
    raw = """<think>Pensando no roteiro...</think>
Aqui está seu roteiro:
```json
{
  "title": "Teste Anti-Loop",
  "scenes": [
    {"id": "c1", "narration": "Narrador: [pausa dramática] (música tensa) **Atenção agora** ao primeiro segredo.", "headline": "SEGREDO 1",},
  ],
}
```
"""
    parsed = script_guard.extract_and_repair_json(raw)
    assert parsed["title"] == "Teste Anti-Loop"
    val = script_guard.validate_script(parsed, video_format="short_9_16")
    assert val["valid"] is True
    clean_nar = val["sanitized_script"]["scenes"][0]["narration"]
    assert "[pausa" not in clean_nar.lower()
    assert "(música" not in clean_nar.lower()
    assert "Narrador:" not in clean_nar
    assert "**" not in clean_nar

    # Detecção de loop intra-cena
    loop_intra = script_guard.validate_script(
        {
            "title": "Loop",
            "scenes": [
                {
                    "id": "c1",
                    "narration": "corra na noite escura corra na noite escura corra na noite escura agora",
                    "headline": "A",
                }
            ],
        }
    )
    assert loop_intra["valid"] is False
    assert loop_intra["first_bad_index"] == 0
    assert any(it["code"] == "intra_scene_loop" for it in loop_intra["issues"])

    # Detecção de duplicação inter-cena
    loop_inter = script_guard.validate_script(
        {
            "title": "Dup",
            "scenes": [
                {"id": "c1", "narration": "Prepare sua mochila tática antes do apagão total em Knox County.", "headline": "1"},
                {"id": "c2", "narration": "Prepare sua mochila tática antes do apagão total em Knox County hoje.", "headline": "2"},
            ],
        }
    )
    assert loop_inter["valid"] is False
    assert loop_inter["first_bad_index"] == 1
    assert any(it["code"] == "duplicate_scene" for it in loop_inter["issues"])

    # Detecção de fuga de idioma (inglês no meio do PT-BR)
    lang_drift = script_guard.validate_script(
        {
            "title": "Idioma",
            "scenes": [
                {"id": "c1", "narration": "Veja o erro que destrói iniciantes na primeira noite.", "headline": "1"},
                {"id": "c2", "narration": "When you are in the zombie apocalypse you should always check the doors before sleep.", "headline": "2"},
            ],
        }
    )
    assert lang_drift["valid"] is False
    assert lang_drift["first_bad_index"] == 1
    assert any(it["code"] == "language_drift" for it in lang_drift["issues"])

    # Estouro de limite de palavras em short_9_16
    long_short = script_guard.validate_script(
        {
            "title": "Estouro",
            "scenes": [
                {"id": "c1", "narration": " ".join(f"palavra{i}" for i in range(90)), "headline": "1"},
                {"id": "c2", "narration": " ".join(f"termo{i}" for i in range(90)), "headline": "2"},
            ],
        },
        video_format="short_9_16",
    )
    assert long_short["valid"] is False
    assert any(it["code"] == "duration_overflow" for it in long_short["issues"])


def test_2_surgical_regeneration_freezes_good_scenes():
    channel = {"id": 1, "nome": "Canal PZ", "nicho": "Project Zomboid"}
    calls = []

    def fake_llm(messages, attempt=0, repeat_penalty=None, frequency_penalty=None):
        calls.append({"attempt": attempt, "messages": messages, "repeat_penalty": repeat_penalty})
        if attempt == 0:
            # Cenas 1 e 2 perfeitas; cena 3 duplica cena 2 e cena 4 entra em loop
            return json.dumps(
                {
                    "title": "Sobrevivência Real",
                    "scenes": [
                        {"id": "cena_1", "narration": "Na primeira noite em Knox County o silêncio vale ouro.", "headline": "NOITE 1"},
                        {"id": "cena_2", "narration": "Feche todas as cortinas antes de acender qualquer luz na casa.", "headline": "CORTINAS"},
                        {"id": "cena_3", "narration": "Feche todas as cortinas antes de acender qualquer luz na casa.", "headline": "CORTINAS 2"},
                        {"id": "cena_4", "narration": "cuidado com horda cuidado com horda cuidado com horda", "headline": "HORDA"},
                    ],
                },
                ensure_ascii=False,
            )
        # 2ª chamada: recebe cenas 1..2 congeladas e devolve apenas cenas 3..4 limpas
        user_msg = messages[-1]["content"]
        assert "CENAS JÁ CONGELADAS" in user_msg
        assert "a partir da cena 3" in user_msg
        return json.dumps(
            {
                "scenes": [
                    {"id": "cena_3", "narration": "Verifique a água encanada e encha garrafas antes do corte geral.", "headline": "ÁGUA"},
                    {"id": "cena_4", "narration": "Mantenha uma rota de fuga livre pela janela do segundo andar.", "headline": "FUGA"},
                ]
            },
            ensure_ascii=False,
        )

    fixed, report = script_guard.generate_guarded_script(
        channel=channel,
        initial_messages=[{"role": "user", "content": "Crie roteiro"}],
        llm_caller=fake_llm,
        video_format="short_9_16",
        template_type="pz_3d_isometric",
    )
    assert len(calls) == 2
    assert report["status"] == "corrigido"
    assert report["frozen_count"] == 2
    assert report["fixed_from_scene"] == 3
    assert len(fixed["scenes"]) == 4
    # Cenas 1 e 2 congeladas intactas
    assert fixed["scenes"][0]["headline"] == "NOITE 1"
    assert fixed["scenes"][1]["headline"] == "CORTINAS"
    assert fixed["scenes"][2]["headline"] == "ÁGUA"
    assert fixed["scenes"][3]["headline"] == "FUGA"


def test_3_tts_scene_checkpoint_and_resume_skips_completed_scenes(isolated_env):
    ch_id = storage.create_channel(nome="Canal Resume TTS", aprovacao_manual=1)
    manual_script = {
        "title": "Teste Retomada 4 Cenas",
        "scenes": [
            {"id": "cena_1", "narration": "Primeira cena salva no checkpoint inicial.", "headline": "C1"},
            {"id": "cena_2", "narration": "Segunda cena também salva antes do erro.", "headline": "C2"},
            {"id": "cena_3", "narration": "Terceira cena onde simulamos falha temporária.", "headline": "C3"},
            {"id": "cena_4", "narration": "Quarta cena final concluída na retomada.", "headline": "C4"},
        ],
    }

    synth_calls = []
    fail_once = {"triggered": False}

    def fake_synth(text, out_mp3, voice, rate):
        synth_calls.append(text)
        if "Terceira cena" in text and not fail_once["triggered"]:
            fail_once["triggered"] = True
            raise RuntimeError("Falha simulada na cena 3")
        with open(out_mp3, "wb") as f:
            f.write(b"ID3VALIDAUDIO" * 16)
        return [{"word": w, "start_sec": i * 0.2, "end_sec": (i + 1) * 0.2} for i, w in enumerate(text.split())]

    def fake_concat(ffmpeg, paths, out_mp3):
        with open(out_mp3, "wb") as f:
            f.write(b"ID3CONCAT" * 16)
        return out_mp3

    def fake_mix(narration_mp3, output_mp3, bgm_path=None, duration_sec=None):
        with open(output_mp3, "wb") as f:
            f.write(b"ID3MIXED" * 16)
        return {"audio_path": output_mp3, "bgm_used": "", "normalized_lufs": -14, "duration_sec": 6.4}

    def fake_render(**kwargs):
        job_dir = kwargs["job_dir"]
        mp4 = os.path.join(job_dir, "video.mp4")
        thumb = os.path.join(job_dir, "thumbnail.jpg")
        with open(mp4, "wb") as f:
            f.write(b"FAKE_MP4" * 64)
        with open(thumb, "wb") as f:
            f.write(b"\xff\xd8\xff\xe0" + b"0" * 64)
        return {
            "output_mp4": mp4,
            "previews": [],
            "thumbnail_path": thumb,
            "cover_vertical_path": "",
            "props_json_path": os.path.join(job_dir, "props.json"),
            "gl_renderer": "angle",
            "duration_in_frames": 192,
            "fps": 30,
            "aspect_ratio": "16:9",
            "video_format": "long_16_9",
            "visual_preset": "cyber_dark_tech",
            "sfx_events_count": 0,
            "sfx_events": [],
        }

    # Na 1ª execução, force falha nas 3 tentativas da cena 3 para parar em status="erro"
    fail_count_c3 = {"n": 0}

    def fake_synth_fail_all_retries_first_run(text, out_mp3, voice, rate):
        synth_calls.append(text)
        if "Terceira cena" in text and fail_count_c3["n"] < 3:
            fail_count_c3["n"] += 1
            raise RuntimeError("Falha persistente simulada na cena 3")
        with open(out_mp3, "wb") as f:
            f.write(b"ID3VALIDAUDIO" * 16)
        return [{"word": w, "start_sec": i * 0.2, "end_sec": (i + 1) * 0.2} for i, w in enumerate(text.split())]

    with (
        patch.object(tts_engine, "localizar_ferramentas", return_value=("ffmpeg", "ffprobe")),
        patch.object(tts_engine, "_synthesize_single_scene", side_effect=fake_synth_fail_all_retries_first_run),
        patch.object(tts_engine, "probe_audio_duration", return_value=1.6),
        patch.object(tts_engine, "concat_audio_files", side_effect=fake_concat),
        patch.object(pipeline, "mix_and_normalize_audio", side_effect=fake_mix),
        patch.object(pipeline, "render_video_with_remotion", side_effect=fake_render),
    ):
        job_id = pipeline.start_video_production(
            channel_id=ch_id,
            tema="Teste Retomada 4 Cenas",
            roteiro_manual=manual_script,
            sync=True,
        )
        job_after_fail = storage.enrich_video_job(storage.get_video_job(job_id))
        assert job_after_fail["status"] == "erro"
        job_dir = job_after_fail["checkpoint"]["job_dir"]
        cp = checkpoints.load_checkpoint(job_dir)
        assert cp["tts_scenes"]["0"]["status"] == "done"
        assert cp["tts_scenes"]["1"]["status"] == "done"
        assert cp["tts_scenes"]["2"]["status"] == "error"

        # Zera o contador e retoma — cenas 1 e 2 NÃO devem ser sintetizadas novamente!
        synth_calls.clear()
        pipeline.resume_video_production(job_id, sync=True)
        assert len(synth_calls) == 2
        assert all("Primeira cena" not in t and "Segunda cena" not in t for t in synth_calls)
        assert any("Terceira cena" in t for t in synth_calls)
        assert any("Quarta cena" in t for t in synth_calls)

        job_final = storage.enrich_video_job(storage.get_video_job(job_id))
        assert job_final["status"] == "aguardando_aprovacao"
        assert job_final["job_meta"]["reused_tts_scenes"] == [0, 1]


def test_4_tts_audio_hallucination_guard_retries_anomalous_scene(isolated_env):
    scenes = [{"id": "c1", "narration": "Frase curta de cinco palavras."}]
    durations = iter([28.5, 2.1, 2.1])  # 1ª tentativa absurda (28.5s), 2ª sã (2.1s), final concat 2.1s
    attempts = []

    def fake_synth(text, out_mp3, voice, rate):
        attempts.append(text)
        with open(out_mp3, "wb") as f:
            f.write(b"ID3AUDIO" * 16)
        return []

    def fake_concat(ffmpeg, paths, out_mp3):
        with open(out_mp3, "wb") as f:
            f.write(b"ID3CONCAT" * 16)
        return out_mp3

    work = str(isolated_env["tmp_path"] / "tts_guard_work")
    with (
        patch.object(tts_engine, "localizar_ferramentas", return_value=("ffmpeg", "ffprobe")),
        patch.object(tts_engine, "_synthesize_single_scene", side_effect=fake_synth),
        patch.object(tts_engine, "probe_audio_duration", side_effect=lambda *a, **k: next(durations)),
        patch.object(tts_engine, "concat_audio_files", side_effect=fake_concat),
    ):
        res = tts_engine.synthesize_script_audio(scenes, work, checkpoint_dir=work)

    assert len(attempts) == 2
    assert any("Duração anômala" in w for w in res["audio_warnings"])
    assert res["total_duration_sec"] == pytest.approx(2.1 + tts_engine.LEAD_IN_SILENCE_SEC, abs=0.05)


def test_5_edit_script_preserves_unchanged_scene_audio_cache(isolated_env):
    ch_id = storage.create_channel(nome="Canal Edit Cache", aprovacao_manual=1)
    ch = storage.get_channel(ch_id, enriched=True)
    job_id = "vid_edit_cache_p6"
    job_dir = remotion_renderer.get_job_render_dir(ch["slug"], job_id)
    os.makedirs(os.path.join(job_dir, "audio"), exist_ok=True)

    scenes = [
        {"id": "cena_1", "narration": "Cena um original intacta.", "headline": "C1"},
        {"id": "cena_2", "narration": "Cena dois original intacta.", "headline": "C2"},
        {"id": "cena_3", "narration": "Cena três que será editada.", "headline": "C3"},
    ]
    provider, vcfg = pipeline._build_voice_hash_cfg(ch)
    cp = checkpoints.default_checkpoint()
    for i, sc in enumerate(scenes):
        apath = os.path.join(job_dir, "audio", f"scene_{i + 1:02d}.mp3")
        with open(apath, "wb") as f:
            f.write(b"ID3CACHED" * 10)
        cp["tts_scenes"][str(i)] = {
            "text_hash": checkpoints.compute_scene_hash(sc["narration"], provider, vcfg),
            "audio_path": apath,
            "duration_sec": 1.5,
            "status": "done",
        }
    checkpoints.save_checkpoint(job_dir, cp)
    storage.create_video_job(
        job_id,
        ch_id,
        tipo="dna_2d",
        status="revisao_roteiro",
        roteiro_json={"title": "Edit", "scenes": scenes},
        checkpoint_json={"job_dir": job_dir, "job_meta_path": os.path.join(job_dir, "job_meta.json")},
    )

    edited = {
        "title": "Edit",
        "scenes": [
            scenes[0],
            scenes[1],
            {"id": "cena_3", "narration": "Cena três agora com texto totalmente novo!", "headline": "C3 EDITADA"},
        ],
    }
    h_post = _FakeHandler(
        body=json.dumps({"script": edited}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    assert routes.handle_video_factory_request(h_post, "POST", f"/api/video-factory/jobs/{job_id}/script", {}) is True
    assert h_post.status == 200
    assert h_post.json_body["reconcile"]["preserved"] == [0, 1]
    assert h_post.json_body["reconcile"]["invalidated"] == [2]

    cp_after = checkpoints.load_checkpoint(job_dir)
    assert "0" in cp_after["tts_scenes"] and "1" in cp_after["tts_scenes"]
    assert "2" not in cp_after["tts_scenes"]


def test_6_pause_after_script_and_resume_route(isolated_env):
    ch_id = storage.create_channel(nome="Canal Pausa Roteiro", aprovacao_manual=1)

    with (
        patch.object(tts_engine, "_synthesize_single_scene") as mock_tts,
        patch.object(pipeline, "render_video_with_remotion") as mock_render,
    ):
        job_id = pipeline.start_video_production(
            channel_id=ch_id,
            tema="Pausa Antes da Voz",
            modo_teste_rapido=True,
            pause_after_script=True,
            sync=True,
        )
        # TTS e Remotion NÃO podem ter sido chamados durante a pausa
        mock_tts.assert_not_called()
        mock_render.assert_not_called()

    paused_job = storage.enrich_video_job(storage.get_video_job(job_id))
    assert paused_job["status"] == "revisao_roteiro"
    assert paused_job["progresso"] == 20.0
    assert paused_job["checkpoint_summary"]["script"] == "paused_for_review"

    # Verifica GET /checkpoint
    h_cp = _FakeHandler()
    assert routes.handle_video_factory_request(h_cp, "GET", f"/api/video-factory/jobs/{job_id}/checkpoint", {}) is True
    assert h_cp.status == 200
    assert len(h_cp.json_body["scenes"]) >= 2

    # Retoma e conclui com mocks leves
    def fake_synth(text, out_mp3, voice, rate):
        with open(out_mp3, "wb") as f:
            f.write(b"ID3OK" * 16)
        return []

    def fake_concat(ffmpeg, paths, out_mp3):
        with open(out_mp3, "wb") as f:
            f.write(b"ID3ALL" * 16)
        return out_mp3

    def fake_mix(narration_mp3, output_mp3, bgm_path=None, duration_sec=None):
        with open(output_mp3, "wb") as f:
            f.write(b"ID3MIX" * 16)
        return {"audio_path": output_mp3, "bgm_used": "", "normalized_lufs": -14, "duration_sec": 3.2}

    def fake_render(**kwargs):
        job_dir = kwargs["job_dir"]
        mp4 = os.path.join(job_dir, "video.mp4")
        thumb = os.path.join(job_dir, "thumbnail.jpg")
        with open(mp4, "wb") as f:
            f.write(b"MP4DATA" * 64)
        with open(thumb, "wb") as f:
            f.write(b"\xff\xd8\xff\xe0" + b"0" * 64)
        return {
            "output_mp4": mp4,
            "previews": [],
            "thumbnail_path": thumb,
            "cover_vertical_path": "",
            "props_json_path": os.path.join(job_dir, "props.json"),
            "gl_renderer": "angle",
            "duration_in_frames": 96,
            "fps": 30,
            "aspect_ratio": "16:9",
            "video_format": "long_16_9",
            "visual_preset": "cyber_dark_tech",
            "sfx_events_count": 0,
            "sfx_events": [],
        }

    with (
        patch.object(tts_engine, "localizar_ferramentas", return_value=("ffmpeg", "ffprobe")),
        patch.object(tts_engine, "_synthesize_single_scene", side_effect=fake_synth),
        patch.object(tts_engine, "probe_audio_duration", return_value=1.6),
        patch.object(tts_engine, "concat_audio_files", side_effect=fake_concat),
        patch.object(pipeline, "mix_and_normalize_audio", side_effect=fake_mix),
        patch.object(pipeline, "render_video_with_remotion", side_effect=fake_render),
    ):
        pipeline.resume_video_production(job_id, sync=True)

    done_job = storage.enrich_video_job(storage.get_video_job(job_id))
    assert done_job["status"] == "aguardando_aprovacao"
    assert done_job["checkpoint_summary"]["script"] == "done"
    assert done_job["checkpoint_summary"]["render"] == "done"


def test_7_retry_failed_platforms_skips_already_published(isolated_env):
    ch_id = storage.create_channel(nome="Canal Retry Redes")
    ch = storage.get_channel(ch_id, enriched=True)
    social_publishers.save_social_accounts(
        ch_id,
        {
            "instagram": {
                "enabled": True,
                "ig_user_id": "17841400001",
                "access_token": "TOK_IG",
                "public_media_base_url": "https://cdn.exemplo.com",
            },
            "tiktok": {
                "enabled": True,
                "access_token": "TOK_TT",
                "post_mode": "inbox_draft",
            },
        },
    )

    job_id = "vid_retry_net_p6"
    job_dir = remotion_renderer.get_job_render_dir(ch["slug"], job_id)
    mp4 = os.path.join(job_dir, "video.mp4")
    with open(mp4, "wb") as f:
        f.write(b"\x00\x00\x00\x20ftypmp42" + b"0" * 512)
    meta_path = os.path.join(job_dir, "job_meta.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "video_format": "short_9_16",
                "aspect_ratio": "9:16",
                "yt_title": "Retry Teste",
                "publish_targets": ["instagram", "tiktok"],
                "publish_results": {
                    "instagram": {"platform": "instagram", "status": "publicado", "external_id": "ig_999"},
                    "tiktok": {"platform": "tiktok", "status": "erro", "error": "Timeout temporário"},
                },
            },
            f,
        )
    storage.create_video_job(
        job_id,
        ch_id,
        tipo="kinetic_shorts",
        status="publicado",
        caminho_mp4=mp4,
        checkpoint_json={"job_dir": job_dir, "job_meta_path": meta_path, "video_format": "short_9_16"},
    )

    with patch.object(social_publishers, "publish_instagram_reel") as mock_ig:
        h_retry = _FakeHandler(
            body=json.dumps({"dry_run": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        assert routes.handle_video_factory_request(
            h_retry, "POST", f"/api/video-factory/jobs/{job_id}/retry-failed-platforms", {}
        ) is True
        assert h_retry.status == 200
        # Instagram já publicado NÃO pode ser chamado novamente
        mock_ig.assert_not_called()
        assert h_retry.json_body["skipped_completed"] == ["instagram"]
        assert h_retry.json_body["retried_targets"] == ["tiktok"]
        assert h_retry.json_body["results"]["tiktok"]["status"] == "simulado"
        assert h_retry.json_body["publish_results"]["instagram"]["status"] == "publicado"


def test_8_auto_resume_recovers_transient_failure_automatically(isolated_env, monkeypatch):
    import time

    monkeypatch.setenv("VF_AUTO_RESUME_ENABLED", "1")
    monkeypatch.setenv("VF_AUTO_RESUME_MAX_RETRIES", "3")
    monkeypatch.setenv("VF_AUTO_RESUME_BACKOFF_SEC", "0.05,0.05,0.05")

    ch_id = storage.create_channel(nome="Canal AutoResume", aprovacao_manual=1)
    manual_script = {
        "title": "Auto Retomada Real",
        "scenes": [
            {"id": "cena_1", "narration": "Cena um salva antes da queda.", "headline": "C1"},
            {"id": "cena_2", "narration": "Cena dois salva antes da queda.", "headline": "C2"},
            {"id": "cena_3", "narration": "Cena três sofre falha transitória e volta sozinha.", "headline": "C3"},
        ],
    }

    synth_calls = []
    fail_budget = {"c3_fails": 3}  # 1ª passagem falha na cena 3; auto-retomada sucede!

    def fake_synth(text, out_mp3, voice, rate):
        synth_calls.append(text)
        if "Cena três" in text and fail_budget["c3_fails"] > 0:
            fail_budget["c3_fails"] -= 1
            raise RuntimeError("Queda temporária simulada de rede")
        with open(out_mp3, "wb") as f:
            f.write(b"ID3AUTOOK" * 16)
        return [{"word": w, "start_sec": i * 0.2, "end_sec": (i + 1) * 0.2} for i, w in enumerate(text.split())]

    def fake_concat(ffmpeg, paths, out_mp3):
        with open(out_mp3, "wb") as f:
            f.write(b"ID3CONCAT" * 16)
        return out_mp3

    def fake_mix(narration_mp3, output_mp3, bgm_path=None, duration_sec=None):
        with open(output_mp3, "wb") as f:
            f.write(b"ID3MIX" * 16)
        return {"audio_path": output_mp3, "bgm_used": "", "normalized_lufs": -14, "duration_sec": 4.8}

    def fake_render(**kwargs):
        job_dir = kwargs["job_dir"]
        mp4 = os.path.join(job_dir, "video.mp4")
        thumb = os.path.join(job_dir, "thumbnail.jpg")
        with open(mp4, "wb") as f:
            f.write(b"MP4OK" * 64)
        with open(thumb, "wb") as f:
            f.write(b"\xff\xd8\xff\xe0" + b"0" * 64)
        return {
            "output_mp4": mp4,
            "previews": [],
            "thumbnail_path": thumb,
            "cover_vertical_path": "",
            "props_json_path": os.path.join(job_dir, "props.json"),
            "gl_renderer": "angle",
            "duration_in_frames": 144,
            "fps": 30,
            "aspect_ratio": "16:9",
            "video_format": "long_16_9",
            "visual_preset": "cyber_dark_tech",
            "sfx_events_count": 0,
            "sfx_events": [],
        }

    with (
        patch.object(tts_engine, "localizar_ferramentas", return_value=("ffmpeg", "ffprobe")),
        patch.object(tts_engine, "_synthesize_single_scene", side_effect=fake_synth),
        patch.object(tts_engine, "probe_audio_duration", return_value=1.6),
        patch.object(tts_engine, "concat_audio_files", side_effect=fake_concat),
        patch.object(pipeline, "mix_and_normalize_audio", side_effect=fake_mix),
        patch.object(pipeline, "render_video_with_remotion", side_effect=fake_render),
    ):
        job_id = pipeline.start_video_production(
            channel_id=ch_id,
            tema="Auto Retomada Real",
            roteiro_manual=manual_script,
            sync=False,
            auto_resume=True,
        )
        # Sem nenhum clique manual: aguarda o timer retomar sozinho e concluir!
        deadline = time.time() + 10.0
        final_job = None
        while time.time() < deadline:
            final_job = storage.enrich_video_job(storage.get_video_job(job_id))
            if final_job["status"] == "aguardando_aprovacao":
                break
            time.sleep(0.08)

        assert final_job is not None
        assert final_job["status"] == "aguardando_aprovacao"
        # Cenas 1 e 2 foram sintetizadas APENAS UMA VEZ (reaproveitadas na auto-retomada!)
        assert sum(1 for t in synth_calls if "Cena um" in t) == 1
        assert sum(1 for t in synth_calls if "Cena dois" in t) == 1
        assert final_job["job_meta"]["reused_tts_scenes"] == [0, 1]


def test_9_boot_recovery_auto_resumes_stuck_running_job_and_respects_review_pause(isolated_env, monkeypatch):
    monkeypatch.setenv("VF_AUTO_RESUME_ENABLED", "1")
    ch_id = storage.create_channel(nome="Canal Boot Recovery", aprovacao_manual=1)

    # Job B pausado intencionalmente em revisao_roteiro (NÃO deve ser atropelado!)
    job_paused = pipeline.start_video_production(
        channel_id=ch_id,
        tema="Pausado Intencionalmente",
        modo_teste_rapido=True,
        pause_after_script=True,
        sync=True,
    )

    # Job A simulando servidor que caiu enquanto status estava 'running'
    ch = storage.get_channel(ch_id, enriched=True)
    job_stuck = "vid_stuck_crash_p6"
    jdir = remotion_renderer.get_job_render_dir(ch["slug"], job_stuck)
    jmeta = os.path.join(jdir, "job_meta.json")
    with open(jmeta, "w", encoding="utf-8") as f:
        json.dump({"job_id": job_stuck, "tema": "Interrompido no Crash", "modo_teste_rapido": True, "template_type": "dna_2d"}, f)
    storage.create_video_job(
        job_stuck,
        ch_id,
        tipo="dna_2d",
        status="running",
        tema="Interrompido no Crash",
        checkpoint_json={"job_dir": jdir, "job_meta_path": jmeta, "modo_teste_rapido": True, "template_type": "dna_2d"},
    )

    def fake_synth(text, out_mp3, voice, rate):
        with open(out_mp3, "wb") as f:
            f.write(b"ID3BOOT" * 16)
        return []

    def fake_concat(ffmpeg, paths, out_mp3):
        with open(out_mp3, "wb") as f:
            f.write(b"ID3CONCAT" * 16)
        return out_mp3

    def fake_mix(narration_mp3, output_mp3, bgm_path=None, duration_sec=None):
        with open(output_mp3, "wb") as f:
            f.write(b"ID3MIX" * 16)
        return {"audio_path": output_mp3, "bgm_used": "", "normalized_lufs": -14, "duration_sec": 3.2}

    def fake_render(**kwargs):
        job_dir = kwargs["job_dir"]
        mp4 = os.path.join(job_dir, "video.mp4")
        thumb = os.path.join(job_dir, "thumbnail.jpg")
        with open(mp4, "wb") as f:
            f.write(b"MP4OK" * 64)
        with open(thumb, "wb") as f:
            f.write(b"\xff\xd8\xff\xe0" + b"0" * 64)
        return {
            "output_mp4": mp4,
            "previews": [],
            "thumbnail_path": thumb,
            "cover_vertical_path": "",
            "props_json_path": os.path.join(job_dir, "props.json"),
            "gl_renderer": "angle",
            "duration_in_frames": 96,
            "fps": 30,
            "aspect_ratio": "16:9",
            "video_format": "long_16_9",
            "visual_preset": "cyber_dark_tech",
            "sfx_events_count": 0,
            "sfx_events": [],
        }

    with (
        patch.object(tts_engine, "localizar_ferramentas", return_value=("ffmpeg", "ffprobe")),
        patch.object(tts_engine, "_synthesize_single_scene", side_effect=fake_synth),
        patch.object(tts_engine, "probe_audio_duration", return_value=1.6),
        patch.object(tts_engine, "concat_audio_files", side_effect=fake_concat),
        patch.object(pipeline, "mix_and_normalize_audio", side_effect=fake_mix),
        patch.object(pipeline, "render_video_with_remotion", side_effect=fake_render),
    ):
        rec = pipeline.recover_and_auto_resume_vf_jobs(include_stuck_running=True, sync=True)

    assert job_stuck in rec["resumed"]
    assert job_paused not in rec["resumed"]
    assert storage.get_video_job(job_stuck)["status"] == "aguardando_aprovacao"
    assert storage.get_video_job(job_paused)["status"] == "revisao_roteiro"


def test_10_auto_resume_stops_at_max_retries_no_infinite_loop(isolated_env, monkeypatch):
    import time

    monkeypatch.setenv("VF_AUTO_RESUME_ENABLED", "1")
    monkeypatch.setenv("VF_AUTO_RESUME_MAX_RETRIES", "2")
    monkeypatch.setenv("VF_AUTO_RESUME_BACKOFF_SEC", "0.03,0.03")

    ch_id = storage.create_channel(nome="Canal MaxRetries", aprovacao_manual=1)

    with (
        patch.object(tts_engine, "localizar_ferramentas", return_value=("ffmpeg", "ffprobe")),
        patch.object(tts_engine, "_synthesize_single_scene", side_effect=RuntimeError("Erro permanente simulado")),
    ):
        job_id = pipeline.start_video_production(
            channel_id=ch_id,
            tema="Falha Permanente",
            modo_teste_rapido=True,
            sync=False,
            auto_resume=True,
        )
        deadline = time.time() + 10.0
        final_job = None
        while time.time() < deadline:
            final_job = storage.enrich_video_job(storage.get_video_job(job_id))
            if final_job["status"] == "erro":
                break
            time.sleep(0.05)

    assert final_job is not None
    assert final_job["status"] == "erro"
    assert int(final_job["job_meta"].get("auto_resume_attempts", 0)) == 2
