"""Texturas e sprites gerados num ComfyUI local (opcional e desligado por padrão, `VF_COMFY_ASSETS=1`).

Textura: miolo das peças com `surface_detail`. Sprite: prop 2D sem desenho próprio, com o fundo recortado. Tudo fica em
`assets/generated/textures/`, e o que já está lá não volta ao ComfyUI. Sem serviço ou com erro, o palco segue com o
`surface_detail` e os ícones.

Ordem da VRAM: Ollama solta os modelos (`keep_alive: 0`), o lote roda no ComfyUI, `POST /free`, e só então o render.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from core.utils import registrar_log
from core.video_factory import asset_registry
from core.video_factory.asset_resolver import style_family, write_atomic
from core.video_factory.gemini_files import flag_enabled
from core.video_factory.llm_resolver import release_local_llm
from core.video_factory.prop_names import search_terms
from core.video_factory.wan_provider import CONNECT_TIMEOUT_SEC, DEFAULT_URL, ComfyHttp, WanError, fill_workflow

WORKFLOW_VERSION = "1"
WORKFLOW_DIR = Path(__file__).resolve().parent / "workflows"
PUBLIC_PREFIX = "assets/generated/textures"
DEFAULT_MODEL = "v1-5-pruned-emaonly-fp16.safetensors"
DEFAULT_BG_MODEL = "birefnet.safetensors"
DEFAULT_TIMEOUT_SEC = 180.0
MAX_SIDE = 512
# Lado da textura gravada: nos pixelados, poucos pixels grandes.
TEXTURE_SIDE = {"minecraft": 64, "ps1": 128, "ps2": 256}
PIXELATED = ("minecraft", "ps1")

STYLE_LOOK = {
    "minecraft": "pixel art, blocky voxel game texture, flat colors",
    "ps1": "PlayStation 1 game texture, low resolution pixel art",
    "ps2": "PlayStation 2 game texture, soft hand painted",
}
DEFAULT_LOOK = "clean stylized illustration, flat colors"
SUBJECTS = {
    "frame_art": "landscape painting of hills and a river, full canvas, no frame",
    "window_panes": "daytime view of sky, clouds and distant hills",
    "stars": "deep space starfield with a faint nebula",
    "gauges": "front view of an industrial control panel with round analog dials",
}
LIGHTING = {
    "moonlit": "night, moonlight", "dim_industrial": "dim industrial light", "warm_indoor": "warm indoor light",
    "bright_clinical": "bright white light", "daylight": "daylight", "alarm_tint": "red alarm light",
}
NEGATIVE_PROMPT = "nsfw, nude, person, people, face, text, letters, watermark, logo, blurry, low quality"


class _Comfy(ComfyHttp):
    EXTENSIONS = (".png",)
    OUTPUT_NOUN = "imagem"


def enabled() -> bool:
    return flag_enabled("VF_COMFY_ASSETS", False)


def textures_dir() -> Path:
    return asset_registry.generated_dir() / "textures"


def client() -> _Comfy:
    try:
        timeout = max(5.0, float(os.environ.get("VF_COMFY_TIMEOUT_SEC") or DEFAULT_TIMEOUT_SEC))
    except ValueError:
        timeout = DEFAULT_TIMEOUT_SEC
    return _Comfy(os.environ.get("VF_COMFY_URL") or os.environ.get("VF_WAN_COMFY_URL") or DEFAULT_URL, timeout=timeout, poll_sec=1.0)


def _model() -> str:
    return (os.environ.get("VF_COMFY_MODEL") or DEFAULT_MODEL).strip()


def request(kind: str, prompt: str, style_id: str) -> Dict[str, Any]:
    """Pedido com chave determinística: o mesmo prompt, modelo, fluxo, semente e estilo dão o mesmo arquivo."""
    model = _model() if kind == "texture" else f"{_model()}+{os.environ.get('VF_COMFY_BG_MODEL') or DEFAULT_BG_MODEL}"
    seed = int(hashlib.sha256(f"{prompt}|{style_id}".encode("utf-8")).hexdigest()[:8], 16)
    raw = json.dumps([prompt, model, WORKFLOW_VERSION, seed, style_id], ensure_ascii=False)
    return {
        "key": hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32], "kind": kind, "prompt": prompt, "model": model,
        "workflow_version": WORKFLOW_VERSION, "seed": seed, "style": style_id,
    }


def texture_prompt(detail: str, lighting: str, place: str, style_id: str) -> str:
    parts = (SUBJECTS[detail], LIGHTING.get(lighting, ""), place.replace("_", " "), STYLE_LOOK.get(style_id, DEFAULT_LOOK))
    return ", ".join(p for p in parts if p)


def sprite_prompt(kind: str, style_id: str) -> str:
    terms = search_terms(kind)
    name = (terms[0] if terms else kind).replace("_", " ")
    return f"a single {name}, whole object centered, plain white background, {STYLE_LOOK.get(style_id, DEFAULT_LOOK)}, bold outline"


def _ref(spec: Dict[str, Any]) -> str:
    return f"{PUBLIC_PREFIX}/{spec['key']}.png"


def cached(spec: Dict[str, Any]) -> str:
    base = textures_dir() / spec["key"]
    image, meta = base.with_suffix(".png"), base.with_suffix(".json")
    return _ref(spec) if meta.is_file() and image.is_file() and image.stat().st_size > 0 else ""


def _finish(blob: bytes, spec: Dict[str, Any]) -> bytes:
    """Valida o PNG e o deixa no tamanho do estilo; sprite precisa sair de fato recortado."""
    from PIL import Image

    try:
        with Image.open(io.BytesIO(blob)) as opened:
            if opened.format != "PNG":
                raise WanError("o arquivo recebido não é um PNG")
            image = opened.convert("RGBA" if spec["kind"] == "sprite" else "RGB")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise WanError(f"imagem ilegível: {exc}") from exc
    if spec["kind"] == "sprite":
        alpha = image.getchannel("A")
        w, h = image.size
        corners = [alpha.getpixel(at) for at in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))]
        box = alpha.point(lambda a: 255 if a > 16 else 0).getbbox()
        if not box or sum(1 for a in corners if a > 16) > 1:
            raise WanError("o recorte do fundo falhou")
        image = image.crop(box)
    side = MAX_SIDE if spec["kind"] == "sprite" else TEXTURE_SIDE.get(spec["style"], MAX_SIDE)
    image.thumbnail((side, side), Image.NEAREST if spec["style"] in PIXELATED else Image.LANCZOS)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def generate(comfy: ComfyHttp, spec: Dict[str, Any]) -> str:
    """Gera um arquivo e o registra como rascunho. Lança `WanError`."""
    workflow = fill_workflow(str(WORKFLOW_DIR / f"comfy_{spec['kind']}.json"), {
        "%PROMPT%": spec["prompt"], "%NEGATIVE%": NEGATIVE_PROMPT, "%SEED%": spec["seed"], "%WIDTH%": MAX_SIDE, "%HEIGHT%": MAX_SIDE,
        "%MODEL%": _model(), "%BG_MODEL%": (os.environ.get("VF_COMFY_BG_MODEL") or DEFAULT_BG_MODEL).strip(),
    })
    deadline = time.monotonic() + comfy.timeout
    blob = _finish(comfy.download(comfy._wait(comfy.queue(workflow), deadline)), spec)
    base = textures_dir() / spec["key"]
    write_atomic(base.with_suffix(".png"), blob)
    # O registro vai por último: sem ele a imagem não conta como pronta.
    asset_registry.write_json(base.with_suffix(".json"), {**spec, "status": "draft"})
    return _ref(spec)


def _wanted(scenes: Sequence[Dict[str, Any]], style_id: str) -> List[tuple]:
    """`(alvo, campo, pedido)` do que a produção usaria; limpa ligações de execuções anteriores."""
    flat = style_family(style_id) == "2d"
    found: List[tuple] = []
    for scene in scenes:
        stage = ((scene.get("visual_elements") or {}).get("stage")) or {}
        set_3d = stage.get("set_3d") or {}
        for anchor in set_3d.get("anchors") or ():
            anchor.pop("texture", None)
            detail = anchor.get("surface_detail")
            if detail in SUBJECTS:
                prompt = texture_prompt(detail, str(set_3d.get("lighting") or ""), str(set_3d.get("place") or ""), style_id)
                found.append((anchor, "texture", request("texture", prompt, style_id)))
        for prop in stage.get("props") or ():
            prop.pop("sprite", None)
            if flat and prop.get("source") in ("svg_icon", "missing"):
                found.append((prop, "sprite", request("sprite", sprite_prompt(prop["kind"], style_id), style_id)))
    return found


def prepare_comfy_assets(scenes: Sequence[Dict[str, Any]], style_id: Any = None, progress: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
    """Liga texturas e sprites às peças do palco. Nunca lança: sem ComfyUI, fica o desenho por código."""
    report: Dict[str, Any] = {"textures": 0, "sprites": 0, "generated": 0, "warning": ""}
    try:
        wanted = _wanted(scenes, str(style_id or "").strip().lower())
        if not enabled():
            return report
        pending = {spec["key"]: spec for _, _, spec in wanted if not cached(spec)}
        if pending:
            comfy = client()
            try:
                comfy._json("/system_stats", timeout=CONNECT_TIMEOUT_SEC)
                release_local_llm()
                for done, spec in enumerate(pending.values()):
                    if progress:
                        progress(f"Gerando imagem {done + 1}/{len(pending)} no ComfyUI...")
                    generate(comfy, spec)
                    report["generated"] += 1
            except Exception as exc:  # noqa: BLE001 - imagem é um extra: nenhuma falha para a produção
                # O que faltar cairia no mesmo erro; o lote para aqui.
                report["warning"] = str(exc)[:300]
                registrar_log(f"[VideoFactory] ComfyUI sem imagem ({exc}); seguindo com o desenho por código.")
            finally:
                comfy.release()
        for target, field, spec in wanted:
            ref = cached(spec)
            if ref:
                target[field] = ref
                report[f"{field}s"] += 1
    except Exception as exc:  # noqa: BLE001
        report["warning"] = str(exc)[:300]
        registrar_log(f"[VideoFactory] Texturas do ComfyUI ignoradas: {exc}")
    return report
