import json
import os
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Tuple
from urllib.parse import quote, unquote

from core.config import MAX_UPLOAD_BYTES, UPLOAD_CHUNK_BYTES
from core.utils import registrar_log
from core.video_factory.appearance import COLOR_KEYS, MAX_HEIGHT, MIN_HEIGHT, OPTIONS
from core.video_factory.blender_renderer import (
    ALLOWED_3D_EXTENSIONS,
    delete_3d_model,
    detect_blender_environment,
    get_models_3d_root,
    list_extra_assets_grouped,
    render_iso_sprites,
    save_3d_model,
)
from core.video_factory.cast_manager import cast_slug, delete_actor, load_cast, save_actor
from core.video_factory.character_generator import (
    MAX_UPLOAD_BYTES as MAX_CAST_MODEL_BYTES,
    CharacterError,
    generate_model,
    import_model,
    maker_available,
    start_maker,
)
from core.video_factory.pz_pack_reader import (
    build_or_load_pz_index,
    get_pz_status,
)
from core.video_factory.pz_skin_compositor import export_pz_body_to_obj
from core.video_factory.pz_character_studio import (
    delete_character as delete_pz_character,
    export_character_glb as export_pz_character_glb,
    list_character_options as list_pz_character_options,
    list_characters as list_pz_characters,
    render_character_preview as render_pz_character_preview,
    render_character_skin_texture as render_pz_character_skin_texture,
    resolve_safe_character_preview_path,
    resolve_safe_character_skin_path,
    save_character as save_pz_character,
)
from core.video_factory.spritesheet import (
    DEFAULT_CELL_HEIGHT,
    DEFAULT_CELL_WIDTH,
    DEFAULT_COLUMNS,
    build_spritesheet,
    resolve_safe_iso_batch_dir,
    resolve_safe_iso_file,
    sanitize_batch_name,
)
from core.video_factory.dna_extractor import refine_channel_dna, start_dna_extraction
from core.video_factory.pipeline import (
    cancel_auto_resume,
    get_job_checkpoint_details,
    regenerate_job_script_from_scene,
    regenerate_video_job,
    resume_video_production,
    start_video_production,
    update_job_script_and_reconcile,
)
from core.video_factory.scheduler import get_scheduler
from core.video_factory.script_generator import list_templates
from core.video_factory.sfx_organizer import (
    get_default_sfx_dir,
    get_sfx_job,
    get_sfx_status,
    resolve_safe_sfx_audio_path,
    start_sfx_organization,
)
from core.video_factory.social_publishers import (
    get_masked_social_accounts,
    publish_multiplatform,
    retry_failed_platforms,
    save_social_accounts,
    start_multiplatform_publish_async,
)
from core.video_factory.pixar_provider import styles_status
from core.video_factory.style_registry import default_style_id, list_families
from core.video_factory.visual_presets import list_visual_presets
from core.video_factory.voice_cloner import (
    ALLOWED_VOICE_REF_EXTENSIONS,
    check_voice_server_health,
    delete_saved_voice,
    generate_voice_preview,
    get_voices_library_root,
    list_saved_voices,
    load_voice_profile,
    normalize_voice_reference_audio,
    resolve_safe_saved_voice_audio_path,
    resolve_safe_voice_audio_path,
    restart_voxcpm2_server,
    save_voice_preset,
    save_voice_profile,
    start_voxcpm2_server,
    stop_voxcpm2_server,
    test_saved_voice,
)
from core.video_factory.storage import (
    ASSET_KIND_DIRS,
    VALID_REF_SLOTS,
    create_channel,
    delete_channel,
    delete_channel_asset,
    delete_video_job,
    enrich_video_job,
    ensure_channel_asset_dirs,
    ensure_channel_dir,
    get_channel,
    get_channel_files,
    get_video_job,
    list_channel_assets,
    list_channels,
    list_video_jobs,
    resolve_safe_asset_path,
    update_channel,
    update_video_job,
    write_job_meta,
)
from core.video_factory.youtube_publisher import (
    get_channel_quota_status,
    publish_video_job,
    start_publish_job_async,
)

YOUTUBE_CHANNEL_SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube",
]

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}
_CHANNEL_ACTION_RE = re.compile(r"^/api/video-factory/channels/(\d+)(?:/([a-z0-9-]+(?:/[a-z0-9-]+)?))?$")
_DNA_STATUS_RE = re.compile(r"^/api/video-factory/dna-status/([A-Za-z0-9_-]+)$")
_SFX_JOB_RE = re.compile(r"^/api/video-factory/sfx/job/([A-Za-z0-9_-]+)$")
_VOICE_ITEM_RE = re.compile(r"^/api/video-factory/voices/([A-Za-z0-9_-]+)(?:/([a-z0-9-]+))?$")
_JOB_ITEM_RE = re.compile(r"^/api/video-factory/jobs/([A-Za-z0-9_-]+)(?:/([a-z0-9-]+))?$")
_MEDIA_VIDEO_RE = re.compile(r"^/api/video-factory/media/([A-Za-z0-9_-]+)/video$")
_MEDIA_THUMB_RE = re.compile(r"^/api/video-factory/media/([A-Za-z0-9_-]+)/thumbnail$")
_MEDIA_COVER_VERTICAL_RE = re.compile(r"^/api/video-factory/media/([A-Za-z0-9_-]+)/cover-vertical$")
_MEDIA_PREVIEW_RE = re.compile(r"^/api/video-factory/media/([A-Za-z0-9_-]+)/preview/(\d+)$")
_PZ_CHAR_ITEM_RE = re.compile(r"^/api/video-factory/pz/characters/([A-Za-z0-9_.\-%]+)$")
_PZ_CHAR_PREVIEW_RE = re.compile(r"^/api/video-factory/pz/character-previews/(.+)$")
_PZ_CHAR_SKIN_RE = re.compile(r"^/api/video-factory/pz/character-skins/(.+)$")
_RANGE_HEADER_RE = re.compile(r"bytes=(\d*)-(\d*)")
_MULTIPART_NAME_RE = re.compile(r'name="([^"]+)"')
_MULTIPART_FILENAME_RE = re.compile(r'filename="([^"]*)"')


def _read_json_body(handler: Any, max_bytes: int = 10 * 1024 * 1024) -> Dict[str, Any]:
    try:
        length = int(handler.headers.get("Content-Length", "0") or "0")
    except ValueError as exc:
        raise ValueError("Content-Length inválido.") from exc
    if length < 0 or length > max_bytes:
        raise ValueError("Corpo da requisição excede o limite permitido.")
    raw = handler.rfile.read(length) if length > 0 else b""
    if not raw.strip():
        return {}
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"JSON inválido na requisição: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError("O corpo JSON deve ser um objeto.")
    return payload


def _extract_boundary(content_type: str) -> bytes:
    for part in content_type.split(";"):
        piece = part.strip()
        if piece.lower().startswith("boundary="):
            token = piece.split("=", 1)[1].strip().strip('"')
            if token:
                return ("--" + token).encode("latin-1")
    raise ValueError("Boundary multipart ausente no Content-Type.")


def _stream_multipart_upload(
    handler: Any,
    content_type: str,
    content_length: int,
    dest_dir: str,
) -> Tuple[Dict[str, str], str, str]:
    """Lê multipart/form-data em chunks gravando o arquivo em disco sem carregar tudo na RAM."""
    if content_length <= 0 or content_length > MAX_UPLOAD_BYTES:
        raise ValueError(f"Tamanho do upload inválido (limite: {MAX_UPLOAD_BYTES} bytes).")

    boundary = _extract_boundary(content_type)
    os.makedirs(dest_dir, exist_ok=True)
    temp_path = os.path.join(dest_dir, f".upload_{uuid.uuid4().hex}.tmp")

    remaining = content_length
    buf = bytearray()
    chunk_size = max(65536, int(UPLOAD_CHUNK_BYTES or 1024 * 1024))

    def read_more() -> bool:
        nonlocal remaining
        if remaining <= 0:
            return False
        piece = handler.rfile.read(min(chunk_size, remaining))
        if not piece:
            remaining = 0
            return False
        remaining -= len(piece)
        buf.extend(piece)
        return True

    while boundary not in buf:
        if not read_more():
            raise ValueError("Corpo multipart inválido: boundary inicial não encontrado.")

    idx = buf.find(boundary)
    del buf[:idx + len(boundary)]

    fields: Dict[str, str] = {}
    uploaded_filename = ""
    file_written = False

    try:
        while True:
            while len(buf) < 4 and read_more():
                pass
            if buf.startswith(b"--"):
                break
            if buf.startswith(b"\r\n"):
                del buf[:2]
            elif buf.startswith(b"\n"):
                del buf[:1]

            while b"\r\n\r\n" not in buf:
                if not read_more():
                    raise ValueError("Cabeçalho de parte multipart incompleto.")
                if len(buf) > 128 * 1024:
                    raise ValueError("Cabeçalho multipart excedeu o tamanho permitido.")

            header_end = buf.find(b"\r\n\r\n")
            header_text = bytes(buf[:header_end]).decode("latin-1", errors="replace")
            del buf[:header_end + 4]

            name_match = _MULTIPART_NAME_RE.search(header_text)
            field_name = name_match.group(1) if name_match else ""
            filename_match = _MULTIPART_FILENAME_RE.search(header_text)
            is_file_part = filename_match is not None or field_name == "file"

            delimiter = b"\r\n" + boundary
            keep_tail = len(delimiter) + 4

            if is_file_part:
                if filename_match:
                    uploaded_filename = os.path.basename(filename_match.group(1).strip())
                with open(temp_path, "wb") as out_file:
                    while True:
                        pos = buf.find(delimiter)
                        if pos >= 0:
                            out_file.write(buf[:pos])
                            del buf[:pos + len(delimiter)]
                            break
                        if remaining <= 0:
                            out_file.write(buf)
                            buf.clear()
                            break
                        if len(buf) > keep_tail:
                            out_file.write(buf[:-keep_tail])
                            del buf[:-keep_tail]
                        if not read_more():
                            out_file.write(buf)
                            buf.clear()
                            break
                file_written = True
            else:
                field_bytes = bytearray()
                while True:
                    pos = buf.find(delimiter)
                    if pos >= 0:
                        field_bytes.extend(buf[:pos])
                        del buf[:pos + len(delimiter)]
                        break
                    if remaining <= 0:
                        field_bytes.extend(buf)
                        buf.clear()
                        break
                    if len(buf) > keep_tail:
                        field_bytes.extend(buf[:-keep_tail])
                        del buf[:-keep_tail]
                    if not read_more():
                        field_bytes.extend(buf)
                        buf.clear()
                        break
                if field_name:
                    fields[field_name] = field_bytes.decode("utf-8", errors="replace").strip()

        if not file_written or not os.path.isfile(temp_path) or os.path.getsize(temp_path) <= 0:
            raise ValueError("Nenhum arquivo válido foi recebido no upload.")
        return fields, uploaded_filename, temp_path
    except Exception:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass
        raise


def _stream_raw_binary_upload(handler: Any, content_length: int, dest_dir: str) -> str:
    if content_length <= 0 or content_length > MAX_UPLOAD_BYTES:
        raise ValueError(f"Tamanho do upload inválido (limite: {MAX_UPLOAD_BYTES} bytes).")
    os.makedirs(dest_dir, exist_ok=True)
    temp_path = os.path.join(dest_dir, f".upload_{uuid.uuid4().hex}.tmp")
    remaining = content_length
    chunk_size = max(65536, int(UPLOAD_CHUNK_BYTES or 1024 * 1024))
    try:
        with open(temp_path, "wb") as out_file:
            while remaining > 0:
                chunk = handler.rfile.read(min(chunk_size, remaining))
                if not chunk:
                    break
                out_file.write(chunk)
                remaining -= len(chunk)
        if not os.path.isfile(temp_path) or os.path.getsize(temp_path) <= 0:
            raise ValueError("Arquivo binário enviado está vazio.")
        return temp_path
    except Exception:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass
        raise


def _copy_file_in_chunks(source_path: str, temp_path: str) -> None:
    chunk_size = max(65536, int(UPLOAD_CHUNK_BYTES or 1024 * 1024))
    with open(source_path, "rb") as src, open(temp_path, "wb") as dst:
        while True:
            chunk = src.read(chunk_size)
            if not chunk:
                break
            dst.write(chunk)


def _handle_upload_ref(handler: Any, channel_id: int, query_params: Dict[str, Any]) -> None:
    channel = get_channel(channel_id)
    if not channel:
        handler._send_json({"error": "Canal não encontrado."}, status=404)
        return

    files = get_channel_files(channel["slug"])
    channel_dir = files["dir"]
    content_type = (handler.headers.get("Content-Type") or "").strip()
    content_type_lower = content_type.lower()
    query_slot = str((query_params.get("slot") or [""])[0]).strip().lower()
    header_slot = str(handler.headers.get("X-Ref-Slot") or "").strip().lower()
    default_slot = query_slot or header_slot

    if content_type_lower.startswith("application/json"):
        payload = _read_json_body(handler)
        slot = str(payload.get("slot") or default_slot).strip().lower()
        local_path = str(payload.get("local_path") or "").strip().strip('"')
        if slot not in VALID_REF_SLOTS:
            raise ValueError("Slot inválido. Use 'ref1', 'ref2' ou 'ref3'.")
        if not local_path or not os.path.isfile(local_path):
            raise ValueError("Arquivo local não encontrado no caminho informado.")
        ext = os.path.splitext(local_path)[1].lower()
        if ext and ext not in ALLOWED_VIDEO_EXTENSIONS:
            raise ValueError("Formato de vídeo não suportado. Use MP4, MOV, MKV ou WEBM.")
        if os.path.getsize(local_path) <= 0:
            raise ValueError("O arquivo de vídeo local está vazio.")

        dest_path = files[slot]
        channel_root = Path(channel_dir).resolve()
        if not Path(dest_path).resolve().is_relative_to(channel_root):
            raise PermissionError("Destino de referência fora da pasta do canal.")
        if os.path.realpath(local_path) != os.path.realpath(dest_path):
            temp_path = os.path.join(channel_dir, f".copy_{uuid.uuid4().hex}.tmp")
            try:
                _copy_file_in_chunks(local_path, temp_path)
                os.replace(temp_path, dest_path)
            except Exception:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
                raise
    elif content_type_lower.startswith("multipart/form-data"):
        content_length = int(handler.headers.get("Content-Length", "0") or "0")
        fields, uploaded_name, temp_path = _stream_multipart_upload(handler, content_type, content_length, channel_dir)
        slot = (fields.get("slot") or default_slot).strip().lower()
        if slot not in VALID_REF_SLOTS:
            if os.path.exists(temp_path):
                os.remove(temp_path)
            raise ValueError("Slot inválido. Informe 'slot' como 'ref1', 'ref2' ou 'ref3'.")
        ext = os.path.splitext(uploaded_name or "")[1].lower()
        if ext and ext not in ALLOWED_VIDEO_EXTENSIONS:
            if os.path.exists(temp_path):
                os.remove(temp_path)
            raise ValueError("Formato de vídeo não suportado. Use MP4, MOV, MKV ou WEBM.")
        dest_path = files[slot]
        channel_root = Path(channel_dir).resolve()
        if not Path(dest_path).resolve().is_relative_to(channel_root):
            if os.path.exists(temp_path):
                os.remove(temp_path)
            raise PermissionError("Destino de referência fora da pasta do canal.")
        os.replace(temp_path, dest_path)
    else:
        slot = default_slot
        if slot not in VALID_REF_SLOTS:
            raise ValueError("Para upload binário, informe o slot (?slot=ref1 ou cabeçalho X-Ref-Slot).")
        content_length = int(handler.headers.get("Content-Length", "0") or "0")
        temp_path = _stream_raw_binary_upload(handler, content_length, channel_dir)
        dest_path = files[slot]
        channel_root = Path(channel_dir).resolve()
        if not Path(dest_path).resolve().is_relative_to(channel_root):
            if os.path.exists(temp_path):
                os.remove(temp_path)
            raise PermissionError("Destino de referência fora da pasta do canal.")
        os.replace(temp_path, dest_path)

    enriched = get_channel(channel_id, enriched=True)
    registrar_log(f"[VideoFactory] Referência {slot} salva para canal={channel['slug']}")
    handler._send_json({
        "ok": True,
        "slot": slot,
        "path": dest_path,
        "size_bytes": os.path.getsize(dest_path),
        "channel": enriched,
    })


def _handle_asset_upload(handler: Any, channel_id: int, query_params: Dict[str, Any]) -> None:
    channel = get_channel(channel_id)
    if not channel:
        handler._send_json({"error": "Canal não encontrado."}, status=404)
        return

    slug = channel["slug"]
    asset_dirs = ensure_channel_asset_dirs(slug)
    content_type = (handler.headers.get("Content-Type") or "").strip()
    content_type_lower = content_type.lower()
    default_kind = str(
        (query_params.get("kind") or [""])[0] or handler.headers.get("X-Asset-Kind") or ""
    ).strip().lower()
    default_filename = str(
        (query_params.get("filename") or [""])[0] or handler.headers.get("X-Asset-Filename") or ""
    ).strip()

    if content_type_lower.startswith("application/json"):
        payload = _read_json_body(handler)
        kind = str(payload.get("kind") or default_kind).strip().lower()
        if kind not in ASSET_KIND_DIRS:
            raise ValueError("Tipo de asset inválido. Use 'broll' ou 'bgm'.")
        local_path = str(payload.get("local_path") or "").strip().strip('"')
        if not local_path or not os.path.isfile(local_path):
            raise ValueError("Arquivo local não encontrado no caminho informado.")
        if os.path.getsize(local_path) <= 0:
            raise ValueError("O arquivo local informado está vazio.")
        raw_name = str(payload.get("filename") or os.path.basename(local_path)).strip()
        dest_path = resolve_safe_asset_path(slug, kind, raw_name)
        if os.path.realpath(local_path) != os.path.realpath(dest_path):
            temp_path = os.path.join(asset_dirs[kind], f".copy_{uuid.uuid4().hex}.tmp")
            try:
                _copy_file_in_chunks(local_path, temp_path)
                os.replace(temp_path, dest_path)
            except Exception:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
                raise
    elif content_type_lower.startswith("multipart/form-data"):
        content_length = int(handler.headers.get("Content-Length", "0") or "0")
        staging_dir = ensure_channel_dir(slug)
        fields, uploaded_name, temp_path = _stream_multipart_upload(
            handler, content_type, content_length, staging_dir
        )
        try:
            kind = str(fields.get("kind") or default_kind).strip().lower()
            if kind not in ASSET_KIND_DIRS:
                raise ValueError("Tipo de asset inválido. Use 'broll' ou 'bgm'.")
            raw_name = fields.get("filename") or uploaded_name or default_filename
            if not raw_name:
                raise ValueError("Nome do arquivo ausente no upload.")
            dest_path = resolve_safe_asset_path(slug, kind, raw_name)
            os.replace(temp_path, dest_path)
        except Exception:
            if os.path.exists(temp_path):
                os.remove(temp_path)
            raise
    else:
        kind = default_kind
        if kind not in ASSET_KIND_DIRS:
            raise ValueError("Para upload binário, informe kind (?kind=broll ou ?kind=bgm).")
        if not default_filename:
            raise ValueError("Para upload binário, informe filename (?filename=clip.mp4).")
        dest_path = resolve_safe_asset_path(slug, kind, default_filename)
        content_length = int(handler.headers.get("Content-Length", "0") or "0")
        temp_path = _stream_raw_binary_upload(handler, content_length, asset_dirs[kind])
        os.replace(temp_path, dest_path)

    assets = list_channel_assets(slug)
    registrar_log(f"[VideoFactory] Asset {kind} salvo para canal={slug}: {os.path.basename(dest_path)}")
    handler._send_json(
        {
            "ok": True,
            "kind": kind,
            "filename": os.path.basename(dest_path),
            "size_bytes": os.path.getsize(dest_path),
            "assets": assets,
            "channel": get_channel(channel_id, enriched=True),
        },
        status=201,
    )


def _handle_create_or_update_saved_voice(handler: Any) -> None:
    content_type = (handler.headers.get("Content-Type") or "").strip()
    content_type_lower = content_type.lower()
    lib_root = get_voices_library_root()

    temp_src = ""
    should_cleanup = False
    try:
        if content_type_lower.startswith("multipart/form-data"):
            content_length = int(handler.headers.get("Content-Length", "0") or "0")
            fields, uploaded_name, temp_src = _stream_multipart_upload(handler, content_type, content_length, lib_root)
            should_cleanup = True
            ext = os.path.splitext(uploaded_name or "")[1].lower()
            if ext and ext not in ALLOWED_VOICE_REF_EXTENSIONS:
                raise ValueError(f"Formato de áudio não suportado ({ext}). Use WAV, MP3, OGG, FLAC ou M4A.")
            payload: Dict[str, Any] = dict(fields)
            if "fallback_to_edge" in payload:
                payload["fallback_to_edge"] = str(payload["fallback_to_edge"]).lower() in {"1", "true", "sim", "on"}
            voice = save_voice_preset(
                name=payload.get("name") or "",
                payload=payload,
                source_audio_path=temp_src,
                voice_id=payload.get("voice_id") or None,
                from_channel_id=int(payload["from_channel_id"]) if payload.get("from_channel_id") else None,
            )
        else:
            payload = _read_json_body(handler)
            local_path = str(payload.get("local_path") or "").strip().strip('"')
            if local_path:
                if not os.path.isfile(local_path):
                    raise ValueError("Arquivo local de voz não encontrado no caminho informado.")
                ext = os.path.splitext(local_path)[1].lower()
                if ext and ext not in ALLOWED_VOICE_REF_EXTENSIONS:
                    raise ValueError(f"Formato de áudio não suportado ({ext}). Use WAV, MP3, OGG, FLAC ou M4A.")
                temp_src = local_path
            from_ch = payload.get("from_channel_id")
            voice = save_voice_preset(
                name=str(payload.get("name") or "").strip(),
                payload=payload,
                source_audio_path=temp_src or None,
                voice_id=str(payload.get("voice_id") or "").strip() or None,
                from_channel_id=int(from_ch) if from_ch is not None and str(from_ch).strip() != "" else None,
            )
    finally:
        if should_cleanup and temp_src and os.path.exists(temp_src):
            try:
                os.remove(temp_src)
            except OSError:
                pass

    handler._send_json({"ok": True, "voice": voice, "voices": list_saved_voices()}, status=201)


def _handle_voice_ref_upload(handler: Any, channel_id: int) -> None:
    channel = get_channel(channel_id)
    if not channel:
        handler._send_json({"error": "Canal não encontrado."}, status=404)
        return

    files = get_channel_files(channel["slug"])
    voice_dir = files["voice_dir"]
    dest_wav = files["voice_ref"]
    content_type = (handler.headers.get("Content-Type") or "").strip()
    content_type_lower = content_type.lower()

    temp_src = ""
    should_cleanup = False
    try:
        if content_type_lower.startswith("application/json"):
            payload = _read_json_body(handler)
            local_path = str(payload.get("local_path") or "").strip().strip('"')
            if not local_path or not os.path.isfile(local_path):
                raise ValueError("Arquivo local de voz não encontrado no caminho informado.")
            ext = os.path.splitext(local_path)[1].lower()
            if ext and ext not in ALLOWED_VOICE_REF_EXTENSIONS:
                raise ValueError(
                    f"Formato de áudio não suportado ({ext}). Use WAV, MP3, OGG, FLAC ou M4A."
                )
            temp_src = local_path
        elif content_type_lower.startswith("multipart/form-data"):
            content_length = int(handler.headers.get("Content-Length", "0") or "0")
            _, uploaded_name, temp_src = _stream_multipart_upload(handler, content_type, content_length, voice_dir)
            should_cleanup = True
            ext = os.path.splitext(uploaded_name or "")[1].lower()
            if ext and ext not in ALLOWED_VOICE_REF_EXTENSIONS:
                raise ValueError(
                    f"Formato de áudio não suportado ({ext}). Use WAV, MP3, OGG, FLAC ou M4A."
                )
        else:
            content_length = int(handler.headers.get("Content-Length", "0") or "0")
            temp_src = _stream_raw_binary_upload(handler, content_length, voice_dir)
            should_cleanup = True

        info = normalize_voice_reference_audio(temp_src, dest_wav)
    finally:
        if should_cleanup and temp_src and os.path.exists(temp_src):
            try:
                os.remove(temp_src)
            except OSError:
                pass

    profile = load_voice_profile(channel)
    registrar_log(f"[VideoFactory] Referência de voz 48 kHz mono salva para canal={channel['slug']}")
    handler._send_json(
        {
            "ok": True,
            "voice": profile,
            "audio_info": info,
            "audio_url": f"/api/video-factory/channels/{channel_id}/voice/audio?kind=ref&ts={int(os.path.getmtime(dest_wav))}",
            "channel": get_channel(channel_id, enriched=True),
        },
        status=201,
    )


def _extract_multipart_json_file(handler: Any, content_type: str, content_length: int) -> Dict[str, Any]:
    if content_length <= 0 or content_length > 5 * 1024 * 1024:
        raise ValueError("Arquivo client_secret.json inválido ou maior que 5 MB.")
    boundary = _extract_boundary(content_type)
    raw_body = handler.rfile.read(content_length)
    for part in raw_body.split(boundary):
        if b"\r\n\r\n" not in part:
            continue
        headers_raw, payload = part.split(b"\r\n\r\n", 1)
        header_text = headers_raw.decode("latin-1", errors="replace")
        if 'name="file"' not in header_text and 'filename=' not in header_text:
            continue
        content = payload.rstrip(b"\r\n")
        if not content:
            raise ValueError("Arquivo client_secret.json está vazio.")
        parsed = json.loads(content.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise ValueError("O arquivo client_secret.json deve conter um objeto JSON.")
        return parsed
    raise ValueError("Campo multipart 'file' não encontrado.")


def _validate_client_secret_data(data: Dict[str, Any]) -> Dict[str, Any]:
    block = data.get("installed") or data.get("web")
    if not isinstance(block, dict) or not block.get("client_id") or not block.get("client_secret"):
        raise ValueError(
            "client_secret.json inválido: esperado objeto JSON do Google Cloud com chave 'installed' ou 'web' contendo client_id e client_secret."
        )
    return data


def _handle_youtube_secret(handler: Any, channel_id: int) -> None:
    channel = get_channel(channel_id)
    if not channel:
        handler._send_json({"error": "Canal não encontrado."}, status=404)
        return

    content_type = (handler.headers.get("Content-Type") or "").strip()
    if content_type.lower().startswith("multipart/form-data"):
        content_length = int(handler.headers.get("Content-Length", "0") or "0")
        secret_data = _extract_multipart_json_file(handler, content_type, content_length)
    else:
        payload = _read_json_body(handler, max_bytes=5 * 1024 * 1024)
        if "client_secret" in payload and isinstance(payload["client_secret"], dict):
            secret_data = payload["client_secret"]
        elif "client_secret_json" in payload:
            raw_text = payload["client_secret_json"]
            secret_data = json.loads(raw_text) if isinstance(raw_text, str) else raw_text
        elif "local_path" in payload:
            local_path = str(payload["local_path"] or "").strip().strip('"')
            if not local_path or not os.path.isfile(local_path):
                raise ValueError("Arquivo local client_secret.json não encontrado.")
            with open(local_path, "r", encoding="utf-8") as handle:
                secret_data = json.load(handle)
        else:
            secret_data = payload

    if not isinstance(secret_data, dict):
        raise ValueError("Conteúdo de client_secret.json deve ser um objeto JSON.")
    _validate_client_secret_data(secret_data)

    files = get_channel_files(channel["slug"])
    secret_path = files["client_secret"]
    with open(secret_path, "w", encoding="utf-8") as handle:
        json.dump(secret_data, handle, ensure_ascii=False, indent=2)

    update_channel(channel_id, oauth_client_secret_path=secret_path)
    enriched = get_channel(channel_id, enriched=True)
    registrar_log(f"[VideoFactory] client_secret.json salvo para canal={channel['slug']}")
    handler._send_json({
        "ok": True,
        "oauth_client_secret_path": secret_path,
        "channel": enriched,
    })


def _handle_connect_youtube(handler: Any, channel_id: int) -> None:
    channel = get_channel(channel_id)
    if not channel:
        handler._send_json({"error": "Canal não encontrado."}, status=404)
        return

    payload = {}
    if int(handler.headers.get("Content-Length", "0") or "0") > 0:
        payload = _read_json_body(handler)
    force_reauth = bool(payload.get("force", False))

    files = get_channel_files(channel["slug"])
    secret_path = channel.get("oauth_client_secret_path") or files["client_secret"]
    if not secret_path or not os.path.isfile(secret_path):
        raise ValueError("Envie primeiro o arquivo client_secret.json deste canal antes de conectar ao YouTube.")

    token_path = files["youtube_token"]

    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    creds = None
    if not force_reauth and os.path.isfile(token_path):
        try:
            creds = Credentials.from_authorized_user_file(token_path, YOUTUBE_CHANNEL_SCOPES)
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
        except Exception:
            creds = None

    if not creds or not creds.valid:
        flow = InstalledAppFlow.from_client_secrets_file(secret_path, YOUTUBE_CHANNEL_SCOPES)
        creds = flow.run_local_server(
            host="127.0.0.1",
            port=0,
            open_browser=True,
            timeout_seconds=180,
            success_message="Autorização do YouTube concluída! Você já pode fechar esta aba e voltar ao Growth Engine.",
        )

    ensure_channel_dir(channel["slug"])
    with open(token_path, "w", encoding="utf-8") as handle:
        handle.write(creds.to_json())

    update_channel(
        channel_id,
        oauth_client_secret_path=secret_path,
        oauth_token_path=token_path,
        youtube_connected=1,
    )
    enriched = get_channel(channel_id, enriched=True)
    registrar_log(f"[VideoFactory] YouTube conectado com sucesso para canal={channel['slug']}")
    handler._send_json({
        "ok": True,
        "youtube_connected": True,
        "oauth_token_path": token_path,
        "channel": enriched,
    })


def _stream_video_with_range(handler: Any, file_path: str) -> None:
    if not file_path or not os.path.isfile(file_path):
        handler._send_json({"error": "Arquivo de vídeo não encontrado."}, status=404)
        return

    file_size = os.path.getsize(file_path)
    range_header = handler.headers.get("Range")
    start = 0
    end = file_size - 1
    status = 200

    if range_header:
        match = _RANGE_HEADER_RE.match(range_header.strip())
        if match:
            start_str, end_str = match.group(1), match.group(2)
            if start_str:
                start = int(start_str)
                end = int(end_str) if end_str else file_size - 1
            elif end_str:
                suffix_len = int(end_str)
                start = max(0, file_size - suffix_len)
                end = file_size - 1
            if start >= file_size or start > end:
                handler.send_response(416)
                handler.send_header("Content-Range", f"bytes */{file_size}")
                handler.end_headers()
                return
            end = min(end, file_size - 1)
            status = 206

    length = max(0, end - start + 1)
    handler.send_response(status)
    handler.send_header("Content-Type", "video/mp4")
    handler.send_header("Accept-Ranges", "bytes")
    handler.send_header("Content-Length", str(length))
    handler.send_header("Content-Disposition", f'inline; filename="{os.path.basename(file_path)}"')
    if status == 206:
        handler.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
    handler.end_headers()

    chunk_size = 256 * 1024
    try:
        with open(file_path, "rb") as stream:
            stream.seek(start)
            remaining = length
            while remaining > 0:
                chunk = stream.read(min(chunk_size, remaining))
                if not chunk:
                    break
                handler.wfile.write(chunk)
                remaining -= len(chunk)
    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
        pass


def _allowed_media_roots() -> List[Path]:
    from core.video_factory import storage as vf_storage

    roots = [
        *(Path(root).resolve() for root in vf_storage.render_roots()),
        Path(vf_storage.STORAGE_ROOT).resolve(),
    ]
    return roots


def _ensure_path_within_roots(file_path: str, allowed_roots: List[Path]) -> str:
    if not file_path:
        return ""
    resolved = Path(file_path).resolve()
    for root in allowed_roots:
        try:
            if resolved.is_relative_to(root):
                return str(resolved)
        except ValueError:
            continue
    raise PermissionError("Acesso a arquivo fora das pastas autorizadas de mídia bloqueado.")


def _serve_binary_image(handler: Any, file_path: str, content_type: str, not_found_msg: str) -> None:
    if not file_path or not os.path.isfile(file_path):
        handler._send_json({"error": not_found_msg}, status=404)
        return
    with open(file_path, "rb") as handle:
        data = handle.read()
    handler.send_response(200)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def _serve_audio_file(handler: Any, file_path: str) -> None:
    ext = os.path.splitext(file_path)[1].lower()
    mime_map = {
        ".wav": "audio/wav",
        ".mp3": "audio/mpeg",
        ".ogg": "audio/ogg",
        ".flac": "audio/flac",
        ".m4a": "audio/mp4",
    }
    mime = mime_map.get(ext, "application/octet-stream")
    with open(file_path, "rb") as handle:
        data = handle.read()
    handler.send_response(200)
    handler.send_header("Content-Type", mime)
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def _handle_cast(handler: Any, verb: str, path: str, query: Dict[str, Any]) -> bool:
    """Elenco por canal (`cast.json`) e recepção dos modelos feitos no criador 3D local."""
    channel = cast_slug((query.get("channel") or [""])[0])
    try:
        if verb == "GET" and path == "/api/video-factory/cast":
            handler._send_json({
                "channel": channel, "actors": load_cast(channel), "maker_available": maker_available(),
                "options": {key: list(values) for key, values in OPTIONS.items()}, "colors": list(COLOR_KEYS), "height": [MIN_HEIGHT, MAX_HEIGHT],
            })
        elif verb == "POST" and path == "/api/video-factory/cast":
            profile = save_actor(channel, _read_json_body(handler))
            handler._send_json({"ok": True, "actor": profile, "actors": load_cast(channel)}, status=201)
        elif verb == "DELETE" and path == "/api/video-factory/cast":
            if not delete_actor(channel, (query.get("actor") or [""])[0]):
                handler._send_json({"error": "Personagem não encontrado."}, status=404)
            else:
                handler._send_json({"ok": True, "actors": load_cast(channel)})
        elif verb == "POST" and path == "/api/video-factory/cast/maker":
            handler._send_json({"ok": True, **start_maker()})
        elif verb == "POST" and path == "/api/video-factory/cast/generate":
            result = generate_model(channel, _read_json_body(handler).get("actor_id"))
            handler._send_json({"ok": True, **result, "actors": load_cast(channel)})
        elif verb == "POST" and path == "/api/video-factory/cast/model":
            size = int(handler.headers.get("Content-Length") or 0)
            if not 0 < size <= MAX_CAST_MODEL_BYTES:
                raise ValueError("Arquivo vazio ou grande demais.")
            profile = import_model(channel, (query.get("actor") or [""])[0], handler.rfile.read(size))
            registrar_log(f"[VideoFactory] Modelo 3D salvo no elenco: {profile['actor_id']} ({channel}).")
            handler._send_json({"ok": True, "actor": profile, "actors": load_cast(channel)}, status=201)
        else:
            return False
    except CharacterError as exc:
        handler._send_json({"error": f"{str(exc)[:1].upper()}{str(exc)[1:]}."}, status=400)
    return True


def handle_video_factory_request(
    handler: Any,
    method: str,
    parsed_path: str,
    query_params: Dict[str, Any],
) -> bool:
    """Roteador das APIs /api/video-factory/."""
    if not parsed_path.startswith("/api/video-factory/"):
        return False

    verb = str(method or "").upper()
    path = parsed_path.rstrip("/") or "/"

    try:
        # --- Agendador Autônomo ---
        if verb == "GET" and path == "/api/video-factory/scheduler/status":
            handler._send_json(get_scheduler().get_status())
            return True

        if verb == "POST" and path == "/api/video-factory/scheduler/toggle":
            payload = _read_json_body(handler)
            if "enabled" not in payload:
                raise ValueError("Campo 'enabled' (true/false) é obrigatório.")
            status = get_scheduler().set_enabled(bool(payload["enabled"]))
            handler._send_json({"ok": True, **status})
            return True

        if verb == "POST" and path == "/api/video-factory/scheduler/run-now":
            payload = _read_json_body(handler)
            dry_run = bool(payload.get("dry_run", False))
            result = get_scheduler().run_cycle(dry_run=dry_run, force=True)
            handler._send_json(result)
            return True

        if path == "/api/video-factory/cast" or path.startswith("/api/video-factory/cast/"):
            if _handle_cast(handler, verb, path, query_params):
                return True

        # --- Saúde & Biblioteca Global de Vozes Clonadas ---
        if verb == "GET" and path == "/api/video-factory/voice/health":
            url_param = (query_params.get("url") or [None])[0]
            handler._send_json(check_voice_server_health(base_url=url_param))
            return True

        if verb == "POST" and path == "/api/video-factory/voice/server/start":
            payload = _read_json_body(handler)
            port = int(payload["port"]) if payload.get("port") else None
            res = start_voxcpm2_server(port=port, mock=bool(payload.get("mock", False)))
            handler._send_json(res)
            return True

        if verb == "POST" and path == "/api/video-factory/voice/server/stop":
            payload = _read_json_body(handler)
            port = int(payload["port"]) if payload.get("port") else None
            res = stop_voxcpm2_server(port=port)
            handler._send_json(res)
            return True

        if verb == "POST" and path == "/api/video-factory/voice/server/restart":
            payload = _read_json_body(handler)
            port = int(payload["port"]) if payload.get("port") else None
            res = restart_voxcpm2_server(port=port, mock=bool(payload.get("mock", False)))
            handler._send_json(res)
            return True

        if verb == "GET" and path == "/api/video-factory/voices":
            handler._send_json({"voices": list_saved_voices()})
            return True

        if verb == "POST" and path == "/api/video-factory/voices":
            _handle_create_or_update_saved_voice(handler)
            return True

        voice_item_match = _VOICE_ITEM_RE.match(path)
        if voice_item_match:
            v_id = voice_item_match.group(1)
            v_action = voice_item_match.group(2)
            if verb == "POST" and v_action == "delete":
                deleted = delete_saved_voice(v_id)
                if not deleted:
                    handler._send_json({"error": "Voz não encontrada na biblioteca."}, status=404)
                    return True
                handler._send_json({"ok": True, "deleted": True, "voices": list_saved_voices()})
                return True
            if verb == "POST" and v_action == "test":
                payload = _read_json_body(handler)
                res = test_saved_voice(v_id, text=payload.get("text"))
                handler._send_json(res)
                return True
            if verb == "GET" and v_action == "audio":
                kind = str((query_params.get("kind") or ["ref"])[0]).strip().lower()
                audio_path = resolve_safe_saved_voice_audio_path(v_id, kind)
                _serve_audio_file(handler, audio_path)
                return True

        # --- Motor 3D Híbrido (Blender Headless + Biblioteca de Modelos .glb/.fbx) ---
        if verb == "GET" and path == "/api/video-factory/3d/status":
            handler._send_json(detect_blender_environment())
            return True

        if verb == "GET" and path == "/api/video-factory/3d/library":
            handler._send_json(list_extra_assets_grouped())
            return True

        if verb == "POST" and path == "/api/video-factory/3d/iso-sprites":
            payload = _read_json_body(handler)
            raw_items = payload.get("items") or []
            if not raw_items and payload.get("model_path"):
                mpath = str(payload.get("model_path") or "").strip().strip('"')
                mname = str(payload.get("name") or os.path.splitext(os.path.basename(mpath))[0]).strip()
                raw_items = [{"name": mname, "path": mpath, "fit_height": float(payload.get("fit_height") or 0)}]
            if not isinstance(raw_items, list) or not raw_items:
                handler._send_json({"error": "Informe 'items' com ao menos um modelo."}, status=400)
                return True
            raw_batch = str(payload.get("batch") or "").strip()
            if not raw_batch:
                raw_batch = f"lote_{uuid.uuid4().hex[:8]}"
            try:
                safe_batch = sanitize_batch_name(raw_batch)
                out_dir = resolve_safe_iso_batch_dir(safe_batch)
                cell_w = int(payload.get("cell_width") or DEFAULT_CELL_WIDTH)
                cell_h = int(payload.get("cell_height") or DEFAULT_CELL_HEIGHT)
                cols = int(payload.get("columns") or DEFAULT_COLUMNS)
                build_sheet_flag = bool(payload.get("build_sheet", True))
                anim_path_val = str(payload.get("anim_path") or "").strip().strip('"')
                strip_rm_flag = bool(payload.get("strip_root_motion", True))
                result = render_iso_sprites(
                    items=raw_items,
                    out_dir=out_dir,
                    directions=payload.get("directions"),
                    ortho_scale=float(payload.get("ortho_scale") or 10),
                    pixel_art=bool(payload.get("pixel_art", True)),
                    autocrop=bool(payload.get("autocrop", True)),
                    light=payload.get("light") if isinstance(payload.get("light"), dict) else None,
                    action=str(payload.get("action") or ""),
                    frames=max(1, int(payload.get("frames") or 1)),
                    frame_step=max(0, int(payload.get("frame_step") or 0)),
                    cell_width=cell_w,
                    cell_height=cell_h,
                    columns=cols,
                    build_sheet=build_sheet_flag,
                    anim_path=anim_path_val,
                    strip_root_motion=strip_rm_flag,
                )
            except (ValueError, RuntimeError) as exc:
                handler._send_json({"error": str(exc)}, status=400)
                return True

            base_url = f"/api/video-factory/3d/iso-sprites/{quote(safe_batch, safe='')}/file"
            for item in result.get("sprites") or []:
                if not isinstance(item, dict):
                    continue
                for ent in item.get("entries") or []:
                    if isinstance(ent, dict) and ent.get("file"):
                        ent["url"] = f"{base_url}/{quote(str(ent['file']), safe='')}"
                if isinstance(item.get("files"), dict):
                    item["urls"] = {
                        k: f"{base_url}/{quote(os.path.basename(str(v)), safe='')}"
                        for k, v in item["files"].items()
                        if v
                    }
            sheet_info = result.get("sheet")
            if isinstance(sheet_info, dict):
                sheet_info["sheet_url"] = f"{base_url}/sheet.png"
                sheet_info["contact_sheet_url"] = f"{base_url}/contact_sheet.png"
                sheet_info["atlas_url"] = f"{base_url}/atlas.json"
            handler._send_json({"ok": True, "batch": safe_batch, **result}, status=201)
            return True

        if verb == "POST" and path == "/api/video-factory/3d/iso-sprites/sheet":
            payload = _read_json_body(handler)
            raw_batch = str(payload.get("batch") or "").strip()
            if not raw_batch:
                handler._send_json({"error": "Informe o nome do lote ('batch')."}, status=400)
                return True
            try:
                safe_batch = sanitize_batch_name(raw_batch)
                batch_dir = resolve_safe_iso_batch_dir(safe_batch)
            except ValueError as exc:
                handler._send_json({"error": str(exc)}, status=400)
                return True
            if not os.path.isdir(batch_dir):
                handler._send_json({"error": "Lote de sprites não encontrado."}, status=404)
                return True
            try:
                sheet_info = build_spritesheet(
                    batch_dir=batch_dir,
                    cell_width=int(payload.get("cell_width") or DEFAULT_CELL_WIDTH),
                    cell_height=int(payload.get("cell_height") or DEFAULT_CELL_HEIGHT),
                    columns=int(payload.get("columns") or DEFAULT_COLUMNS),
                    batch_name=safe_batch,
                )
            except ValueError as exc:
                handler._send_json({"error": str(exc)}, status=400)
                return True
            base_url = f"/api/video-factory/3d/iso-sprites/{quote(safe_batch, safe='')}/file"
            sheet_info["sheet_url"] = f"{base_url}/sheet.png"
            sheet_info["contact_sheet_url"] = f"{base_url}/contact_sheet.png"
            sheet_info["atlas_url"] = f"{base_url}/atlas.json"
            handler._send_json({"ok": True, "batch": safe_batch, "sheet": sheet_info})
            return True

        if verb == "GET" and path.startswith("/api/video-factory/3d/iso-sprites/") and "/file/" in path:
            raw_prefix = "/api/video-factory/3d/iso-sprites/"
            rest = path[len(raw_prefix):]
            raw_batch_part, _, raw_file_part = rest.partition("/file/")
            batch_decoded = unquote(raw_batch_part)
            file_decoded = unquote(raw_file_part)
            try:
                target_file = resolve_safe_iso_file(batch_decoded, file_decoded)
            except ValueError as exc:
                handler._send_json({"error": str(exc)}, status=400)
                return True
            if not os.path.isfile(target_file):
                handler._send_json({"error": "Arquivo de sprite não encontrado."}, status=404)
                return True
            if target_file.lower().endswith(".png"):
                _serve_binary_image(handler, target_file, "image/png", "Arquivo de sprite não encontrado.")
            else:
                with open(target_file, "rb") as handle:
                    raw_bytes = handle.read()
                handler.send_response(200)
                handler.send_header("Content-Type", "application/json; charset=utf-8")
                handler.send_header("Content-Length", str(len(raw_bytes)))
                handler.end_headers()
                handler.wfile.write(raw_bytes)
            return True

        if verb == "POST" and path == "/api/video-factory/3d/models/upload":
            content_type = (handler.headers.get("Content-Type") or "").strip()
            content_type_lower = content_type.lower()
            temp_src = ""
            cleanup = False
            try:
                if content_type_lower.startswith("multipart/form-data"):
                    clen = int(handler.headers.get("Content-Length", "0") or "0")
                    fields, uploaded_name, temp_src = _stream_multipart_upload(
                        handler, content_type, clen, get_models_3d_root()
                    )
                    cleanup = True
                    role = str(fields.get("role") or (query_params.get("role") or [""])[0]).strip().lower()
                    saved = save_3d_model(role=role, source_path=temp_src, filename=uploaded_name or None)
                else:
                    payload = _read_json_body(handler)
                    role = str(payload.get("role") or "").strip().lower()
                    local_path = str(payload.get("local_path") or "").strip().strip('"')
                    saved = save_3d_model(role=role, source_path=local_path, filename=payload.get("filename") or None)
            finally:
                if cleanup and temp_src and os.path.exists(temp_src):
                    try:
                        os.remove(temp_src)
                    except OSError:
                        pass
            handler._send_json({"ok": True, "model": saved, "status": detect_blender_environment()}, status=201)
            return True

        if verb == "POST" and path == "/api/video-factory/3d/models/delete":
            payload = _read_json_body(handler)
            role = str(payload.get("role") or "").strip().lower()
            filename = str(payload.get("filename") or "").strip()
            deleted = delete_3d_model(role=role, filename=filename)
            if not deleted:
                handler._send_json({"error": "Modelo 3D não encontrado."}, status=404)
                return True
            handler._send_json({"ok": True, "deleted": True, "status": detect_blender_environment()})
            return True

        # --- Leitor PZPK v1 (Tiles reais do Project Zomboid, somente leitura) ---
        if verb == "GET" and path == "/api/video-factory/pz/status":
            handler._send_json(get_pz_status())
            return True

        if verb == "POST" and path == "/api/video-factory/pz/index":
            payload = _read_json_body(handler)
            force_rebuild = bool(payload.get("force_rebuild", False))
            try:
                idx = build_or_load_pz_index(force_rebuild=force_rebuild)
            except (FileNotFoundError, ValueError, OSError) as exc:
                handler._send_json({"error": str(exc)}, status=400)
                return True
            handler._send_json(
                {
                    "ok": True,
                    "total_tiles": idx.get("total_tiles", 0),
                    "categories": idx.get("categories") or {},
                    "status": get_pz_status(),
                }
            )
            return True

        if verb == "POST" and path == "/api/video-factory/pz/export-base-mesh":
            res = export_pz_body_to_obj()
            if not res.get("ok"):
                handler._send_json({"error": res.get("error") or "Falha ao exportar malha base do PZ.", **res}, status=400)
                return True
            handler._send_json({**res, "status": get_pz_status()})
            return True

        # --- Criador de Personagens PZ ("Elenco PZ") ---
        if verb == "GET" and path == "/api/video-factory/pz/character-options":
            force_rebuild = str((query_params.get("refresh") or [""])[0]).strip().lower() in {"1", "true", "yes"}
            handler._send_json(list_pz_character_options(force_rebuild=force_rebuild))
            return True

        if verb == "GET" and path == "/api/video-factory/pz/characters":
            handler._send_json({"characters": list_pz_characters()})
            return True

        if verb == "POST" and path == "/api/video-factory/pz/characters":
            payload = _read_json_body(handler)
            saved = save_pz_character(payload)
            handler._send_json(
                {"ok": True, "character": saved, "characters": list_pz_characters()},
                status=201,
            )
            return True

        if verb == "POST" and path == "/api/video-factory/pz/characters/preview":
            payload = _read_json_body(handler)
            profile = payload.get("profile") if isinstance(payload.get("profile"), dict) else payload
            force = bool(payload.get("force", False))
            res = render_pz_character_preview(profile, force=force)
            handler._send_json(res)
            return True

        if verb == "POST" and path == "/api/video-factory/pz/characters/glb":
            payload = _read_json_body(handler)
            profile = payload.get("profile") if isinstance(payload.get("profile"), dict) else payload
            force = bool(payload.get("force", False))
            res = export_pz_character_glb(profile, force=force)
            handler._send_json(res)
            return True

        if verb == "POST" and path == "/api/video-factory/pz/characters/skin-texture":
            payload = _read_json_body(handler)
            profile = payload.get("profile") if isinstance(payload.get("profile"), dict) else payload
            res = render_pz_character_skin_texture(profile)
            handler._send_json(res)
            return True

        pz_char_match = _PZ_CHAR_ITEM_RE.match(path)
        if verb == "DELETE" and pz_char_match:
            raw_char_id = unquote(pz_char_match.group(1))
            deleted = delete_pz_character(raw_char_id)
            if not deleted:
                handler._send_json({"error": "Personagem não encontrado no Elenco PZ."}, status=404)
                return True
            handler._send_json({"ok": True, "deleted": True, "id": raw_char_id, "characters": list_pz_characters()})
            return True

        pz_skin_match = _PZ_CHAR_SKIN_RE.match(path)
        if verb == "GET" and pz_skin_match:
            raw_fname = unquote(pz_skin_match.group(1))
            safe_png = resolve_safe_character_skin_path(raw_fname)
            _serve_binary_image(handler, safe_png, "image/png", "Textura de skin não encontrada.")
            return True

        pz_prev_match = _PZ_CHAR_PREVIEW_RE.match(path)
        if verb == "GET" and pz_prev_match:
            raw_fname = unquote(pz_prev_match.group(1))
            safe_file = resolve_safe_character_preview_path(raw_fname)
            mime = "model/gltf-binary" if safe_file.lower().endswith(".glb") else "image/png"
            _serve_binary_image(handler, safe_file, mime, "Preview de personagem não encontrado.")
            return True

        # --- Presets Visuais & Shaders ---
        if verb == "GET" and path == "/api/video-factory/presets":
            handler._send_json({"presets": list_visual_presets()})
            return True

        if verb == "GET" and path == "/api/video-factory/styles":
            handler._send_json({"default_style": default_style_id(), "families": list_families()})
            return True

        # Fora de `/styles` para a lista de estilos não esperar o ComfyUI responder.
        if verb == "GET" and path == "/api/video-factory/styles/status":
            handler._send_json(styles_status())
            return True

        # --- Biblioteca Global de SFX (Organizador IA) ---
        if verb == "GET" and path == "/api/video-factory/sfx/status":
            sfx_dir_param = (query_params.get("sfx_dir") or [None])[0]
            handler._send_json(get_sfx_status(sfx_dir=sfx_dir_param))
            return True

        if verb == "POST" and path == "/api/video-factory/sfx/organize":
            payload = _read_json_body(handler)
            source_dir = str(payload.get("source_dir") or "").strip().strip('"')
            target_dir = str(payload.get("target_dir") or get_default_sfx_dir()).strip().strip('"')
            mode = str(payload.get("mode") or "copy").strip().lower()
            use_ai = bool(payload.get("use_ai", True))
            force_ai_all = bool(payload.get("force_ai_all", False))
            dry_run = bool(payload.get("dry_run", False))
            job_id = start_sfx_organization(
                source_dir=source_dir,
                target_dir=target_dir,
                mode=mode,
                use_ai=use_ai,
                force_ai_all=force_ai_all,
                dry_run=dry_run,
            )
            handler._send_json({"ok": True, "job_id": job_id, "status": "queued"}, status=202)
            return True

        sfx_job_match = _SFX_JOB_RE.match(path)
        if verb == "GET" and sfx_job_match:
            job_id = sfx_job_match.group(1)
            job = get_sfx_job(job_id)
            if not job:
                handler._send_json({"error": "Job de organização de SFX não encontrado."}, status=404)
                return True
            handler._send_json({"job": job, **job})
            return True

        if verb == "GET" and path == "/api/video-factory/sfx/audio":
            rel_path = str((query_params.get("rel_path") or [""])[0]).strip()
            # Não aceita sfx_dir arbitrário da query string para evitar leitura local fora de VF_SFX_DIR
            audio_path = resolve_safe_sfx_audio_path(rel_path)
            _serve_audio_file(handler, audio_path)
            return True

        # --- Templates & Canais ---
        if verb == "GET" and path == "/api/video-factory/templates":
            handler._send_json({"templates": list_templates()})
            return True

        if verb == "GET" and path == "/api/video-factory/channels":
            handler._send_json({"channels": list_channels(enriched=True)})
            return True

        if verb == "POST" and path == "/api/video-factory/channels":
            payload = _read_json_body(handler)
            nome = str(payload.pop("nome", "") or "").strip()
            slug = payload.pop("slug", None)
            if not nome:
                raise ValueError("O nome do canal é obrigatório.")
            channel_id = create_channel(nome=nome, slug=slug, **payload)
            channel = get_channel(channel_id, enriched=True)
            handler._send_json({"id": channel_id, "channel": channel}, status=201)
            return True

        # --- Jobs ---
        if verb == "GET" and path == "/api/video-factory/jobs":
            channel_id_raw = (query_params.get("channel_id") or [None])[0]
            limit_raw = (query_params.get("limit") or ["100"])[0]
            channel_id = int(channel_id_raw) if channel_id_raw else None
            limit = max(1, min(500, int(limit_raw)))
            jobs = [enrich_video_job(item) for item in list_video_jobs(channel_id=channel_id, limit=limit)]
            handler._send_json({"jobs": jobs})
            return True

        if verb == "POST" and path == "/api/video-factory/jobs/create":
            payload = _read_json_body(handler)
            channel_id = payload.get("channel_id")
            if channel_id is None or str(channel_id).strip() == "":
                raise ValueError("Selecione um canal (channel_id) para iniciar a produção.")
            tema = str(payload.get("tema") or "").strip()
            template_type = str(payload.get("template_type") or "dna_2d").strip()
            modo_teste_rapido = bool(payload.get("modo_teste_rapido", False))
            roteiro_manual = payload.get("roteiro_manual")
            bgm_filename = payload.get("bgm_filename")
            visual_preset = payload.get("visual_preset")
            shader_overrides = payload.get("shader_overrides")
            video_format = payload.get("video_format")
            duracao_alvo_seg = payload.get("duracao_alvo_seg")
            publish_targets = payload.get("publish_targets")
            pause_after_script = bool(payload.get("pause_after_script", False))
            anti_hallucination = bool(payload.get("anti_hallucination", True))
            voice_id = payload.get("voice_id")
            render_engine = payload.get("render_engine")
            scene_mode = payload.get("scene_mode")
            protagonist_character_id = payload.get("protagonist_character_id")
            if shader_overrides is not None and not isinstance(shader_overrides, dict):
                raise ValueError("shader_overrides deve ser um objeto JSON.")
            if publish_targets is not None and not isinstance(publish_targets, list):
                raise ValueError("publish_targets deve ser uma lista de plataformas.")
            job_id = start_video_production(
                channel_id=int(channel_id),
                tema=tema,
                template_type=template_type,
                modo_teste_rapido=modo_teste_rapido,
                roteiro_manual=roteiro_manual,
                bgm_filename=str(bgm_filename).strip() if bgm_filename else None,
                visual_preset=str(visual_preset).strip() if visual_preset else None,
                style_id=str(payload.get("style_id") or "").strip() or None,
                shader_overrides=shader_overrides,
                video_format=str(video_format).strip() if video_format else None,
                duracao_alvo_seg=int(duracao_alvo_seg) if duracao_alvo_seg else None,
                publish_targets=publish_targets,
                pause_after_script=pause_after_script,
                anti_hallucination=anti_hallucination,
                voice_id=str(voice_id).strip() if voice_id else None,
                render_engine=str(render_engine).strip() if render_engine else "auto",
                wan_mode=payload.get("wan_mode"),
                script_structure=str(payload.get("script_structure") or "").strip() or None,
                duration_profile=str(payload.get("duration_profile") or "").strip() or None,
                briefing=str(payload.get("briefing") or ""),
                scene_mode=str(scene_mode).strip() if scene_mode else None,
                protagonist_character_id=str(protagonist_character_id).strip() if protagonist_character_id is not None else None,
            )
            job = get_video_job(job_id)
            handler._send_json(
                {
                    "ok": True,
                    "job_id": job_id,
                    "status": "queued",
                    "job": enrich_video_job(job) if job else None,
                },
                status=202,
            )
            return True

        # --- Mídia (Vídeo Range, Thumbnail JPEG, Previews PNG) ---
        media_video_match = _MEDIA_VIDEO_RE.match(path)
        if verb == "GET" and media_video_match:
            job_id = media_video_match.group(1)
            job = get_video_job(job_id)
            if not job:
                handler._send_json({"error": "Job não encontrado."}, status=404)
                return True
            enriched = enrich_video_job(job)
            try:
                safe_mp4 = _ensure_path_within_roots(enriched.get("caminho_mp4") or "", _allowed_media_roots())
            except PermissionError as exc:
                handler._send_json({"error": str(exc)}, status=403)
                return True
            _stream_video_with_range(handler, safe_mp4)
            return True

        media_thumb_match = _MEDIA_THUMB_RE.match(path)
        if verb == "GET" and media_thumb_match:
            job_id = media_thumb_match.group(1)
            job = get_video_job(job_id)
            if not job:
                handler._send_json({"error": "Job não encontrado."}, status=404)
                return True
            enriched = enrich_video_job(job)
            try:
                thumb_path = _ensure_path_within_roots(enriched.get("thumbnail_path") or "", _allowed_media_roots())
            except PermissionError as exc:
                handler._send_json({"error": str(exc)}, status=403)
                return True
            mime = "image/png" if thumb_path.lower().endswith(".png") else "image/jpeg"
            _serve_binary_image(handler, thumb_path, mime, "Thumbnail do job não encontrada.")
            return True

        media_cover_match = _MEDIA_COVER_VERTICAL_RE.match(path)
        if verb == "GET" and media_cover_match:
            job_id = media_cover_match.group(1)
            job = get_video_job(job_id)
            if not job:
                handler._send_json({"error": "Job não encontrado."}, status=404)
                return True
            enriched = enrich_video_job(job)
            try:
                cover_path = _ensure_path_within_roots(enriched.get("cover_vertical_path") or "", _allowed_media_roots())
            except PermissionError as exc:
                handler._send_json({"error": str(exc)}, status=403)
                return True
            _serve_binary_image(handler, cover_path, "image/jpeg", "Capa vertical 9:16 do job não encontrada.")
            return True

        media_preview_match = _MEDIA_PREVIEW_RE.match(path)
        if verb == "GET" and media_preview_match:
            job_id = media_preview_match.group(1)
            index = int(media_preview_match.group(2))
            job = get_video_job(job_id)
            if not job:
                handler._send_json({"error": "Job não encontrado."}, status=404)
                return True
            enriched = enrich_video_job(job)
            previews = enriched.get("preview_paths") or []
            if index < 0 or index >= len(previews):
                handler._send_json({"error": "Preview fora do índice disponível."}, status=404)
                return True
            try:
                safe_preview = _ensure_path_within_roots(previews[index], _allowed_media_roots())
            except PermissionError as exc:
                handler._send_json({"error": str(exc)}, status=403)
                return True
            _serve_binary_image(handler, safe_preview, "image/png", "Imagem de preview não encontrada.")
            return True

        # --- Operações em Job individual ---
        job_match = _JOB_ITEM_RE.match(path)
        if job_match:
            job_id = job_match.group(1)
            action = job_match.group(2)

            if verb == "GET" and action is None:
                job = get_video_job(job_id)
                if not job:
                    handler._send_json({"error": "Job não encontrado."}, status=404)
                    return True
                enriched = enrich_video_job(job)
                handler._send_json({"job": enriched, **enriched})
                return True

            if verb == "GET" and action == "checkpoint":
                details = get_job_checkpoint_details(job_id)
                handler._send_json(details)
                return True

            if verb == "POST" and action == "resume":
                payload = _read_json_body(handler)
                from_stage = payload.get("from_stage")
                res = resume_video_production(
                    job_id=job_id,
                    from_stage=str(from_stage).strip().lower() if from_stage else None,
                    force_render=payload.get("force_render") is True,
                )
                handler._send_json(res, status=202)
                return True

            if verb == "POST" and action == "regenerate":
                payload = _read_json_body(handler)
                req_mode = str(payload.get("mode") or "visual_only").strip().lower()
                force_bl = payload.get("force_blender") if "force_blender" in payload else None
                if force_bl is not None:
                    force_bl = bool(force_bl)
                overrides = {
                    k: payload[k]
                    for k in (
                        "template",
                        "template_type",
                        "visual_preset",
                        "style_id",
                        "scene_mode",
                        "format",
                        "video_format",
                        "aspect_ratio",
                        "pause_after_script",
                        "render_engine",
                        "wan_mode",
                        "voice_id",
                        "protagonist_character_id",
                    )
                    if k in payload
                }
                res = regenerate_video_job(
                    source_job_id=job_id,
                    mode=req_mode,
                    force_blender=force_bl,
                    overrides=overrides,
                )
                handler._send_json(res, status=202)
                return True

            if verb == "POST" and action == "cancel-auto-resume":
                res = cancel_auto_resume(job_id)
                handler._send_json(res)
                return True

            if verb == "POST" and action == "script":
                payload = _read_json_body(handler)
                script_obj = payload.get("script")
                if not isinstance(script_obj, dict):
                    raise ValueError("Campo 'script' deve ser um objeto JSON com as cenas.")
                res = update_job_script_and_reconcile(job_id, script_obj)
                handler._send_json(res)
                return True

            if verb == "POST" and action == "regenerate-from-scene":
                payload = _read_json_body(handler)
                if "scene_index" not in payload:
                    raise ValueError("Informe 'scene_index' (inteiro >= 0).")
                res = regenerate_job_script_from_scene(job_id, int(payload["scene_index"]))
                handler._send_json(res)
                return True

            if verb == "POST" and action == "retry-failed-platforms":
                payload = _read_json_body(handler)
                dry_run = bool(payload.get("dry_run", False))
                report = retry_failed_platforms(job_id, dry_run=dry_run)
                report["job"] = enrich_video_job(get_video_job(job_id))
                handler._send_json(report)
                return True

            if verb == "POST" and action == "metadata":
                job = get_video_job(job_id)
                if not job:
                    handler._send_json({"error": "Job não encontrado."}, status=404)
                    return True
                payload = _read_json_body(handler)
                enriched_cur = enrich_video_job(job)
                yt_title = str(payload.get("yt_title") or payload.get("titulo") or job.get("titulo") or "").strip()[:95]
                yt_description = str(
                    payload.get("yt_description")
                    if "yt_description" in payload
                    else payload.get("descricao", job.get("descricao") or "")
                ).strip()
                raw_tags = payload.get("yt_tags", payload.get("tags"))
                if isinstance(raw_tags, str):
                    yt_tags = [t.strip()[:30] for t in raw_tags.split(",") if t.strip()][:15]
                elif isinstance(raw_tags, list):
                    yt_tags = [str(t).strip()[:30] for t in raw_tags if str(t).strip()][:15]
                else:
                    yt_tags = enriched_cur.get("yt_tags") or []
                publish_at = str(payload.get("publish_at", job.get("publish_at") or "") or "").strip()

                meta_updates: Dict[str, Any] = {
                    "yt_title": yt_title,
                    "yt_description": yt_description,
                    "yt_tags": yt_tags,
                    "publish_at": publish_at,
                }
                for cap_key in ("ig_caption", "fb_caption", "tiktok_caption", "kwai_caption"):
                    if cap_key in payload:
                        meta_updates[cap_key] = str(payload.get(cap_key) or "").strip()
                if isinstance(payload.get("publish_targets"), list) and payload["publish_targets"]:
                    meta_updates["publish_targets"] = [
                        str(t).strip().lower() for t in payload["publish_targets"] if str(t).strip()
                    ]

                write_job_meta(job, meta_updates)
                update_video_job(
                    job_id,
                    titulo=yt_title,
                    descricao=yt_description,
                    tags=yt_tags,
                    publish_at=publish_at or None,
                )
                updated = enrich_video_job(get_video_job(job_id))
                handler._send_json({"ok": True, "job": updated})
                return True

            if verb == "POST" and action == "publish-platform":
                job = get_video_job(job_id)
                if not job:
                    handler._send_json({"error": "Job não encontrado."}, status=404)
                    return True
                channel = get_channel(int(job["channel_id"]), enriched=True)
                if not channel:
                    handler._send_json({"error": "Canal do job não encontrado."}, status=404)
                    return True
                payload = _read_json_body(handler)
                targets = payload.get("targets")
                if targets is not None and not isinstance(targets, list):
                    raise ValueError("Campo 'targets' deve ser uma lista de plataformas.")
                dry_run = bool(payload.get("dry_run", False))
                report = publish_multiplatform(channel, job_id, targets=targets, dry_run=dry_run)
                report["job"] = enrich_video_job(get_video_job(job_id))
                handler._send_json(report)
                return True

            if verb == "POST" and action == "approve":
                job = get_video_job(job_id)
                if not job:
                    handler._send_json({"error": "Job não encontrado."}, status=404)
                    return True
                payload = _read_json_body(handler)
                enriched_cur = enrich_video_job(job)
                targets = payload.get("targets") if isinstance(payload.get("targets"), list) else (
                    enriched_cur.get("publish_targets") or ["youtube"]
                )
                targets = [str(t).strip().lower() for t in targets if str(t).strip()] or ["youtube"]
                if bool(payload.get("dry_run", False)):
                    if targets == ["youtube"]:
                        dry_res = publish_video_job(job_id, dry_run=True)
                        handler._send_json({"ok": True, **dry_res})
                        return True
                    channel = get_channel(int(job["channel_id"]), enriched=True)
                    report = publish_multiplatform(channel, job_id, targets=targets, dry_run=True)
                    handler._send_json(report)
                    return True
                if targets == ["youtube"]:
                    start_publish_job_async(job_id)
                else:
                    start_multiplatform_publish_async(job_id, targets=targets)
                updated = enrich_video_job(get_video_job(job_id))
                handler._send_json({"ok": True, "status": "publicando", "targets": targets, "job": updated}, status=202)
                return True

            if verb == "POST" and action == "reject":
                job = get_video_job(job_id)
                if not job:
                    handler._send_json({"error": "Job não encontrado."}, status=404)
                    return True
                payload = _read_json_body(handler)
                reason = str(payload.get("motivo") or payload.get("reason") or "Rejeitado manualmente.").strip()
                write_job_meta(job, {"reject_reason": reason})
                cp = enrich_video_job(job).get("checkpoint") or {}
                cp["reject_reason"] = reason
                update_video_job(
                    job_id,
                    status="rejeitado",
                    etapa="rejeitado",
                    mensagem=f"Rejeitado: {reason}",
                    checkpoint_json=cp,
                )
                updated = enrich_video_job(get_video_job(job_id))
                handler._send_json({"ok": True, "status": "rejeitado", "job": updated})
                return True

            if verb == "POST" and action == "delete":
                try:
                    cancel_auto_resume(job_id)
                except LookupError:
                    pass
                deleted = delete_video_job(job_id, remove_files=True)
                if not deleted:
                    handler._send_json({"error": "Job não encontrado."}, status=404)
                    return True
                handler._send_json({"ok": True, "deleted": True, "job_id": job_id})
                return True

        # --- DNA status ---
        status_match = _DNA_STATUS_RE.match(path)
        if verb == "GET" and status_match:
            job_id = status_match.group(1)
            job = get_video_job(job_id)
            if not job:
                handler._send_json({"error": "Job de extração de DNA não encontrado."}, status=404)
                return True
            enriched = enrich_video_job(job)
            response: Dict[str, Any] = {"job": enriched, **enriched}
            if job.get("status") == "completed":
                response["channel"] = get_channel(job["channel_id"], enriched=True)
            handler._send_json(response)
            return True

        # --- Rotas /api/video-factory/channels/<id>/... ---
        channel_match = _CHANNEL_ACTION_RE.match(path)
        if channel_match:
            channel_id = int(channel_match.group(1))
            action = channel_match.group(2)

            if verb == "GET" and action is None:
                channel = get_channel(channel_id, enriched=True)
                if not channel:
                    handler._send_json({"error": "Canal não encontrado."}, status=404)
                    return True
                handler._send_json({"channel": channel})
                return True

            if verb == "GET" and action == "assets":
                channel = get_channel(channel_id)
                if not channel:
                    handler._send_json({"error": "Canal não encontrado."}, status=404)
                    return True
                handler._send_json({"channel_id": channel_id, **list_channel_assets(channel["slug"])})
                return True

            if verb == "POST" and action == "assets/upload":
                _handle_asset_upload(handler, channel_id, query_params)
                return True

            if verb == "POST" and action == "assets/delete":
                channel = get_channel(channel_id)
                if not channel:
                    handler._send_json({"error": "Canal não encontrado."}, status=404)
                    return True
                payload = _read_json_body(handler)
                kind = str(payload.get("kind") or "").strip().lower()
                filename = str(payload.get("filename") or "").strip()
                deleted = delete_channel_asset(channel["slug"], kind, filename)
                if not deleted:
                    handler._send_json({"error": "Arquivo de asset não encontrado."}, status=404)
                    return True
                handler._send_json({
                    "ok": True,
                    "deleted": True,
                    "assets": list_channel_assets(channel["slug"]),
                    "channel": get_channel(channel_id, enriched=True),
                })
                return True

            if verb == "GET" and action == "social-accounts":
                handler._send_json(get_masked_social_accounts(channel_id))
                return True

            if verb == "POST" and action == "social-accounts":
                payload = _read_json_body(handler)
                masked = save_social_accounts(channel_id, payload)
                handler._send_json({"ok": True, **masked, "channel": get_channel(channel_id, enriched=True)})
                return True

            if verb == "GET" and action == "voice":
                channel = get_channel(channel_id)
                if not channel:
                    handler._send_json({"error": "Canal não encontrado."}, status=404)
                    return True
                prof = load_voice_profile(channel)
                handler._send_json({"channel_id": channel_id, "voice": prof, **prof})
                return True

            if verb == "POST" and action == "voice/config":
                payload = _read_json_body(handler)
                prof = save_voice_profile(channel_id, payload)
                handler._send_json({"ok": True, "voice": prof, "channel": get_channel(channel_id, enriched=True)})
                return True

            if verb == "POST" and action == "voice/upload-ref":
                _handle_voice_ref_upload(handler, channel_id)
                return True

            if verb == "POST" and action == "voice/test":
                payload = _read_json_body(handler)
                result = generate_voice_preview(
                    channel_id,
                    text=payload.get("text"),
                    voice_id=str(payload.get("voice_id") or "").strip() or None,
                )
                handler._send_json(result)
                return True

            if verb == "GET" and action == "voice/audio":
                channel = get_channel(channel_id)
                if not channel:
                    handler._send_json({"error": "Canal não encontrado."}, status=404)
                    return True
                kind = str((query_params.get("kind") or ["ref"])[0]).strip().lower()
                audio_path = resolve_safe_voice_audio_path(channel["slug"], kind)
                _serve_audio_file(handler, audio_path)
                return True

            if verb == "GET" and action == "quota":
                channel = get_channel(channel_id)
                if not channel:
                    handler._send_json({"error": "Canal não encontrado."}, status=404)
                    return True
                handler._send_json(get_channel_quota_status(channel_id))
                return True

            if verb == "POST" and action == "update":
                payload = _read_json_body(handler)
                update_channel(channel_id, **payload)
                channel = get_channel(channel_id, enriched=True)
                handler._send_json({"ok": True, "channel": channel})
                return True

            if verb == "POST" and action == "delete":
                deleted = delete_channel(channel_id, remove_files=True)
                if not deleted:
                    handler._send_json({"error": "Canal não encontrado."}, status=404)
                    return True
                handler._send_json({"ok": True, "deleted": True, "id": channel_id})
                return True

            if verb == "POST" and action == "upload-ref":
                _handle_upload_ref(handler, channel_id, query_params)
                return True

            if verb == "POST" and action == "delete-ref":
                channel = get_channel(channel_id)
                if not channel:
                    handler._send_json({"error": "Canal não encontrado."}, status=404)
                    return True
                payload = _read_json_body(handler)
                slot = str(payload.get("slot") or (query_params.get("slot") or [""])[0]).strip().lower()
                if slot not in VALID_REF_SLOTS:
                    raise ValueError("Slot inválido. Use 'ref1', 'ref2' ou 'ref3'.")
                files = get_channel_files(channel["slug"])
                channel_root = Path(files["dir"]).resolve()
                target = Path(files[slot]).resolve()
                if not target.is_relative_to(channel_root):
                    raise PermissionError("Caminho de referência fora da pasta autorizada do canal.")
                deleted = False
                if target.is_file():
                    os.remove(str(target))
                    deleted = True
                handler._send_json({
                    "ok": True,
                    "deleted": deleted,
                    "slot": slot,
                    "channel": get_channel(channel_id, enriched=True),
                })
                return True

            if verb == "POST" and action == "extract-dna":
                job_id = start_dna_extraction(channel_id)
                handler._send_json({"ok": True, "job_id": job_id, "status": "queued"}, status=202)
                return True

            if verb == "POST" and action == "dna/refine":
                payload = _read_json_body(handler)
                overrides = payload.get("overrides") if isinstance(payload.get("overrides"), dict) else payload
                result = refine_channel_dna(channel_id, overrides=overrides)
                handler._send_json(result)
                return True

            if verb == "POST" and action == "youtube-secret":
                _handle_youtube_secret(handler, channel_id)
                return True

            if verb == "POST" and action == "connect-youtube":
                _handle_connect_youtube(handler, channel_id)
                return True

        handler._send_json({"error": f"Rota da Fábrica de Vídeos não encontrada: {verb} {path}"}, status=404)
        return True

    except LookupError as exc:
        handler._send_json({"error": str(exc)}, status=404)
        return True
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        handler._send_json({"error": str(exc)}, status=400)
        return True
    except Exception as exc:
        registrar_log(f"[VideoFactory] Erro em {verb} {path}: {type(exc).__name__}: {exc}")
        handler._send_json({"error": f"Erro interno na Fábrica de Vídeos: {exc}"}, status=500)
        return True
