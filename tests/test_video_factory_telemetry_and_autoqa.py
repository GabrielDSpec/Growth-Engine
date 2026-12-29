"""Leitor de 100% dos quadros, auto-QA com no máximo um retry e DNA contínuo (sem rede e sem Blender)."""

import io
import json
import subprocess
import wave
from pathlib import Path
from unittest import mock

import cv2
import numpy as np
import pytest

from core.media_tools import localizar_ferramentas
from core.video_factory import blender_renderer as br
from core.video_factory import dna_continuous as dc
from core.video_factory import dna_extractor as dx
from core.video_factory import gemini_files as gf
from core.video_factory import video_qa_auditor as qa
from core.video_factory.dna_guard import refine_dna_payload, render_dna_markdown
from core.video_factory.script_generator import _format_dna_style_directive
from core.video_factory.video_telemetry import analyze_video, compact_telemetry

FPS = 24
W, H = 180, 320


def _texture(seed):
    rng = np.random.default_rng(seed)
    small = rng.integers(30, 225, (40, 24, 3), dtype=np.uint8)
    return cv2.resize(small, (W * 2, H * 2), interpolation=cv2.INTER_CUBIC)


def _crop(tex, dx=0.0, zoom=1.0):
    m = np.float32([[zoom, 0, W / 2 - zoom * (W + dx)], [0, zoom, H / 2 - zoom * H]])
    return cv2.warpAffine(tex, m, (W, H), borderMode=cv2.BORDER_REFLECT)


def _write(path, frames):
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    assert out.isOpened()
    for frame in frames:
        out.write(frame)
    out.release()
    return str(path)


def _pan(seconds, seed=1):
    tex = _texture(seed)
    return [_crop(tex, dx=i * 1.0) for i in range(int(seconds * FPS))]


def _cycle(seconds, period, seed=3):
    """Figura que percorre uma trajetória fechada e recomeça a cada `period` segundos."""
    base = _crop(_texture(seed))
    frames = []
    for i in range(int(seconds * FPS)):
        ang = 2 * np.pi * i / (period * FPS)
        frame = base.copy()
        cv2.circle(frame, (int(90 + 50 * np.cos(ang)), int(160 + 90 * np.sin(ang))), 40, (255, 255, 255), -1)
        frames.append(frame)
    return frames


BLACK = np.zeros((H, W, 3), np.uint8)


def _with_audio(video, out, seconds, bursts):
    rate = 16000
    pcm = np.zeros(int(seconds * rate), np.float32)
    for at in bursts:
        a = int(at * rate)
        pcm[a:a + rate // 5] = 0.6 * np.sin(2 * np.pi * 440 * np.arange(rate // 5) / rate)
    wav = Path(out).with_suffix(".wav")
    with wave.open(str(wav), "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(rate)
        fh.writeframes((pcm * 32767).astype(np.int16).tobytes())
    ffmpeg, _ = localizar_ferramentas()
    subprocess.run(
        [ffmpeg, "-y", "-v", "error", "-i", video, "-i", str(wav), "-c:v", "copy", "-c:a", "aac", str(out)],
        check=True, capture_output=True, timeout=60,
    )
    return str(out)


# ---------------------------------------------------------------------------
# (a) cortes, zoom e picos de áudio
# ---------------------------------------------------------------------------


def test_cuts_and_audio_spikes_are_measured_on_every_frame(tmp_path):
    frames = [f for seed in (1, 2, 3) for f in _pan(1.5, seed)]
    mute = _write(tmp_path / "mudo.mp4", frames)
    tel = analyze_video(_with_audio(mute, tmp_path / "som.mp4", 4.5, [1.5, 3.0]), transcript="uma frase com seis palavras aqui")
    assert tel["frames_analyzed"] == len(frames) == 108
    assert tel["cuts"]["total_cuts"] == 2
    assert tel["cuts"]["cut_timestamps_s"] == pytest.approx([1.5, 3.0], abs=0.05)
    assert tel["cuts"]["hook_cuts_0_3s"] == 2
    assert tel["cuts"]["avg_shot_len_s"] == pytest.approx(1.5, abs=0.02)
    assert tel["motion"]["dominant"] == "pan_track"
    audio = tel["audio"]
    assert audio["energy_spikes_s"] == pytest.approx([1.5, 3.0], abs=0.06)
    assert audio["av_sync_ratio"] == 1.0
    assert audio["silence_ratio"] > 0.8
    assert 1100 <= audio["max_silence_ms"] <= 1600
    assert audio["wpm_mean"] == pytest.approx(80.0, abs=1.0)


def test_zoom_is_told_apart_from_pan(tmp_path):
    tex = _texture(5)
    tel = analyze_video(_write(tmp_path / "zoom.mp4", [_crop(tex, zoom=1.0 + 0.012 * i) for i in range(48)]))
    assert tel["motion"]["dominant"] == "zoom_punch"
    assert tel["cuts"]["total_cuts"] == 0
    assert tel["audio"]["has_audio"] is False


def test_single_frame_flash_is_not_a_cut(tmp_path):
    frames = _pan(2)
    frames[24] = np.full_like(frames[24], 255)
    assert analyze_video(_write(tmp_path / "clarao.mp4", frames))["cuts"]["total_cuts"] == 0


# ---------------------------------------------------------------------------
# (b) congelamento, tela preta e loop
# ---------------------------------------------------------------------------


def test_freeze_black_and_loop_are_detected(tmp_path):
    moving = _pan(1.5)
    frozen = analyze_video(_write(tmp_path / "gelo.mp4", moving + [moving[-1]] * 48))["defects"]
    assert len(frozen["frozen_segments"]) == 1
    assert frozen["frozen_segments"][0]["start_s"] == pytest.approx(1.5, abs=0.25)
    assert frozen["frozen_segments"][0]["duration_s"] == pytest.approx(2.0, abs=0.25)

    black = analyze_video(_write(tmp_path / "preto.mp4", [BLACK] * 24 + _pan(1)))["defects"]
    assert black["black_frame_ratio"] == pytest.approx(0.5, abs=0.03)

    loop = analyze_video(_write(tmp_path / "ciclo.mp4", _cycle(4, 1.0)))["defects"]
    assert loop["detected_loop_period_s"] == pytest.approx(1.0, abs=0.1)


def test_clean_motion_has_no_defects(tmp_path):
    defects = analyze_video(_write(tmp_path / "ok.mp4", _pan(3)))["defects"]
    assert defects["frozen_segments"] == []
    assert defects["detected_loop_period_s"] is None
    assert defects["black_frame_ratio"] == 0.0


def test_unreadable_file_raises_clear_error(tmp_path):
    bad = tmp_path / "x.mp4"
    bad.write_bytes(b"nao e video")
    with pytest.raises(RuntimeError):
        analyze_video(str(bad))


# ---------------------------------------------------------------------------
# (c) auto-corretor
# ---------------------------------------------------------------------------


def _spec(**extra):
    beat = {"at": 0.0, "start_frame": 1, "action": "shove", "one_shot": True, "native_anim_path": "a.X", "facing_deg": -125.0}
    lead = {"role": "survivor", "cell": [3, 2], "beats": [beat]}
    return {"fps": FPS, "loop_frames": 96, "render_mode": "loop", "no_loop": False, "characters": [lead], **extra}


def _walk_spec():
    spec = _spec()
    spec["characters"][0]["beats"][0].update(action="walk", one_shot=True)
    spec["characters"][0]["path_waypoints"] = [{"gx": 1, "gy": 1, "frame": 1}, {"gx": 5, "gy": 1, "frame": 84}]
    return spec


def test_audit_reports_only_what_contradicts_the_spec(tmp_path):
    loop = _write(tmp_path / "ciclo.mp4", _cycle(4, 1.0))
    assert [i["code"] for i in qa.audit_scene_clip(loop, _spec())["issues"]] == ["unwanted_loop"]
    idle = _spec()
    idle["characters"][0]["beats"][0].update(action="idle_alert", one_shot=False)
    assert qa.audit_scene_clip(loop, idle)["passed"]

    moving = _pan(1)
    frozen = _write(tmp_path / "gelo.mp4", moving + [moving[-1]] * 72)
    assert [i["code"] for i in qa.audit_scene_clip(frozen, _walk_spec())["issues"]] == ["frozen_locomotion"]
    # O mesmo quadro parado é aceitável quando ninguém deveria estar andando
    assert qa.audit_scene_clip(frozen, idle)["passed"]

    black = _write(tmp_path / "preto.mp4", [BLACK] * 48)
    assert "black_screen" in [i["code"] for i in qa.audit_scene_clip(black, idle)["issues"]]


def test_remediation_is_deterministic_and_does_not_touch_the_input():
    spec = _spec(camera_zoom_mult=1.0, power_out=True, lighting="flashlight_dark", is_interior=True)
    before = json.dumps(spec)
    fixed, actions = qa.remediate_spec(spec, [{"code": "unwanted_loop"}, {"code": "black_screen"}], idle_path="idle.X")
    assert json.dumps(spec) == before
    assert (fixed, actions) == qa.remediate_spec(spec, [{"code": "unwanted_loop"}, {"code": "black_screen"}], idle_path="idle.X")
    assert fixed["no_loop"] and fixed["render_mode"] == "process" and fixed["auto_qa_retry"] == 1
    assert [b["action"] for b in fixed["characters"][0]["beats"]] == ["shove", "idle_alert"]
    assert fixed["camera_zoom_mult"] == 1.2 and fixed["camera_focus_cell"] == [3.0, 2.0]
    assert fixed["power_out"] is False and fixed["lighting"] == "warm_indoor"

    walk, actions = qa.remediate_spec(_walk_spec(), [{"code": "frozen_locomotion"}], idle_path="idle.X")
    assert walk["characters"][0]["beats"][0]["one_shot"] is False
    assert walk["characters"][0]["beats"][-1]["start_frame"] == 84
    assert "transicao_idle_alert" in actions


def _scene(tmp_path):
    clip = _write(tmp_path / "scene_01.mp4", _cycle(4, 1.0))
    spec_path = tmp_path / "spec_01.json"
    spec_path.write_text(json.dumps(_spec()), encoding="utf-8")
    return clip, spec_path


def test_auto_fix_renders_the_scene_exactly_once_more(tmp_path):
    clip, spec_path = _scene(tmp_path)
    calls = []

    def rerender(path):
        calls.append(json.loads(Path(path).read_text(encoding="utf-8")))
        _write(clip, _pan(4))
        return True

    row = qa.audit_and_fix_scene(clip, str(spec_path), rerender, "idle.X")
    assert len(calls) == 1 and calls[0]["no_loop"] is True
    assert (row["status"], row["retries"]) == ("corrigido", 1)
    assert not list(tmp_path.glob("*.antes_qa"))


@pytest.mark.parametrize("outcome", ["still_bad", "fails", "raises"])
def test_original_clip_is_kept_when_the_retry_does_not_help(tmp_path, outcome):
    clip, spec_path = _scene(tmp_path)
    original, original_spec, calls = Path(clip).read_bytes(), spec_path.read_bytes(), []

    def rerender(_path):
        calls.append(1)
        Path(clip).unlink()
        if outcome == "raises":
            raise subprocess.TimeoutExpired("blender", 1)
        if outcome == "still_bad":
            _write(clip, _cycle(4, 0.8))
        return outcome == "still_bad"

    row = qa.audit_and_fix_scene(clip, str(spec_path), rerender)
    assert len(calls) == 1
    assert (row["status"], row["retries"]) == ("mantido_original", 1)
    assert Path(clip).read_bytes() == original and spec_path.read_bytes() == original_spec
    assert not list(tmp_path.glob("*.antes_qa"))


def test_already_retried_scene_is_never_rendered_again(tmp_path):
    clip, spec_path = _scene(tmp_path)
    spec_path.write_text(json.dumps(_spec(auto_qa_retry=1)), encoding="utf-8")
    rerender = mock.Mock()
    assert qa.audit_and_fix_scene(clip, str(spec_path), rerender)["status"] == "pendente"
    rerender.assert_not_called()


def _render_job(tmp_path):
    """Roda o orquestrador real com um Blender falso que grava tela preta até o spec ser corrigido."""
    runs = []

    def fake_spec(_exe, _script, spec_path, _timeout):
        spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
        runs.append((Path(spec_path).name, spec.get("auto_qa_retry", 0)))
        dark = Path(spec_path).name == "spec_01.json" and not spec.get("auto_qa_retry")
        _write(spec["output_mp4"], [BLACK] * 48 if dark else _pan(2))
        if spec.get("clean_cover_jpg"):
            Path(spec["clean_cover_jpg"]).write_bytes(b"capa")
        return subprocess.CompletedProcess([], 0, "", "")

    model = tmp_path / "m.fbx"
    if not model.exists():  # a data do modelo faz parte do hash do cache
        model.write_bytes(b"x")
    plan = {"theme": "safehouse_living", "placements": [], "effects": {"fire": True}, "character_cell": [2, 2], "layout_hash": "h"}
    with (
        mock.patch.object(br, "find_blender_executable", return_value="blender"),
        mock.patch.object(br, "prepare_diorama_tile_kit", return_value={"floor_interior": "a.png"}),
        mock.patch.object(br, "resolve_active_3d_models", return_value={"survivor": str(model)}),
        mock.patch.object(br, "scan_mixamo_animations", return_value=[]),
        mock.patch.object(br, "build_diorama_plan", side_effect=lambda **_k: json.loads(json.dumps(plan))),
        mock.patch.object(br, "run_blender_batch", return_value={}),
        mock.patch.object(br, "run_blender_spec", side_effect=fake_spec),
    ):
        res = br.render_scenes_with_blender(
            [{"id": f"c{i}", "narration": "Sala.", "duration_frames": 60} for i in range(2)],
            str(tmp_path / "job"), 1080, 1920, scene_mode="diorama_pz",
        )
    return res, runs


def test_renderer_redoes_only_the_bad_scene_and_reports_it(tmp_path):
    res, runs = _render_job(tmp_path)
    assert runs == [("spec_01.json", 0), ("spec_01.json", 1), ("spec_02.json", 0)]
    report = res["auto_qa_report"]
    assert (report["scenes_audited"], report["scenes_with_issues"], report["scenes_fixed"], report["total_retries"]) == (2, 1, 1, 1)
    assert report["scenes"][0]["issues"][0]["code"] == "black_screen"
    assert res["failed_scenes"] == []
    # Segunda execução: clipes do cache, sem novo render, com o relatório preservado
    res2, runs2 = _render_job(tmp_path)
    assert runs2 == [] and res2["auto_qa_report"]["total_retries"] == 1


def test_auto_qa_can_be_switched_off(tmp_path, monkeypatch):
    monkeypatch.setenv("VF_AUTO_QA", "0")
    res, runs = _render_job(tmp_path)
    assert len(runs) == 2 and res["auto_qa_report"] == {"enabled": False}


# ---------------------------------------------------------------------------
# (d) Gemini Files API: arquivo remoto sempre apagado
# ---------------------------------------------------------------------------


class _FakeGemini:
    """Simula o protocolo HTTP da Files API no nível do `urlopen`."""

    def __init__(self, answer=None, state="ACTIVE"):
        self.answer, self.state, self.calls = answer, state, []

    def __call__(self, req, timeout=None):
        url, method = req.full_url, req.get_method()
        self.calls.append((method, url, req.data))
        assert "chave-teste" not in url
        headers, body = {}, {}
        if url.endswith("/upload/v1beta/files"):
            headers = {"x-goog-upload-url": "https://upload.example/sessao"}
        elif url == "https://upload.example/sessao":
            body = {"file": {"name": "files/abc", "uri": "https://g/files/abc", "mimeType": "video/mp4", "state": "PROCESSING"}}
        elif method == "GET":
            body = {"name": "files/abc", "uri": "https://g/files/abc", "mimeType": "video/mp4", "state": self.state}
        elif ":generateContent" in url:
            if self.answer is None:
                raise gf.urllib.error.HTTPError(url, 500, "erro", {}, io.BytesIO(b"falha interna"))
            body = {"candidates": [{"content": {"parts": [{"text": json.dumps(self.answer)}]}}]}
        resp = mock.MagicMock()
        resp.__enter__.return_value = resp
        resp.read.return_value = json.dumps(body).encode()
        resp.headers = headers
        return resp

    @property
    def deleted(self):
        return [url.rsplit("/v1beta/", 1)[1] for method, url, _ in self.calls if method == "DELETE"]


@pytest.fixture
def gemini(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "chave-teste")
    monkeypatch.setattr(gf.time, "sleep", lambda _s: None)

    def _install(**kwargs):
        fake = _FakeGemini(**kwargs)
        monkeypatch.setattr(gf.urllib.request, "urlopen", fake)
        return fake

    return _install


@pytest.fixture
def short_clip(tmp_path):
    return _write(tmp_path / "final.mp4", _pan(1))


SCRIPT = {"title": "T", "scenes": [{"id": "s1", "narration": "uma frase curta"}]}


def test_final_audit_returns_report_and_deletes_the_file(gemini, short_clip):
    fake = gemini(answer={"nota_geral": 8, "problemas": []})
    report = qa.audit_final_video_multimodal(short_clip, SCRIPT)
    assert report["status"] == "ok" and report["report"]["nota_geral"] == 8
    assert report["telemetry"]["frames_analyzed"] == FPS
    assert fake.deleted == ["files/abc"]
    # O nome do arquivo local não acompanha o envio
    assert json.loads(fake.calls[0][2]) == {"file": {"display_name": "video"}}


@pytest.mark.parametrize("kwargs", [{"answer": None}, {"answer": {}, "state": "FAILED"}])
def test_final_audit_deletes_the_file_even_when_the_model_fails(gemini, short_clip, kwargs):
    fake = gemini(**kwargs)
    assert qa.audit_final_video_multimodal(short_clip, SCRIPT)["status"] == "erro"
    assert fake.deleted == ["files/abc"]


def test_final_audit_is_skipped_without_key_or_when_disabled(gemini, short_clip, monkeypatch):
    fake = gemini(answer={})
    monkeypatch.setenv("VF_QA_DIRECTOR", "0")
    assert qa.audit_final_video_multimodal(short_clip, SCRIPT)["status"] == "desligado"
    monkeypatch.delenv("VF_QA_DIRECTOR")
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    assert qa.audit_final_video_multimodal(short_clip, SCRIPT)["status"] == "sem_chave"
    assert fake.calls == []


MODEL_DNA = {
    "animation_style": {"camera_motion": "dynamic_pan", "motion_energy": "high", "cut_style": "hard_cut"},
    "camera_dna": {"signature_move": "pan_track"},
    "caption_dna": {"presence": "always", "reveal": "word_by_word", "emphasis": "texto inventado", "position": "center"},
    "audio_dna": {"voice_energy": "urgent", "music_presence": "background", "sfx_density": "high"},
    "speech_words_per_minute": 172,
}


def _run_dna(tmp_path, ref, vision=None):
    channel = {"id": 1, "slug": "c", "nome": "Canal", "formato": "9:16", "dna_config_json": "{}"}
    saved, jobs = {}, []
    with (
        mock.patch.object(dx, "get_channel", return_value=channel),
        mock.patch.object(dx, "get_channel_files", return_value={s: ref if s == "ref1" else str(tmp_path / "nada") for s in dx.VALID_REF_SLOTS}),
        mock.patch.object(dx, "update_video_job", side_effect=lambda _id, **kw: jobs.append(kw)),
        mock.patch.object(dx, "write_channel_dna_files", side_effect=lambda _s, **kw: saved.update(kw)),
        mock.patch.object(dx, "update_channel"),
        mock.patch.object(dx, "_call_vision_llm", side_effect=vision or AssertionError("não deveria usar o modelo de imagens")) as llm,
    ):
        dx._run_dna_worker("dna_teste", 1)
    assert jobs[-1]["status"] == "completed", jobs[-1]
    return saved["dna_config"], saved["dna_markdown"], llm


def test_dna_reads_the_whole_video_and_deletes_the_file(gemini, tmp_path):
    fake = gemini(answer=MODEL_DNA)
    ref = _write(tmp_path / "ref.mp4", _pan(1.5, 1) + _pan(1.5, 2))
    cfg, markdown, _llm = _run_dna(tmp_path, ref)
    assert fake.deleted == ["files/abc"]
    assert set(dc.CONTINUOUS_DNA_KEYS) <= set(cfg)
    assert cfg["animation_style"]["camera_motion"] == "dynamic_pan"
    assert cfg["pacing_metrics"]["frames_analyzed"] == 72
    assert cfg["camera_dna"]["dominant"] == "pan_track" and cfg["camera_dna"]["signature_move"] == "pan_track"
    assert cfg["caption_dna"] == {"presence": "always", "reveal": "word_by_word", "position": "center"}
    assert cfg["audio_dna"]["wpm_mean"] == 172
    assert len(cfg["timeline_breakdown"]) == 2
    assert "texto inventado" not in json.dumps(cfg, ensure_ascii=False) + markdown


def test_dna_falls_back_to_timed_sheets_when_native_reading_fails(gemini, tmp_path):
    fake = gemini(answer=None)
    ref = _write(tmp_path / "ref.mp4", _pan(3))
    seen = {}

    def vision(_channel, _metrics, sheets, telemetries):
        seen["labels"] = [s["label"] for s in sheets]
        seen["exists"] = all(Path(s["path"]).stat().st_size > 0 for s in sheets)
        seen["frames"] = telemetries[0]["frames_analyzed"]
        return json.dumps(MODEL_DNA), "modelo-local"

    cfg, _md, llm = _run_dna(tmp_path, ref, vision)
    assert fake.deleted == ["files/abc"]
    assert llm.call_count == 1 and seen["exists"] and seen["frames"] == 72
    assert seen["labels"][0].startswith("Folha temporal 1 (2.00")
    assert cfg["extracao"]["modelo"] == "modelo-local"
    assert cfg["animation_style"]["camera_motion"] == "dynamic_pan"
    assert cfg["caption_dna"]["reveal"] == "word_by_word"


# ---------------------------------------------------------------------------
# DNA contínuo: compatibilidade e uso no roteiro
# ---------------------------------------------------------------------------


def test_continuous_dna_survives_refine_and_reaches_the_script(short_clip):
    continuous = dc.build_continuous_dna([analyze_video(short_clip)], [MODEL_DNA])
    refined = refine_dna_payload(raw_vlm_data={}, ffprobe_metrics=None, existing_config=dict(continuous), channel={"id": 1, "nome": "C"})
    assert {k: refined[k] for k in dc.CONTINUOUS_DNA_KEYS} == continuous
    directive = _format_dna_style_directive(refined)
    assert "Planos medidos=" in directive and "Narração=172" in directive
    assert "Planos medidos" in render_dna_markdown("C", refined)


def test_old_dna_without_continuous_blocks_still_works():
    refined = refine_dna_payload(raw_vlm_data={}, ffprobe_metrics=None, existing_config={}, channel={"id": 1, "nome": "C"})
    assert not set(dc.CONTINUOUS_DNA_KEYS) & set(refined)
    assert dc.continuous_directives(refined) == []
    assert dc.build_continuous_dna([]) == {}


def test_nested_json_without_code_fence_is_parsed():
    text = "Resumo\n" + json.dumps({"a": {"b": {"c": 1}}, "d": {"e": 2}}, indent=1) + "\nfim"
    markdown, data = dx._extract_markdown_and_json(text)
    assert data == {"a": {"b": {"c": 1}}, "d": {"e": 2}} and markdown == "Resumo"


def test_telemetry_is_json_serializable(short_clip):
    tel = analyze_video(short_clip)
    json.dumps(tel)
    json.dumps(compact_telemetry(tel))
