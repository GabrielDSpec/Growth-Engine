"""Auditoria automática de qualidade: clipes do Blender (sem custo de API) e vídeo final (Gemini, opcional)."""

import copy
import json
import math
import os
import shutil
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.utils import registrar_log
from core.video_factory.gemini_files import analyze_video_native, flag_enabled, get_gemini_api_key
from core.video_factory.stage_layout_qa import audit_frames, audit_stage_layout, framing_adjustments
from core.video_factory.style_registry import is_dark_style
from core.video_factory.video_telemetry import analyze_video, compact_telemetry

MAX_RETRIES_PER_SCENE = 1
BLACK_RATIO_MAX = 0.25
# Um trecho preto curto some na proporção de um vídeo longo, mas quem assiste vê.
BLACK_SEGMENT_MAX_SEC = 1.0
SILENCE_GAP_MAX_MS = 2000
_LOCOMOTION = {"walk", "run", "sprint", "flee_door", "zombie_walk", "zombie_run"}

ISSUE_LABELS = {
    "black_segment": "trecho com a tela preta",
    "audio_gap": "silêncio longo no áudio",
    "no_audio": "vídeo sem áudio",
    "unwanted_loop": "ação única repetida em ciclo",
    "frozen_locomotion": "imagem congelada durante deslocamento",
    "black_screen": "tela preta",
    "frozen_scene": "imagem parada por tempo demais",
    "short_video": "vídeo mais curto que o roteiro",
    "actor_out_of_frame": "ator fora do quadro",
    "hud_outside_safe": "painel fora da área segura",
    "hud_overlap": "painéis sobrepostos",
    "hud_over_head": "painel cobrindo o rosto",
    "face_under_headline": "rosto sob a manchete",
    "title_too_small": "manchete longa demais",
    "layout_unreadable": "palco da cena ilegível",
    "low_caption_contrast": "legenda pouco legível",
    "cut_at_safe_edge": "texto cortado na borda da área segura",
}
FROZEN_SCENE_MAX_SEC = 6.0


def auto_qa_enabled() -> bool:
    return flag_enabled("VF_AUTO_QA", True)


def _lead(spec: Dict[str, Any]) -> Dict[str, Any]:
    chars = [c for c in (spec.get("characters") or ()) if isinstance(c, dict)]
    return chars[0] if chars else {}


def _motion_window_sec(spec: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    """Trecho em que algum ator deveria estar se deslocando pelo cenário."""
    fps = float(spec.get("fps") or 24)
    frames: List[float] = []
    for char in spec.get("characters") or ():
        wps = (char or {}).get("path_waypoints") or []
        for a, b in zip(wps, wps[1:]):
            if math.hypot(float(b["gx"]) - float(a["gx"]), float(b["gy"]) - float(a["gy"])) > 0.05:
                frames += [float(a["frame"]), float(b["frame"])]
    return ((min(frames) - 1) / fps, max(frames) / fps) if frames else None


def audit_scene_clip(mp4_path: str, spec: Dict[str, Any]) -> Dict[str, Any]:
    """Audita 100% dos quadros de um clipe de cena, comparando o que se vê com o que o spec pede."""
    tel = analyze_video(mp4_path, include_audio=False)
    defects = tel["defects"]
    issues: List[Dict[str, Any]] = []

    if defects["black_frame_ratio"] > BLACK_RATIO_MAX:
        issues.append({"code": "black_screen", "detail": f"{defects['black_frame_ratio'] * 100:.0f}% dos quadros pretos"})

    one_shot = any(isinstance(b, dict) and b.get("one_shot") for b in (_lead(spec).get("beats") or ()))
    period = defects["detected_loop_period_s"]
    if one_shot and period:
        issues.append({"code": "unwanted_loop", "detail": f"repetição a cada {period:.2f}s"})

    window = _motion_window_sec(spec)
    if window:
        for seg in defects["frozen_segments"]:
            overlap = min(seg["end_s"], window[1]) - max(seg["start_s"], window[0])
            if overlap > 0.8:
                issues.append({"code": "frozen_locomotion", "detail": f"parado de {seg['start_s']:.1f}s a {seg['end_s']:.1f}s", "start_s": seg["start_s"]})
                break
    for issue in issues:
        issue["label"] = ISSUE_LABELS[issue["code"]]
    return {
        "passed": not issues,
        "issues": issues,
        "frames_analyzed": tel["frames_analyzed"],
        "defects": defects,
        "motion": tel["motion"]["proportions"],
    }


def _idle_beat(spec: Dict[str, Any], frame: int, idle_path: str) -> Dict[str, Any]:
    total = max(2, int(spec.get("loop_frames") or spec.get("duration_frames") or 48))
    last = (_lead(spec).get("beats") or [{}])[-1]
    return {
        "at": round((frame - 1) / float(total - 1), 3),
        "start_frame": int(frame),
        "action": "idle_alert",
        "facing": "camera_3_4",
        "facing_deg": float(last.get("facing_deg") or _lead(spec).get("facing_deg") or -125.0),
        "hazard": last.get("hazard") or "none",
        "hand_item": last.get("hand_item") or "none",
        "hand_item_gear": last.get("hand_item_gear"),
        "native_anim_path": idle_path,
        "one_shot": False,
        "lock_standing_height": True,
        "cell_offset": [0, 0],
    }


def remediate_spec(spec: Dict[str, Any], issues: List[Dict[str, Any]], idle_path: str = "") -> Tuple[Dict[str, Any], List[str]]:
    """Correção determinística do spec para os problemas encontrados; devolve `(novo spec, ações aplicadas)`."""
    fixed = copy.deepcopy(spec)
    actions: List[str] = []
    codes = {i["code"] for i in issues}
    lead = _lead(fixed)
    beats = [b for b in (lead.get("beats") or ()) if isinstance(b, dict)]
    total = max(2, int(fixed.get("loop_frames") or fixed.get("duration_frames") or 48))

    if "unwanted_loop" in codes:
        fixed.update(no_loop=True, render_mode="process")
        kept: List[Dict[str, Any]] = []
        for beat in beats:
            if kept and beat.get("one_shot") and beat.get("action") == kept[-1].get("action"):
                continue
            kept.append(beat)
        beats = kept
        actions.append("no_loop")
        if idle_path and beats and beats[-1].get("one_shot"):
            frame = min(total - 4, max(int(beats[-1].get("start_frame") or 1) + 12, int(total * 0.6)))
            if frame > int(beats[-1].get("start_frame") or 1) + 4:
                beats.append(_idle_beat(fixed, frame, idle_path))
                actions.append("transicao_idle_alert")

    if "frozen_locomotion" in codes:
        for char in fixed.get("characters") or ():
            for beat in (char or {}).get("beats") or ():
                if isinstance(beat, dict) and str(beat.get("action") or "") in _LOCOMOTION:
                    beat["one_shot"] = False
        actions.append("locomocao_em_ciclo")
        wps = lead.get("path_waypoints") or []
        arrival = int(wps[-1]["frame"]) if wps else 0
        if idle_path and beats and 4 < arrival < total - 6 and beats[-1].get("action") in _LOCOMOTION:
            beats.append(_idle_beat(fixed, arrival, idle_path))
            actions.append("transicao_idle_alert")
        fixed["camera_follow_enabled"] = True

    if "black_screen" in codes:
        # Recuo da câmera centrado no protagonista e luz mínima garantida
        fixed["camera_zoom_mult"] = round(min(1.25, float(fixed.get("camera_zoom_mult") or 1.0) * 1.2), 3)
        if lead.get("cell"):
            fixed["camera_focus_cell"] = [float(lead["cell"][0]), float(lead["cell"][1])]
        fixed["power_out"] = False
        if fixed.get("lighting") == "flashlight_dark":
            fixed["lighting"] = "warm_indoor" if fixed.get("is_interior", True) else "night_street"
        actions += ["recuo_camera", "luz_minima"]

    if beats:
        lead["beats"] = beats
    fixed["auto_qa_retry"] = int(spec.get("auto_qa_retry") or 0) + 1
    return fixed, actions


def audit_and_fix_scene(
    mp4_path: str,
    spec_path: str,
    rerender: Callable[[str], bool],
    idle_path: str = "",
) -> Dict[str, Any]:
    """Audita o clipe e, se preciso, corrige o spec e refaz só esta cena (no máximo uma vez).

    O clipe original volta ao lugar se a nova versão falhar ou não resolver nada.
    """
    row: Dict[str, Any] = {"clip": os.path.basename(mp4_path), "status": "ok", "retries": 0, "issues": [], "actions": []}
    try:
        with open(spec_path, "r", encoding="utf-8") as fh:
            spec = json.load(fh)
        first = audit_scene_clip(mp4_path, spec)
    except Exception as exc:
        return {**row, "status": "nao_auditado", "error": str(exc)[:200]}
    row["frames_analyzed"] = first["frames_analyzed"]
    row["issues"] = first["issues"]
    if first["passed"]:
        return row
    if int(spec.get("auto_qa_retry") or 0) >= MAX_RETRIES_PER_SCENE:
        return {**row, "status": "pendente"}

    fixed, row["actions"] = remediate_spec(spec, first["issues"], idle_path=idle_path)
    side_files = [mp4_path, f"{mp4_path}.loop_meta.json", f"{mp4_path}.anchor_meta.json", spec_path]
    backups = [(p, f"{p}.antes_qa") for p in side_files if os.path.isfile(p)]
    for src, dst in backups:
        shutil.copyfile(src, dst)
    row["retries"] = 1
    after: Optional[Dict[str, Any]] = None
    try:
        with open(spec_path, "w", encoding="utf-8") as fh:
            json.dump(fixed, fh, ensure_ascii=False, indent=2)
        if rerender(spec_path):
            after = audit_scene_clip(mp4_path, fixed)
    except Exception as exc:
        row["error"] = str(exc)[:200]
    improved = after is not None and len(after["issues"]) < len(first["issues"])
    for src, dst in backups:
        if improved:
            os.remove(dst)
        else:
            os.replace(dst, src)
    row["issues_after"] = after["issues"] if after else None
    row["status"] = ("corrigido" if after and after["passed"] else "melhorado") if improved else "mantido_original"
    return row


def build_auto_qa_report(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Resumo por job gravado em `job_meta.json → auto_qa_report`."""
    return {
        "enabled": True,
        "scenes_audited": sum(1 for r in rows if r["status"] != "nao_auditado"),
        "scenes_with_issues": sum(1 for r in rows if r["issues"]),
        "scenes_fixed": sum(1 for r in rows if r["status"] in ("corrigido", "melhorado")),
        "total_retries": sum(int(r["retries"]) for r in rows),
        "max_retries_per_scene": MAX_RETRIES_PER_SCENE,
        "scenes": rows,
    }


def audit_universal_render(mp4_path: str, props: Dict[str, Any]) -> Dict[str, Any]:
    """Lê 100% dos quadros do MP4 de `UniversalStyleVideo` e distribui os defeitos por cena.

    O render é determinístico: refazer daria o mesmo resultado, então aqui o defeito é relatado, não corrigido.
    Nunca derruba o job.
    """
    if not auto_qa_enabled():
        return {}
    try:
        telemetry = analyze_video(mp4_path, transcript=" ".join(c["text"] for c in props.get("captions") or ()))
    except Exception as exc:
        registrar_log(f"[VideoFactory] Auto-QA do vídeo final não conseguiu ler o MP4: {exc}")
        return {"enabled": True, "status": "erro", "detail": str(exc)[:300], "scenes": []}

    fps = float(props["fps"])
    defects = telemetry["defects"]
    video_issues = []
    if defects["black_frame_ratio"] > BLACK_RATIO_MAX and not is_dark_style(props.get("styleId")):
        video_issues.append({"code": "black_screen", "value": defects["black_frame_ratio"]})
    elif defects.get("max_black_sec", 0) > BLACK_SEGMENT_MAX_SEC and not is_dark_style(props.get("styleId")):
        video_issues.append({"code": "black_segment", "value": defects.get("max_black_sec", 0)})
    audio = telemetry.get("audio") or {}
    if props.get("audioSrc") and audio.get("has_audio") is False:
        video_issues.append({"code": "no_audio", "value": 0})
    elif (audio.get("max_silence_ms") or 0) > SILENCE_GAP_MAX_MS:
        video_issues.append({"code": "audio_gap", "value": audio.get("max_silence_ms")})
    if telemetry["duration_s"] < props["durationInFrames"] / fps - 0.5:
        video_issues.append({"code": "short_video", "value": telemetry["duration_s"]})

    vertical = props.get("aspectRatio", "9:16") != "16:9"
    framing = audit_stage_layout(props["scenes"], vertical)
    seen = audit_frames(mp4_path, props)

    rows = []
    for scene in props["scenes"]:
        start = scene["start_frame"] / fps
        end = start + scene["duration_frames"] / fps
        frozen = max(
            [min(end, seg["end_s"]) - max(start, seg["start_s"]) for seg in defects["frozen_segments"]] or [0.0]
        )
        issues = [{"code": "frozen_scene", "value": round(frozen, 2)}] if frozen > FROZEN_SCENE_MAX_SEC else []
        issues += framing.get(scene["id"], []) + seen.get(scene["id"], [])
        rows.append({"scene_id": scene["id"], "status": "com_alerta" if issues else "ok", "issues": issues, "retries": 0})
    report = build_auto_qa_report(rows)
    report["framing_adjusted"] = framing_adjustments(props["scenes"], vertical)
    report.update({"status": "com_alerta" if video_issues or report["scenes_with_issues"] else "ok", "video_issues": video_issues, "telemetry": compact_telemetry(telemetry)})
    if report["status"] != "ok":
        found = [i["code"] for i in video_issues] + [i["code"] for r in rows for i in r["issues"]]
        registrar_log(f"[VideoFactory] Auto-QA do vídeo final: {', '.join(ISSUE_LABELS[c] for c in found)}.")
    return report


# ---------------------------------------------------------------------------
# Vídeo final (Gemini, opcional)
# ---------------------------------------------------------------------------


def _director_prompt(script: Dict[str, Any], telemetry: Optional[Dict[str, Any]]) -> str:
    scenes = [
        {"id": s.get("id"), "narration": s.get("narration"), "acao": (s.get("director") or {}).get("character_action")}
        for s in (script.get("scenes") or ())
        if isinstance(s, dict)
    ]
    return (
        "Você é diretor de qualidade de vídeos curtos. Assista ao vídeo inteiro, com áudio, e compare com o roteiro.\n"
        f"Roteiro: {json.dumps({'title': script.get('title'), 'scenes': scenes}, ensure_ascii=False)}\n"
        f"Telemetria medida quadro a quadro: {json.dumps(telemetry or {}, ensure_ascii=False)}\n"
        "Aponte apenas problemas realmente visíveis ou audíveis, com o tempo em segundos. Responda SOMENTE com este JSON:\n"
        '{"nota_geral": 0, "gancho_ok": true, "coerencia_narracao_imagem": 0, '
        '"problemas": [{"inicio_s": 0.0, "cena": "id", "gravidade": "alta|media|baixa", "descricao": "..."}], '
        '"pontos_fortes": ["..."], "recomendacoes": ["..."]}\n'
        "As notas vão de 0 a 10. Escreva em português do Brasil."
    )


def audit_final_video_multimodal(
    video_mp4: str,
    script_json: Any,
    enabled: Optional[bool] = None,
    client: Optional[Any] = None,
) -> Dict[str, Any]:
    """Parecer de direção sobre o vídeo final via Gemini Files API.

    Opcional: exige `GEMINI_API_KEY` e pode ser desligado com `VF_QA_DIRECTOR=0`. Nunca derruba o job.
    """
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    active = flag_enabled("VF_QA_DIRECTOR", True) if enabled is None else bool(enabled)
    if not active:
        return {"status": "desligado", "checked_at": stamp}
    if client is None and not get_gemini_api_key():
        return {"status": "sem_chave", "detail": "Defina GEMINI_API_KEY no .env para ativar o parecer do vídeo final.", "checked_at": stamp}
    script = script_json
    if isinstance(script, str):
        try:
            if os.path.isfile(script):
                with open(script, "r", encoding="utf-8") as fh:
                    script = json.load(fh)
            else:
                script = json.loads(script)
        except (OSError, ValueError):
            script = {}
    try:
        narration = " ".join(str(s.get("narration") or "") for s in ((script or {}).get("scenes") or ()) if isinstance(s, dict))
        telemetry = compact_telemetry(analyze_video(video_mp4, transcript=narration))
        verdict, model = analyze_video_native(video_mp4, _director_prompt(script or {}, telemetry), client=client)
        return {"status": "ok", "model": model, "checked_at": stamp, "telemetry": telemetry, "report": verdict}
    except Exception as exc:
        registrar_log(f"[VideoFactory] Parecer do vídeo final indisponível: {exc}")
        return {"status": "erro", "detail": str(exc)[:300], "checked_at": stamp}
