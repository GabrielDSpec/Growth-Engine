"""Objetos 3D fora do kit do estúdio: acha no catálogo local do Polyfork, baixa uma vez e guarda o `.glb`.

O catálogo (`tools/polyfork/catalog.json`) e os modelos já baixados ficam no projeto, então o render não usa rede. Sem
modelo, a cena segue com o desenho por código de `stage3d/props/ProceduralProp3D.tsx`.

Uso: `python -m core.video_factory.asset_resolver [sync | fetch objeto ...]`
"""

import argparse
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

from core.video_factory.prop_names import canonical_prop, search_terms

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
CATALOG_URL = "https://raw.githubusercontent.com/lucas-martinic/polyfork-catalog/main/catalog.json"
MODEL_HOST = "polyfork.dev"
PUBLIC_PREFIX = "assets/props_cache"
MAX_BYTES = 3 * 1024 * 1024
MAX_TRIANGLES = 6000
MAX_EXTRA_WORDS = 2
TIMEOUT_SEC = 15
_TYPES = ("prop", "attachment", "vehicle")
# Estes precisam de peças que se mexem (a folha da porta) ou têm no acervo só outra coisa com o mesmo nome.
_STUDIO_ONLY = ("door", "tv", "letter", "photo", "vhs_tape", "clock", "fire", "comment_card")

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
            scored.append((extra, (asset.get("triangles") or 0), asset["id"], asset))
        if scored:
            return min(scored, key=lambda s: s[:3])[3]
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


def prepare_props(scenes: Sequence[Dict[str, Any]]) -> List[str]:
    """Liga cada objeto do palco ao seu modelo antes do render e devolve os que ficam com o desenho por código."""
    drawn = []
    for scene in scenes:
        stage = ((scene.get("visual_elements") or {}).get("stage")) or {}
        for prop in stage.get("props") or ():
            found = fetch_prop(prop["kind"])
            for key in ("glb", "size"):
                prop.pop(key, None)
            if found:
                prop.update(found)
            elif prop["kind"] not in drawn:
                drawn.append(prop["kind"])
    return drawn


def prepare_set_pieces(scenes: Sequence[Dict[str, Any]]) -> List[str]:
    """Liga as peças do cenário 3D aos modelos do acervo; devolve os tipos que ficam com a geometria por código."""
    drawn: List[str] = []
    for scene in scenes:
        stage = ((scene.get("visual_elements") or {}).get("stage")) or {}
        for piece in (stage.get("set_3d") or {}).get("pieces") or ():
            piece.pop("glb", None)
            # O farol do bioma é feito por código, com a lanterna no lugar do facho.
            found = fetch_prop(piece["kind"]) if piece["kind"] != "lighthouse" else None
            if found:
                piece["glb"] = found["glb"]
            elif piece["kind"] not in drawn:
                drawn.append(piece["kind"])
    return drawn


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
