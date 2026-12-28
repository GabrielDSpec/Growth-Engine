import json
import os
import re
import shlex
import subprocess
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

from core.media_tools import localizar_ferramentas
from core.utils import registrar_log
from core.video_factory.storage import get_channel, get_channel_files

DEFAULT_VOICE_CLONE_URL = "http://127.0.0.1:8095"
VALID_VOICE_PROVIDERS = {"edge_tts", "voxcpm2_http", "voxcpm2_cli"}
ALLOWED_VOICE_REF_EXTENSIONS = {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".webm"}
_VOWEL_GROUP_RE = re.compile(r"[aeiouáàâãéêíóôõúü]+", re.IGNORECASE)


def get_default_voice_url() -> str:
    return (os.environ.get("VF_VOICE_CLONE_URL") or DEFAULT_VOICE_CLONE_URL).strip().rstrip("/")


def default_voice_profile() -> Dict[str, Any]:
    return {
        "provider": "edge_tts",
        "ref_text": "",
        "style_prompt": "",
        "lora_path": "",
        "cfg_value": 2.0,
        "inference_steps": 10,
        "fallback_to_edge": True,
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


def load_voice_profile(channel_or_id: Any) -> Dict[str, Any]:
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

    if str(profile.get("provider") or "").strip().lower() not in VALID_VOICE_PROVIDERS:
        profile["provider"] = "edge_tts"

    ref_path = files["voice_ref"]
    preview_path = files["voice_preview"]
    has_ref = bool(os.path.isfile(ref_path) and os.path.getsize(ref_path) > 0)
    has_preview = bool(os.path.isfile(preview_path) and os.path.getsize(preview_path) > 0)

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
    provider = str(payload.get("provider", current["provider"]) or "edge_tts").strip().lower()
    if provider not in VALID_VOICE_PROVIDERS:
        raise ValueError(
            f"Motor de voz inválido: '{provider}'. Use 'edge_tts', 'voxcpm2_http' ou 'voxcpm2_cli'."
        )

    try:
        cfg_value = float(payload.get("cfg_value", current.get("cfg_value", 2.0)))
    except (TypeError, ValueError) as exc:
        raise ValueError("cfg_value deve ser numérico.") from exc
    cfg_value = round(max(0.5, min(6.0, cfg_value)), 2)

    try:
        inference_steps = int(payload.get("inference_steps", current.get("inference_steps", 10)))
    except (TypeError, ValueError) as exc:
        raise ValueError("inference_steps deve ser inteiro.") from exc
    inference_steps = max(2, min(50, inference_steps))

    saved = {
        "provider": provider,
        "ref_text": str(payload.get("ref_text", current.get("ref_text", "")) or "").strip(),
        "style_prompt": str(payload.get("style_prompt", current.get("style_prompt", "")) or "").strip(),
        "lora_path": str(payload.get("lora_path", current.get("lora_path", "")) or "").strip().strip('"'),
        "cfg_value": cfg_value,
        "inference_steps": inference_steps,
        "fallback_to_edge": bool(payload.get("fallback_to_edge", current.get("fallback_to_edge", True))),
    }

    files = get_channel_files(channel["slug"])
    with open(files["voice_profile"], "w", encoding="utf-8") as handle:
        json.dump(saved, handle, ensure_ascii=False, indent=2)

    registrar_log(f"[VideoFactory] Perfil de voz atualizado canal={channel['slug']} provider={provider}")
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


def check_voice_server_health(base_url: Optional[str] = None, timeout: float = 2.0) -> Dict[str, Any]:
    url_root = (base_url or get_default_voice_url()).strip().rstrip("/")
    health_url = f"{url_root}/health"
    req = urllib.request.Request(health_url, headers={"Accept": "application/json"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw) if raw.strip() else {}
            return {
                "online": True,
                "url": url_root,
                "engine": str(data.get("engine") or "voxcpm2"),
                "mock": bool(data.get("mock", False)),
                "model": str(data.get("model") or ""),
                "status": str(data.get("status") or "online"),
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
            "error": str(exc),
        }


def synthesize_with_voxcpm2_http(
    text: str,
    output_wav: str,
    profile: Dict[str, Any],
    ref_wav_path: Optional[str] = None,
    base_url: Optional[str] = None,
    timeout: int = 180,
) -> str:
    url_root = (base_url or get_default_voice_url()).strip().rstrip("/")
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
        raise RuntimeError(
            "Variável VF_VOICE_CLONE_CMD não configurada para o modo voxcpm2_cli."
        )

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
    channel: Dict[str, Any],
    profile: Optional[Dict[str, Any]] = None,
    base_url: Optional[str] = None,
) -> str:
    prof = profile if profile is not None else load_voice_profile(channel)
    provider = str(prof.get("provider") or "edge_tts").strip().lower()
    files = get_channel_files(channel["slug"])
    ref_path = files["voice_ref"] if os.path.isfile(files["voice_ref"]) else None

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


def generate_voice_preview(channel_id: int, text: Optional[str] = None) -> Dict[str, Any]:
    """Gera preview de áudio da voz configurada (VoxCPM2 ou Edge-TTS) em voice_preview.wav."""
    from core.video_factory.tts_engine import DEFAULT_RATE, DEFAULT_VOICE, _synthesize_single_scene, probe_audio_duration

    channel = get_channel(int(channel_id))
    if not channel:
        raise LookupError("Canal não encontrado.")

    files = get_channel_files(channel["slug"])
    profile = load_voice_profile(channel)
    sample_text = str(text or "").strip() or (
        f"Teste de voz do canal {channel['nome']}. Narração limpa e sincronizada pronta para produção."
    )
    preview_wav = files["voice_preview"]
    provider = profile["provider"]
    fallback_used = False
    provider_used = provider

    ffmpeg, ffprobe = localizar_ferramentas()

    if provider in {"voxcpm2_http", "voxcpm2_cli"}:
        try:
            synthesize_cloned_voice(sample_text, preview_wav, channel, profile=profile)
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

    # Garante WAV 48 kHz mono válido
    dur = probe_audio_duration(ffprobe, preview_wav)
    return {
        "ok": True,
        "provider_requested": provider,
        "provider_used": provider_used,
        "fallback_used": fallback_used,
        "duration_sec": dur,
        "size_bytes": os.path.getsize(preview_wav),
        "audio_url": f"/api/video-factory/channels/{channel_id}/voice/audio?kind=preview&ts={int(os.path.getmtime(preview_wav))}",
    }
