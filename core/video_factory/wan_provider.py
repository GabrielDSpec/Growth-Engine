"""Gancho e B-roll gerados pelo Wan 2.2 num ComfyUI local (opcional e desligado por padrão).

Não instala nada nem baixa modelos: só conversa por HTTP com um ComfyUI já em funcionamento.
Qualquer falha vira aviso e a produção segue com o render normal, sem clipe.
"""

import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.utils import registrar_log
from core.video_factory.gemini_files import flag_enabled
from core.video_factory.storage import render_root_path
from core.video_factory.style_registry import get_style

DEFAULT_URL = "http://127.0.0.1:8188"
DEFAULT_MODEL = "wan2.2_ti2v_5b_fp8"
DEFAULT_TIMEOUT_SEC = 180
WAN_MODES = ("hook_only", "broll_scenes")
WORKFLOW_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "workflows", "wan22_ti2v_5b.json")
HTTP_TIMEOUT_SEC = 15
CONNECT_TIMEOUT_SEC = 3
POLL_SEC = 2.0
# 81 quadros a 24 fps (3,4 s): o modelo exige 4n + 1 e o clipe entra em ciclo na cena.
CLIP_FRAMES = 81
SIZES = {"9:16": (704, 1280), "16:9": (1280, 704)}
MAX_CLIP_BYTES = 200 * 1024 * 1024
VIDEO_EXTENSIONS = (".mp4", ".webm", ".mov")
# Famílias em que o clipe vira fundo vivo atrás dos elementos; nas demais ele ocupa a cena inteira.
BACKDROP_FAMILIES = {"cinema_abstract", "editorial_collage"}

NEGATIVE_PROMPT = (
    "text, letters, subtitles, captions, watermark, logo, user interface, blurry, low quality, jpeg artifacts, "
    "deformed hands, extra fingers, extra limbs, static frame, overexposed"
)
FAMILY_LOOK = {
    "editorial_collage": "documentary footage, natural light, muted editorial colors",
    "board_lineart": "clean minimal scene, soft neutral background",
    "character_2d": "flat 2D animated illustration, clean outlines, vivid colors",
    "data_maps_hud": "clean technical visualization, precise lighting",
    "webgl_3d": "stylized 3D animated render, soft global illumination, rich colors",
    "cinema_abstract": "cinematic film still, volumetric light, atmospheric depth",
}


class WanError(RuntimeError):
    """Falha esperada ao gerar um clipe (serviço fora do ar, tempo esgotado, resposta inválida)."""


def normalize_wan_mode(raw: Any) -> str:
    """Escolha do job: `off`, `hook_only`, `broll_scenes` ou vazio (segue o servidor)."""
    mode = str(raw or "").strip().lower()
    return mode if mode in (*WAN_MODES, "off") else ""


def build_visual_prompt(scene: Dict[str, Any], style_id: Any) -> str:
    """Descreve a cena para o modelo: manchete e fala do roteiro mais o acabamento do estilo."""
    style = get_style(style_id)
    visual = scene.get("visual_elements") if isinstance(scene.get("visual_elements"), dict) else {}
    headline = " ".join(str(visual.get("headline") or scene.get("headline") or "").split())[:120]
    narration = " ".join(str(scene.get("narration") or "").split())[:360]
    subject = ". ".join(part.rstrip(". ") for part in (headline, narration) if part)
    palette = style["palette"]
    return (
        f"{subject}. {FAMILY_LOOK[style['family']]}, dominant colors {palette['bg']} and {palette['accent']}. "
        "One continuous shot, slow camera push in, main subject centered, calm upper and lower thirds for overlays, no text."
    )


class ComfyHttp:
    """Base HTTP do ComfyUI local, usada pelo Wan 2.2 e pelas texturas (`comfy_assets`)."""

    EXTENSIONS: Tuple[str, ...] = VIDEO_EXTENSIONS
    OUTPUT_NOUN = "vídeo"

    def __init__(self, url: str, timeout: float = DEFAULT_TIMEOUT_SEC, poll_sec: float = POLL_SEC):
        self.url = (url or DEFAULT_URL).strip().rstrip("/")
        self.timeout = timeout
        self.poll_sec = poll_sec
        self.queued = False

    # -- HTTP -----------------------------------------------------------------

    def _open(self, path: str, body: Optional[Dict[str, Any]] = None, timeout: float = HTTP_TIMEOUT_SEC) -> bytes:
        if not self.url.lower().startswith(("http://", "https://")):
            raise WanError("a URL do ComfyUI precisa começar com http:// ou https://")
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(f"{self.url}{path}", data=data, headers={"Content-Type": "application/json"} if data else {})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read(MAX_CLIP_BYTES + 1)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:240]
            raise WanError(f"ComfyUI respondeu HTTP {exc.code}: {detail}") from exc
        except OSError as exc:
            raise WanError(f"ComfyUI indisponível em {self.url}: {getattr(exc, 'reason', exc)}") from exc
        if len(raw) > MAX_CLIP_BYTES:
            raise WanError("arquivo maior que o limite aceito")
        return raw

    def _json(self, path: str, body: Optional[Dict[str, Any]] = None, timeout: float = HTTP_TIMEOUT_SEC) -> Dict[str, Any]:
        try:
            parsed = json.loads(self._open(path, body, timeout) or b"{}")
        except ValueError as exc:
            raise WanError("ComfyUI devolveu uma resposta que não é JSON") from exc
        return parsed if isinstance(parsed, dict) else {}

    # -- Fila -----------------------------------------------------------------

    def queue(self, workflow: Dict[str, Any]) -> str:
        queued = self._json("/prompt", {"prompt": workflow, "client_id": "growth-engine"})
        prompt_id = str(queued.get("prompt_id") or "")
        if not prompt_id:
            raise WanError("ComfyUI não aceitou o fluxo")
        self.queued = True
        return prompt_id

    def download(self, item: Dict[str, Any]) -> bytes:
        query = urllib.parse.urlencode({"filename": item["filename"], "subfolder": item.get("subfolder") or "", "type": item.get("type") or "output"})
        return self._open(f"/view?{query}", timeout=60)

    def free(self) -> bool:
        """Tira os modelos da VRAM antes do render. Falha só vira aviso."""
        try:
            self._open("/free", {"unload_models": True, "free_memory": True})
        except WanError as exc:
            registrar_log(f"[VideoFactory] ComfyUI não liberou a VRAM: {exc}")
            return False
        return True

    def release(self) -> None:
        """`/free` só quando este cliente pôs algo na fila."""
        if self.queued:
            self.queued = False
            self.free()

    @classmethod
    def _output_file(cls, entry: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Primeiro arquivo do tipo esperado nas saídas, seja qual for o nó que o gravou (`images`, `gifs`, `videos`)."""
        for output in (entry.get("outputs") or {}).values():
            for files in output.values() if isinstance(output, dict) else ():
                for item in files if isinstance(files, list) else ():
                    if isinstance(item, dict) and str(item.get("filename") or "").lower().endswith(cls.EXTENSIONS):
                        return item
        return None

    def _wait(self, prompt_id: str, deadline: float) -> Dict[str, Any]:
        while time.monotonic() < deadline:
            entry = self._json(f"/history/{urllib.parse.quote(prompt_id)}").get(prompt_id)
            if entry:
                if (entry.get("status") or {}).get("status_str") == "error":
                    raise WanError("ComfyUI falhou ao executar o fluxo (confira nós e modelos instalados)")
                found = self._output_file(entry)
                if found:
                    return found
                if (entry.get("status") or {}).get("completed"):
                    raise WanError(f"ComfyUI terminou sem gravar {self.OUTPUT_NOUN}")
            time.sleep(self.poll_sec)
        try:
            self._json("/queue", {"delete": [prompt_id]})
        except WanError:
            pass
        raise WanError(f"tempo esgotado após {self.timeout:.0f}s")


def fill_workflow(path: str, values: Dict[str, Any]) -> Dict[str, Any]:
    """Lê o fluxo e troca os marcadores `%NOME%`."""

    def fill(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: fill(v) for k, v in node.items()}
        if isinstance(node, list):
            return [fill(v) for v in node]
        return values.get(node, node) if isinstance(node, str) else node

    try:
        with open(path, "r", encoding="utf-8") as handle:
            return fill(json.load(handle))
    except (OSError, ValueError) as exc:
        raise WanError(f"fluxo do ComfyUI ilegível ({path}): {exc}") from exc


class Wan22Provider(ComfyHttp):
    """Cliente do ComfyUI com cache local por conteúdo do pedido."""

    def __init__(self, mode: Any = None, cache_dir: Optional[str] = None, poll_sec: float = POLL_SEC):
        chosen = normalize_wan_mode(mode)
        env_mode = normalize_wan_mode(os.environ.get("VF_WAN_MODE"))
        self.enabled = chosen != "off" and (bool(chosen) or flag_enabled("VF_WAN_ENABLED", False))
        self.mode = chosen if chosen in WAN_MODES else env_mode if env_mode in WAN_MODES else "hook_only"
        super().__init__(os.environ.get("VF_WAN_COMFY_URL") or DEFAULT_URL, poll_sec=poll_sec)
        self.model = (os.environ.get("VF_WAN_MODEL") or DEFAULT_MODEL).strip()
        self.workflow_path = (os.environ.get("VF_WAN_WORKFLOW") or "").strip().strip('"') or WORKFLOW_PATH
        try:
            self.timeout = max(5.0, float(os.environ.get("VF_WAN_TIMEOUT_SEC") or DEFAULT_TIMEOUT_SEC))
        except ValueError:
            self.timeout = float(DEFAULT_TIMEOUT_SEC)
        self.cache_dir = cache_dir or os.path.join(render_root_path(), "_wan_cache")

    # -- Pedido ---------------------------------------------------------------

    def cache_key(self, prompt: str, style_id: str, aspect_ratio: str) -> str:
        return hashlib.sha256(json.dumps([prompt, style_id, aspect_ratio, self.model, self.workflow_path != WORKFLOW_PATH]).encode("utf-8")).hexdigest()[:32]

    def build_workflow(self, prompt: str, aspect_ratio: str, seed: int) -> Dict[str, Any]:
        """Preenche os marcadores `%NOME%` do fluxo; serve também para um fluxo próprio em `VF_WAN_WORKFLOW`."""
        width, height = SIZES.get(aspect_ratio, SIZES["9:16"])
        values = {
            "%PROMPT%": prompt, "%NEGATIVE%": NEGATIVE_PROMPT, "%WIDTH%": width, "%HEIGHT%": height, "%LENGTH%": CLIP_FRAMES, "%SEED%": seed,
            "%MODEL%": self.model if self.model.lower().endswith((".safetensors", ".gguf")) else f"{self.model}.safetensors",
        }

        return fill_workflow(self.workflow_path, values)

    def generate(self, prompt: str, style_id: str, aspect_ratio: str) -> str:
        """Caminho do clipe pronto, do cache ou recém-gerado. Lança `WanError` se não der certo."""
        key = self.cache_key(prompt, style_id, aspect_ratio)
        target = os.path.join(self.cache_dir, f"{key}.mp4")
        if os.path.isfile(target) and os.path.getsize(target) > 0:
            return target
        deadline = time.monotonic() + self.timeout
        self._json("/system_stats", timeout=CONNECT_TIMEOUT_SEC)
        prompt_id = self.queue(self.build_workflow(prompt, aspect_ratio, int(key[:8], 16)))
        blob = self.download(self._wait(prompt_id, deadline))
        # MP4/MOV trazem `ftyp` no início; WebM começa com a marca EBML.
        if blob[4:8] != b"ftyp" and blob[:4] != b"\x1aE\xdf\xa3":
            raise WanError("o arquivo recebido não é um vídeo válido")
        os.makedirs(self.cache_dir, exist_ok=True)
        partial = f"{target}.{os.getpid()}.part"
        with open(partial, "wb") as handle:
            handle.write(blob)
        os.replace(partial, target)
        return target

    # -- Roteiro --------------------------------------------------------------

    def scenes_to_generate(self, scenes: List[Dict[str, Any]], style_id: str, available: Dict[str, str]) -> List[Tuple[int, Dict[str, Any]]]:
        """Cenas que ganham clipe: a abertura e, em `broll_scenes`, as marcadas e as de fundo vivo. Clipe do canal tem prioridade."""
        backdrop = get_style(style_id)["family"] in BACKDROP_FAMILIES
        chosen = []
        for index, scene in enumerate(scenes):
            tag = str(scene.get("broll_tag") or "").strip()
            has_stage = bool((scene.get("visual_elements") or {}).get("stage"))
            wanted = index == 0 or (self.mode == "broll_scenes" and (bool(tag) or (backdrop and not has_stage)))
            if wanted and not (tag and available.get(tag)):
                chosen.append((index, scene))
        return chosen

    def fill_broll(
        self,
        scenes: List[Dict[str, Any]],
        style_id: str,
        aspect_ratio: str,
        broll_files: Dict[str, str],
        progress: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        """Mapa de B-roll com os clipes novos em `scene_{id}`. Nunca lança: sem clipe, devolve o mapa recebido."""
        files = dict(broll_files)
        report: Dict[str, Any] = {"enabled": self.enabled, "mode": self.mode, "status": "desligado", "clips": [], "warning": ""}
        if not self.enabled:
            return {"files": files, "report": report}
        report["status"] = "ok"
        try:
            pending = self.scenes_to_generate(scenes, style_id, files)
            for done, (index, scene) in enumerate(pending):
                if progress:
                    progress(f"Gerando clipe {done + 1}/{len(pending)} no Wan 2.2...")
                scene_id = str(scene.get("id") or f"cena_{index + 1}")
                files[f"scene_{scene_id}"] = self.generate(build_visual_prompt(scene, style_id), style_id, aspect_ratio)
                report["clips"].append(scene_id)
        except Exception as exc:  # noqa: BLE001 - o clipe é um extra: nenhuma falha pode parar a produção
            # Se uma cena falhou, as próximas falhariam igual e só atrasariam o vídeo.
            report.update(status="sem_clipe" if not report["clips"] else "parcial", warning=str(exc)[:300])
            registrar_log(f"[VideoFactory] Wan 2.2 sem clipe ({exc}); seguindo com o render padrão.")
        return {"files": files, "report": report}
