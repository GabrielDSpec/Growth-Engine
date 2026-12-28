import json
import os
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from core.utils import registrar_log
from core.video_factory.remotion_renderer import get_job_render_dir, render_video_with_remotion
from core.video_factory.script_generator import (
    build_demo_script,
    generate_script,
    get_template_info,
    normalize_script,
)
from core.video_factory.storage import (
    add_topic_history,
    create_video_job,
    get_channel,
    get_channel_files,
    update_video_job,
)
from core.video_factory.tts_engine import DEFAULT_RATE, DEFAULT_VOICE, synthesize_script_audio


def _utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _discover_channel_broll(channel_slug: str) -> Dict[str, str]:
    files = get_channel_files(channel_slug)
    broll: Dict[str, str] = {}
    for slot in ("ref1", "ref2", "ref3"):
        path = files.get(slot, "")
        if path and os.path.isfile(path) and os.path.getsize(path) > 0:
            broll[slot] = path
    return broll


def start_video_production(
    channel_id: int,
    tema: str,
    template_type: str = "dna_2d",
    modo_teste_rapido: bool = False,
    roteiro_manual: Optional[Any] = None,
) -> str:
    """Cria job em vf_video_jobs e dispara a pipeline completa em background."""
    channel = get_channel(int(channel_id))
    if not channel:
        raise LookupError("Canal não encontrado.")

    tpl = get_template_info(template_type)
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
        mensagem=f"Produção enfileirada ({tpl['nome']}).",
        tema=tema_clean,
        checkpoint_json={
            "template_type": tpl["id"],
            "composition_id": tpl["composition_id"],
            "modo_teste_rapido": bool(modo_teste_rapido),
        },
    )

    worker = threading.Thread(
        target=_run_video_pipeline_worker,
        args=(job_id, int(channel_id), tema_clean, tpl["id"], bool(modo_teste_rapido), parsed_manual),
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
) -> None:
    try:
        tpl = get_template_info(template_type)
        channel = get_channel(channel_id)
        if not channel:
            raise LookupError("Canal não encontrado durante a produção.")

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
            script = build_demo_script(channel, tema, template_type=tpl["id"])
        else:
            script = generate_script(channel, tema, template_type=tpl["id"])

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

        # 2. TTS & Timestamps (15% -> 40%)
        update_video_job(
            job_id,
            progresso=18.0,
            etapa="tts",
            mensagem="Sintetizando narração com edge-tts e medindo durações reais...",
        )

        def on_tts_progress(done: int, total: int) -> None:
            pct = 18.0 + (20.0 * done / max(1, total))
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
        )

        update_video_job(
            job_id,
            progresso=40.0,
            etapa="tts",
            mensagem=f"Narração concluída ({tts_result['total_duration_sec']:.1f}s) com {len(tts_result['captions'])} legenda(s).",
        )

        # 3. Preparação Remotion / Props (40% -> 55%)
        update_video_job(
            job_id,
            progresso=50.0,
            etapa="preparando_remotion",
            mensagem=f"Preparando props e assets para composição {tpl['composition_id']}...",
        )
        broll_files = _discover_channel_broll(channel["slug"])

        update_video_job(
            job_id,
            progresso=55.0,
            etapa="renderizando",
            mensagem=f"Renderizando vídeo via Remotion ({tpl['composition_id']})...",
        )

        # 4. Renderização MP4 + Previews (55% -> 95%)
        def on_render_progress(remotion_pct: float, msg: str) -> None:
            mapped = 55.0 + (remotion_pct / 100.0) * 38.0
            update_video_job(
                job_id,
                progresso=round(min(94.0, mapped), 1),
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
        )

        previews = render_result.get("previews") or []
        thumb_path = previews[1] if len(previews) > 1 else (previews[0] if previews else None)

        job_meta = {
            "job_id": job_id,
            "channel_id": channel_id,
            "channel_slug": channel["slug"],
            "template_type": tpl["id"],
            "composition_id": tpl["composition_id"],
            "modo_teste_rapido": modo_teste_rapido,
            "output_path": render_result["output_mp4"],
            "previews": previews,
            "script_path": script_path,
            "props_path": render_result["props_json_path"],
            "audio_path": tts_result["audio_path"],
            "duration_sec": tts_result["total_duration_sec"],
            "fps": render_result["fps"],
            "aspect_ratio": render_result["aspect_ratio"],
            "gl_renderer": render_result["gl_renderer"],
        }
        job_meta_path = os.path.join(job_dir, "job_meta.json")
        with open(job_meta_path, "w", encoding="utf-8") as handle:
            json.dump(job_meta, handle, ensure_ascii=False, indent=2)

        update_video_job(
            job_id,
            progresso=95.0,
            etapa="finalizando",
            mensagem="Vídeo MP4 e previews PNG prontos. Registrando histórico...",
        )

        # 5. Finalização + registro em vf_topics_history (100%)
        try:
            add_topic_history(channel_id, tema)
        except Exception as hist_err:
            registrar_log(f"[VideoFactory] Aviso ao registrar histórico de tema job={job_id}: {hist_err}")

        final_status = "aguardando_aprovacao" if channel.get("aprovacao_manual") else "concluido"
        final_msg = (
            "Vídeo renderizado e pronto para aprovação manual."
            if final_status == "aguardando_aprovacao"
            else "Vídeo renderizado e concluído com sucesso."
        )

        update_video_job(
            job_id,
            status=final_status,
            progresso=100.0,
            etapa="concluido",
            mensagem=final_msg,
            erro=None,
            caminho_mp4=render_result["output_mp4"],
            caminho_thumb=thumb_path,
            checkpoint_json={
                "template_type": tpl["id"],
                "composition_id": tpl["composition_id"],
                "modo_teste_rapido": modo_teste_rapido,
                "job_dir": job_dir,
                "job_meta_path": job_meta_path,
                "previews": previews,
                "duration_sec": tts_result["total_duration_sec"],
                "gl_renderer": render_result["gl_renderer"],
                "aspect_ratio": render_result["aspect_ratio"],
            },
            concluido_em=_utc_now_str(),
        )
        registrar_log(
            f"[VideoFactory] Produção concluída job={job_id} canal={channel['slug']} "
            f"template={tpl['id']} gl={render_result['gl_renderer']} mp4={render_result['output_mp4']}"
        )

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
