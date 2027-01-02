import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import signal
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.database import PROJECT_ROOT
from core.media_tools import localizar_ferramentas, obter_duracao
from core.utils import registrar_log
from core.video_factory.blender_renderer import (
    render_scenes_with_blender,
    resolve_active_3d_models,
    resolve_render_engine,
)
from core.video_factory.gemini_files import flag_enabled
from core.video_factory.llm_resolver import release_local_llm
from core.video_factory import logic_gate
from core.video_factory.action_sfx import build_action_sfx_events, mix_sfx
from core.video_factory.sfx_organizer import pick_sfx_for_video
from core.video_factory.storage import (
    DEFAULT_RENDER_DIR,
    aspect_ratio_for_video_format,
    normalize_scene_mode,
    normalize_video_format,
    pixar_drive_ready,
    pixar_marker,
    pixar_root_path,
    render_root_path,
)
from core.video_factory.style_registry import UNIVERSAL_TEMPLATE_ID, get_style, resolve_style_id
from core.video_factory.video_qa_auditor import audit_universal_render
from core.video_factory.visual_presets import resolve_visual_preset

REMOTION_STUDIO_DIR = os.path.join(PROJECT_ROOT, "remotion_studio")
DEFAULT_FPS = 30

_RENDERED_FRAMES_RE = re.compile(r"Rendered\s+(\d+)/(\d+)", re.IGNORECASE)
_PERCENT_RE = re.compile(r"(\d{1,3})%")


def get_render_root() -> str:
    root = render_root_path()
    os.makedirs(root, exist_ok=True)
    return root


def _uses_external_drive(style_id: str) -> bool:
    return bool(style_id) and get_style(style_id).get("image_source") == "comfy_sfw"


def get_job_render_dir(channel_slug: str, job_id: str, style_id: str = "") -> str:
    if _uses_external_drive(style_id):
        if not pixar_drive_ready():
            raise ValueError(f"HD externo não conectado ({pixar_marker()} não encontrado); nada foi gravado no C:.")
        root = pixar_root_path()
    else:
        root = get_render_root()
    path = os.path.join(root, channel_slug, job_id)
    os.makedirs(path, exist_ok=True)
    return path


_SEND_BYTES = 16 * 1024
_LINGER_SEC = 5.0
_RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")


class _QuietAssetHandler(SimpleHTTPRequestHandler):
    """Arquivos locais com `Range`: o Remotion retoma áudio e vídeo por trechos."""

    _span: Optional[int] = None

    def send_head(self) -> Any:
        self._span = None
        path = self.translate_path(self.path)
        match = _RANGE_RE.fullmatch(str(self.headers.get("Range") or "").strip())
        if not match or not any(match.groups()) or not os.path.isfile(path):
            return super().send_head()
        try:
            handle = open(path, "rb")
        except OSError:
            self.send_error(404)
            return None
        size = os.fstat(handle.fileno()).st_size
        first, last = match.groups()
        start = int(first) if first else max(0, size - int(last))
        end = min(int(last), size - 1) if first and last else size - 1
        if start >= size or start > end:
            handle.close()
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return None
        handle.seek(start)
        self._span = end - start + 1
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(self._span))
        self.end_headers()
        return handle

    def copyfile(self, source: Any, outputfile: Any) -> None:
        # Em blocos pequenos: com o bloco de 1 MB que o Python usa no Windows, o fim de uma escrita grande
        # às vezes não chega ao navegador e o Remotion aborta o download.
        left = self._span
        while left is None or left > 0:
            chunk = source.read(_SEND_BYTES if left is None else min(_SEND_BYTES, left))
            if not chunk:
                break
            outputfile.write(chunk)
            left = None if left is None else left - len(chunk)

    def finish(self) -> None:
        # Quem fecha primeiro é o navegador, depois de receber tudo; fechar antes corta o fim do arquivo.
        try:
            self.wfile.flush()
            self.connection.settimeout(_LINGER_SEC)
            while self.connection.recv(4096):
                pass
        except OSError:
            pass
        super().finish()

    def handle(self) -> None:
        try:
            super().handle()
        except ConnectionError:
            # O navegador desistiu deste pedido; os outros continuam.
            self.close_connection = True

    def end_headers(self) -> None:
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Access-Control-Expose-Headers", "Accept-Ranges, Content-Range, Content-Length")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS")
        super().end_headers()

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Headers", "Range")
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        return


class _AssetHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    # A fila padrão (5) derruba conexões quando várias abas pedem o áudio de uma vez.
    request_queue_size = 128

    def handle_error(self, request: Any, client_address: Any) -> None:
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


class _LocalAssetServer:
    """Servidor HTTP local efêmero para servir áudio/B-roll ao Chromium do Remotion sem file://."""

    def __init__(self, directory: str) -> None:
        self.directory = directory
        self.server: Optional[ThreadingHTTPServer] = None
        self.thread: Optional[threading.Thread] = None
        self.base_url: str = ""

    def __enter__(self) -> "_LocalAssetServer":
        handler = partial(_QuietAssetHandler, directory=self.directory)
        self.server = _AssetHTTPServer(("127.0.0.1", 0), handler)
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
    video_format: Optional[str] = None,
    broll_frames: Optional[Dict[str, int]] = None,
    broll_mode: str = "",
) -> Dict[str, Any]:
    total_sec = max(1.0, float(tts_result.get("total_duration_sec") or 4.0))
    duration_in_frames = max(fps, int(math.ceil(total_sec * fps)))

    dna_raw = channel.get("dna_config_json") or "{}"
    try:
        dna_config = json.loads(dna_raw) if isinstance(dna_raw, str) else dict(dna_raw)
    except (TypeError, ValueError):
        dna_config = {}
    if not isinstance(dna_config, dict):
        dna_config = {}

    # Mapeamento de fallback do movimento de câmera vindo do DNA refinado
    _cam_motion_map = {
        "static": "overview",
        "slow_ken_burns": "zoom_in",
        "punch_in_emphasis": "dramatic",
        "dynamic_pan": "pan_right",
    }
    dna_cam_motion = str(((dna_config.get("animation_style") or {}) if isinstance(dna_config.get("animation_style"), dict) else {}).get("camera_motion") or "").strip().lower()
    dna_default_cam = _cam_motion_map.get(dna_cam_motion, "overview")

    # Garante projeção retrocompatível se dna_config contiver blocos refinados sem paleta_cores/tipografia/ritmo
    if isinstance(dna_config.get("color_and_contrast"), dict) and not dna_config.get("paleta_cores"):
        cc = dna_config["color_and_contrast"]
        dna_config["paleta_cores"] = {
            "primaria": cc.get("accent_positive") or "#B7F34D",
            "destaque": cc.get("accent_alert") or "#EF4444",
            "texto": cc.get("text_primary") or "#F8FAFC",
        }
    if isinstance(dna_config.get("captions"), dict) and not dna_config.get("tipografia"):
        cp = dna_config["captions"]
        dna_config["tipografia"] = {
            "estilo": cp.get("emphasis_style") or "keyword_color",
            "peso": cp.get("weight") or "bold",
            "caixa_alta": cp.get("casing") == "uppercase",
            "posicao_padrao": cp.get("position") or "bottom_safe",
        }
    if isinstance(dna_config.get("transitions"), dict) and not dna_config.get("ritmo"):
        tr = dna_config["transitions"]
        an = dna_config.get("animation_style") if isinstance(dna_config.get("animation_style"), dict) else {}
        pc = dna_config.get("pacing") if isinstance(dna_config.get("pacing"), dict) else {}
        dna_config["ritmo"] = {
            "gancho_5s_estilo": pc.get("hook_cut_density_label") or "",
            "transicao_padrao": tr.get("primary") or "hard_cut",
            "densidade_visual": an.get("motion_energy") or "medium",
            "movimento_camera": an.get("camera_motion") or "slow_ken_burns",
        }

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

        # Cena 0 sempre começa no frame 0 (absorvendo o lead-in de 220ms para evitar tela vazia na abertura)
        if idx == 0 and start_frame > 0:
            dur_frames += start_frame
            start_frame = 0

        if idx == len(raw_scenes) - 1:
            dur_frames = max(15, duration_in_frames - start_frame)

        scene_entry: Dict[str, Any] = {
            "id": scene.get("id") or f"cena_{idx + 1}",
            "narration": scene.get("narration") or "",
            "visual_type": scene.get("visual_type") or "info",
            "headline": scene.get("headline") or "",
            "subheadline": scene.get("subheadline") or "",
            "moodles": scene.get("moodles") or [],
            "chart_data": scene.get("chart_data") or [],
            "camera_preset": scene.get("camera_preset") or dna_default_cam,
            "broll_tag": scene.get("broll_tag") or "",
            "start_frame": start_frame,
            "duration_frames": dur_frames,
        }
        for opt_key in ("layout_variant", "scene_mood", "environment", "highlight_words", "stat_callout", "chapter_title", "director", "visual_elements"):
            val = scene.get(opt_key)
            if val is not None and val != "" and val != []:
                scene_entry[opt_key] = val
        if scene.get("zombie_count") is not None:
            scene_entry["zombie_count"] = int(scene.get("zombie_count") or 0)
        else:
            try:
                from core.video_factory.diorama_layout import _detect_zombie_count

                scene_entry["zombie_count"] = int(_detect_zombie_count(scene))
            except Exception:
                scene_entry["zombie_count"] = 0
        scenes_out.append(scene_entry)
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

    vfmt = normalize_video_format(video_format, aspect_ratio=channel.get("formato"))
    aspect_ratio = aspect_ratio_for_video_format(vfmt)

    props: Dict[str, Any] = {
        "title": script.get("title") or channel.get("nome") or "Vídeo Growth Engine",
        "channelName": channel.get("nome") or "Growth Engine",
        "dnaConfig": dna_config,
        "audioSrc": audio_url,
        "scenes": scenes_out,
        "captions": captions_out,
        "brollMap": broll_map or {},
        "aspectRatio": aspect_ratio,
        "videoFormat": vfmt,
        "fps": fps,
        "durationInFrames": duration_in_frames,
    }
    if script.get("template_type") == UNIVERSAL_TEMPLATE_ID:
        style = get_style(resolve_style_id(script.get("style_id")))
        props["styleId"] = style["id"]
        props["familyId"] = style["family"]
        props["showSafeArea"] = flag_enabled("VF_SHOW_SAFE_AREA", False)
    if broll_frames:
        props["brollFramesMap"] = broll_frames
    if broll_mode:
        props["brollMode"] = broll_mode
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


def primary_gl_renderer() -> str:
    """Backend WebGL do Chromium: `VF_REMOTION_GL`, ou ANGLE no Windows e SwANGLE (sem GPU) em Linux/Docker."""
    return (os.environ.get("VF_REMOTION_GL") or "").strip().lower() or ("angle" if os.name == "nt" else "swangle")


def _remotion_concurrency() -> int:
    try:
        return max(1, int(os.environ.get("VF_REMOTION_CONCURRENCY") or 2))
    except ValueError:
        return 2


def _browser_args() -> List[str]:
    """Chromium já instalado na imagem (`VF_REMOTION_BROWSER`); sem isso o Remotion usa o dele."""
    path = (os.environ.get("VF_REMOTION_BROWSER") or "").strip().strip('"')
    return [f"--browser-executable={path}"] if path else []


def _remotion_env(style_id: str = "") -> Dict[str, str]:
    env = os.environ.copy()
    if _uses_external_drive(style_id):
        # O pacote do Remotion e os quadros temporários também ficam no HD externo.
        temp = (os.environ.get("VF_PIXAR_TEMP_DIR") or "").strip() or r"I:\AI\cache\tmp"
        os.makedirs(temp, exist_ok=True)
        env["TEMP"] = env["TMP"] = env["TMPDIR"] = temp
    node_opts = env.get("NODE_OPTIONS", "").strip()
    # Certificados do Windows (antivírus/proxy); versões antigas do Node em Linux recusam esta opção.
    if os.name == "nt" and "--use-system-ca" not in node_opts:
        env["NODE_OPTIONS"] = f"{node_opts} --use-system-ca".strip()
    return env


# O pontilhado e o tremor de vértice são ruído de alta frequência: sem teto de taxa, 40 s passam de 80 MB.
RETRO_STYLES = ("ps1", "ps2")
# Grão que muda a cada quadro: sem teto, "cinema mudo" passa de 20 Mbps.
NOISY_STYLES = ("silent_film",)


# Sem placa de vídeo os filtros de ruído e sombra em tela cheia passam de 2 s por quadro.
SOFTWARE_GL = ("swangle", "swiftshader")


# Acima disto o arquivo passaria de ~65 MB em 150 s sem um teto mais apertado.
LONG_VIDEO_SEC = 100.0
_CAP_3M = ["--max-rate=3M", "--buffer-size=6M"]


def encoding_args(style_id: Any, duration_sec: float = 0.0) -> List[str]:
    """Qualidade do H.264 com taxa máxima onde a imagem é cheia de detalhe (console e 3D) ou o vídeo é longo."""
    style_id = str(style_id or "")
    long_video = duration_sec > LONG_VIDEO_SEC
    if style_id in RETRO_STYLES:
        return ["--crf=23", *(_CAP_3M if long_video else ["--max-rate=4M", "--buffer-size=8M"])]
    if style_id:
        style = get_style(style_id)
        if "stage3d" in (style["engine"], style.get("stage")):
            return ["--crf=20", *_CAP_3M]
    if style_id in NOISY_STYLES:
        return ["--crf=23", *_CAP_3M]
    return ["--crf=17", *(_CAP_3M if long_video else [])]


# O servidor local de arquivos cortou uma transferência: a GPU não tem culpa e vale repetir nela.
_ASSET_HICCUP = "Error while downloading http://127.0.0.1:"


def render_with_gpu_retry(**kwargs: Any) -> Tuple[bool, str]:
    """Render que repete uma vez quando a falha foi só o download de um arquivo local.

    Ir direto para o software custa várias vezes mais tempo num vídeo longo.
    """
    ok, last_log = _run_remotion_cli(**kwargs)
    if not ok and kwargs.get("gl_renderer") not in SOFTWARE_GL and _ASSET_HICCUP in last_log:
        registrar_log("[VideoFactory] Falha ao baixar arquivo local durante o render; repetindo na GPU.")
        ok, last_log = _run_remotion_cli(**kwargs)
    return ok, last_log


def _kill_process_tree(proc: subprocess.Popen) -> None:
    """Encerra o npx e tudo que ele abriu (node, Chromium, ffmpeg)."""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                capture_output=True, timeout=30, check=False,
            )
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    proc.kill()


def _run_remotion_cli(
    composition_id: str,
    output_mp4: str,
    props_json_path: str,
    gl_renderer: str,
    progress_callback: Optional[Callable[[float, str], None]] = None,
    timeout: int = 900,
    style_id: str = "",
    duration_sec: float = 0.0,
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
        "--codec=h264",
        "--pixel-format=yuv420p",
        *encoding_args(style_id, duration_sec),
        "--color-space=bt709",
        f"--concurrency={_remotion_concurrency()}",
        "--log=info",
        *_browser_args(),
    ]
    env = _remotion_env(style_id)

    proc = subprocess.Popen(
        cmd,
        cwd=REMOTION_STUDIO_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        start_new_session=os.name != "nt",
    )

    tail_lines: List[str] = []
    last_reported = -1.0

    # `timeout` é o maior silêncio tolerado: um render travado mantém o pipe aberto e nunca
    # chegaria ao wait(); um render lento em software continua imprimindo e não é cortado.
    last_output = [time.monotonic()]
    finished, stalled = threading.Event(), threading.Event()

    def _watch_stall() -> None:
        while not finished.wait(min(1.0, timeout / 4)):
            if time.monotonic() - last_output[0] > timeout:
                stalled.set()
                _kill_process_tree(proc)
                return

    threading.Thread(target=_watch_stall, daemon=True).start()

    try:
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            last_output[0] = time.monotonic()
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
        _kill_process_tree(proc)
        stalled.set()
    finally:
        finished.set()

    if stalled.is_set():
        return False, f"Renderização Remotion ({gl_renderer}) travada: {timeout}s sem resposta."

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


def measure_broll_frames(files: Dict[str, str], fps: int = DEFAULT_FPS) -> Dict[str, int]:
    """Duração de cada clipe em quadros do vídeo, para o ciclo; imagem ou arquivo ilegível fica de fora."""
    frames: Dict[str, int] = {}
    for tag, path in files.items():
        if os.path.splitext(path)[1].lower() not in {".mp4", ".mov", ".webm", ".mkv"}:
            continue
        try:
            # Um quadro a menos evita pedir ao decodificador um instante depois do fim do arquivo.
            frames[tag] = max(2, int(float(obter_duracao(path)) * fps) - 1)
        except Exception as exc:
            registrar_log(f"[VideoFactory] Duração do B-roll '{tag}' indisponível ({exc}); o clipe toca uma vez só.")
    return frames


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
    video_format: Optional[str] = None,
    render_engine: Optional[str] = "auto",
    scene_mode: Optional[str] = None,
    force_blender: bool = False,
    protagonist_character_id: Optional[str] = None,
    broll_mode: str = "",
) -> Dict[str, Any]:
    if not os.path.isdir(os.path.join(REMOTION_STUDIO_DIR, "node_modules")):
        raise RuntimeError(
            "Dependências do Remotion não encontradas em remotion_studio/node_modules. Execute 'npm install' em remotion_studio/."
        )

    vfmt = normalize_video_format(video_format, aspect_ratio=channel.get("formato"))
    assets_dir = os.path.join(job_dir, "assets")
    os.makedirs(assets_dir, exist_ok=True)

    # Copia o áudio final preservando extensão (.wav lossless ou .mp3) para o servidor efêmero
    src_audio_ext = os.path.splitext(tts_result["audio_path"])[1].lower() or ".wav"
    audio_filename = f"narration_full{src_audio_ext}"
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
    universal = template_type == UNIVERSAL_TEMPLATE_ID
    if universal:
        script = {**script, "template_type": UNIVERSAL_TEMPLATE_ID}

    # Pré-calcula props base para extrair frames das cenas e selecionar SFX automaticamente
    base_props = build_remotion_props(
        channel=channel,
        script=script,
        tts_result=tts_result,
        audio_url="",
        broll_map={},
        fps=DEFAULT_FPS,
        visual_preset=resolved_preset,
        video_format=vfmt,
    )
    raw_sfx_events = pick_sfx_for_video(
        scenes=base_props["scenes"],
        fps=DEFAULT_FPS,
        template_type=template_type,
        sfx_dir=sfx_dir,
        total_duration_frames=base_props["durationInFrames"],
        scene_mode=scene_mode,
    )

    if universal:
        # Foley preso à ação (passos, porta, telefone, ambiência), somado aos acentos e limitado na mistura.
        repairs: List[Dict[str, Any]] = []
        missing: List[str] = []
        foley = build_action_sfx_events(script, base_props, DEFAULT_FPS, sfx_dir=sfx_dir, repairs=repairs, missing=missing)
        if missing:
            logic_gate.record_missing_sfx(job_dir, missing)
        if repairs:
            logic_gate.record_repairs(job_dir, repairs)
        if foley:
            raw_sfx_events = mix_sfx([*foley, *raw_sfx_events])
            registrar_log(f"[VideoFactory] Foley sincronizado: {len(foley)} som(ns) presos à ação.")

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

    # Motor 3D Híbrido: usa Blender EEVEE Next quando disponível/selecionado, ou Three.js + modelos .glb reais
    chosen_engine = resolve_render_engine(render_engine, template_type)
    staged_scene_videos: Dict[str, str] = {}
    scene_clip_frames_map: Dict[str, int] = {}
    scene_no_loop_map: Dict[str, bool] = {}
    staged_models_3d: Dict[str, str] = {}
    clean_cover_override = ""
    blender_warnings: List[str] = []
    blender_fallback_used = False

    if chosen_engine == "blender_eevee":
        target_w, target_h = (1080, 1920) if vfmt == "short_9_16" else (1920, 1080)
        try:
            def _on_blender_prog(idx_done: int, total_sc: int, msg: str) -> None:
                if progress_callback:
                    pct = round((idx_done / max(1, total_sc)) * 45.0, 1)
                    progress_callback(pct, msg)

            eff_scene_mode = normalize_scene_mode(scene_mode or channel.get("scene_mode"))
            eff_protagonist_id = (
                str(protagonist_character_id).strip().lower()
                if protagonist_character_id is not None
                else str(channel.get("protagonist_character_id") or "").strip().lower()
            )
            bl_res = render_scenes_with_blender(
                scenes=base_props["scenes"],
                job_dir=job_dir,
                width=target_w,
                height=target_h,
                fps=DEFAULT_FPS,
                visual_preset=resolved_preset,
                progress_callback=_on_blender_prog,
                scene_mode=eff_scene_mode,
                force_blender=bool(force_blender),
                protagonist_character_id=eff_protagonist_id or None,
            )
            blender_warnings.extend(bl_res.get("blender_warnings") or [])
            physics_validation_report = bl_res.get("physics_validation_report") or {}
            auto_qa_report = bl_res.get("auto_qa_report") or {}
            clean_cover_override = bl_res.get("clean_cover_path") or ""
            for key, clip_path in (bl_res.get("scene_video_map") or {}).items():
                if clip_path and os.path.isfile(clip_path):
                    fname = f"blender_{os.path.basename(clip_path)}"
                    dest_clip = os.path.join(assets_dir, fname)
                    if os.path.realpath(clip_path) != os.path.realpath(dest_clip):
                        shutil.copyfile(clip_path, dest_clip)
                    staged_scene_videos[str(key)] = fname
            for key, loop_f in (bl_res.get("scene_clip_frames_map") or {}).items():
                try:
                    scene_clip_frames_map[str(key)] = max(18, int(loop_f))
                except (TypeError, ValueError):
                    pass
            for key, nl_val in (bl_res.get("scene_no_loop_map") or {}).items():
                if nl_val:
                    scene_no_loop_map[str(key)] = True
        except Exception as bl_exc:
            warn_msg = f"Blender headless falhou ({bl_exc}); fallback automático para Three.js + .glb."
            registrar_log(f"[VideoFactory] {warn_msg}")
            blender_warnings.append(warn_msg)
            blender_fallback_used = True
            chosen_engine = "threejs_glb"

    if chosen_engine == "threejs_glb":
        for role, model_path in resolve_active_3d_models(for_threejs=True).items():
            if not model_path or not os.path.isfile(model_path):
                continue
            ext = os.path.splitext(model_path)[1].lower() or ".glb"
            if ext == ".gltf":
                src_dir = os.path.dirname(model_path)
                dst_dir = os.path.join(assets_dir, f"model3d_{role}")
                if os.path.isdir(dst_dir):
                    shutil.rmtree(dst_dir, ignore_errors=True)
                shutil.copytree(src_dir, dst_dir)
                staged_models_3d[role] = f"model3d_{role}/{os.path.basename(model_path)}"
            else:
                fname = f"model3d_{role}{ext}"
                shutil.copyfile(model_path, os.path.join(assets_dir, fname))
                staged_models_3d[role] = fname

    broll_frames = measure_broll_frames({t: os.path.join(assets_dir, f) for t, f in staged_broll.items()}) if universal else {}
    used_renderer = primary_gl_renderer()
    last_log = ""
    final_sfx_events: List[Dict[str, Any]] = []

    with _LocalAssetServer(assets_dir) as asset_server:
        audio_url = f"{asset_server.base_url}/{audio_filename}"
        broll_urls = {
            tag: f"{asset_server.base_url}/{fname}" for tag, fname in staged_broll.items()
        }
        scene_video_urls = {
            k: f"{asset_server.base_url}/{fname}" for k, fname in staged_scene_videos.items()
        }
        models_3d_urls = {
            role: f"{asset_server.base_url}/{fname}" for role, fname in staged_models_3d.items()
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
            video_format=vfmt,
            broll_frames=broll_frames,
            broll_mode=broll_mode,
        )
        if scene_video_urls:
            props["sceneVideoMap"] = scene_video_urls
        if scene_clip_frames_map:
            props["sceneClipFramesMap"] = scene_clip_frames_map
        if scene_no_loop_map:
            props["sceneNoLoopMap"] = scene_no_loop_map
        if models_3d_urls:
            props["models3d"] = models_3d_urls
        if used_renderer in SOFTWARE_GL:
            props["lowFx"] = True
        with open(props_json_path, "w", encoding="utf-8") as handle:
            json.dump(props, handle, ensure_ascii=False, indent=2)

        if used_renderer not in SOFTWARE_GL:
            released = release_local_llm()
            if released:
                registrar_log(f"[VideoFactory] Memória da GPU liberada para o render: {', '.join(released)} descarregado.")

        ok, last_log = render_with_gpu_retry(
            composition_id=composition_id,
            output_mp4=output_mp4,
            props_json_path=props_json_path,
            gl_renderer=used_renderer,
            progress_callback=progress_callback,
            style_id=props.get("styleId") or "",
            duration_sec=props["durationInFrames"] / props["fps"],
        )

        if not ok and used_renderer != "swiftshader":
            registrar_log(
                f"[VideoFactory] Render Remotion com --gl={used_renderer} falhou para job={job_id}; tentando fallback --gl=swiftshader."
            )
            if progress_callback:
                progress_callback(10.0, "WebGL principal indisponível; alternando para fallback SwiftShader...")
            used_renderer = "swiftshader"
            if not props.get("lowFx"):
                props["lowFx"] = True
                with open(props_json_path, "w", encoding="utf-8") as handle:
                    json.dump(props, handle, ensure_ascii=False, indent=2)
            ok, last_log = _run_remotion_cli(
                composition_id=composition_id,
                output_mp4=output_mp4,
                props_json_path=props_json_path,
                gl_renderer="swiftshader",
                progress_callback=progress_callback,
                style_id=props.get("styleId") or "",
                duration_sec=props["durationInFrames"] / props["fps"],
            )

        # Se não veio capa 3D limpa do Blender e a composição for 3D, gera 1 frame puro 3D (cleanBackgroundOnly=True) para a capa!
        if ok and not clean_cover_override and composition_id == "ProjectZomboid3D":
            clean_bg_jpg = os.path.join(job_dir, "_clean_3d_cover_bg.jpg")
            clean_props_path = os.path.join(job_dir, "_clean_3d_cover_props.json")
            clean_props = dict(props)
            clean_props["cleanBackgroundOnly"] = True
            clean_props["audioSrc"] = ""
            clean_props["sfxEvents"] = []
            with open(clean_props_path, "w", encoding="utf-8") as h_cp:
                json.dump(clean_props, h_cp, ensure_ascii=False)
            # Prefere o ponto central de uma cena de ação (sem chart_data, com moodles/alerta)
            scenes_list = props.get("scenes") or []
            action_candidates = [
                sc for sc in scenes_list
                if isinstance(sc, dict) and not (sc.get("chart_data") or [])
            ]
            chosen_sc = next(
                (sc for sc in action_candidates if sc.get("moodles") or sc.get("visual_type") == "alert"),
                action_candidates[0] if action_candidates else None,
            )
            if chosen_sc:
                mid_f = max(
                    1,
                    int(chosen_sc.get("start_frame") or 0)
                    + max(1, int(chosen_sc.get("duration_frames") or 30) // 2),
                )
            else:
                mid_f = max(15, int(props.get("durationInFrames", 90) * 0.45))
            npx_bin = _resolve_npx_executable()
            r_clean = subprocess.run(
                [
                    npx_bin, "remotion", "still", "src/index.ts", composition_id,
                    clean_bg_jpg, f"--props={clean_props_path}", f"--frame={mid_f}",
                    "--image-format=jpeg", "--jpeg-quality=92", f"--gl={used_renderer}", "--log=error", *_browser_args(),
                ],
                cwd=REMOTION_STUDIO_DIR,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                env=_remotion_env(),
                check=False,
            )
            if r_clean.returncode == 0 and os.path.isfile(clean_bg_jpg) and os.path.getsize(clean_bg_jpg) > 0:
                clean_cover_override = clean_bg_jpg

    if not ok:
        raise RuntimeError(
            f"Remotion falhou ao renderizar {composition_id} (--gl={used_renderer}). Últimas linhas:\n{last_log}"
        )

    if universal:
        if progress_callback:
            progress_callback(96.0, "Auto-QA: conferindo todos os quadros do vídeo final...")
        auto_qa_report = audit_universal_render(output_mp4, props)

    previews = extract_preview_frames(output_mp4, job_dir, count=3)

    # Headline curta de alto CTR sem cortar palavras no meio da frase
    thumb_headline, thumb_sub_badge = _build_thumbnail_copy(script, channel)
    thumb_moodles: List[str] = []
    for s in script.get("scenes") or []:
        for m in [] if universal else s.get("moodles") or []:
            if m and m not in thumb_moodles:
                thumb_moodles.append(str(m))
        if len(thumb_moodles) >= 3:
            break

    sub_badge = thumb_sub_badge

    thumbnail_path = os.path.join(job_dir, "thumbnail.jpg")
    cover_vertical_path = ""

    if universal:
        cover = os.path.join(job_dir, "cover_vertical.jpg") if vfmt == "short_9_16" else thumbnail_path
        ready = _render_universal_cover(props, cover, used_renderer)
        if vfmt == "short_9_16":
            cover_vertical_path = cover if ready else generate_youtube_thumbnail(output_mp4, cover, width=1080, height=1920)
        if vfmt == "short_9_16" or not ready:
            thumbnail_path = generate_youtube_thumbnail(video_mp4=output_mp4, output_jpg=thumbnail_path)
    elif vfmt == "short_9_16":
        cover_vertical_path = render_thumbnail_still(
            video_mp4=output_mp4,
            output_jpg=os.path.join(job_dir, "cover_vertical.jpg"),
            headline=thumb_headline,
            sub_badge=sub_badge,
            visual_preset=resolved_preset,
            video_format="short_9_16",
            moodles=thumb_moodles[:3],
            gl_renderer=used_renderer,
            clean_bg_image_path=clean_cover_override or None,
        )
        # Gera também thumbnail.jpg 1280x720 para preview uniforme na UI
        thumbnail_path = generate_youtube_thumbnail(
            video_mp4=output_mp4,
            output_jpg=thumbnail_path,
        )
    else:
        thumbnail_path = render_thumbnail_still(
            video_mp4=output_mp4,
            output_jpg=thumbnail_path,
            headline=thumb_headline,
            sub_badge=sub_badge,
            visual_preset=resolved_preset,
            video_format="long_16_9",
            moodles=thumb_moodles[:3],
            gl_renderer=used_renderer,
            clean_bg_image_path=clean_cover_override or None,
        )

    return {
        "output_mp4": output_mp4,
        "previews": previews,
        "thumbnail_path": thumbnail_path,
        "cover_vertical_path": cover_vertical_path,
        "props_json_path": props_json_path,
        "gl_renderer": used_renderer,
        "render_engine_used": chosen_engine,
        "blender_fallback_used": blender_fallback_used,
        "blender_warnings": blender_warnings,
        "physics_validation_report": physics_validation_report if "physics_validation_report" in locals() else {},
        "auto_qa_report": auto_qa_report if "auto_qa_report" in locals() else {},
        "duration_in_frames": props["durationInFrames"],
        "fps": props["fps"],
        "aspect_ratio": props["aspectRatio"],
        "video_format": vfmt,
        "visual_preset": "" if universal else resolved_preset["id"],
        "visual_preset_config": resolved_preset,
        "sfx_events_count": len(final_sfx_events),
        "sfx_events": [
            {k: v for k, v in ev.items() if k != "src"} for ev in final_sfx_events
        ],
    }


def _run_remotion_still_cli(
    output_jpg: str,
    props_json_path: str,
    gl_renderer: str = "angle",
    timeout: int = 180,
    composition_id: str = "ThumbnailStill",
    extra_args: Tuple[str, ...] = (),
    style_id: str = "",
) -> Tuple[bool, str]:
    npx_bin = _resolve_npx_executable()
    cmd = [
        npx_bin,
        "remotion",
        "still",
        "src/index.ts",
        composition_id,
        output_jpg,
        f"--props={props_json_path}",
        "--image-format=jpeg",
        "--jpeg-quality=90",
        f"--gl={gl_renderer}",
        "--log=error",
        *_browser_args(),
        *extra_args,
    ]
    env = _remotion_env(style_id)

    res = subprocess.run(
        cmd,
        cwd=REMOTION_STUDIO_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=env,
        check=False,
    )
    ok = res.returncode == 0 and os.path.isfile(output_jpg) and os.path.getsize(output_jpg) > 0
    return ok, (res.stderr or res.stdout or "").strip()[-400:]


def _render_universal_cover(props: Dict[str, Any], output_jpg: str, gl_renderer: str) -> bool:
    """Capa do template universal: a primeira cena já montada, sem legenda, na própria composição."""
    cover_props = {**props, "captions": [], "audioSrc": "", "sfxEvents": [], "showSafeArea": False}
    props_path = os.path.join(os.path.dirname(output_jpg), "cover_props.json")
    with open(props_path, "w", encoding="utf-8") as handle:
        json.dump(cover_props, handle, ensure_ascii=False)
    first = props["scenes"][0]
    frame = first["start_frame"] + int(first["duration_frames"] * 0.9)
    args = [f"--frame={frame}"]
    if props["videoFormat"] != "short_9_16":
        args.append(f"--scale={2 / 3}")  # 1920×1080 -> 1280×720, padrão de thumbnail do YouTube
    ok, log = _run_remotion_still_cli(
        output_jpg, props_path, gl_renderer=gl_renderer, composition_id="UniversalStyleVideo", extra_args=tuple(args),
        style_id=props.get("styleId") or "",
    )
    if not ok:
        registrar_log(f"[VideoFactory] Capa do estilo universal falhou; usando quadro do vídeo: {log}")
    return ok


_DANGLING_PT_WORDS = {
    "a", "o", "as", "os", "e", "ou", "de", "da", "do", "das", "dos",
    "em", "no", "na", "nos", "nas", "por", "para", "pra", "com", "sem",
    "que", "se", "te", "me", "lhe", "um", "uma", "uns", "umas", "ao", "à",
}


def _build_thumbnail_copy(script: Dict[str, Any], channel: Dict[str, Any]) -> Tuple[str, str]:
    """Gera (headline_capa, sub_badge_limpo) em PT-BR sem truncar frases no meio nem vazar nome de preset."""
    raw_title = str(script.get("title") or "").strip()
    channel_name = str(channel.get("nome") or "DESTAQUE").strip()
    nicho = str(channel.get("nicho") or "").strip()

    # Extrai eventual sufixo "no <Jogo/Tema>" para usar como badge limpo e deixar a headline mais forte
    sub_badge = ""
    core_title = raw_title
    m_context = re.search(r"\b(?:no|na|em|do|da)\s+([A-ZÁÉÍÓÚÂÊÔÃÕ][A-Za-zÀ-ÿ0-9]+(?:\s+[A-ZÁÉÍÓÚÂÊÔÃÕ][A-Za-zÀ-ÿ0-9]+){0,2})\s*$", raw_title)
    if m_context and len(raw_title) > 28:
        sub_badge = m_context.group(1).strip().upper()
        candidate_core = raw_title[:m_context.start()].strip(" :-–—|,")
        if len(candidate_core.split()) >= 3:
            core_title = candidate_core

    if not sub_badge:
        sub_badge = (nicho or channel_name or "DESTAQUE").split(",")[0].strip().upper()[:28]

    clean_words = [w for w in re.sub(r"[|:\-–—]+", " ", core_title or channel_name).split() if w]
    # Permite até 12 palavras / 72 chars para preservar o título completo sem decepar número/substantivo final
    chosen = clean_words[:12]
    while len(chosen) > 3 and (
        chosen[-1].lower().strip(".,!?") in _DANGLING_PT_WORDS
        or bool(re.fullmatch(r"\d+", chosen[-1].strip(".,!?")))
    ):
        chosen.pop()

    headline = " ".join(chosen).strip().upper()
    if len(headline) > 72:
        while len(chosen) > 3 and len(" ".join(chosen)) > 72:
            chosen.pop()
        while len(chosen) > 3 and (
            chosen[-1].lower().strip(".,!?") in _DANGLING_PT_WORDS
            or bool(re.fullmatch(r"\d+", chosen[-1].strip(".,!?")))
        ):
            chosen.pop()
        headline = " ".join(chosen).strip().upper()

    return headline or "GUIA DEFINITIVO", sub_badge or "DESTAQUE"


def render_thumbnail_still(
    video_mp4: str,
    output_jpg: str,
    headline: str,
    sub_badge: str = "",
    visual_preset: Optional[Dict[str, Any]] = None,
    video_format: str = "long_16_9",
    moodles: Optional[List[str]] = None,
    gl_renderer: str = "angle",
    clean_bg_image_path: Optional[str] = None,
) -> str:
    """Renderiza capa profissional (1280x720 ou 1080x1920) via Remotion ThumbnailStill com fundo 3D 100% limpo."""
    vfmt = normalize_video_format(video_format)
    os.makedirs(os.path.dirname(output_jpg), exist_ok=True)
    ffmpeg, ffprobe = localizar_ferramentas()

    still_assets_dir = os.path.join(os.path.dirname(output_jpg), "_still_assets")
    os.makedirs(still_assets_dir, exist_ok=True)
    bg_frame_path = os.path.join(still_assets_dir, "bg_frame.jpg")
    still_props_path = os.path.join(os.path.dirname(output_jpg), f"still_props_{vfmt}.json")

    try:
        if clean_bg_image_path and os.path.isfile(clean_bg_image_path) and os.path.getsize(clean_bg_image_path) > 0:
            # Usa diretamente o frame 3D puro (sem HUD/legendas) vindo do Blender ou do still cleanBackgroundOnly
            shutil.copyfile(clean_bg_image_path, bg_frame_path)
        else:
            # Fallback: captura ponto central do MP4 recortando fora bordas de HUD/legendas
            capture_ts = 1.2
            try:
                res_dur = subprocess.run(
                    [
                        ffprobe, "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=noprint_wrappers=1:nokey=1", video_mp4,
                    ],
                    capture_output=True, text=True, timeout=20, check=False,
                )
                dur = float((res_dur.stdout or "").strip() or "0")
                if dur > 2.0:
                    capture_ts = round(dur * 0.48, 2)
            except Exception:
                pass

            vf_crop = (
                "crop=iw*0.92:ih*0.44:iw*0.04:ih*0.30,scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920"
                if vfmt == "short_9_16"
                else "crop=iw*0.86:ih*0.66:iw*0.07:ih*0.16,scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720"
            )
            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-ss",
                    f"{capture_ts:.2f}",
                    "-i",
                    video_mp4,
                    "-frames:v",
                    "1",
                    "-vf",
                    vf_crop,
                    "-q:v",
                    "3",
                    bg_frame_path,
                ],
                capture_output=True,
                timeout=45,
                check=False,
            )

        with _LocalAssetServer(still_assets_dir) as srv:
            bg_url = (
                f"{srv.base_url}/bg_frame.jpg"
                if os.path.isfile(bg_frame_path) and os.path.getsize(bg_frame_path) > 0
                else ""
            )
            still_props: Dict[str, Any] = {
                "headline": headline,
                "subBadge": sub_badge,
                "bgFrameSrc": bg_url,
                "visualPreset": visual_preset or {},
                "moodles": moodles or [],
                "videoFormat": vfmt,
            }
            with open(still_props_path, "w", encoding="utf-8") as handle:
                json.dump(still_props, handle, ensure_ascii=False, indent=2)

            ok, err_log = _run_remotion_still_cli(output_jpg, still_props_path, gl_renderer=gl_renderer)
            if not ok and gl_renderer != "swiftshader":
                ok, err_log = _run_remotion_still_cli(output_jpg, still_props_path, gl_renderer="swiftshader")

        if ok and os.path.isfile(output_jpg) and os.path.getsize(output_jpg) > 0:
            # Garante tamanho < 2 MB exigido pelo YouTube
            if os.path.getsize(output_jpg) >= 2 * 1024 * 1024:
                subprocess.run(
                    [
                        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                        "-i", output_jpg, "-q:v", "6", output_jpg,
                    ],
                    capture_output=True,
                    timeout=30,
                    check=False,
                )
            return output_jpg
        registrar_log(f"[VideoFactory] ThumbnailStill falhou ({vfmt}); aplicando fallback FFmpeg: {err_log}")
    except Exception as exc:
        registrar_log(f"[VideoFactory] Erro ao renderizar ThumbnailStill ({vfmt}); usando fallback FFmpeg: {exc}")
    finally:
        shutil.rmtree(still_assets_dir, ignore_errors=True)

    # Fallback garantido via FFmpeg nas dimensões exatas do formato
    target_w, target_h = (1080, 1920) if vfmt == "short_9_16" else (1280, 720)
    return generate_youtube_thumbnail(
        video_mp4=video_mp4,
        output_jpg=output_jpg,
        width=target_w,
        height=target_h,
    )


def generate_youtube_thumbnail(
    video_mp4: str,
    output_jpg: str,
    timeout: int = 60,
    width: int = 1280,
    height: int = 720,
) -> str:
    """Gera thumbnail JPEG (padrão 1280x720, < 2 MB) selecionando o frame visualmente mais rico do MP4."""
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
    vf_scale = f"scale={int(width)}:{int(height)}:force_original_aspect_ratio=increase,crop={int(width)}:{int(height)}"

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
