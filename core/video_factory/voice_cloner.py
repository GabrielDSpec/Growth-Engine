import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from core.media_tools import localizar_ferramentas
from core.utils import registrar_log
from core.video_factory import storage as vf_storage
from core.video_factory.storage import get_channel, get_channel_files, slugify

DEFAULT_VOICE_CLONE_URL = "http://127.0.0.1:8095"
VALID_VOICE_PROVIDERS = {"edge_tts", "voxcpm2_http", "voxcpm2_cli"}
ALLOWED_VOICE_REF_EXTENSIONS = {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".webm"}
_VOWEL_GROUP_RE = re.compile(r"[aeiouáàâãéêíóôõúü]+", re.IGNORECASE)
_VOXCPM2_PROC_LOCK = threading.Lock()
_VOXCPM2_PROC: Optional[subprocess.Popen] = None
_VOXCPM2_LOG_HANDLE: Any = None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_default_voice_url() -> str:
    return (os.environ.get("VF_VOICE_CLONE_URL") or DEFAULT_VOICE_CLONE_URL).strip().rstrip("/")


def get_voices_library_root() -> str:
    root = os.path.join(vf_storage.STORAGE_ROOT, "voices")
    os.makedirs(root, exist_ok=True)
    return root


def _validate_voice_id(voice_id: str) -> str:
    raw = str(voice_id or "").strip()
    clean = slugify(raw, fallback="")
    if not clean or "/" in raw or "\\" in raw or ".." in raw or "\x00" in raw:
        raise ValueError("Identificador de voz inválido.")
    return clean


def _resolve_voice_entry_dir(voice_id: str, create: bool = False) -> str:
    safe_id = _validate_voice_id(voice_id)
    lib_root = os.path.realpath(get_voices_library_root())
    target = os.path.realpath(os.path.join(lib_root, safe_id))
    if os.path.commonpath([target, lib_root]) != lib_root or target == lib_root:
        raise ValueError("Acesso fora da biblioteca de vozes bloqueado.")
    if create:
        os.makedirs(target, exist_ok=True)
    return target


def default_voice_profile() -> Dict[str, Any]:
    return {
        "voice_id": "",
        "provider": "edge_tts",
        "ref_text": "",
        "style_prompt": "",
        "lora_path": "",
        "cfg_value": 2.0,
        "inference_steps": 10,
        "fallback_to_edge": True,
    }


def _enrich_saved_voice(voice_id: str, raw_meta: Dict[str, Any], entry_dir: str) -> Dict[str, Any]:
    ref_wav = os.path.join(entry_dir, "ref.wav")
    preview_wav = os.path.join(entry_dir, "preview.wav")
    has_ref = bool(os.path.isfile(ref_wav) and os.path.getsize(ref_wav) > 0)
    has_preview = bool(os.path.isfile(preview_wav) and os.path.getsize(preview_wav) > 0)
    ref_ts = int(os.path.getmtime(ref_wav)) if has_ref else 0
    prev_ts = int(os.path.getmtime(preview_wav)) if has_preview else 0
    return {
        "id": voice_id,
        "name": str(raw_meta.get("name") or voice_id).strip(),
        "description": str(raw_meta.get("description") or "").strip(),
        "provider": str(raw_meta.get("provider") or "voxcpm2_http").strip().lower(),
        "ref_text": str(raw_meta.get("ref_text") or "").strip(),
        "style_prompt": str(raw_meta.get("style_prompt") or "").strip(),
        "lora_path": str(raw_meta.get("lora_path") or "").strip(),
        "cfg_value": float(raw_meta.get("cfg_value", 2.0)),
        "inference_steps": int(raw_meta.get("inference_steps", 10)),
        "fallback_to_edge": bool(raw_meta.get("fallback_to_edge", True)),
        "duration_sec": float(raw_meta.get("duration_sec") or 0.0),
        "has_ref": has_ref,
        "ref_size_bytes": os.path.getsize(ref_wav) if has_ref else 0,
        "ref_wav_path": ref_wav if has_ref else "",
        "ref_audio_url": f"/api/video-factory/voices/{voice_id}/audio?kind=ref&ts={ref_ts}" if has_ref else "",
        "has_preview": has_preview,
        "preview_wav_path": preview_wav if has_preview else "",
        "preview_audio_url": f"/api/video-factory/voices/{voice_id}/audio?kind=preview&ts={prev_ts}" if has_preview else "",
        "created_at": str(raw_meta.get("created_at") or ""),
        "updated_at": str(raw_meta.get("updated_at") or ""),
    }


def list_saved_voices() -> List[Dict[str, Any]]:
    """Lista todas as vozes salvas na Biblioteca Global de Vozes."""
    root = get_voices_library_root()
    items: List[Dict[str, Any]] = []
    if not os.path.isdir(root):
        return items
    for entry in sorted(os.listdir(root)):
        entry_dir = os.path.join(root, entry)
        profile_path = os.path.join(entry_dir, "profile.json")
        if not os.path.isdir(entry_dir) or not os.path.isfile(profile_path):
            continue
        try:
            with open(profile_path, "r", encoding="utf-8", errors="replace") as handle:
                loaded = json.load(handle)
            if isinstance(loaded, dict):
                items.append(_enrich_saved_voice(entry, loaded, entry_dir))
        except (OSError, ValueError):
            continue
    items.sort(key=lambda x: (x.get("updated_at") or "", x.get("name") or ""), reverse=True)
    return items


def get_saved_voice(voice_id: str) -> Optional[Dict[str, Any]]:
    if not voice_id or not str(voice_id).strip():
        return None
    safe_id = _validate_voice_id(voice_id)
    entry_dir = _resolve_voice_entry_dir(safe_id, create=False)
    profile_path = os.path.join(entry_dir, "profile.json")
    if not os.path.isfile(profile_path):
        return None
    try:
        with open(profile_path, "r", encoding="utf-8", errors="replace") as handle:
            loaded = json.load(handle)
        if not isinstance(loaded, dict):
            return None
        return _enrich_saved_voice(safe_id, loaded, entry_dir)
    except (OSError, ValueError):
        return None


def _generate_unique_voice_id(name: str, requested_id: Optional[str] = None) -> str:
    if requested_id and str(requested_id).strip():
        return _validate_voice_id(str(requested_id).strip())
    base = slugify(name, fallback="voz")
    root = get_voices_library_root()
    candidate = base
    counter = 2
    while os.path.exists(os.path.join(root, candidate)):
        candidate = f"{base[:50]}-{counter}"
        counter += 1
    return candidate


def save_voice_preset(
    name: str,
    payload: Optional[Dict[str, Any]] = None,
    source_audio_path: Optional[str] = None,
    voice_id: Optional[str] = None,
    from_channel_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Cria ou atualiza um perfil reutilizável na Biblioteca Global de Vozes (áudio 48 kHz + transcrição + estilo)."""
    data = dict(payload or {})
    clean_name = str(name or data.get("name") or "").strip()
    if not clean_name:
        raise ValueError("Informe um nome para salvar a voz na biblioteca.")

    existing = get_saved_voice(voice_id) if voice_id else None
    final_id = existing["id"] if existing else _generate_unique_voice_id(clean_name, requested_id=voice_id)
    entry_dir = _resolve_voice_entry_dir(final_id, create=True)
    ref_wav = os.path.join(entry_dir, "ref.wav")

    # Carrega defaults do canal caso o usuário esteja salvando a voz atual de um canal na biblioteca
    channel_defaults: Dict[str, Any] = {}
    channel_ref_path = ""
    if from_channel_id is not None:
        ch = get_channel(int(from_channel_id))
        if not ch:
            raise LookupError("Canal de origem não encontrado.")
        channel_defaults = load_voice_profile(ch)
        ch_files = get_channel_files(ch["slug"])
        if os.path.isfile(ch_files["voice_ref"]) and os.path.getsize(ch_files["voice_ref"]) > 0:
            channel_ref_path = ch_files["voice_ref"]
        elif channel_defaults.get("voice_id"):
            prev_saved = get_saved_voice(channel_defaults["voice_id"])
            if prev_saved and prev_saved.get("ref_wav_path"):
                channel_ref_path = prev_saved["ref_wav_path"]

    provider = str(
        data.get("provider")
        or (existing or {}).get("provider")
        or channel_defaults.get("provider")
        or "voxcpm2_http"
    ).strip().lower()
    if provider not in VALID_VOICE_PROVIDERS:
        raise ValueError(f"Motor de voz inválido: '{provider}'.")

    try:
        cfg_val = float(data.get("cfg_value", (existing or {}).get("cfg_value", channel_defaults.get("cfg_value", 2.0))))
    except (TypeError, ValueError) as exc:
        raise ValueError("cfg_value deve ser numérico.") from exc
    cfg_val = round(max(0.5, min(6.0, cfg_val)), 2)

    try:
        steps_val = int(data.get("inference_steps", (existing or {}).get("inference_steps", channel_defaults.get("inference_steps", 10))))
    except (TypeError, ValueError) as exc:
        raise ValueError("inference_steps deve ser inteiro.") from exc
    steps_val = max(2, min(50, steps_val))

    duration_sec = float((existing or {}).get("duration_sec") or 0.0)
    if source_audio_path:
        info = normalize_voice_reference_audio(source_audio_path, ref_wav)
        duration_sec = float(info.get("duration_sec") or 0.0)
    elif channel_ref_path and not (os.path.isfile(ref_wav) and os.path.getsize(ref_wav) > 0):
        if os.path.realpath(channel_ref_path) != os.path.realpath(ref_wav):
            info = normalize_voice_reference_audio(channel_ref_path, ref_wav)
            duration_sec = float(info.get("duration_sec") or 0.0)

    now = _utc_now_iso()
    profile_obj = {
        "id": final_id,
        "name": clean_name[:80],
        "description": str(data.get("description", (existing or {}).get("description", "")) or "").strip()[:200],
        "provider": provider,
        "ref_text": str(data.get("ref_text", (existing or {}).get("ref_text", channel_defaults.get("ref_text", ""))) or "").strip(),
        "style_prompt": str(data.get("style_prompt", (existing or {}).get("style_prompt", channel_defaults.get("style_prompt", ""))) or "").strip(),
        "lora_path": str(data.get("lora_path", (existing or {}).get("lora_path", channel_defaults.get("lora_path", ""))) or "").strip().strip('"'),
        "cfg_value": cfg_val,
        "inference_steps": steps_val,
        "fallback_to_edge": bool(data.get("fallback_to_edge", (existing or {}).get("fallback_to_edge", channel_defaults.get("fallback_to_edge", True)))),
        "duration_sec": duration_sec,
        "created_at": (existing or {}).get("created_at") or now,
        "updated_at": now,
    }

    with open(os.path.join(entry_dir, "profile.json"), "w", encoding="utf-8") as handle:
        json.dump(profile_obj, handle, ensure_ascii=False, indent=2)

    registrar_log(f"[VideoFactory] Voz salva na Biblioteca Global: id={final_id} nome={clean_name!r}")
    return _enrich_saved_voice(final_id, profile_obj, entry_dir)


def delete_saved_voice(voice_id: str) -> bool:
    safe_id = _validate_voice_id(voice_id)
    lib_root = os.path.realpath(get_voices_library_root())
    target = os.path.realpath(os.path.join(lib_root, safe_id))
    if os.path.commonpath([target, lib_root]) != lib_root or target == lib_root:
        raise ValueError("Acesso fora da biblioteca de vozes bloqueado.")
    if not os.path.isdir(target):
        return False
    shutil.rmtree(target, ignore_errors=True)
    return True


def resolve_safe_saved_voice_audio_path(voice_id: str, kind: str) -> str:
    kind_clean = str(kind or "").strip().lower()
    if kind_clean not in {"ref", "preview"}:
        raise ValueError("Parâmetro 'kind' inválido. Use 'ref' ou 'preview'.")
    entry_dir = _resolve_voice_entry_dir(voice_id, create=False)
    filename = "ref.wav" if kind_clean == "ref" else "preview.wav"
    target = os.path.realpath(os.path.join(entry_dir, filename))
    if os.path.commonpath([target, entry_dir]) != entry_dir or target == entry_dir:
        raise ValueError("Acesso fora da pasta da voz bloqueado.")
    if not os.path.isfile(target) or os.path.getsize(target) <= 0:
        raise LookupError(
            "Esta voz ainda não possui áudio de referência salvo."
            if kind_clean == "ref"
            else "Esta voz ainda não possui áudio de teste gerado."
        )
    return target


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


def load_voice_profile(channel_or_id: Any, override_voice_id: Optional[str] = None) -> Dict[str, Any]:
    slug = _resolve_channel_slug(channel_or_id)
    files = get_channel_files(slug)
    profile = default_voice_profile()
    path = files["voice_profile"]
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                loaded = json.load(handle)
                if isinstance(loaded, dict):
                    profile.update(loaded)
        except (OSError, ValueError):
            pass

    effective_voice_id = str(override_voice_id or profile.get("voice_id") or "").strip()
    saved_voice = get_saved_voice(effective_voice_id) if effective_voice_id else None
    if saved_voice:
        profile["voice_id"] = saved_voice["id"]
        profile["voice_name"] = saved_voice["name"]
        profile["provider"] = saved_voice["provider"]
        profile["ref_text"] = saved_voice["ref_text"]
        profile["style_prompt"] = saved_voice["style_prompt"]
        profile["lora_path"] = saved_voice["lora_path"]
        profile["cfg_value"] = saved_voice["cfg_value"]
        profile["inference_steps"] = saved_voice["inference_steps"]
        profile["fallback_to_edge"] = saved_voice["fallback_to_edge"]
    else:
        profile["voice_id"] = ""
        profile["voice_name"] = ""

    if str(profile.get("provider") or "").strip().lower() not in VALID_VOICE_PROVIDERS:
        profile["provider"] = "edge_tts"

    ref_path = (saved_voice or {}).get("ref_wav_path") or files["voice_ref"]
    preview_path = files["voice_preview"]
    has_ref = bool(ref_path and os.path.isfile(ref_path) and os.path.getsize(ref_path) > 0)
    has_preview = bool(os.path.isfile(preview_path) and os.path.getsize(preview_path) > 0)

    profile["resolved_ref_path"] = ref_path if has_ref else ""
    profile["has_voice_ref"] = has_ref
    profile["voice_ref_size_bytes"] = os.path.getsize(ref_path) if has_ref else 0
    profile["has_voice_preview"] = has_preview
    profile["voice_clone_url"] = get_default_voice_url()
    return profile


def save_voice_profile(channel_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
    channel = get_channel(int(channel_id))
    if not channel:
        raise LookupError("Canal não encontrado.")
    if not isinstance(payload, dict):
        raise ValueError("Configuração de voz deve ser um objeto JSON.")

    current = load_voice_profile(channel)
    requested_voice_id = str(payload.get("voice_id", current.get("voice_id", "")) or "").strip()
    saved_voice = None
    if requested_voice_id:
        saved_voice = get_saved_voice(requested_voice_id)
        if not saved_voice:
            raise LookupError(f"Voz '{requested_voice_id}' não encontrada na Biblioteca Global.")

    provider = str(
        payload.get("provider")
        or (saved_voice["provider"] if saved_voice else current["provider"])
        or "edge_tts"
    ).strip().lower()
    if provider not in VALID_VOICE_PROVIDERS:
        raise ValueError(
            f"Motor de voz inválido: '{provider}'. Use 'edge_tts', 'voxcpm2_http' ou 'voxcpm2_cli'."
        )

    try:
        cfg_default = saved_voice["cfg_value"] if saved_voice else current.get("cfg_value", 2.0)
        cfg_value = float(payload.get("cfg_value", cfg_default))
    except (TypeError, ValueError) as exc:
        raise ValueError("cfg_value deve ser numérico.") from exc
    cfg_value = round(max(0.5, min(6.0, cfg_value)), 2)

    try:
        steps_default = saved_voice["inference_steps"] if saved_voice else current.get("inference_steps", 10)
        inference_steps = int(payload.get("inference_steps", steps_default))
    except (TypeError, ValueError) as exc:
        raise ValueError("inference_steps deve ser inteiro.") from exc
    inference_steps = max(2, min(50, inference_steps))

    saved = {
        "voice_id": saved_voice["id"] if saved_voice else "",
        "provider": provider,
        "ref_text": str(payload.get("ref_text", saved_voice["ref_text"] if saved_voice else current.get("ref_text", "")) or "").strip(),
        "style_prompt": str(payload.get("style_prompt", saved_voice["style_prompt"] if saved_voice else current.get("style_prompt", "")) or "").strip(),
        "lora_path": str(payload.get("lora_path", saved_voice["lora_path"] if saved_voice else current.get("lora_path", "")) or "").strip().strip('"'),
        "cfg_value": cfg_value,
        "inference_steps": inference_steps,
        "fallback_to_edge": bool(payload.get("fallback_to_edge", saved_voice["fallback_to_edge"] if saved_voice else current.get("fallback_to_edge", True))),
    }

    files = get_channel_files(channel["slug"])
    with open(files["voice_profile"], "w", encoding="utf-8") as handle:
        json.dump(saved, handle, ensure_ascii=False, indent=2)

    registrar_log(
        f"[VideoFactory] Perfil de voz atualizado canal={channel['slug']} provider={provider} voice_id={saved['voice_id'] or '(local)'}"
    )
    return load_voice_profile(channel)


def normalize_voice_reference_audio(source_path: str, dest_wav: str, timeout: int = 90) -> Dict[str, Any]:
    """Converte áudio de referência para WAV PCM 16-bit mono 48 kHz limpo via FFmpeg."""
    if not source_path or not os.path.isfile(source_path) or os.path.getsize(source_path) <= 0:
        raise ValueError("Arquivo de áudio de referência inválido ou vazio.")

    ffmpeg, ffprobe = localizar_ferramentas()
    os.makedirs(os.path.dirname(dest_wav), exist_ok=True)
    tmp_wav = f"{dest_wav}.norm.wav"
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        source_path,
        "-vn",
        "-ac",
        "1",
        "-ar",
        "48000",
        "-c:a",
        "pcm_s16le",
        tmp_wav,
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
    if res.returncode != 0 or not os.path.isfile(tmp_wav) or os.path.getsize(tmp_wav) <= 0:
        if os.path.exists(tmp_wav):
            try:
                os.remove(tmp_wav)
            except OSError:
                pass
        detail = (res.stderr or res.stdout or "sem detalhes").strip()[-300:]
        raise RuntimeError(f"FFmpeg falhou ao normalizar áudio de referência para 48 kHz mono: {detail}")

    os.replace(tmp_wav, dest_wav)

    probe = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=sample_rate,channels:format=duration",
            "-of",
            "json",
            dest_wav,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    duration_sec = 0.0
    sample_rate = 48000
    channels = 1
    if probe.returncode == 0 and probe.stdout.strip():
        try:
            info = json.loads(probe.stdout)
            duration_sec = round(float((info.get("format") or {}).get("duration") or 0.0), 3)
            streams = info.get("streams") or []
            if streams:
                sample_rate = int(streams[0].get("sample_rate") or 48000)
                channels = int(streams[0].get("channels") or 1)
        except (ValueError, TypeError):
            pass

    return {
        "path": dest_wav,
        "size_bytes": os.path.getsize(dest_wav),
        "sample_rate": sample_rate,
        "channels": channels,
        "duration_sec": duration_sec,
    }


def resolve_safe_voice_audio_path(slug: str, kind: str) -> str:
    kind_clean = str(kind or "").strip().lower()
    if kind_clean not in {"ref", "preview"}:
        raise ValueError("Parâmetro 'kind' inválido. Use 'ref' ou 'preview'.")
    files = get_channel_files(slug)
    if kind_clean == "ref":
        # Se o canal estiver apontando para uma voz salva na Biblioteca Global, serve a referência dela
        prof = load_voice_profile(slug)
        if prof.get("voice_id"):
            saved = get_saved_voice(prof["voice_id"])
            if saved and saved.get("ref_wav_path") and os.path.isfile(saved["ref_wav_path"]):
                return saved["ref_wav_path"]

    voice_dir_real = os.path.realpath(files["voice_dir"])
    target_name = "voice_ref.wav" if kind_clean == "ref" else "voice_preview.wav"
    target_real = os.path.realpath(os.path.join(voice_dir_real, target_name))
    if os.path.commonpath([target_real, voice_dir_real]) != voice_dir_real or target_real == voice_dir_real:
        raise ValueError("Acesso fora do diretório de voz bloqueado.")
    if not os.path.isfile(target_real) or os.path.getsize(target_real) <= 0:
        raise LookupError(
            "Áudio de referência da voz ainda não foi enviado."
            if kind_clean == "ref"
            else "Nenhum teste de voz gerado ainda para este canal."
        )
    return target_real


def _get_project_root() -> str:
    env_root = os.environ.get("GROWTH_ENGINE_ROOT", "").strip()
    if env_root and os.path.isdir(env_root):
        return env_root
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def get_voxcpm2_log_path() -> str:
    os.makedirs(vf_storage.STORAGE_ROOT, exist_ok=True)
    return os.path.join(vf_storage.STORAGE_ROOT, "voxcpm2_server.log")


def read_voxcpm2_log_tail(max_lines: int = 30) -> List[str]:
    log_path = get_voxcpm2_log_path()
    if not os.path.isfile(log_path):
        return []
    try:
        with open(log_path, "r", encoding="utf-8", errors="replace") as handle:
            lines = [ln.rstrip("\r\n") for ln in handle.readlines() if ln.strip()]
        return lines[-max(1, int(max_lines)):]
    except OSError:
        return []


def _find_voxcpm2_python(mock: bool = False) -> str:
    root = _get_project_root()
    candidates = [
        os.path.join(root, ".venv-tts", "Scripts", "python.exe"),
        os.path.join(root, ".venv-tts", "bin", "python"),
    ]
    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    if mock:
        return sys.executable
    raise RuntimeError(
        "Ambiente '.venv-tts' não encontrado na pasta do projeto. "
        "Crie o ambiente de voz (tools/README_VOXCPM2.md) antes de iniciar o VoxCPM2 real."
    )


def _extract_port_from_url(url: Optional[str]) -> int:
    parsed = urllib.parse.urlparse((url or get_default_voice_url()).strip())
    if parsed.port:
        return int(parsed.port)
    return 8095


def _validate_voice_http_url(url: str) -> str:
    clean = str(url or "").strip().rstrip("/")
    parsed = urllib.parse.urlparse(clean)
    if (parsed.scheme or "").lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Esquema de URL não permitido para VoxCPM2: '{clean}'. Use apenas HTTP ou HTTPS.")
    return clean


def check_voice_server_health(base_url: Optional[str] = None, timeout: float = 2.0) -> Dict[str, Any]:
    url_root = (base_url or get_default_voice_url()).strip().rstrip("/")
    root = _get_project_root()
    venv_tts_ready = os.path.isfile(os.path.join(root, ".venv-tts", "Scripts", "python.exe")) or os.path.isfile(
        os.path.join(root, ".venv-tts", "bin", "python")
    )
    log_tail = read_voxcpm2_log_tail(max_lines=25)
    try:
        safe_root = _validate_voice_http_url(url_root)
    except ValueError as exc:
        return {
            "online": False,
            "url": url_root,
            "engine": "voxcpm2",
            "mock": False,
            "model": "",
            "status": "offline",
            "state": "offline",
            "busy": False,
            "model_loaded": False,
            "device": "",
            "current_text": "",
            "elapsed_sec": 0.0,
            "last_duration_sec": 0.0,
            "last_audio_sec": 0.0,
            "last_finished_at": "",
            "total_requests": 0,
            "last_error": "",
            "recent_logs": log_tail,
            "log_path": get_voxcpm2_log_path(),
            "venv_tts_ready": venv_tts_ready,
            "error": str(exc),
        }
    health_url = f"{safe_root}/health"
    req = urllib.request.Request(health_url, headers={"Accept": "application/json"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw) if raw.strip() else {}
            recent_logs = data.get("recent_logs") if isinstance(data.get("recent_logs"), list) else []
            return {
                "online": True,
                "url": url_root,
                "engine": str(data.get("engine") or "voxcpm2"),
                "mock": bool(data.get("mock", False)),
                "model": str(data.get("model") or ""),
                "status": str(data.get("status") or "online"),
                "state": str(data.get("state") or "idle"),
                "busy": bool(data.get("busy", False)),
                "model_loaded": bool(data.get("model_loaded", False)),
                "device": str(data.get("device") or ""),
                "current_text": str(data.get("current_text") or ""),
                "elapsed_sec": float(data.get("elapsed_sec") or 0.0),
                "last_duration_sec": float(data.get("last_duration_sec") or 0.0),
                "last_audio_sec": float(data.get("last_audio_sec") or 0.0),
                "last_finished_at": str(data.get("last_finished_at") or ""),
                "total_requests": int(data.get("total_requests") or 0),
                "last_error": str(data.get("last_error") or ""),
                "recent_logs": recent_logs or log_tail,
                "log_path": get_voxcpm2_log_path(),
                "venv_tts_ready": venv_tts_ready,
                "error": "",
            }
    except Exception as exc:
        return {
            "online": False,
            "url": url_root,
            "engine": "voxcpm2",
            "mock": False,
            "model": "",
            "status": "offline",
            "state": "offline",
            "busy": False,
            "model_loaded": False,
            "device": "",
            "current_text": "",
            "elapsed_sec": 0.0,
            "last_duration_sec": 0.0,
            "last_audio_sec": 0.0,
            "last_finished_at": "",
            "total_requests": 0,
            "last_error": "",
            "recent_logs": log_tail,
            "log_path": get_voxcpm2_log_path(),
            "venv_tts_ready": venv_tts_ready,
            "error": str(exc),
        }


def _terminate_pid_tree(pid: int) -> None:
    try:
        import psutil  # type: ignore

        parent = psutil.Process(pid)
        children = parent.children(recursive=True)
        for child in children:
            try:
                child.terminate()
            except psutil.Error:
                pass
        parent.terminate()
        _, alive = psutil.wait_procs(children + [parent], timeout=3)
        for proc in alive:
            try:
                proc.kill()
            except psutil.Error:
                pass
    except Exception:
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(pid), "/T", "/F"],
                    capture_output=True,
                    timeout=5,
                    check=False,
                )
            else:
                os.kill(pid, 15)
        except Exception:
            pass


def start_voxcpm2_server(
    port: Optional[int] = None,
    mock: bool = False,
    wait_timeout: float = 12.0,
) -> Dict[str, Any]:
    """Inicia o servidor local VoxCPM2 em background usando .venv-tts (ou Python atual em --mock)."""
    global _VOXCPM2_PROC, _VOXCPM2_LOG_HANDLE
    target_port = int(port or _extract_port_from_url(None))
    target_url = f"http://127.0.0.1:{target_port}"

    current = check_voice_server_health(base_url=target_url, timeout=1.5)
    if current.get("online"):
        return {
            "ok": True,
            "already_running": True,
            "message": f"Servidor VoxCPM2 já está online em {target_url}.",
            "health": current,
        }

    root = _get_project_root()
    script_path = os.path.join(root, "tools", "voxcpm2_server.py")
    if not os.path.isfile(script_path):
        raise RuntimeError(f"Script tools/voxcpm2_server.py não encontrado em {script_path}.")
    python_exe = _find_voxcpm2_python(mock=mock)

    cmd = [python_exe, "-u", script_path, "--host", "127.0.0.1", "--port", str(target_port)]
    if mock:
        cmd.append("--mock")

    log_path = get_voxcpm2_log_path()
    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)

    with _VOXCPM2_PROC_LOCK:
        if _VOXCPM2_LOG_HANDLE is not None:
            try:
                _VOXCPM2_LOG_HANDLE.close()
            except Exception:
                pass
            _VOXCPM2_LOG_HANDLE = None
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        _VOXCPM2_LOG_HANDLE = open(log_path, "a", encoding="utf-8", errors="replace")
        _VOXCPM2_LOG_HANDLE.write(
            f"\n[{time.strftime('%H:%M:%S')}] [GrowthEngine] Iniciando VoxCPM2 na porta {target_port}...\n"
        )
        _VOXCPM2_LOG_HANDLE.flush()

        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        _VOXCPM2_PROC = subprocess.Popen(
            cmd,
            cwd=root,
            env=env,
            stdout=_VOXCPM2_LOG_HANDLE,
            stderr=subprocess.STDOUT,
            creationflags=creationflags,
        )
        proc = _VOXCPM2_PROC

    deadline = time.monotonic() + max(3.0, float(wait_timeout))
    while time.monotonic() < deadline:
        health = check_voice_server_health(base_url=target_url, timeout=1.2)
        if health.get("online"):
            registrar_log(f"[VideoFactory] Servidor VoxCPM2 iniciado em {target_url} (pid={proc.pid}).")
            return {
                "ok": True,
                "pid": proc.pid,
                "message": f"Servidor VoxCPM2 ligado em {target_url}.",
                "health": health,
            }
        if proc.poll() is not None:
            tail = " | ".join(read_voxcpm2_log_tail(max_lines=6))
            raise RuntimeError(
                f"Servidor VoxCPM2 encerrou ao iniciar (código {proc.returncode})."
                + (f" Log: {tail}" if tail else "")
            )
        time.sleep(0.3)

    raise RuntimeError(
        f"Processo do VoxCPM2 foi iniciado (pid={proc.pid}), mas a porta {target_port} não respondeu em {int(wait_timeout)}s."
    )


def stop_voxcpm2_server(port: Optional[int] = None) -> Dict[str, Any]:
    """Encerra o servidor VoxCPM2 (seja iniciado pela UI ou manualmente em PowerShell)."""
    global _VOXCPM2_PROC, _VOXCPM2_LOG_HANDLE
    target_port = int(port or _extract_port_from_url(None))
    target_url = f"http://127.0.0.1:{target_port}"
    stopped_pids: List[int] = []

    with _VOXCPM2_PROC_LOCK:
        if _VOXCPM2_PROC is not None and _VOXCPM2_PROC.poll() is None:
            pid = _VOXCPM2_PROC.pid
            _terminate_pid_tree(pid)
            stopped_pids.append(pid)
        _VOXCPM2_PROC = None
        if _VOXCPM2_LOG_HANDLE is not None:
            try:
                _VOXCPM2_LOG_HANDLE.close()
            except Exception:
                pass
            _VOXCPM2_LOG_HANDLE = None

    try:
        import psutil  # type: ignore

        for proc in psutil.process_iter(["pid", "cmdline"]):
            try:
                cmdline = " ".join(proc.info.get("cmdline") or [])
                if "voxcpm2_server.py" not in cmdline or proc.pid == os.getpid() or proc.pid in stopped_pids:
                    continue
                if port is not None and f"--port {target_port}" not in cmdline and f"--port={target_port}" not in cmdline:
                    continue
                _terminate_pid_tree(proc.pid)
                stopped_pids.append(proc.pid)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    except ImportError:
        pass

    time.sleep(0.3)
    health = check_voice_server_health(base_url=target_url, timeout=1.0)
    msg = (
        f"Servidor VoxCPM2 desligado ({len(stopped_pids)} processo(s) encerrado(s))."
        if stopped_pids
        else "Nenhum processo do VoxCPM2 estava em execução."
    )
    registrar_log(f"[VideoFactory] {msg}")
    return {"ok": True, "stopped": len(stopped_pids), "message": msg, "health": health}


def restart_voxcpm2_server(port: Optional[int] = None, mock: bool = False) -> Dict[str, Any]:
    stop_voxcpm2_server(port=port)
    time.sleep(0.4)
    res = start_voxcpm2_server(port=port, mock=mock)
    res["message"] = f"Servidor VoxCPM2 reiniciado com sucesso ({res['health']['url']})."
    return res


def synthesize_with_voxcpm2_http(
    text: str,
    output_wav: str,
    profile: Dict[str, Any],
    ref_wav_path: Optional[str] = None,
    base_url: Optional[str] = None,
    timeout: int = 300,
) -> str:
    url_root = _validate_voice_http_url(base_url or get_default_voice_url())
    endpoint = f"{url_root}/synthesize"
    payload: Dict[str, Any] = {
        "text": str(text or "").strip(),
        "ref_audio_path": ref_wav_path if (ref_wav_path and os.path.isfile(ref_wav_path)) else "",
        "ref_text": str(profile.get("ref_text") or "").strip(),
        "style_prompt": str(profile.get("style_prompt") or "").strip(),
        "lora_path": str(profile.get("lora_path") or "").strip(),
        "cfg_value": float(profile.get("cfg_value", 2.0)),
        "inference_steps": int(profile.get("inference_steps", 10)),
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "audio/wav"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            audio_bytes = resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:350]
        raise RuntimeError(f"Servidor VoxCPM2 retornou HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Servidor VoxCPM2 offline em {endpoint}: {exc.reason}") from exc

    if not audio_bytes or len(audio_bytes) < 44:
        raise RuntimeError("Servidor VoxCPM2 retornou áudio WAV vazio ou corrompido.")

    os.makedirs(os.path.dirname(output_wav), exist_ok=True)
    with open(output_wav, "wb") as handle:
        handle.write(audio_bytes)
    return output_wav


def synthesize_with_voxcpm2_cli(
    text: str,
    output_wav: str,
    profile: Dict[str, Any],
    ref_wav_path: Optional[str] = None,
    cmd_template: Optional[str] = None,
    timeout: int = 240,
) -> str:
    template_str = (cmd_template if cmd_template is not None else os.environ.get("VF_VOICE_CLONE_CMD", "")).strip()
    if not template_str:
        raise RuntimeError("Variável VF_VOICE_CLONE_CMD não configurada para o modo voxcpm2_cli.")

    os.makedirs(os.path.dirname(output_wav), exist_ok=True)
    tokens = shlex.split(template_str, posix=(os.name != "nt"))
    if not tokens:
        raise RuntimeError("Comando VF_VOICE_CLONE_CMD inválido.")

    mapping = {
        "{text}": str(text or "").strip(),
        "{output}": output_wav,
        "{ref_audio}": ref_wav_path if (ref_wav_path and os.path.isfile(ref_wav_path)) else "",
        "{ref_text}": str(profile.get("ref_text") or "").strip(),
        "{style_prompt}": str(profile.get("style_prompt") or "").strip(),
        "{lora_path}": str(profile.get("lora_path") or "").strip(),
        "{cfg_value}": str(profile.get("cfg_value", 2.0)),
        "{inference_steps}": str(profile.get("inference_steps", 10)),
    }

    argv: List[str] = []
    for tok in tokens:
        replaced = tok
        for key, val in mapping.items():
            if "\x00" in val:
                raise ValueError(f"Caractere nulo bloqueado no parâmetro '{key}' do CLI VoxCPM2.")
            if key in replaced:
                replaced = replaced.replace(key, val)
        argv.append(replaced)

    res = subprocess.run(
        argv,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        shell=False,
        check=False,
    )
    if res.returncode != 0 or not os.path.isfile(output_wav) or os.path.getsize(output_wav) < 44:
        detail = (res.stderr or res.stdout or "sem detalhes").strip()[-350:]
        raise RuntimeError(f"CLI VoxCPM2 falhou (código {res.returncode}): {detail}")
    return output_wav


def synthesize_cloned_voice(
    text: str,
    output_wav: str,
    channel: Optional[Dict[str, Any]] = None,
    profile: Optional[Dict[str, Any]] = None,
    base_url: Optional[str] = None,
    voice_id: Optional[str] = None,
) -> str:
    if voice_id:
        saved = get_saved_voice(voice_id)
        if not saved:
            raise LookupError(f"Voz '{voice_id}' não encontrada na Biblioteca Global.")
        prof = dict(saved)
        ref_path = saved.get("ref_wav_path") or None
    else:
        prof = dict(profile) if profile is not None else (load_voice_profile(channel) if channel else default_voice_profile())
        ref_path = prof.get("resolved_ref_path") or None
        if not ref_path and prof.get("voice_id"):
            saved = get_saved_voice(prof["voice_id"])
            if saved:
                ref_path = saved.get("ref_wav_path") or None
        if not ref_path and channel:
            files = get_channel_files(channel["slug"])
            ref_path = files["voice_ref"] if os.path.isfile(files["voice_ref"]) else None

    provider = str(prof.get("provider") or "edge_tts").strip().lower()
    if provider == "voxcpm2_http":
        return synthesize_with_voxcpm2_http(
            text=text,
            output_wav=output_wav,
            profile=prof,
            ref_wav_path=ref_path,
            base_url=base_url,
        )
    if provider == "voxcpm2_cli":
        return synthesize_with_voxcpm2_cli(
            text=text,
            output_wav=output_wav,
            profile=prof,
            ref_wav_path=ref_path,
        )
    raise ValueError(f"Provider '{provider}' não é um motor de clonagem local.")


def _word_timing_weight(word: str) -> float:
    clean = str(word or "").strip()
    syllables = len(_VOWEL_GROUP_RE.findall(clean))
    base = max(1.0, float(syllables) * 1.15 + max(0, len(clean) - 4) * 0.14)
    if clean.endswith((".", "!", "?", "...")):
        base += 1.35
    elif clean.endswith((",", ";", ":")):
        base += 0.65
    return base


def _try_whisper_align(wav_path: str) -> Optional[List[Dict[str, Any]]]:
    if os.environ.get("VF_VOICE_ALIGN_WHISPER", "0").strip() != "1":
        return None
    if not wav_path or not os.path.isfile(wav_path):
        return None
    try:
        from faster_whisper import WhisperModel  # type: ignore

        model = WhisperModel("tiny", device="cpu", compute_type="int8")
        segments, _ = model.transcribe(wav_path, language="pt", word_timestamps=True)
        words: List[Dict[str, Any]] = []
        for seg in segments:
            for w in getattr(seg, "words", None) or []:
                token = str(getattr(w, "word", "") or "").strip()
                if token:
                    words.append(
                        {
                            "word": token,
                            "start_sec": round(max(0.0, float(w.start)), 4),
                            "end_sec": round(max(float(w.start) + 0.04, float(w.end)), 4),
                        }
                    )
        return words or None
    except Exception:
        return None


def align_audio_captions(wav_path: str, text: str, duration_sec: float) -> List[Dict[str, Any]]:
    """Alinha palavras ao áudio via Whisper local (opcional) ou peso silábico/pontuação determinístico."""
    dur = max(0.2, float(duration_sec or 0.2))
    whisper_words = _try_whisper_align(wav_path)
    if whisper_words:
        clamped: List[Dict[str, Any]] = []
        for item in whisper_words:
            s = min(dur, max(0.0, float(item["start_sec"])))
            e = min(dur, max(s + 0.04, float(item["end_sec"])))
            clamped.append({"word": item["word"], "start_sec": round(s, 4), "end_sec": round(e, 4)})
        if clamped:
            return clamped

    tokens = [t for t in str(text or "").split() if t]
    if not tokens:
        return []
    weights = [_word_timing_weight(tok) for tok in tokens]
    total_weight = sum(weights) or float(len(tokens))
    cursor = 0.0
    aligned: List[Dict[str, Any]] = []
    for idx, (tok, w) in enumerate(zip(tokens, weights)):
        share = (w / total_weight) * dur
        end = dur if idx == len(tokens) - 1 else min(dur, cursor + share)
        aligned.append(
            {
                "word": tok,
                "start_sec": round(cursor, 4),
                "end_sec": round(max(cursor + 0.04, end), 4),
            }
        )
        cursor = end
    return aligned


def test_saved_voice(voice_id: str, text: Optional[str] = None) -> Dict[str, Any]:
    """Gera preview de teste direto para uma voz salva na Biblioteca Global."""
    from core.video_factory.tts_engine import DEFAULT_RATE, DEFAULT_VOICE, _synthesize_single_scene, probe_audio_duration

    saved = get_saved_voice(voice_id)
    if not saved:
        raise LookupError(f"Voz '{voice_id}' não encontrada na Biblioteca Global.")

    entry_dir = _resolve_voice_entry_dir(saved["id"], create=True)
    preview_wav = os.path.join(entry_dir, "preview.wav")
    sample_text = str(text or "").strip() or (
        f"Teste da voz salva {saved['name']}. Narração pronta para os seus vídeos."
    )
    provider = saved["provider"]
    fallback_used = False
    provider_used = provider
    _, ffprobe = localizar_ferramentas()

    if provider in {"voxcpm2_http", "voxcpm2_cli"}:
        try:
            synthesize_cloned_voice(sample_text, preview_wav, voice_id=saved["id"])
        except Exception as exc:
            if not saved.get("fallback_to_edge", True):
                raise RuntimeError(f"Clonagem de voz falhou e fallback Edge-TTS está desativado: {exc}") from exc
            fallback_used = True
            provider_used = "edge_tts"
            tmp_mp3 = f"{preview_wav}.edge.mp3"
            try:
                _synthesize_single_scene(sample_text, tmp_mp3, DEFAULT_VOICE, DEFAULT_RATE)
                normalize_voice_reference_audio(tmp_mp3, preview_wav)
            finally:
                if os.path.exists(tmp_mp3):
                    try:
                        os.remove(tmp_mp3)
                    except OSError:
                        pass
    else:
        tmp_mp3 = f"{preview_wav}.edge.mp3"
        try:
            _synthesize_single_scene(sample_text, tmp_mp3, DEFAULT_VOICE, DEFAULT_RATE)
            normalize_voice_reference_audio(tmp_mp3, preview_wav)
        finally:
            if os.path.exists(tmp_mp3):
                try:
                    os.remove(tmp_mp3)
                except OSError:
                    pass

    dur = probe_audio_duration(ffprobe, preview_wav)
    return {
        "ok": True,
        "voice_id": saved["id"],
        "voice_name": saved["name"],
        "provider_requested": provider,
        "provider_used": provider_used,
        "fallback_used": fallback_used,
        "duration_sec": dur,
        "size_bytes": os.path.getsize(preview_wav),
        "audio_url": f"/api/video-factory/voices/{saved['id']}/audio?kind=preview&ts={int(os.path.getmtime(preview_wav))}",
    }


def generate_voice_preview(
    channel_id: int,
    text: Optional[str] = None,
    voice_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Gera preview de áudio da voz configurada no canal (ou de uma voz da biblioteca) em voice_preview.wav."""
    from core.video_factory.tts_engine import DEFAULT_RATE, DEFAULT_VOICE, _synthesize_single_scene, probe_audio_duration

    channel = get_channel(int(channel_id))
    if not channel:
        raise LookupError("Canal não encontrado.")

    files = get_channel_files(channel["slug"])
    profile = load_voice_profile(channel, override_voice_id=voice_id)
    sample_text = str(text or "").strip() or (
        f"Teste de voz do canal {channel['nome']}. Narração limpa e sincronizada pronta para produção."
    )
    preview_wav = files["voice_preview"]
    provider = profile["provider"]
    fallback_used = False
    provider_used = provider

    _, ffprobe = localizar_ferramentas()

    if provider in {"voxcpm2_http", "voxcpm2_cli"}:
        try:
            synthesize_cloned_voice(
                sample_text,
                preview_wav,
                channel=channel,
                profile=profile,
                voice_id=profile.get("voice_id") or None,
            )
        except Exception as exc:
            if not profile.get("fallback_to_edge", True):
                raise RuntimeError(f"Clonagem de voz falhou e fallback Edge-TTS está desativado: {exc}") from exc
            fallback_used = True
            provider_used = "edge_tts"
            tmp_mp3 = f"{preview_wav}.edge.mp3"
            try:
                _synthesize_single_scene(
                    sample_text,
                    tmp_mp3,
                    channel.get("voz_tts") or DEFAULT_VOICE,
                    channel.get("velocidade_voz") or DEFAULT_RATE,
                )
                normalize_voice_reference_audio(tmp_mp3, preview_wav)
            finally:
                if os.path.exists(tmp_mp3):
                    try:
                        os.remove(tmp_mp3)
                    except OSError:
                        pass
    else:
        tmp_mp3 = f"{preview_wav}.edge.mp3"
        try:
            _synthesize_single_scene(
                sample_text,
                tmp_mp3,
                channel.get("voz_tts") or DEFAULT_VOICE,
                channel.get("velocidade_voz") or DEFAULT_RATE,
            )
            normalize_voice_reference_audio(tmp_mp3, preview_wav)
        finally:
            if os.path.exists(tmp_mp3):
                try:
                    os.remove(tmp_mp3)
                except OSError:
                    pass

    dur = probe_audio_duration(ffprobe, preview_wav)
    return {
        "ok": True,
        "voice_id": profile.get("voice_id") or "",
        "provider_requested": provider,
        "provider_used": provider_used,
        "fallback_used": fallback_used,
        "duration_sec": dur,
        "size_bytes": os.path.getsize(preview_wav),
        "audio_url": f"/api/video-factory/channels/{channel_id}/voice/audio?kind=preview&ts={int(os.path.getmtime(preview_wav))}",
    }
