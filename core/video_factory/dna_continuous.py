"""DNA contínuo: transforma a telemetria de 100% dos quadros (e a leitura do modelo) em forma reutilizável.

Só entram números e rótulos de listas fechadas; nenhum texto livre do vídeo de referência é gravado.
"""

import math
import os
from typing import Any, Dict, List, Optional, Sequence

import cv2
import numpy as np

from core.video_factory.video_telemetry import MOTION_CLASSES, build_timeline, compact_telemetry

CONTINUOUS_DNA_KEYS = ("pacing_metrics", "camera_dna", "caption_dna", "audio_dna", "timeline_breakdown")

_ENUMS: Dict[str, Dict[str, tuple]] = {
    "camera_dna": {"signature_move": ("static", "slow_push", "zoom_punch", "pan_track", "handheld", "whip")},
    "caption_dna": {
        "presence": ("none", "partial", "always"),
        "reveal": ("word_by_word", "phrase", "full_line"),
        "emphasis": ("keyword_color", "scale_pop", "box_highlight", "clean"),
        "position": ("top", "center", "center_lower", "bottom_safe"),
    },
    "audio_dna": {
        "voice_energy": ("none", "calm", "conversational", "urgent"),
        "music_presence": ("none", "background", "dominant"),
        "sfx_density": ("none", "low", "medium", "high"),
    },
}


def continuous_prompt_schema() -> str:
    """Trecho de esquema JSON (somente listas fechadas) acrescentado ao pedido feito ao modelo."""
    blocks = [
        f'  "{block}": {{' + ", ".join(f'"{key}": "{" | ".join(vals)}"' for key, vals in fields.items()) + "}"
        for block, fields in _ENUMS.items()
    ]
    return ",\n".join(blocks) + ',\n  "speech_words_per_minute": 0'


def _pick_enums(block: str, votes: Sequence[Dict[str, Any]]) -> Dict[str, str]:
    """Valor mais votado entre as referências, aceitando apenas opções conhecidas."""
    out: Dict[str, str] = {}
    for key, allowed in _ENUMS[block].items():
        found = [
            str((v.get(block) or {}).get(key) or "").strip().lower()
            for v in votes
            if isinstance(v, dict) and isinstance(v.get(block), dict)
        ]
        found = [f for f in found if f in allowed]
        if found:
            out[key] = max(allowed, key=found.count)
    return out


def _mean(values: Sequence[Optional[float]], digits: int = 2) -> Optional[float]:
    valid = [float(v) for v in values if isinstance(v, (int, float))]
    return round(sum(valid) / len(valid), digits) if valid else None


def build_continuous_dna(telemetries: Sequence[Dict[str, Any]], model_reads: Sequence[Dict[str, Any]] = ()) -> Dict[str, Any]:
    """Consolida uma ou mais referências nos cinco blocos do DNA contínuo."""
    if not telemetries:
        return {}
    reads = [r for r in model_reads if isinstance(r, dict)]
    cuts = [t["cuts"] for t in telemetries]
    motion = [t["motion"] for t in telemetries]
    audio = [t["audio"] for t in telemetries if t["audio"].get("has_audio")]
    proportions = {c: _mean([m["proportions"][c] for m in motion], 3) for c in MOTION_CLASSES}
    wpm = _mean([t["audio"].get("wpm_mean") for t in telemetries], 1)
    if wpm is None:
        # Sem transcrição: usa a estimativa do modelo, descartando valores impossíveis
        guesses = [r.get("speech_words_per_minute") for r in reads]
        wpm = _mean([g for g in guesses if isinstance(g, (int, float)) and 40 <= g <= 320], 1)
    main = max(telemetries, key=lambda t: t["frames_analyzed"])
    spikes_per_min = [len(t["audio"]["energy_spikes_s"]) * 60.0 / max(1.0, t["duration_s"]) for t in telemetries if t["audio"].get("has_audio")]
    return {
        "pacing_metrics": {
            "frames_analyzed": sum(int(t["frames_analyzed"]) for t in telemetries),
            "avg_shot_len_s": _mean([c["avg_shot_len_s"] for c in cuts]),
            "max_static_shot_s": _mean([c["max_static_shot_s"] for c in cuts]),
            "hook_cuts_0_3s": _mean([c["hook_cuts_0_3s"] for c in cuts], 1),
            "cuts_per_minute": _mean([c["cuts_per_minute"] for c in cuts]),
        },
        "camera_dna": {
            "proportions": proportions,
            "dominant": max(MOTION_CLASSES, key=lambda c: proportions[c] or 0.0),
            "mean_energy": _mean([m["mean_energy"] for m in motion], 3),
            **_pick_enums("camera_dna", reads),
        },
        "caption_dna": _pick_enums("caption_dna", reads),
        "audio_dna": {
            "silence_ratio": _mean([a["silence_ratio"] for a in audio], 3),
            "max_silence_ms": _mean([a["max_silence_ms"] for a in audio], 0),
            "av_sync_ratio": _mean([a["av_sync_ratio"] for a in audio], 3),
            "energy_spikes_per_minute": _mean(spikes_per_min, 1),
            "wpm_mean": wpm,
            **_pick_enums("audio_dna", reads),
        },
        "timeline_breakdown": build_timeline(main),
    }


def continuous_directives(dna: Dict[str, Any]) -> List[str]:
    """Frases curtas de forma para o prompt do roteiro (vazio em DNAs antigos)."""
    parts: List[str] = []
    pm = dna.get("pacing_metrics") if isinstance(dna.get("pacing_metrics"), dict) else {}
    if pm.get("avg_shot_len_s") is not None:
        parts.append(
            f"Planos medidos={pm['avg_shot_len_s']}s em média, {pm.get('hook_cuts_0_3s') or 0} corte(s) nos 3s iniciais, "
            f"no máximo {pm.get('max_static_shot_s') or '—'}s sem movimento"
        )
    cam = dna.get("camera_dna") if isinstance(dna.get("camera_dna"), dict) else {}
    if isinstance(cam.get("proportions"), dict):
        mix = ", ".join(f"{k} {round(float(v) * 100)}%" for k, v in cam["proportions"].items() if v)
        parts.append(f"Mistura de câmera={mix or 'static 100%'}")
    cap = dna.get("caption_dna") if isinstance(dna.get("caption_dna"), dict) else {}
    if cap.get("reveal"):
        parts.append(f"Legenda surge={cap['reveal']}")
    aud = dna.get("audio_dna") if isinstance(dna.get("audio_dna"), dict) else {}
    if aud.get("wpm_mean"):
        parts.append(f"Narração={aud['wpm_mean']} palavras/min")
    if aud.get("max_silence_ms") is not None:
        parts.append(f"Silêncio máximo={int(aud['max_silence_ms'])}ms")
    if aud.get("voice_energy"):
        parts.append(f"Voz={aud['voice_energy']}")
    timeline = [s for s in (dna.get("timeline_breakdown") or ()) if isinstance(s, dict)]
    if len(timeline) >= 2:
        parts.append("Curva de energia=" + " > ".join(str(s.get("energy") or "medium") for s in timeline[:10]))
    return parts


def temporal_contact_sheets(video_path: str, out_dir: str, prefix: str, max_pages: int = 5) -> List[Dict[str, str]]:
    """Folhas de contato de 1 a 2 quadros por segundo, com o tempo escrito em cada quadro.

    Para modelos que só aceitam imagens. Vídeos longos são cobertos por inteiro com intervalo maior.
    """
    cols, rows = 6, 5
    cap = cv2.VideoCapture(video_path)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    duration = total / fps
    if duration <= 0:
        cap.release()
        return []
    rate = min(2.0 if duration <= 60 else 1.0, max_pages * cols * rows / duration)
    count = max(1, math.floor(duration * rate))
    wanted = {min(total - 1, int(round(i / rate * fps))): i / rate for i in range(count)}
    cells: List[np.ndarray] = []
    index = 0
    while len(cells) < len(wanted):
        if not cap.grab():
            break
        if index in wanted:
            ok, frame = cap.retrieve()
            if ok:
                h, w = frame.shape[:2]
                cell_w, cell_h = (160, 284) if h > w else (240, 135)
                cell = cv2.resize(frame, (cell_w, cell_h), interpolation=cv2.INTER_AREA)
                label = f"{wanted[index]:.1f}s"
                cv2.rectangle(cell, (0, 0), (12 + 9 * len(label), 20), (0, 0, 0), -1)
                cv2.putText(cell, label, (5, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
                cells.append(cell)
        index += 1
    cap.release()
    sheets: List[Dict[str, str]] = []
    per_page = cols * rows
    for page in range(math.ceil(len(cells) / per_page)):
        chunk = cells[page * per_page:(page + 1) * per_page]
        chunk += [np.zeros_like(chunk[0])] * (-len(chunk) % cols)
        grid = np.vstack([np.hstack(chunk[i:i + cols]) for i in range(0, len(chunk), cols)])
        path = os.path.join(out_dir, f"{prefix}_{page + 1:02d}.png")
        ok, encoded = cv2.imencode(".png", grid)
        if ok:
            encoded.tofile(path)
            sheets.append({"label": f"Folha temporal {page + 1} ({rate:.2f} quadro(s)/s, tempo escrito em cada quadro)", "path": path})
    return sheets


def prompt_telemetry(telemetries: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Telemetria enxuta e sem nome de arquivo, para acompanhar as imagens ou o vídeo no pedido ao modelo."""
    rows = [compact_telemetry(t, max_cuts=25) for t in telemetries]
    for row in rows:
        row.pop("file", None)
    return rows
