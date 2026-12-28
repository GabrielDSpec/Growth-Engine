import json
import math
import os
import re
import shutil
import subprocess
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.database import PROJECT_ROOT
from core.media_tools import localizar_ferramentas
from core.utils import registrar_log
from core.video_factory.sfx_organizer import pick_sfx_for_video
from core.video_factory.visual_presets import resolve_visual_preset

DEFAULT_RENDER_DIR = r"C:\VideoFactoryRender"
REMOTION_STUDIO_DIR = os.path.join(PROJECT_ROOT, "remotion_studio")
DEFAULT_FPS = 30

_RENDERED_FRAMES_RE = re.compile(r"Rendered\s+(\d+)/(\d+)", re.IGNORECASE)
_PERCENT_RE = re.compile(r"(\d{1,3})%")


def get_render_root() -> str:
    root = (os.environ.get("VF_RENDER_DIR") or DEFAULT_RENDER_DIR).strip() or DEFAULT_RENDER_DIR
    os.makedirs(root, exist_ok=True)
    return root


def get_job_render_dir(channel_slug: str, job_id: str) -> str:
    root = get_render_root()
    path = os.path.join(root, channel_slug, job_id)
    os.makedirs(path, exist_ok=True)
    return path


class _QuietAssetHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return


class _LocalAssetServer:
    """Servidor HTTP local efêmero para servir áudio/B-roll ao Chromium do Remotion sem file://."""

    def __init__(self, directory: str) -> None:
        self.directory = directory
        self.server: Optional[ThreadingHTTPServer] = None
        self.thread: Optional[threading.Thread] = None
        self.base_url: str = ""

    def __enter__(self) -> "_LocalAssetServer":
        handler = partial(_QuietAssetHandler, directory=self.directory)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{port}"
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            name=f"vf-assets-{port}",
            daemon=True,
        )
        self.thread.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self.server:
            self.server.shutdown()
            self.server.server_close()
        if self.thread:
            self.thread.join(timeout=2)


def build_remotion_props(
    channel: Dict[str, Any],
    script: Dict[str, Any],
    tts_result: Dict[str, Any],
    audio_url: str,
    broll_map: Optional[Dict[str, str]] = None,
    fps: int = DEFAULT_FPS,
    visual_preset: Optional[Dict[str, Any]] = None,
    sfx_events: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    total_sec = max(1.0, float(tts_result.get("total_duration_sec") or 4.0))
    duration_in_frames = max(fps, int(math.ceil(total_sec * fps)))

    dna_raw = channel.get("dna_config_json") or "{}"
    try:
        dna_config = json.loads(dna_raw) if isinstance(dna_raw, str) else dict(dna_raw)
    except (TypeError, ValueError):
        dna_config = {}

    timings = tts_result.get("scenes_timing") or []
    scenes_out: List[Dict[str, Any]] = []
    cursor_frame = 0
    raw_scenes = script.get("scenes") or []

    for idx, scene in enumerate(raw_scenes):
        timing = timings[idx] if idx < len(timings) else None
        if timing:
            start_frame = int(round(float(timing["start_sec"]) * fps))
            dur_frames = max(15, int(round(float(timing["duration_sec"]) * fps)))
        else:
            start_frame = cursor_frame
            dur_frames = max(15, duration_in_frames // max(1, len(raw_scenes)))

        if idx == len(raw_scenes) - 1:
            dur_frames = max(15, duration_in_frames - start_frame)

        scenes_out.append(
            {
                "id": scene.get("id") or f"cena_{idx + 1}",
                "narration": scene.get("narration") or "",
                "visual_type": scene.get("visual_type") or "info",
                "headline": scene.get("headline") or "",
                "subheadline": scene.get("subheadline") or "",
                "moodles": scene.get("moodles") or [],
                "chart_data": scene.get("chart_data") or [],
                "camera_preset": scene.get("camera_preset") or "overview",
                "broll_tag": scene.get("broll_tag") or "",
                "start_frame": start_frame,
                "duration_frames": dur_frames,
            }
        )
        cursor_frame = start_frame + dur_frames

    captions_out: List[Dict[str, Any]] = []
    for cue in tts_result.get("captions") or []:
        c_start = max(0, int(round(float(cue.get("start_sec", 0)) * fps)))
        c_end = min(duration_in_frames - 1, max(c_start + 1, int(round(float(cue.get("end_sec", 0)) * fps))))
        words_out = []
        for w in cue.get("words") or []:
            w_start = max(0, int(round(float(w.get("start_sec", 0)) * fps)))
            w_end = min(duration_in_frames - 1, max(w_start + 1, int(round(float(w.get("end_sec", 0)) * fps))))
            words_out.append(
                {
                    "word": str(w.get("word") or ""),
                    "start_frame": w_start,
                    "end_frame": w_end,
                }
            )
        captions_out.append(
            {
                "text": str(cue.get("text") or ""),
                "start_frame": c_start,
                "end_frame": c_end,
                "words": words_out,
            }
        )

    aspect_ratio = channel.get("formato") if channel.get("formato") in {"16:9", "9:16"} else "16:9"

    props: Dict[str, Any] = {
        "title": script.get("title") or channel.get("nome") or "Vídeo Growth Engine",
        "channelName": channel.get("nome") or "Growth Engine",
        "dnaConfig": dna_config,
        "audioSrc": audio_url,
        "scenes": scenes_out,
        "captions": captions_out,
        "brollMap": broll_map or {},
        "aspectRatio": aspect_ratio,
        "fps": fps,
        "durationInFrames": duration_in_frames,
    }
    if visual_preset is not None:
        props["visualPreset"] = visual_preset
    if sfx_events:
        props["sfxEvents"] = sfx_events
    return props


def _resolve_npx_executable() -> str:
    if os.name == "nt":
        found = shutil.which("npx.cmd") or shutil.which("npx")
    else:
        found = shutil.which("npx")
    if not found:
        raise RuntimeError("Executável 'npx' não encontrado no PATH. Instale Node.js para renderizar com Remotion.")
    return found


def _run_remotion_cli(
    composition_id: str,
    output_mp4: str,
    props_json_path: str,
    gl_renderer: str,
    progress_callback: Optional[Callable[[float, str], None]] = None,
    timeout: int = 900,
) -> Tuple[bool, str]:
    npx_bin = _resolve_npx_executable()
    cmd = [
        npx_bin,
        "remotion",
        "render",
        "src/index.ts",
        composition_id,
        output_mp4,
        f"--props={props_json_path}",
        f"--gl={gl_renderer}",
        "--concurrency=2",
        "--log=info",
    ]
    env = os.environ.copy()
    existing_node_opts = env.get("NODE_OPTIONS", "").strip()
    if "--use-system-ca" not in existing_node_opts:
        env["NODE_OPTIONS"] = f"{existing_node_opts} --use-system-ca".strip()

    proc = subprocess.Popen(
        cmd,
        cwd=REMOTION_STUDIO_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )

    tail_lines: List[str] = []
    last_reported = -1.0

    try:
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.strip()
            if not line:
                continue
            tail_lines.append(line)
            if len(tail_lines) > 40:
                tail_lines.pop(0)

            if progress_callback:
                match_frames = _RENDERED_FRAMES_RE.search(line)
                if match_frames:
                    done = int(match_frames.group(1))
                    total = max(1, int(match_frames.group(2)))
                    pct = round(min(95.0, (done / total) * 90.0), 1)
                    if pct >= last_reported + 2.0 or done == total:
                        last_reported = pct
                        progress_callback(pct, f"Renderizando quadros ({done}/{total}) via {gl_renderer}...")
                elif "stitch" in line.lower() or "encoding" in line.lower():
                    progress_callback(94.0, "Finalizando codificação do vídeo MP4...")
                else:
                    match_pct = _PERCENT_RE.search(line)
                    if match_pct and "bundling" in line.lower():
                        val = min(15.0, float(match_pct.group(1)) * 0.15)
                        if val >= last_reported + 3.0:
                            last_reported = val
                            progress_callback(round(val, 1), "Empacotando composição Remotion...")

        returncode = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        return False, f"Renderização Remotion ({gl_renderer}) excedeu timeout de {timeout}s."

    ok = returncode == 0 and os.path.isfile(output_mp4) and os.path.getsize(output_mp4) > 0
    return ok, "\n".join(tail_lines[-20:])


def extract_preview_frames(
    video_mp4: str,
    output_dir: str,
    count: int = 3,
) -> List[str]:
    ffmpeg, ffprobe = localizar_ferramentas()
    res_dur = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            video_mp4,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    try:
        duration = max(0.5, float(res_dur.stdout.strip()))
    except ValueError:
        duration = 3.0

    fractions = [0.15, 0.5, 0.85][:count]
    previews: List[str] = []
    for idx, frac in enumerate(fractions):
        ts = max(0.05, min(duration - 0.05, duration * frac))
        out_png = os.path.join(output_dir, f"preview_{idx}.png")
        cmd = [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{ts:.3f}",
            "-i",
            video_mp4,
            "-frames:v",
            "1",
            "-vf",
            "scale=640:-2",
            out_png,
        ]
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
        if res.returncode == 0 and os.path.isfile(out_png) and os.path.getsize(out_png) > 0:
            previews.append(out_png)
    return previews


def render_video_with_remotion(
    channel: Dict[str, Any],
    job_id: str,
    composition_id: str,
    script: Dict[str, Any],
    tts_result: Dict[str, Any],
    job_dir: str,
    broll_files: Optional[Dict[str, str]] = None,
    progress_callback: Optional[Callable[[float, str], None]] = None,
    template_type: str = "dna_2d",
    visual_preset: Optional[str] = None,
    shader_overrides: Optional[Dict[str, Any]] = None,
    sfx_dir: Optional[str] = None,
) -> Dict[str, Any]:
    if not os.path.isdir(os.path.join(REMOTION_STUDIO_DIR, "node_modules")):
        raise RuntimeError(
            "Dependências do Remotion não encontradas em remotion_studio/node_modules. Execute 'npm install' em remotion_studio/."
        )

    assets_dir = os.path.join(job_dir, "assets")
    os.makedirs(assets_dir, exist_ok=True)

    # Copia o áudio final para assets/ para ser servido pelo servidor efêmero
    audio_filename = "narration_full.mp3"
    served_audio_path = os.path.join(assets_dir, audio_filename)
    if os.path.realpath(tts_result["audio_path"]) != os.path.realpath(served_audio_path):
        shutil.copyfile(tts_result["audio_path"], served_audio_path)

    staged_broll: Dict[str, str] = {}
    for tag, src_path in (broll_files or {}).items():
        if src_path and os.path.isfile(src_path):
            ext = os.path.splitext(src_path)[1] or ".mp4"
            safe_tag = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(tag))
            dest_name = f"broll_{safe_tag}{ext}"
            shutil.copyfile(src_path, os.path.join(assets_dir, dest_name))
            staged_broll[tag] = dest_name

    resolved_preset = resolve_visual_preset(
        preset_id=visual_preset,
        overrides=shader_overrides,
        channel=channel,
        template_type=template_type,
    )

    # Pré-calcula props base para extrair frames das cenas e selecionar SFX automaticamente
    base_props = build_remotion_props(
        channel=channel,
        script=script,
        tts_result=tts_result,
        audio_url="",
        broll_map={},
        fps=DEFAULT_FPS,
        visual_preset=resolved_preset,
    )
    raw_sfx_events = pick_sfx_for_video(
        scenes=base_props["scenes"],
        fps=DEFAULT_FPS,
        template_type=template_type,
        sfx_dir=sfx_dir,
        total_duration_frames=base_props["durationInFrames"],
    )

    staged_sfx_map: Dict[str, str] = {}
    for idx, ev in enumerate(raw_sfx_events):
        src_path = ev.get("file_path") or ""
        if src_path and os.path.isfile(src_path) and src_path not in staged_sfx_map:
            ext = os.path.splitext(src_path)[1] or ".wav"
            dest_name = f"sfx_{idx:02d}{ext}"
            shutil.copyfile(src_path, os.path.join(assets_dir, dest_name))
            staged_sfx_map[src_path] = dest_name

    output_mp4 = os.path.join(job_dir, "video.mp4")
    props_json_path = os.path.join(job_dir, "props.json")

    used_renderer = "angle"
    last_log = ""
    final_sfx_events: List[Dict[str, Any]] = []

    with _LocalAssetServer(assets_dir) as asset_server:
        audio_url = f"{asset_server.base_url}/{audio_filename}"
        broll_urls = {
            tag: f"{asset_server.base_url}/{fname}" for tag, fname in staged_broll.items()
        }
        final_sfx_events = [
            {
                "id": ev["id"],
                "category": ev["category"],
                "src": f"{asset_server.base_url}/{staged_sfx_map[ev['file_path']]}",
                "fromFrame": ev["fromFrame"],
                "durationInFrames": ev["durationInFrames"],
                "volume": ev["volume"],
                "loop": bool(ev.get("loop", False)),
            }
            for ev in raw_sfx_events
            if ev.get("file_path") in staged_sfx_map
        ]
        props = build_remotion_props(
            channel=channel,
            script=script,
            tts_result=tts_result,
            audio_url=audio_url,
            broll_map=broll_urls,
            fps=DEFAULT_FPS,
            visual_preset=resolved_preset,
            sfx_events=final_sfx_events,
        )
        with open(props_json_path, "w", encoding="utf-8") as handle:
            json.dump(props, handle, ensure_ascii=False, indent=2)

        ok, log_angle = _run_remotion_cli(
            composition_id=composition_id,
            output_mp4=output_mp4,
            props_json_path=props_json_path,
            gl_renderer="angle",
            progress_callback=progress_callback,
        )
        last_log = log_angle

        if not ok:
            registrar_log(
                f"[VideoFactory] Render Remotion com --gl=angle falhou para job={job_id}; tentando fallback --gl=swiftshader."
            )
            if progress_callback:
                progress_callback(10.0, "WebGL ANGLE indisponível; alternando para fallback SwiftShader...")
            used_renderer = "swiftshader"
            ok, log_sw = _run_remotion_cli(
                composition_id=composition_id,
                output_mp4=output_mp4,
                props_json_path=props_json_path,
                gl_renderer="swiftshader",
                progress_callback=progress_callback,
            )
            last_log = log_sw

    if not ok:
        raise RuntimeError(
            f"Remotion falhou ao renderizar {composition_id} (angle e swiftshader). Últimas linhas:\n{last_log}"
        )

    previews = extract_preview_frames(output_mp4, job_dir, count=3)
    thumbnail_path = generate_youtube_thumbnail(
        video_mp4=output_mp4,
        output_jpg=os.path.join(job_dir, "thumbnail.jpg"),
    )

    return {
        "output_mp4": output_mp4,
        "previews": previews,
        "thumbnail_path": thumbnail_path,
        "props_json_path": props_json_path,
        "gl_renderer": used_renderer,
        "duration_in_frames": props["durationInFrames"],
        "fps": props["fps"],
        "aspect_ratio": props["aspectRatio"],
        "visual_preset": resolved_preset["id"],
        "visual_preset_config": resolved_preset,
        "sfx_events_count": len(final_sfx_events),
        "sfx_events": [
            {k: v for k, v in ev.items() if k != "src"} for ev in final_sfx_events
        ],
    }


def generate_youtube_thumbnail(
    video_mp4: str,
    output_jpg: str,
    timeout: int = 60,
) -> str:
    """Gera thumbnail JPEG 1280x720 (< 2 MB) selecionando o frame visualmente mais rico do MP4."""
    ffmpeg, ffprobe = localizar_ferramentas()
    res_dur = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            video_mp4,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    try:
        duration = max(0.5, float(res_dur.stdout.strip()))
    except ValueError:
        duration = 3.0

    os.makedirs(os.path.dirname(output_jpg), exist_ok=True)
    candidates: List[Tuple[int, str]] = []
    vf_scale = "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720"

    for idx, frac in enumerate((0.2, 0.5, 0.78)):
        ts = max(0.05, min(duration - 0.05, duration * frac))
        cand_path = f"{output_jpg}.cand{idx}.jpg"
        cmd = [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{ts:.3f}",
            "-i",
            video_mp4,
            "-frames:v",
            "1",
            "-vf",
            vf_scale,
            "-q:v",
            "3",
            cand_path,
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
        if res.returncode == 0 and os.path.isfile(cand_path):
            size = os.path.getsize(cand_path)
            if 0 < size < 2 * 1024 * 1024:
                candidates.append((size, cand_path))
            elif size >= 2 * 1024 * 1024:
                # Re-encode mais compacto se ultrapassar 2 MB
                subprocess.run(
                    [
                        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                        "-i", cand_path, "-q:v", "7", cand_path,
                    ],
                    capture_output=True,
                    timeout=30,
                    check=False,
                )
                size2 = os.path.getsize(cand_path)
                if 0 < size2 < 2 * 1024 * 1024:
                    candidates.append((size2, cand_path))

    if not candidates:
        raise RuntimeError("Não foi possível gerar thumbnail.jpg (1280x720) a partir do vídeo.")

    # Escolhe o frame com maior complexidade visual (maior tamanho JPEG)
    candidates.sort(key=lambda item: item[0], reverse=True)
    best_path = candidates[0][1]
    os.replace(best_path, output_jpg)

    for _, cand in candidates[1:]:
        if os.path.exists(cand):
            try:
                os.remove(cand)
            except OSError:
                pass
    return output_jpg
