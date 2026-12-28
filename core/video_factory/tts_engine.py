import asyncio
import json
import os
import re
import subprocess
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.media_tools import localizar_ferramentas

DEFAULT_VOICE = "pt-BR-AntonioNeural"
DEFAULT_RATE = "+8%"
_RATE_RE = re.compile(r"^[+-]\d+%$")


def normalize_tts_rate(rate: Optional[str]) -> str:
    value = str(rate or DEFAULT_RATE).strip()
    if _RATE_RE.match(value):
        return value
    return DEFAULT_RATE


def probe_audio_duration(ffprobe: str, audio_path: str, timeout: int = 30) -> float:
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        audio_path,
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
    if res.returncode != 0:
        detail = (res.stderr or res.stdout or "sem detalhes").strip()[-300:]
        raise RuntimeError(f"FFprobe falhou ao medir áudio {os.path.basename(audio_path)}: {detail}")
    try:
        dur = float(res.stdout.strip())
    except ValueError as exc:
        raise RuntimeError(f"Duração de áudio inválida retornada pelo FFprobe: {res.stdout!r}") from exc
    if dur <= 0:
        raise RuntimeError(f"Áudio sintetizado possui duração inválida ({dur}s).")
    return round(dur, 4)


async def _synthesize_single_scene_async(
    text: str,
    output_mp3: str,
    voice: str,
    rate: str,
) -> List[Dict[str, Any]]:
    import edge_tts

    communicate = edge_tts.Communicate(
        text=text,
        voice=voice,
        rate=rate,
        boundary="WordBoundary",
    )
    word_events: List[Dict[str, Any]] = []
    sentence_events: List[Dict[str, Any]] = []

    with open(output_mp3, "wb") as audio_file:
        async for chunk in communicate.stream():
            chunk_type = chunk.get("type")
            if chunk_type == "audio":
                audio_file.write(chunk["data"])
            elif chunk_type == "WordBoundary":
                start_sec = float(chunk.get("offset", 0)) / 10_000_000.0
                dur_sec = float(chunk.get("duration", 0)) / 10_000_000.0
                word = str(chunk.get("text") or "").strip()
                if word:
                    word_events.append(
                        {
                            "word": word,
                            "start_sec": round(start_sec, 4),
                            "end_sec": round(start_sec + max(0.04, dur_sec), 4),
                        }
                    )
            elif chunk_type == "SentenceBoundary":
                start_sec = float(chunk.get("offset", 0)) / 10_000_000.0
                dur_sec = float(chunk.get("duration", 0)) / 10_000_000.0
                sentence = str(chunk.get("text") or "").strip()
                if sentence:
                    sentence_events.append(
                        {
                            "text": sentence,
                            "start_sec": round(start_sec, 4),
                            "end_sec": round(start_sec + max(0.08, dur_sec), 4),
                        }
                    )

    if not os.path.isfile(output_mp3) or os.path.getsize(output_mp3) <= 0:
        raise RuntimeError("edge-tts não gerou bytes de áudio válidos.")

    if word_events:
        return word_events

    # Fallback se a voz retornar apenas SentenceBoundary
    if sentence_events:
        derived: List[Dict[str, Any]] = []
        for seg in sentence_events:
            tokens = [t for t in seg["text"].split() if t]
            if not tokens:
                continue
            seg_dur = max(0.1, seg["end_sec"] - seg["start_sec"])
            step = seg_dur / len(tokens)
            for idx, tok in enumerate(tokens):
                w_start = seg["start_sec"] + idx * step
                derived.append(
                    {
                        "word": tok,
                        "start_sec": round(w_start, 4),
                        "end_sec": round(w_start + step, 4),
                    }
                )
        return derived

    return []


def _synthesize_windows_sapi_fallback(text: str, output_mp3: str) -> None:
    """Fallback local via Windows SAPI (System.Speech) quando o serviço remoto edge-tts estiver indisponível."""
    if os.name != "nt":
        raise RuntimeError("Fallback SAPI disponível apenas no Windows.")
    ffmpeg, _ = localizar_ferramentas()
    tmp_wav = f"{output_mp3}.sapi.wav"
    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$v = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'pt*' } | Select-Object -First 1; "
        "if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }; "
        "$s.Rate = 1; "
        "$s.SetOutputToWaveFile($env:VF_SAPI_OUT); "
        "$s.Speak($env:VF_SAPI_TEXT); "
        "$s.Dispose()"
    )
    env = os.environ.copy()
    env["VF_SAPI_OUT"] = tmp_wav
    env["VF_SAPI_TEXT"] = text
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=45,
            env=env,
            check=False,
        )
        if res.returncode != 0 or not os.path.isfile(tmp_wav) or os.path.getsize(tmp_wav) <= 0:
            raise RuntimeError(f"SAPI falhou: {(res.stderr or res.stdout or '')[:300]}")
        conv = subprocess.run(
            [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-i", tmp_wav, "-c:a", "libmp3lame", "-ar", "44100", "-ac", "2", "-b:a", "192k", output_mp3,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=45,
            check=False,
        )
        if conv.returncode != 0 or not os.path.isfile(output_mp3) or os.path.getsize(output_mp3) <= 0:
            raise RuntimeError(f"FFmpeg falhou ao converter WAV SAPI para MP3: {(conv.stderr or '')[:300]}")
    finally:
        if os.path.exists(tmp_wav):
            try:
                os.remove(tmp_wav)
            except OSError:
                pass


def _synthesize_single_scene(
    text: str,
    output_mp3: str,
    voice: str,
    rate: str,
) -> List[Dict[str, Any]]:
    import time

    fallback_voices = [voice]
    if voice != "pt-BR-FranciscaNeural":
        fallback_voices.append("pt-BR-FranciscaNeural")
    if voice != DEFAULT_VOICE:
        fallback_voices.append(DEFAULT_VOICE)

    last_err: Optional[Exception] = None
    for attempt in range(3):
        chosen_voice = fallback_voices[min(attempt, len(fallback_voices) - 1)]
        try:
            return asyncio.run(_synthesize_single_scene_async(text, output_mp3, chosen_voice, rate))
        except Exception as exc:
            last_err = exc
            if os.path.exists(output_mp3):
                try:
                    os.remove(output_mp3)
                except OSError:
                    pass
            time.sleep(0.8 * (attempt + 1))

    # Se edge-tts remoto falhar após 3 tentativas (ex.: close code 1006 / rate limit), usa SAPI local no Windows
    if os.name == "nt":
        try:
            _synthesize_windows_sapi_fallback(text, output_mp3)
            return []
        except Exception:
            pass

    assert last_err is not None
    raise last_err


def _fallback_word_timings(text: str, duration_sec: float) -> List[Dict[str, Any]]:
    words = [w for w in str(text or "").split() if w]
    if not words:
        return []
    total_chars = sum(max(1, len(w)) for w in words)
    cursor = 0.0
    result: List[Dict[str, Any]] = []
    for word in words:
        share = (max(1, len(word)) / total_chars) * duration_sec
        end = min(duration_sec, cursor + share)
        result.append(
            {
                "word": word,
                "start_sec": round(cursor, 4),
                "end_sec": round(max(cursor + 0.04, end), 4),
            }
        )
        cursor = end
    return result


def _group_words_into_captions(
    words: List[Dict[str, Any]],
    offset_sec: float,
    scene_duration: float,
    max_words_per_cue: int = 7,
) -> List[Dict[str, Any]]:
    if not words:
        return []

    shifted: List[Dict[str, Any]] = []
    for item in words:
        w_start = min(scene_duration, max(0.0, float(item["start_sec"])))
        w_end = min(scene_duration, max(w_start + 0.04, float(item["end_sec"])))
        shifted.append(
            {
                "word": str(item["word"]),
                "start_sec": round(offset_sec + w_start, 4),
                "end_sec": round(offset_sec + w_end, 4),
            }
        )

    cues: List[Dict[str, Any]] = []
    for idx in range(0, len(shifted), max_words_per_cue):
        chunk = shifted[idx:idx + max_words_per_cue]
        cues.append(
            {
                "text": " ".join(w["word"] for w in chunk),
                "start_sec": chunk[0]["start_sec"],
                "end_sec": chunk[-1]["end_sec"],
                "words": chunk,
            }
        )
    return cues


def concat_audio_files(ffmpeg: str, mp3_paths: List[str], output_mp3: str, timeout: int = 120) -> str:
    if not mp3_paths:
        raise ValueError("Nenhum arquivo de áudio para concatenar.")
    os.makedirs(os.path.dirname(output_mp3), exist_ok=True)
    if len(mp3_paths) == 1:
        cmd = [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            mp3_paths[0],
            "-c:a",
            "libmp3lame",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-b:a",
            "192k",
            output_mp3,
        ]
    else:
        cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
        for path in mp3_paths:
            cmd.extend(["-i", path])
        # Normaliza sample rate e canais de cada entrada (aceita mix de .wav 48kHz mono e .mp3 stereo)
        norm_filters = [
            f"[{i}:a:0]aresample=48000,aformat=channel_layouts=stereo[a{i}]"
            for i in range(len(mp3_paths))
        ]
        inputs = "".join(f"[a{i}]" for i in range(len(mp3_paths)))
        cmd.extend(
            [
                "-filter_complex",
                f"{';'.join(norm_filters)};{inputs}concat=n={len(mp3_paths)}:v=0:a=1[outa]",
                "-map",
                "[outa]",
                "-c:a",
                "libmp3lame",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-b:a",
                "192k",
                output_mp3,
            ]
        )

    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    if res.returncode != 0 or not os.path.isfile(output_mp3) or os.path.getsize(output_mp3) <= 0:
        detail = (res.stderr or res.stdout or "sem detalhes").strip()[-400:]
        raise RuntimeError(f"FFmpeg falhou ao concatenar trilha de narração: {detail}")
    return output_mp3


def synthesize_script_audio(
    scenes: List[Dict[str, Any]],
    work_dir: str,
    voice: str = DEFAULT_VOICE,
    rate: str = DEFAULT_RATE,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    channel: Optional[Dict[str, Any]] = None,
    voice_profile: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Gera áudio por cena via VoxCPM2 local ou edge-tts, mede duração real com ffprobe, concatena trilha e ajusta timestamps."""
    if not scenes:
        raise ValueError("Nenhuma cena fornecida para síntese TTS.")

    from core.video_factory.voice_cloner import (
        align_audio_captions,
        load_voice_profile,
        synthesize_cloned_voice,
    )

    ffmpeg, ffprobe = localizar_ferramentas()
    audio_dir = os.path.join(work_dir, "audio")
    os.makedirs(audio_dir, exist_ok=True)

    voice_clean = str(voice or DEFAULT_VOICE).strip() or DEFAULT_VOICE
    rate_clean = normalize_tts_rate(rate)

    resolved_profile: Dict[str, Any] = {}
    if voice_profile is not None:
        resolved_profile = dict(voice_profile)
    elif channel is not None:
        resolved_profile = load_voice_profile(channel)

    requested_provider = str(resolved_profile.get("provider") or "edge_tts").strip().lower()
    fallback_to_edge = bool(resolved_profile.get("fallback_to_edge", True))
    provider_used = requested_provider
    fallback_triggered = False

    scene_audios: List[str] = []
    scenes_timing: List[Dict[str, Any]] = []
    captions: List[Dict[str, Any]] = []
    global_offset = 0.0

    for idx, scene in enumerate(scenes, start=1):
        narration = str(scene.get("narration") or "").strip()
        if not narration:
            raise ValueError(f"Cena {idx} sem texto de narração para TTS.")

        raw_words: List[Dict[str, Any]] = []
        scene_audio_path = os.path.join(audio_dir, f"scene_{idx:02d}.mp3")

        if requested_provider in {"voxcpm2_http", "voxcpm2_cli"} and channel is not None and not fallback_triggered:
            scene_wav = os.path.join(audio_dir, f"scene_{idx:02d}.wav")
            try:
                synthesize_cloned_voice(
                    text=narration,
                    output_wav=scene_wav,
                    channel=channel,
                    profile=resolved_profile,
                )
                scene_audio_path = scene_wav
                duration_sec = probe_audio_duration(ffprobe, scene_audio_path)
                raw_words = align_audio_captions(scene_audio_path, narration, duration_sec)
            except Exception as clone_err:
                if not fallback_to_edge:
                    raise RuntimeError(
                        f"Falha na voz clonada ({requested_provider}) e fallback para Edge-TTS desativado: {clone_err}"
                    ) from clone_err
                fallback_triggered = True
                provider_used = "edge_tts"
                raw_words = _synthesize_single_scene(narration, scene_audio_path, voice_clean, rate_clean)
                duration_sec = probe_audio_duration(ffprobe, scene_audio_path)
        else:
            raw_words = _synthesize_single_scene(narration, scene_audio_path, voice_clean, rate_clean)
            duration_sec = probe_audio_duration(ffprobe, scene_audio_path)

        if not raw_words:
            raw_words = _fallback_word_timings(narration, duration_sec)

        scene_cues = _group_words_into_captions(raw_words, global_offset, duration_sec)
        if not scene_cues:
            scene_cues = [
                {
                    "text": narration,
                    "start_sec": round(global_offset, 4),
                    "end_sec": round(global_offset + duration_sec, 4),
                    "words": [],
                }
            ]
        captions.extend(scene_cues)

        scenes_timing.append(
            {
                "id": scene.get("id") or f"cena_{idx}",
                "audio_path": scene_audio_path,
                "start_sec": round(global_offset, 4),
                "duration_sec": round(duration_sec, 4),
                "end_sec": round(global_offset + duration_sec, 4),
            }
        )
        scene_audios.append(scene_audio_path)
        global_offset += duration_sec

        if progress_callback:
            progress_callback(idx, len(scenes))

    final_audio_path = os.path.join(work_dir, "narration_full.mp3")
    concat_audio_files(ffmpeg, scene_audios, final_audio_path)
    total_duration_sec = probe_audio_duration(ffprobe, final_audio_path)

    # Ajusta última cena se houver pequena diferença de mux MP3
    if scenes_timing and total_duration_sec > scenes_timing[-1]["start_sec"]:
        scenes_timing[-1]["end_sec"] = round(total_duration_sec, 4)
        scenes_timing[-1]["duration_sec"] = round(
            total_duration_sec - scenes_timing[-1]["start_sec"], 4
        )

    timestamps_path = os.path.join(work_dir, "timestamps.json")
    result = {
        "audio_path": final_audio_path,
        "voice": voice_clean,
        "rate": rate_clean,
        "voice_provider_requested": requested_provider,
        "voice_provider_used": provider_used,
        "voice_fallback_used": fallback_triggered,
        "total_duration_sec": round(max(total_duration_sec, global_offset), 4),
        "scenes_timing": scenes_timing,
        "captions": captions,
        "timestamps_path": timestamps_path,
    }
    with open(timestamps_path, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)

    return result


def mix_and_normalize_audio(
    narration_mp3: str,
    output_mp3: str,
    bgm_path: Optional[str] = None,
    duration_sec: Optional[float] = None,
    timeout: int = 180,
) -> Dict[str, Any]:
    """Mixagem profissional com BGM (-20dB + sidechain + fade-out 1.5s) e normalização -14 LUFS."""
    if not narration_mp3 or not os.path.isfile(narration_mp3):
        raise ValueError("Arquivo de narração não encontrado para mixagem.")

    ffmpeg, ffprobe = localizar_ferramentas()
    target_dur = float(duration_sec) if duration_sec and duration_sec > 0 else probe_audio_duration(ffprobe, narration_mp3)
    fade_dur = min(1.5, max(0.3, target_dur * 0.25))
    fade_start = max(0.0, target_dur - fade_dur)
    os.makedirs(os.path.dirname(output_mp3), exist_ok=True)

    has_bgm = bool(bgm_path and os.path.isfile(bgm_path) and os.path.getsize(bgm_path) > 0)

    if has_bgm:
        # 1) Tenta mixagem com sidechaincompress + volume -20dB + fade-out + loudnorm -14 LUFS
        filter_sidechain = (
            f"[0:a]aresample=48000,aformat=channel_layouts=stereo,asplit=2[voice][voice_sc];"
            f"[1:a]aresample=48000,aformat=channel_layouts=stereo,"
            f"atrim=0:{target_dur:.3f},asetpts=PTS-STARTPTS,volume=-20dB,"
            f"afade=t=out:st={fade_start:.3f}:d={fade_dur:.3f}[bgm_prep];"
            f"[bgm_prep][voice_sc]sidechaincompress=threshold=0.03:ratio=4:attack=20:release=250[bgm_duck];"
            f"[voice][bgm_duck]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
            f"loudnorm=I=-14:TP=-1.5:LRA=11[outa]"
        )
        # 2) Fallback seguro sem sidechaincompress (caso algum áudio extremo recuse)
        filter_fallback = (
            f"[0:a]aresample=48000,aformat=channel_layouts=stereo[voice];"
            f"[1:a]aresample=48000,aformat=channel_layouts=stereo,"
            f"atrim=0:{target_dur:.3f},asetpts=PTS-STARTPTS,volume=-20dB,"
            f"afade=t=out:st={fade_start:.3f}:d={fade_dur:.3f}[bgm_prep];"
            f"[voice][bgm_prep]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
            f"loudnorm=I=-14:TP=-1.5:LRA=11[outa]"
        )

        last_err = ""
        for flt in (filter_sidechain, filter_fallback):
            cmd = [
                ffmpeg,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                narration_mp3,
                "-stream_loop",
                "-1",
                "-i",
                str(bgm_path),
                "-filter_complex",
                flt,
                "-map",
                "[outa]",
                "-c:a",
                "libmp3lame",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-b:a",
                "192k",
                output_mp3,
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
            if res.returncode == 0 and os.path.isfile(output_mp3) and os.path.getsize(output_mp3) > 0:
                final_dur = probe_audio_duration(ffprobe, output_mp3)
                return {
                    "audio_path": output_mp3,
                    "bgm_used": os.path.basename(str(bgm_path)),
                    "normalized_lufs": -14,
                    "duration_sec": final_dur,
                }
            last_err = (res.stderr or res.stdout or "sem detalhes").strip()[-400:]
        raise RuntimeError(f"FFmpeg falhou ao mixar BGM com narração: {last_err}")

    # Sem BGM: normaliza apenas a narração para -14 LUFS
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        narration_mp3,
        "-af",
        "aresample=48000,loudnorm=I=-14:TP=-1.5:LRA=11",
        "-c:a",
        "libmp3lame",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-b:a",
        "192k",
        output_mp3,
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
    if res.returncode != 0 or not os.path.isfile(output_mp3) or os.path.getsize(output_mp3) <= 0:
        detail = (res.stderr or res.stdout or "sem detalhes").strip()[-400:]
        raise RuntimeError(f"FFmpeg falhou ao normalizar narração (-14 LUFS): {detail}")

    final_dur = probe_audio_duration(ffprobe, output_mp3)
    return {
        "audio_path": output_mp3,
        "bgm_used": "",
        "normalized_lufs": -14,
        "duration_sec": final_dur,
    }
