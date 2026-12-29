import hashlib
import hmac
import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

_SENSITIVE_PARAM_KEYS = {"access_token", "token", "secret", "key", "api_key", "webhook_secret", "client_secret"}
_SENSITIVE_INLINE_RE = re.compile(
    r"((?:access_token|webhook_secret|client_secret|api_key|token)=)([^&\s'\"]+)",
    re.IGNORECASE,
)


def _validate_http_url(url: str, allowed_schemes: Tuple[str, ...] = ("http", "https"), label: str = "URL") -> str:
    clean = str(url or "").strip()
    parsed = urllib.parse.urlparse(clean)
    scheme = (parsed.scheme or "").lower()
    if scheme not in allowed_schemes or not parsed.netloc:
        allowed_txt = ", ".join(s.upper() for s in allowed_schemes)
        raise ValueError(f"{label} inválida ou esquema não permitido. Use apenas: {allowed_txt}.")
    return clean


def _redact_url_secrets(url: str) -> str:
    raw = str(url or "")
    try:
        parsed = urllib.parse.urlparse(raw)
        if not parsed.query:
            return _SENSITIVE_INLINE_RE.sub(r"\1***", raw)
        pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
        redacted = [
            (k, "***" if k.lower() in _SENSITIVE_PARAM_KEYS else v)
            for k, v in pairs
        ]
        new_query = urllib.parse.urlencode(redacted)
        return urllib.parse.urlunparse(parsed._replace(query=new_query))
    except Exception:
        return _SENSITIVE_INLINE_RE.sub(r"\1***", raw)


def _sanitize_error_message(msg: str) -> str:
    return _SENSITIVE_INLINE_RE.sub(r"\1***", str(msg or ""))

from core.utils import registrar_log
from core.video_factory.storage import (
    enrich_video_job,
    get_channel,
    get_channel_files,
    get_video_job,
    normalize_video_format,
    update_video_job,
    write_job_meta,
)
from core.video_factory.youtube_publisher import publish_video_job

VALID_PLATFORMS = ("youtube", "instagram", "facebook", "tiktok", "kwai")
VALID_TARGETS_BY_FORMAT: Dict[str, List[str]] = {
    "long_16_9": ["youtube", "facebook"],
    "short_9_16": ["youtube", "instagram", "facebook", "tiktok", "kwai"],
}


def get_valid_targets_for_format(video_format: Optional[str]) -> List[str]:
    vfmt = normalize_video_format(video_format)
    return list(VALID_TARGETS_BY_FORMAT[vfmt])


def default_social_accounts() -> Dict[str, Any]:
    return {
        "instagram": {
            "enabled": False,
            "handle": "",
            "ig_user_id": "",
            "access_token": "",
            "graph_api_version": "v21.0",
            "public_media_base_url": "",
            "share_to_feed": True,
        },
        "facebook": {
            "enabled": False,
            "page_name": "",
            "page_id": "",
            "access_token": "",
            "graph_api_version": "v21.0",
            "public_media_base_url": "",
            "publish_long_videos": True,
            "publish_reels": True,
        },
        "tiktok": {
            "enabled": False,
            "handle": "",
            "access_token": "",
            "post_mode": "inbox_draft",
            "privacy_level": "SELF_ONLY",
            "disable_comment": False,
            "disable_duet": False,
            "disable_stitch": False,
        },
        "kwai": {
            "enabled": False,
            "handle": "",
            "profile_url": "",
            "mode": "export_pack",
            "webhook_url": "",
            "webhook_secret": "",
        },
    }


def _resolve_channel_slug(channel_or_id: Any) -> str:
    if isinstance(channel_or_id, dict):
        slug = str(channel_or_id.get("slug") or "").strip()
        if slug:
            return slug
        channel_or_id = channel_or_id.get("id")
    if isinstance(channel_or_id, int) or (isinstance(channel_or_id, str) and channel_or_id.isdigit()):
        ch = get_channel(int(channel_or_id))
        if not ch:
            raise LookupError("Canal não encontrado.")
        return str(ch["slug"])
    slug = str(channel_or_id or "").strip()
    if not slug:
        raise ValueError("Identificador de canal inválido.")
    return slug


def load_social_accounts(channel_or_id: Any) -> Dict[str, Any]:
    slug = _resolve_channel_slug(channel_or_id)
    files = get_channel_files(slug)
    path = files["social_accounts"]
    base = default_social_accounts()
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                loaded = json.load(handle)
                if isinstance(loaded, dict):
                    for key in ("instagram", "facebook", "tiktok", "kwai"):
                        if isinstance(loaded.get(key), dict):
                            base[key].update(loaded[key])
        except (OSError, ValueError):
            pass
    return base


def _merge_secret_field(existing_val: str, incoming_block: Dict[str, Any], field: str, clear_flag: str) -> str:
    if bool(incoming_block.get(clear_flag, False)):
        return ""
    if field not in incoming_block:
        return existing_val
    new_val = str(incoming_block.get(field) or "").strip()
    if not new_val:
        # Preserva token salvo quando formulário é salvo com campo em branco
        return existing_val
    return new_val


def save_social_accounts(channel_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
    channel = get_channel(int(channel_id))
    if not channel:
        raise LookupError("Canal não encontrado.")
    if not isinstance(payload, dict):
        raise ValueError("Payload de contas sociais deve ser um objeto JSON.")

    current = load_social_accounts(channel)

    if isinstance(payload.get("instagram"), dict):
        inc = payload["instagram"]
        cur = current["instagram"]
        ver = str(inc.get("graph_api_version") or cur.get("graph_api_version") or "v21.0").strip()
        if not ver.startswith("v"):
            ver = "v21.0"
        cur["enabled"] = bool(inc.get("enabled", cur["enabled"]))
        cur["handle"] = str(inc.get("handle", cur["handle"]) or "").strip()
        cur["ig_user_id"] = str(inc.get("ig_user_id", cur["ig_user_id"]) or "").strip()
        cur["access_token"] = _merge_secret_field(cur.get("access_token", ""), inc, "access_token", "clear_token")
        cur["graph_api_version"] = ver
        ig_base = str(inc.get("public_media_base_url", cur["public_media_base_url"]) or "").strip().rstrip("/")
        if ig_base:
            _validate_http_url(ig_base, allowed_schemes=("https",), label="public_media_base_url do Instagram")
        cur["public_media_base_url"] = ig_base
        cur["share_to_feed"] = bool(inc.get("share_to_feed", cur["share_to_feed"]))

    if isinstance(payload.get("facebook"), dict):
        inc = payload["facebook"]
        cur = current["facebook"]
        ver = str(inc.get("graph_api_version") or cur.get("graph_api_version") or "v21.0").strip()
        if not ver.startswith("v"):
            ver = "v21.0"
        cur["enabled"] = bool(inc.get("enabled", cur["enabled"]))
        cur["page_name"] = str(inc.get("page_name", cur["page_name"]) or "").strip()
        cur["page_id"] = str(inc.get("page_id", cur["page_id"]) or "").strip()
        cur["access_token"] = _merge_secret_field(cur.get("access_token", ""), inc, "access_token", "clear_token")
        cur["graph_api_version"] = ver
        fb_base = str(inc.get("public_media_base_url", cur["public_media_base_url"]) or "").strip().rstrip("/")
        if fb_base:
            _validate_http_url(fb_base, allowed_schemes=("https",), label="public_media_base_url do Facebook")
        cur["public_media_base_url"] = fb_base
        cur["publish_long_videos"] = bool(inc.get("publish_long_videos", cur["publish_long_videos"]))
        cur["publish_reels"] = bool(inc.get("publish_reels", cur["publish_reels"]))

    if isinstance(payload.get("tiktok"), dict):
        inc = payload["tiktok"]
        cur = current["tiktok"]
        post_mode = str(inc.get("post_mode", cur["post_mode"]) or "inbox_draft").strip().lower()
        if post_mode not in {"inbox_draft", "direct"}:
            raise ValueError("Modo de postagem TikTok inválido. Use 'inbox_draft' ou 'direct'.")
        privacy = str(inc.get("privacy_level", cur["privacy_level"]) or "SELF_ONLY").strip().upper()
        if privacy not in {"SELF_ONLY", "PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS"}:
            privacy = "SELF_ONLY"
        cur["enabled"] = bool(inc.get("enabled", cur["enabled"]))
        cur["handle"] = str(inc.get("handle", cur["handle"]) or "").strip()
        cur["access_token"] = _merge_secret_field(cur.get("access_token", ""), inc, "access_token", "clear_token")
        cur["post_mode"] = post_mode
        cur["privacy_level"] = privacy
        cur["disable_comment"] = bool(inc.get("disable_comment", cur["disable_comment"]))
        cur["disable_duet"] = bool(inc.get("disable_duet", cur["disable_duet"]))
        cur["disable_stitch"] = bool(inc.get("disable_stitch", cur["disable_stitch"]))

    if isinstance(payload.get("kwai"), dict):
        inc = payload["kwai"]
        cur = current["kwai"]
        mode = str(inc.get("mode", cur["mode"]) or "export_pack").strip().lower()
        if mode not in {"export_pack", "webhook"}:
            raise ValueError("Modo Kwai inválido. Use 'export_pack' ou 'webhook'.")
        cur["enabled"] = bool(inc.get("enabled", cur["enabled"]))
        cur["handle"] = str(inc.get("handle", cur["handle"]) or "").strip()
        kw_profile = str(inc.get("profile_url", cur["profile_url"]) or "").strip()
        if kw_profile:
            _validate_http_url(kw_profile, allowed_schemes=("http", "https"), label="profile_url do Kwai")
        kw_webhook = str(inc.get("webhook_url", cur["webhook_url"]) or "").strip()
        if kw_webhook:
            _validate_http_url(kw_webhook, allowed_schemes=("http", "https"), label="webhook_url do Kwai")
        cur["profile_url"] = kw_profile
        cur["mode"] = mode
        cur["webhook_url"] = kw_webhook
        cur["webhook_secret"] = _merge_secret_field(
            cur.get("webhook_secret", ""), inc, "webhook_secret", "clear_webhook_secret"
        )

    files = get_channel_files(channel["slug"])
    with open(files["social_accounts"], "w", encoding="utf-8") as handle:
        json.dump(current, handle, ensure_ascii=False, indent=2)

    registrar_log(f"[VideoFactory] Contas vinculadas atualizadas para canal={channel['slug']}")
    return get_masked_social_accounts(channel_id)


def get_masked_social_accounts(channel_id: int) -> Dict[str, Any]:
    channel = get_channel(int(channel_id), enriched=True)
    if not channel:
        raise LookupError("Canal não encontrado.")

    raw = load_social_accounts(channel)
    ig = dict(raw["instagram"])
    ig_has_token = bool(str(ig.pop("access_token", "") or "").strip())
    ig["has_token"] = ig_has_token

    fb = dict(raw["facebook"])
    fb_has_token = bool(str(fb.pop("access_token", "") or "").strip())
    fb["has_token"] = fb_has_token

    tt = dict(raw["tiktok"])
    tt_has_token = bool(str(tt.pop("access_token", "") or "").strip())
    tt["has_token"] = tt_has_token

    kw = dict(raw["kwai"])
    kw_has_secret = bool(str(kw.pop("webhook_secret", "") or "").strip())
    kw["has_webhook_secret"] = kw_has_secret

    yt_connected = bool(channel.get("has_youtube_token") or channel.get("youtube_connected"))
    summary = {
        "youtube": yt_connected,
        "instagram": bool(ig["enabled"] and ig["ig_user_id"] and ig_has_token),
        "facebook": bool(fb["enabled"] and fb["page_id"] and fb_has_token),
        "tiktok": bool(tt["enabled"] and tt_has_token),
        "kwai": bool(kw["enabled"]),
    }

    return {
        "channel_id": int(channel_id),
        "channel_slug": channel["slug"],
        "youtube": {
            "connected": yt_connected,
            "has_client_secret": bool(channel.get("has_client_secret")),
            "has_youtube_token": bool(channel.get("has_youtube_token")),
        },
        "instagram": ig,
        "facebook": fb,
        "tiktok": tt,
        "kwai": kw,
        "summary": summary,
    }


def _http_post_json(url: str, payload: Dict[str, Any], headers: Optional[Dict[str, str]] = None, timeout: int = 60) -> Dict[str, Any]:
    safe_url = _validate_http_url(url, allowed_schemes=("http", "https"), label="Endpoint")
    req_headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(safe_url, data=data, headers=req_headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        detail = _sanitize_error_message(exc.read().decode("utf-8", errors="replace")[:400])
        raise RuntimeError(f"Erro HTTP {exc.code} em {_redact_url_secrets(safe_url)}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Falha de conexão com {_redact_url_secrets(safe_url)}: {exc.reason}") from exc


def _http_post_form(url: str, fields: Dict[str, Any], timeout: int = 60) -> Dict[str, Any]:
    safe_url = _validate_http_url(url, allowed_schemes=("http", "https"), label="Endpoint")
    encoded = urllib.parse.urlencode({k: str(v) for k, v in fields.items() if v is not None}).encode("utf-8")
    req = urllib.request.Request(
        safe_url,
        data=encoded,
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        detail = _sanitize_error_message(exc.read().decode("utf-8", errors="replace")[:400])
        raise RuntimeError(f"Erro HTTP {exc.code} em {_redact_url_secrets(safe_url)}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Falha de conexão com {_redact_url_secrets(safe_url)}: {exc.reason}") from exc


def _http_get_json(url: str, timeout: int = 30) -> Dict[str, Any]:
    safe_url = _validate_http_url(url, allowed_schemes=("http", "https"), label="Endpoint")
    req = urllib.request.Request(safe_url, headers={"Accept": "application/json"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        detail = _sanitize_error_message(exc.read().decode("utf-8", errors="replace")[:400])
        raise RuntimeError(f"Erro HTTP {exc.code} em {_redact_url_secrets(safe_url)}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Falha de conexão com {_redact_url_secrets(safe_url)}: {exc.reason}") from exc


def _build_public_media_url(base_url: str, job_id: str, suffix: str) -> str:
    clean_base = str(base_url or "").strip().rstrip("/")
    if not clean_base.lower().startswith("https://"):
        raise ValueError(
            "A Meta Graph API exige uma URL pública HTTPS em 'public_media_base_url' (ex.: https://seu-tunel.trycloudflare.com)."
        )
    return f"{clean_base}/api/video-factory/media/{job_id}/{suffix}"


def _load_job_and_mp4(job_id: str) -> tuple:
    raw_job = get_video_job(job_id)
    if not raw_job:
        raise LookupError("Job não encontrado.")
    job = enrich_video_job(raw_job)
    mp4_path = job.get("caminho_mp4") or ""
    if not mp4_path or not os.path.isfile(mp4_path) or os.path.getsize(mp4_path) <= 0:
        raise RuntimeError("Arquivo MP4 do job não encontrado para publicação.")
    return raw_job, job, mp4_path


def publish_instagram_reel(channel: Dict[str, Any], job_id: str, dry_run: bool = False) -> Dict[str, Any]:
    """Publica vídeo vertical 9:16 como Instagram Reel via Meta Graph API oficial."""
    _, job, _ = _load_job_and_mp4(job_id)
    vfmt = normalize_video_format(job.get("video_format"), aspect_ratio=job.get("aspect_ratio"))
    if vfmt != "short_9_16":
        raise ValueError("Instagram Reels aceita apenas vídeos curtos verticais (9:16).")

    accounts = load_social_accounts(channel)
    ig = accounts["instagram"]
    if not ig.get("enabled"):
        raise ValueError("Conta do Instagram não está habilitada neste canal.")
    if not ig.get("ig_user_id") or not ig.get("access_token"):
        raise ValueError("Configure IG User ID e Access Token do Instagram antes de publicar.")

    video_url = _build_public_media_url(ig.get("public_media_base_url", ""), job_id, "video")
    cover_url = (
        _build_public_media_url(ig.get("public_media_base_url", ""), job_id, "cover-vertical")
        if job.get("has_cover_vertical")
        else ""
    )
    caption = job.get("ig_caption") or job.get("yt_description") or job.get("yt_title") or ""
    graph_ver = ig.get("graph_api_version") or "v21.0"
    create_url = f"https://graph.facebook.com/{graph_ver}/{ig['ig_user_id']}/media"
    publish_url = f"https://graph.facebook.com/{graph_ver}/{ig['ig_user_id']}/media_publish"

    payload: Dict[str, Any] = {
        "media_type": "REELS",
        "video_url": video_url,
        "caption": caption,
        "share_to_feed": "true" if ig.get("share_to_feed", True) else "false",
        "access_token": ig["access_token"],
    }
    if cover_url:
        payload["cover_url"] = cover_url

    if dry_run:
        safe_payload = {k: ("***" if k == "access_token" else v) for k, v in payload.items()}
        return {
            "platform": "instagram",
            "status": "simulado",
            "dry_run": True,
            "endpoint": create_url,
            "publish_endpoint": publish_url,
            "video_url": video_url,
            "cover_url": cover_url,
            "payload": safe_payload,
            "message": "Simulação Instagram Reels validada com sucesso.",
        }

    created = _http_post_form(create_url, payload)
    creation_id = str(created.get("id") or "").strip()
    if not creation_id:
        raise RuntimeError(f"Instagram Graph API não retornou creation_id: {created}")

    # Polling de processamento do container de vídeo
    status_url = (
        f"https://graph.facebook.com/{graph_ver}/{creation_id}"
        f"?fields=status_code,status&access_token={urllib.parse.quote(ig['access_token'])}"
    )
    for _ in range(30):
        st = _http_get_json(status_url)
        code = str(st.get("status_code") or "").upper()
        if code == "FINISHED":
            break
        if code in {"ERROR", "EXPIRED"}:
            raise RuntimeError(f"Instagram recusou o processamento do Reel: {st}")
        time.sleep(3)

    published = _http_post_form(
        publish_url,
        {"creation_id": creation_id, "access_token": ig["access_token"]},
    )
    media_id = str(published.get("id") or "").strip()
    handle = str(ig.get("handle") or "").lstrip("@")
    url = f"https://www.instagram.com/{handle}/" if handle else ""
    return {
        "platform": "instagram",
        "status": "publicado",
        "external_id": media_id or creation_id,
        "url": url,
        "message": f"Reel publicado no Instagram ({media_id or creation_id}).",
    }


def publish_facebook_video(channel: Dict[str, Any], job_id: str, dry_run: bool = False) -> Dict[str, Any]:
    """Publica Vídeo Longo (16:9) ou Facebook Reel (9:16) na Página vinculada via Meta Graph API."""
    _, job, mp4_path = _load_job_and_mp4(job_id)
    vfmt = normalize_video_format(job.get("video_format"), aspect_ratio=job.get("aspect_ratio"))
    accounts = load_social_accounts(channel)
    fb = accounts["facebook"]
    if not fb.get("enabled"):
        raise ValueError("Página do Facebook não está habilitada neste canal.")
    if not fb.get("page_id") or not fb.get("access_token"):
        raise ValueError("Configure Page ID e Access Token da Página do Facebook antes de publicar.")

    graph_ver = fb.get("graph_api_version") or "v21.0"
    page_id = fb["page_id"]
    token = fb["access_token"]
    caption = job.get("fb_caption") or job.get("yt_description") or ""
    title = job.get("yt_title") or job.get("titulo") or job.get("tema") or "Vídeo"

    if vfmt == "short_9_16":
        if not fb.get("publish_reels", True):
            raise ValueError("Publicação de Facebook Reels está desativada nesta página.")
        video_url = _build_public_media_url(fb.get("public_media_base_url", ""), job_id, "video")
        reels_url = f"https://graph.facebook.com/{graph_ver}/{page_id}/video_reels"
        if dry_run:
            return {
                "platform": "facebook",
                "mode": "reel_9_16",
                "status": "simulado",
                "dry_run": True,
                "endpoint": reels_url,
                "video_url": video_url,
                "description": caption,
                "message": "Simulação Facebook Reels (9:16) validada com sucesso.",
            }

        start_resp = _http_post_form(
            reels_url,
            {"upload_phase": "start", "access_token": token},
        )
        video_id = str(start_resp.get("video_id") or "").strip()
        upload_url = str(start_resp.get("upload_url") or "").strip()
        if not video_id or not upload_url:
            raise RuntimeError(f"Facebook Reels não retornou video_id/upload_url: {start_resp}")

        # Upload via hosted file_url (suportado pelo rupload.facebook.com) ou binário direto
        file_size = os.path.getsize(mp4_path)
        with open(mp4_path, "rb") as stream:
            video_bytes = stream.read()
        up_req = urllib.request.Request(
            upload_url,
            data=video_bytes,
            headers={
                "Authorization": f"OAuth {token}",
                "offset": "0",
                "file_size": str(file_size),
                "Content-Type": "application/octet-stream",
            },
            method="POST",
        )
        with urllib.request.urlopen(up_req, timeout=180) as up_resp:
            up_resp.read()

        _http_post_form(
            reels_url,
            {
                "upload_phase": "finish",
                "video_id": video_id,
                "video_state": "PUBLISHED",
                "description": caption,
                "access_token": token,
            },
        )
        return {
            "platform": "facebook",
            "mode": "reel_9_16",
            "status": "publicado",
            "external_id": video_id,
            "url": f"https://www.facebook.com/reel/{video_id}",
            "message": f"Facebook Reel publicado ({video_id}).",
        }

    # Vídeo Longo 16:9
    if not fb.get("publish_long_videos", True):
        raise ValueError("Publicação de Vídeos Longos (16:9) está desativada nesta página do Facebook.")
    video_url = _build_public_media_url(fb.get("public_media_base_url", ""), job_id, "video")
    long_url = f"https://graph-video.facebook.com/{graph_ver}/{page_id}/videos"
    payload = {
        "file_url": video_url,
        "title": title,
        "description": caption,
        "access_token": token,
    }
    if dry_run:
        safe_payload = {k: ("***" if k == "access_token" else v) for k, v in payload.items()}
        return {
            "platform": "facebook",
            "mode": "long_16_9",
            "status": "simulado",
            "dry_run": True,
            "endpoint": long_url,
            "payload": safe_payload,
            "message": "Simulação Facebook Vídeo Longo (16:9) validada com sucesso.",
        }

    resp = _http_post_form(long_url, payload, timeout=180)
    video_id = str(resp.get("id") or "").strip()
    if not video_id:
        raise RuntimeError(f"Facebook Videos API não retornou ID: {resp}")
    return {
        "platform": "facebook",
        "mode": "long_16_9",
        "status": "publicado",
        "external_id": video_id,
        "url": f"https://www.facebook.com/{page_id}/videos/{video_id}",
        "message": f"Vídeo longo publicado na Página do Facebook ({video_id}).",
    }


def publish_tiktok_video(channel: Dict[str, Any], job_id: str, dry_run: bool = False) -> Dict[str, Any]:
    """Publica vídeo via TikTok Content Posting API v2 usando FILE_UPLOAD direto do MP4 local."""
    _, job, mp4_path = _load_job_and_mp4(job_id)
    vfmt = normalize_video_format(job.get("video_format"), aspect_ratio=job.get("aspect_ratio"))
    if vfmt != "short_9_16":
        raise ValueError("TikTok está configurado para vídeos curtos verticais (9:16).")

    accounts = load_social_accounts(channel)
    tt = accounts["tiktok"]
    if not tt.get("enabled"):
        raise ValueError("Conta do TikTok não está habilitada neste canal.")
    if not tt.get("access_token"):
        raise ValueError("Configure o Access Token do TikTok antes de publicar.")

    file_size = os.path.getsize(mp4_path)
    post_mode = tt.get("post_mode") or "inbox_draft"
    caption = (job.get("tiktok_caption") or job.get("yt_title") or "")[:220]

    source_info = {
        "source": "FILE_UPLOAD",
        "video_size": file_size,
        "chunk_size": file_size,
        "total_chunk_count": 1,
    }

    if post_mode == "inbox_draft":
        init_url = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
        init_body: Dict[str, Any] = {"source_info": source_info}
    else:
        init_url = "https://open.tiktokapis.com/v2/post/publish/video/init/"
        init_body = {
            "post_info": {
                "title": caption,
                "privacy_level": tt.get("privacy_level") or "SELF_ONLY",
                "disable_comment": bool(tt.get("disable_comment", False)),
                "disable_duet": bool(tt.get("disable_duet", False)),
                "disable_stitch": bool(tt.get("disable_stitch", False)),
            },
            "source_info": source_info,
        }

    if dry_run:
        return {
            "platform": "tiktok",
            "post_mode": post_mode,
            "status": "simulado",
            "dry_run": True,
            "endpoint": init_url,
            "file_size": file_size,
            "payload": init_body,
            "message": f"Simulação TikTok ({post_mode}, FILE_UPLOAD {file_size} bytes) validada.",
        }

    init_resp = _http_post_json(
        init_url,
        init_body,
        headers={"Authorization": f"Bearer {tt['access_token']}"},
        timeout=60,
    )
    data = init_resp.get("data") or {}
    upload_url = str(data.get("upload_url") or "").strip()
    publish_id = str(data.get("publish_id") or "").strip()
    if not upload_url:
        raise RuntimeError(f"TikTok API não retornou upload_url: {init_resp}")

    with open(mp4_path, "rb") as stream:
        video_bytes = stream.read()
    put_req = urllib.request.Request(
        upload_url,
        data=video_bytes,
        headers={
            "Content-Type": "video/mp4",
            "Content-Length": str(file_size),
            "Content-Range": f"bytes 0-{file_size - 1}/{file_size}",
        },
        method="PUT",
    )
    with urllib.request.urlopen(put_req, timeout=240) as put_resp:
        put_resp.read()

    handle = str(tt.get("handle") or "").lstrip("@")
    url = f"https://www.tiktok.com/@{handle}" if handle else ""
    final_status = "rascunho" if post_mode == "inbox_draft" else "publicado"
    msg = (
        f"Vídeo enviado para Rascunhos (Inbox) do TikTok ({publish_id})."
        if post_mode == "inbox_draft"
        else f"Vídeo publicado no TikTok ({publish_id})."
    )
    return {
        "platform": "tiktok",
        "post_mode": post_mode,
        "status": final_status,
        "external_id": publish_id,
        "url": url,
        "message": msg,
    }


def publish_kwai_pack(channel: Dict[str, Any], job_id: str, dry_run: bool = False) -> Dict[str, Any]:
    """Gera Pacote Pronto Kwai em exports/kwai/ e dispara webhook assinado opcional se configurado."""
    _, job, mp4_path = _load_job_and_mp4(job_id)
    accounts = load_social_accounts(channel)
    kw = accounts["kwai"]

    job_dir = os.path.dirname(mp4_path)
    export_dir = os.path.join(job_dir, "exports", "kwai")
    os.makedirs(export_dir, exist_ok=True)

    dst_video = os.path.join(export_dir, "video.mp4")
    if os.path.realpath(mp4_path) != os.path.realpath(dst_video):
        shutil.copyfile(mp4_path, dst_video)

    cover_src = job.get("cover_vertical_path") or job.get("thumbnail_path") or ""
    dst_cover = ""
    if cover_src and os.path.isfile(cover_src):
        dst_cover = os.path.join(export_dir, "cover_vertical.jpg")
        if os.path.realpath(cover_src) != os.path.realpath(dst_cover):
            shutil.copyfile(cover_src, dst_cover)

    caption = job.get("kwai_caption") or job.get("yt_description") or job.get("yt_title") or ""
    caption_path = os.path.join(export_dir, "legenda_kwai.txt")
    with open(caption_path, "w", encoding="utf-8") as handle:
        handle.write(caption + "\n")

    mode = kw.get("mode") or "export_pack"
    webhook_url = str(kw.get("webhook_url") or "").strip()
    webhook_sent = False

    if mode == "webhook" and webhook_url and not dry_run:
        safe_webhook_url = _validate_http_url(webhook_url, allowed_schemes=("http", "https"), label="webhook_url do Kwai")
        body_obj = {
            "platform": "kwai",
            "job_id": job_id,
            "channel_slug": channel["slug"],
            "handle": kw.get("handle") or "",
            "profile_url": kw.get("profile_url") or "",
            "video_path": dst_video,
            "cover_path": dst_cover,
            "caption": caption,
            "export_dir": export_dir,
        }
        raw_bytes = json.dumps(body_obj, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        secret = str(kw.get("webhook_secret") or "").strip()
        if secret:
            sig = hmac.new(secret.encode("utf-8"), raw_bytes, hashlib.sha256).hexdigest()
            headers["X-VF-Signature"] = f"sha256={sig}"
        req = urllib.request.Request(safe_webhook_url, data=raw_bytes, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=30) as resp:
            resp.read()
        webhook_sent = True

    return {
        "platform": "kwai",
        "mode": mode,
        "status": "pacote_pronto" if not webhook_sent else "publicado",
        "dry_run": bool(dry_run),
        "export_dir": export_dir,
        "files": {
            "video": dst_video,
            "cover": dst_cover,
            "caption": caption_path,
        },
        "webhook_sent": webhook_sent,
        "url": kw.get("profile_url") or "",
        "message": (
            f"Pacote Kwai gerado em {export_dir} e webhook disparado."
            if webhook_sent
            else f"Pacote Pronto Kwai gerado em {export_dir} (video.mp4, capa e legenda_kwai.txt)."
        ),
    }


def publish_multiplatform(
    channel: Dict[str, Any],
    job_id: str,
    targets: Optional[List[str]] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Orquestra publicação em múltiplas plataformas sem que a falha de uma aborte as demais."""
    raw_job = get_video_job(job_id)
    if not raw_job:
        raise LookupError("Job não encontrado.")
    job = enrich_video_job(raw_job)

    req_targets = targets if targets is not None else (job.get("publish_targets") or ["youtube"])
    normalized_targets: List[str] = []
    for t in req_targets:
        key = str(t or "").strip().lower()
        if key in VALID_PLATFORMS and key not in normalized_targets:
            normalized_targets.append(key)
    if not normalized_targets:
        raise ValueError("Selecione ao menos um destino válido de publicação.")

    results: Dict[str, Any] = dict(job.get("publish_results") or {})
    run_results: Dict[str, Any] = {}
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    for target in normalized_targets:
        try:
            if target == "youtube":
                yt_res = publish_video_job(job_id, dry_run=dry_run)
                entry = {
                    "platform": "youtube",
                    "status": "simulado" if dry_run else yt_res.get("status", "publicado"),
                    "external_id": yt_res.get("youtube_video_id") or "",
                    "url": yt_res.get("youtube_url") or "",
                    "publish_at": yt_res.get("publish_at") or "",
                    "dry_run": bool(dry_run),
                    "message": (
                        "Simulação YouTube validada com sucesso."
                        if dry_run
                        else f"YouTube: {yt_res.get('status')} ({yt_res.get('youtube_video_id')})."
                    ),
                    "updated_at": now_iso,
                }
            elif target == "instagram":
                entry = publish_instagram_reel(channel, job_id, dry_run=dry_run)
                entry["updated_at"] = now_iso
            elif target == "facebook":
                entry = publish_facebook_video(channel, job_id, dry_run=dry_run)
                entry["updated_at"] = now_iso
            elif target == "tiktok":
                entry = publish_tiktok_video(channel, job_id, dry_run=dry_run)
                entry["updated_at"] = now_iso
            elif target == "kwai":
                entry = publish_kwai_pack(channel, job_id, dry_run=dry_run)
                entry["updated_at"] = now_iso
            else:
                continue
        except Exception as exc:
            safe_err = _sanitize_error_message(str(exc) or type(exc).__name__)
            entry = {
                "platform": target,
                "status": "erro",
                "error": safe_err,
                "message": f"Erro em {target}: {safe_err}",
                "dry_run": bool(dry_run),
                "updated_at": now_iso,
            }
        run_results[target] = entry
        results[target] = entry

    write_job_meta(raw_job, {"publish_results": results, "publish_targets": normalized_targets})
    # Sincroniza checkpoint.json de publicação se a pasta do job existir
    job_dir = (job.get("checkpoint") or {}).get("job_dir") or (
        os.path.dirname(job["caminho_mp4"]) if job.get("caminho_mp4") else ""
    )
    if job_dir and os.path.isdir(job_dir):
        from core.video_factory.checkpoints import load_checkpoint, save_checkpoint

        cp = load_checkpoint(job_dir)
        cp["publish"] = results
        save_checkpoint(job_dir, cp)

    ok_count = sum(1 for item in run_results.values() if item.get("status") != "erro")
    err_count = len(run_results) - ok_count
    return {
        "ok": err_count == 0,
        "partial_success": ok_count > 0 and err_count > 0,
        "dry_run": bool(dry_run),
        "job_id": job_id,
        "targets": normalized_targets,
        "results": run_results,
        "publish_results": results,
        "summary": f"{ok_count}/{len(run_results)} destino(s) concluído(s).",
    }


COMPLETED_PUBLISH_STATUSES = {"publicado", "agendado", "rascunho", "pacote_pronto"}


def retry_failed_platforms(job_id: str, dry_run: bool = False) -> Dict[str, Any]:
    """Re-tenta publicação APENAS nos destinos com erro ou pendentes, sem duplicar redes já concluídas."""
    raw_job = get_video_job(job_id)
    if not raw_job:
        raise LookupError("Job não encontrado.")
    job = enrich_video_job(raw_job)
    channel = get_channel(int(job["channel_id"]), enriched=True)
    if not channel:
        raise LookupError("Canal do job não encontrado.")

    all_targets = [
        str(t).strip().lower()
        for t in (job.get("publish_targets") or ["youtube"])
        if str(t).strip().lower() in VALID_PLATFORMS
    ] or ["youtube"]
    existing_results = dict(job.get("publish_results") or {})

    skipped_completed: List[str] = []
    pending_targets: List[str] = []
    for target in all_targets:
        prev = existing_results.get(target)
        prev_status = str((prev or {}).get("status") or "").strip().lower()
        if prev_status in COMPLETED_PUBLISH_STATUSES:
            skipped_completed.append(target)
        else:
            pending_targets.append(target)

    if not pending_targets:
        return {
            "ok": True,
            "dry_run": bool(dry_run),
            "job_id": job_id,
            "retried_targets": [],
            "skipped_completed": skipped_completed,
            "results": {},
            "publish_results": existing_results,
            "summary": "Todas as redes selecionadas já foram concluídas (nenhuma re-tentativa necessária).",
        }

    report = publish_multiplatform(channel, job_id, targets=pending_targets, dry_run=dry_run)
    # Preserva publish_targets completo no job_meta
    write_job_meta(raw_job, {"publish_targets": all_targets})
    report["retried_targets"] = pending_targets
    report["skipped_completed"] = skipped_completed
    return report


def start_multiplatform_publish_async(job_id: str, targets: Optional[List[str]] = None) -> None:
    raw_job = get_video_job(job_id)
    if not raw_job:
        raise LookupError("Job não encontrado.")
    job = enrich_video_job(raw_job)
    channel = get_channel(int(job["channel_id"]), enriched=True)
    if not channel:
        raise LookupError("Canal do job não encontrado.")

    chosen = targets if targets else (job.get("publish_targets") or ["youtube"])
    update_video_job(
        job_id,
        status="publicando",
        etapa="publicando_multiredes",
        mensagem=f"Publicando vídeo nos destinos selecionados ({', '.join(chosen)})...",
        erro=None,
    )

    def _worker() -> None:
        try:
            report = publish_multiplatform(channel, job_id, targets=chosen, dry_run=False)
            results = report["results"]
            errors = [f"{k}: {v.get('error')}" for k, v in results.items() if v.get("status") == "erro"]
            any_ok = any(v.get("status") != "erro" for v in results.values())
            yt_status = (results.get("youtube") or {}).get("status")

            if not any_ok:
                err_msg = "; ".join(errors) or "Falha ao publicar em todos os destinos."
                update_video_job(
                    job_id,
                    status="erro",
                    etapa="erro_publicacao",
                    mensagem=f"Falha na publicação: {err_msg}",
                    erro=err_msg,
                )
            else:
                final_status = "agendado" if yt_status == "agendado" else "publicado"
                msg = f"Publicação multi-redes finalizada ({report['summary']})"
                if errors:
                    msg += f" | Avisos: {'; '.join(errors)}"
                update_video_job(
                    job_id,
                    status=final_status,
                    etapa="publicado",
                    progresso=100.0,
                    mensagem=msg,
                    erro="; ".join(errors) if errors else None,
                )
        except Exception as exc:
            err_msg = str(exc) or type(exc).__name__
            registrar_log(f"[VideoFactory] Erro publicação multi-redes job={job_id}: {err_msg}")
            update_video_job(
                job_id,
                status="erro",
                etapa="erro_publicacao",
                mensagem=f"Falha na publicação: {err_msg}",
                erro=err_msg,
            )

    threading.Thread(target=_worker, name=f"vf-mpub-{job_id}", daemon=True).start()
