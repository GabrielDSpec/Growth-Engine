import base64
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request


def _validate_http_endpoint(url: str) -> str:
    clean = str(url or "").strip()
    parsed = urllib.parse.urlparse(clean)
    if (parsed.scheme or "").lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Endpoint LLM inválido ou esquema não permitido: '{clean}'. Use HTTP ou HTTPS.")
    return clean
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.media_tools import localizar_ferramentas
from core.utils import registrar_log
from core.video_factory.dna_continuous import (
    build_continuous_dna,
    continuous_prompt_schema,
    prompt_telemetry,
    temporal_contact_sheets,
)
from core.video_factory.dna_guard import refine_dna_payload, render_dna_markdown
from core.video_factory.gemini_files import analyze_video_native, flag_enabled, get_gemini_api_key
from core.video_factory.llm_resolver import resolve_llm_config
from core.video_factory.storage import (
    VALID_REF_SLOTS,
    create_video_job,
    get_channel,
    get_channel_files,
    update_channel,
    update_video_job,
    write_channel_dna_files,
)
from core.video_factory.video_telemetry import analyze_video

DEFAULT_LLM_BASE_URL = "http://127.0.0.1:11434/v1"
DEFAULT_LLM_MODEL = "qwen2.5vl:7b"
SCENE_THRESHOLD = 0.28
_PTS_TIME_RE = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")


def _utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _resolve_llm_config() -> Tuple[str, str, str]:
    return resolve_llm_config(task="vision")


def _parse_fraction(raw: Optional[str]) -> float:
    text = str(raw or "").strip()
    if not text or text == "0/0":
        return 0.0
    if "/" in text:
        num, den = text.split("/", 1)
        try:
            den_f = float(den)
            return round(float(num) / den_f, 3) if den_f > 0 else 0.0
        except ValueError:
            return 0.0
    try:
        return round(float(text), 3)
    except ValueError:
        return 0.0


def _probe_video(ffprobe: str, path: str, timeout: int = 45) -> Dict[str, Any]:
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        path,
    ]
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    if res.returncode != 0:
        detail = (res.stderr or res.stdout or "sem detalhes").strip()[-400:]
        raise RuntimeError(f"FFprobe falhou ao inspecionar {os.path.basename(path)}: {detail}")
    data = json.loads(res.stdout or "{}")
    fmt = data.get("format") or {}
    streams = data.get("streams") or []
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), {})
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration = 0.0
    for candidate in (fmt.get("duration"), video_stream.get("duration")):
        try:
            if candidate is not None:
                duration = float(candidate)
                if duration > 0:
                    break
        except (TypeError, ValueError):
            continue
    if duration <= 0:
        raise RuntimeError(f"Vídeo de referência sem duração válida: {os.path.basename(path)}")

    width = int(video_stream.get("width") or 0)
    height = int(video_stream.get("height") or 0)
    fps = _parse_fraction(video_stream.get("avg_frame_rate")) or _parse_fraction(
        video_stream.get("r_frame_rate")
    )

    return {
        "arquivo": os.path.basename(path),
        "duracao_seg": round(duration, 3),
        "largura": width,
        "altura": height,
        "resolucao": f"{width}x{height}" if width and height else "desconhecida",
        "fps": fps,
        "codec_video": video_stream.get("codec_name") or "",
        "possui_audio": audio_stream is not None,
    }


def _detect_scene_cuts(ffmpeg: str, path: str, duration: float, timeout: int = 180) -> List[float]:
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-i",
        path,
        "-vf",
        f"select='gt(scene,{SCENE_THRESHOLD})',showinfo",
        "-f",
        "null",
        "-",
    ]
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    if res.returncode != 0 and not res.stderr:
        raise RuntimeError(f"Falha ao detectar cortes de cena em {os.path.basename(path)}.")

    cuts: List[float] = []
    for match in _PTS_TIME_RE.finditer(res.stderr or ""):
        try:
            ts = round(float(match.group(1)), 3)
        except ValueError:
            continue
        if 0.05 < ts < max(0.05, duration - 0.05):
            if not cuts or (ts - cuts[-1]) >= 0.12:
                cuts.append(ts)
    return sorted(cuts)


def _compute_asl_metrics(duration: float, cuts: List[float]) -> Dict[str, Any]:
    boundaries = [0.0] + [t for t in cuts if 0.0 < t < duration] + [duration]
    shots = [
        (boundaries[i], boundaries[i + 1])
        for i in range(len(boundaries) - 1)
        if boundaries[i + 1] > boundaries[i]
    ]
    asl_geral = round(duration / max(len(shots), 1), 3)

    hook_end = min(5.0, duration)
    hook_segments = [
        min(end, hook_end) - max(start, 0.0)
        for start, end in shots
        if start < hook_end and end > 0.0
    ]
    hook_cuts = [t for t in cuts if t <= hook_end]
    asl_primeiros_5s = (
        round(sum(hook_segments) / len(hook_segments), 3)
        if hook_segments
        else round(hook_end, 3)
    )

    if duration > 5.0:
        rest_segments = [
            min(end, duration) - max(start, 5.0)
            for start, end in shots
            if end > 5.0 and start < duration
        ]
        rest_cuts = [t for t in cuts if t > 5.0]
        asl_restante = (
            round(sum(rest_segments) / len(rest_segments), 3)
            if rest_segments
            else round(duration - 5.0, 3)
        )
    else:
        rest_cuts = []
        asl_restante = None

    cortes_por_minuto = round((len(cuts) / duration) * 60.0, 2) if duration > 0 else 0.0
    return {
        "total_cortes": len(cuts),
        "cortes_primeiros_5s": len(hook_cuts),
        "cortes_restante": len(rest_cuts),
        "asl_geral_seg": asl_geral,
        "asl_primeiros_5s_seg": asl_primeiros_5s,
        "asl_restante_seg": asl_restante,
        "cortes_por_minuto": cortes_por_minuto,
        "timestamps_cortes": cuts[:60],
    }


def _run_ffmpeg_with_drawtext_fallback(
    ffmpeg: str,
    input_args: List[str],
    vf_with_drawtext: str,
    vf_without_drawtext: str,
    output_path: str,
    timeout: int = 90,
) -> bool:
    for vf_expr in (vf_with_drawtext, vf_without_drawtext):
        if os.path.exists(output_path):
            try:
                os.remove(output_path)
            except OSError:
                pass
        cmd = [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            *input_args,
            "-vf",
            vf_expr,
            "-frames:v",
            "1",
            output_path,
        ]
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        if res.returncode == 0 and os.path.isfile(output_path) and os.path.getsize(output_path) > 0:
            return True
    return False


def _generate_contact_sheets(
    ffmpeg: str,
    refs_info: List[Dict[str, Any]],
    tmp_dir: str,
) -> List[Dict[str, str]]:
    sheets: List[Dict[str, str]] = []
    drawtext_expr = (
        "drawtext=text='%{pts\\:hms}':x=8:y=8:fontsize=18:"
        "fontcolor=white:box=1:boxcolor=black@0.65:boxborderw=4"
    )

    for idx, info in enumerate(refs_info, start=1):
        video_path = info["path"]
        duration = max(0.5, float(info["duracao_seg"]))
        sample_fps = max(0.05, min(4.0, 12.0 / duration))
        out_grid = os.path.join(tmp_dir, f"grid_ref{idx}.png")

        scale_pad = "scale=320:180:force_original_aspect_ratio=decrease,pad=320:180:(ow-iw)/2:(oh-ih)/2:black"
        vf_text = f"fps={sample_fps:.4f},{scale_pad},{drawtext_expr},tile=4x3:padding=4:margin=4"
        vf_plain = f"fps={sample_fps:.4f},{scale_pad},tile=4x3:padding=4:margin=4"

        if _run_ffmpeg_with_drawtext_fallback(
            ffmpeg,
            ["-i", video_path],
            vf_text,
            vf_plain,
            out_grid,
        ):
            sheets.append({
                "label": f"Grade geral — {info['arquivo']} (4x3)",
                "path": out_grid,
            })

    # Até 3 tiras em 6 fps ao redor dos cortes principais
    cut_candidates: List[Tuple[str, str, float, float]] = []
    for info in refs_info:
        cuts = info.get("timestamps_cortes") or []
        if cuts:
            chosen: List[float] = []
            if len(cuts) <= 3:
                chosen = list(cuts)
            else:
                step = (len(cuts) - 1) / 2.0
                chosen = [cuts[0], cuts[int(round(step))], cuts[-1]]
            for ts in chosen:
                cut_candidates.append((info["path"], info["arquivo"], ts, float(info["duracao_seg"])))
        if len(cut_candidates) >= 3:
            break

    # Caso não haja cortes detectados, gerar 1 tira no início para analisar animação contínua
    if not cut_candidates and refs_info:
        first = refs_info[0]
        cut_candidates.append((first["path"], first["arquivo"], min(1.5, first["duracao_seg"] / 2.0), float(first["duracao_seg"])))

    for strip_idx, (video_path, filename, cut_ts, duration) in enumerate(cut_candidates[:3], start=1):
        start_ts = max(0.0, cut_ts - 0.4)
        clip_len = min(1.0, max(0.35, duration - start_ts))
        out_strip = os.path.join(tmp_dir, f"cut_strip_{strip_idx}.png")
        scale_pad = "scale=240:135:force_original_aspect_ratio=decrease,pad=240:135:(ow-iw)/2:(oh-ih)/2:black"
        vf_text = f"fps=6,{scale_pad},{drawtext_expr},tile=6x1:padding=2:margin=2"
        vf_plain = f"fps=6,{scale_pad},tile=6x1:padding=2:margin=2"

        if _run_ffmpeg_with_drawtext_fallback(
            ffmpeg,
            ["-ss", f"{start_ts:.3f}", "-t", f"{clip_len:.3f}", "-i", video_path],
            vf_text,
            vf_plain,
            out_strip,
        ):
            sheets.append({
                "label": f"Tira de transição 6fps #{strip_idx} — {filename} (corte em {cut_ts:.2f}s)",
                "path": out_strip,
            })

    return sheets


def _encode_png_base64(path: str) -> str:
    with open(path, "rb") as handle:
        encoded = base64.b64encode(handle.read()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _aggregate_metrics(refs_info: List[Dict[str, Any]]) -> Dict[str, Any]:
    durations = [item["duracao_seg"] for item in refs_info]
    fps_vals = [item["fps"] for item in refs_info if item["fps"] > 0]
    asl_all = [item["asl_geral_seg"] for item in refs_info]
    asl_5s = [item["asl_primeiros_5s_seg"] for item in refs_info]
    asl_rest = [item["asl_restante_seg"] for item in refs_info if item["asl_restante_seg"] is not None]
    cpm_vals = [item["cortes_por_minuto"] for item in refs_info]

    resolutions = [item["resolucao"] for item in refs_info if item["resolucao"] != "desconhecida"]
    dominant_res = max(set(resolutions), key=resolutions.count) if resolutions else "desconhecida"

    return {
        "total_videos_referencia": len(refs_info),
        "resolucao_referencia": dominant_res,
        "duracao_media_seg": round(sum(durations) / len(durations), 2),
        "fps_medio": round(sum(fps_vals) / len(fps_vals), 2) if fps_vals else 30.0,
        "asl_geral_seg": round(sum(asl_all) / len(asl_all), 2),
        "asl_primeiros_5s_seg": round(sum(asl_5s) / len(asl_5s), 2),
        "asl_restante_seg": round(sum(asl_rest) / len(asl_rest), 2) if asl_rest else None,
        "cortes_por_minuto_medio": round(sum(cpm_vals) / len(cpm_vals), 2),
        "threshold_cena": SCENE_THRESHOLD,
        "videos": [
            {k: v for k, v in item.items() if k != "path"}
            for item in refs_info
        ],
    }


def _target_render_resolution(channel: Dict[str, Any], metrics: Dict[str, Any]) -> Tuple[str, str]:
    """Retorna (resolucao_full_hd, proporcao) para produção final, nunca herdando baixa resolução de arquivos de referência."""
    fmt = str(channel.get("formato") or "").strip()
    if fmt == "9:16":
        return "1080x1920", "9:16"
    if fmt == "16:9":
        return "1920x1080", "16:9"
    dom = str(metrics.get("resolucao_referencia") or "")
    if "x" in dom:
        try:
            w, h = [int(p) for p in dom.lower().split("x", 1)]
            if h > w:
                return "1080x1920", "9:16"
        except ValueError:
            pass
    return "1920x1080", "16:9"


def _style_prompts(channel: Dict[str, Any], metrics: Dict[str, Any], measured: Any, source: str) -> Tuple[str, str]:
    """Instruções de extração de FORMA, comuns ao modelo de imagens e ao de vídeo nativo."""
    target_res, target_aspect = _target_render_resolution(channel, metrics)

    system_prompt = (
        "Você é um engenheiro de motion graphics e editor de vídeo sênior. "
        "Analise APENAS A FORMA (estilo de animação, câmera, transições, ritmo, legendas, enquadramento e clima de cor) "
        f"a partir de {source}. "
        "Responda EXCLUSIVAMENTE com UM objeto JSON válido, sem texto fora do JSON. "
        "PROIBIDO mencionar o jogo, tema, história, falas, objetos, comida, animais, personagens ou cenário literal das imagens. "
        f"A saída final da Fábrica SEMPRE será Full HD ({target_res} a 30fps) — NUNCA recomende 360p, 480p ou resoluções baixas. "
        "Regras invioláveis da Fábrica: safe_zones_enforced=true, persistent_hud=false, contextual_overlays_only=true."
    )

    user_text = (
        f"Formato alvo obrigatório: {target_aspect} ({target_res} a 30fps).\n"
        "Métricas reais medidas em todos os quadros (use apenas para coerência de ritmo/proporção):\n"
        f"{json.dumps(measured, ensure_ascii=False)}\n\n"
        "Retorne EXCLUSIVAMENTE este JSON de FORMA (usando apenas os valores permitidos):\n"
        "{\n"
        '  "animation_style": {\n'
        '    "camera_motion": "static | slow_ken_burns | punch_in_emphasis | dynamic_pan",\n'
        '    "motion_energy": "low | medium | high",\n'
        '    "cut_style": "hard_cut | zoom_cut | soft_fade"\n'
        "  },\n"
        '  "transitions": {\n'
        '    "primary": "hard_cut | crossfade | zoom_punch | whip",\n'
        '    "duration_ms": 0,\n'
        '    "between_topics": "hard_cut | crossfade | zoom_punch | whip"\n'
        "  },\n"
        '  "captions": {\n'
        '    "position": "bottom_safe | center_lower | center",\n'
        '    "emphasis_style": "keyword_color | scale_pop | box_highlight | clean",\n'
        '    "weight": "bold | heavy",\n'
        '    "casing": "uppercase | sentence",\n'
        '    "max_words_per_line": 3,\n'
        '    "stroke_shadow": "strong | medium"\n'
        "  },\n"
        '  "framing_and_overlays": {\n'
        '    "subject_anchor": "center | center_left | rule_of_thirds",\n'
        '    "safe_zones_enforced": true,\n'
        '    "persistent_hud": false,\n'
        '    "contextual_overlays_only": true\n'
        "  },\n"
        '  "color_and_contrast": {\n'
        '    "grade_mood": "dark_cinematic | high_contrast | warm_gritty | clean_vibrant",\n'
        '    "accent_alert": "#EF4444",\n'
        '    "accent_positive": "#B7F34D",\n'
        '    "text_primary": "#F8FAFC"\n'
        "  },\n"
        '  "pacing_hint": {\n'
        '    "hook_style": "plano contínuo | cortes moderados | cortes rápidos"\n'
        "  },\n"
        f"{continuous_prompt_schema()}\n"
        "}\n"
    )
    return system_prompt, user_text


def _read_refs_with_gemini(
    channel: Dict[str, Any],
    metrics: Dict[str, Any],
    refs: List[str],
    telemetries: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], str]:
    """Assiste a cada referência completa, com áudio, via Gemini Files API; `([], "")` se indisponível."""
    if not flag_enabled("VF_DNA_GEMINI", True) or not get_gemini_api_key():
        return [], ""
    reads: List[Dict[str, Any]] = []
    model = ""
    system_prompt, user_text = _style_prompts(channel, metrics, prompt_telemetry(telemetries), "um vídeo completo com áudio e das métricas")
    for ref_path in refs:
        try:
            data, model = analyze_video_native(ref_path, f"{system_prompt}\n\n{user_text}")
            reads.append(data)
        except Exception as exc:
            registrar_log(f"[VideoFactory] Leitura nativa de {os.path.basename(ref_path)} indisponível: {exc}")
    return reads, model if reads else ""


def _call_vision_llm(
    channel: Dict[str, Any],
    metrics: Dict[str, Any],
    sheets: List[Dict[str, str]],
    telemetries: Sequence[Dict[str, Any]] = (),
) -> Tuple[str, str]:
    base_url, model, api_key = _resolve_llm_config()
    endpoint = _validate_http_endpoint(f"{base_url}/chat/completions")

    system_prompt, user_text = _style_prompts(
        channel,
        metrics,
        {"ffmpeg": metrics, "telemetria": prompt_telemetry(telemetries)},
        "folhas de contato e métricas",
    )

    user_content: List[Dict[str, Any]] = [{"type": "text", "text": user_text}]
    for sheet in sheets:
        user_content.append({"type": "text", "text": f"Imagem: {sheet['label']}"})
        user_content.append({
            "type": "image_url",
            "image_url": {"url": _encode_png_base64(sheet["path"])},
        })

    base_payload: Dict[str, Any] = {
        "model": model,
        "temperature": 0.15,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
    }

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    raw = ""
    for attempt_json_mode in (True, False):
        payload = dict(base_payload)
        if not attempt_json_mode:
            payload.pop("response_format", None)
        body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(endpoint, data=body_bytes, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=360) as response:
                raw = response.read().decode("utf-8", errors="replace")
            break
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            if attempt_json_mode and exc.code == 400 and "response_format" in detail.lower():
                continue
            raise RuntimeError(
                f"Erro HTTP {exc.code} ao consultar modelo de visão em {endpoint}: {detail}"
            ) from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"Não foi possível conectar ao servidor LLM em {endpoint}: {exc.reason}"
            ) from exc

    try:
        parsed = json.loads(raw)
        choices = parsed.get("choices") or []
        message = choices[0].get("message") if choices else {}
        content = message.get("content", "")
        if isinstance(content, list):
            content = "\n".join(
                str(part.get("text", ""))
                for part in content
                if isinstance(part, dict) and part.get("type") == "text"
            )
        content = str(content or "").strip()
        if not content:
            # Modelos com raciocínio (ex.: qwen3.5) podem devolver texto em `reasoning` se esgotarem tokens
            content = str(message.get("reasoning") or "").strip()
        content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL | re.IGNORECASE).strip()
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"Resposta inesperada do servidor LLM: {raw[:400]}") from exc

    if not content:
        raise RuntimeError("O modelo LLM retornou resposta vazia para a extração de DNA.")
    return content, model


def _extract_markdown_and_json(raw_response: str) -> Tuple[str, Dict[str, Any]]:
    json_blocks = list(re.finditer(r"```json\s*(\{.*?\})\s*```", raw_response, flags=re.DOTALL | re.IGNORECASE))
    parsed_json: Dict[str, Any] = {}
    markdown = raw_response

    if json_blocks:
        last_match = json_blocks[-1]
        candidate = last_match.group(1).strip()
        try:
            loaded = json.loads(candidate)
            if isinstance(loaded, dict):
                parsed_json = loaded
                markdown = (raw_response[:last_match.start()] + raw_response[last_match.end():]).strip()
        except json.JSONDecodeError:
            parsed_json = {}
    else:
        # Primeiro objeto JSON completo da resposta (inclui os aninhados, comuns no modo JSON)
        decoder = json.JSONDecoder()
        for match in re.finditer(r"\{", raw_response):
            try:
                loaded, _ = decoder.raw_decode(raw_response, match.start())
            except json.JSONDecodeError:
                continue
            if isinstance(loaded, dict):
                parsed_json = loaded
                markdown = raw_response[:match.start()].strip()
                break

    markdown = re.sub(r"^```(?:markdown|md)?\s*", "", markdown, flags=re.IGNORECASE)
    markdown = re.sub(r"\s*```$", "", markdown).strip()
    return markdown, parsed_json


def _build_final_dna(
    channel: Dict[str, Any],
    metrics: Dict[str, Any],
    llm_markdown: str,
    llm_config: Dict[str, Any],
    model_used: str,
    sheets_count: int,
    continuous: Optional[Dict[str, Any]] = None,
) -> Tuple[str, Dict[str, Any]]:
    del llm_markdown  # Markdown é sempre gerado de forma determinística pelo dna_guard (zero vazamento)
    extracted_at = _utc_now_str()
    existing_cfg: Dict[str, Any] = {}
    raw_existing = channel.get("dna_config_json") or "{}"
    try:
        loaded_existing = json.loads(raw_existing) if isinstance(raw_existing, str) else dict(raw_existing)
        if isinstance(loaded_existing, dict):
            existing_cfg = loaded_existing
    except (TypeError, ValueError):
        existing_cfg = {}

    existing_cfg["canal"] = {
        "id": channel["id"],
        "slug": channel["slug"],
        "nome": channel["nome"],
        "formato": channel.get("formato", "16:9"),
    }
    existing_cfg["extracao"] = {
        "modelo": model_used,
        "contact_sheets_enviados": sheets_count,
        "extraido_em_utc": extracted_at,
    }
    existing_cfg.update(continuous or {})

    refined_config = refine_dna_payload(
        raw_vlm_data=llm_config if isinstance(llm_config, dict) else {},
        ffprobe_metrics=metrics,
        existing_config=existing_cfg,
        channel=channel,
    )
    final_md = render_dna_markdown(channel["nome"], refined_config, ffprobe_metrics=metrics)
    return final_md, refined_config


def refine_channel_dna(
    channel_id: int,
    overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Refina instantaneamente o DNA salvo aplicando Regras da Fábrica (sem chamar Ollama/FFmpeg)."""
    channel = get_channel(int(channel_id))
    if not channel:
        raise LookupError("Canal não encontrado.")

    existing_cfg: Dict[str, Any] = {}
    raw_cfg = channel.get("dna_config_json") or "{}"
    try:
        parsed = json.loads(raw_cfg) if isinstance(raw_cfg, str) else dict(raw_cfg)
        if isinstance(parsed, dict):
            existing_cfg = parsed
    except (TypeError, ValueError):
        existing_cfg = {}

    existing_metrics = existing_cfg.get("metricas_ffmpeg") if isinstance(existing_cfg.get("metricas_ffmpeg"), dict) else None
    refined = refine_dna_payload(
        raw_vlm_data=existing_cfg,
        ffprobe_metrics=existing_metrics,
        existing_config=existing_cfg,
        channel=channel,
        overrides=overrides,
    )
    final_md = render_dna_markdown(channel["nome"], refined, ffprobe_metrics=existing_metrics)
    refined_text = json.dumps(refined, ensure_ascii=False, indent=2)

    write_channel_dna_files(channel["slug"], dna_markdown=final_md, dna_config=refined)
    update_channel(
        int(channel_id),
        dna_markdown=final_md,
        dna_config_json=refined_text,
    )
    updated_channel = get_channel(int(channel_id), enriched=True)
    return {
        "ok": True,
        "channel": updated_channel,
        "dna_config": refined,
        "dna_markdown": final_md,
        "refinement_notes": list(refined.get("refinement_notes") or []),
    }


def start_dna_extraction(channel_id: int) -> str:
    channel = get_channel(channel_id)
    if not channel:
        raise LookupError("Canal não encontrado.")

    files = get_channel_files(channel["slug"])
    refs = [files[slot] for slot in VALID_REF_SLOTS if os.path.isfile(files[slot]) and os.path.getsize(files[slot]) > 0]
    if not refs:
        raise ValueError("Envie ou vincule ao menos um vídeo de referência (ref1, ref2 ou ref3) antes de extrair o DNA.")

    job_id = f"dna_{uuid.uuid4().hex[:12]}"
    create_video_job(
        job_id,
        channel_id,
        tipo="dna",
        status="queued",
        progresso=0.0,
        etapa="na_fila",
        mensagem="Extração de DNA enfileirada.",
    )

    worker_thread = threading.Thread(
        target=_run_dna_worker,
        args=(job_id, int(channel_id)),
        name=f"vf-dna-{job_id}",
        daemon=True,
    )
    worker_thread.start()
    return job_id


def _run_dna_worker(job_id: str, channel_id: int) -> None:
    tmp_dir: Optional[str] = None
    try:
        update_video_job(
            job_id,
            status="running",
            progresso=5.0,
            etapa="iniciando",
            mensagem="Localizando FFmpeg/FFprobe e vídeos de referência...",
            iniciado_em=_utc_now_str(),
            erro=None,
        )

        channel = get_channel(channel_id)
        if not channel:
            raise LookupError("Canal não encontrado durante a extração de DNA.")

        files = get_channel_files(channel["slug"])
        refs = [
            files[slot]
            for slot in VALID_REF_SLOTS
            if os.path.isfile(files[slot]) and os.path.getsize(files[slot]) > 0
        ]
        if not refs:
            raise RuntimeError("Nenhum vídeo de referência (ref1, ref2 ou ref3) encontrado no canal.")

        ffmpeg, ffprobe = localizar_ferramentas()

        update_video_job(
            job_id,
            progresso=15.0,
            etapa="analisando_midia",
            mensagem=f"Analisando duração, FPS, resolução e cortes em {len(refs)} vídeo(s)...",
        )

        refs_info: List[Dict[str, Any]] = []
        telemetries: List[Dict[str, Any]] = []
        for idx, ref_path in enumerate(refs, start=1):
            probe = _probe_video(ffprobe, ref_path)
            cuts = _detect_scene_cuts(ffmpeg, ref_path, probe["duracao_seg"])
            asl = _compute_asl_metrics(probe["duracao_seg"], cuts)
            refs_info.append({"path": ref_path, **probe, **asl})
            try:
                telemetries.append(analyze_video(ref_path))
            except RuntimeError as tel_exc:
                registrar_log(f"[VideoFactory] Telemetria indisponível para {os.path.basename(ref_path)}: {tel_exc}")
            pct = 15.0 + (30.0 * idx / len(refs))
            update_video_job(
                job_id,
                progresso=round(pct, 1),
                etapa="analisando_midia",
                mensagem=f"Vídeo {idx}/{len(refs)} analisado ({asl['total_cortes']} corte(s), ASL {asl['asl_geral_seg']}s).",
            )

        metrics = _aggregate_metrics(refs_info)

        update_video_job(
            job_id,
            progresso=50.0,
            etapa="lendo_video_completo",
            mensagem="Lendo as referências completas (100% dos quadros e áudio)...",
        )
        reads, model_used = _read_refs_with_gemini(channel, metrics, refs, telemetries)
        sheets: List[Dict[str, str]] = []
        if reads:
            raw_llm_response = json.dumps(reads[0], ensure_ascii=False)
        else:
            update_video_job(
                job_id,
                progresso=58.0,
                etapa="gerando_contact_sheets",
                mensagem="Gerando folhas de contato com tempo marcado (1 a 2 quadros por segundo) e tiras de cortes...",
            )
            tmp_dir = tempfile.mkdtemp(prefix=f"vf-dna-{job_id}-")
            for idx, ref_path in enumerate(refs, start=1):
                sheets += temporal_contact_sheets(ref_path, tmp_dir, f"tempo_ref{idx}", max_pages=max(1, 6 // len(refs)))
            classic = _generate_contact_sheets(ffmpeg, refs_info, tmp_dir)
            # As folhas temporais já cobrem a grade geral; das clássicas ficam só as tiras de corte
            sheets += [s for s in classic if s["label"].startswith("Tira")] if sheets else classic
            if not sheets:
                raise RuntimeError("Não foi possível gerar os contact sheets PNG via FFmpeg.")

            update_video_job(
                job_id,
                progresso=68.0,
                etapa="consultando_llm",
                mensagem=f"Enviando {len(sheets)} contact sheet(s) e telemetria para o modelo de visão...",
                checkpoint_json={"contact_sheets": len(sheets), "videos_analisados": len(refs_info)},
            )
            raw_llm_response, model_used = _call_vision_llm(channel, metrics, sheets, telemetries)

        update_video_job(
            job_id,
            progresso=88.0,
            etapa="salvando_dna",
            mensagem="Consolidando e salvando DNA_ANIMACAO.md e dna_config.json...",
        )

        llm_markdown, llm_config = _extract_markdown_and_json(raw_llm_response)
        final_md, final_config = _build_final_dna(
            channel=channel,
            metrics=metrics,
            llm_markdown=llm_markdown,
            llm_config=llm_config,
            model_used=model_used,
            sheets_count=len(sheets),
            continuous=build_continuous_dna(telemetries, reads or [llm_config]),
        )

        final_config_text = json.dumps(final_config, ensure_ascii=False, indent=2)
        write_channel_dna_files(channel["slug"], dna_markdown=final_md, dna_config=final_config)
        update_channel(
            channel_id,
            dna_markdown=final_md,
            dna_config_json=final_config_text,
        )

        update_video_job(
            job_id,
            status="completed",
            progresso=100.0,
            etapa="concluido",
            mensagem="DNA de animação extraído e salvo com sucesso.",
            erro=None,
            concluido_em=_utc_now_str(),
            checkpoint_json={
                "contact_sheets": len(sheets),
                "videos_analisados": len(refs_info),
                "modelo": model_used,
                "asl_geral_seg": metrics["asl_geral_seg"],
                "asl_primeiros_5s_seg": metrics["asl_primeiros_5s_seg"],
            },
        )
        registrar_log(f"[VideoFactory] DNA extraído com sucesso para canal={channel['slug']} job={job_id}")

    except Exception as exc:
        err_msg = str(exc) or type(exc).__name__
        registrar_log(f"[VideoFactory] Falha na extração de DNA job={job_id} canal={channel_id}: {err_msg}")
        update_video_job(
            job_id,
            status="failed",
            etapa="erro",
            mensagem=f"Falha na extração de DNA: {err_msg}",
            erro=err_msg,
            concluido_em=_utc_now_str(),
        )
    finally:
        if tmp_dir and os.path.isdir(tmp_dir):
            shutil.rmtree(tmp_dir, ignore_errors=True)
