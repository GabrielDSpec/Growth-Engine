"""Clipes de movimento gerados por um MoMask local (`EricGuo5513/momask-codes`), opcional e desligado por padrão.

Não instala nada nem baixa modelos. O MoMask não traz servidor próprio: aqui se conversa com um serviço local
(`VF_MOMASK_URL`: `POST /generate` com `{"prompt", "seconds"}`, resposta em BVH) ou com um comando
(`VF_MOMASK_CLI`, com os marcadores `{prompt}`, `{out}` e `{seconds}`). O BVH vira `.glb` só de esqueleto no
Blender sem interface e fica em `remotion_studio/public/assets/animations/`, listado em `animations.json`.
Qualquer falha vira aviso, e o personagem segue com o movimento procedural do estúdio.
"""

import hashlib
import json
import os
import shlex
import subprocess
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from core.utils import registrar_log
from core.video_factory.asset_resolver import write_atomic
from core.video_factory.blender_renderer import find_blender_executable
from core.video_factory.gemini_files import flag_enabled
from core.video_factory.stage_contract import STAGE_ACTIONS

ROOT = Path(__file__).resolve().parents[2]
CONVERTER = ROOT / "blender_studio" / "bvh_to_glb.py"
DEFAULT_URL = "http://127.0.0.1:8189"
DEFAULT_TIMEOUT_SEC = 180
CLIP_SECONDS = 4.0
MAX_BVH_BYTES = 20 * 1024 * 1024
MAX_CLIPS_PER_JOB = 6
# O HumanML3D foi treinado com descrições em inglês. `idle` e os passos ficam com o movimento do próprio estúdio.
PROMPTS = {
    "run_to": "a person runs forward", "step_back": "a person steps backwards in fear", "hug_cling": "a person hugs someone tightly",
    "panic": "a person panics and waves both arms", "wave": "a person waves with the right hand", "point": "a person points forward with the right arm",
    "look_down": "a person looks down at the ground", "shock": "a person jumps back startled", "toss_prop": "a person throws an object away",
    "shower": "a person washes their head in the shower", "explain": "a person talks while gesturing with both hands", "celebrate": "a person jumps and celebrates",
    "fall": "a person falls on their back", "answer_phone": "a person picks up a phone and holds it to the ear", "listen_closely": "a person leans in and listens carefully",
    "inspect_prop": "a person bends slightly and examines an object", "open_door": "a person reaches forward and pushes a door open",
    "kneel": "a person kneels down", "injured_crouch": "an injured person crouches holding the stomach", "collapse": "a person collapses to the ground",
}
_ONCE = ("fall", "collapse", "kneel", "open_door", "toss_prop", "shock")

_lock = threading.RLock()


class MotionError(RuntimeError):
    """Falha esperada ao gerar um clipe (serviço fora do ar, Blender ausente, resposta inválida)."""


def animations_dir() -> Path:
    return Path(os.environ.get("VF_ANIM_DIR") or ROOT / "remotion_studio" / "public" / "assets" / "animations")


def load_manifest() -> List[Dict[str, Any]]:
    try:
        data = json.loads((animations_dir() / "animations.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    clips = data.get("clips") if isinstance(data, dict) else None
    return [c for c in clips or [] if isinstance(c, dict) and c.get("id") and c.get("file")]


def _register(entry: Dict[str, Any]) -> None:
    with _lock:
        clips = [c for c in load_manifest() if c["id"] != entry["id"]]
        body = json.dumps({"version": 1, "clips": [*clips, entry]}, ensure_ascii=False, indent=2) + "\n"
        write_atomic(animations_dir() / "animations.json", body.encode("utf-8"))


class MoMaskProvider:
    """Cliente do MoMask local com cache por conteúdo do pedido."""

    def __init__(self):
        self.enabled = flag_enabled("VF_MOMASK_ENABLED", False)
        self.url = (os.environ.get("VF_MOMASK_URL") or DEFAULT_URL).strip().rstrip("/")
        self.command = (os.environ.get("VF_MOMASK_CLI") or "").strip()
        try:
            self.timeout = max(5.0, float(os.environ.get("VF_MOMASK_TIMEOUT_SEC") or DEFAULT_TIMEOUT_SEC))
        except ValueError:
            self.timeout = float(DEFAULT_TIMEOUT_SEC)

    def _bvh(self, prompt: str, folder: Path) -> Path:
        """Arquivo BVH do pedido, pelo comando configurado ou pelo serviço HTTP."""
        target = folder / "motion.bvh"
        if self.command:
            values = {"{prompt}": prompt, "{out}": str(target), "{seconds}": str(CLIP_SECONDS)}
            # Sem shell: cada marcador ocupa o próprio argumento.
            args = [values.get(part, part) for part in (p.strip('"') for p in shlex.split(self.command, posix=False))]
            try:
                done = subprocess.run(args, capture_output=True, timeout=self.timeout)
            except (OSError, subprocess.SubprocessError) as exc:
                raise MotionError(f"comando do MoMask falhou: {exc}") from exc
            if done.returncode or not target.is_file():
                raise MotionError(f"comando do MoMask terminou sem BVH (código {done.returncode})")
            return target
        if not self.url.lower().startswith(("http://", "https://")):
            raise MotionError("VF_MOMASK_URL precisa começar com http:// ou https://")
        body = json.dumps({"prompt": prompt, "seconds": CLIP_SECONDS}).encode("utf-8")
        request = urllib.request.Request(f"{self.url}/generate", data=body, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read(MAX_BVH_BYTES + 1)
        except (urllib.error.URLError, OSError) as exc:
            raise MotionError(f"MoMask indisponível em {self.url}: {getattr(exc, 'reason', exc)}") from exc
        if len(raw) > MAX_BVH_BYTES or not raw.lstrip().startswith(b"HIERARCHY"):
            raise MotionError("a resposta do MoMask não é um BVH válido")
        target.write_bytes(raw)
        return target

    def _convert(self, bvh: Path, glb: Path) -> None:
        blender = find_blender_executable()
        if not blender:
            raise MotionError("Blender não encontrado para converter o BVH em GLB")
        args = [blender, "--background", "--factory-startup", "--python", str(CONVERTER), "--", str(bvh), str(glb)]
        try:
            subprocess.run(args, capture_output=True, timeout=self.timeout)
        except (OSError, subprocess.SubprocessError) as exc:
            raise MotionError(f"Blender falhou ao converter o BVH: {exc}") from exc
        if not glb.is_file() or glb.read_bytes()[:4] != b"glTF":
            raise MotionError("o Blender não gravou um GLB válido")

    def generate(self, action: str) -> Optional[str]:
        """Id do clipe da ação na biblioteca, do cache ou recém-gerado; None quando não dá. Nunca lança."""
        prompt = PROMPTS.get(action)
        if not self.enabled or action not in STAGE_ACTIONS or not prompt:
            return None
        clip_id = f"momask_{action}_{hashlib.sha256(prompt.encode('utf-8')).hexdigest()[:8]}"
        target = animations_dir() / f"{clip_id}.glb"
        try:
            if not target.is_file():
                with tempfile.TemporaryDirectory() as folder:
                    partial = Path(folder) / "motion.glb"
                    self._convert(self._bvh(prompt, Path(folder)), partial)
                    animations_dir().mkdir(parents=True, exist_ok=True)
                    write_atomic(target, partial.read_bytes())
            # `auto` falso: o clipe só entra no ator cujo `clip_map` o pede.
            _register({"id": clip_id, "file": target.name, "actions": [action], "auto": False, "loop": action not in _ONCE})
        except Exception as exc:  # noqa: BLE001 - o clipe é um extra: nenhuma falha pode parar a produção
            registrar_log(f"[VideoFactory] MoMask sem clipe para `{action}` ({exc}); seguindo com o movimento do estúdio.")
            return None
        return clip_id

    def fill_motions(self, scenes: List[Dict[str, Any]], progress: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
        """Liga um clipe a cada ação de ator `.glb` que ainda não tem um no `clip_map`. Desligado, não faz nada."""
        report: Dict[str, Any] = {"enabled": self.enabled, "clips": []}
        if not self.enabled:
            return report
        done: Dict[str, Optional[str]] = {}
        for scene in scenes:
            visual = scene.get("visual_elements") if isinstance(scene, dict) else None
            stage = visual.get("stage") if isinstance(visual, dict) else None
            if not isinstance(stage, dict):
                continue
            models = {a.get("id"): a for a in stage.get("actors") or [] if a.get("model_glb")}
            for action in stage.get("actions") or []:
                actor, name = models.get(action.get("actor")), action.get("do")
                if not actor or name not in PROMPTS or name in (actor.get("clip_map") or {}):
                    continue
                if name not in done:
                    # Depois de uma falha, as demais falhariam igual e só atrasariam o vídeo.
                    if None in done.values() or len(done) >= MAX_CLIPS_PER_JOB:
                        continue
                    if progress:
                        progress(f"Gerando movimento `{name}` no MoMask...")
                    done[name] = self.generate(name)
                if done[name]:
                    actor["clip_map"] = {**(actor.get("clip_map") or {}), name: done[name]}
        report["clips"] = [clip for clip in done.values() if clip]
        return report
