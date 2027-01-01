"""Ícones fora do vocabulário fixo, resolvidos sem rede nos acervos locais `@iconify-json/*`.

O estúdio desenha todo ícone como traço numa malha 100×100 (`styles/primitives/icons.ts`). Aqui o SVG do acervo vira
um único `d` nessa mesma malha, então qualquer motor (quadro branco, colagem, palco 2D ou 3D) o usa sem saber de onde veio.
"""

import json
import logging
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.etree import ElementTree

from core.video_factory.prop_names import canonical_prop, slug
from core.video_factory.style_vocabulary import ICONS

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
# Os de traço vêm primeiro: combinam com o desenho dos ícones do estúdio.
ICON_SETS = ("lucide", "tabler", "mdi", "game-icons")
GRID = 100.0
MAX_PATH = 9000

_SYNONYMS = {
    "payphone": ("phone-call", "old-phone", "deskphone", "phone"),
    "vhs_tape": ("cassette-tape", "cassette", "video-tape"),
    "tape_player": ("cassette-tape", "radio"),
    "tv": ("tv", "television-classic", "device-tv-old"),
    "door": ("door", "door-closed"),
    "table": ("table-furniture", "desk", "table-picnic"),
    "chair": ("chair-rolling", "armchair", "wooden-chair"),
    "letter": ("mail", "email"),
    "photo": ("photo", "image"),
    "suitcase": ("briefcase", "luggage"),
    "crate": ("package", "box"),
    "gravestone": ("tombstone", "grave-stone"),
    "trash_can": ("trash",),
    "gun": ("pistol",),
    "car": ("car",),
    "lamp": ("lamp",),
    "control_panel": ("view-dashboard", "dashboard", "gauge"),
    "diary": ("notebook", "book"),
    "lab_notebook": ("notebook-pen", "notebook", "book"),
    "test_tube": ("test-tube", "flask-conical"),
    "magnifying_glass": ("search", "magnify"),
    "flask": ("flask-conical", "flask"),
    "petri_dish": ("petri-dish", "circle-dashed"),
    "map_marker": ("map-marker", "map-pin"),
}


def iconify_dir() -> Path:
    return Path(os.environ.get("VF_ICONIFY_DIR") or ROOT / "remotion_studio" / "node_modules" / "@iconify-json")


def icon_set_file(prefix: str) -> Path:
    """Um pacote por acervo (`<prefixo>/icons.json`); uma pasta com os `<prefixo>.json` soltos também serve."""
    flat = iconify_dir() / f"{prefix}.json"
    return flat if flat.is_file() else iconify_dir() / prefix / "icons.json"


@lru_cache(maxsize=8)
def _load(path: str) -> Dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as exc:
        logger.info("Acervo de ícones indisponível (%s): %s", Path(path).stem, exc)
        return {}


def _body(name: str, data: Dict[str, Any]) -> Optional[Tuple[str, float, float, float, float]]:
    """SVG do ícone e sua janela, seguindo apelidos simples do acervo."""
    icons, aliases = data.get("icons") or {}, data.get("aliases") or {}
    for _ in range(4):
        if name in icons:
            icon = icons[name]
            size = [icon.get(k, data.get(k, d)) for k, d in (("left", 0), ("top", 0), ("width", 16), ("height", 16))]
            return (icon["body"], *map(float, size))
        alias = aliases.get(name)
        if not alias or set(alias) - {"parent"}:
            return None
        name = alias["parent"]
    return None


_TOKEN = re.compile(r"([MmLlHhVvCcSsQqTtAaZz])|(-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)")
_ARGS = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}


def _parse(d: str) -> List[Tuple[str, List[float]]]:
    """Comandos do caminho. As duas marcas do arco podem vir coladas ao número seguinte (`a1 1 0 01.5 2`)."""
    out: List[Tuple[str, List[float]]] = []
    for command, tail in re.findall(r"([A-Za-z])([^A-DF-Za-df-z]*)", d):
        size = _ARGS.get(command.upper())
        if size is None:
            raise ValueError(f"comando desconhecido: {command}")
        numbers: List[float] = []
        at = 0
        while at < len(tail):
            if tail[at] in " ,\t\r\n+":
                at += 1
                continue
            if size == 7 and len(numbers) % 7 in (3, 4):
                numbers.append(float(tail[at]))
                at += 1
                continue
            match = _TOKEN.match(tail, at)
            if not match or match.group(2) is None:
                raise ValueError("número inválido")
            numbers.append(float(match.group(2)))
            at = match.end()
        if (size == 0 and numbers) or (size and (not numbers or len(numbers) % size)):
            raise ValueError("quantidade de números inválida")
        for i in range(0, max(1, len(numbers)), size or 1):
            # Pares extras depois de um `M` são linhas.
            follow = {"M": "L", "m": "l"}.get(command, command) if i else command
            out.append((follow, numbers[i:i + size] if size else []))
    return out


def _fmt(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".") or "0"


def scale_path(d: str, k: float, dx: float, dy: float) -> str:
    """Mesmo desenho em outra escala: absolutos também andam, relativos só crescem."""
    parts = []
    for i, (command, n) in enumerate(_parse(d)):
        # O primeiro `m` de um caminho é absoluto, mesmo escrito em minúscula.
        fixed = command.isupper() or (i == 0 and command == "m")
        upper = command.upper()
        x, y = (dx, dy) if fixed else (0.0, 0.0)
        if upper == "A":
            values = [n[0] * k, n[1] * k, n[2], n[3], n[4], n[5] * k + x, n[6] * k + y]
        elif upper == "H":
            values = [n[0] * k + x]
        elif upper == "V":
            values = [n[0] * k + y]
        else:
            values = [v * k + (y if j % 2 else x) for j, v in enumerate(n)]
        parts.append(("M" if i == 0 and command == "m" else command) + ",".join(_fmt(v) for v in values))
    return " ".join(parts)


def _shape(tag: str, a: Dict[str, str]) -> str:
    def num(key: str, default: float = 0.0) -> float:
        return float(a.get(key, default))

    if tag == "path":
        return a.get("d", "")
    if tag in ("circle", "ellipse"):
        rx, ry = (num("r"), num("r")) if tag == "circle" else (num("rx"), num("ry"))
        return f"M{num('cx') - rx},{num('cy')} a{rx},{ry} 0 1 0 {2 * rx},0 a{rx},{ry} 0 1 0 {-2 * rx},0 Z"
    if tag == "rect":
        x, y, w, h = num("x"), num("y"), num("width"), num("height")
        r = min(num("rx", num("ry")), w / 2, h / 2)
        if not r:
            return f"M{x},{y} h{w} v{h} h{-w} Z"
        arc = f"a{r},{r} 0 0 1"
        return f"M{x + r},{y} h{w - 2 * r} {arc} {r},{r} v{h - 2 * r} {arc} {-r},{r} h{2 * r - w} {arc} {-r},{-r} v{2 * r - h} {arc} {r},{-r} Z"
    if tag == "line":
        return f"M{num('x1')},{num('y1')} L{num('x2')},{num('y2')}"
    if tag in ("polyline", "polygon"):
        return f"M{a.get('points', '').strip()}" + (" Z" if tag == "polygon" else "")
    return ""


def svg_to_path(body: str, left: float, top: float, width: float, height: float) -> str:
    """SVG do acervo como um único `d` na malha 100×100, centralizado e com margem de 6."""
    k = (GRID - 12) / max(width, height)
    dx, dy = (GRID - width * k) / 2 - left * k, (GRID - height * k) / 2 - top * k
    root = ElementTree.fromstring(f"<g>{body}</g>")
    parts = []
    for node in root.iter():
        tag = node.tag.split("}")[-1]
        if node.get("transform") or tag in ("animate", "animateTransform", "mask", "clipPath", "use", "text", "defs"):
            raise ValueError(f"SVG com recurso que não vira traço: {tag}")
        d = _shape(tag, node.attrib)
        if d:
            parts.append(scale_path(d, k, dx, dy))
    path = " ".join(parts)
    if not path or len(path) > MAX_PATH:
        raise ValueError("ícone vazio ou detalhado demais")
    return path


def _candidates(name: str) -> List[Tuple[str, str]]:
    """`(acervo, ícone)` do mais ao menos parecido; todas as palavras pedidas precisam estar no nome do ícone."""
    wanted = [name.replace("_", "-"), *_SYNONYMS.get(name, ())]
    loaded = [(prefix, _load(str(icon_set_file(prefix)))) for prefix in ICON_SETS]
    found = []
    for term in wanted:
        for prefix, data in loaded:
            for exact in (term, f"{term}-outline"):
                if exact in (data.get("icons") or {}) or exact in (data.get("aliases") or {}):
                    found.append((prefix, exact))
    if found:
        return found
    words = set(name.split("_"))
    loose = [(len(icon), order, prefix, icon) for order, (prefix, data) in enumerate(loaded) for icon in data.get("icons") or {} if words <= set(icon.split("-"))]
    return [(prefix, icon) for _, _, prefix, icon in sorted(loose)[:6]]


@lru_cache(maxsize=512)
def resolve_icon(name: str) -> str:
    """`d` do ícone na malha do estúdio, ou vazio quando o acervo não tem nada com esse nome."""
    key = canonical_prop(name)
    if not key or key in ICONS:
        return ""
    for prefix, icon in _candidates(key):
        found = _body(icon, _load(str(icon_set_file(prefix))))
        if not found:
            continue
        try:
            return svg_to_path(*found)
        except (ValueError, ElementTree.ParseError) as exc:
            logger.debug("Ícone %s:%s descartado: %s", prefix, icon, exc)
    return ""


_SAFE_PATH = re.compile(r"[MmLlHhVvCcSsQqTtAaZz0-9eE,.\s+-]+")


def icon_paths(names: Any, known: Any = None) -> Dict[str, str]:
    """Desenhos a injetar na cena. `known` guarda os já resolvidos: um servidor só de render não precisa do acervo."""
    saved = known if isinstance(known, dict) else {}
    out = {}
    for raw in names:
        name = slug(raw)
        if not name or name in ICONS:
            continue
        path = resolve_icon(name) or saved.get(name) or ""
        if isinstance(path, str) and path and len(path) <= MAX_PATH and _SAFE_PATH.fullmatch(path):
            out[name] = path
    return out
