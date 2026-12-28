import json
import os
import re
import uuid
from typing import Any, Dict, Tuple

from core.config import MAX_UPLOAD_BYTES, UPLOAD_CHUNK_BYTES
from core.utils import registrar_log
from core.video_factory.dna_extractor import start_dna_extraction
from core.video_factory.pipeline import start_video_production
from core.video_factory.script_generator import list_templates
from core.video_factory.storage import (
    VALID_REF_SLOTS,
    create_channel,
    delete_channel,
    delete_video_job,
    enrich_video_job,
    ensure_channel_dir,
    get_channel,
    get_channel_files,
    get_video_job,
    list_channels,
    list_video_jobs,
    update_channel,
)

YOUTUBE_CHANNEL_SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube",
]

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}
_CHANNEL_ACTION_RE = re.compile(r"^/api/video-factory/channels/(\d+)(?:/([a-z0-9-]+))?$")
_DNA_STATUS_RE = re.compile(r"^/api/video-factory/dna-status/([A-Za-z0-9_-]+)$")
_JOB_ITEM_RE = re.compile(r"^/api/video-factory/jobs/([A-Za-z0-9_-]+)(?:/([a-z0-9-]+))?$")
_MEDIA_VIDEO_RE = re.compile(r"^/api/video-factory/media/([A-Za-z0-9_-]+)/video$")
_MEDIA_PREVIEW_RE = re.compile(r"^/api/video-factory/media/([A-Za-z0-9_-]+)/preview/(\d+)$")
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


def _stream_multipart_ref_upload(
    handler: Any,
    content_type: str,
    content_length: int,
    dest_dir: str,
    default_slot: str = "",
) -> Tuple[str, str]:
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

    slot_value = default_slot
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
                if field_name == "slot":
                    slot_value = field_bytes.decode("utf-8", errors="replace").strip().lower()

        if not file_written or not os.path.isfile(temp_path) or os.path.getsize(temp_path) <= 0:
            raise ValueError("Nenhum arquivo de vídeo válido foi recebido no upload.")
        return slot_value, temp_path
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
        slot, temp_path = _stream_multipart_ref_upload(
            handler,
            content_type,
            content_length,
            channel_dir,
            default_slot=default_slot,
        )
        if slot not in VALID_REF_SLOTS:
            if os.path.exists(temp_path):
                os.remove(temp_path)
            raise ValueError("Slot inválido. Informe 'slot' como 'ref1', 'ref2' ou 'ref3'.")
        dest_path = files[slot]
        os.replace(temp_path, dest_path)
    else:
        slot = default_slot
        if slot not in VALID_REF_SLOTS:
            raise ValueError("Para upload binário, informe o slot (?slot=ref1 ou cabeçalho X-Ref-Slot).")
        content_length = int(handler.headers.get("Content-Length", "0") or "0")
        temp_path = _stream_raw_binary_upload(handler, content_length, channel_dir)
        dest_path = files[slot]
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


def _serve_preview_png(handler: Any, file_path: str) -> None:
    if not file_path or not os.path.isfile(file_path):
        handler._send_json({"error": "Imagem de preview não encontrada."}, status=404)
        return
    with open(file_path, "rb") as handle:
        data = handle.read()
    handler.send_response(200)
    handler.send_header("Content-Type", "image/png")
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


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
        # GET /api/video-factory/templates
        if verb == "GET" and path == "/api/video-factory/templates":
            handler._send_json({"templates": list_templates()})
            return True

        # GET /api/video-factory/channels
        if verb == "GET" and path == "/api/video-factory/channels":
            handler._send_json({"channels": list_channels(enriched=True)})
            return True

        # POST /api/video-factory/channels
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

        # GET /api/video-factory/jobs
        if verb == "GET" and path == "/api/video-factory/jobs":
            channel_id_raw = (query_params.get("channel_id") or [None])[0]
            limit_raw = (query_params.get("limit") or ["100"])[0]
            channel_id = int(channel_id_raw) if channel_id_raw else None
            limit = max(1, min(500, int(limit_raw)))
            jobs = [enrich_video_job(item) for item in list_video_jobs(channel_id=channel_id, limit=limit)]
            handler._send_json({"jobs": jobs})
            return True

        # POST /api/video-factory/jobs/create
        if verb == "POST" and path == "/api/video-factory/jobs/create":
            payload = _read_json_body(handler)
            channel_id = payload.get("channel_id")
            if channel_id is None or str(channel_id).strip() == "":
                raise ValueError("Selecione um canal (channel_id) para iniciar a produção.")
            tema = str(payload.get("tema") or "").strip()
            template_type = str(payload.get("template_type") or "dna_2d").strip()
            modo_teste_rapido = bool(payload.get("modo_teste_rapido", False))
            roteiro_manual = payload.get("roteiro_manual")
            job_id = start_video_production(
                channel_id=int(channel_id),
                tema=tema,
                template_type=template_type,
                modo_teste_rapido=modo_teste_rapido,
                roteiro_manual=roteiro_manual,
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

        # GET /api/video-factory/media/<job_id>/video
        media_video_match = _MEDIA_VIDEO_RE.match(path)
        if verb == "GET" and media_video_match:
            job_id = media_video_match.group(1)
            job = get_video_job(job_id)
            if not job:
                handler._send_json({"error": "Job não encontrado."}, status=404)
                return True
            enriched = enrich_video_job(job)
            _stream_video_with_range(handler, enriched.get("caminho_mp4") or "")
            return True

        # GET /api/video-factory/media/<job_id>/preview/<index>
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
            _serve_preview_png(handler, previews[index])
            return True

        # GET /api/video-factory/jobs/<job_id> & POST /api/video-factory/jobs/<job_id>/delete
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
            if verb == "POST" and action == "delete":
                deleted = delete_video_job(job_id, remove_files=True)
                if not deleted:
                    handler._send_json({"error": "Job não encontrado."}, status=404)
                    return True
                handler._send_json({"ok": True, "deleted": True, "job_id": job_id})
                return True

        # GET /api/video-factory/dna-status/<job_id>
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

        # Rotas /api/video-factory/channels/<id>/...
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

            if verb == "POST" and action == "extract-dna":
                job_id = start_dna_extraction(channel_id)
                handler._send_json({"ok": True, "job_id": job_id, "status": "queued"}, status=202)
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
