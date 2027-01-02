"""Imagens do estilo `pixar_3d`: uma por cena, num ComfyUI local, só em SFW.

Não há tier, LoRA nem checkpoint configurável, e nada do estúdio privado é lido (persona, banco ou `settings.local.json`).
Tudo fica na raiz do HD externo. Sem HD ou sem ComfyUI o job para com uma mensagem; as imagens prontas ficam na pasta do
job e a retomada só gera o que falta.

Ordem da VRAM: o LLM descreve as cenas, o Ollama solta os modelos (`keep_alive: 0`), o lote roda no ComfyUI, `POST /free`,
e só então o render.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from core.video_factory import storage
from core.video_factory.asset_resolver import write_atomic
from core.video_factory.llm_resolver import release_local_llm
from core.video_factory.wan_provider import CONNECT_TIMEOUT_SEC, DEFAULT_URL, ComfyHttp, WanError, fill_workflow

CHECKPOINT = "DreamShaperXL_Turbo_V2-SFW.safetensors"
WORKFLOW_PATH = Path(__file__).resolve().parent / "workflows" / "comfy_pixar.json"
WORKFLOW_VERSION = "1"
START_HINT = r"C:\AI\subir_comfyui_amd.bat"
SIZES = {"short_9_16": (768, 1344), "long_16_9": (1344, 768)}
# A primeira carga do checkpoint a partir do HD externo passa de um minuto.
IMAGE_TIMEOUT_SEC = 600.0
STYLE_PREFIX = "3d animated family movie still, original characters, soft global illumination, subsurface scattering, expressive big eyes, rich colors"
FRAMING = {
    "short_9_16": "vertical composition, main subject centered, calm space above and below",
    "long_16_9": "wide cinematic composition, main subject centered",
}
NEGATIVE_PROMPT = (
    "nsfw, nude, naked, cleavage, suggestive, gore, blood, text, letters, watermark, logo, signature, photograph, photorealistic, "
    "deformed, extra fingers, extra limbs, duplicate character, blurry, low quality"
)
# "sexta" e "sexto" são palavras comuns que o filtro de termos sexuais pegaria pelo começo.
_WEEKDAY = re.compile(r"\b(sext[ao]s?)(-feiras?)?\b", re.I)

_SCHEMA = {
    "type": "object",
    "properties": {
        "characters": {"type": "array", "items": {"type": "object", "properties": {"name": {"type": "string"}, "look": {"type": "string"}}, "required": ["name", "look"]}},
        "scenes": {"type": "array", "items": {"type": "object", "properties": {"prompt": {"type": "string"}, "characters": {"type": "array", "items": {"type": "string"}}}, "required": ["prompt", "characters"]}},
    },
    "required": ["characters", "scenes"],
}
_SYSTEM = (
    "You write image prompts in English for a family-friendly 3D animated movie. Everything is safe for all ages. "
    "Reply with JSON only."
)

Llm = Callable[..., str]


class _Comfy(ComfyHttp):
    EXTENSIONS = (".png",)
    OUTPUT_NOUN = "imagem"


def client() -> _Comfy:
    return _Comfy(os.environ.get("VF_COMFY_URL") or DEFAULT_URL, timeout=IMAGE_TIMEOUT_SEC, poll_sec=1.0)


# -- Disponibilidade ------------------------------------------------------


def availability(comfy: Optional[ComfyHttp] = None) -> Dict[str, Any]:
    """HD, ComfyUI e checkpoint, com o motivo de cada falta em texto pronto para a tela."""
    comfy = comfy or client()
    drive = storage.pixar_drive_ready()
    online, model, gpu, reasons = False, False, "", []
    if not drive:
        reasons.append(f"HD externo não conectado ({storage.pixar_marker()} não encontrado); nada é gravado no C:. Conecte o HD e tente de novo.")
    try:
        stats = comfy._json("/system_stats", timeout=CONNECT_TIMEOUT_SEC)
        online = True
        gpu = str(next(iter(stats.get("devices") or []), {}).get("name") or "")
        info = comfy._json("/object_info/CheckpointLoaderSimple", timeout=30)
        names = info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"]
        model = CHECKPOINT in (names[0] if isinstance(names[0], list) else names[1].get("options", []))
        if not model:
            reasons.append(f"O ComfyUI não enxerga o checkpoint {CHECKPOINT} (confira I:\\AI\\models\\checkpoints).")
    except (WanError, KeyError, IndexError, TypeError, AttributeError):
        reasons.append(f"ComfyUI offline ou sem resposta em {comfy.url}. Rode {START_HINT} e tente de novo.")
    return {"available": drive and online and model, "external_drive": drive, "comfyui": online, "checkpoint": model, "gpu": gpu, "reasons": reasons}


def require_ready() -> None:
    state = availability()
    if not state["available"]:
        raise ValueError("Estilo Pixar 3D indisponível. " + " ".join(state["reasons"]))


def styles_status() -> Dict[str, Any]:
    """Resposta de `GET /api/video-factory/styles/status`: o que cada estilo precisa e se dá para usar agora."""
    from core.video_factory.style_registry import list_styles

    state: Optional[Dict[str, Any]] = None
    styles: Dict[str, Any] = {}
    for style in list_styles():
        if style.get("image_source") != "comfy_sfw":
            styles[style["id"]] = {"available": True, "reasons": [], "requirements": {"gpu": False, "comfyui": False, "external_drive": False}, "params": {}}
            continue
        state = state or availability()
        styles[style["id"]] = {
            "available": state["available"],
            "reasons": state["reasons"],
            "requirements": {"gpu": True, "comfyui": True, "external_drive": True},
            "params": {"checkpoint": CHECKPOINT, "steps": 8, "cfg": 2.0, "sizes": {k: list(v) for k, v in SIZES.items()}},
        }
    services = {k: state[k] for k in ("comfyui", "external_drive", "checkpoint", "gpu")} if state else {}
    return {"styles": styles, "services": services}


# -- Prompts --------------------------------------------------------------


def check_safe(text: str, where: str) -> str:
    """Só termo sexual bloqueia: criança, menino ou bichinho são história infantil e passam."""
    # Importado aqui: o servidor não pode carregar o estúdio ao subir.
    from local_modules.pixar_studio.core import safety

    if safety.has_sexual_terms(_WEEKDAY.sub(" ", text)):
        raise ValueError(f"Bloqueado no estilo Pixar 3D (SFW): termo sexual em {where}. Ajuste o roteiro.")
    return text


def _clean(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _scene_key(scene: Dict[str, Any]) -> str:
    return hashlib.sha256(_clean(scene.get("narration"), 2000).encode("utf-8")).hexdigest()[:24]


def _explicit(scene: Dict[str, Any]) -> str:
    return _clean(scene.get("image_prompt") or (scene.get("visual_elements") or {}).get("image_prompt"), 500)


def _cast_hint(actor: Dict[str, Any]) -> Dict[str, Any]:
    """A aparência só vale quando veio de um ator cadastrado: a do roteirista é valor genérico (cabelo cinza, roupa em bicho)."""
    keys = ("name", "role", "species", "gender", "age", "profession", *(("appearance",) if actor.get("cast_profile") else ()))
    return {k: actor.get(k) for k in keys if actor.get(k)}


def _ask(llm: Llm, script: Dict[str, Any], scenes: Sequence[Dict[str, Any]], known: List[Dict[str, str]]) -> Dict[str, Any]:
    cast = [_cast_hint(c) for c in script.get("cast_bible") or []]
    user = (
        f"Story title (Portuguese): {script.get('title', '')}\n"
        f"Cast (colors in hex, describe them with words): {json.dumps(cast, ensure_ascii=False)}\n"
        "Decide each look from the narration. A name used for a pet or animal is that animal, without human clothes. "
        "Give every character clearly different hair or fur colors and clothes.\n"
        f"Characters already described (reuse name and look exactly): {json.dumps(known, ensure_ascii=False)}\n"
        f"Narration of each scene, in order: {json.dumps([_clean(s.get('narration'), 600) for s in scenes], ensure_ascii=False)}\n\n"
        "Return `characters` (each recurring character: `name` and a fixed `look`, a noun phrase of at most 18 words such as `a 7 year old girl with short brown hair in a yellow raincoat` "
        "or `a small brown puppy with floppy ears`; colors as words, no names, no negations) "
        f"and `scenes` with exactly {len(scenes)} items in the same order. Each `prompt` describes, in at most 35 words, what the camera sees, calling each character only by name, without repeating the look: action, place, "
        "lighting, mood. No text or signs in the image. `characters` lists the names visible in that scene."
    )
    reply = llm([{"role": "system", "content": _SYSTEM}, {"role": "user", "content": user}], response_schema=_SCHEMA)
    found = re.search(r"\{.*\}", str(reply), re.S)
    data = json.loads(found.group(0)) if found else {}
    if not isinstance(data.get("scenes"), list) or len(data["scenes"]) < len(scenes):
        raise ValueError("resposta sem uma descrição por cena")
    return data


def _cast_in(subject: str, names: Sequence[str], looks: Dict[str, str]) -> str:
    """Cada descrição entra no lugar do nome: juntas num bloco antes da cena, o modelo troca roupa e cor entre elas."""
    absent = []
    for name in names:
        look = looks.get(name.lower())
        if not look:
            continue
        subject, found = re.subn(rf"\b{re.escape(name)}\b", lambda _: look, subject, count=1, flags=re.I)
        if not found:
            absent.append(look)
    return " and ".join([subject.rstrip(". "), *absent])


def scene_prompts(script: Dict[str, Any], folder: Path, video_format: str, llm: Optional[Llm]) -> List[str]:
    """Prompt final de cada cena. As descrições ficam em `prompts.json`: a retomada usa as mesmas e acha o cache."""
    scenes = script.get("scenes") or []
    store_path = folder / "prompts.json"
    try:
        store = json.loads(store_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        store = {}
    known: List[Dict[str, str]] = store.get("characters") or []
    described: Dict[str, Any] = store.get("scenes") or {}

    pending = [s for s in scenes if not _explicit(s) and _scene_key(s) not in described]
    if pending and llm:
        try:
            data = _ask(llm, script, pending, known)
        except Exception as exc:  # noqa: BLE001 - LLM fora do ar ou resposta quebrada: a retomada automática tenta de novo
            raise RuntimeError(f"O LLM não descreveu as cenas para o Pixar 3D: {str(exc)[:200]}") from exc
        names = {c.get("name") for c in known}
        known = known + [
            {"name": _clean(c.get("name"), 60), "look": _clean(c.get("look"), 220)}
            for c in data.get("characters") or [] if isinstance(c, dict) and c.get("name") not in names
        ]
        for scene, item in zip(pending, data["scenes"]):
            described[_scene_key(scene)] = {"prompt": _clean(item.get("prompt"), 320), "characters": [_clean(n, 60) for n in item.get("characters") or []]}
        write_atomic(store_path, json.dumps({"characters": known, "scenes": described}, ensure_ascii=False, indent=2).encode("utf-8"))

    looks = {c["name"].lower(): re.sub(r",?\s*#[0-9A-Fa-f]{6}\b", "", c["look"]).strip(" ,.") for c in known}
    prompts = []
    for index, scene in enumerate(scenes):
        item = described.get(_scene_key(scene)) or {}
        subject = _explicit(scene) or item.get("prompt") or _clean(f"{scene.get('headline') or ''}. {scene.get('narration') or ''}", 320)
        subject = _cast_in(subject, item.get("characters") or [], looks)
        prompt = ", ".join(p for p in (STYLE_PREFIX, subject, FRAMING.get(video_format, FRAMING["long_16_9"])) if p)
        prompts.append(check_safe(prompt, f"cena {index + 1}"))
    return prompts


# -- Geração --------------------------------------------------------------


def seed_for(job_id: str, index: int) -> int:
    """Sementes vizinhas dentro do job: ajuda a manter o mesmo acabamento de uma cena para a outra."""
    return (int(hashlib.sha256(job_id.encode("utf-8")).hexdigest()[:8], 16) + index) % 2**32


def _generate(comfy: ComfyHttp, prompt: str, seed: int, size: Sequence[int], target: Path) -> None:
    from PIL import Image

    workflow = fill_workflow(str(WORKFLOW_PATH), {"%PROMPT%": prompt, "%NEGATIVE%": NEGATIVE_PROMPT, "%SEED%": seed, "%WIDTH%": size[0], "%HEIGHT%": size[1]})
    deadline = time.monotonic() + comfy.timeout
    blob = comfy.download(comfy._wait(comfy.queue(workflow), deadline))
    try:
        with Image.open(io.BytesIO(blob)) as image:
            image.verify()
            if image.format != "PNG":
                raise WanError("o arquivo recebido não é um PNG")
    except (OSError, ValueError, SyntaxError) as exc:
        raise WanError(f"imagem ilegível: {exc}") from exc
    write_atomic(target, blob)


def prepare_scene_images(
    script: Dict[str, Any], job_id: str, job_dir: str, video_format: str,
    llm: Optional[Llm] = None, progress: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """`{"files": {"scene_<id>": png}, "report": {...}}`. Toda cena sai com imagem ou o job para."""
    if not storage.pixar_drive_ready():
        raise ValueError(f"HD externo não conectado ({storage.pixar_marker()} não encontrado); nada foi gravado no C:.")
    started = time.monotonic()
    folder = Path(job_dir) / "pixar"
    folder.mkdir(parents=True, exist_ok=True)
    size = SIZES.get(video_format, SIZES["long_16_9"])
    prompts = scene_prompts(script, folder, video_format, llm)
    described = time.monotonic()

    planned = []
    for index, (scene, prompt) in enumerate(zip(script.get("scenes") or [], prompts)):
        seed = seed_for(job_id, index)
        raw = json.dumps([prompt, NEGATIVE_PROMPT, CHECKPOINT, seed, list(size), WORKFLOW_VERSION], ensure_ascii=False)
        target = folder / f"cena_{index + 1:02d}_{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]}.png"
        planned.append((str(scene.get("id") or f"cena_{index + 1}"), prompt, seed, target))

    pending = [p for p in planned if not (p[3].is_file() and p[3].stat().st_size > 0)]
    seconds: List[float] = []
    if pending:
        comfy = client()
        try:
            comfy._json("/system_stats", timeout=CONNECT_TIMEOUT_SEC)
            release_local_llm()
            for done, (_, prompt, seed, target) in enumerate(pending):
                if progress:
                    progress(f"Gerando imagem Pixar {done + 1}/{len(pending)} no ComfyUI...")
                mark = time.monotonic()
                _generate(comfy, prompt, seed, size, target)
                seconds.append(round(time.monotonic() - mark, 1))
        except WanError as exc:
            raise RuntimeError(f"ComfyUI falhou ao gerar as imagens ({exc}). As prontas foram mantidas; rode {START_HINT} e retome o job.") from exc
        finally:
            comfy.release()

    return {
        "files": {f"scene_{sid}": str(target) for sid, _, _, target in planned},
        "report": {
            "images": len(planned), "generated": len(pending), "reused": len(planned) - len(pending),
            "describe_sec": round(described - started, 1), "image_sec": seconds, "total_sec": round(time.monotonic() - started, 1),
        },
    }
