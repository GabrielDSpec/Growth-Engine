"""Telemetria determinística de vídeo: lê 100% dos quadros e todo o áudio de um `.mp4`, sem IA.

Mede cortes e ritmo, movimento de câmera (fluxo óptico), defeitos (tela preta, congelamento, repetição
em ciclo, sujeito cortado na borda) e áudio (silêncio, picos e sincronia corte/pico).
"""

import os
import subprocess
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

from core.media_tools import localizar_ferramentas

TELEMETRY_VERSION = "1.0"
ANALYSIS_WIDTH = 320
FLOW_WIDTH = 160
THUMB_WIDTH = 48

BLACK_MEAN_MAX = 14.0
BLACK_P99_MAX = 40.0
FROZEN_MIN_SEC = 1.0
CUT_MIN_DIFF = 16.0
CUT_MIN_GAP_SEC = 0.12
MOTION_CLASSES = ("static", "zoom_punch", "pan_track", "fast_motion")

AUDIO_RATE = 16000
AUDIO_HOP = 320  # 20 ms
SILENCE_DBFS = -45.0
AV_SYNC_TOLERANCE_SEC = 0.12


# ---------------------------------------------------------------------------
# Leitura dos quadros
# ---------------------------------------------------------------------------


def _flow_model(flow: np.ndarray) -> Tuple[float, float, float, np.ndarray]:
    """Ajusta translação + escala ao campo de fluxo; devolve `(tx, ty, escala, resíduo por ponto)`."""
    h, w = flow.shape[:2]
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    xs -= (w - 1) / 2.0
    ys -= (h - 1) / 2.0
    fx, fy = flow[..., 0], flow[..., 1]
    weight = np.ones((h, w), np.float32)
    tx = ty = scale = 0.0
    resid = np.hypot(fx, fy)
    # Mínimos quadrados reponderados: objetos em movimento não contaminam a estimativa da câmera
    for _ in range(3):
        total = float(weight.sum()) or 1.0
        mx, my = float((weight * xs).sum()) / total, float((weight * ys).sum()) / total
        mfx, mfy = float((weight * fx).sum()) / total, float((weight * fy).sum()) / total
        dx, dy = xs - mx, ys - my
        denom = float((weight * (dx * dx + dy * dy)).sum()) or 1.0
        scale = float((weight * (dx * (fx - mfx) + dy * (fy - mfy))).sum()) / denom
        tx, ty = mfx - scale * mx, mfy - scale * my
        resid = np.hypot(fx - tx - scale * xs, fy - ty - scale * ys)
        weight = 1.0 / (1.0 + (resid / 0.35) ** 2)
    return tx, ty, scale, resid


def _classify_motion(tx: float, ty: float, scale: float, mean_mag: float, half_diag: float, width: int) -> str:
    """Classe de movimento do par de quadros, com limiares proporcionais à largura do quadro."""
    unit = width / 160.0
    zoom = abs(scale) * half_diag * 0.5
    pan = float(np.hypot(tx, ty))
    if mean_mag > 7.0 * unit:
        return "fast_motion"
    if zoom > 0.12 * unit and zoom >= pan:
        return "zoom_punch"
    if pan > 0.12 * unit:
        return "pan_track"
    return "static"


def _read_frames(path: str) -> Dict[str, Any]:
    """Decodifica todos os quadros uma única vez e guarda só medidas e miniaturas."""
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise RuntimeError(f"Não foi possível abrir o vídeo para telemetria: {os.path.basename(path)}")
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    fps = fps if 1.0 <= fps <= 240.0 else 30.0
    src_w, src_h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    thumbs: List[np.ndarray] = []
    diffs, changed, held, black, flows = [0.0], [1.0], [1.0], [], [None]
    edge_ratio: List[float] = [0.0]
    prev = prev_flow = anchor = None
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            h, w = frame.shape[:2]
            if w > ANALYSIS_WIDTH:
                frame = cv2.resize(frame, (ANALYSIS_WIDTH, max(2, round(h * ANALYSIS_WIDTH / w))), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            gh, gw = gray.shape
            small = cv2.resize(gray, (FLOW_WIDTH, max(2, round(gh * FLOW_WIDTH / gw))), interpolation=cv2.INTER_AREA)
            thumbs.append(cv2.resize(gray, (THUMB_WIDTH, max(2, round(gh * THUMB_WIDTH / gw))), interpolation=cv2.INTER_AREA))
            black.append(float(gray.mean()) < BLACK_MEAN_MAX and float(np.percentile(gray, 99)) < BLACK_P99_MAX)
            if prev is None:
                anchor = gray
            else:
                delta = cv2.absdiff(gray, prev)
                diffs.append(float(delta.mean()))
                changed.append(float((delta > 12).mean()))
                # Comparação com o início do trecho parado: um zoom lentíssimo não é congelamento
                drift = float((cv2.absdiff(gray, anchor) > 12).mean())
                held.append(drift)
                if changed[-1] >= 0.0005 or drift >= 0.002:
                    anchor = gray
                flow = cv2.calcOpticalFlowFarneback(prev_flow, small, None, 0.5, 3, 13, 2, 5, 1.1, 0)
                tx, ty, scale, resid = _flow_model(flow)
                mean_mag = float(np.hypot(flow[..., 0], flow[..., 1]).mean())
                fh, fw = small.shape
                flows.append((_classify_motion(tx, ty, scale, mean_mag, float(np.hypot(fw, fh)) / 2.0, fw), mean_mag))
                moving = np.where(resid > 0.6, resid, 0.0)
                mass = float(moving.sum())
                border = max(2, round(fw * 0.04))
                sides = float(moving[:, :border].sum() + moving[:, -border:].sum())
                edge_ratio.append(sides / mass if mass > 0.002 * fw * fh else 0.0)
            prev, prev_flow = gray, small
    finally:
        cap.release()
    if not thumbs:
        raise RuntimeError(f"Nenhum quadro decodificado em {os.path.basename(path)}.")
    return {
        "fps": fps, "width": src_w, "height": src_h, "thumbs": np.stack(thumbs), "diffs": np.array(diffs),
        "changed": np.array(changed), "held": np.array(held), "black": np.array(black), "flows": flows,
        "edge_ratio": np.array(edge_ratio),
    }


# ---------------------------------------------------------------------------
# Cortes, movimento e defeitos
# ---------------------------------------------------------------------------


def _detect_cuts(thumbs: np.ndarray, diffs: np.ndarray, fps: float) -> List[int]:
    """Quadros em que começa um novo plano (ignora clarões de 1 a 3 quadros que voltam à mesma imagem)."""
    n = len(diffs)
    flat = thumbs.reshape(n, -1).astype(np.float32)
    min_gap = max(1, round(CUT_MIN_GAP_SEC * fps))
    cuts: List[int] = []
    for i in range(1, n):
        if diffs[i] < CUT_MIN_DIFF:
            continue
        around = np.concatenate([diffs[max(1, i - 8):i], diffs[i + 1:i + 9]])
        if around.size and diffs[i] < 3.0 * float(np.median(around)) + 4.0:
            continue
        flash = any(
            i + k < n and float(np.abs(flat[i + k] - flat[i - 1]).mean()) < 0.35 * float(np.abs(flat[i] - flat[i - 1]).mean())
            for k in range(1, 4)
        )
        # O retorno do clarão também é um salto: compara o quadro atual com o que havia antes dele
        back = any(
            i - k >= 0 and float(np.abs(flat[i] - flat[i - k]).mean()) < 0.35 * float(np.abs(flat[i] - flat[i - 1]).mean())
            for k in range(2, 5)
        )
        if flash or back:
            continue
        if cuts and i - cuts[-1] < min_gap:
            continue
        cuts.append(i)
    return cuts


def _runs(mask: Sequence[bool]) -> List[Tuple[int, int]]:
    """Intervalos `[início, fim)` em que a máscara é verdadeira."""
    out: List[Tuple[int, int]] = []
    start: Optional[int] = None
    for i, flag in enumerate(mask):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            out.append((start, i))
            start = None
    if start is not None:
        out.append((start, len(mask)))
    return out


def _loop_period(thumbs: np.ndarray, fps: float) -> Tuple[Optional[float], float]:
    """Período em que o plano inteiro se repete, por autocorrelação das miniaturas; `(segundos, nota)`."""
    n = len(thumbs)
    if n < max(12, int(0.8 * fps)):
        return None, 0.0
    step = max(1, n // 600)
    data = thumbs[::step].reshape(len(thumbs[::step]), -1).astype(np.float32)
    m, eff_fps = len(data), fps / step
    lo, hi = max(3, int(0.4 * eff_fps)), m // 2
    if hi <= lo:
        return None, 0.0
    dist = np.array([float(np.abs(data[lag:] - data[:-lag]).mean()) for lag in range(1, hi + 1)])
    typical = float(np.median(dist))
    if typical < 0.6:
        # Cena quase parada: qualquer defasagem "bate", então não há ciclo a apontar
        return None, 0.0
    window = dist[lo - 1:]
    best_score = 1.0 - float(window.min()) / typical
    if best_score < 0.8:
        return None, round(max(0.0, best_score), 3)
    # Primeiro mínimo tão bom quanto o melhor: o período fundamental, não um múltiplo dele
    limit = float(window.min()) + 0.08 * typical
    pos = next(i for i, v in enumerate(window) if v <= limit)
    while pos + 1 < len(window) and window[pos + 1] < window[pos]:
        pos += 1
    return round((pos + lo) / eff_fps, 3), round(best_score, 3)


# ---------------------------------------------------------------------------
# Áudio
# ---------------------------------------------------------------------------


def _read_audio(path: str, timeout: int = 180) -> np.ndarray:
    """PCM mono 16 kHz de todo o áudio; vetor vazio quando não há faixa sonora."""
    ffmpeg, _ = localizar_ferramentas()
    res = subprocess.run(
        [ffmpeg, "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(AUDIO_RATE), "-f", "s16le", "-"],
        capture_output=True, timeout=timeout, check=False,
    )
    usable = len(res.stdout) - len(res.stdout) % 2
    return np.frombuffer(res.stdout[:usable], dtype=np.int16).astype(np.float32) / 32768.0


def _analyze_audio(pcm: np.ndarray, duration: float, cut_times: Sequence[float], word_count: Optional[int]) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "has_audio": False, "silence_ratio": None, "max_silence_ms": None, "energy_spikes_s": [], "av_sync_ratio": None,
        "wpm_mean": round(word_count * 60.0 / duration, 1) if word_count and duration > 0 else None,
    }
    hops = len(pcm) // AUDIO_HOP
    if hops < 5:
        return out
    rms = np.sqrt((pcm[: hops * AUDIO_HOP].reshape(hops, AUDIO_HOP) ** 2).mean(axis=1))
    level = 20.0 * np.log10(np.maximum(rms, 1e-6))
    hop_sec = AUDIO_HOP / float(AUDIO_RATE)
    silent = level < SILENCE_DBFS
    spikes: List[float] = []
    for i in range(1, hops):
        before = rms[max(0, i - 15):i]
        rising = level[i] > -32.0 and rms[i] > 2.0 * float(before.mean()) + 1e-4
        if rising and (not spikes or i * hop_sec - spikes[-1] >= 0.15):
            spikes.append(round(i * hop_sec, 3))
    out.update(
        has_audio=True,
        silence_ratio=round(float(silent.mean()), 3),
        max_silence_ms=int(round(max([b - a for a, b in _runs(silent)] or [0]) * hop_sec * 1000)),
        energy_spikes_s=spikes[:400],
        mean_dbfs=round(float(level[~silent].mean()), 1) if (~silent).any() else None,
    )
    if cut_times:
        hits = sum(any(abs(c - s) <= AV_SYNC_TOLERANCE_SEC for s in spikes) for c in cut_times)
        out["av_sync_ratio"] = round(hits / len(cut_times), 3)
    return out


# ---------------------------------------------------------------------------
# API pública
# ---------------------------------------------------------------------------


def _count_words(transcript: Any) -> Optional[int]:
    if not transcript:
        return None
    if isinstance(transcript, str):
        return len(transcript.split())
    total = 0
    for item in transcript:
        text = item if isinstance(item, str) else str((item or {}).get("word") or (item or {}).get("text") or "")
        total += max(1, len(text.split()))
    return total or None


def analyze_video(path: str, transcript: Any = None, include_audio: bool = True) -> Dict[str, Any]:
    """Analisa todos os quadros (e o áudio) de um vídeo.

    `transcript`: texto ou lista de palavras, usado apenas para `wpm_mean`.
    """
    data = _read_frames(path)
    fps, thumbs, diffs = data["fps"], data["thumbs"], data["diffs"]
    n = len(thumbs)
    duration = n / fps

    cut_frames = _detect_cuts(thumbs, diffs, fps)
    cut_times = [round(f / fps, 3) for f in cut_frames]
    bounds = [0, *cut_frames, n]
    shots = [(bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1)]

    cut_set = set(cut_frames)
    classes = ["static" if i in cut_set or data["flows"][i] is None else data["flows"][i][0] for i in range(n)]
    energy = np.array([0.0 if i in cut_set or data["flows"][i] is None else data["flows"][i][1] for i in range(n)])
    measured = [classes[i] for i in range(1, n) if i not in cut_set]
    proportions = {c: round(measured.count(c) / max(1, len(measured)), 3) for c in MOTION_CLASSES}
    points = min(60, n)
    curve = [round(float(chunk.mean()), 3) for chunk in np.array_split(energy, points)]
    still = [classes[i] == "static" and i not in cut_set for i in range(n)]
    longest_static = max([b - a for a, b in _runs(still)] or [0])

    frozen_mask = [i > 0 and data["changed"][i] < 0.0005 and data["held"][i] < 0.002 for i in range(n)]
    frozen = [
        {"start_s": round((a - 1) / fps, 3), "end_s": round(b / fps, 3), "duration_s": round((b - a + 1) / fps, 3)}
        for a, b in _runs(frozen_mask)
        if (b - a + 1) / fps > FROZEN_MIN_SEC
    ]

    loop_period, loop_score = None, 0.0
    for a, b in shots:
        period, score = _loop_period(thumbs[a:b], fps)
        if score > loop_score:
            loop_score = score
            loop_period = period if period is not None else loop_period
    edge_ratio = data["edge_ratio"]
    active = [i for i in range(1, n) if edge_ratio[i] > 0.0 and i not in cut_set]
    clipped = sum(1 for i in active if edge_ratio[i] > 0.35)

    audio = _analyze_audio(_read_audio(path) if include_audio else np.zeros(0, np.float32), duration, cut_times, _count_words(transcript))
    return {
        "version": TELEMETRY_VERSION,
        "file": os.path.basename(path),
        "frames_analyzed": n,
        "fps": round(fps, 3),
        "duration_s": round(duration, 3),
        "width": data["width"],
        "height": data["height"],
        "cuts": {
            "total_cuts": len(cut_times),
            "cut_timestamps_s": cut_times,
            "avg_shot_len_s": round(duration / len(shots), 3),
            "max_static_shot_s": round(longest_static / fps, 3),
            "hook_cuts_0_3s": sum(1 for t in cut_times if t <= 3.0),
            "cuts_per_minute": round(len(cut_times) * 60.0 / duration, 2),
        },
        "motion": {
            "proportions": proportions,
            "dominant": max(MOTION_CLASSES, key=lambda c: proportions[c]),
            "mean_energy": round(float(energy.mean()), 3),
            "energy_curve": curve,
        },
        "defects": {
            "black_frame_ratio": round(float(data["black"].mean()), 4),
            "max_black_sec": round(max([b - a for a, b in _runs(data["black"])] or [0]) / fps, 3),
            "frozen_segments": frozen,
            "detected_loop_period_s": loop_period,
            "loop_score": loop_score,
            "subject_edge_clipping": {"ratio": round(clipped / max(1, len(active)), 3), "frames": clipped},
        },
        "audio": audio,
    }


def compact_telemetry(tel: Dict[str, Any], max_cuts: int = 40) -> Dict[str, Any]:
    """Versão enxuta para prompts e para o `job_meta.json` (sem listas longas)."""
    cuts, audio = dict(tel["cuts"]), dict(tel["audio"])
    cuts["cut_timestamps_s"] = cuts["cut_timestamps_s"][:max_cuts]
    audio["energy_spikes_s"] = audio["energy_spikes_s"][:max_cuts]
    motion = {**tel["motion"], "energy_curve": tel["motion"]["energy_curve"][::3]}
    keep = ("file", "frames_analyzed", "fps", "duration_s", "width", "height")
    return {**{k: tel[k] for k in keep}, "cuts": cuts, "motion": motion, "defects": tel["defects"], "audio": audio}


def build_timeline(tel: Dict[str, Any], max_segments: int = 24) -> List[Dict[str, Any]]:
    """Divide o vídeo em planos (entre cortes) com a energia média de cada um."""
    duration = float(tel["duration_s"])
    bounds = [0.0, *tel["cuts"]["cut_timestamps_s"], duration]
    if len(bounds) - 1 > max_segments:
        picks = sorted({round(i * (len(bounds) - 1) / max_segments) for i in range(max_segments + 1)})
        bounds = [bounds[i] for i in picks]
    curve = tel["motion"]["energy_curve"]
    average = float(np.mean(curve)) if curve else 0.0
    out: List[Dict[str, Any]] = []
    for start, end in zip(bounds, bounds[1:]):
        if end <= start:
            continue
        a = min(len(curve) - 1, int(start / duration * len(curve)))
        b = max(a + 1, min(len(curve), int(round(end / duration * len(curve)))))
        energy = float(np.mean(curve[a:b]))
        out.append(
            {
                "start_s": round(start, 2),
                "end_s": round(end, 2),
                "section": "hook" if start < 3.0 else ("outro" if start >= duration * 0.9 else "body"),
                "energy": "high" if energy > 1.35 * average + 0.05 else ("low" if energy < 0.65 * average else "medium"),
            }
        )
    return out
