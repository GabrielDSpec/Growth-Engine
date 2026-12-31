import asyncio
import difflib
import json
import os
import re
import subprocess
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.media_tools import localizar_ferramentas

DEFAULT_VOICE = "pt-BR-AntonioNeural"
DEFAULT_RATE = "+8%"
LEAD_IN_SILENCE_SEC = 0.22
SCENE_GAP_SILENCE_SEC = 0.18
SCENE_FADE_SEC = 0.015
_RATE_RE = re.compile(r"^[+-]\d+%$")
_LOUDNORM_JSON_RE = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}", re.DOTALL)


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


_STRONG_PUNCT = ".!?…;:"
_PUNCT_TAIL = re.compile(r"[.!?…;:,]+[\"'”’)\]]*$")
_CLOSERS = "\"'”’)]"
PAUSE_GAP_SEC = 0.35
# Palavras que pedem a seguinte: a legenda não termina nelas.
_CONNECTORS = frozenset("o a os as um uma de do da dos das em no na nos nas para por com sem e ou que mas se ao aos à às".split())
# O ponto da abreviação não fecha frase, e a legenda não termina nela ("Sr." / "Silva").
_ABBREVIATIONS = frozenset("sr. sra. srta. dr. dra. prof. profa. av. n. pça. tel. vs. ex.".split())


def _match_key(token: str) -> str:
    return "".join(c for c in token.lower() if c.isalnum())


def _punctuate_words(words: List[Dict[str, Any]], narration: str) -> List[str]:
    """Devolve cada palavra alinhada com a pontuação que ela tem na narração (o TTS costuma perdê-la)."""
    texts = [str(w["word"]).strip() for w in words]
    tokens: List[str] = []
    tails: List[str] = []
    for part in str(narration or "").split():
        tail = _PUNCT_TAIL.search(part)
        if _match_key(part):
            tokens.append(_match_key(part))
            tails.append(tail.group(0) if tail else "")
        elif tail and tails:
            # Pontuação solta ("palavra ..."): pertence à palavra anterior.
            tails[-1] += tail.group(0)
    if not tokens:
        return texts
    matcher = difflib.SequenceMatcher(None, [_match_key(t) for t in texts], tokens, autojunk=False)
    # Transcrição que mal lembra o roteiro: um ponto no lugar errado partiria a legenda no meio.
    if matcher.ratio() < 0.5:
        return texts
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            pairs = [(i1 + k, tails[j1 + k]) for k in range(i2 - i1)]
        elif tag == "replace":
            # Número falado por extenso, palavra quebrada: vale a pontuação do fim do trecho.
            pairs = [(i2 - 1, tails[j2 - 1])]
        else:
            continue
        for index, tail in pairs:
            if tail and not _PUNCT_TAIL.search(texts[index]):
                texts[index] += tail
    return texts


def _ends_with(word: str, marks: str) -> bool:
    bare = word.rstrip(_CLOSERS)
    if bare.lower() in _ABBREVIATIONS:
        return False
    return bool(bare) and bare[-1] in marks


def _split_clause(words: List[Dict[str, Any]], max_words: int) -> List[List[Dict[str, Any]]]:
    """Parte um trecho sem pontuação em pedaços parelhos, sem terminar nenhum em artigo ou preposição."""
    total = len(words)
    best: List[Tuple[Tuple[int, int, int], int]] = [((0, 0, 0), 0)] * (total + 1)
    for start in range(total - 1, -1, -1):
        options = []
        # Do maior para o menor: no empate, o pedaço da frente é o mais longo (3 + 2).
        for size in range(min(max_words, total - start), 0, -1):
            end = start + size
            bad, cues, squares = best[end][0]
            dangling = end < total and words[end - 1]["word"].lower() in _CONNECTORS | _ABBREVIATIONS | {"r$"}
            options.append(((bad + dangling, cues + 1, squares + size * size), size))
        best[start] = min(options, key=lambda option: option[0])
    chunks, start = [], 0
    while start < total:
        size = best[start][1]
        chunks.append(words[start:start + size])
        start += size
    return chunks


def _clauses(words: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """Quebra obrigatória depois de ponto e afins; quebra suave em vírgula ou pausa quando já há o que ler."""
    clauses: List[List[Dict[str, Any]]] = []
    current: List[Dict[str, Any]] = []
    for index, item in enumerate(words):
        current.append(item)
        following = words[index + 1] if index + 1 < len(words) else None
        word = item["word"]
        readable = len(current) >= 2 or len(" ".join(w["word"] for w in current)) >= 10
        cut = following is None or _ends_with(word, _STRONG_PUNCT)
        if not cut and readable:
            paused = following["start_sec"] - item["end_sec"] >= PAUSE_GAP_SEC - 1e-6
            # A pausa não separa o artigo do nome nem deixa uma palavra sozinha antes do ponto.
            orphan = _ends_with(following["word"], _STRONG_PUNCT + ",")
            cut = _ends_with(word, ",") or (paused and word.lower() not in _CONNECTORS and not orphan)
        if cut:
            clauses.append(current)
            current = []
    return clauses


def _group_words_into_captions(
    words: List[Dict[str, Any]],
    offset_sec: float,
    scene_duration: float,
    max_words_per_cue: int = 7,
    narration: str = "",
) -> List[Dict[str, Any]]:
    if not words:
        return []

    shifted: List[Dict[str, Any]] = []
    for item, text in zip(words, _punctuate_words(words, narration)):
        w_start = min(scene_duration, max(0.0, float(item["start_sec"])))
        w_end = min(scene_duration, max(w_start + 0.04, float(item["end_sec"])))
        shifted.append(
            {
                "word": text,
                "start_sec": round(offset_sec + w_start, 4),
                "end_sec": round(offset_sec + w_end, 4),
            }
        )

    cues: List[Dict[str, Any]] = []
    for chunk in (part for clause in _clauses(shifted) for part in _split_clause(clause, max(1, max_words_per_cue))):
        cues.append(
            {
                "text": " ".join(w["word"] for w in chunk),
                "start_sec": chunk[0]["start_sec"],
                "end_sec": chunk[-1]["end_sec"],
                "words": chunk,
            }
        )
    return cues


def _audio_codec_args_for_path(output_path: str) -> List[str]:
    ext = os.path.splitext(output_path)[1].lower()
    if ext == ".wav":
        return ["-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2"]
    return ["-c:a", "libmp3lame", "-ar", "48000", "-ac", "2", "-b:a", "192k"]


def _measure_loudnorm_stats(
    ffmpeg: str,
    input_path: str,
    pre_filter: str = "",
    target_i: float = -14.0,
    target_tp: float = -1.5,
    target_lra: float = 11.0,
    timeout: int = 60,
) -> Optional[Dict[str, str]]:
    """Passo 1 do loudnorm EBU R128: mede loudness exato sem distorcer o início nem bombear volume."""
    chain = (
        f"{pre_filter}," if pre_filter else ""
    ) + f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}:print_format=json"
    res = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", input_path, "-af", chain, "-f", "null", "-"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    match = _LOUDNORM_JSON_RE.search(res.stderr or "")
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
    except ValueError:
        return None
    required = ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")
    for k in required:
        val = str(parsed.get(k, "")).strip()
        if not val or "inf" in val.lower() or "nan" in val.lower():
            return None
    return {k: str(parsed[k]).strip() for k in required}


def _normalize_scene_broadcast_wav(
    ffmpeg: str,
    input_path: str,
    output_wav: str,
    target_i: float = -16.0,
    timeout: int = 60,
) -> bool:
    """Nivela uma cena individual para -16 LUFS (2-pass linear) + EQ 80Hz + compressor vocal suave + micro-fade 15ms."""
    pre_chain = (
        "aresample=48000,aformat=channel_layouts=stereo,"
        "highpass=f=80,"
        "acompressor=threshold=-20dB:ratio=2.4:attack=15:release=180:makeup=2"
    )
    stats = _measure_loudnorm_stats(
        ffmpeg,
        input_path,
        pre_filter=pre_chain,
        target_i=target_i,
        target_tp=-1.5,
        target_lra=9.0,
        timeout=timeout,
    )
    if stats:
        ln_filter = (
            f"loudnorm=I={target_i}:TP=-1.5:LRA=9:"
            f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
            f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
            f"offset={stats['target_offset']}:linear=true:print_format=summary"
        )
    else:
        ln_filter = "alimiter=limit=0.92"

    dur = 0.0
    try:
        _, ffprobe = localizar_ferramentas()
        dur = probe_audio_duration(ffprobe, input_path)
    except Exception:
        dur = 0.0
    fade_chain = f"afade=t=in:st=0:d={SCENE_FADE_SEC:.3f}"
    if dur > SCENE_FADE_SEC * 4:
        fade_chain += f",afade=t=out:st={max(0.0, dur - SCENE_FADE_SEC):.3f}:d={SCENE_FADE_SEC:.3f}"

    full_chain = f"{pre_chain},{ln_filter},{fade_chain}"
    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        input_path,
        "-af",
        full_chain,
        "-c:a",
        "pcm_s16le",
        "-ar",
        "48000",
        "-ac",
        "2",
        output_wav,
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
    return res.returncode == 0 and os.path.isfile(output_wav) and os.path.getsize(output_wav) > 44


def concat_audio_files(
    ffmpeg: str,
    mp3_paths: List[str],
    output_mp3: str,
    timeout: int = 120,
    lead_in_sec: float = LEAD_IN_SILENCE_SEC,
    gap_sec: float = SCENE_GAP_SILENCE_SEC,
    per_scene_level: bool = True,
) -> str:
    """Concatena cenas com nivelamento individual (-16 LUFS linear), lead-in de 220ms (evita corte na 1ª sílaba) e pausa natural de 180ms."""
    if not mp3_paths:
        raise ValueError("Nenhum arquivo de áudio para concatenar.")
    os.makedirs(os.path.dirname(output_mp3), exist_ok=True)

    leveled_dir = os.path.join(os.path.dirname(output_mp3), "_leveled_scenes")
    leveled_paths: List[str] = []
    if per_scene_level:
        os.makedirs(leveled_dir, exist_ok=True)
        for idx, src in enumerate(mp3_paths):
            dst = os.path.join(leveled_dir, f"lvl_{idx + 1:02d}.wav")
            if _normalize_scene_broadcast_wav(ffmpeg, src, dst, target_i=-16.0):
                leveled_paths.append(dst)
            else:
                leveled_paths.append(src)
    else:
        leveled_paths = list(mp3_paths)

    codec_args = _audio_codec_args_for_path(output_mp3)
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
    for path in leveled_paths:
        cmd.extend(["-i", path])

    filter_parts: List[str] = []
    concat_inputs: List[str] = []

    if lead_in_sec > 0.005:
        filter_parts.append(
            f"anullsrc=r=48000:cl=stereo:d={lead_in_sec:.3f}[leadin]"
        )
        concat_inputs.append("[leadin]")

    for i in range(len(leveled_paths)):
        filter_parts.append(f"[{i}:a:0]aresample=48000,aformat=channel_layouts=stereo[a{i}]")
        concat_inputs.append(f"[a{i}]")
        if gap_sec > 0.005 and i < len(leveled_paths) - 1:
            filter_parts.append(f"anullsrc=r=48000:cl=stereo:d={gap_sec:.3f}[gap{i}]")
            concat_inputs.append(f"[gap{i}]")

    n_seg = len(concat_inputs)
    filter_complex = f"{';'.join(filter_parts)};{''.join(concat_inputs)}concat=n={n_seg}:v=0:a=1[outa]"
    cmd.extend(["-filter_complex", filter_complex, "-map", "[outa]", *codec_args, output_mp3])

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


def is_scene_audio_sane(narration: str, duration_sec: float, audio_path: str) -> Tuple[bool, str]:
    """Guarda anti-alucinação de áudio TTS: bloqueia silêncio/vazio ou duração absurda em loop."""
    if not audio_path or not os.path.isfile(audio_path) or os.path.getsize(audio_path) <= 0:
        return False, "Arquivo de áudio vazio ou inexistente."
    dur = float(duration_sec or 0.0)
    if dur < 0.3:
        return False, f"Áudio curto demais ({dur:.2f}s < 0.30s)."
    words = [w for w in str(narration or "").split() if w]
    word_count = max(1, len(words))
    # Teto generoso para fala natural PT-BR (~2.4 palavras/s): bloqueia ruído/loop infinito
    max_sane_dur = max(4.5, word_count * 1.15 + 3.5)
    if dur > max_sane_dur:
        return False, (
            f"Duração anômala detectada para {word_count} palavra(s): {dur:.1f}s "
            f"(máximo esperado {max_sane_dur:.1f}s)."
        )
    if word_count >= 12 and dur < 1.0:
        return False, f"Áudio truncado ({dur:.2f}s para {word_count} palavras)."
    return True, ""


def synthesize_script_audio(
    scenes: List[Dict[str, Any]],
    work_dir: str,
    voice: str = DEFAULT_VOICE,
    rate: str = DEFAULT_RATE,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    channel: Optional[Dict[str, Any]] = None,
    voice_profile: Optional[Dict[str, Any]] = None,
    checkpoint_dir: Optional[str] = None,
    voice_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Gera áudio por cena com checkpoint granular + guarda anti-alucinação de duração + timestamps."""
    if not scenes:
        raise ValueError("Nenhuma cena fornecida para síntese TTS.")

    from core.video_factory.checkpoints import (
        compute_scene_hash,
        load_checkpoint,
        save_checkpoint,
    )
    from core.video_factory.voice_cloner import (
        align_audio_captions,
        get_saved_voice,
        load_voice_profile,
        synthesize_cloned_voice,
    )

    ffmpeg, ffprobe = localizar_ferramentas()
    audio_dir = os.path.join(work_dir, "audio")
    os.makedirs(audio_dir, exist_ok=True)

    voice_clean = str(voice or DEFAULT_VOICE).strip() or DEFAULT_VOICE
    rate_clean = normalize_tts_rate(rate)

    resolved_profile: Dict[str, Any] = {}
    if voice_id:
        saved_v = get_saved_voice(voice_id)
        if not saved_v:
            raise LookupError(f"Voz '{voice_id}' não encontrada na Biblioteca Global.")
        resolved_profile = dict(saved_v)
        resolved_profile["voice_id"] = saved_v["id"]
    elif voice_profile is not None:
        resolved_profile = dict(voice_profile)
    elif channel is not None:
        resolved_profile = load_voice_profile(channel)

    effective_voice_id = str(voice_id or resolved_profile.get("voice_id") or "").strip()
    requested_provider = str(resolved_profile.get("provider") or "edge_tts").strip().lower()
    fallback_to_edge = bool(resolved_profile.get("fallback_to_edge", True))
    provider_used = requested_provider
    fallback_triggered = False

    voice_cfg_for_hash = {
        "voice_id": effective_voice_id,
        "voice": voice_clean,
        "rate": rate_clean,
        "ref_text": resolved_profile.get("ref_text", ""),
        "style_prompt": resolved_profile.get("style_prompt", ""),
        "lora_path": resolved_profile.get("lora_path", ""),
        "cfg_value": resolved_profile.get("cfg_value"),
        "inference_steps": resolved_profile.get("inference_steps"),
    }

    cp_dir = checkpoint_dir or work_dir
    cp_data = load_checkpoint(cp_dir) if checkpoint_dir else None

    scene_audios: List[str] = []
    scene_hashes: List[str] = []
    reused_scenes: List[int] = []
    audio_warnings: List[str] = []
    scenes_timing: List[Dict[str, Any]] = []
    captions: List[Dict[str, Any]] = []
    global_offset = LEAD_IN_SILENCE_SEC

    for idx_zero, scene in enumerate(scenes):
        idx = idx_zero + 1
        scene_key = str(idx_zero)
        narration = str(scene.get("narration") or "").strip()
        if not narration:
            raise ValueError(f"Cena {idx} sem texto de narração para TTS.")

        scene_hash = compute_scene_hash(narration, requested_provider, voice_cfg_for_hash)
        scene_hashes.append(scene_hash)

        # 1. Reaproveitamento via checkpoint se a cena já foi sintetizada com o mesmo hash
        cached = (cp_data.get("tts_scenes") or {}).get(scene_key) if cp_data else None
        if (
            isinstance(cached, dict)
            and cached.get("status") == "done"
            and cached.get("text_hash") == scene_hash
            and cached.get("audio_path")
            and os.path.isfile(cached["audio_path"])
            and os.path.getsize(cached["audio_path"]) > 0
        ):
            scene_audio_path = cached["audio_path"]
            duration_sec = float(cached.get("duration_sec") or probe_audio_duration(ffprobe, scene_audio_path))
            raw_words = cached.get("words") or _fallback_word_timings(narration, duration_sec)
            reused_scenes.append(idx_zero)
            if cached.get("provider_used"):
                provider_used = str(cached["provider_used"])
        else:
            # 2. Síntese com até 2 retries + guarda anti-alucinação de duração
            max_scene_attempts = 3
            scene_retries = 0
            scene_warns: List[str] = []
            last_scene_err: Optional[Exception] = None
            scene_audio_path = os.path.join(audio_dir, f"scene_{idx:02d}.mp3")
            duration_sec = 0.0
            raw_words = []
            scene_provider = requested_provider

            for attempt in range(max_scene_attempts):
                scene_retries = attempt
                try:
                    use_clone = (
                        requested_provider in {"voxcpm2_http", "voxcpm2_cli"}
                        and (channel is not None or bool(effective_voice_id))
                        and not fallback_triggered
                    )
                    if use_clone:
                        scene_wav = os.path.join(audio_dir, f"scene_{idx:02d}.wav")
                        try:
                            synthesize_cloned_voice(
                                text=narration,
                                output_wav=scene_wav,
                                channel=channel,
                                profile=resolved_profile,
                                voice_id=effective_voice_id or None,
                            )
                            scene_audio_path = scene_wav
                            scene_provider = requested_provider
                            duration_sec = probe_audio_duration(ffprobe, scene_audio_path)
                            raw_words = align_audio_captions(scene_audio_path, narration, duration_sec)
                        except Exception as clone_err:
                            if not fallback_to_edge:
                                raise RuntimeError(
                                    f"Falha na voz clonada ({requested_provider}) e fallback para Edge-TTS desativado: {clone_err}"
                                ) from clone_err
                            fallback_triggered = True
                            provider_used = "edge_tts"
                            scene_provider = "edge_tts"
                            scene_audio_path = os.path.join(audio_dir, f"scene_{idx:02d}.mp3")
                            raw_words = _synthesize_single_scene(narration, scene_audio_path, voice_clean, rate_clean)
                            duration_sec = probe_audio_duration(ffprobe, scene_audio_path)
                    else:
                        scene_provider = "edge_tts"
                        scene_audio_path = os.path.join(audio_dir, f"scene_{idx:02d}.mp3")
                        raw_words = _synthesize_single_scene(narration, scene_audio_path, voice_clean, rate_clean)
                        duration_sec = probe_audio_duration(ffprobe, scene_audio_path)

                    sane, sane_reason = is_scene_audio_sane(narration, duration_sec, scene_audio_path)
                    if not sane:
                        scene_warns.append(f"Tentativa {attempt + 1}: {sane_reason}")
                        if attempt < max_scene_attempts - 1:
                            # Se clonagem local alucinou 2x seguidas e fallback estiver ativo, usa Edge-TTS na última tentativa
                            if attempt == max_scene_attempts - 2 and use_clone and fallback_to_edge:
                                fallback_triggered = True
                                provider_used = "edge_tts"
                            continue
                        raise RuntimeError(f"Áudio anômalo persistente na cena {idx}: {sane_reason}")

                    last_scene_err = None
                    break
                except Exception as exc:
                    last_scene_err = exc
                    scene_warns.append(f"Tentativa {attempt + 1}: {exc}")
                    # Se não há fallback para clone offline, falha imediatamente sem retries inúteis
                    if "fallback para Edge-TTS desativado" in str(exc):
                        break
                    if attempt >= max_scene_attempts - 1:
                        break

            if last_scene_err is not None:
                if cp_data is not None:
                    cp_data.setdefault("tts_scenes", {})[scene_key] = {
                        "text_hash": scene_hash,
                        "audio_path": "",
                        "duration_sec": 0.0,
                        "provider_used": scene_provider,
                        "status": "error",
                        "retries": scene_retries,
                        "warnings": scene_warns,
                        "error": str(last_scene_err),
                    }
                    save_checkpoint(cp_dir, cp_data)
                raise last_scene_err

            if not raw_words:
                raw_words = _fallback_word_timings(narration, duration_sec)
            audio_warnings.extend(scene_warns)

            if cp_data is not None:
                cp_data.setdefault("tts_scenes", {})[scene_key] = {
                    "text_hash": scene_hash,
                    "audio_path": scene_audio_path,
                    "duration_sec": round(duration_sec, 4),
                    "words": raw_words,
                    "provider_used": scene_provider,
                    "status": "done",
                    "retries": scene_retries,
                    "warnings": scene_warns,
                }
                save_checkpoint(cp_dir, cp_data)

        scene_cues = _group_words_into_captions(raw_words, global_offset, duration_sec, narration=narration)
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
        global_offset += duration_sec + (SCENE_GAP_SILENCE_SEC if idx < len(scenes) else 0.0)

        if progress_callback:
            progress_callback(idx, len(scenes))

    final_audio_path = os.path.join(work_dir, "narration_full.wav")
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
        "reused_scenes": reused_scenes,
        "scene_hashes": scene_hashes,
        "audio_warnings": audio_warnings,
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
    codec_args = _audio_codec_args_for_path(output_mp3)

    if has_bgm:
        pre_mix_wav = os.path.join(os.path.dirname(output_mp3), "_premix_bgm.wav")
        filter_sidechain = (
            f"[0:a]aresample=48000,aformat=channel_layouts=stereo,asplit=2[voice][voice_sc];"
            f"[1:a]aresample=48000,aformat=channel_layouts=stereo,"
            f"atrim=0:{target_dur:.3f},asetpts=PTS-STARTPTS,volume=-20dB,"
            f"afade=t=out:st={fade_start:.3f}:d={fade_dur:.3f}[bgm_prep];"
            f"[bgm_prep][voice_sc]sidechaincompress=threshold=0.03:ratio=4:attack=20:release=250[bgm_duck];"
            f"[voice][bgm_duck]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[outa]"
        )
        filter_fallback = (
            f"[0:a]aresample=48000,aformat=channel_layouts=stereo[voice];"
            f"[1:a]aresample=48000,aformat=channel_layouts=stereo,"
            f"atrim=0:{target_dur:.3f},asetpts=PTS-STARTPTS,volume=-20dB,"
            f"afade=t=out:st={fade_start:.3f}:d={fade_dur:.3f}[bgm_prep];"
            f"[voice][bgm_prep]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[outa]"
        )

        last_err = ""
        mixed_ok = False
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
                "pcm_s16le",
                "-ar",
                "48000",
                "-ac",
                "2",
                pre_mix_wav,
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
            if res.returncode == 0 and os.path.isfile(pre_mix_wav) and os.path.getsize(pre_mix_wav) > 0:
                mixed_ok = True
                break
            last_err = (res.stderr or res.stdout or "sem detalhes").strip()[-400:]
        if not mixed_ok:
            raise RuntimeError(f"FFmpeg falhou ao mixar BGM com narração: {last_err}")

        stats = _measure_loudnorm_stats(ffmpeg, pre_mix_wav, target_i=-14.0, target_tp=-1.5, target_lra=11.0, timeout=timeout)
        if stats:
            ln_chain = (
                f"aresample=48000,loudnorm=I=-14:TP=-1.5:LRA=11:"
                f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
                f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
                f"offset={stats['target_offset']}:linear=true:print_format=summary"
            )
        else:
            ln_chain = "aresample=48000,loudnorm=I=-14:TP=-1.5:LRA=11"
        res_fin = subprocess.run(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", pre_mix_wav, "-af", ln_chain, *codec_args, output_mp3],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        try:
            os.remove(pre_mix_wav)
        except OSError:
            pass
        if res_fin.returncode != 0 or not os.path.isfile(output_mp3) or os.path.getsize(output_mp3) <= 0:
            detail = (res_fin.stderr or res_fin.stdout or "sem detalhes").strip()[-400:]
            raise RuntimeError(f"FFmpeg falhou ao masterizar mix com BGM (-14 LUFS): {detail}")
        final_dur = probe_audio_duration(ffprobe, output_mp3)
        return {
            "audio_path": output_mp3,
            "bgm_used": os.path.basename(str(bgm_path)),
            "normalized_lufs": -14,
            "duration_sec": final_dur,
        }

    # Sem BGM: normalização 2-pass linear (-14 LUFS) — zero corte inicial e zero bombeamento de volume
    stats = _measure_loudnorm_stats(ffmpeg, narration_mp3, target_i=-14.0, target_tp=-1.5, target_lra=11.0, timeout=timeout)
    if stats:
        ln_chain = (
            f"aresample=48000,loudnorm=I=-14:TP=-1.5:LRA=11:"
            f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
            f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
            f"offset={stats['target_offset']}:linear=true:print_format=summary"
        )
    else:
        ln_chain = "aresample=48000,loudnorm=I=-14:TP=-1.5:LRA=11"

    cmd = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        narration_mp3,
        "-af",
        ln_chain,
        *codec_args,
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
