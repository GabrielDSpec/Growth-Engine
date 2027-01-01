"""Cenário pintado sob demanda, com cache em disco: Gemini, servidor de imagem local ou desenho com Pillow.

A geração nunca derruba a produção: cada nível que falha registra um aviso e passa para o seguinte,
e o desenho procedural não usa rede nem GPU.
"""

import base64
import hashlib
import io
import json
import math
import os
import random
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFilter  # type: ignore

from core.utils import registrar_log
from core.video_factory.gemini_files import API_ROOT, get_gemini_api_key
from core.video_factory.grounding import backdrop_setting, wants_backdrop
from core.video_factory.llm_resolver import release_local_llm
from core.video_factory.stage_contract import BACKDROP_COLORS, BACKDROP_IMAGE_PATTERN
from core.video_factory.style_registry import get_style, supports_stage

PUBLIC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "remotion_studio", "public"))
CACHE_REL = "assets/worlds_cache"
PROVIDERS = ("auto", "gemini", "local", "procedural")
DEFAULT_GEMINI_IMAGE_MODEL = "gemini-3.1-flash-image"
GEMINI_TIMEOUT_SEC = 45
SIZES = {"9x16": (1080, 1920), "16x9": (1920, 1080), "21x9": (2520, 1080)}
_LOCAL_SIZES = {"9x16": (768, 1344), "16x9": (1344, 768), "21x9": (1536, 640)}
_ASPECT_WORDS = {"9x16": "vertical 9:16", "16x9": "horizontal 16:9", "21x9": "ultra-wide 21:9"}
_RETRO = ("ps1", "ps2", "voxel")

_STYLE_BUCKETS = {
    "ps1": "ps1", "ps2": "ps2", "minecraft": "voxel", "roblox": "toy", "sims": "painterly", "stylized_3d": "painterly",
    "vox": "collage",
}
_STYLE_PROMPTS = {
    "ps1": "PlayStation 1 era low-resolution pre-rendered background, dithered colors, chunky pixels",
    "ps2": "PlayStation 2 era game background, soft textures, muted colors, light film grain",
    "voxel": "blocky voxel art made of cubes, crisp hard edges, flat lit faces",
    "toy": "bright plastic toy brick world, glossy simple shapes",
    "painterly": "painterly stylized 3D render, soft volumetric light",
    "collage": "paper collage, torn cardboard layers, printed texture",
    "flat": "flat vector illustration, clean shapes, limited palette",
}


def style_bucket(style_id: Any) -> str:
    return _STYLE_BUCKETS.get(str(style_id or ""), "flat")


def aspect_bucket(style_id: Any, vertical: bool) -> str:
    """No palco 3D o fundo visível é quase quadrado (ou bem largo): imagem em pé perderia o alto do cenário."""
    style = get_style(style_id)
    if "stage3d" in (style["engine"], style.get("stage")):
        return "16x9" if vertical else "21x9"
    return "9x16" if vertical else "16x9"


def _cache_dir() -> str:
    return os.path.join(PUBLIC_DIR, *CACHE_REL.split("/"))


def backdrop_exists(image: Any) -> bool:
    """Caminho dentro do cache permitido e arquivo presente, com conteúdo."""
    if not re.fullmatch(BACKDROP_IMAGE_PATTERN, str(image or "")):
        return False
    path = os.path.join(PUBLIC_DIR, *str(image).split("/"))
    return os.path.isfile(path) and os.path.getsize(path) > 0


def _manifest() -> Dict[str, Any]:
    try:
        with open(os.path.join(_cache_dir(), "manifest.json"), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _remember(name: str, entry: Dict[str, Any]) -> None:
    path = os.path.join(_cache_dir(), "manifest.json")
    with open(f"{path}.tmp", "w", encoding="utf-8") as handle:
        json.dump({**_manifest(), name: entry}, handle, ensure_ascii=False, indent=2)
    os.replace(f"{path}.tmp", path)


def _cache_name(prompt: str, bucket: str, aspect: str) -> str:
    normalized = " ".join(prompt.lower().split())
    digest = hashlib.sha256(f"{normalized}|{bucket}|{aspect}".encode("utf-8")).hexdigest()[:8]
    plain = unicodedata.normalize("NFD", normalized).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40].strip("-") or "cenario"
    return f"{slug}_{digest}.jpg"


def image_prompt(prompt: str, bucket: str, aspect: str) -> str:
    return (
        f"Scenic background plate for an animated video, {_ASPECT_WORDS[aspect]}. "
        f"Scene: {prompt}. Visual style: {_STYLE_PROMPTS[bucket]}. "
        "Eye-level camera, horizon at about two thirds of the height, main landmark in the middle band and right of centre. "
        "The lowest quarter is a plain, open, uncluttered ground or water strip where characters will be placed in front. "
        "Strictly NO text, NO letters, NO signs, NO logos, NO people, NO characters, NO animals."
    )


def _save(image: "Image.Image", path: str, bucket: str, aspect: str) -> None:
    width, height = SIZES[aspect]
    image = image.convert("RGB")
    scale = max(width / image.width, height / image.height)
    image = image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
    left, top = (image.width - width) // 2, image.height - height
    image = image.crop((left, top, left + width, top + height))
    if bucket == "ps1":
        image = image.resize((width // 4, height // 4), Image.BILINEAR).resize((width, height), Image.NEAREST)
    image.save(f"{path}.tmp", "JPEG", quality=92)
    os.replace(f"{path}.tmp", path)


# ---------------------------------------------------------------------------
# Nível 1: Gemini / Imagen
# ---------------------------------------------------------------------------


def _post_json(url: str, payload: Dict[str, Any], headers: Dict[str, str], timeout: float) -> Dict[str, Any]:
    request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        # O corpo diz se é cota, chave ou modelo; só o status não basta para agir.
        detail = " ".join(exc.read().decode("utf-8", errors="replace").split())[:600]
        raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc


def _decode(data: str) -> "Image.Image":
    image = Image.open(io.BytesIO(base64.b64decode(data.split(",", 1)[-1])))
    image.load()
    return image


def _gemini(prompt: str, aspect: str) -> "Image.Image":
    model = (os.environ.get("VF_GEMINI_IMAGE_MODEL") or DEFAULT_GEMINI_IMAGE_MODEL).strip().removeprefix("models/")
    ratio = aspect.replace("x", ":")
    # A chave vai no cabeçalho, nunca na URL.
    headers = {"x-goog-api-key": get_gemini_api_key()}
    url = f"{API_ROOT}/v1beta/models/{urllib.parse.quote(model)}"
    if model.startswith("imagen"):
        body = _post_json(f"{url}:predict", {"instances": [{"prompt": prompt}], "parameters": {"sampleCount": 1, "aspectRatio": "16:9" if aspect == "21x9" else ratio}}, headers, GEMINI_TIMEOUT_SEC)
        found = [p.get("bytesBase64Encoded") for p in body.get("predictions") or []]
    else:
        payload = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": ratio}}}
        body = _post_json(f"{url}:generateContent", payload, headers, GEMINI_TIMEOUT_SEC)
        found = [
            (part.get("inlineData") or {}).get("data")
            for candidate in body.get("candidates") or [] for part in (candidate.get("content") or {}).get("parts") or []
            if not part.get("thought")
        ]
    data = next((d for d in found if d), None)
    if not data:
        raise RuntimeError("o Gemini respondeu sem imagem")
    return _decode(data)


# ---------------------------------------------------------------------------
# Nível 2: servidor de imagem local (OpenAI compatível ou Automatic1111)
# ---------------------------------------------------------------------------


def _local(prompt: str, aspect: str) -> "Image.Image":
    url = (os.environ.get("VF_LOCAL_IMAGE_URL") or "").strip().rstrip("/")
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise RuntimeError("VF_LOCAL_IMAGE_URL precisa começar com http:// ou https://")
    timeout = float(os.environ.get("VF_LOCAL_IMAGE_TIMEOUT") or 180)
    width, height = _LOCAL_SIZES[aspect]
    # O Ollama solta a GPU antes de o gerador de imagem carregar o modelo.
    release_local_llm()
    if "/sdapi/" in parsed.path:
        body = _post_json(url, {"prompt": prompt, "negative_prompt": "text, letters, people, characters", "width": width, "height": height, "steps": 25}, {}, timeout)
        return _decode((body.get("images") or [""])[0])
    if not parsed.path.endswith("/images/generations"):
        url += "/images/generations" if parsed.path.endswith("/v1") else "/v1/images/generations"
    payload = {"prompt": prompt, "n": 1, "size": f"{width}x{height}", "response_format": "b64_json"}
    if os.environ.get("VF_LOCAL_IMAGE_MODEL"):
        payload["model"] = os.environ["VF_LOCAL_IMAGE_MODEL"]
    body = _post_json(url, payload, {}, timeout)
    item = (body.get("data") or [{}])[0]
    if item.get("b64_json"):
        return _decode(item["b64_json"])
    link = urllib.parse.urljoin(url, str(item.get("url") or ""))
    # Só baixa do próprio servidor configurado.
    if not item.get("url") or urllib.parse.urlparse(link).netloc != parsed.netloc:
        raise RuntimeError("o servidor local respondeu sem imagem")
    with urllib.request.urlopen(link, timeout=timeout) as response:
        image = Image.open(io.BytesIO(response.read()))
        image.load()
        return image


# ---------------------------------------------------------------------------
# Nível 3: desenho procedural
# ---------------------------------------------------------------------------

RGB = Tuple[int, int, int]


def _rgb(value: str) -> RGB:
    return int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16)


def _mix(a: RGB, b: RGB, t: float) -> RGB:
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))  # type: ignore[return-value]


def _gradient(draw: "ImageDraw.ImageDraw", width: int, top: int, bottom: int, first: RGB, last: RGB) -> None:
    for y in range(top, bottom):
        draw.line([(0, y), (width, y)], fill=_mix(first, last, (y - top) / max(1, bottom - top - 1)))


def _ridge(draw: "ImageDraw.ImageDraw", rng: random.Random, width: int, height: int, base: float, rise: float, peaks: int, color: RGB) -> None:
    points = [(0, height)]
    for i in range(peaks + 1):
        points.append((width * i / peaks, height * (base - rise * rng.random())))
    draw.polygon(points + [(width, height)], fill=color)


def _pines(draw: "ImageDraw.ImageDraw", rng: random.Random, width: int, height: int, base: float, tall: float, color: RGB) -> None:
    x = -width * 0.04
    while x < width * 1.04:
        h = height * tall * (0.6 + 0.6 * rng.random())
        w, foot = h * 0.34, height * (base + 0.015 * rng.random())
        for tier in range(3):
            y = foot - h * 0.26 * tier
            draw.polygon([(x - w * (1 - 0.22 * tier) / 2, y), (x + w * (1 - 0.22 * tier) / 2, y), (x, y - h * 0.48)], fill=color)
        x += w * (0.45 + 0.35 * rng.random())


def _water(draw: "ImageDraw.ImageDraw", rng: random.Random, width: int, height: int, horizon: int, deep: RGB, crest: RGB) -> None:
    _gradient(draw, width, horizon, height, _mix(deep, crest, 0.35), deep)
    y, gap = horizon + 2, height * 0.006
    while y < height:
        x = -rng.random() * width * 0.1
        while x < width:
            length = width * (0.03 + 0.07 * rng.random())
            draw.line([(x, y), (x + length, y)], fill=_mix(deep, crest, 0.5 * max(0.25, 1 - (y - horizon) / (height - horizon))), width=max(1, height // 480))
            x += length + width * (0.03 + 0.09 * rng.random())
        y += gap
        gap *= 1.16


def _sky(draw: "ImageDraw.ImageDraw", rng: random.Random, width: int, height: int, horizon: int, top: RGB, low: RGB, stars: bool) -> None:
    _gradient(draw, width, 0, horizon, top, low)
    for _ in range(90 if stars else 0):
        x, y, r = rng.random() * width, rng.random() * horizon * 0.8, rng.choice((1, 1, 2)) * width / 1080
        draw.ellipse([x, y, x + 2 * r, y + 2 * r], fill=_mix(top, (235, 240, 255), 0.45 + 0.5 * rng.random()))


def _glow(image: "Image.Image", shapes: Sequence[Tuple[List[Tuple[float, float]], RGB, int]], blur: float) -> "Image.Image":
    layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    pen = ImageDraw.Draw(layer)
    for points, color, alpha in shapes:
        pen.polygon(points, fill=(*color, alpha))
    return Image.alpha_composite(image.convert("RGBA"), layer.filter(ImageFilter.GaussianBlur(blur))).convert("RGB")


def _circle(x: float, y: float, r: float) -> List[Tuple[float, float]]:
    return [(x + r * math.cos(a / 24 * math.tau), y + r * math.sin(a / 24 * math.tau)) for a in range(24)]


def draw_scenery(setting: str, bucket: str, aspect: str, palette: Dict[str, str], seed: str) -> "Image.Image":
    """Cenário desenhado com Pillow. O mesmo `seed` devolve a mesma imagem."""
    width, height = SIZES[aspect]
    step = 6 if bucket in ("ps1", "voxel") else 3 if bucket == "ps2" else 2
    w, h = width // step, height // step
    rng = random.Random(seed)
    floor = _rgb(palette.get("floor_color") or "#2B2A36")
    ambient = _rgb(palette.get("ambient_color") or "#9FB2E0")
    fog = _rgb(palette.get("fog_color") or "#1B2748")
    night = sum(fog) < 270
    horizon = int(h * 0.66)
    top, low = _mix(fog, (0, 0, 0), 0.45), _mix(fog, ambient, 0.4)
    dark = _mix(floor, (0, 0, 0), 0.35)
    image = Image.new("RGB", (w, h), fog)
    draw = ImageDraw.Draw(image)
    unit = min(w, h)
    block = max(1, unit // 24)

    if setting in ("lighthouse", "sea", "ship"):
        _sky(draw, rng, w, h, horizon, top, low, night)
        _water(draw, rng, w, h, horizon, _mix(fog, (6, 20, 40), 0.5), ambient)
    elif setting == "desert":
        _sky(draw, rng, w, h, horizon, _mix(fog, (60, 70, 130), 0.55), ambient, False)
        draw.polygon(_circle(w * 0.72, h * 0.46, unit * 0.1), fill=(255, 226, 160))
    elif setting in ("cave", "hospital"):
        _gradient(draw, w, 0, horizon, _mix(fog, (0, 0, 0), 0.35), fog)
    else:
        _sky(draw, rng, w, h, horizon, top, low, night and setting != "forest")

    if setting == "lighthouse":
        rock = _mix(dark, fog, 0.25)
        cx, ground = w * 0.66, horizon + h * 0.015
        tall, half = h * 0.25, unit * 0.055
        lamp_y = ground - tall
        draw.polygon([(cx - unit * 0.34, ground + h * 0.035), (cx - unit * 0.16, ground - h * 0.02), (cx + unit * 0.13, ground - h * 0.015), (cx + unit * 0.3, ground + h * 0.035)], fill=rock)
        for x in range(int(cx - unit * 0.22), int(cx + unit * 0.22), block * 2):
            draw.rectangle([x, ground - h * 0.02 - rng.random() * block * 2, x + block * 2, ground], fill=_mix(rock, (0, 0, 0), rng.random() * 0.3))
        for i in range(5):
            y0, y1 = ground - h * 0.015 - (tall - h * 0.015) * i / 5, ground - h * 0.015 - (tall - h * 0.015) * (i + 1) / 5
            a, b = half * (1 - 0.35 * i / 5), half * (1 - 0.35 * (i + 1) / 5)
            draw.polygon([(cx - a, y0), (cx + a, y0), (cx + b, y1), (cx - b, y1)], fill=(176, 56, 48) if i % 2 else (224, 220, 208))
        draw.rectangle([cx - half * 0.8, lamp_y - unit * 0.05, cx + half * 0.8, lamp_y], fill=(255, 228, 150))
        draw.polygon([(cx - half, lamp_y - unit * 0.05), (cx + half, lamp_y - unit * 0.05), (cx, lamp_y - unit * 0.11)], fill=(64, 30, 34))
        beam_y = lamp_y - unit * 0.025
        image = _glow(image, [
            ([(cx, beam_y), (-w * 0.1, beam_y - unit * 0.13), (-w * 0.1, beam_y + unit * 0.1)], (255, 236, 170), 85),
            ([(cx, beam_y), (w * 1.1, beam_y - unit * 0.07), (w * 1.1, beam_y + unit * 0.03)], (255, 236, 170), 45),
            (_circle(cx, beam_y, unit * 0.07), (255, 240, 190), 150),
            ([(w * 0.05, horizon + h * 0.03), (w * 0.3, horizon + h * 0.03), (w * 0.22, horizon + h * 0.05), (w * 0.08, horizon + h * 0.05)], (255, 236, 170), 70),
        ], unit * 0.012)
    elif setting == "ship":
        hull = _mix(dark, (0, 0, 0), 0.2)
        cx, deck = w * 0.62, horizon - h * 0.02
        draw.polygon([(cx - unit * 0.3, deck), (cx + unit * 0.34, deck - h * 0.012), (cx + unit * 0.22, horizon + h * 0.03), (cx - unit * 0.2, horizon + h * 0.03)], fill=hull)
        for mast, tall in ((-0.13, 0.2), (0.05, 0.27), (0.21, 0.17)):
            x = cx + unit * mast
            draw.line([(x, deck), (x, deck - h * tall)], fill=hull, width=max(1, unit // 110))
            draw.polygon([(x + 2, deck - h * tall * 0.9), (x + unit * 0.09, deck - h * tall * 0.45), (x + 2, deck - h * tall * 0.3)], fill=_mix(ambient, fog, 0.45))
        for x in range(0, int(w * 0.3), block * 3):
            draw.rectangle([x, horizon - h * 0.01, x + block, horizon + h * 0.06], fill=hull)
        draw.rectangle([0, horizon - h * 0.018, w * 0.3, horizon - h * 0.005], fill=hull)
    elif setting == "sea":
        _ridge(draw, rng, w, int(horizon + h * 0.002), 0.66, 0.04, 6, _mix(fog, dark, 0.6))
        draw.polygon([(0, h * 0.8), (w * 0.55, h * 0.84), (w, h * 0.78), (w, h), (0, h)], fill=floor)
    elif setting == "forest":
        image = _glow(image, [([(w * x, 0), (w * (x + 0.1), 0), (w * (x - 0.18), horizon), (w * (x - 0.34), horizon)], (220, 236, 255), 40) for x in (0.55, 0.82, 1.05)], unit * 0.02)
        draw = ImageDraw.Draw(image)
        for base, tall, shade in ((0.56, 0.1, 0.15), (0.62, 0.15, 0.45), (0.69, 0.2, 0.75)):
            _pines(draw, rng, w, h, base, tall, _mix(low, _mix(dark, (0, 0, 0), 0.3), shade))
            image = _glow(image, [([(0, h * base), (w, h * base), (w, h * (base + 0.03)), (0, h * (base + 0.03))], _mix(low, ambient, 0.4), 90)], unit * 0.03)
            draw = ImageDraw.Draw(image)
        draw.rectangle([0, h * 0.7, w, h], fill=floor)
    elif setting == "mountain":
        for base, rise, peaks, shade in ((0.55, 0.19, 4, 0.2), (0.62, 0.13, 6, 0.5), (0.69, 0.07, 9, 0.85)):
            _ridge(draw, rng, w, h, base, rise, peaks, _mix(low, dark, shade))
        draw.rectangle([0, h * 0.73, w, h], fill=floor)
    elif setting == "desert":
        for base, rise, peaks, shade in ((0.62, 0.05, 4, 0.55), (0.68, 0.06, 3, 0.25), (0.76, 0.05, 3, 0.0)):
            _ridge(draw, rng, w, h, base, rise, peaks, _mix(floor, ambient, shade * 0.6))
    elif setting == "cave":
        image = _glow(image, [(_circle(w * 0.66, h * 0.5, unit * 0.2), ambient, 190)], unit * 0.05)
        draw = ImageDraw.Draw(image)
        x = 0.0
        while x < w:
            span = unit * (0.05 + 0.08 * rng.random())
            draw.polygon([(x, 0), (x + span, 0), (x + span / 2, h * (0.08 + 0.3 * rng.random()))], fill=dark)
            x += span * 0.8
        draw.polygon([(0, 0), (w * 0.22, 0), (w * 0.1, h * 0.5), (w * 0.2, horizon), (0, horizon)], fill=_mix(dark, (0, 0, 0), 0.3))
        draw.polygon([(w, 0), (w * 0.9, 0), (w * 0.95, h * 0.4), (w * 0.88, horizon), (w, horizon)], fill=_mix(dark, (0, 0, 0), 0.3))
        draw.rectangle([0, horizon, w, h], fill=floor)
    elif setting in ("hospital", "lab", "office", "train"):
        if setting == "train":
            draw.rectangle([w * 0.28, h * 0.45, w * 1.02, h * 0.64], fill=_mix(dark, ambient, 0.2))
            for i in range(5):
                x = w * (0.33 + 0.14 * i)
                draw.rectangle([x, h * 0.48, x + w * 0.09, h * 0.55], fill=(255, 214, 140))
            for i in range(9):
                draw.polygon(_circle(w * (0.33 + 0.085 * i), h * 0.645, unit * 0.025), fill=(12, 12, 16))
            for x in (0.1, 0.9):
                draw.line([(w * x, h * 0.66), (w * x, h * 0.34)], fill=dark, width=max(1, unit // 90))
                image = _glow(image, [(_circle(w * x, h * 0.34, unit * 0.06), (255, 220, 150), 190)], unit * 0.02)
                draw = ImageDraw.Draw(image)
        else:
            for i in range(4):
                x = w * (0.04 + 0.25 * i)
                draw.rectangle([x, h * 0.42, x + w * 0.17, horizon], fill=_mix(fog, ambient, 0.28))
                if setting == "hospital":
                    draw.rectangle([x + w * 0.05, h * 0.46, x + w * 0.12, h * 0.52], fill=_mix(ambient, (255, 255, 255), 0.4))
                else:
                    draw.rectangle([x, h * 0.55, x + w * 0.2, h * 0.565], fill=dark)
                    draw.rectangle([x + w * 0.04, h * 0.49, x + w * 0.11, h * 0.55], fill=(90, 190, 220) if setting == "lab" else dark)
            image = _glow(image, [([(w * x, h * 0.28), (w * (x + 0.18), h * 0.28), (w * (x + 0.18), h * 0.3), (w * x, h * 0.3)], (240, 252, 255), 220) for x in (0.12, 0.45, 0.78)], unit * 0.012)
            draw = ImageDraw.Draw(image)
        draw.rectangle([0, horizon, w, h], fill=floor)
        draw.line([(0, horizon), (w, horizon)], fill=_mix(floor, ambient, 0.4), width=max(1, h // 320))
    else:
        image = _glow(image, [(_circle(w * 0.68, h * 0.42, unit * 0.14), ambient, 120)], unit * 0.07)
        draw = ImageDraw.Draw(image)
        _ridge(draw, rng, w, h, 0.66, 0.05, 7, _mix(low, dark, 0.6))
        draw.rectangle([0, horizon, w, h], fill=floor)
    return image.resize((width, height), Image.NEAREST if step >= 3 else Image.BILINEAR)


# ---------------------------------------------------------------------------
# Cascata e ligação com o roteiro
# ---------------------------------------------------------------------------


def _tiers() -> List[str]:
    chosen = (os.environ.get("VF_BACKDROP_PROVIDER") or "auto").strip().lower()
    chosen = chosen if chosen in PROVIDERS else "auto"
    tiers = []
    if chosen in ("auto", "gemini"):
        if get_gemini_api_key():
            tiers.append("gemini")
        elif chosen == "gemini":
            registrar_log("[VideoFactory] Cenário: GEMINI_API_KEY não configurada; passando para o próximo gerador.")
    if chosen != "procedural" and (os.environ.get("VF_LOCAL_IMAGE_URL") or "").strip():
        tiers.append("local")
    return [*tiers, "procedural"]


def generate_backdrop(prompt: str, style_id: Any, vertical: bool = True, setting: str = "", palette: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """`{"image": caminho em public/, "tier": cache|gemini|local|procedural}`."""
    bucket, aspect = style_bucket(style_id), aspect_bucket(style_id, vertical)
    name = _cache_name(prompt, bucket, aspect)
    image_rel = f"{CACHE_REL}/{name}"
    if backdrop_exists(image_rel):
        return {"image": image_rel, "tier": "cache"}
    os.makedirs(_cache_dir(), exist_ok=True)
    path = os.path.join(_cache_dir(), name)
    palette = palette or {}
    setting = setting or (backdrop_setting(prompt).get("setting") or "")
    if not setting:
        setting = next((key for key, word in (("lighthouse", "lighthouse"), ("ship", "ship"), ("sea", "ocean"), ("forest", "forest"), ("mountain", "mountain"), ("desert", "desert"), ("cave", "cave"), ("hospital", "hospital"), ("train", "train"), ("lab", "laboratory"), ("office", "office")) if word in prompt.lower()), "generic")
    for tier in _tiers():
        try:
            if tier == "procedural":
                picture = draw_scenery(setting, bucket, aspect, palette, name)
                picture.save(f"{path}.tmp", "JPEG", quality=92)
                os.replace(f"{path}.tmp", path)
            else:
                full = image_prompt(prompt, bucket, aspect)
                _save(_gemini(full, aspect) if tier == "gemini" else _local(full, aspect), path, bucket, aspect)
        except Exception as exc:  # cota, rede, resposta estranha: o próximo nível assume
            if tier == "procedural":
                raise
            registrar_log(f"[VideoFactory] Aviso: cenário pelo gerador '{tier}' falhou ({str(exc)[:400]}); passando para o próximo.")
            continue
        _remember(name, {"tier": tier, "prompt": prompt, "style": bucket, "aspect": aspect, "setting": setting})
        registrar_log(f"[VideoFactory] Cenário gerado ({tier}): {image_rel}.")
        return {"image": image_rel, "tier": tier}
    raise RuntimeError("nenhum gerador de cenário disponível")


def _story_plan(script: Dict[str, Any]) -> Dict[str, str]:
    """Lugar da história, lido das falas; o blueprint pode descrever melhor. Aula não troca o estúdio."""
    blueprint = script.get("blueprint") or {}
    if blueprint.get("mode") != "historia":
        return {}
    story = " ".join([str(script.get("title") or ""), *(str(s.get("narration") or "") for s in script.get("scenes") or [])])
    plan = backdrop_setting(story)
    wanted = blueprint.get("setting_backdrop")
    if isinstance(wanted, dict) and wanted.get("needed") and str(wanted.get("prompt") or "").strip():
        colors = {k: wanted[k] for k in BACKDROP_COLORS if re.fullmatch(r"#[0-9A-Fa-f]{6}", str(wanted.get(k) or ""))}
        plan = {**plan, **colors, "prompt": " ".join(str(wanted["prompt"]).split())[:240]}
    return plan


def prepare_backdrops(script: Dict[str, Any], style_id: Any, vertical: bool = True) -> List[Dict[str, str]]:
    """Gera e liga os cenários das cenas e conserta caminhos quebrados. Devolve o que cada cena usa.

    Altera `script` no lugar. Nenhuma cena sai daqui apontando para um arquivo que não existe.
    """
    plan = _story_plan(script) if supports_stage(style_id) else {}
    used: List[Dict[str, str]] = []
    for index, scene in enumerate(script.get("scenes") or []):
        stage = (scene.get("visual_elements") or {}).get("stage")
        if not isinstance(stage, dict):
            continue
        name = str(scene.get("id") or f"cena_{index + 1}")
        if (stage.get("set_3d") or {}).get("shell"):
            stage.pop("backdrop", None)  # lugar por dados é desenhado, não pintado
            continue
        current = stage.get("backdrop") if isinstance(stage.get("backdrop"), dict) else None
        if not current and not (plan and wants_backdrop(str(stage.get("world") or ""), scene.get("narration"), plan)):
            stage.pop("backdrop", None)
            continue
        wanted = current or {k: plan[k] for k in ("prompt", *BACKDROP_COLORS) if plan.get(k)}
        image = str(wanted.get("image") or "")
        prompt = str(wanted.get("prompt") or "")
        made = _manifest().get(os.path.basename(image)) or {}
        # Imagem pronta vale, a não ser que tenha sido gerada para outro estilo ou formato.
        stale = made and (made.get("style"), made.get("aspect")) != (style_bucket(style_id), aspect_bucket(style_id, vertical))
        if backdrop_exists(image) and not (stale and prompt):
            used.append({"scene": name, "image": image, "tier": "cache"})
            continue
        try:
            if not prompt:
                raise RuntimeError("arquivo ausente e sem descrição para refazer")
            fresh = generate_backdrop(prompt, style_id, vertical, str(made.get("setting") or plan.get("setting") or ""), wanted)
        except Exception as exc:
            registrar_log(f"[VideoFactory] Aviso: cena {name} segue sem cenário próprio ({str(exc)[:200]}).")
            stage.pop("backdrop", None)
            continue
        stage["backdrop"] = {**wanted, "image": fresh["image"]}
        used.append({"scene": name, **fresh})
    return used
