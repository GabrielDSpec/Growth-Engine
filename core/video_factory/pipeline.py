import json
import os
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from core.utils import registrar_log
from core.video_factory.remotion_renderer import get_job_render_dir, render_video_with_remotion
from core.video_factory.script_generator import (
    build_demo_script,
    generate_multiplatform_metadata,
    generate_script,
    get_template_info,
    normalize_script,
)
from core.video_factory.social_publishers import (
    get_valid_targets_for_format,
    start_multiplatform_publish_async,
)
from core.video_factory.storage import (
    add_topic_history,
    create_video_job,
    get_channel,
    get_channel_files,
    list_channel_assets,
    normalize_video_format,
    update_video_job,
)
from core.video_factory.tts_engine import (
    DEFAULT_RATE,
    DEFAULT_VOICE,
    mix_and_normalize_audio,
    synthesize_script_audio,
)
from core.video_factory.youtube_publisher import start_publish_job_async


def _utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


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
) -> str:
    """Cria job em vf_video_jobs e dispara a pipeline completa em background."""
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

    job_id = f"vid_{uuid.uuid4().hex[:12]}"
    create_video_job(
        job_id,
        int(channel_id),
        tipo=tpl["id"],
        status="queued",
        progresso=0.0,
        etapa="na_fila",
        mensagem=f"Produção enfileirada ({tpl['nome']} · {'Curto 9:16' if vfmt == 'short_9_16' else 'Longo 16:9'}).",
        tema=tema_clean,
        checkpoint_json={
            "template_type": tpl["id"],
            "composition_id": tpl["composition_id"],
            "video_format": vfmt,
            "duracao_alvo_seg": int(duracao_alvo_seg) if duracao_alvo_seg else None,
            "publish_targets": final_targets,
            "modo_teste_rapido": bool(modo_teste_rapido),
            "bgm_filename": bgm_filename or "",
            "visual_preset": str(visual_preset or "").strip().lower(),
            "shader_overrides": shader_overrides or {},
        },
    )

    worker = threading.Thread(
        target=_run_video_pipeline_worker,
        args=(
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
        ),
        name=f"vf-prod-{job_id}",
        daemon=True,
    )
    worker.start()
    return job_id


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
) -> None:
    try:
        tpl = get_template_info(template_type)
        channel = get_channel(channel_id, enriched=True)
        if not channel:
            raise LookupError("Canal não encontrado durante a produção.")

        vfmt = normalize_video_format(video_format, aspect_ratio=channel.get("formato"))
        final_targets = list(publish_targets or ["youtube"])
        job_dir = get_job_render_dir(channel["slug"], job_id)

        # 1. Roteiro (0% -> 15%)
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
                else "Gerando roteiro estruturado via LLM..."
            ),
            iniciado_em=_utc_now_str(),
            erro=None,
        )

        if roteiro_manual:
            script = roteiro_manual
        elif modo_teste_rapido:
            script = build_demo_script(channel, tema, template_type=tpl["id"], video_format=vfmt)
        else:
            script = generate_script(
                channel,
                tema,
                template_type=tpl["id"],
                video_format=vfmt,
                duracao_alvo_seg=duracao_alvo_seg,
            )

        script_path = os.path.join(job_dir, "script.json")
        with open(script_path, "w", encoding="utf-8") as handle:
            json.dump(script, handle, ensure_ascii=False, indent=2)

        update_video_job(
            job_id,
            progresso=15.0,
            etapa="roteiro",
            mensagem=f"Roteiro pronto com {len(script['scenes'])} cena(s).",
            roteiro_json=script,
            titulo=script.get("title") or tema,
            descricao=script.get("description") or "",
            tags=script.get("tags") or [],
        )

        # 2. TTS / Clonagem de Voz Local, Timestamps & Mixagem -14 LUFS (15% -> 45%)
        voice_summary = channel.get("voice_summary") or {}
        voice_provider_label = voice_summary.get("provider") or "edge_tts"
        update_video_job(
            job_id,
            progresso=18.0,
            etapa="tts",
            mensagem=f"Sintetizando narração ({voice_provider_label}) e medindo durações reais...",
        )

        def on_tts_progress(done: int, total: int) -> None:
            pct = 18.0 + (18.0 * done / max(1, total))
            update_video_job(
                job_id,
                progresso=round(pct, 1),
                etapa="tts",
                mensagem=f"Áudio da cena {done}/{total} sintetizado...",
            )

        tts_result = synthesize_script_audio(
            scenes=script["scenes"],
            work_dir=job_dir,
            voice=channel.get("voz_tts") or DEFAULT_VOICE,
            rate=channel.get("velocidade_voz") or DEFAULT_RATE,
            progress_callback=on_tts_progress,
            channel=channel,
        )

        bgm_path = _select_channel_bgm(channel["slug"], preferred_filename=bgm_filename)
        update_video_job(
            job_id,
            progresso=39.0,
            etapa="mixagem_audio",
            mensagem=(
                f"Mixando narração com BGM ({os.path.basename(bgm_path)}) e normalizando para -14 LUFS..."
                if bgm_path
                else "Normalizando narração para -14 LUFS..."
            ),
        )
        master_audio_path = os.path.join(job_dir, "audio_master.mp3")
        mix_info = mix_and_normalize_audio(
            narration_mp3=tts_result["audio_path"],
            output_mp3=master_audio_path,
            bgm_path=bgm_path,
            duration_sec=tts_result["total_duration_sec"],
        )
        tts_result["audio_path"] = mix_info["audio_path"]
        tts_result["bgm_used"] = mix_info["bgm_used"]
        tts_result["normalized_lufs"] = mix_info["normalized_lufs"]

        update_video_job(
            job_id,
            progresso=45.0,
            etapa="mixagem_audio",
            mensagem=f"Áudio masterizado ({tts_result['total_duration_sec']:.1f}s, -14 LUFS, voz={tts_result.get('voice_provider_used', 'edge_tts')}).",
        )

        # 3. Preparação Remotion / Props / B-rolls (45% -> 55%)
        update_video_job(
            job_id,
            progresso=50.0,
            etapa="preparando_remotion",
            mensagem=f"Preparando props, B-rolls e composição {tpl['composition_id']}...",
        )
        broll_files = _discover_channel_broll(channel["slug"])

        update_video_job(
            job_id,
            progresso=55.0,
            etapa="renderizando",
            mensagem=f"Renderizando vídeo via Remotion ({tpl['composition_id']})...",
        )

        # 4. Renderização MP4 + Previews + Capas Remotion (55% -> 94%)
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
        )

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

        job_meta = {
            "job_id": job_id,
            "channel_id": channel_id,
            "channel_slug": channel["slug"],
            "template_type": tpl["id"],
            "composition_id": tpl["composition_id"],
            "video_format": vfmt,
            "publish_targets": final_targets,
            "publish_results": {},
            "modo_teste_rapido": modo_teste_rapido,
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
            "duration_sec": tts_result["total_duration_sec"],
            "fps": render_result["fps"],
            "aspect_ratio": render_result["aspect_ratio"],
            "gl_renderer": render_result["gl_renderer"],
            "visual_preset": render_result.get("visual_preset") or "",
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
            "publish_at": "",
        }
        job_meta_path = os.path.join(job_dir, "job_meta.json")
        with open(job_meta_path, "w", encoding="utf-8") as handle:
            json.dump(job_meta, handle, ensure_ascii=False, indent=2)

        # Registro em vf_topics_history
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
                "publish_targets": final_targets,
                "modo_teste_rapido": modo_teste_rapido,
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
        update_video_job(
            job_id,
            status="failed",
            etapa="erro",
            mensagem=f"Falha na produção de vídeo: {err_msg}",
            erro=err_msg,
            concluido_em=_utc_now_str(),
        )
