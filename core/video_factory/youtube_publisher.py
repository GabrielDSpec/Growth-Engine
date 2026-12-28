import json
import os
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from core.database import get_connection
from core.utils import registrar_log
from core.video_factory.storage import (
    enrich_video_job,
    get_channel,
    get_channel_files,
    get_daily_quota_limit,
    get_quota_usage,
    get_video_job,
    update_video_job,
    update_quota_usage,
    write_job_meta,
)

QUOTA_COST_UPLOAD = 1600
QUOTA_COST_THUMBNAIL = 50

YOUTUBE_PUBLISH_SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube",
]


class QuotaExceededError(RuntimeError):
    """Erro lançado quando a cota diária da YouTube Data API do canal seria excedida."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_now_str() -> str:
    return _utc_now().strftime("%Y-%m-%d %H:%M:%S")


def _resolve_timezone(tz_name: Optional[str]) -> ZoneInfo:
    name = str(tz_name or "America/Sao_Paulo").strip() or "America/Sao_Paulo"
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("America/Sao_Paulo")


def get_channel_quota_status(channel_id: int, date_str: Optional[str] = None) -> Dict[str, Any]:
    day = date_str or datetime.now().strftime("%Y-%m-%d")
    usage = get_quota_usage(int(channel_id), day)
    used = int(usage.get("unidades_usadas") or 0)
    limit = int(usage.get("unidades_limite") or get_daily_quota_limit())
    remaining = max(0, limit - used)
    return {
        "channel_id": int(channel_id),
        "data": day,
        "unidades_usadas": used,
        "unidades_limite": limit,
        "unidades_restantes": remaining,
        "pode_publicar": remaining >= QUOTA_COST_UPLOAD,
        "custo_upload": QUOTA_COST_UPLOAD,
        "custo_thumbnail": QUOTA_COST_THUMBNAIL,
    }


def _parse_iso_utc(raw: str) -> Optional[datetime]:
    text = str(raw or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _list_reserved_publish_slots(channel_id: int, exclude_job_id: Optional[str] = None) -> List[datetime]:
    conn = get_connection()
    try:
        if exclude_job_id:
            rows = conn.execute(
                """
                SELECT publish_at FROM vf_video_jobs
                WHERE channel_id = ? AND job_id <> ?
                  AND publish_at IS NOT NULL AND publish_at <> ''
                  AND status NOT IN ('erro', 'failed', 'rejeitado')
                """,
                (int(channel_id), str(exclude_job_id)),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT publish_at FROM vf_video_jobs
                WHERE channel_id = ?
                  AND publish_at IS NOT NULL AND publish_at <> ''
                  AND status NOT IN ('erro', 'failed', 'rejeitado')
                """,
                (int(channel_id),),
            ).fetchall()
    finally:
        conn.close()

    reserved: List[datetime] = []
    for row in rows:
        dt = _parse_iso_utc(row["publish_at"])
        if dt:
            reserved.append(dt)
    return reserved


def calculate_next_publish_at(
    channel: Dict[str, Any],
    now_utc: Optional[datetime] = None,
    exclude_job_id: Optional[str] = None,
) -> str:
    """Calcula próximo slot livre em ISO-8601 UTC com >= 15 min de margem e sem colisão no canal."""
    ref_utc = (now_utc or _utc_now()).astimezone(timezone.utc)
    min_future_utc = ref_utc + timedelta(minutes=15)
    tz = _resolve_timezone(channel.get("fuso_horario"))

    raw_horarios = channel.get("horarios_postagem")
    if not raw_horarios:
        try:
            raw_horarios = json.loads(channel.get("horarios_postagem_json") or '["11:00", "18:00"]')
        except (TypeError, ValueError):
            raw_horarios = ["11:00", "18:00"]

    parsed_times: List[tuple] = []
    for item in raw_horarios if isinstance(raw_horarios, list) else []:
        text = str(item or "").strip()
        if ":" not in text:
            continue
        parts = text.split(":", 1)
        try:
            hh, mm = int(parts[0]), int(parts[1])
            if 0 <= hh <= 23 and 0 <= mm <= 59:
                parsed_times.append((hh, mm))
        except ValueError:
            continue
    if not parsed_times:
        parsed_times = [(11, 0), (18, 0)]
    parsed_times = sorted(set(parsed_times))

    reserved = _list_reserved_publish_slots(int(channel["id"]), exclude_job_id=exclude_job_id)
    local_start = min_future_utc.astimezone(tz)

    for day_offset in range(0, 45):
        day_date = (local_start + timedelta(days=day_offset)).date()
        for hh, mm in parsed_times:
            cand_local = datetime(day_date.year, day_date.month, day_date.day, hh, mm, 0, tzinfo=tz)
            cand_utc = cand_local.astimezone(timezone.utc)
            if cand_utc < min_future_utc:
                continue
            collides = any(abs((cand_utc - existing).total_seconds()) < 600 for existing in reserved)
            if not collides:
                return cand_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    fallback_utc = min_future_utc.replace(second=0, microsecond=0) + timedelta(hours=1)
    return fallback_utc.strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_channel_youtube_client(channel: Dict[str, Any]):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    files = get_channel_files(channel["slug"])
    token_path = channel.get("oauth_token_path") or files["youtube_token"]
    if not token_path or not os.path.isfile(token_path):
        raise RuntimeError(
            "Token OAuth do YouTube não encontrado para este canal. Conecte o YouTube na aba Canais & DNA."
        )

    creds = Credentials.from_authorized_user_file(token_path, YOUTUBE_PUBLISH_SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        with open(token_path, "w", encoding="utf-8") as handle:
            handle.write(creds.to_json())
    if not creds.valid:
        raise RuntimeError("Credenciais OAuth do canal inválidas ou expiradas. Reconecte o YouTube em Canais & DNA.")

    return build("youtube", "v3", credentials=creds)


def publish_video_job(
    job_id: str,
    dry_run: bool = False,
    date_str: Optional[str] = None,
) -> Dict[str, Any]:
    """Publica ou agenda um job renderizado no YouTube usando credenciais individuais e controle de cota."""
    raw_job = get_video_job(job_id)
    if not raw_job:
        raise LookupError("Job não encontrado.")
    job = enrich_video_job(raw_job)

    channel = get_channel(int(job["channel_id"]), enriched=True)
    if not channel:
        raise LookupError("Canal do job não encontrado.")

    mp4_path = job.get("caminho_mp4") or ""
    if not mp4_path or not os.path.isfile(mp4_path) or os.path.getsize(mp4_path) <= 0:
        raise RuntimeError("Arquivo MP4 do job não encontrado para publicação.")

    today = date_str or datetime.now().strftime("%Y-%m-%d")
    quota = get_channel_quota_status(int(channel["id"]), date_str=today)
    if quota["unidades_usadas"] + QUOTA_COST_UPLOAD > quota["unidades_limite"]:
        raise QuotaExceededError(
            f"Cota diária do YouTube insuficiente para o canal '{channel['nome']}': "
            f"{quota['unidades_usadas']}/{quota['unidades_limite']} unidades usadas hoje "
            f"(upload exige {QUOTA_COST_UPLOAD} unidades)."
        )

    yt_title = (job.get("yt_title") or job.get("titulo") or job.get("tema") or "Vídeo Growth Engine")[:95]
    yt_description = job.get("yt_description") or job.get("descricao") or ""
    yt_tags = job.get("yt_tags") or job.get("tags_list") or []

    explicit_publish_at = str(job.get("publish_at") or "").strip()
    use_publish_at = bool(channel.get("usar_publish_at")) or bool(explicit_publish_at)

    publish_at_iso: Optional[str] = None
    if use_publish_at:
        if explicit_publish_at:
            dt = _parse_iso_utc(explicit_publish_at)
            if not dt:
                raise ValueError("Formato inválido de publish_at. Use ISO-8601 (ex.: 2026-12-30T14:00:00Z).")
            publish_at_iso = dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        else:
            publish_at_iso = calculate_next_publish_at(channel, exclude_job_id=job_id)
        privacy_status = "private"
    else:
        privacy_status = str(channel.get("privacy_status") or "private").strip().lower()
        if privacy_status not in {"private", "unlisted", "public"}:
            privacy_status = "private"

    contains_synthetic = bool(channel.get("declarar_conteudo_sintetico"))
    status_body: Dict[str, Any] = {
        "privacyStatus": privacy_status,
        "selfDeclaredMadeForKids": False,
    }
    if publish_at_iso:
        status_body["publishAt"] = publish_at_iso
    if contains_synthetic:
        status_body["containsSyntheticMedia"] = True

    request_body: Dict[str, Any] = {
        "snippet": {
            "title": yt_title,
            "description": yt_description,
            "tags": [str(t)[:30] for t in yt_tags if str(t).strip()][:15],
            "defaultLanguage": "pt-BR",
            "categoryId": "20" if job.get("template_type") == "pz_3d_isometric" else "22",
        },
        "status": status_body,
    }

    thumb_path = job.get("thumbnail_path") or ""
    can_upload_thumb = bool(
        thumb_path
        and os.path.isfile(thumb_path)
        and os.path.getsize(thumb_path) > 0
        and (quota["unidades_usadas"] + QUOTA_COST_UPLOAD + QUOTA_COST_THUMBNAIL <= quota["unidades_limite"])
    )

    if dry_run:
        return {
            "dry_run": True,
            "job_id": job_id,
            "channel_id": channel["id"],
            "privacy_status": privacy_status,
            "publish_at": publish_at_iso,
            "contains_synthetic_media": contains_synthetic,
            "thumbnail_ready": can_upload_thumb,
            "quota_before": quota,
            "estimated_cost": QUOTA_COST_UPLOAD + (QUOTA_COST_THUMBNAIL if can_upload_thumb else 0),
            "request_body": request_body,
        }

    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    youtube = _load_channel_youtube_client(channel)
    warnings: List[str] = []

    def _execute_insert(body_payload: Dict[str, Any]) -> Dict[str, Any]:
        media = MediaFileUpload(mp4_path, mimetype="video/mp4", chunksize=4 * 1024 * 1024, resumable=True)
        request = youtube.videos().insert(part="snippet,status", body=body_payload, media_body=media)
        response = None
        while response is None:
            _, response = request.next_chunk()
        return response

    try:
        response = _execute_insert(request_body)
    except HttpError as exc:
        err_text = str(exc)
        if contains_synthetic and ("containsSyntheticMedia" in err_text or exc.resp.status == 400):
            warnings.append(
                "A YouTube Data API recusou o campo status.containsSyntheticMedia; upload reenviado sem este campo."
            )
            fallback_body = json.loads(json.dumps(request_body))
            fallback_body["status"].pop("containsSyntheticMedia", None)
            response = _execute_insert(fallback_body)
        else:
            raise

    video_id = str(response.get("id") or "").strip()
    if not video_id:
        raise RuntimeError("YouTube API não retornou o ID do vídeo após o upload.")

    youtube_url = f"https://www.youtube.com/watch?v={video_id}"
    consumed = QUOTA_COST_UPLOAD
    update_quota_usage(int(channel["id"]), today, increment=QUOTA_COST_UPLOAD, unidades_limite=quota["unidades_limite"])

    thumb_uploaded = False
    if can_upload_thumb:
        try:
            thumb_media = MediaFileUpload(thumb_path, mimetype="image/jpeg")
            youtube.thumbnails().set(videoId=video_id, media_body=thumb_media).execute()
            thumb_uploaded = True
            consumed += QUOTA_COST_THUMBNAIL
            update_quota_usage(
                int(channel["id"]),
                today,
                increment=QUOTA_COST_THUMBNAIL,
                unidades_limite=quota["unidades_limite"],
            )
        except Exception as thumb_err:
            warnings.append(f"Upload concluído, mas falha ao aplicar thumbnail: {thumb_err}")

    final_status = "agendado" if publish_at_iso else "publicado"
    final_msg = (
        f"Vídeo agendado no YouTube para {publish_at_iso} ({video_id})."
        if publish_at_iso
        else f"Vídeo publicado no YouTube ({video_id})."
    )

    write_job_meta(
        raw_job,
        {
            "youtube_video_id": video_id,
            "youtube_url": youtube_url,
            "publish_at": publish_at_iso or "",
            "privacy_status": privacy_status,
            "thumbnail_uploaded": thumb_uploaded,
            "quota_consumed": consumed,
            "publish_warnings": warnings,
            "published_at_utc": _utc_now_str(),
        },
    )
    update_video_job(
        job_id,
        status=final_status,
        etapa="publicado",
        progresso=100.0,
        mensagem=final_msg,
        erro=None,
        youtube_video_id=video_id,
        youtube_url=youtube_url,
        publish_at=publish_at_iso,
        concluido_em=_utc_now_str(),
    )
    registrar_log(
        f"[VideoFactory] Publicação concluída job={job_id} canal={channel['slug']} "
        f"video_id={video_id} status={final_status} cota=+{consumed}"
    )

    return {
        "ok": True,
        "job_id": job_id,
        "status": final_status,
        "youtube_video_id": video_id,
        "youtube_url": youtube_url,
        "publish_at": publish_at_iso,
        "thumbnail_uploaded": thumb_uploaded,
        "quota_consumed": consumed,
        "warnings": warnings,
    }


def start_publish_job_async(job_id: str) -> None:
    raw_job = get_video_job(job_id)
    if not raw_job:
        raise LookupError("Job não encontrado.")

    update_video_job(
        job_id,
        status="publicando",
        etapa="publicando_youtube",
        mensagem="Enviando vídeo e metadados para o YouTube...",
        erro=None,
    )

    def _worker() -> None:
        try:
            publish_video_job(job_id, dry_run=False)
        except Exception as exc:
            err_msg = str(exc) or type(exc).__name__
            registrar_log(f"[VideoFactory] Erro ao publicar job={job_id}: {err_msg}")
            update_video_job(
                job_id,
                status="erro",
                etapa="erro_publicacao",
                mensagem=f"Falha na publicação no YouTube: {err_msg}",
                erro=err_msg,
            )

    thread = threading.Thread(target=_worker, name=f"vf-publish-{job_id}", daemon=True)
    thread.start()
