"""Benchmark do palco em `swangle` (sem GPU): falha se algum estilo de referência passar de 350 ms/quadro.

Uso, na raiz do projeto: `python scripts/benchmark_swangle.py [--frames 45] [--styles ps2 ps1 minecraft]`.
Saída 0 = dentro do orçamento; 1 = estourou ou não mediu.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from handling_demo import ACTORS, PLACES, ROOT, demo_props  # noqa: E402
from PIL import Image  # noqa: E402

from core.video_factory import asset_registry, blueprint  # noqa: E402
from core.video_factory.remotion_renderer import _LocalAssetServer  # noqa: E402
from core.video_factory.style_registry import get_style  # noqa: E402

BUDGET_MS = 350.0
STYLES = ("ps2", "ps1", "minecraft", "pixar_3d")
# Cenário gerado com móveis e objeto de mão em blueprint, gravado num registro temporário (sem LLM).
DYNAMIC = (
    "No observatório, o macaco segura o astrolábio perto do telescópio.",
    "No observatório, o cientista de jaleco anota enquanto a raposa e o gato observam.",
)


# Bichos com marcas (manchas, máscara, dentes, cauda chata ou anelada) diante das peças de parede com miolo.
SPECIES_NARRATIONS = (
    "O panda e o guaxinim trabalham juntos na estação espacial.",
    "O castor conserta o relógio de bolso na estação espacial enquanto o panda observa.",
)
SPECIES_CAST = (
    {"id": "panda", "role": "hero", "start_at": "center_left"},
    {"id": "guaxinim", "start_at": "center_right"},
    {"id": "castor", "start_at": "right"},
)


def _part(shape, at, size, color, turn=(0, 0, 0)):
    return {"shape": shape, "at": list(at), "size": list(size), "color": color, "turn": list(turn)}


def _seed_dynamic() -> None:
    shapes = {
        "telescope": ("furniture", "floor", [
            _part("cylinder", (0, 0.35, 0), (0.12, 0.7, 0.12), "#5A4632"), _part("box", (0, 0.05, 0), (0.6, 0.1, 0.6), "#3A2E22"),
            _part("cylinder", (0, 0.8, 0), (0.28, 0.95, 0.28), "#B08D4A", (0, 0, 55)), _part("sphere", (0, 0.72, 0), (0.2, 0.2, 0.2), "#444A55"),
            _part("torus", (0, 0.72, 0), (0.34, 0.34, 0.08), "#8A8F99"), _part("capsule", (0, 0.4, 0), (0.18, 0.34, 0.18), "#6B5136")]),
        "orrery": ("furniture", "floor", [
            _part("cylinder", (0, 0.25, 0), (0.5, 0.5, 0.5), "#6B4A2E"), _part("cylinder", (0, 0.7, 0), (0.08, 0.5, 0.08), "#B08D4A"),
            _part("sphere", (0, 1.0, 0), (0.3, 0.3, 0.3), "#E0B04A"), _part("torus", (0, 0.95, 0), (0.8, 0.8, 0.06), "#C9A45C", (90, 0, 0))]),
        "astrolabe": ("handheld", "hand", [
            _part("torus", (0, 0.5, 0), (0.9, 0.9, 0.12), "#C9A45C"), _part("cylinder", (0, 0.5, 0), (0.7, 0.08, 0.7), "#8A6B2E", (90, 0, 0)),
            _part("box", (0, 0.5, 0.06), (0.8, 0.08, 0.06), "#E0B04A", (0, 0, 30))]),
    }
    for concept, (size_class, socket, parts) in shapes.items():
        payload, errors = blueprint.validate({"label": concept, "size_class": size_class, "socket": socket, "grip_point": [0, 0.5, 0], "parts": parts})
        if errors:
            raise RuntimeError(f"{concept}: {errors}")
        asset_registry.put("prop_blueprint", concept, payload, "blueprint")
    asset_registry.put("place", "observatorio", {
        "label": "observatório", "shell": "room", "lighting": "moonlit",
        "palette": {"wall": "#3A4A7A", "floor": "#4A2A16", "ceiling": "#C9D2DC", "accent": "#E0B04A", "trim": "#C9D2DC"},
        "anchors": [["telescope", "left_side"], ["orrery", "right_side"], ["window", "wall_mount"]],
    }, "dynamic_place")


# Textura do pior caso (512 × 512, sem ComfyUI), aplicada a toda peça com miolo.
BENCH_TEXTURE = "assets/generated/textures/_benchmark.png"


def _texturize(node) -> int:
    count = 0
    if isinstance(node, dict):
        if node.get("surface_detail"):
            node["texture"] = BENCH_TEXTURE
            count = 1
        return count + sum(_texturize(v) for v in node.values())
    return sum(_texturize(v) for v in node) if isinstance(node, list) else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--frames", type=int, default=45)
    parser.add_argument("--styles", nargs="+", default=list(STYLES))
    args = parser.parse_args()
    node = shutil.which("node")
    if not node:
        print("node não encontrado no PATH")
        return 1
    texture = ROOT / "remotion_studio" / "public" / BENCH_TEXTURE
    texture.parent.mkdir(parents=True, exist_ok=True)
    Image.effect_mandelbrot((512, 512), (-2, -1.5, 1, 1.5), 60).convert("RGB").save(texture)
    textured = 0
    with tempfile.TemporaryDirectory() as tmp, _LocalAssetServer(tmp) as server:
        # Estilo de imagem: uma figura cheia de detalhe no tamanho gerado, com o movimento de câmera por cima.
        Image.effect_mandelbrot((768, 1344), (-2, -1.5, 1, 1.5), 60).convert("RGB").save(Path(tmp) / "cena.png")
        files = []
        os.environ["VF_GENERATED_DIR"] = str(Path(tmp) / "generated")
        _seed_dynamic()
        holder = [{**ACTORS[0], "prop_in_hand": "astrolabe"}, *ACTORS[1:]]
        places = {**{name: (narrations, ACTORS) for name, narrations in PLACES.items()}, "observatorio": (DYNAMIC, holder),
                  "especies": (SPECIES_NARRATIONS, SPECIES_CAST)}
        image_styles = {s for s in args.styles if get_style(s).get("image_source")}
        runs = [f"{style}_{place}" for style in args.styles for place in (["imagem"] if style in image_styles else places)]
        for run in runs:
            style, place = run.rsplit("_", 1)
            path = Path(tmp) / f"{run}.json"
            narrations, cast = places["observatorio" if style in image_styles else place]
            props = demo_props(style, narrations=narrations, cast=cast)
            if style in image_styles:
                props["brollMap"] = {f"scene_{scene['id']}": f"{server.base_url}/cena.png" for scene in props["scenes"]}
            else:
                textured += _texturize(props)
            text = json.dumps(props, ensure_ascii=False)
            if place == "observatorio" and style not in image_styles and not ('"blueprint"' in text and '"hand_blueprint"' in text):
                raise RuntimeError(f"{run}: a cena medida não levou blueprint")
            if place == "especies" and not ('"surface_detail"' in text and '"tail_shape"' in text and '"face_markings"' in text):
                raise RuntimeError(f"{run}: a cena medida não levou miolo de parede nem marcas de espécie")
            path.write_text(text, encoding="utf-8")
            files.append(str(path))
        if not textured and len(image_styles) < len(args.styles):
            raise RuntimeError("nenhuma peça recebeu a textura de teste")
        done = subprocess.run(
            [node, "scripts/benchmark_frames.mjs", str(args.frames), "swangle", *files],
            cwd=ROOT / "remotion_studio", capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
    texture.unlink(missing_ok=True)
    results = {}
    for line in done.stdout.splitlines():
        if line.startswith('{"file"'):
            row = json.loads(line)
            results[row["file"]] = row["msPerFrame"]
    failed = done.returncode != 0
    for run in runs:
        value = results.get(run)
        ok = value is not None and value <= BUDGET_MS
        failed = failed or not ok
        print(f"{run:24s} {'sem medida' if value is None else f'{value:6.1f} ms/quadro'}  {'OK' if ok else 'FALHOU'} (teto {BUDGET_MS:.0f})")
    if done.returncode != 0:
        print(done.stderr[-2000:])
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
