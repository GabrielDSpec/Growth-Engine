import json
import os
import re
import shutil
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.database import get_connection
from core.utils import registrar_log
from core.video_factory import logic_gate
from core.video_factory.checkpoints import (
    compute_render_fingerprint,
    compute_scene_hash,
    compute_scenes_fingerprint,
    default_checkpoint,
    invalidate_from_stage,
    load_checkpoint,
    reconcile_script_scene_hashes,
    save_checkpoint,
    summarize_checkpoint,
)
from core.video_factory import pixar_provider
from core.video_factory.remotion_renderer import get_job_render_dir, get_render_root, render_video_with_remotion
from core.video_factory.script_generator import (
    build_demo_script,
    generate_multiplatform_metadata,
    generate_script,
    get_template_info,
    normalize_script,
    regenerate_script_tail,
)
from core.video_factory.script_guard import validate_script
from core.video_factory.script_planner import DURATION_PROFILES, SCRIPT_STRUCTURES, resolve_profile, trim_to_duration
from core.video_factory.social_publishers import (
    get_valid_targets_for_format,
    retry_failed_platforms,
    start_multiplatform_publish_async,
)
from core.video_factory.storage import (
    add_topic_history,
    create_video_job,
    enrich_video_job,
    get_channel,
    get_channel_files,
    get_video_job,
    list_channel_assets,
    normalize_protagonist_character_id,
    normalize_scene_mode,
    normalize_video_format,
    pixar_drive_ready,
    pixar_root_path,
    update_video_job,
    write_job_meta,
)
from core.video_factory.asset_resolver import prepare_places, prepare_props, prepare_set_pieces, write_credits
from core.video_factory.comfy_assets import prepare_comfy_assets
from core.video_factory.backdrop_generator import prepare_backdrops
from core.video_factory.grounding import link_continuous_scenes, prepare_sets_3d
from core.video_factory import on_demand
from core.video_factory.semantic_manifest import build_manifest, is_current
from core.video_factory.cast_manager import apply_cast
from core.video_factory.motion_provider import MoMaskProvider
from core.video_factory.packsmith_bridge import prepare_packs
from core.video_factory.stage_layout_qa import audit_semantic_coherence, audit_stage_layout
from core.video_factory.style_registry import (
    UNIVERSAL_TEMPLATE_ID,
    apply_style_to_script,
    get_style,
    normalize_style_id,
    resolve_style_id,
    supports_stage,
)
from core.video_factory.tts_engine import (
    DEFAULT_RATE,
    DEFAULT_VOICE,
    mix_and_normalize_audio,
    synthesize_script_audio,
)
from core.video_factory.video_qa_auditor import audit_final_video_multimodal
from core.video_factory.voice_cloner import load_voice_profile
from core.video_factory.wan_provider import Wan22Provider, normalize_wan_mode
from core.video_factory.youtube_publisher import start_publish_job_async

_ACTIVE_JOBS_GUARD = threading.Lock()
_ACTIVE_JOB_IDS = set()
_AUTO_RESUME_TIMERS: Dict[str, threading.Timer] = {}


def _resolve_effective_scene_mode(
    raw_scene_mode: Optional[str],
    template_type: str,
    protagonist_character_id: Optional[str] = None,
    script_obj: Optional[Dict[str, Any]] = None,
) -> str:
    """Promove automaticamente para `pz_cutscene` no template PZ quando há protagonista ou `scene['director']`."""
    mode = normalize_scene_mode(raw_scene_mode)
    if str(template_type or "").strip().lower() != "pz_3d_isometric":
        return mode
    has_prot = bool(str(protagonist_character_id or "").strip())
    scenes = (script_obj or {}).get("scenes") if isinstance(script_obj, dict) else []
    has_director = any(isinstance(sc, dict) and isinstance(sc.get("director"), dict) for sc in (scenes or []))
    if mode == "realistic" and (has_prot or has_director):
        registrar_log(
            "[VideoFactory] Promoção automática de scene_mode: 'realistic' -> 'pz_cutscene' "
            f"(protagonista={has_prot}, director={has_director})."
        )
        return "pz_cutscene"
    return mode


def _is_auto_resume_enabled() -> bool:
    return os.environ.get("VF_AUTO_RESUME_ENABLED", "1").strip().lower() not in {"0", "false", "no", "off"}


def _get_auto_resume_max_retries() -> int:
    raw = os.environ.get("VF_AUTO_RESUME_MAX_RETRIES", "3").strip()
    try:
        return max(0, min(10, int(raw)))
    except ValueError:
        return 3


def _get_auto_resume_backoff_seconds(attempt_num: int) -> float:
    raw = os.environ.get("VF_AUTO_RESUME_BACKOFF_SEC", "15,45,90").strip()
    values: List[float] = []
    for part in raw.split(","):
        p = part.strip()
        if not p:
            continue
        try:
            values.append(max(0.02, float(p)))
        except ValueError:
            continue
    if not values:
        values = [15.0, 45.0, 90.0]
    idx = max(0, min(attempt_num - 1, len(values) - 1))
    return values[idx]


def _cancel_timer_locked(job_id: str) -> None:
    timer = _AUTO_RESUME_TIMERS.pop(job_id, None)
    if timer is not None:
        try:
            timer.cancel()
        except Exception:
            pass


def cancel_auto_resume(job_id: str) -> Dict[str, Any]:
    """Cancela qualquer auto-retomada pendente de um job (caso o usuário queira parar)."""
    raw_job = get_video_job(job_id)
    if not raw_job:
        raise LookupError("Job não encontrado.")
    with _ACTIVE_JOBS_GUARD:
        _cancel_timer_locked(job_id)
    write_job_meta(raw_job, {"auto_resume_cancelled": True, "next_auto_resume_at": ""})
    if str(raw_job.get("status") or "").lower() == "retomando_auto":
        update_video_job(
            job_id,
            status="erro",
            etapa="erro",
            mensagem="Auto-retomada cancelada manualmente.",
        )
    return {"ok": True, "job_id": job_id, "job": enrich_video_job(get_video_job(job_id))}


def _schedule_auto_resume_timer(job_id: str, delay_sec: float) -> None:
    def _fire() -> None:
        with _ACTIVE_JOBS_GUARD:
            _AUTO_RESUME_TIMERS.pop(job_id, None)
        try:
            raw = get_video_job(job_id)
            if not raw:
                return
            if str(raw.get("status") or "").lower() != "retomando_auto":
                return
            if is_job_running_now(job_id):
                return
            registrar_log(f"[VideoFactory] Auto-retomada disparada para job={job_id} a partir do último checkpoint.")
            resume_video_production(job_id, from_stage=None, sync=False, reset_auto_attempts=False)
        except Exception as exc:
            registrar_log(f"[VideoFactory] Falha ao disparar auto-retomada de job={job_id}: {exc}")

    with _ACTIVE_JOBS_GUARD:
        _cancel_timer_locked(job_id)
        t = threading.Timer(delay_sec, _fire)
        t.name = f"vf-autoretry-{job_id}"
        t.daemon = True
        _AUTO_RESUME_TIMERS[job_id] = t
        t.start()


def recover_and_auto_resume_vf_jobs(
    include_stuck_running: bool = False,
    sync: bool = False,
) -> Dict[str, Any]:
    """Watchdog de recuperação automática: retoma jobs interrompidos no boot ou aguardando auto-retomada."""
    if not _is_auto_resume_enabled():
        return {"resumed": [], "pending_wait": [], "skipped_busy": False}

    with _ACTIVE_JOBS_GUARD:
        if len(_ACTIVE_JOB_IDS) > 0:
            return {"resumed": [], "pending_wait": [], "skipped_busy": True}

    statuses = ["retomando_auto"]
    if include_stuck_running:
        statuses.extend(["queued", "running", "em_progresso"])
    placeholders = ", ".join(["?"] * len(statuses))

    conn = get_connection()
    try:
        rows = conn.execute(
            f"""
            SELECT job_id, status FROM vf_video_jobs
            WHERE tipo <> 'dna' AND status IN ({placeholders})
            ORDER BY atualizado_em ASC
            """,
            tuple(statuses),
        ).fetchall()
    finally:
        conn.close()

    now_utc = datetime.now(timezone.utc)
    resumed: List[str] = []
    pending_wait: List[str] = []

    for row in rows:
        jid = str(row["job_id"])
        st = str(row["status"] or "").lower()
        if is_job_running_now(jid):
            continue

        raw_job = get_video_job(jid)
        if not raw_job:
            continue
        enriched = enrich_video_job(raw_job)
        meta = enriched.get("job_meta") or {}
        if meta.get("auto_resume_cancelled"):
            continue

        if st == "retomando_auto":
            next_at_raw = str(meta.get("next_auto_resume_at") or "").strip()
            if next_at_raw:
                try:
                    dt = datetime.fromisoformat(next_at_raw.replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    if dt > now_utc:
                        pending_wait.append(jid)
                        continue
                except ValueError:
                    pass

        try:
            registrar_log(
                f"[VideoFactory] Recuperação automática retomando job={jid} (status anterior={st}) do último checkpoint."
            )
            resume_video_production(jid, from_stage=None, sync=sync, reset_auto_attempts=False)
            resumed.append(jid)
            # Retoma no máximo 1 render pesado por vez para proteger CPU/GPU
            if not sync:
                break
        except Exception as exc:
            registrar_log(f"[VideoFactory] Erro ao recuperar automaticamente job={jid}: {exc}")

    return {"resumed": resumed, "pending_wait": pending_wait, "skipped_busy": False}


def _utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _acquire_job_run(job_id: str) -> bool:
    with _ACTIVE_JOBS_GUARD:
        if job_id in _ACTIVE_JOB_IDS:
            return False
        _ACTIVE_JOB_IDS.add(job_id)
        return True


def _release_job_run(job_id: str) -> None:
    with _ACTIVE_JOBS_GUARD:
        _ACTIVE_JOB_IDS.discard(job_id)


def is_job_running_now(job_id: str) -> bool:
    with _ACTIVE_JOBS_GUARD:
        return job_id in _ACTIVE_JOB_IDS


def _read_credits(job_dir: str) -> str:
    try:
        with open(os.path.join(job_dir, "credits.txt"), encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return ""


def _discover_channel_broll(channel_slug: str) -> Dict[str, str]:
    assets = list_channel_assets(channel_slug)
    broll: Dict[str, str] = {}
    for item in assets.get("brolls") or []:
        path = item.get("path") or ""
        if path and os.path.isfile(path) and os.path.getsize(path) > 0:
            tag = item.get("tag") or ""
            stem = os.path.splitext(item.get("filename") or "")[0]
            if tag:
                broll[tag] = path
            if stem:
                broll[stem] = path
            broll.setdefault("default", path)

    files = get_channel_files(channel_slug)
    for slot in ("ref1", "ref2", "ref3"):
        path = files.get(slot, "")
        if path and os.path.isfile(path) and os.path.getsize(path) > 0:
            broll.setdefault(slot, path)
    return broll


def _select_channel_bgm(channel_slug: str, preferred_filename: Optional[str] = None) -> Optional[str]:
    assets = list_channel_assets(channel_slug)
    bgm_list = assets.get("bgm") or []
    if not bgm_list:
        return None
    if preferred_filename:
        for item in bgm_list:
            if item.get("filename") == preferred_filename:
                return item.get("path")
    return bgm_list[0].get("path")


def _uses_scene_images(style_id: Any) -> bool:
    """Estilo cujas cenas são imagens geradas (`pixar_3d`), com raiz própria no HD externo."""
    return bool(style_id) and get_style(style_id).get("image_source") == "comfy_sfw"


def _in_pixar_root(path: str) -> bool:
    return bool(path) and Path(path).resolve().is_relative_to(Path(pixar_root_path()).resolve())


def _worker_job_dir(job_id: str, channel_slug: str) -> str:
    """A pasta `pixar_3d` gravada na criação manda; os demais estilos seguem na raiz padrão."""
    stored = get_video_job(job_id)
    saved = str((enrich_video_job(stored).get("checkpoint") or {}).get("job_dir") or "") if stored else ""
    if not _in_pixar_root(saved):
        return get_job_render_dir(channel_slug, job_id)
    if not pixar_drive_ready():
        raise ValueError("HD externo não conectado: este job está no HD. Conecte-o e retome; nada foi gravado no C:.")
    return saved


def _resolve_job_dir(raw_job: Dict[str, Any], channel: Dict[str, Any]) -> str:
    enriched = enrich_video_job(raw_job)
    job_dir = (enriched.get("checkpoint") or {}).get("job_dir") or ""
    if not job_dir and enriched.get("caminho_mp4"):
        job_dir = os.path.dirname(enriched["caminho_mp4"])
    if not job_dir:
        job_dir = get_job_render_dir(channel["slug"], raw_job["job_id"])
    os.makedirs(job_dir, exist_ok=True)
    return job_dir


def _build_voice_hash_cfg(channel: Dict[str, Any], voice_id: Optional[str] = None) -> tuple:
    prof = load_voice_profile(channel, override_voice_id=voice_id)
    provider = str(prof.get("provider") or "edge_tts").strip().lower()
    cfg = {
        "voice_id": str(voice_id or prof.get("voice_id") or "").strip(),
        "voice": str(channel.get("voz_tts") or DEFAULT_VOICE).strip() or DEFAULT_VOICE,
        "rate": str(channel.get("velocidade_voz") or DEFAULT_RATE).strip() or DEFAULT_RATE,
        "ref_text": prof.get("ref_text", ""),
        "style_prompt": prof.get("style_prompt", ""),
        "lora_path": prof.get("lora_path", ""),
        "cfg_value": prof.get("cfg_value"),
        "inference_steps": prof.get("inference_steps"),
    }
    return provider, cfg


def start_video_production(
    channel_id: int,
    tema: str,
    template_type: str = "dna_2d",
    modo_teste_rapido: bool = False,
    roteiro_manual: Optional[Any] = None,
    bgm_filename: Optional[str] = None,
    visual_preset: Optional[str] = None,
    shader_overrides: Optional[Dict[str, Any]] = None,
    video_format: Optional[str] = None,
    duracao_alvo_seg: Optional[int] = None,
    publish_targets: Optional[List[str]] = None,
    pause_after_script: bool = False,
    anti_hallucination: bool = True,
    sync: bool = False,
    auto_resume: Optional[bool] = None,
    voice_id: Optional[str] = None,
    render_engine: Optional[str] = "auto",
    scene_mode: Optional[str] = None,
    force_blender: bool = False,
    protagonist_character_id: Optional[str] = None,
    style_id: Optional[str] = None,
    wan_mode: Optional[str] = None,
    script_structure: Optional[str] = None,
    duration_profile: Optional[str] = None,
    briefing: str = "",
) -> str:
    """Cria job em vf_video_jobs e dispara a pipeline resumível com checkpoints granulares."""
    channel = get_channel(int(channel_id))
    if not channel:
        raise LookupError("Canal não encontrado.")

    tpl = get_template_info(template_type)
    vfmt = normalize_video_format(video_format, aspect_ratio=channel.get("formato"))
    allowed_targets = get_valid_targets_for_format(vfmt)
    if publish_targets is not None:
        cleaned_targets = [
            str(t).strip().lower()
            for t in publish_targets
            if str(t).strip().lower() in allowed_targets
        ]
        final_targets = cleaned_targets or ["youtube"]
    else:
        final_targets = ["youtube"]

    tema_clean = str(tema or "").strip()

    parsed_manual: Optional[Dict[str, Any]] = None
    if roteiro_manual is not None and str(roteiro_manual).strip():
        parsed_manual = normalize_script(roteiro_manual, tema=tema_clean, template_type=tpl["id"])
        if not tema_clean:
            tema_clean = parsed_manual["title"]

    if not tema_clean:
        raise ValueError("Informe o tema do vídeo (ou forneça um roteiro JSON manual).")

    eff_style_id = _resolve_job_style(
        tpl["id"], style_id, _raw_script_style(roteiro_manual), _channel_style(channel)
    )
    if parsed_manual is not None and eff_style_id:
        parsed_manual = apply_style_to_script(parsed_manual, eff_style_id)

    plan_opts: Dict[str, str] = {}
    if tpl["id"] == UNIVERSAL_TEMPLATE_ID:
        structure = str(script_structure or "").strip().lower()
        plan_opts = {
            "script_structure": structure if structure in SCRIPT_STRUCTURES else SCRIPT_STRUCTURES[0],
            "duration_profile": resolve_profile(duration_profile, vfmt),
            "briefing": str(briefing or "").strip()[:4000],
        }

    if _uses_scene_images(eff_style_id):
        # Recusa antes de criar pasta ou job: sem HD ou ComfyUI não há o que produzir.
        pixar_provider.require_ready()

    job_id = f"vid_{uuid.uuid4().hex[:12]}"
    job_dir = get_job_render_dir(channel["slug"], job_id, eff_style_id)
    job_meta_path = os.path.join(job_dir, "job_meta.json")

    eff_protagonist_id = normalize_protagonist_character_id(
        protagonist_character_id if protagonist_character_id is not None else channel.get("protagonist_character_id")
    )
    eff_scene_mode = _resolve_effective_scene_mode(
        scene_mode or channel.get("scene_mode"),
        tpl["id"],
        protagonist_character_id=eff_protagonist_id,
        script_obj=parsed_manual,
    )

    initial_cp_db = {
        "template_type": tpl["id"],
        "composition_id": tpl["composition_id"],
        "video_format": vfmt,
        "duracao_alvo_seg": int(duracao_alvo_seg) if duracao_alvo_seg else None,
        "publish_targets": final_targets,
        "modo_teste_rapido": bool(modo_teste_rapido),
        "pause_after_script": bool(pause_after_script),
        "anti_hallucination": bool(anti_hallucination),
        "bgm_filename": bgm_filename or "",
        "voice_id": str(voice_id or "").strip(),
        "render_engine": str(render_engine or "auto").strip().lower(),
        "scene_mode": eff_scene_mode,
        "protagonist_character_id": eff_protagonist_id,
        "force_blender": bool(force_blender),
        "visual_preset": str(visual_preset or "").strip().lower(),
        "style_id": eff_style_id,
        "wan_mode": normalize_wan_mode(wan_mode),
        "shader_overrides": shader_overrides or {},
        **plan_opts,
        "job_dir": job_dir,
        "job_meta_path": job_meta_path,
    }

    create_video_job(
        job_id,
        int(channel_id),
        tipo=tpl["id"],
        status="queued",
        progresso=0.0,
        etapa="na_fila",
        mensagem=f"Produção enfileirada ({tpl['nome']} · {'Curto 9:16' if vfmt == 'short_9_16' else 'Longo 16:9'}).",
        tema=tema_clean,
        checkpoint_json=initial_cp_db,
    )

    with open(job_meta_path, "w", encoding="utf-8") as handle:
        json.dump(
            {
                "job_id": job_id,
                "channel_id": int(channel_id),
                "channel_slug": channel["slug"],
                "tema": tema_clean,
                "template_type": tpl["id"],
                "composition_id": tpl["composition_id"],
                "video_format": vfmt,
                "duracao_alvo_seg": int(duracao_alvo_seg) if duracao_alvo_seg else None,
                "publish_targets": final_targets,
                "publish_results": {},
                "modo_teste_rapido": bool(modo_teste_rapido),
                "pause_after_script": bool(pause_after_script),
                "anti_hallucination": bool(anti_hallucination),
                "bgm_filename": bgm_filename or "",
                "voice_id": str(voice_id or "").strip(),
                "render_engine": str(render_engine or "auto").strip().lower(),
                "scene_mode": eff_scene_mode,
                "protagonist_character_id": eff_protagonist_id,
                "force_blender": bool(force_blender),
                "visual_preset": str(visual_preset or "").strip().lower(),
                "style_id": eff_style_id,
                "wan_mode": normalize_wan_mode(wan_mode),
                "shader_overrides": shader_overrides or {},
                **plan_opts,
            },
            handle,
            ensure_ascii=False,
            indent=2,
        )

    effective_auto_resume = (not sync) if auto_resume is None else bool(auto_resume)

    args = (
        job_id,
        int(channel_id),
        tema_clean,
        tpl["id"],
        bool(modo_teste_rapido),
        parsed_manual,
        bgm_filename,
        visual_preset,
        shader_overrides,
        vfmt,
        int(duracao_alvo_seg) if duracao_alvo_seg else None,
        final_targets,
        bool(pause_after_script),
        bool(anti_hallucination),
        False,
        effective_auto_resume,
        str(voice_id or "").strip() or None,
        str(render_engine or "auto").strip().lower(),
        eff_scene_mode,
        bool(force_blender),
        eff_protagonist_id,
    )

    if sync:
        _run_video_pipeline_worker(*args)
    else:
        worker = threading.Thread(
            target=_run_video_pipeline_worker,
            args=args,
            name=f"vf-prod-{job_id}",
            daemon=True,
        )
        worker.start()
    return job_id


def resume_video_production(
    job_id: str,
    from_stage: Optional[str] = None,
    sync: bool = False,
    reset_auto_attempts: bool = True,
    auto_resume: Optional[bool] = None,
    force_render: bool = False,
) -> Dict[str, Any]:
    """Retoma um job exatamente do último checkpoint válido (ou a partir de `from_stage`).

    `force_render` é o "renderizar mesmo assim" de um roteiro bloqueado pela trava de lógica.
    """
    raw_job = get_video_job(job_id)
    if not raw_job:
        raise LookupError("Job não encontrado.")
    if is_job_running_now(job_id):
        raise ValueError("Este job já está em execução no momento.")

    with _ACTIVE_JOBS_GUARD:
        _cancel_timer_locked(job_id)

    enriched = enrich_video_job(raw_job)
    channel = get_channel(int(raw_job["channel_id"]), enriched=True)
    if not channel:
        raise LookupError("Canal do job não encontrado.")

    job_dir = _resolve_job_dir(raw_job, channel)
    if from_stage:
        invalidate_from_stage(job_dir, from_stage)

    if force_render:
        script_path = os.path.join(job_dir, "script.json")
        if not os.path.isfile(script_path):
            raise ValueError("Não há roteiro salvo para renderizar mesmo assim.")
        with open(script_path, "r", encoding="utf-8", errors="replace") as handle:
            write_job_meta(raw_job, {"force_render": logic_gate.fingerprint(json.load(handle))})

    if reset_auto_attempts:
        write_job_meta(raw_job, {"auto_resume_attempts": 0, "auto_resume_cancelled": False, "next_auto_resume_at": ""})

    meta = enriched.get("job_meta") or {}
    cp_db = enriched.get("checkpoint") or {}
    tpl_id = str(enriched.get("template_type") or meta.get("template_type") or raw_job.get("tipo") or "dna_2d")
    tpl = get_template_info(tpl_id)
    tema = str(meta.get("tema") or raw_job.get("tema") or enriched.get("yt_title") or "Vídeo").strip()
    vfmt = normalize_video_format(
        meta.get("video_format") or cp_db.get("video_format"),
        aspect_ratio=channel.get("formato"),
    )
    dur_alvo = meta.get("duracao_alvo_seg") or cp_db.get("duracao_alvo_seg")
    publish_targets = enriched.get("publish_targets") or ["youtube"]
    modo_teste_rapido = bool(meta.get("modo_teste_rapido", cp_db.get("modo_teste_rapido", False)))
    anti_hallucination = bool(meta.get("anti_hallucination", cp_db.get("anti_hallucination", True)))
    bgm_filename = meta.get("bgm_filename") or cp_db.get("bgm_filename") or None
    voice_id = meta.get("voice_id") or cp_db.get("voice_id") or None
    render_engine = meta.get("render_engine") or cp_db.get("render_engine") or "auto"
    scene_mode = meta.get("scene_mode") or cp_db.get("scene_mode") or channel.get("scene_mode") or "realistic"
    protagonist_character_id = normalize_protagonist_character_id(
        meta.get("protagonist_character_id") if "protagonist_character_id" in meta else (cp_db.get("protagonist_character_id") if "protagonist_character_id" in cp_db else channel.get("protagonist_character_id"))
    )
    force_blender = bool(meta.get("force_blender", cp_db.get("force_blender", False)))
    visual_preset = meta.get("visual_preset") or cp_db.get("visual_preset") or None
    shader_overrides = meta.get("shader_overrides") or cp_db.get("shader_overrides") or None
    effective_auto_resume = (not sync) if auto_resume is None else bool(auto_resume)

    update_video_job(
        job_id,
        status="queued",
        etapa="retomando",
        mensagem=(
            f"Retomando produção a partir da etapa '{from_stage}'..."
            if from_stage
            else "Retomando produção a partir do último checkpoint salvo..."
        ),
        erro=None,
    )

    args = (
        job_id,
        int(channel["id"]),
        tema,
        tpl["id"],
        modo_teste_rapido,
        None,
        bgm_filename,
        visual_preset,
        shader_overrides,
        vfmt,
        int(dur_alvo) if dur_alvo else None,
        publish_targets,
        False,  # ao retomar, avança após o roteiro
        anti_hallucination,
        True,
        effective_auto_resume,
        str(voice_id or "").strip() or None,
        str(render_engine or "auto").strip().lower(),
        str(scene_mode or "realistic").strip().lower(),
        force_blender,
        protagonist_character_id,
    )

    if sync:
        _run_video_pipeline_worker(*args)
    else:
        worker = threading.Thread(
            target=_run_video_pipeline_worker,
            args=args,
            name=f"vf-resume-{job_id}",
            daemon=True,
        )
        worker.start()

    updated = enrich_video_job(get_video_job(job_id))
    return {
        "ok": True,
        "job_id": job_id,
        "from_stage": from_stage,
        "status": updated.get("status") or "queued",
        "job": updated,
    }


def get_job_checkpoint_details(job_id: str) -> Dict[str, Any]:
    raw_job = get_video_job(job_id)
    if not raw_job:
        raise LookupError("Job não encontrado.")
    enriched = enrich_video_job(raw_job)
    channel = get_channel(int(raw_job["channel_id"]), enriched=True)
    job_dir = _resolve_job_dir(raw_job, channel) if channel else (enriched.get("checkpoint") or {}).get("job_dir", "")

    cp = load_checkpoint(job_dir) if job_dir else {}
    script_obj = enriched.get("roteiro")
    script_path = os.path.join(job_dir, "script.json") if job_dir else ""
    if script_path and os.path.isfile(script_path):
        try:
            with open(script_path, "r", encoding="utf-8", errors="replace") as handle:
                script_obj = json.load(handle)
        except (OSError, ValueError):
            pass

    scenes = (script_obj or {}).get("scenes") if isinstance(script_obj, dict) else []
    summary = summarize_checkpoint(
        job_dir,
        total_scenes=len(scenes or []),
        publish_results=enriched.get("publish_results") or {},
    )
    return {
        "job_id": job_id,
        "status": enriched.get("status"),
        "checkpoint": cp,
        "summary": summary,
        "guard_report": (cp.get("script") or {}).get("guard_report") or {},
        "script": script_obj,
        "scenes": scenes or [],
    }


def update_job_script_and_reconcile(job_id: str, edited_script: Dict[str, Any]) -> Dict[str, Any]:
    """Valida/sanitiza roteiro editado pelo usuário, grava script.json e preserva áudios das cenas intactas."""
    raw_job = get_video_job(job_id)
    if not raw_job:
        raise LookupError("Job não encontrado.")
    if is_job_running_now(job_id):
        raise ValueError("Aguarde o término da execução atual antes de editar o roteiro.")

    enriched = enrich_video_job(raw_job)
    channel = get_channel(int(raw_job["channel_id"]), enriched=True)
    if not channel:
        raise LookupError("Canal do job não encontrado.")

    job_dir = _resolve_job_dir(raw_job, channel)
    tpl_id = str(enriched.get("template_type") or raw_job.get("tipo") or "dna_2d")
    vfmt = normalize_video_format(enriched.get("video_format"), aspect_ratio=channel.get("formato"))
    dur_alvo = (enriched.get("job_meta") or {}).get("duracao_alvo_seg") or channel.get("duracao_alvo_seg")

    check = validate_script(
        edited_script,
        video_format=vfmt,
        target_duration_sec=int(dur_alvo) if dur_alvo else None,
        template_type=tpl_id,
    )
    if tpl_id == UNIVERSAL_TEMPLATE_ID:
        # Trocar `style_id` no roteiro editado vale; sem ele, o estilo atual do job continua.
        check["sanitized_script"]["style_id"] = _resolve_job_style(
            tpl_id, edited_script.get("style_id"), enriched.get("style_id"), channel.get("style_id")
        )
        if _uses_scene_images(check["sanitized_script"]["style_id"]) != _in_pixar_root(job_dir):
            raise ValueError("Trocar para ou do estilo Pixar 3D muda a pasta do job: use 'Refazer' escolhendo o estilo.")
    clean_script = normalize_script(
        check["sanitized_script"],
        tema=raw_job.get("tema") or "",
        template_type=tpl_id,
    )
    guard_report = {
        "status": "validado" if check["valid"] else "editado_com_avisos",
        "valid": check["valid"],
        "attempts": 1,
        "frozen_count": len(clean_script["scenes"]),
        "fixed_from_scene": None,
        "issues_resolved": [],
        "warnings": [it["message"] for it in check["issues"]],
        "repaired_locally": False,
        "estimated_duration_sec": check["estimated_duration_sec"],
    }
    clean_script, gate = logic_gate.run_gate(on_demand.ensure_assets(clean_script, on_demand.pipeline_llm()))
    guard_report = logic_gate.apply_to_guard_report(guard_report, gate)
    clean_script["guard_report"] = guard_report

    script_path = os.path.join(job_dir, "script.json")
    with open(script_path, "w", encoding="utf-8") as handle:
        json.dump(clean_script, handle, ensure_ascii=False, indent=2)

    provider, voice_cfg = _build_voice_hash_cfg(channel)
    reconcile = reconcile_script_scene_hashes(
        job_dir=job_dir,
        scenes=clean_script["scenes"],
        provider=provider,
        voice_cfg=voice_cfg,
    )

    cp = load_checkpoint(job_dir)
    cp["script"] = {
        "status": "paused_for_review" if raw_job.get("status") == "revisao_roteiro" else "done",
        "saved_path": script_path,
        "guard_report": guard_report,
        "updated_at": _utc_now_iso(),
    }
    save_checkpoint(job_dir, cp)

    meta_updates = {"guard_report": guard_report, "script_path": script_path, "gate_report": gate}
    if clean_script.get("style_id"):
        meta_updates["style_id"] = clean_script["style_id"]
    write_job_meta(raw_job, meta_updates)
    update_video_job(
        job_id,
        roteiro_json=clean_script,
        titulo=clean_script.get("title") or raw_job.get("titulo"),
        descricao=clean_script.get("description") or raw_job.get("descricao"),
        tags=clean_script.get("tags") or [],
    )
    return {
        "ok": True,
        "job_id": job_id,
        "script": clean_script,
        "guard_report": guard_report,
        "reconcile": {
            "preserved": reconcile["preserved"],
            "invalidated": reconcile["invalidated"],
            "changed": reconcile["changed"],
        },
        "checkpoint": cp,
        "job": enrich_video_job(get_video_job(job_id)),
    }


def regenerate_job_script_from_scene(job_id: str, scene_index: int) -> Dict[str, Any]:
    """Congela cenas 0..scene_index-1, regenera da cena scene_index em diante via IA e invalida apenas cenas >= scene_index."""
    raw_job = get_video_job(job_id)
    if not raw_job:
        raise LookupError("Job não encontrado.")
    if is_job_running_now(job_id):
        raise ValueError("Aguarde o término da execução atual antes de regenerar cenas.")

    enriched = enrich_video_job(raw_job)
    channel = get_channel(int(raw_job["channel_id"]), enriched=True)
    if not channel:
        raise LookupError("Canal do job não encontrado.")

    job_dir = _resolve_job_dir(raw_job, channel)
    script_path = os.path.join(job_dir, "script.json")
    base_script = enriched.get("roteiro")
    if os.path.isfile(script_path):
        with open(script_path, "r", encoding="utf-8", errors="replace") as handle:
            base_script = json.load(handle)
    if not isinstance(base_script, dict) or not base_script.get("scenes"):
        raise ValueError("Este job ainda não possui roteiro salvo para regeneração parcial.")

    idx = max(0, min(int(scene_index), len(base_script["scenes"]) - 1))
    tpl_id = str(enriched.get("template_type") or raw_job.get("tipo") or "dna_2d")
    vfmt = normalize_video_format(enriched.get("video_format"), aspect_ratio=channel.get("formato"))
    dur_alvo = (enriched.get("job_meta") or {}).get("duracao_alvo_seg") or channel.get("duracao_alvo_seg")

    new_script, guard_report = regenerate_script_tail(
        channel=channel,
        base_script=base_script,
        scene_index=idx,
        video_format=vfmt,
        duracao_alvo_seg=int(dur_alvo) if dur_alvo else None,
        template_type=tpl_id,
    )

    with open(script_path, "w", encoding="utf-8") as handle:
        json.dump(new_script, handle, ensure_ascii=False, indent=2)

    invalidate_from_stage(job_dir, "tts_scenes", from_scene_index=idx)
    cp = load_checkpoint(job_dir)
    cp["script"] = {
        "status": "paused_for_review" if raw_job.get("status") == "revisao_roteiro" else "done",
        "saved_path": script_path,
        "guard_report": guard_report,
        "updated_at": _utc_now_iso(),
    }
    save_checkpoint(job_dir, cp)

    gate = logic_gate.run_gate(on_demand.ensure_assets(new_script, on_demand.pipeline_llm()))[1]
    guard_report = logic_gate.apply_to_guard_report(guard_report, gate)
    write_job_meta(raw_job, {"guard_report": guard_report, "script_path": script_path, "gate_report": gate})
    update_video_job(
        job_id,
        roteiro_json=new_script,
        titulo=new_script.get("title") or raw_job.get("titulo"),
    )
    return {
        "ok": True,
        "job_id": job_id,
        "regenerated_from_scene": idx,
        "script": new_script,
        "guard_report": guard_report,
        "checkpoint": cp,
        "job": enrich_video_job(get_video_job(job_id)),
    }


_SAFE_JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,80}$")
VALID_REGENERATE_MODES = {"visual_only", "audio_and_visual", "full"}


def _ensure_within_dir(target_path: str, base_dir: str) -> str:
    base_resolved = Path(base_dir).resolve()
    target_resolved = Path(target_path).resolve()
    if not target_resolved.is_relative_to(base_resolved):
        raise ValueError("Acesso a arquivo fora da pasta autorizada do job bloqueado.")
    return str(target_resolved)


def regenerate_video_job(
    source_job_id: str,
    mode: str = "visual_only",
    force_blender: Optional[bool] = None,
    overrides: Optional[Dict[str, Any]] = None,
    sync: bool = False,
) -> Dict[str, Any]:
    """Cria um novo job clonando parâmetros (e opcionalmente roteiro/áudios) de um job existente."""
    src_id = str(source_job_id or "").strip()
    if not _SAFE_JOB_ID_RE.match(src_id):
        raise ValueError("Identificador de job inválido.")

    requested_mode = str(mode or "visual_only").strip().lower()
    if requested_mode not in VALID_REGENERATE_MODES:
        raise ValueError("Modo inválido. Use: 'visual_only', 'audio_and_visual' ou 'full'.")

    eff_force_blender = (requested_mode == "visual_only") if force_blender is None else bool(force_blender)
    raw_src = get_video_job(src_id)
    if not raw_src:
        raise LookupError("Job de origem não encontrado.")

    enriched_src = enrich_video_job(raw_src)
    src_channel = get_channel(int(raw_src["channel_id"]), enriched=True)
    if not src_channel:
        raise LookupError("Canal do job original não encontrado.")

    src_meta = enriched_src.get("job_meta") or {}
    src_cp_db = enriched_src.get("checkpoint") or {}
    src_job_dir = str(src_cp_db.get("job_dir") or "")
    if not src_job_dir and enriched_src.get("caminho_mp4"):
        src_job_dir = os.path.dirname(str(enriched_src["caminho_mp4"]))
    if src_job_dir:
        src_job_dir = _ensure_within_dir(src_job_dir, pixar_root_path() if _in_pixar_root(src_job_dir) else get_render_root())

    ov = overrides if isinstance(overrides, dict) else {}
    tema = str(src_meta.get("tema") or raw_src.get("tema") or enriched_src.get("yt_title") or "Vídeo").strip()
    tpl_raw = str(ov.get("template") or ov.get("template_type") or enriched_src.get("template_type") or raw_src.get("tipo") or "dna_2d").strip().lower()
    tpl = get_template_info(tpl_raw)

    fmt_raw = ov.get("format") or ov.get("video_format") or src_meta.get("video_format") or src_cp_db.get("video_format")
    aspect_raw = ov.get("aspect_ratio") or src_channel.get("formato")
    vfmt = normalize_video_format(fmt_raw, aspect_ratio=aspect_raw)
    allowed_targets = get_valid_targets_for_format(vfmt)
    raw_targets = enriched_src.get("publish_targets") or ["youtube"]
    final_targets = [str(t).strip().lower() for t in raw_targets if str(t).strip().lower() in allowed_targets] or ["youtube"]

    raw_preset = ov.get("visual_preset") if ov.get("visual_preset") is not None else (src_meta.get("visual_preset") or src_cp_db.get("visual_preset") or "")
    visual_preset = str(raw_preset or "").strip().lower() or None

    raw_prot = (
        ov.get("protagonist_character_id")
        if "protagonist_character_id" in ov and ov.get("protagonist_character_id") is not None
        else (
            src_meta.get("protagonist_character_id")
            if "protagonist_character_id" in src_meta
            else (src_cp_db.get("protagonist_character_id") if "protagonist_character_id" in src_cp_db else src_channel.get("protagonist_character_id"))
        )
    )
    eff_protagonist_id = normalize_protagonist_character_id(raw_prot)
    raw_sm = ov.get("scene_mode") if ov.get("scene_mode") is not None else (src_meta.get("scene_mode") or src_cp_db.get("scene_mode") or src_channel.get("scene_mode") or "realistic")
    eff_scene_mode = _resolve_effective_scene_mode(
        raw_sm,
        tpl["id"],
        protagonist_character_id=eff_protagonist_id,
        script_obj=None,
    )

    render_engine = str(ov.get("render_engine") or src_meta.get("render_engine") or src_cp_db.get("render_engine") or "auto").strip().lower()
    voice_id = str(ov.get("voice_id") if ov.get("voice_id") is not None else (src_meta.get("voice_id") or src_cp_db.get("voice_id") or "")).strip() or None
    bgm_filename = src_meta.get("bgm_filename") or src_cp_db.get("bgm_filename") or None
    duracao_alvo_seg = src_meta.get("duracao_alvo_seg") or src_cp_db.get("duracao_alvo_seg")
    shader_overrides = src_meta.get("shader_overrides") or src_cp_db.get("shader_overrides") or {}
    anti_hallucination = bool(src_meta.get("anti_hallucination", src_cp_db.get("anti_hallucination", True)))
    pause_after_script = bool(ov["pause_after_script"]) if "pause_after_script" in ov and ov["pause_after_script"] is not None else bool(src_meta.get("pause_after_script", False))
    modo_teste_rapido = bool(src_meta.get("modo_teste_rapido", src_cp_db.get("modo_teste_rapido", False)))

    eff_style_id = _resolve_job_style(
        tpl["id"], ov.get("style_id"), src_meta.get("style_id"), src_cp_db.get("style_id"), _channel_style(src_channel)
    )

    wan_mode = normalize_wan_mode(ov["wan_mode"] if "wan_mode" in ov else src_meta.get("wan_mode") or src_cp_db.get("wan_mode"))

    # 1. Resolve roteiro original com proteção de caminho
    src_script: Optional[Dict[str, Any]] = None
    if src_job_dir:
        cand_script = os.path.join(src_job_dir, "script.json")
        if os.path.isfile(cand_script) and os.path.getsize(cand_script) > 0:
            safe_script_path = _ensure_within_dir(cand_script, src_job_dir)
            try:
                with open(safe_script_path, "r", encoding="utf-8", errors="replace") as handle:
                    loaded = json.load(handle)
                if isinstance(loaded, dict) and isinstance(loaded.get("scenes"), list) and loaded["scenes"]:
                    src_script = loaded
            except (OSError, ValueError):
                src_script = None
    if src_script is None and isinstance(enriched_src.get("roteiro"), dict) and enriched_src["roteiro"].get("scenes"):
        src_script = dict(enriched_src["roteiro"])

    effective_mode = requested_mode
    fallback_reasons: List[str] = []

    if effective_mode in {"visual_only", "audio_and_visual"} and not src_script:
        effective_mode = "full"
        fallback_reasons.append("Roteiro original indisponível; executado modo completo (do zero).")

    # 2. Valida áudios por cena quando o modo pedido for visual_only
    validated_audio_entries: List[Dict[str, Any]] = []
    if effective_mode == "visual_only" and src_script:
        src_cp = load_checkpoint(src_job_dir) if (src_job_dir and os.path.isdir(src_job_dir)) else default_checkpoint()
        src_tts_map = src_cp.get("tts_scenes") or {}
        scenes_list = list(src_script.get("scenes") or [])
        all_ok = bool(src_job_dir and os.path.isdir(src_job_dir) and scenes_list)
        if all_ok:
            for idx, sc in enumerate(scenes_list):
                entry = src_tts_map.get(str(idx)) if isinstance(src_tts_map, dict) else None
                cand_audio = ""
                if isinstance(entry, dict) and entry.get("status") == "done" and entry.get("audio_path"):
                    cand_audio = str(entry["audio_path"])
                else:
                    for ext in (".wav", ".mp3"):
                        p = os.path.join(src_job_dir, "audio", f"scene_{idx + 1:02d}{ext}")
                        if os.path.isfile(p) and os.path.getsize(p) > 0:
                            cand_audio = p
                            break
                if not cand_audio or not os.path.isfile(cand_audio) or os.path.getsize(cand_audio) <= 0:
                    all_ok = False
                    break
                try:
                    safe_audio = _ensure_within_dir(cand_audio, src_job_dir)
                except ValueError:
                    all_ok = False
                    break
                validated_audio_entries.append({
                    "index": idx,
                    "scene": sc,
                    "src_audio": safe_audio,
                    "meta": entry if isinstance(entry, dict) else {},
                })
        if not all_ok:
            effective_mode = "audio_and_visual"
            validated_audio_entries = []
            fallback_reasons.append("Áudios originais incompletos/ausentes; executado modo voz + visual.")

    fallback_reason_str = " ".join(fallback_reasons).strip()

    # 3. Cria novo job_id preservando 100% o job original
    new_job_id = f"vid_{uuid.uuid4().hex[:12]}"
    external = _uses_scene_images(eff_style_id)
    if external:
        pixar_provider.require_ready()
    new_job_dir = get_job_render_dir(src_channel["slug"], new_job_id, eff_style_id)
    new_job_dir = _ensure_within_dir(new_job_dir, pixar_root_path() if external else get_render_root())
    new_job_meta_path = os.path.join(new_job_dir, "job_meta.json")
    new_cp = default_checkpoint()

    if effective_mode in {"visual_only", "audio_and_visual"} and src_script:
        if tpl["id"] == "pz_3d_isometric":
            try:
                from core.video_factory.script_guard import renormalize_script_for_visual_only

                src_script = renormalize_script_for_visual_only(
                    src_script,
                    video_format=vfmt,
                    template_type=tpl["id"],
                )
            except Exception as renorm_exc:
                registrar_log(f"[VideoFactory] Aviso ao renormalizar roteiro em '{effective_mode}': {renorm_exc}")
        new_script_path = os.path.join(new_job_dir, "script.json")
        with open(new_script_path, "w", encoding="utf-8") as handle:
            json.dump(src_script, handle, ensure_ascii=False, indent=2)
        new_cp["script"] = {
            "status": "done",
            "cached": True,
            "saved_path": new_script_path,
            "guard_report": src_script.get("guard_report") or src_meta.get("guard_report") or {"status": "reaproveitado", "valid": True, "attempts": 0, "warnings": []},
            "updated_at": _utc_now_iso(),
        }

    if effective_mode == "visual_only" and validated_audio_entries:
        new_audio_dir = os.path.join(new_job_dir, "audio")
        os.makedirs(new_audio_dir, exist_ok=True)
        voice_provider, voice_cfg = _build_voice_hash_cfg(src_channel, voice_id=voice_id)
        for item in validated_audio_entries:
            idx = item["index"]
            sc = item["scene"]
            src_audio = item["src_audio"]
            meta_entry = item["meta"]
            ext = os.path.splitext(src_audio)[1].lower() or ".wav"
            dest_audio = os.path.join(new_audio_dir, f"scene_{idx + 1:02d}{ext}")
            shutil.copy2(src_audio, dest_audio)
            narration = str(sc.get("narration") or "").strip()
            new_cp["tts_scenes"][str(idx)] = {
                "text_hash": compute_scene_hash(narration, voice_provider, voice_cfg),
                "audio_path": dest_audio,
                "duration_sec": float(meta_entry.get("duration_sec") or 0.0),
                "words": list(meta_entry.get("words") or []),
                "provider_used": str(meta_entry.get("provider_used") or voice_provider),
                "status": "done",
                "cached": True,
                "retries": 0,
                "warnings": list(meta_entry.get("warnings") or []),
            }
        # Copia auxiliares se existirem (sem marcar audio_mix como done para garantir mixagem/remotion limpos)
        for extra_name in ("narration_full.wav", "timestamps.json"):
            cand_extra = os.path.join(src_job_dir, extra_name)
            if os.path.isfile(cand_extra) and os.path.getsize(cand_extra) > 0:
                try:
                    safe_extra = _ensure_within_dir(cand_extra, src_job_dir)
                    shutil.copy2(safe_extra, os.path.join(new_job_dir, extra_name))
                except (ValueError, OSError):
                    pass

    save_checkpoint(new_job_dir, new_cp)

    initial_cp_db = {
        "template_type": tpl["id"],
        "composition_id": tpl["composition_id"],
        "video_format": vfmt,
        "duracao_alvo_seg": int(duracao_alvo_seg) if duracao_alvo_seg else None,
        "publish_targets": final_targets,
        "modo_teste_rapido": modo_teste_rapido,
        "pause_after_script": pause_after_script if effective_mode == "full" else False,
        "anti_hallucination": anti_hallucination,
        "bgm_filename": bgm_filename or "",
        "voice_id": voice_id or "",
        "render_engine": render_engine,
        "scene_mode": eff_scene_mode,
        "protagonist_character_id": eff_protagonist_id,
        "force_blender": eff_force_blender,
        "visual_preset": visual_preset or "",
        "style_id": eff_style_id,
        "wan_mode": wan_mode,
        **{k: src_meta[k] for k in ("script_structure", "duration_profile", "briefing") if src_meta.get(k)},
        "shader_overrides": shader_overrides,
        "regenerated_from_job_id": src_id,
        "regenerate_mode": effective_mode,
        "job_dir": new_job_dir,
        "job_meta_path": new_job_meta_path,
    }

    mode_label = {
        "visual_only": "Só visual (roteiro e voz reaproveitados)",
        "audio_and_visual": "Voz + visual (roteiro reaproveitado)",
        "full": "Do zero (pipeline completo)",
    }[effective_mode]

    create_video_job(
        new_job_id,
        int(src_channel["id"]),
        tipo=tpl["id"],
        status="queued",
        progresso=0.0,
        etapa="na_fila",
        mensagem=f"Regeneração iniciada de {src_id} · {mode_label}.",
        tema=tema,
        checkpoint_json=initial_cp_db,
    )

    with open(new_job_meta_path, "w", encoding="utf-8") as handle:
        json.dump(
            {
                "job_id": new_job_id,
                "channel_id": int(src_channel["id"]),
                "channel_slug": src_channel["slug"],
                "tema": tema,
                "template_type": tpl["id"],
                "composition_id": tpl["composition_id"],
                "video_format": vfmt,
                "duracao_alvo_seg": int(duracao_alvo_seg) if duracao_alvo_seg else None,
                "publish_targets": final_targets,
                "publish_results": {},
                "modo_teste_rapido": modo_teste_rapido,
                "pause_after_script": pause_after_script if effective_mode == "full" else False,
                "anti_hallucination": anti_hallucination,
                "bgm_filename": bgm_filename or "",
                "voice_id": voice_id or "",
                "render_engine": render_engine,
                "scene_mode": eff_scene_mode,
                "protagonist_character_id": eff_protagonist_id,
                "force_blender": eff_force_blender,
                "visual_preset": visual_preset or "",
                "style_id": eff_style_id,
                "wan_mode": wan_mode,
                **{k: src_meta[k] for k in ("script_structure", "duration_profile", "briefing") if src_meta.get(k)},
                "shader_overrides": shader_overrides,
                "regenerated_from_job_id": src_id,
                "regenerate_mode": effective_mode,
                "regenerate_mode_requested": requested_mode,
                "regenerate_fallback_reason": fallback_reason_str,
            },
            handle,
            ensure_ascii=False,
            indent=2,
        )

    args = (
        new_job_id,
        int(src_channel["id"]),
        tema,
        tpl["id"],
        modo_teste_rapido,
        None,
        bgm_filename,
        visual_preset,
        shader_overrides,
        vfmt,
        int(duracao_alvo_seg) if duracao_alvo_seg else None,
        final_targets,
        pause_after_script if effective_mode == "full" else False,
        anti_hallucination,
        effective_mode != "full",  # resuming=True quando reaproveita roteiro para não pausar em revisão
        not sync,
        voice_id,
        render_engine,
        eff_scene_mode,
        eff_force_blender,
        eff_protagonist_id,
    )

    registrar_log(
        f"[VideoFactory] Regeneração criada: {src_id} -> {new_job_id} (mode={effective_mode}, requested={requested_mode}, force_blender={eff_force_blender})"
    )

    if sync:
        _run_video_pipeline_worker(*args)
    else:
        worker = threading.Thread(
            target=_run_video_pipeline_worker,
            args=args,
            name=f"vf-regen-{new_job_id}",
            daemon=True,
        )
        worker.start()

    created = enrich_video_job(get_video_job(new_job_id))
    return {
        "ok": True,
        "job_id": new_job_id,
        "regenerated_from_job_id": src_id,
        "mode": effective_mode,
        "requested_mode": requested_mode,
        "fallback_reason": fallback_reason_str,
        "force_blender": eff_force_blender,
        "status": created.get("status") or "queued",
        "job": created,
    }


def _raw_script_style(raw_script: Any) -> str:
    """`style_id` escrito no roteiro manual, antes de qualquer padrão ser aplicado."""
    if isinstance(raw_script, str):
        try:
            raw_script = json.loads(raw_script)
        except ValueError:
            return ""
    return str(raw_script.get("style_id") or "") if isinstance(raw_script, dict) else ""


def _channel_style(channel: Dict[str, Any]) -> str:
    try:
        config = json.loads(channel.get("dna_config_json") or "{}")
    except (TypeError, ValueError):
        return ""
    return str(config.get("style_id") or "") if isinstance(config, dict) else ""


def _resolve_job_style(template_id: str, explicit: Any, *fallbacks: Any) -> str:
    """Estilo do job (escolha explícita > roteiro/job de origem > canal > padrão); vazio fora do template universal."""
    if template_id != UNIVERSAL_TEMPLATE_ID:
        return ""
    return normalize_style_id(explicit) or resolve_style_id(*fallbacks)


def fit_audio_to_cap(
    script: Dict[str, Any],
    tts_result: Dict[str, Any],
    narrate: Callable[[Dict[str, Any]], Dict[str, Any]],
    script_path: str,
    log: Callable[[str], None] = lambda _msg: None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Guarda pós-TTS: o áudio real manda. Passou do teto do perfil, condensa as etapas com folga e narra de novo."""
    cap = (DURATION_PROFILES.get(str(script.get("duration_profile") or "")) or {}).get("cap_sec")
    removed_total = 0
    for _ in range(4):
        duration = float(tts_result["total_duration_sec"])
        if not cap or duration <= cap:
            break
        script, removed = trim_to_duration(script, duration, cap)
        if not removed:
            break
        removed_total += removed
        log(f"Áudio com {duration:.1f}s passou do limite de {cap:.0f}s; condensando {removed} palavras.")
        if script.get("style_id"):
            # Os gatilhos `at_word` são revalidados contra a fala nova.
            script = apply_style_to_script(script, script["style_id"])
        with open(script_path, "w", encoding="utf-8") as handle:
            json.dump(script, handle, ensure_ascii=False, indent=2)
        tts_result = narrate(script)
    if cap and float(tts_result["total_duration_sec"]) > cap:
        raise RuntimeError(f"A narração ficou com {tts_result['total_duration_sec']:.1f}s, acima do limite de {cap:.0f}s. Encurte o roteiro e retome o job.")
    if removed_total:
        tts_result["duration_trim_words"] = removed_total
    return script, tts_result


def _run_video_pipeline_worker(
    job_id: str,
    channel_id: int,
    tema: str,
    template_type: str,
    modo_teste_rapido: bool,
    roteiro_manual: Optional[Dict[str, Any]],
    bgm_filename: Optional[str],
    visual_preset: Optional[str],
    shader_overrides: Optional[Dict[str, Any]],
    video_format: str = "long_16_9",
    duracao_alvo_seg: Optional[int] = None,
    publish_targets: Optional[List[str]] = None,
    pause_after_script: bool = False,
    anti_hallucination: bool = True,
    resuming: bool = False,
    auto_resume: bool = True,
    voice_id: Optional[str] = None,
    render_engine: Optional[str] = "auto",
    scene_mode: Optional[str] = None,
    force_blender: bool = False,
    protagonist_character_id: Optional[str] = None,
) -> None:
    if not _acquire_job_run(job_id):
        registrar_log(f"[VideoFactory] Ignorando execução duplicada para job={job_id} já em andamento.")
        return
    try:
        tpl = get_template_info(template_type)
        channel = get_channel(channel_id, enriched=True)
        if not channel:
            raise LookupError("Canal não encontrado durante a produção.")

        vfmt = normalize_video_format(video_format, aspect_ratio=channel.get("formato"))
        final_targets = list(publish_targets or ["youtube"])
        job_dir = _worker_job_dir(job_id, channel["slug"])
        job_meta_path = os.path.join(job_dir, "job_meta.json")
        script_path = os.path.join(job_dir, "script.json")

        cp = load_checkpoint(job_dir)
        raw_job_ref = get_video_job(job_id) or {"job_id": job_id, "checkpoint_json": json.dumps({"job_dir": job_dir, "job_meta_path": job_meta_path})}

        job_style_id = ""
        job_wan_mode = ""
        if tpl["id"] == UNIVERSAL_TEMPLATE_ID:
            job_info = enrich_video_job(raw_job_ref)
            job_style_id = resolve_style_id(job_info.get("style_id"), channel.get("style_id"))
            job_wan_mode = job_info.get("wan_mode")

        # 1. Roteiro com checkpoint & guarda anti-alucinação (0% -> 20%)
        script_cp = cp.get("script") or {}
        can_reuse_script = (
            script_cp.get("status") in {"done", "paused_for_review"}
            and os.path.isfile(script_path)
            and os.path.getsize(script_path) > 0
            and roteiro_manual is None
        )

        if can_reuse_script:
            with open(script_path, "r", encoding="utf-8", errors="replace") as handle:
                script = json.load(handle)
            if tpl["id"] == "pz_3d_isometric":
                try:
                    from core.video_factory.script_guard import renormalize_script_for_visual_only

                    script = renormalize_script_for_visual_only(
                        script,
                        video_format=vfmt,
                        template_type=tpl["id"],
                    )
                    with open(script_path, "w", encoding="utf-8") as handle:
                        json.dump(script, handle, ensure_ascii=False, indent=2)
                except Exception as renorm_exc:
                    registrar_log(f"[VideoFactory] Aviso ao renormalizar roteiro reutilizado: {renorm_exc}")
            if job_style_id:
                # O roteiro reaproveitado pode vir de outro template: ganha estilo e elementos visuais aqui.
                script = apply_style_to_script(script, job_style_id)
                with open(script_path, "w", encoding="utf-8") as handle:
                    json.dump(script, handle, ensure_ascii=False, indent=2)
            guard_report = script_cp.get("guard_report") or script.get("guard_report") or {
                "status": "validado",
                "valid": True,
                "attempts": 1,
                "warnings": [],
            }
            update_video_job(
                job_id,
                status="running",
                progresso=18.0,
                etapa="roteiro",
                mensagem=f"Roteiro reutilizado do checkpoint ({len(script.get('scenes') or [])} cenas).",
                iniciado_em=_utc_now_str(),
                erro=None,
            )
        else:
            update_video_job(
                job_id,
                status="running",
                progresso=5.0,
                etapa="roteiro",
                mensagem=(
                    "Validando roteiro manual..."
                    if roteiro_manual
                    else "Gerando roteiro determinístico de teste rápido..."
                    if modo_teste_rapido
                    else "Gerando roteiro estruturado via LLM (com guarda anti-alucinação)..."
                ),
                iniciado_em=_utc_now_str(),
                erro=None,
            )

            if roteiro_manual:
                check = validate_script(
                    roteiro_manual,
                    video_format=vfmt,
                    target_duration_sec=duracao_alvo_seg or channel.get("duracao_alvo_seg"),
                    template_type=tpl["id"],
                )
                script = normalize_script(check["sanitized_script"], tema=tema, template_type=tpl["id"])
                guard_report = {
                    "status": "validado" if check["valid"] else "aviso",
                    "valid": check["valid"],
                    "attempts": 1,
                    "frozen_count": len(script["scenes"]),
                    "fixed_from_scene": None,
                    "issues_resolved": [],
                    "warnings": [it["message"] for it in check["issues"]],
                    "repaired_locally": False,
                    "estimated_duration_sec": check["estimated_duration_sec"],
                }
                script["guard_report"] = guard_report
            elif modo_teste_rapido:
                demo = build_demo_script(channel, tema, template_type=tpl["id"], video_format=vfmt)
                check = validate_script(demo, video_format=vfmt, target_duration_sec=duracao_alvo_seg, template_type=tpl["id"])
                script = normalize_script(check["sanitized_script"], tema=tema, template_type=tpl["id"])
                guard_report = {
                    "status": "validado",
                    "valid": True,
                    "attempts": 1,
                    "frozen_count": len(script["scenes"]),
                    "fixed_from_scene": None,
                    "issues_resolved": [],
                    "warnings": [],
                    "repaired_locally": False,
                    "estimated_duration_sec": check["estimated_duration_sec"],
                }
                script["guard_report"] = guard_report
            else:
                job_meta_now = enrich_video_job(raw_job_ref).get("job_meta") or {}
                plan_opts = {k: job_meta_now[k] for k in ("script_structure", "duration_profile", "briefing") if job_meta_now.get(k)}
                script = generate_script(
                    channel,
                    tema,
                    template_type=tpl["id"],
                    video_format=vfmt,
                    duracao_alvo_seg=duracao_alvo_seg,
                    anti_hallucination=anti_hallucination,
                    **({"style_id": job_style_id} if job_style_id else {}),
                    **plan_opts,
                )
                guard_report = script.get("guard_report") or {"status": "validado", "valid": True, "attempts": 1, "warnings": []}

            if job_style_id:
                script = apply_style_to_script(script, job_style_id)
            with open(script_path, "w", encoding="utf-8") as handle:
                json.dump(script, handle, ensure_ascii=False, indent=2)

            cp["script"] = {
                "status": "paused_for_review" if (pause_after_script and not resuming) else "done",
                "saved_path": script_path,
                "guard_report": guard_report,
                "updated_at": _utc_now_iso(),
            }
            save_checkpoint(job_dir, cp)

        write_job_meta(
            raw_job_ref,
            {
                "script_path": script_path,
                "guard_report": guard_report,
                "pause_after_script": bool(pause_after_script),
                "anti_hallucination": bool(anti_hallucination),
            },
        )

        # Pausa limpa após o roteiro se o usuário marcou "Pausar após roteiro"
        if pause_after_script and not resuming:
            update_video_job(
                job_id,
                status="revisao_roteiro",
                progresso=20.0,
                etapa="Aguardando revisão do roteiro (checkpoint salvo)",
                mensagem=(
                    f"Roteiro salvo com {len(script['scenes'])} cena(s). "
                    "Revise/edite abaixo e clique em 'Continuar para Áudio e Render'."
                ),
                roteiro_json=script,
                titulo=script.get("title") or tema,
                descricao=script.get("description") or "",
                tags=script.get("tags") or [],
            )
            registrar_log(f"[VideoFactory] Job={job_id} pausado em revisao_roteiro (checkpoint salvo).")
            return

        if cp["script"].get("status") != "done":
            cp["script"]["status"] = "done"
            cp["script"]["updated_at"] = _utc_now_iso()
            save_checkpoint(job_dir, cp)

        # Roteiro salvo sem tema ainda precisa dele: é o tema que trava gênero, idade e ofício do elenco.
        if not script.get("tema"):
            script["tema"] = tema
        # Trava de lógica (T1–T4): roteiro quebrado não gasta voz nem Remotion.
        grown = on_demand.ensure_assets(script, on_demand.pipeline_llm())
        changed = grown != script
        script, gate = logic_gate.run_gate(grown)
        meta_now = enrich_video_job(get_video_job(job_id) or raw_job_ref).get("job_meta") or {}
        # O aval manual vale só para o texto que a pessoa viu.
        gate["forced"] = bool(gate["blocks"]) and meta_now.get("force_render") == gate["fingerprint"]
        if gate.get("warnings"):
            registrar_log(f"[VideoFactory] Aviso de elenco (não bloqueia): {logic_gate.describe(gate['warnings'], limit=3)}.")
        manifest_new = not is_current(script)
        if manifest_new:
            script["semantic_manifest"] = build_manifest(script)
        if gate["repairs"] or manifest_new or changed:
            with open(script_path, "w", encoding="utf-8") as handle:
                json.dump(script, handle, ensure_ascii=False, indent=2)
        logic_gate.write_report(job_dir, gate)
        # Reprovado segue reprovado no relatório, mesmo quando a pessoa manda renderizar.
        guard_report = logic_gate.apply_to_guard_report(guard_report, gate)
        write_job_meta(raw_job_ref, {"gate_report": gate, "guard_report": guard_report})
        if gate["blocks"] and not gate["forced"]:
            reasons = logic_gate.describe(gate["blocks"], limit=3)
            script["guard_report"] = guard_report
            # Sem exceção: erro aqui agendaria retomada automática do mesmo roteiro.
            update_video_job(
                job_id,
                status=logic_gate.BLOCKED_STATUS,
                progresso=20.0,
                etapa="bloqueado_logica",
                mensagem=f"Bloqueado pelo guarda de lógica: {reasons}. Edite o roteiro, refaça-o ou use 'Renderizar mesmo assim'.",
                erro=None,
                roteiro_json=script,
                titulo=script.get("title") or tema,
                descricao=script.get("description") or "",
                tags=script.get("tags") or [],
            )
            registrar_log(f"[VideoFactory] Job={job_id} bloqueado pela trava de lógica: {reasons}")
            return

        update_video_job(
            job_id,
            progresso=20.0,
            etapa="roteiro",
            mensagem=f"Roteiro pronto com {len(script['scenes'])} cena(s).",
            roteiro_json=script,
            titulo=script.get("title") or tema,
            descricao=script.get("description") or "",
            tags=script.get("tags") or [],
        )

        # 2. TTS / Clonagem de Voz Local com checkpoint por cena (20% -> 40%)
        voice_summary = channel.get("voice_summary") or {}
        voice_provider_label = voice_summary.get("provider") or "edge_tts"
        update_video_job(
            job_id,
            progresso=22.0,
            etapa="tts",
            mensagem=f"Sintetizando narração ({voice_provider_label}) com checkpoint por cena...",
        )

        def on_tts_progress(done: int, total: int) -> None:
            pct = 22.0 + (16.0 * done / max(1, total))
            update_video_job(
                job_id,
                progresso=round(pct, 1),
                etapa="tts",
                mensagem=f"Áudio da cena {done}/{total} pronto (checkpoint salvo)...",
            )

        def narrate(current: Dict[str, Any]) -> Dict[str, Any]:
            return synthesize_script_audio(
                scenes=current["scenes"],
                work_dir=job_dir,
                voice=channel.get("voz_tts") or DEFAULT_VOICE,
                rate=channel.get("velocidade_voz") or DEFAULT_RATE,
                progress_callback=on_tts_progress,
                channel=channel,
                checkpoint_dir=job_dir,
                voice_id=voice_id,
            )

        script, tts_result = fit_audio_to_cap(script, narrate(script), narrate, script_path, log=lambda msg: registrar_log(f"[VideoFactory] Job={job_id} {msg}"))
        if tts_result.get("duration_trim_words"):
            guard_report = {**(guard_report or {}), "duration_trim_words": tts_result["duration_trim_words"]}
            update_video_job(job_id, roteiro_json=script, mensagem=f"Roteiro condensado para caber no limite de tempo ({tts_result['total_duration_sec']:.0f}s).")
        reused_count = len(tts_result.get("reused_scenes") or [])
        if reused_count:
            registrar_log(f"[VideoFactory] Job={job_id} reaproveitou {reused_count} cena(s) de áudio do checkpoint.")

        # 3. Mixagem BGM + Normalização -14 LUFS com checkpoint (40% -> 48%)
        cp = load_checkpoint(job_dir)
        bgm_path = _select_channel_bgm(channel["slug"], preferred_filename=bgm_filename)
        scenes_fp = compute_scenes_fingerprint(tts_result.get("scene_hashes") or [], bgm_path)
        mix_cp = cp.get("audio_mix") or {}
        master_audio_path = os.path.join(job_dir, "audio_master.wav")

        if (
            mix_cp.get("status") == "done"
            and mix_cp.get("scenes_fingerprint") == scenes_fp
            and mix_cp.get("mixed_audio_path")
            and os.path.isfile(mix_cp["mixed_audio_path"])
            and os.path.getsize(mix_cp["mixed_audio_path"]) > 0
        ):
            mix_info = {
                "audio_path": mix_cp["mixed_audio_path"],
                "bgm_used": mix_cp.get("bgm_used") or "",
                "normalized_lufs": -14,
                "duration_sec": float(mix_cp.get("duration_sec") or tts_result["total_duration_sec"]),
            }
            update_video_job(
                job_id,
                progresso=46.0,
                etapa="mixagem_audio",
                mensagem="Áudio masterizado reutilizado do checkpoint (-14 LUFS).",
            )
        else:
            update_video_job(
                job_id,
                progresso=40.0,
                etapa="mixagem_audio",
                mensagem=(
                    f"Mixando narração com BGM ({os.path.basename(bgm_path)}) e normalizando para -14 LUFS..."
                    if bgm_path
                    else "Normalizando narração para -14 LUFS..."
                ),
            )
            mix_info = mix_and_normalize_audio(
                narration_mp3=tts_result["audio_path"],
                output_mp3=master_audio_path,
                bgm_path=bgm_path,
                duration_sec=tts_result["total_duration_sec"],
            )
            cp["audio_mix"] = {
                "status": "done",
                "scenes_fingerprint": scenes_fp,
                "mixed_audio_path": mix_info["audio_path"],
                "captions_path": tts_result.get("timestamps_path") or "",
                "duration_sec": mix_info["duration_sec"],
                "bgm_used": mix_info.get("bgm_used") or "",
                "updated_at": _utc_now_iso(),
            }
            save_checkpoint(job_dir, cp)

        tts_result["audio_path"] = mix_info["audio_path"]
        tts_result["bgm_used"] = mix_info["bgm_used"]
        tts_result["normalized_lufs"] = mix_info["normalized_lufs"]

        update_video_job(
            job_id,
            progresso=48.0,
            etapa="mixagem_audio",
            mensagem=f"Áudio masterizado ({tts_result['total_duration_sec']:.1f}s, -14 LUFS, voz={tts_result.get('voice_provider_used', 'edge_tts')}).",
        )

        # 4. Renderização Remotion MP4 + Previews + Capas com checkpoint (48% -> 94%)
        broll_files = _discover_channel_broll(channel["slug"])
        wan_report: Dict[str, Any] = {}
        pixar_images = False
        if tpl["id"] == UNIVERSAL_TEMPLATE_ID:
            for warning in apply_cast(script["scenes"], channel["slug"]):
                registrar_log(f"[VideoFactory] {warning}")
            # Desligado por padrão (VF_MOMASK_ENABLED=0); nunca lança.
            MoMaskProvider().fill_motions(script["scenes"], progress=lambda msg: update_video_job(job_id, progresso=48.5, etapa="animacao_ia", mensagem=msg))
            style_id = script.get("style_id") or job_style_id
            scene_images = pixar_images = _uses_scene_images(style_id)
            script, coherence_issues = audit_semantic_coherence(script, style_id)
            if coherence_issues:
                registrar_log(f"[VideoFactory] Coerência corrigida antes do render: {'; '.join(coherence_issues)}.")
                with open(script_path, "w", encoding="utf-8") as handle:
                    json.dump(script, handle, ensure_ascii=False, indent=2)
            # Aviso antes do render: enquadramento calculado só com o roteiro.
            layout_issues = audit_stage_layout(script["scenes"], vfmt == "short_9_16")
            guard_report = {
                **(guard_report or {}), "layout_issues": layout_issues, "stage_issues": script.get("stage_issues") or {},
                "coherence_issues": coherence_issues,
            }
            for scene_id, losses in guard_report["stage_issues"].items():
                registrar_log(f"[VideoFactory] Cena {scene_id}, fora do palco: {'; '.join(losses)}.")
            for scene_id, issues in layout_issues.items():
                registrar_log(f"[VideoFactory] Enquadramento da cena {scene_id}: {'; '.join(i['detail'] for i in issues)}.")
            palco_3d = "stage3d" in (get_style(style_id)["engine"], get_style(style_id).get("stage"))
            if supports_stage(style_id):
                drawn = prepare_props(script["scenes"], style_id, on_demand.pipeline_llm())
                if drawn:
                    registrar_log(f"[VideoFactory] Objetos desenhados por código, sem modelo 3D: {', '.join(drawn)}.")
            if get_style(style_id)["engine"] == "stage3d":
                pack_warnings = prepare_packs(script["scenes"], style_id)
                if pack_warnings:
                    guard_report["warnings"] = [*(guard_report.get("warnings") or []), *pack_warnings]
                    for warning in pack_warnings:
                        registrar_log(f"[VideoFactory] {warning}")
            # Gera o que falta e conserta caminho quebrado antes de o Remotion pedir o arquivo.
            backdrops_before = json.dumps(script["scenes"], sort_keys=True, default=str)
            # Lugares por dados valem nos dois palcos; as âncoras passam pelo resolver do estilo.
            built = prepare_places(script["scenes"], style_id)
            if built:
                guard_report["places"] = built
                registrar_log(f"[VideoFactory] Cenário por dados: {', '.join(built)}.")
            if palco_3d:
                # Cenário de verdade em 3D: nenhuma imagem pintada e nenhuma chamada a gerador de imagem.
                sets = prepare_sets_3d(script)
                if sets:
                    prepare_set_pieces(script["scenes"], style_id)
                    guard_report["sets_3d"] = sets
                    registrar_log(f"[VideoFactory] Cenário 3D: {', '.join(sorted({s['biome'] for s in sets}))} em {len(sets)} cena(s).")
            elif not scene_images:
                scenery = prepare_backdrops(script, style_id, vfmt == "short_9_16")
                if scenery:
                    guard_report["generated_assets"] = scenery
            # Depois dos cenários: é o bioma que diz se duas cenas estão no mesmo lugar.
            carried: List[Dict[str, Any]] = []
            linked = link_continuous_scenes(script, carried)
            if carried:
                logic_gate.record_repairs(job_dir, carried)
            if linked:
                registrar_log(f"[VideoFactory] Continuidade de cena: {', '.join(linked)} começam onde a anterior terminou.")
            # Texturas e sprites do ComfyUI (opcional, desligado por padrão): nunca lança.
            textured = prepare_comfy_assets(script["scenes"], style_id)
            if textured["textures"] or textured["sprites"] or textured["warning"]:
                guard_report["comfy_assets"] = textured
            # CC BY 4.0: todo modelo Polyfork do job sai com a atribuição junto.
            write_credits(job_dir, script["scenes"])
            if json.dumps(script["scenes"], sort_keys=True, default=str) != backdrops_before:
                with open(script_path, "w", encoding="utf-8") as handle:
                    json.dump(script, handle, ensure_ascii=False, indent=2)
            if scene_images:
                # Só as imagens geradas: B-roll do canal e clipes do Wan ficam de fora do estilo SFW.
                pixar = pixar_provider.prepare_scene_images(
                    script, job_id, job_dir, vfmt,
                    llm=None if modo_teste_rapido else on_demand.default_llm,
                    progress=lambda msg: update_video_job(job_id, progresso=49.0, etapa="imagens_ia", mensagem=msg),
                )
                broll_files = pixar["files"]
                guard_report["pixar_images"] = pixar["report"]
                registrar_log(f"[VideoFactory] Job={job_id} imagens Pixar: {pixar['report']}")
            else:
                wan_client = Wan22Provider(mode=job_wan_mode)
                wan = wan_client.fill_broll(
                    script["scenes"],
                    style_id,
                    "9:16" if vfmt == "short_9_16" else "16:9",
                    broll_files,
                    progress=lambda msg: update_video_job(job_id, progresso=49.0, etapa="broll_ia", mensagem=msg),
                )
                broll_files, wan_report = wan["files"], wan["report"]
                # VRAM livre para o navegador do render.
                wan_client.release()
        eff_protagonist_id = normalize_protagonist_character_id(
            protagonist_character_id if protagonist_character_id is not None else channel.get("protagonist_character_id")
        )
        eff_scene_mode = _resolve_effective_scene_mode(
            scene_mode or channel.get("scene_mode"),
            tpl["id"],
            protagonist_character_id=eff_protagonist_id,
            script_obj=script,
        )
        render_fp = compute_render_fingerprint(
            script_obj=script,
            audio_path=tts_result["audio_path"],
            template_type=tpl["id"],
            video_format=vfmt,
            visual_preset=visual_preset,
            shader_overrides=shader_overrides,
            scene_mode=eff_scene_mode,
            protagonist_character_id=eff_protagonist_id or None,
            # Com imagens geradas, o nome de cada uma (hash do prompt) entra na assinatura do render.
            scene_clips=[broll_files[f"scene_{sid}"] for sid in wan_report.get("clips") or []]
            or ([os.path.basename(f) for f in broll_files.values()] if pixar_images else None),
        )
        cp = load_checkpoint(job_dir)
        render_cp = cp.get("render") or {}

        if (
            render_cp.get("status") == "done"
            and render_cp.get("inputs_fingerprint") == render_fp
            and render_cp.get("video_path")
            and os.path.isfile(render_cp["video_path"])
            and os.path.getsize(render_cp["video_path"]) > 0
        ):
            render_result = {
                "output_mp4": render_cp["video_path"],
                "previews": render_cp.get("previews") or [],
                "thumbnail_path": render_cp.get("thumbnail_path") or "",
                "cover_vertical_path": render_cp.get("cover_vertical_path") or "",
                "props_json_path": os.path.join(job_dir, "props.json"),
                "gl_renderer": render_cp.get("gl_renderer") or "angle",
                "fps": 30,
                "aspect_ratio": "9:16" if vfmt == "short_9_16" else "16:9",
                "video_format": vfmt,
                "visual_preset": render_cp.get("visual_preset") or (visual_preset or ""),
                "sfx_events_count": int(render_cp.get("sfx_events_count") or 0),
                "sfx_events": [],
            }
            update_video_job(
                job_id,
                progresso=93.0,
                etapa="renderizando",
                mensagem="Vídeo MP4 e capas reutilizados do checkpoint.",
            )
        else:
            update_video_job(
                job_id,
                progresso=52.0,
                etapa="preparando_remotion",
                mensagem=f"Preparando props, B-rolls e composição {tpl['composition_id']}...",
            )
            update_video_job(
                job_id,
                progresso=55.0,
                etapa="renderizando",
                mensagem=f"Renderizando vídeo via Remotion ({tpl['composition_id']})...",
            )

            def on_render_progress(remotion_pct: float, msg: str) -> None:
                mapped = 55.0 + (remotion_pct / 100.0) * 37.0
                update_video_job(
                    job_id,
                    progresso=round(min(93.0, mapped), 1),
                    etapa="renderizando",
                    mensagem=msg,
                )

            render_result = render_video_with_remotion(
                channel=channel,
                job_id=job_id,
                composition_id=tpl["composition_id"],
                script=script,
                tts_result=tts_result,
                job_dir=job_dir,
                broll_files=broll_files,
                progress_callback=on_render_progress,
                template_type=tpl["id"],
                visual_preset=visual_preset,
                shader_overrides=shader_overrides,
                video_format=vfmt,
                render_engine=render_engine,
                scene_mode=eff_scene_mode,
                force_blender=bool(force_blender),
                protagonist_character_id=eff_protagonist_id,
                broll_mode="hook" if tpl["id"] == UNIVERSAL_TEMPLATE_ID else "",
            )
            cp = load_checkpoint(job_dir)
            cp["render"] = {
                "status": "done",
                "inputs_fingerprint": render_fp,
                "video_path": render_result["output_mp4"],
                "previews": render_result.get("previews") or [],
                "thumbnail_path": render_result.get("thumbnail_path") or "",
                "cover_vertical_path": render_result.get("cover_vertical_path") or "",
                "gl_renderer": render_result.get("gl_renderer") or "",
                "visual_preset": render_result.get("visual_preset") or "",
                "sfx_events_count": int(render_result.get("sfx_events_count") or 0),
                "updated_at": _utc_now_iso(),
            }
            save_checkpoint(job_dir, cp)

        previews = render_result.get("previews") or []
        thumbnail_path = render_result.get("thumbnail_path") or (
            previews[1] if len(previews) > 1 else (previews[0] if previews else None)
        )
        cover_vertical_path = render_result.get("cover_vertical_path") or ""

        # 5. Metadados SEO Multi-Plataforma + job_meta.json (94% -> 98%)
        update_video_job(
            job_id,
            progresso=95.0,
            etapa="metadados_seo",
            mensagem="Gerando metadados SEO multi-plataforma e consolidando artefatos...",
        )
        seo_meta = generate_multiplatform_metadata(
            channel=channel,
            script_data=script,
            video_format=vfmt,
            scenes_timing=tts_result.get("scenes_timing"),
            use_llm=not modo_teste_rapido,
        )

        existing_meta: Dict[str, Any] = {}
        if os.path.isfile(job_meta_path):
            try:
                with open(job_meta_path, "r", encoding="utf-8", errors="replace") as handle:
                    loaded_m = json.load(handle)
                    if isinstance(loaded_m, dict):
                        existing_meta = loaded_m
            except (OSError, ValueError):
                existing_meta = {}

        # Parecer opcional do vídeo final; aproveita o anterior quando o MP4 veio do checkpoint
        qa_director_report = existing_meta.get("qa_director_report") or {}
        if "render_engine_used" in render_result or qa_director_report.get("status") != "ok":
            qa_director_report = audit_final_video_multimodal(
                render_result["output_mp4"], script, enabled=False if modo_teste_rapido else None
            )

        job_meta = {
            **existing_meta,
            # O palco e o som acrescentam reparos depois da trava.
            "gate_report": logic_gate.record_repairs(job_dir, []),
            "credits": _read_credits(job_dir),
            "auto_resume_attempts": 0,
            "auto_resume_cancelled": False,
            "next_auto_resume_at": "",
            "job_id": job_id,
            "channel_id": channel_id,
            "channel_slug": channel["slug"],
            "tema": tema,
            "template_type": tpl["id"],
            "composition_id": tpl["composition_id"],
            "video_format": vfmt,
            "duracao_alvo_seg": duracao_alvo_seg,
            "publish_targets": final_targets,
            "publish_results": existing_meta.get("publish_results") or {},
            "modo_teste_rapido": modo_teste_rapido,
            "pause_after_script": bool(pause_after_script),
            "anti_hallucination": bool(anti_hallucination),
            "guard_report": guard_report,
            "reused_tts_scenes": tts_result.get("reused_scenes") or [],
            "audio_warnings": tts_result.get("audio_warnings") or [],
            "output_path": render_result["output_mp4"],
            "thumbnail_path": thumbnail_path or "",
            "cover_vertical_path": cover_vertical_path,
            "previews": previews,
            "script_path": script_path,
            "props_path": render_result["props_json_path"],
            "audio_path": tts_result["audio_path"],
            "bgm_used": mix_info.get("bgm_used") or "",
            "normalized_lufs": mix_info.get("normalized_lufs", -14),
            "voice_provider_used": tts_result.get("voice_provider_used") or "edge_tts",
            "voice_fallback_used": bool(tts_result.get("voice_fallback_used", False)),
            "brolls_available": sorted(broll_files.keys()),
            "wan_mode": normalize_wan_mode(job_wan_mode),
            "wan_report": wan_report,
            "duration_sec": tts_result["total_duration_sec"],
            "fps": render_result["fps"],
            "aspect_ratio": render_result["aspect_ratio"],
            "gl_renderer": render_result["gl_renderer"],
            "render_engine_used": render_result.get("render_engine_used") or render_engine,
            "blender_fallback_used": bool(render_result.get("blender_fallback_used", False)),
            "blender_warnings": render_result.get("blender_warnings") or [],
            "physics_validation_report": render_result.get("physics_validation_report") or {},
            "auto_qa_report": render_result.get("auto_qa_report") or existing_meta.get("auto_qa_report") or {},
            "qa_director_report": qa_director_report,
            "visual_preset": render_result.get("visual_preset") or "",
            "style_id": job_style_id,
            "family_id": script.get("family_id") or "",
            "shader_overrides": shader_overrides or {},
            "sfx_events_count": render_result.get("sfx_events_count", 0),
            "sfx_events": render_result.get("sfx_events") or [],
            "yt_title": seo_meta["yt_title"],
            "yt_description": seo_meta["yt_description"],
            "yt_tags": seo_meta["yt_tags"],
            "ig_caption": seo_meta["ig_caption"],
            "fb_caption": seo_meta["fb_caption"],
            "tiktok_caption": seo_meta["tiktok_caption"],
            "kwai_caption": seo_meta["kwai_caption"],
            "publish_at": existing_meta.get("publish_at") or "",
        }
        with open(job_meta_path, "w", encoding="utf-8") as handle:
            json.dump(job_meta, handle, ensure_ascii=False, indent=2)

        cp = load_checkpoint(job_dir)
        cp["metadata"] = {"status": "done", "saved": True, "updated_at": _utc_now_iso()}
        save_checkpoint(job_dir, cp)

        try:
            add_topic_history(channel_id, tema)
        except Exception as hist_err:
            registrar_log(f"[VideoFactory] Aviso ao registrar histórico de tema job={job_id}: {hist_err}")

        # 6. Decisão de aprovação manual vs publicação automática
        manual_approval = bool(channel.get("aprovacao_manual"))
        has_yt_token = bool(channel.get("has_youtube_token"))
        social_summary = channel.get("social_summary") or {}
        auto_ready_targets = [t for t in final_targets if social_summary.get(t)]

        if manual_approval:
            final_status = "aguardando_aprovacao"
            final_msg = "Vídeo, capa e metadados multi-redes prontos para aprovação manual."
            if render_result.get("blender_fallback_used"):
                final_msg += " Aviso: Blender falhou e foi usado fallback Three.js (veja blender_warnings no job_meta)."
            elif render_result.get("blender_warnings"):
                final_msg += f" Aviso: {len(render_result['blender_warnings'])} cena(s) tiveram alerta no Blender."
        elif auto_ready_targets:
            final_status = "publicando"
            final_msg = f"Render concluído; iniciando publicação automática ({', '.join(auto_ready_targets)})..."
        elif has_yt_token and "youtube" in final_targets:
            final_status = "publicando"
            final_msg = "Render concluído; iniciando publicação automática no YouTube..."
        else:
            final_status = "concluido"
            final_msg = "Pronto — conecte o YouTube ou redes vinculadas para publicar."

        update_video_job(
            job_id,
            status=final_status,
            progresso=100.0,
            etapa="concluido" if final_status != "publicando" else "publicando_multiredes",
            mensagem=final_msg,
            erro=None,
            caminho_mp4=render_result["output_mp4"],
            caminho_thumb=thumbnail_path,
            titulo=seo_meta["yt_title"],
            descricao=seo_meta["yt_description"],
            tags=seo_meta["yt_tags"],
            checkpoint_json={
                "template_type": tpl["id"],
                "composition_id": tpl["composition_id"],
                "video_format": vfmt,
                "duracao_alvo_seg": duracao_alvo_seg,
                "publish_targets": final_targets,
                "modo_teste_rapido": modo_teste_rapido,
                "pause_after_script": bool(pause_after_script),
                "anti_hallucination": bool(anti_hallucination),
                "job_dir": job_dir,
                "job_meta_path": job_meta_path,
                "previews": previews,
                "thumbnail_path": thumbnail_path or "",
                "cover_vertical_path": cover_vertical_path,
                "bgm_used": mix_info.get("bgm_used") or "",
                "voice_provider_used": tts_result.get("voice_provider_used") or "edge_tts",
                "duration_sec": tts_result["total_duration_sec"],
                "gl_renderer": render_result["gl_renderer"],
                "aspect_ratio": render_result["aspect_ratio"],
                "visual_preset": render_result.get("visual_preset") or "",
                "style_id": job_style_id,
                "sfx_events_count": render_result.get("sfx_events_count", 0),
            },
            concluido_em=_utc_now_str(),
        )
        registrar_log(
            f"[VideoFactory] Produção concluída job={job_id} canal={channel['slug']} "
            f"template={tpl['id']} fmt={vfmt} gl={render_result['gl_renderer']} status={final_status}"
        )

        if not manual_approval:
            if auto_ready_targets and set(auto_ready_targets) != {"youtube"}:
                start_multiplatform_publish_async(job_id, targets=auto_ready_targets)
            elif has_yt_token and "youtube" in final_targets:
                start_publish_job_async(job_id)

    except Exception as exc:
        err_msg = str(exc) or type(exc).__name__
        registrar_log(f"[VideoFactory] Falha na produção job={job_id} canal={channel_id}: {err_msg}")
        raw_cur = get_video_job(job_id)
        meta_cur = enrich_video_job(raw_cur).get("job_meta") if raw_cur else {}
        prev_attempts = int((meta_cur or {}).get("auto_resume_attempts") or 0)
        max_retries = _get_auto_resume_max_retries()
        is_permanent_input_err = isinstance(exc, (LookupError, ValueError))
        should_auto_retry = (
            bool(auto_resume)
            and _is_auto_resume_enabled()
            and not is_permanent_input_err
            and not bool((meta_cur or {}).get("auto_resume_cancelled", False))
            and prev_attempts < max_retries
        )

        if should_auto_retry and raw_cur:
            next_attempt = prev_attempts + 1
            delay_sec = _get_auto_resume_backoff_seconds(next_attempt)
            next_at = (datetime.now(timezone.utc) + timedelta(seconds=delay_sec)).strftime("%Y-%m-%dT%H:%M:%SZ")
            write_job_meta(
                raw_cur,
                {
                    "auto_resume_attempts": next_attempt,
                    "auto_resume_max_retries": max_retries,
                    "next_auto_resume_at": next_at,
                    "last_auto_resume_error": err_msg,
                },
            )
            update_video_job(
                job_id,
                status="retomando_auto",
                etapa="retomando_auto",
                mensagem=(
                    f"Erro transitório ({err_msg}). Retomando sozinho do último checkpoint "
                    f"em {int(round(delay_sec))}s (tentativa automática {next_attempt}/{max_retries})..."
                ),
                erro=err_msg,
            )
            registrar_log(
                f"[VideoFactory] Agendando auto-retomada {next_attempt}/{max_retries} para job={job_id} em {delay_sec:.2f}s."
            )
            _schedule_auto_resume_timer(job_id, delay_sec)
        else:
            if raw_cur:
                write_job_meta(raw_cur, {"next_auto_resume_at": ""})
            update_video_job(
                job_id,
                status="erro",
                etapa="erro",
                mensagem=f"Falha na produção de vídeo após {prev_attempts} tentativa(s) automática(s) (checkpoint preservado): {err_msg}",
                erro=err_msg,
                concluido_em=_utc_now_str(),
            )
    finally:
        _release_job_run(job_id)


__all__ = [
    "start_video_production",
    "resume_video_production",
    "cancel_auto_resume",
    "recover_and_auto_resume_vf_jobs",
    "get_job_checkpoint_details",
    "update_job_script_and_reconcile",
    "regenerate_job_script_from_scene",
    "retry_failed_platforms",
    "is_job_running_now",
]
