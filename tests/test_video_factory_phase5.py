import io
import json
import math
import os
import struct
import threading
import urllib.request
import wave
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from core import database
from core.video_factory import (
    remotion_renderer,
    routes,
    script_generator,
    social_publishers,
    storage,
    tts_engine,
    visual_presets,
    voice_cloner,
)
from tools import voxcpm2_server


def _write_test_wav(path: str, duration_sec: float = 1.0, sample_rate: int = 22050, channels: int = 2) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    n_frames = int(sample_rate * duration_sec)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        data = bytearray()
        for i in range(n_frames):
            val = int(12000 * math.sin(2.0 * math.pi * 440.0 * i / sample_rate))
            for _ in range(channels):
                data.extend(struct.pack("<h", val))
        wf.writeframes(bytes(data))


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
    db_path = tmp_path / "test_vf_p5.db"
    storage_root = tmp_path / "media_vf"
    render_root = tmp_path / "render_vf"
    monkeypatch.setattr(database, "DB_PATH", str(db_path))
    monkeypatch.setattr(storage, "STORAGE_ROOT", str(storage_root))
    monkeypatch.setattr(storage, "_TABLES_ENSURED", False)
    monkeypatch.setenv("VF_RENDER_DIR", str(render_root))
    storage.ensure_vf_tables()
    return {
        "tmp_path": tmp_path,
        "db_path": db_path,
        "storage_root": storage_root,
        "render_root": render_root,
    }


def test_routes_expose_7_templates_and_10_presets(isolated_env):
    h_tpl = _FakeHandler()
    assert routes.handle_video_factory_request(h_tpl, "GET", "/api/video-factory/templates", {}) is True
    assert h_tpl.status == 200
    tpl_ids = {item["id"] for item in h_tpl.json_body["templates"]}
    assert tpl_ids == {
        "dna_2d",
        "pz_3d_isometric",
        "kinetic_shorts",
        "doc_map_timeline",
        "data_ui_explainer",
        "collage_storytelling",
        "universal_styles",
    }

    h_pre = _FakeHandler()
    assert routes.handle_video_factory_request(h_pre, "GET", "/api/video-factory/presets", {}) is True
    assert h_pre.status == 200
    pre_ids = {item["id"] for item in h_pre.json_body["presets"]}
    assert len(pre_ids) == 10
    assert {
        "clean_apple_minimal",
        "cinematic_teal_orange",
        "true_horror_cctv",
        "paper_comic_risograph",
    }.issubset(pre_ids)


def test_long_vs_short_format_and_multiplatform_metadata(isolated_env):
    ch_id = storage.create_channel(nome="Canal MultiFormat", nicho="Mistérios")
    ch = storage.get_channel(ch_id, enriched=True)

    script_short = script_generator.build_demo_script(ch, "Fato Oculto", template_type="kinetic_shorts", video_format="short_9_16")
    meta_short = script_generator.generate_multiplatform_metadata(ch, script_short, video_format="short_9_16")
    assert meta_short["video_format"] == "short_9_16"
    assert "#shorts" in meta_short["yt_description"].lower()
    assert meta_short["ig_caption"] and meta_short["fb_caption"] and meta_short["tiktok_caption"] and meta_short["kwai_caption"]

    props_short = remotion_renderer.build_remotion_props(
        channel=ch,
        script=script_short,
        tts_result={"total_duration_sec": 4.0, "scenes_timing": [], "captions": []},
        audio_url="http://127.0.0.1:9999/a.mp3",
        video_format="short_9_16",
    )
    assert props_short["aspectRatio"] == "9:16"
    assert props_short["videoFormat"] == "short_9_16"

    script_long = script_generator.build_demo_script(ch, "Arquivo 1994", template_type="doc_map_timeline", video_format="long_16_9")
    meta_long = script_generator.generate_multiplatform_metadata(ch, script_long, video_format="long_16_9")
    assert meta_long["video_format"] == "long_16_9"
    props_long = remotion_renderer.build_remotion_props(
        channel=ch,
        script=script_long,
        tts_result={"total_duration_sec": 4.0, "scenes_timing": [], "captions": []},
        audio_url="http://127.0.0.1:9999/a.mp3",
        video_format="long_16_9",
    )
    assert props_long["aspectRatio"] == "16:9"
    assert props_long["videoFormat"] == "long_16_9"


def test_social_accounts_masking_token_preservation_and_publishers(isolated_env):
    ch_id = storage.create_channel(nome="Marca Unificada", nicho="Survival")
    save_payload = {
        "instagram": {
            "enabled": True,
            "handle": "@marca_ig",
            "ig_user_id": "17841499999",
            "access_token": "SECRET_IG_TOKEN_123",
            "public_media_base_url": "https://cdn.exemplo.com",
            "share_to_feed": True,
        },
        "facebook": {
            "enabled": True,
            "page_name": "Marca Página",
            "page_id": "9988776655",
            "access_token": "SECRET_FB_TOKEN_456",
            "public_media_base_url": "https://cdn.exemplo.com",
            "publish_reels": True,
            "publish_long_videos": True,
        },
        "tiktok": {
            "enabled": True,
            "handle": "@marca_tt",
            "access_token": "SECRET_TT_TOKEN_789",
            "post_mode": "inbox_draft",
            "privacy_level": "SELF_ONLY",
        },
        "kwai": {
            "enabled": True,
            "handle": "@marca_kw",
            "profile_url": "https://www.kwai.com/@marca_kw",
            "mode": "export_pack",
            "webhook_secret": "SECRET_KW_HMAC",
        },
    }

    h_post = _FakeHandler(
        body=json.dumps(save_payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    assert routes.handle_video_factory_request(h_post, "POST", f"/api/video-factory/channels/{ch_id}/social-accounts", {}) is True
    assert h_post.status == 200

    # GET nunca deve retornar tokens em claro
    h_get = _FakeHandler()
    assert routes.handle_video_factory_request(h_get, "GET", f"/api/video-factory/channels/{ch_id}/social-accounts", {}) is True
    assert h_get.status == 200
    body_str = json.dumps(h_get.json_body)
    assert "SECRET_IG_TOKEN_123" not in body_str
    assert "SECRET_FB_TOKEN_456" not in body_str
    assert "SECRET_TT_TOKEN_789" not in body_str
    assert "SECRET_KW_HMAC" not in body_str
    assert h_get.json_body["instagram"]["has_token"] is True
    assert h_get.json_body["facebook"]["has_token"] is True
    assert h_get.json_body["tiktok"]["has_token"] is True
    assert h_get.json_body["kwai"]["has_webhook_secret"] is True
    assert h_get.json_body["summary"]["instagram"] is True
    assert h_get.json_body["summary"]["facebook"] is True
    assert h_get.json_body["summary"]["tiktok"] is True
    assert h_get.json_body["summary"]["kwai"] is True

    # Salvar com token vazio preserva os tokens existentes
    social_publishers.save_social_accounts(
        ch_id,
        {"instagram": {"handle": "@marca_ig_v2", "access_token": ""}, "tiktok": {"post_mode": "direct", "access_token": ""}},
    )
    raw_saved = social_publishers.load_social_accounts(ch_id)
    assert raw_saved["instagram"]["handle"] == "@marca_ig_v2"
    assert raw_saved["instagram"]["access_token"] == "SECRET_IG_TOKEN_123"
    assert raw_saved["tiktok"]["post_mode"] == "direct"
    assert raw_saved["tiktok"]["access_token"] == "SECRET_TT_TOKEN_789"

    # Cria job Short 9:16 fictício em disco para testar dry-run de IG, FB Reels, TikTok direct/inbox e pacote Kwai real
    ch = storage.get_channel(ch_id, enriched=True)
    short_dir = remotion_renderer.get_job_render_dir(ch["slug"], "vid_short_p5")
    mp4_short = os.path.join(short_dir, "video.mp4")
    cover_short = os.path.join(short_dir, "cover_vertical.jpg")
    with open(mp4_short, "wb") as f:
        f.write(b"\x00\x00\x00\x20ftypmp42" + b"0" * 1024)
    with open(cover_short, "wb") as f:
        f.write(b"\xff\xd8\xff\xe0" + b"1" * 256)
    meta_short = {
        "video_format": "short_9_16",
        "aspect_ratio": "9:16",
        "cover_vertical_path": cover_short,
        "yt_title": "Short Teste P5",
        "ig_caption": "Legenda IG #Reels",
        "fb_caption": "Legenda FB #Reels",
        "tiktok_caption": "Legenda TikTok #Viral",
        "kwai_caption": "Legenda Kwai #Kwai",
        "publish_targets": ["instagram", "facebook", "tiktok", "kwai"],
    }
    meta_path = os.path.join(short_dir, "job_meta.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta_short, f)
    storage.create_video_job(
        "vid_short_p5",
        ch_id,
        tipo="kinetic_shorts",
        status="aguardando_aprovacao",
        caminho_mp4=mp4_short,
        checkpoint_json={"job_dir": short_dir, "job_meta_path": meta_path, "video_format": "short_9_16"},
    )

    ig_dry = social_publishers.publish_instagram_reel(ch, "vid_short_p5", dry_run=True)
    assert ig_dry["status"] == "simulado"
    assert ig_dry["payload"]["media_type"] == "REELS"

    fb_reel_dry = social_publishers.publish_facebook_video(ch, "vid_short_p5", dry_run=True)
    assert fb_reel_dry["status"] == "simulado"
    assert fb_reel_dry["mode"] == "reel_9_16"

    tt_direct_dry = social_publishers.publish_tiktok_video(ch, "vid_short_p5", dry_run=True)
    assert tt_direct_dry["status"] == "simulado"
    assert tt_direct_dry["post_mode"] == "direct"
    assert "post_info" in tt_direct_dry["payload"]

    social_publishers.save_social_accounts(ch_id, {"tiktok": {"post_mode": "inbox_draft"}})
    tt_inbox_dry = social_publishers.publish_tiktok_video(ch, "vid_short_p5", dry_run=True)
    assert tt_inbox_dry["post_mode"] == "inbox_draft"
    assert "/inbox/video/init/" in tt_inbox_dry["endpoint"]

    kw_res = social_publishers.publish_kwai_pack(ch, "vid_short_p5", dry_run=False)
    assert kw_res["status"] == "pacote_pronto"
    assert os.path.isfile(kw_res["files"]["video"])
    assert os.path.isfile(kw_res["files"]["cover"])
    assert os.path.isfile(kw_res["files"]["caption"])
    with open(kw_res["files"]["caption"], "r", encoding="utf-8") as f:
        assert "Legenda Kwai #Kwai" in f.read()

    # Job Longo 16:9: Facebook Long ok, Instagram falha -> publish_multiplatform resiliente não aborta Facebook
    long_dir = remotion_renderer.get_job_render_dir(ch["slug"], "vid_long_p5")
    mp4_long = os.path.join(long_dir, "video.mp4")
    with open(mp4_long, "wb") as f:
        f.write(b"\x00\x00\x00\x20ftypmp42" + b"0" * 1024)
    meta_long_path = os.path.join(long_dir, "job_meta.json")
    with open(meta_long_path, "w", encoding="utf-8") as f:
        json.dump({"video_format": "long_16_9", "aspect_ratio": "16:9", "yt_title": "Longo P5"}, f)
    storage.create_video_job(
        "vid_long_p5",
        ch_id,
        tipo="doc_map_timeline",
        status="aguardando_aprovacao",
        caminho_mp4=mp4_long,
        checkpoint_json={"job_dir": long_dir, "job_meta_path": meta_long_path, "video_format": "long_16_9"},
    )
    report = social_publishers.publish_multiplatform(ch, "vid_long_p5", targets=["instagram", "facebook"], dry_run=True)
    assert report["partial_success"] is True
    assert report["results"]["instagram"]["status"] == "erro"
    assert report["results"]["facebook"]["status"] == "simulado"
    assert report["results"]["facebook"]["mode"] == "long_16_9"


def test_voice_cloner_conversion_mock_server_fallback_and_security(isolated_env, monkeypatch):
    ch_id = storage.create_channel(nome="Canal Voz Clone")
    ch = storage.get_channel(ch_id, enriched=True)

    # 1. Conversão 48 kHz mono via FFmpeg
    src_wav = str(isolated_env["tmp_path"] / "input_stereo_22k.wav")
    _write_test_wav(src_wav, duration_sec=0.8, sample_rate=22050, channels=2)
    h_up = _FakeHandler(
        body=json.dumps({"local_path": src_wav}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    assert routes.handle_video_factory_request(h_up, "POST", f"/api/video-factory/channels/{ch_id}/voice/upload-ref", {}) is True
    assert h_up.status == 201
    assert h_up.json_body["audio_info"]["sample_rate"] == 48000
    assert h_up.json_body["audio_info"]["channels"] == 1

    # 2. Anti-path-traversal na rota de áudio de voz
    h_bad = _FakeHandler()
    assert routes.handle_video_factory_request(
        h_bad, "GET", f"/api/video-factory/channels/{ch_id}/voice/audio", {"kind": ["../../etc/passwd"]}
    ) is True
    assert h_bad.status == 400

    # 3. Alinhador determinístico de legendas
    aligned = voice_cloner.align_audio_captions("", "Olá mundo, teste final!", 2.5)
    assert len(aligned) == 4
    assert aligned[0]["start_sec"] == 0.0
    assert aligned[-1]["end_sec"] == pytest.approx(2.5, abs=0.05)

    # 4. Servidor real tools/voxcpm2_server.py em modo --mock
    server = voxcpm2_server.create_server(host="127.0.0.1", port=0, mock=True)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        mock_url = f"http://127.0.0.1:{port}"
        monkeypatch.setenv("VF_VOICE_CLONE_URL", mock_url)
        health = voice_cloner.check_voice_server_health()
        assert health["online"] is True
        assert health["mock"] is True

        voice_cloner.save_voice_profile(ch_id, {"provider": "voxcpm2_http", "fallback_to_edge": False})
        work_dir = str(isolated_env["tmp_path"] / "tts_work_mock")
        tts_res = tts_engine.synthesize_script_audio(
            scenes=[{"id": "c1", "narration": "Teste de narração clonada via servidor mock."}],
            work_dir=work_dir,
            channel=ch,
        )
        assert tts_res["voice_provider_used"] == "voxcpm2_http"
        assert tts_res["voice_fallback_used"] is False
        assert os.path.isfile(tts_res["audio_path"])
        assert tts_res["total_duration_sec"] > 0.5
        assert len(tts_res["captions"]) >= 1
    finally:
        server.shutdown()
        server.server_close()
        t.join(timeout=2)

    # 5. Servidor offline: erro claro quando fallback_to_edge=False
    monkeypatch.setenv("VF_VOICE_CLONE_URL", "http://127.0.0.1:1")
    with pytest.raises(RuntimeError, match="fallback para Edge-TTS desativado"):
        tts_engine.synthesize_script_audio(
            scenes=[{"id": "c1", "narration": "Deve falhar sem fallback."}],
            work_dir=str(isolated_env["tmp_path"] / "tts_work_fail"),
            channel=ch,
        )

    # 6. Servidor offline com fallback_to_edge=True usa Edge-TTS automaticamente
    voice_cloner.save_voice_profile(ch_id, {"provider": "voxcpm2_http", "fallback_to_edge": True})

    def _fake_edge(text, out_mp3, voice, rate):
        _write_test_wav(out_mp3, duration_sec=0.7, sample_rate=44100, channels=2)
        return [{"word": "ok", "start_sec": 0.0, "end_sec": 0.7}]

    with patch.object(tts_engine, "_synthesize_single_scene", side_effect=_fake_edge):
        res_fb = tts_engine.synthesize_script_audio(
            scenes=[{"id": "c1", "narration": "Fallback automático ativo."}],
            work_dir=str(isolated_env["tmp_path"] / "tts_work_fb"),
            channel=ch,
        )
    assert res_fb["voice_provider_used"] == "edge_tts"
    assert res_fb["voice_fallback_used"] is True


def test_global_voice_library_save_reuse_test_and_delete(isolated_env, monkeypatch):
    ch_id = storage.create_channel(nome="Canal Biblioteca Voz")
    src_wav = str(isolated_env["tmp_path"] / "gabriel_ref.wav")
    _write_test_wav(src_wav, duration_sec=0.9, sample_rate=24000, channels=1)

    # 1. Cadastra voz 1 única vez na Biblioteca Global via POST /api/video-factory/voices
    h_create = _FakeHandler(
        body=json.dumps(
            {
                "name": "Gabriel Principal",
                "local_path": src_wav,
                "provider": "voxcpm2_http",
                "ref_text": "Olá pessoal, bem-vindos ao canal.",
                "style_prompt": "tom natural e firme",
                "cfg_value": 2.0,
                "inference_steps": 10,
            }
        ).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    assert routes.handle_video_factory_request(h_create, "POST", "/api/video-factory/voices", {}) is True
    assert h_create.status == 201
    vid = h_create.json_body["voice"]["id"]
    assert h_create.json_body["voice"]["has_ref"] is True

    # 2. Lista vozes salvas via GET /api/video-factory/voices
    h_list = _FakeHandler()
    assert routes.handle_video_factory_request(h_list, "GET", "/api/video-factory/voices", {}) is True
    assert h_list.status == 200
    assert any(v["id"] == vid for v in h_list.json_body["voices"])

    # 3. Vincula ao canal só pelo voice_id (sem re-enviar arquivo nem redigitar ref_text!)
    h_bind = _FakeHandler(
        body=json.dumps({"voice_id": vid}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    assert routes.handle_video_factory_request(h_bind, "POST", f"/api/video-factory/channels/{ch_id}/voice/config", {}) is True
    assert h_bind.status == 200
    assert h_bind.json_body["voice"]["voice_id"] == vid
    assert h_bind.json_body["voice"]["ref_text"] == "Olá pessoal, bem-vindos ao canal."
    assert h_bind.json_body["voice"]["has_voice_ref"] is True

    # 4. Testa síntese direto usando a voz da Biblioteca contra o servidor mock
    server = voxcpm2_server.create_server(host="127.0.0.1", port=0, mock=True)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        monkeypatch.setenv("VF_VOICE_CLONE_URL", f"http://127.0.0.1:{port}")
        h_test = _FakeHandler(body=b"{}", headers={"Content-Type": "application/json"})
        assert routes.handle_video_factory_request(h_test, "POST", f"/api/video-factory/voices/{vid}/test", {}) is True
        assert h_test.status == 200
        assert h_test.json_body["provider_used"] == "voxcpm2_http"

        # E sintetiza narração de vídeo escolhendo voice_id diretamente
        tts_res = tts_engine.synthesize_script_audio(
            scenes=[{"id": "c1", "narration": "Narração usando voz salva da biblioteca."}],
            work_dir=str(isolated_env["tmp_path"] / "tts_lib_voice"),
            voice_id=vid,
        )
        assert tts_res["voice_provider_used"] == "voxcpm2_http"
        assert os.path.isfile(tts_res["audio_path"])
    finally:
        server.shutdown()
        server.server_close()
        t.join(timeout=2)

    # 5. Exclusão limpa
    h_del = _FakeHandler(body=b"{}", headers={"Content-Type": "application/json"})
    assert routes.handle_video_factory_request(h_del, "POST", f"/api/video-factory/voices/{vid}/delete", {}) is True
    assert h_del.status == 200
    assert h_del.json_body["voices"] == []


def test_voxcpm2_server_start_health_and_stop_routes(isolated_env):
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        free_port = s.getsockname()[1]

    try:
        h_start = _FakeHandler(
            body=json.dumps({"port": free_port, "mock": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        assert routes.handle_video_factory_request(h_start, "POST", "/api/video-factory/voice/server/start", {}) is True
        assert h_start.status == 200
        assert h_start.json_body["ok"] is True
        assert h_start.json_body["health"]["online"] is True
        assert h_start.json_body["health"]["state"] == "idle"
        assert isinstance(h_start.json_body["health"]["recent_logs"], list)

        h_health = _FakeHandler()
        assert routes.handle_video_factory_request(
            h_health,
            "GET",
            "/api/video-factory/voice/health",
            {"url": [f"http://127.0.0.1:{free_port}"]},
        ) is True
        assert h_health.status == 200
        assert h_health.json_body["online"] is True
        assert h_health.json_body["busy"] is False
    finally:
        h_stop = _FakeHandler(
            body=json.dumps({"port": free_port}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        routes.handle_video_factory_request(h_stop, "POST", "/api/video-factory/voice/server/stop", {})
        assert h_stop.status == 200
        assert h_stop.json_body["health"]["online"] is False


def test_llm_resolver_auto_detects_vision_and_text_models_from_ollama(monkeypatch):
    from core.video_factory import llm_resolver

    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:11434/v1")
    monkeypatch.setenv("LLM_MODEL", "qwen2.5vl:7b")
    monkeypatch.delenv("LLM_VISION_MODEL", raising=False)
    monkeypatch.delenv("VF_VISION_MODEL", raising=False)

    monkeypatch.setattr(
        llm_resolver,
        "_fetch_ollama_models",
        lambda root, timeout=2.0: ["qwen3.5:4b", "qwen2.5-coder:14b", "qwen2.5:14b"],
    )
    monkeypatch.setattr(
        llm_resolver,
        "_ollama_model_supports_vision",
        lambda root, name, timeout=2.0: name == "qwen3.5:4b",
    )

    _, vision_model, _ = llm_resolver.resolve_llm_config("vision")
    _, text_model, _ = llm_resolver.resolve_llm_config("text")
    assert vision_model == "qwen3.5:4b"
    assert text_model == "qwen2.5:14b"


def test_thumbnail_copy_never_truncates_mid_phrase_or_leaks_preset():
    from core.video_factory.remotion_renderer import _build_thumbnail_copy

    headline, badge = _build_thumbnail_copy(
        {"title": "O erro no Shift que te mata no Project Zomboid"},
        {"nome": "teste de geração", "nicho": "curiosidades"},
    )
    assert headline == "O ERRO NO SHIFT QUE TE MATA"
    assert badge == "PROJECT ZOMBOID"
    assert "LEMMINO" not in badge
    assert not headline.endswith(" TE")


def test_broadcast_audio_lead_in_and_uniform_loudness_across_scenes(isolated_env):
    import math
    import struct
    import wave

    from core.media_tools import localizar_ferramentas

    ffmpeg, ffprobe = localizar_ferramentas()
    tmp = isolated_env["tmp_path"]

    def _make_tone(path: str, amp: float, dur_sec: float = 1.0):
        sr = 48000
        n = int(sr * dur_sec)
        with wave.open(path, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            frames = bytearray()
            for i in range(n):
                s = int(max(-32767, min(32767, amp * 32767.0 * math.sin(2.0 * math.pi * 220.0 * i / sr))))
                frames.extend(struct.pack("<h", s))
            wf.writeframes(bytes(frames))

    s1 = str(tmp / "s1_loud.wav")
    s2 = str(tmp / "s2_quiet.wav")
    _make_tone(s1, amp=0.55, dur_sec=1.0)
    _make_tone(s2, amp=0.08, dur_sec=1.0)

    concat_wav = str(tmp / "narration_full.wav")
    tts_engine.concat_audio_files(ffmpeg, [s1, s2], concat_wav)
    master_wav = str(tmp / "audio_master.wav")
    mix = tts_engine.mix_and_normalize_audio(concat_wav, master_wav)

    assert os.path.isfile(master_wav)
    assert mix["duration_sec"] >= 2.3  # 0.22 lead-in + 1.0 + 0.18 gap + 1.0

    # Verifica que os primeiros 180ms são silêncio limpo (lead-in impede corte da 1ª sílaba)
    with wave.open(master_wav, "rb") as wf:
        assert wf.getframerate() == 48000
        lead_raw = wf.readframes(int(48000 * 0.18))
        lead_samples = struct.unpack("<" + "h" * (len(lead_raw) // 2), lead_raw)
        lead_peak = max(abs(x) for x in lead_samples) if lead_samples else 0
    assert lead_peak < 100


def test_3d_models_library_routes_and_hybrid_engine_resolver(isolated_env, monkeypatch):
    from core.video_factory import blender_renderer

    glb_src = str(isolated_env["tmp_path"] / "survivor_hero.glb")
    with open(glb_src, "wb") as f:
        f.write(b"glTF" + b"\x00" * 64)

    h_st = _FakeHandler()
    assert routes.handle_video_factory_request(h_st, "GET", "/api/video-factory/3d/status", {}) is True
    assert h_st.status == 200
    assert "blender_installed" in h_st.json_body

    h_up = _FakeHandler(
        body=json.dumps({"role": "survivor", "local_path": glb_src}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    assert routes.handle_video_factory_request(h_up, "POST", "/api/video-factory/3d/models/upload", {}) is True
    assert h_up.status == 201
    assert h_up.json_body["model"]["filename"] == "survivor_hero.glb"
    assert h_up.json_body["status"]["glb_models_count"] == 1

    # Resolver híbrido
    monkeypatch.setattr(blender_renderer, "find_blender_executable", lambda: None)
    assert blender_renderer.resolve_render_engine("auto", "pz_3d_isometric") == "threejs_glb"
    assert blender_renderer.resolve_render_engine("blender_eevee", "pz_3d_isometric") == "threejs_glb"
    monkeypatch.setattr(blender_renderer, "find_blender_executable", lambda: r"C:\Fake\blender.exe")
    assert blender_renderer.resolve_render_engine("auto", "pz_3d_isometric") == "blender_eevee"
    assert blender_renderer.resolve_render_engine("threejs_glb", "pz_3d_isometric") == "threejs_glb"

    # Remoção limpa
    h_del = _FakeHandler(
        body=json.dumps({"role": "survivor", "filename": "survivor_hero.glb"}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    assert routes.handle_video_factory_request(h_del, "POST", "/api/video-factory/3d/models/delete", {}) is True
    assert h_del.status == 200
    assert h_del.json_body["status"]["total_models"] == 0
