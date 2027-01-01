"""Objetos 3D fora do kit do estúdio: acha no catálogo local do Polyfork, baixa uma vez e guarda o `.glb`.

O catálogo (`tools/polyfork/catalog.json`) e os modelos já baixados ficam no projeto, então o render não usa rede. Sem
modelo, a cena segue com o desenho por código de `stage3d/props/ProceduralProp3D.tsx`.

Uso: `python -m core.video_factory.asset_resolver [sync | fetch objeto ...]`
"""

import argparse
import hashlib
import json
import logging
import os
import re
import struct
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from core.video_factory import blueprint, places
from core.video_factory.icon_resolver import resolve_icon
from core.video_factory.prop_names import PROP_KINDS, canonical_prop, search_terms
from core.video_factory.semantic_manifest import STORY_OBJECTS

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
CATALOG_URL = "https://raw.githubusercontent.com/lucas-martinic/polyfork-catalog/main/catalog.json"
MODEL_HOST = "polyfork.dev"
PUBLIC_PREFIX = "assets/props_cache"
MAX_BYTES = 3 * 1024 * 1024
MAX_TRIANGLES = 6000
MAX_EXTRA_WORDS = 2
TIMEOUT_SEC = 15
# Em ordem de preferência: objeto antes de construção ou bicho com o mesmo nome.
_TYPES = ("prop", "attachment", "vehicle", "building", "animal")
RESOLVER_VERSION = "1"
LICENSE_NAME = "CC BY 4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
CREDITS_FILENAME = "credits.txt"
BLOCKY_STYLES = ("minecraft", "roblox", "brick_toy", "lego")
# Espelham `ITEM_SHAPES`/`RECIPES` de `stage3d/props/ProceduralProp3D.tsx` e os desenhos de `stage2d/AnimatedProp2D.tsx`.
_ITEM_RECIPES = ("key", "control_panel", "lantern", "candle", "diary", "book", "bottle", "knife", "boat")
NATIVE_3D = frozenset((*PROP_KINDS, *_ITEM_RECIPES))
NATIVE_2D = frozenset((
    "payphone", "vhs_tape", "tv", "tape_player", "radio", "door", "flashlight", "chair", "table", "suitcase", "letter",
    "photo", "lamp", "mirror", "bed", "crate", "clock", "fire", "comment_card", "test_tube", "lab_notebook",
))
# Coisa de mão: o modelo do acervo vem deitado ou de quina e some no quadro; o desenho do estúdio ganha dele.
_HANDHELD_NATIVE = ("key", "lantern", "candle", "diary", "book", "bottle", "knife", "test_tube")
# Estes precisam de peças que se mexem (a folha da porta) ou têm no acervo só outra coisa com o mesmo nome.
_STUDIO_ONLY = ("door", "tv", "letter", "photo", "vhs_tape", "clock", "fire", "comment_card")
# Âncoras de cenário que ficam sempre no desenho do estúdio: arquitetura, ou o acervo só tem outra coisa com o nome.
_ANCHOR_STUDIO = (
    "porthole", "pipe", "periscope", "sonar", "window", "column", "banner", "blackboard", "judge_bench", "control_panel",
    "ceiling_lamp", "lamp_post", "flag", "lectern", "bush",
)

# Catálogo mínimo embutido: vale quando o arquivo não existe na máquina.
_FALLBACK = [
    {"id": "payphone-stand-f97728", "title": "Payphone Stand", "type": "prop", "triangles": 746},
    {"id": "suitcase-6c392f", "title": "Suitcase", "type": "prop", "triangles": 760},
    {"id": "dining-chair-530532", "title": "Dining Chair", "type": "prop", "triangles": 640},
]

_lock = threading.Lock()
_failed: set = set()


class AssetError(RuntimeError):
    """O modelo não pôde ser baixado ou não é um `.glb` válido."""


def catalog_path() -> Path:
    return Path(os.environ.get("VF_POLYFORK_CATALOG") or ROOT / "tools" / "polyfork" / "catalog.json")


def cache_dir() -> Path:
    return Path(os.environ.get("VF_PROPS_CACHE_DIR") or ROOT / "remotion_studio" / "public" / "assets" / "props_cache")


def offline() -> bool:
    return (os.environ.get("VF_ASSETS_OFFLINE") or "").strip().lower() in {"1", "true", "yes", "on"}


@lru_cache(maxsize=4)
def _read_catalog(path: str) -> List[Dict[str, Any]]:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            assets = json.load(handle)["assets"]
        return [a for a in assets if a.get("id") and a.get("title")]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.info("Catálogo do Polyfork indisponível (%s); usando o embutido.", exc)
        return _FALLBACK


def _words(text: str) -> List[str]:
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in re.findall(r"[a-z0-9]+", text.lower())]


def find_asset(kind: str) -> Optional[Dict[str, Any]]:
    """Modelo cujo título traz todas as palavras do objeto, com o mínimo de palavras a mais; nada parecido, nada feito."""
    if kind in _STUDIO_ONLY:
        return None
    assets = _read_catalog(str(catalog_path()))
    for term in search_terms(kind):
        wanted = _words(term)
        if not wanted:
            continue
        scored = []
        for asset in assets:
            title = _words(asset["title"])
            extra = len(title) - len(wanted)
            # O objeto é a última palavra do nome: `Key Rack` não é uma chave.
            if asset.get("type") not in _TYPES or (asset.get("triangles") or 0) > MAX_TRIANGLES or extra > MAX_EXTRA_WORDS or not set(wanted) <= set(title):
                continue
            if title[-1] != wanted[-1] and extra:
                continue
            rank = int(_TYPES.index(asset["type"]) >= 3)
            scored.append((rank, extra, (asset.get("triangles") or 0), asset["id"], asset))
        if scored:
            return min(scored, key=lambda s: s[:4])[4]
    return None


def glb_document(blob: bytes) -> Dict[str, Any]:
    if len(blob) < 20 or blob[:4] != b"glTF" or blob[16:20] != b"JSON":
        raise AssetError("o arquivo não é um .glb")
    size = struct.unpack("<I", blob[12:16])[0]
    try:
        return json.loads(blob[20:20 + size])
    except ValueError as exc:
        raise AssetError("cabeçalho do .glb ilegível") from exc


def _matrix(node: Dict[str, Any]) -> np.ndarray:
    if node.get("matrix"):
        return np.array(node["matrix"], float).reshape(4, 4).T
    x, y, z, w = node.get("rotation") or (0, 0, 0, 1)
    turn = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])
    out = np.eye(4)
    out[:3, :3] = turn * np.array(node.get("scale") or (1, 1, 1), float)
    out[:3, 3] = node.get("translation") or (0, 0, 0)
    return out


def glb_size(blob: bytes) -> List[float]:
    """Largura, altura e profundidade do modelo em metros, na pose de repouso."""
    doc = glb_document(blob)
    nodes = doc.get("nodes") or []
    low, high = np.full(3, np.inf), np.full(3, -np.inf)

    def visit(index: int, parent: np.ndarray, depth: int) -> None:
        nonlocal low, high
        node = nodes[index]
        here = parent @ _matrix(node)
        for primitive in (doc["meshes"][node["mesh"]]["primitives"] if "mesh" in node else ()):
            box = doc["accessors"][primitive["attributes"]["POSITION"]]
            corners = np.array([[(box["min"], box["max"])[i >> a & 1][a] for a in range(3)] + [1.0] for i in range(8)])
            placed = (here @ corners.T).T[:, :3]
            low, high = np.minimum(low, placed.min(0)), np.maximum(high, placed.max(0))
        for child in node.get("children") or () if depth < 64 else ():
            visit(child, here, depth + 1)

    try:
        for root in doc["scenes"][doc.get("scene", 0)]["nodes"]:
            visit(root, np.eye(4), 0)
    except (KeyError, IndexError, TypeError) as exc:
        raise AssetError("estrutura do .glb incompleta") from exc
    size = high - low
    if not np.all(np.isfinite(size)) or size.max() <= 0:
        raise AssetError("o .glb não tem geometria")
    return [round(float(v), 3) for v in size]


class _SameHost(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
        if urllib.parse.urlsplit(newurl).hostname != urllib.parse.urlsplit(req.full_url).hostname:
            raise AssetError("redirecionamento para outro servidor recusado")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _get(url: str, limit: int) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "video-studio/1.0"})
    try:
        with urllib.request.build_opener(_SameHost).open(request, timeout=TIMEOUT_SEC) as answer:
            data = answer.read(limit + 1)
    except (urllib.error.URLError, OSError) as exc:
        raise AssetError(f"download falhou: {exc}") from exc
    if len(data) > limit:
        raise AssetError("arquivo maior que o limite")
    return data


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".novo-")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def fetch_prop(kind: str) -> Optional[Dict[str, Any]]:
    """`{"glb", "size"}` do objeto, do cache ou da rede; None quando não há modelo e o desenho por código assume."""
    asset = find_asset(kind)
    if not asset or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", str(asset["id"])):
        return None
    slug = asset["id"]
    path = cache_dir() / f"{slug}.glb"
    with _lock:
        if path.is_file():
            try:
                return {"glb": f"{PUBLIC_PREFIX}/{slug}.glb", "size": glb_size(path.read_bytes())}
            except (AssetError, OSError) as exc:
                logger.warning("Modelo %s guardado com defeito, baixando de novo: %s", slug, exc)
        if offline() or slug in _failed:
            return None
        try:
            blob = _get(f"https://{MODEL_HOST}/cdn/{slug}.glb", MAX_BYTES)
            size = glb_size(blob)
            write_atomic(path, blob)
        except (AssetError, OSError) as exc:
            # Uma tentativa por processo: vídeo com o servidor fora do ar não espera em toda cena.
            _failed.add(slug)
            logger.warning("Objeto 3D %s não veio; o desenho por código assume: %s", kind, exc)
            return None
    logger.info("Objeto 3D %s guardado: %s", kind, slug)
    return {"glb": f"{PUBLIC_PREFIX}/{slug}.glb", "size": size}


def style_family(style_id: Any) -> str:
    """`2d`, `blocky` ou `soft`. Sem estilo informado vale `soft`, o comportamento dos roteiros antigos."""
    name = str(style_id or "").strip().lower()
    if not name:
        return "soft"
    from core.video_factory.style_registry import get_style

    style = get_style(name)
    if "stage3d" not in (style["engine"], style.get("stage")):
        return "2d"
    return "blocky" if name in BLOCKY_STYLES else "soft"


def resolve_prop(kind: str, style_id: Any = None, anchor: bool = False, llm: Optional[blueprint.Llm] = None, role: str = "") -> Dict[str, Any]:
    """De onde sai o desenho do objeto neste estilo.

    `role` "small" (coisa de mão que a história não destaca) com ícone pronto não gasta o modelo.

    Blueprint já guardado vale antes de tudo. Depois, blocado: receita nativa, blueprint, ícone em volume e só então o
    `.glb` (marcado `last_resort`). Suave/retrô: receita nativa, Polyfork, blueprint, ícone. 2D: desenho nativo,
    blueprint, ícone SVG. `lab_notebook` só tem caixas: nos suaves o modelo vale mais. Blueprint novo só com `llm`.
    """
    # `anchor` é móvel de cenário (`places.json`), com desenho próprio; `test_tube_rack` não é um `test_tube`.
    kind = kind if anchor else canonical_prop(kind)
    family = style_family(style_id)
    out: Dict[str, Any] = {"concept": kind, "family": family, "status": "ok"}
    # Âncora de lugar gerado não tem desenho no estúdio: é blueprint como qualquer objeto novo.
    studio = anchor and kind in places.ANCHOR_KINDS
    stored = None if studio else blueprint.cached(kind)
    if stored and llm:
        # Rascunho de um gerador antigo é refeito aqui; falhando, volta o mesmo.
        stored = blueprint.obtain(kind, llm)
    if stored:
        return {**out, "layer": "blueprint", "blueprint": stored}

    def made() -> Optional[Dict[str, Any]]:
        if studio or not llm or kind in NATIVE_3D or (role == "small" and resolve_icon(kind)):
            return None
        drawn = blueprint.obtain(kind, llm)
        return {**out, "layer": "blueprint", "blueprint": drawn} if drawn else None

    if studio and (family == "2d" or family == "blocky" or kind in _ANCHOR_STUDIO):
        return {**out, "layer": "native"}
    if family == "2d":
        if kind not in NATIVE_2D and (new := made()):
            return new
        layer = "native" if kind in NATIVE_2D else "svg_icon" if resolve_icon(kind) else ""
        return {**out, "layer": layer or "missing", **({} if layer else {"status": "missing"})}
    if kind in NATIVE_3D and (family == "blocky" or kind in _HANDHELD_NATIVE or kind in _STUDIO_ONLY):
        return {**out, "layer": "native"}
    if family == "blocky":
        if new := made():
            return new
        if resolve_icon(kind):
            return {**out, "layer": "icon"}
    found = fetch_prop(kind)
    if found:
        return {**out, "layer": "polyfork", **found, **({"status": "last_resort"} if family == "blocky" else {})}
    if kind in NATIVE_3D or studio:
        return {**out, "layer": "native"}
    if new := made():
        return new
    if resolve_icon(kind):
        return {**out, "layer": "icon"}
    return {**out, "layer": "missing", "status": "missing"}


def registry_path() -> Path:
    return Path(os.environ.get("VF_ASSET_REGISTRY") or ROOT / "remotion_studio" / "public" / "assets" / "generated" / "registry.json")


def record_resolutions(resolved: Sequence[Dict[str, Any]]) -> None:
    """Guarda em disco o que cada conceito usou em cada família de estilo. Falha de escrita nunca para o render."""
    if not resolved:
        return
    path = registry_path()
    with _lock:
        try:
            entries = json.loads(path.read_text(encoding="utf-8"))["entries"]
        except (OSError, ValueError, KeyError, TypeError):
            entries = {}
        for item in resolved:
            glb = item.get("glb")
            source = cache_dir() / Path(glb).name if glb else None
            blob = source.read_bytes() if source and source.is_file() else (
                resolve_icon(item["concept"]) if item["layer"] in ("icon", "svg_icon") else f"{item['layer']}:{item['concept']}").encode("utf-8")
            entries[f"{item['concept']}|{item['family']}"] = {
                "concept": item["concept"], "style_family": item["family"], "layer": item["layer"], "status": item["status"],
                "version": RESOLVER_VERSION, "hash": hashlib.sha256(blob).hexdigest()[:16],
                "license": LICENSE_NAME if item["layer"] == "polyfork" else "",
                **({"model": Path(glb).stem} if glb else {}),
            }
        try:
            write_atomic(path, json.dumps({"entries": entries}, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8"))
        except OSError as exc:
            logger.warning("Registro de objetos não gravado: %s", exc)


def prepare_props(scenes: Sequence[Dict[str, Any]], style_id: Any = None, llm: Optional[blueprint.Llm] = None) -> List[str]:
    """Liga cada objeto do palco (no cenário e na mão) ao desenho do estilo; devolve os que ficam sem modelo 3D.

    Decoração sem desenho nenhum sai da cena, com aviso: caixa genérica no lugar dela só atrapalha.
    """
    drawn: List[str] = []
    resolved: List[Dict[str, Any]] = []
    for scene in scenes:
        stage = ((scene.get("visual_elements") or {}).get("stage")) or {}
        aimed = {a.get("target_prop") for a in stage.get("actions") or ()} | {c.get("target") for c in stage.get("camera") or ()}
        gone: List[Dict[str, Any]] = []
        for prop in stage.get("props") or ():
            used = prop.get("focus") or prop.get("id") in aimed
            found = resolve_prop(prop["kind"], style_id, llm=llm, role="" if used or prop.get("socket") != "table" else "small")
            resolved.append(found)
            for key in ("glb", "size", "source", "blueprint"):
                prop.pop(key, None)
            prop["source"] = found["layer"]
            if found.get("blueprint"):
                prop["blueprint"] = found["blueprint"]
            elif found.get("glb"):
                prop.update(glb=found["glb"], size=found["size"])
            elif found["layer"] == "missing" and not used:
                logger.warning("Objeto de cena sem desenho, retirado: %s (%s)", prop["kind"], scene.get("id"))
                gone.append(prop)
            elif prop["kind"] not in drawn:
                drawn.append(prop["kind"])
        if gone:
            stage["props"] = [p for p in stage["props"] if p not in gone]
        for actor in stage.get("actors") or ():
            for key in ("hand_glb", "hand_size", "hand_blueprint"):
                actor.pop(key, None)
            held = actor.get("prop_in_hand")
            if not held or held in ("shirt", "hazard_bag", "phone"):
                continue
            found = resolve_prop(held, style_id, llm=llm, role="" if canonical_prop(held) in STORY_OBJECTS else "small")
            resolved.append(found)
            if found.get("blueprint"):
                actor["hand_blueprint"] = found["blueprint"]
            elif found.get("glb"):
                actor.update(hand_glb=found["glb"], hand_size=found["size"])
    record_resolutions(resolved)
    return drawn


def prepare_set_pieces(scenes: Sequence[Dict[str, Any]], style_id: Any = None) -> List[str]:
    """Liga as peças do cenário 3D aos modelos do acervo; devolve os tipos que ficam com a geometria por código."""
    drawn: List[str] = []
    blocky = style_family(style_id) == "blocky"
    for scene in scenes:
        stage = ((scene.get("visual_elements") or {}).get("stage")) or {}
        for piece in (stage.get("set_3d") or {}).get("pieces") or ():
            piece.pop("glb", None)
            # O farol do bioma é feito por código, com a lanterna no lugar do facho. Mundo de blocos é todo por código.
            found = fetch_prop(piece["kind"]) if piece["kind"] != "lighthouse" and not blocky else None
            if found:
                piece["glb"] = found["glb"]
            elif piece["kind"] not in drawn:
                drawn.append(piece["kind"])
    return drawn


def prepare_places(scenes: Sequence[Dict[str, Any]], style_id: Any = None) -> List[str]:
    """Liga cada âncora dos lugares por dados ao desenho do estilo; devolve os lugares preparados."""
    used: List[str] = []
    resolved: List[Dict[str, Any]] = []
    for scene in scenes:
        stage = ((scene.get("visual_elements") or {}).get("stage")) or {}
        anchors = (stage.get("set_3d") or {}).get("anchors") or ()
        for anchor in anchors:
            found = resolve_prop(anchor["kind"], style_id, anchor=True)
            resolved.append(found)
            for key in ("glb", "size", "source", "blueprint"):
                anchor.pop(key, None)
            anchor["source"] = found["layer"]
            if found["status"] == "missing":
                kind = places.stand_in(anchor["slot"], [a["kind"] for a in anchors])
                logger.warning("Âncora sem desenho: %s vira %s", anchor["kind"], kind)
                anchor.update(kind=kind, source="native")
            if found.get("blueprint"):
                anchor["blueprint"] = found["blueprint"]
            elif found.get("glb"):
                anchor.update(glb=found["glb"], size=found["size"])
        if anchors:
            stage.pop("backdrop", None)
            place = stage["set_3d"].get("place")
            if place not in used:
                used.append(place)
    record_resolutions(resolved)
    return used


def used_models(scenes: Sequence[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Modelos do Polyfork que entram no vídeo, sem repetir."""
    refs: List[str] = []
    for scene in scenes:
        stage = ((scene.get("visual_elements") or {}).get("stage")) or {}
        found = [p.get("glb") for p in stage.get("props") or ()]
        found += [a.get("hand_glb") for a in stage.get("actors") or ()]
        found += [p.get("glb") for p in (stage.get("set_3d") or {}).get("pieces") or ()]
        found += [a.get("glb") for a in (stage.get("set_3d") or {}).get("anchors") or ()]
        refs += [r for r in found if r and str(r).startswith(f"{PUBLIC_PREFIX}/") and r not in refs]
    titles = {a["id"]: a["title"] for a in _read_catalog(str(catalog_path()))}
    return [
        {"id": slug, "title": titles.get(slug, slug), "author": "Polyfork (polyfork.dev)", "license": LICENSE_NAME,
         "license_url": LICENSE_URL, "url": f"https://{MODEL_HOST}/cdn/{slug}.glb"}
        for slug in sorted({Path(str(r)).stem for r in refs})
    ]


def credits_text(models: Sequence[Dict[str, str]]) -> str:
    if not models:
        return ""
    lines = [f'- "{m["title"]}" por {m["author"]}, {m["license"]} ({m["license_url"]}). Modelo: {m["url"]} (id {m["id"]})' for m in models]
    return "\n".join(["Modelos 3D usados neste vídeo (adaptados: escala, posição e iluminação):", *lines]) + "\n"


def write_credits(job_dir: str, scenes: Sequence[Dict[str, Any]]) -> str:
    """Grava `credits.txt` na pasta do job e devolve o texto pronto para a descrição; sem Polyfork, não há arquivo."""
    text = credits_text(used_models(scenes))
    path = Path(job_dir) / CREDITS_FILENAME
    if text:
        write_atomic(path, text.encode("utf-8"))
    else:
        path.unlink(missing_ok=True)
    return text


def sync_catalog() -> int:
    """Atualiza o catálogo local, só com os campos que a busca usa."""
    raw = json.loads(_get(CATALOG_URL, 20 * 1024 * 1024))
    assets = [{k: a[k] for k in ("id", "title", "type", "triangles")} for a in raw["assets"]]
    slim = {"site": raw["site"], "licence": raw["licence"], "source": CATALOG_URL, "assets": assets}
    write_atomic(catalog_path(), ("{" + ",\n".join(
        f"{json.dumps(k)}: " + ("[\n" + ",\n".join(json.dumps(a, ensure_ascii=False) for a in v) + "\n]" if k == "assets" else json.dumps(v)) for k, v in slim.items()
    ) + "}\n").encode("utf-8"))
    _read_catalog.cache_clear()
    return len(assets)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Catálogo e modelos do Polyfork para o palco 3D.")
    parser.add_argument("command", choices=("sync", "fetch"))
    parser.add_argument("props", nargs="*", default=[])
    args = parser.parse_args(argv)
    if args.command == "sync":
        print(f"{sync_catalog()} modelos no catálogo")
        return 0
    for name in args.props:
        kind = canonical_prop(name)
        print(kind, fetch_prop(kind) or "sem modelo: desenho por código")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
