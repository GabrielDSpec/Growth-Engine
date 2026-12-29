"""Testes unitários e de integração do refinador determinístico `dna_guard.py`."""

import io
import json
from unittest import mock

from core.video_factory import dna_extractor, dna_guard, remotion_renderer, routes, script_generator, storage


class _DummyHandler:
    def __init__(self, body=None):
        raw = json.dumps(body or {}).encode("utf-8")
        self.headers = {"Content-Type": "application/json", "Content-Length": str(len(raw))}
        self.rfile = io.BytesIO(raw)
        self.wfile = io.BytesIO()
        self.status = None
        self.sent_json = None

    def _send_json(self, payload, status=200):
        self.status = status
        self.sent_json = payload


def test_dna_guard_blocks_low_res_hud_and_content_leaks():
    contaminated_vlm = {
        "delivery_specs": {"resolution": "360x640", "fps": 24},
        "animation_style": {"camera_motion": "zoom suave", "motion_energy": "alta", "cut_style": "corte seco"},
        "transitions": {"primary": "zoom_punch", "duration_ms": 950, "between_topics": "crossfade"},
        "captions": {
            "position": "bottom_safe",
            "emphasis_style": "scale_pop",
            "weight": "heavy",
            "casing": "uppercase",
            "max_words_per_line": 9,
            "stroke_shadow": "strong",
        },
        "framing_and_overlays": {
            "subject_anchor": "center",
            "persistent_hud": True,
            "contextual_overlays_only": False,
        },
        "color_and_contrast": {
            "grade_mood": "dark_cinematic",
            "accent_alert": "vermelho",
            "accent_positive": "#b7f34d",
            "text_primary": "#fff",
        },
        "pacing_hint": {"hook_style": "cortes frequentes no inicio"},
        "regras_producao": [
            "Renderizar em 360x640 igual Stardew Valley",
            "UI overlay obrigatório mostrando ovo e batata do agricultor",
        ],
    }
    ffprobe_metrics = {
        "total_videos_referencia": 2,
        "resolucao_referencia": "360x640",
        "duracao_media_seg": 42.0,
        "fps_medio": 30.0,
        "asl_geral_seg": 6.5,
        "asl_primeiros_5s_seg": 5.0,
        "asl_restante_seg": 7.0,
        "cortes_por_minuto_medio": 4.2,
    }
    existing_cfg = {
        "default_template": "pz_3d_isometric",
        "scene_mode": "pz_cutscene",
        "visual_preset": "pz_dark_isometric",
        "protagonist_character_id": "marcos_lider",
    }
    channel = {"id": 1, "slug": "pz-br", "nome": "PZ Tático", "formato": "9:16"}

    refined = dna_guard.refine_dna_payload(
        raw_vlm_data=contaminated_vlm,
        ffprobe_metrics=ffprobe_metrics,
        existing_config=existing_cfg,
        channel=channel,
    )

    # Preserva configurações do canal
    assert refined["default_template"] == "pz_3d_isometric"
    assert refined["scene_mode"] == "pz_cutscene"
    assert refined["visual_preset"] == "pz_dark_isometric"
    assert refined["protagonist_character_id"] == "marcos_lider"

    # Regras invioláveis da Fábrica
    assert refined["delivery_specs"]["resolution"] == "1080x1920"
    assert refined["delivery_specs"]["aspect_ratio"] == "9:16"
    assert refined["delivery_specs"]["fps"] == 30
    assert refined["framing_and_overlays"]["persistent_hud"] is False
    assert refined["framing_and_overlays"]["contextual_overlays_only"] is True
    assert refined["framing_and_overlays"]["safe_zones_enforced"] is True

    # Clamps e hex
    assert refined["transitions"]["duration_ms"] == 400
    assert refined["captions"]["max_words_per_line"] == 5
    assert refined["color_and_contrast"]["accent_alert"] == "#EF4444"
    assert refined["color_and_contrast"]["accent_positive"] == "#B7F34D"
    assert refined["color_and_contrast"]["text_primary"] == "#FFFFFF"

    # Pacing matemático real
    assert refined["pacing"]["rhythm_label"] == "slow"
    assert refined["pacing"]["hook_cut_density"] == "continuous_shot"
    assert "plano contínuo" in refined["pacing"]["hook_cut_density_label"]
    assert "cortes frequentes" not in refined["pacing"]["hook_cut_density_label"].lower()

    md = dna_guard.render_dna_markdown("PZ Tático", refined, ffprobe_metrics=ffprobe_metrics)
    for forbidden in ("stardew", "ovo", "batata", "agricultor", "cortes frequentes"):
        assert forbidden not in md.lower()
    for heading in (
        "## 1. Métricas Reais (FFmpeg/FFprobe)",
        "## 2. Estilo de Animação & Movimento de Câmera",
        "## 3. Transições & Ritmo de Edição (Pacing)",
        "## 4. Legendas & Tipografia Mobile-First",
        "## 5. Composição, Enquadramento & Regra de Overlays Contextuais",
        "## 6. Grade de Cor & Regras Obrigatórias da Fábrica",
    ):
        assert heading in md


def test_dna_refine_route_applies_overrides_and_preserves_channel_keys(tmp_path, monkeypatch):
    initial_cfg = {
        "default_template": "pz_3d_isometric",
        "scene_mode": "pz_cutscene",
        "visual_preset": "pz_dark_isometric",
        "protagonist_character_id": "ana_vet",
        "metricas_ffmpeg": {
            "total_videos_referencia": 1,
            "resolucao_referencia": "360x640",
            "duracao_media_seg": 30.0,
            "fps_medio": 30.0,
            "asl_geral_seg": 5.0,
            "asl_primeiros_5s_seg": 5.0,
            "asl_restante_seg": 5.0,
            "cortes_por_minuto_medio": 3.0,
        },
        "regras_producao": ["HUD fixo estilo Stardew Valley"],
    }
    fake_channel = {
        "id": 7,
        "slug": "canal-teste",
        "nome": "Canal Teste",
        "formato": "9:16",
        "dna_config_json": json.dumps(initial_cfg, ensure_ascii=False),
    }
    saved_updates = {}

    def _fake_update(cid, **kwargs):
        saved_updates.update(kwargs)
        fake_channel.update(kwargs)

    with mock.patch.object(dna_extractor, "get_channel", side_effect=lambda cid, enriched=False: dict(fake_channel)), mock.patch.object(
        dna_extractor, "write_channel_dna_files"
    ) as m_write, mock.patch.object(dna_extractor, "update_channel", side_effect=_fake_update):
        h = _DummyHandler(
            {
                "overrides": {
                    "camera_motion": "punch_in_emphasis",
                    "transition_primary": "zoom_punch",
                    "caption_emphasis": "box_highlight",
                    "rhythm_label": "fast",
                }
            }
        )
        handled = routes.handle_video_factory_request(
            h, "POST", "/api/video-factory/channels/7/dna/refine", {}
        )
        assert handled is True
        assert h.status == 200
        assert h.sent_json["ok"] is True
        cfg = h.sent_json["dna_config"]
        assert cfg["animation_style"]["camera_motion"] == "punch_in_emphasis"
        assert cfg["transitions"]["primary"] == "zoom_punch"
        assert cfg["captions"]["emphasis_style"] == "box_highlight"
        assert cfg["pacing"]["rhythm_label"] == "fast"
        assert cfg["scene_mode"] == "pz_cutscene"
        assert cfg["protagonist_character_id"] == "ana_vet"
        assert cfg["visual_preset"] == "pz_dark_isometric"
        assert cfg["framing_and_overlays"]["persistent_hud"] is False
        assert "stardew" not in h.sent_json["dna_markdown"].lower()
        assert m_write.called
        assert "dna_markdown" in saved_updates and "dna_config_json" in saved_updates


def test_build_final_dna_and_pipeline_consumers():
    channel = {
        "id": 2,
        "slug": "doc-br",
        "nome": "Doc BR",
        "formato": "16:9",
        "dna_config_json": json.dumps({"scene_mode": "diorama_pz", "protagonist_character_id": "bob_1"}),
    }
    metrics = {
        "total_videos_referencia": 3,
        "resolucao_referencia": "1920x1080",
        "duracao_media_seg": 120.0,
        "fps_medio": 30.0,
        "asl_geral_seg": 4.0,
        "asl_primeiros_5s_seg": 2.0,
        "asl_restante_seg": 4.5,
        "cortes_por_minuto_medio": 14.0,
    }
    final_md, final_cfg = dna_extractor._build_final_dna(
        channel=channel,
        metrics=metrics,
        llm_markdown="Texto alucinado falando de ovo e Stardew Valley",
        llm_config={"animation_style": {"camera_motion": "dynamic_pan"}},
        model_used="qwen3.5:4b",
        sheets_count=4,
    )
    assert "stardew" not in final_md.lower()
    assert "ovo" not in final_md.lower()
    assert final_cfg["delivery_specs"]["resolution"] == "1920x1080"
    assert final_cfg["scene_mode"] == "diorama_pz"
    assert final_cfg["protagonist_character_id"] == "bob_1"

    directive = script_generator._format_dna_style_directive(final_cfg)
    assert "dynamic_pan" in directive
    assert "HUD fixo proibido" in directive

    props = remotion_renderer.build_remotion_props(
        channel={**channel, "dna_config_json": json.dumps(final_cfg)},
        script={"title": "Teste", "scenes": [{"id": "c1", "narration": "Oi", "camera_preset": ""}]},
        tts_result={"total_duration_sec": 3.0, "scenes_timing": [], "captions": []},
        audio_url="http://127.0.0.1/a.wav",
    )
    assert props["scenes"][0]["camera_preset"] == "pan_right"
    assert props["dnaConfig"]["paleta_cores"]["destaque"]


def test_delete_ref_route_and_frontend_always_visible_refs_panel(tmp_path):
    from pathlib import Path

    ch_dir = tmp_path / "canal_ref"
    ch_dir.mkdir(parents=True, exist_ok=True)
    ref1 = ch_dir / "ref1.mp4"
    ref1.write_bytes(b"fake-mp4-data")
    fake_channel = {"id": 9, "slug": "canal-ref", "nome": "Canal Ref", "formato": "9:16"}
    fake_files = {
        "dir": str(ch_dir),
        "ref1": str(ref1),
        "ref2": str(ch_dir / "ref2.mp4"),
        "ref3": str(ch_dir / "ref3.mp4"),
    }

    with mock.patch.object(routes, "get_channel", return_value=fake_channel), mock.patch.object(
        routes, "get_channel_files", return_value=fake_files
    ):
        # Slot inválido retorna 400
        h_bad = _DummyHandler({"slot": "../evil"})
        assert routes.handle_video_factory_request(h_bad, "POST", "/api/video-factory/channels/9/delete-ref", {}) is True
        assert h_bad.status == 400

        # Slot válido remove o arquivo
        h_ok = _DummyHandler({"slot": "ref1"})
        assert routes.handle_video_factory_request(h_ok, "POST", "/api/video-factory/channels/9/delete-ref", {}) is True
        assert h_ok.status == 200
        assert h_ok.sent_json["deleted"] is True
        assert not ref1.exists()

    # Garante que o bloco de Vídeos de Referência é renderizado incondicionalmente no frontend
    js_path = Path(__file__).resolve().parent.parent / "frontend" / "video_factory.js"
    js_text = js_path.read_text(encoding="utf-8")
    for required_token in (
        "Vídeos de Referência para DNA",
        "Selecionar Vídeos de Referência (.mp4/.mov/.mkv/.webm)",
        "Enviar & Extrair DNA",
        "Refinar DNA Atual (Regras da Fábrica)",
        "multiple: true",
        "onDrop:",
        "/delete-ref",
    ):
        assert required_token in js_text, f"Token ausente no frontend: {required_token}"
    # refsPanel é sempre retornado primeiro, sem condicional de dna_markdown
    assert "return [\n      refsPanel,\n      dnaEditorPanel," in js_text.replace("\r\n", "\n")
