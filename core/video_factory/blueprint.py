"""Objeto inédito como blueprint: só primitivas fechadas, validado antes de chegar ao palco.

O JSON aceito é desenhado por `stage3d/props/BlueprintMesh3D.tsx` e `stage2d/BlueprintProp2D.tsx`. `validate` também
normaliza (tamanho pela classe, base em y = 0, centro em x/z) e é idempotente: o contrato do palco o chama de novo.
"""

from __future__ import annotations

import inspect
import json
import logging
import math
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from core.video_factory import asset_registry

logger = logging.getLogger(__name__)

SHAPES = ("box", "cylinder", "sphere", "cone", "capsule", "torus")
# Triângulos de cada primitiva com os segmentos do renderizador mais detalhado.
TRIANGLES = {"box": 12, "cylinder": 64, "cone": 32, "sphere": 320, "capsule": 320, "torus": 400}
MAX_PARTS = 24
MAX_TRIANGLES = 6000
# Maior lado da peça pronta, em unidades de mundo (ator adulto = 1,8).
SIZE_CLASSES = {"tiny": 0.22, "handheld": 0.42, "tabletop": 0.68, "furniture": 1.5}
SOCKETS = ("hand", "mouth", "table", "wall", "floor")
MAX_RETRIES = 2
# Teto pedido ao modelo; o validador aceita até `MAX_PARTS`.
LLM_MAX_PARTS = 8
# Distância em OKLab abaixo da qual duas cores se leem como uma só no celular.
MIN_COLOR_GAP = 0.08
# Folga para considerar duas peças encostadas, em fração do maior lado.
TOUCH = 0.03
MIN_ASPECT = 0.35

Llm = Callable[[List[Dict[str, str]]], str]

SYSTEM = (
    "Você monta objetos de cenário com primitivas 3D. Responda SOMENTE um JSON no formato: "
    '{"label": "nome curto", "size_class": "tiny|handheld|tabletop|furniture", "socket": "hand|mouth|table|wall|floor", '
    '"grip_point": [x,y,z], "parts": [{"shape": "box|cylinder|sphere|cone|capsule|torus", "at": [x,y,z], "size": [largura,altura,profundidade], '
    '"turn": [graus_x,graus_y,graus_z], "color": "#RRGGBB"}]}. '
    "Eixos: x para a direita, y para cima, z para a câmera. `at` é o centro da peça. cylinder, cone e capsule ficam em pé no eixo y; "
    "torus é um anel de frente para a câmera. Use de 3 a 8 peças, TODAS encostadas ou sobrepostas entre si, com cores distintas e a "
    "silhueta reconhecível de frente. A peça principal é volumosa (nunca um palito) e o que é inclinado usa turn: um telescópio é um tubo "
    "grosso inclinado (turn z perto de 55) sobre um tripé aberto."
)


_TRIPLE = {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}
SCHEMA: Dict[str, Any] = {
    "type": "object", "additionalProperties": False, "required": ["label", "size_class", "socket", "grip_point", "parts"],
    "properties": {
        "label": {"type": "string"}, "size_class": {"type": "string", "enum": list(SIZE_CLASSES)},
        "socket": {"type": "string", "enum": list(SOCKETS)}, "grip_point": _TRIPLE,
        "parts": {"type": "array", "minItems": 1, "maxItems": LLM_MAX_PARTS, "items": {
            "type": "object", "additionalProperties": False, "required": ["shape", "at", "size", "turn", "color"],
            "properties": {"shape": {"type": "string", "enum": list(SHAPES)}, "at": _TRIPLE, "size": _TRIPLE, "turn": _TRIPLE, "color": {"type": "string"}},
        }},
    },
}


def takes_schema(llm: Any) -> bool:
    """LLM que só recebe `messages` segue valendo."""
    try:
        params = inspect.signature(llm).parameters
    except (TypeError, ValueError):
        return False
    return "response_schema" in params or any(p.kind is p.VAR_KEYWORD for p in params.values())


def call(llm: Llm, messages: List[Dict[str, str]], schema: Optional[Dict[str, Any]] = None) -> str:
    return llm(messages, response_schema=schema) if schema and takes_schema(llm) else llm(messages)


def _vector(raw: Any, low: float, high: float) -> Optional[List[float]]:
    if not isinstance(raw, (list, tuple)) or len(raw) != 3:
        return None
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and low <= v <= high for v in raw):
        return None
    return [float(v) for v in raw]


def _extent(size: Sequence[float], turn: Sequence[float]) -> List[float]:
    """Meia caixa alinhada aos eixos de uma peça girada (ordem XYZ, como no three.js)."""
    (a, b, c) = (math.radians(v) for v in turn)
    ca, sa, cb, sb, cc, sc = math.cos(a), math.sin(a), math.cos(b), math.sin(b), math.cos(c), math.sin(c)
    matrix = (
        (cb * cc, -cb * sc, sb),
        (ca * sc + sa * sb * cc, ca * cc - sa * sb * sc, -sa * cb),
        (sa * sc - ca * sb * cc, sa * cc + ca * sb * sc, ca * cb),
    )
    return [sum(abs(matrix[i][j]) * size[j] / 2 for j in range(3)) for i in range(3)]


def _floating(boxes: Sequence[Tuple[List[float], List[float]]], tolerance: float) -> List[int]:
    """Peças que não se ligam à primeira por nenhuma cadeia de peças encostadas."""
    seen, todo = {0}, [0]
    while todo:
        low, high = boxes[todo.pop()]
        for i, (other_low, other_high) in enumerate(boxes):
            if i not in seen and all(low[k] - tolerance <= other_high[k] and other_low[k] - tolerance <= high[k] for k in range(3)):
                seen.add(i)
                todo.append(i)
    return [i for i in range(len(boxes)) if i not in seen]


def _parsed(raw: Any) -> Any:
    if not isinstance(raw, str):
        return raw
    found = re.search(r"\{.*\}", raw, re.S)
    try:
        return json.loads(found.group(0)) if found else None
    except ValueError:
        return None


def _box(part: Dict[str, Any]) -> Tuple[List[float], List[float]]:
    half = _extent(part["size"], part["turn"])
    return [part["at"][k] - half[k] for k in range(3)], [part["at"][k] + half[k] for k in range(3)]


def snap(raw: Any) -> Any:
    """Encosta cada peça solta na vizinha ligada mais próxima; o que não dá para medir volta como veio."""
    raw = _parsed(raw)
    listed = raw.get("parts") if isinstance(raw, dict) else None
    if not isinstance(listed, list) or not 2 <= len(listed) <= MAX_PARTS:
        return raw
    parts = []
    for item in listed:
        item = dict(item) if isinstance(item, dict) else {}
        at, size, turn = _vector(item.get("at"), -100, 100), _vector(item.get("size"), 1e-4, 100), _vector(item.get("turn", [0, 0, 0]), -360, 360)
        if at is None or size is None or turn is None:
            return raw
        parts.append({**item, "at": at, "size": size, "turn": turn})
    boxes = [_box(p) for p in parts]
    for _ in parts:
        span = max(max(b[1][k] for b in boxes) - min(b[0][k] for b in boxes) for k in range(3))
        loose = _floating(boxes, span * TOUCH)
        if not loose:
            break
        joined = [i for i in range(len(parts)) if i not in loose]

        def move(i: int, j: int) -> List[float]:
            (low, high), (other_low, other_high) = boxes[i], boxes[j]
            lap = span * 0.01
            return [other_high[k] - low[k] - lap if low[k] > other_high[k] else other_low[k] - high[k] + lap if high[k] < other_low[k] else 0.0
                    for k in range(3)]

        _, i, shift = min((sum(v * v for v in move(i, j)), i, move(i, j)) for i in loose for j in joined)
        parts[i]["at"] = [parts[i]["at"][k] + shift[k] for k in range(3)]
        boxes[i] = _box(parts[i])
    return {**raw, "parts": parts}


def _oklab(color: str) -> Tuple[float, float, float]:
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)))
    l, m, s = (v ** (1 / 3) for v in (
        0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b,
        0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b,
        0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b))
    return (0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s)


def _hex(lab: Sequence[float]) -> str:
    big, a, b = lab
    l, m, s = ((big + x * a + y * b) ** 3 for x, y in ((0.3963377774, 0.2158037573), (-0.1055613458, -0.0638541728), (-0.0894841775, -1.291485548)))
    linear = (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
              -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
              -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s)
    out = (12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055 for c in (min(1.0, max(0.0, v)) for v in linear))
    return "#" + "".join(f"{round(v * 255):02X}" for v in out)


def color_gap(a: str, b: str) -> float:
    return math.dist(_oklab(a), _oklab(b))


def contrasted(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Peça toda de uma cor só não se lê: a maior fica e as outras ganham um tom mais claro ou mais escuro dela."""
    parts = payload["parts"]
    if len(parts) < 2 or any(color_gap(a["color"], b["color"]) >= MIN_COLOR_GAP for a in parts for b in parts):
        return payload
    main = max(range(len(parts)), key=lambda i: math.prod(parts[i]["size"]))
    light, a, b = _oklab(parts[main]["color"])
    second = _hex((light + (0.2 if light < 0.6 else -0.2), a, b))
    return {**payload, "parts": [p if i == main else {**p, "color": second} for i, p in enumerate(parts)]}


def validate(raw: Any) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """`(blueprint normalizado, [])` ou `(None, motivos)`."""
    raw = _parsed(raw)
    if not isinstance(raw, dict):
        return None, ["JSON inválido"]
    errors: List[str] = []
    size_class, socket = raw.get("size_class"), raw.get("socket")
    if size_class not in SIZE_CLASSES:
        errors.append(f"size_class deve ser um de {', '.join(SIZE_CLASSES)}")
    if socket not in SOCKETS:
        errors.append(f"socket obrigatório: {', '.join(SOCKETS)}")
    grip = _vector(raw.get("grip_point"), -100, 100)
    if grip is None:
        errors.append("grip_point obrigatório com três números")
    listed = raw.get("parts")
    if not isinstance(listed, list) or not 1 <= len(listed) <= MAX_PARTS:
        return None, [*errors, f"parts deve ter de 1 a {MAX_PARTS} peças"]
    parts: List[Dict[str, Any]] = []
    for index, item in enumerate(listed):
        item = item if isinstance(item, dict) else {}
        shape = item.get("shape")
        at = _vector(item.get("at"), -100, 100)
        size = _vector(item.get("size"), 1e-4, 100)
        turn = _vector(item.get("turn", [0, 0, 0]), -360, 360)
        color = str(item.get("color") or "")
        if shape not in SHAPES:
            errors.append(f"peça {index}: primitiva desconhecida {str(shape)[:20]!r}")
        elif at is None or size is None or turn is None:
            errors.append(f"peça {index}: at, size e turn precisam de três números, com size positivo")
        elif not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
            errors.append(f"peça {index}: cor inválida")
        else:
            parts.append({"shape": shape, "at": at, "size": size, "turn": turn, "color": color.upper()})
    if errors:
        return None, errors
    if sum(TRIANGLES[p["shape"]] for p in parts) > MAX_TRIANGLES:
        return None, [f"acima do teto de {MAX_TRIANGLES} triângulos"]
    boxes = []
    for part in parts:
        half = _extent(part["size"], part["turn"])
        boxes.append(([part["at"][k] - half[k] for k in range(3)], [part["at"][k] + half[k] for k in range(3)]))
    low = [min(b[0][k] for b in boxes) for k in range(3)]
    high = [max(b[1][k] for b in boxes) for k in range(3)]
    span = [high[k] - low[k] for k in range(3)]
    loose = _floating(boxes, max(span) * TOUCH)
    if loose:
        return None, [f"{len(loose)} peça(s) flutuando soltas (índices {', '.join(map(str, loose[:10]))}): mova cada uma até sobrepor a peça 0 ou outra já ligada"]
    k = SIZE_CLASSES[size_class] / max(span)
    origin = [(low[0] + high[0]) / 2, low[1], (low[2] + high[2]) / 2]

    def moved(point: Sequence[float]) -> List[float]:
        return [round((point[i] - origin[i]) * k, 4) + 0.0 for i in range(3)]

    return {
        "label": " ".join(str(raw.get("label") or "").split())[:40],
        "size_class": size_class,
        "socket": socket,
        "grip_point": moved(grip),
        "size": [round(v * k, 4) for v in span],
        "parts": [{**p, "at": moved(p["at"]), "size": [round(v * k, 4) for v in p["size"]]} for p in parts],
    }, []


def _piece(shape: str, at: Sequence[float], size: Sequence[float], color: str, turn: Sequence[float] = (0, 0, 0)) -> Dict[str, Any]:
    return {"shape": shape, "at": list(at), "size": list(size), "color": color, "turn": list(turn)}


# Objetos de história que o modelo pequeno desenha de um jeito irreconhecível: o estúdio traz o desenho.
CURATED: Dict[str, Dict[str, Any]] = {
    "pocket_watch": {"size_class": "handheld", "socket": "table", "grip_point": [0, 0.17, 0], "parts": [
        _piece("cylinder", (0, 0.17, 0), (0.34, 0.08, 0.34), "#D9A62E", (90, 0, 0)),
        _piece("cylinder", (0, 0.17, 0.035), (0.27, 0.03, 0.27), "#FBF6E6", (90, 0, 0)),
        _piece("box", (0, 0.215, 0.056), (0.022, 0.1, 0.012), "#23262E"),
        _piece("box", (0.035, 0.17, 0.056), (0.082, 0.02, 0.012), "#23262E"),
        _piece("cylinder", (0, 0.36, 0), (0.07, 0.05, 0.07), "#B8861F"),
        _piece("torus", (0, 0.425, 0), (0.1, 0.1, 0.022), "#D9A62E"),
    ]},
    "chest": {"size_class": "tabletop", "socket": "floor", "grip_point": [0, 0.25, 0], "parts": [
        _piece("box", (0, 0.17, 0), (0.7, 0.34, 0.42), "#9A6436"),
        _piece("cylinder", (0, 0.34, 0), (0.4, 0.7, 0.4), "#B5793F", (0, 0, 90)),
        _piece("box", (0, 0.34, 0), (0.72, 0.05, 0.44), "#5A3A22"),
        _piece("box", (-0.23, 0.27, 0), (0.06, 0.52, 0.46), "#D9A62E"),
        _piece("box", (0.23, 0.27, 0), (0.06, 0.52, 0.46), "#D9A62E"),
        _piece("box", (0, 0.3, 0.225), (0.12, 0.14, 0.03), "#E8C25A"),
        _piece("box", (0, 0.29, 0.245), (0.025, 0.06, 0.01), "#23262E"),
    ]},
    "padlock": {"size_class": "handheld", "socket": "table", "grip_point": [0, 0.13, 0], "parts": [
        _piece("torus", (0, 0.25, 0), (0.2, 0.22, 0.035), "#AAB4C2"),
        _piece("box", (0, 0.12, 0), (0.28, 0.24, 0.09), "#D9A62E"),
        _piece("cylinder", (0, 0.14, 0.048), (0.06, 0.012, 0.06), "#23262E", (90, 0, 0)),
        _piece("box", (0, 0.09, 0.048), (0.025, 0.07, 0.012), "#23262E"),
    ]},
    "flower": {"size_class": "handheld", "socket": "table", "grip_point": [0, 0.12, 0], "parts": [
        _piece("cylinder", (0, 0.07, 0), (0.18, 0.14, 0.18), "#B4552F"),
        _piece("cylinder", (0, 0.3, 0), (0.035, 0.36, 0.035), "#3F8F46"),
        _piece("sphere", (0.07, 0.25, 0), (0.13, 0.05, 0.05), "#4FA858", (0, 0, 28)),
        _piece("sphere", (-0.07, 0.31, 0), (0.13, 0.05, 0.05), "#4FA858", (0, 0, -28)),
        *[_piece("sphere", (x, 0.52 + y, 0), (0.12, 0.12, 0.06), "#E8557A") for x, y in ((0, 0.1), (0.095, 0.031), (0.059, -0.081), (-0.059, -0.081), (-0.095, 0.031))],
        _piece("sphere", (0, 0.52, 0.035), (0.11, 0.11, 0.06), "#FFD24A"),
    ]},
}


def curated(concept: Any) -> Optional[Dict[str, Any]]:
    data = CURATED.get(asset_registry.concept_key(concept))
    return validate(data)[0] if data else None


def cached(concept: Any) -> Optional[Dict[str, Any]]:
    built = curated(concept)
    if built:
        return built
    entry = asset_registry.get("prop_blueprint", concept)
    return validate(entry["payload"])[0] if entry else None


def obtain(concept: str, llm: Optional[Llm] = None, hint: str = "") -> Optional[Dict[str, Any]]:
    """Do registro; senão, do LLM com até `MAX_RETRIES` regerações dirigidas pelos motivos. Nada válido: None.

    Rascunho de um gerador antigo é refeito, e continua valendo se a nova tentativa falhar.
    """
    built = curated(concept)
    if built:
        return built
    entry = asset_registry.get("prop_blueprint", concept)
    found = validate(entry["payload"])[0] if entry else None
    if not llm:
        return found
    stamp = asset_registry.impression(SYSTEM)
    key = f"blueprint:{asset_registry.concept_key(concept)}"
    if (found and not asset_registry.stale(entry, stamp)) or asset_registry.rejected(key, stamp):
        return found
    name = str(concept).replace("_", " ")
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"Objeto: {name}. {hint}".strip()}]
    for _ in range(1 + MAX_RETRIES):
        try:
            reply = call(llm, messages, SCHEMA)
        except Exception as exc:  # o LLM fora do ar nunca derruba o render
            logger.warning("Blueprint de %s sem LLM: %s", name, exc)
            return found
        # Peça solta se encosta por código: não vale gastar outra chamada com isso.
        payload, errors = validate(snap(reply))
        # Móvel que é só uma haste não se lê no quadro vertical.
        if payload and payload["size_class"] == "furniture" and payload["size"][0] < MIN_ASPECT * payload["size"][1]:
            payload, errors = None, ["silhueta fina demais vista de frente: alargue a peça principal e incline com turn o que for inclinado"]
        if payload:
            payload = contrasted(payload)
            asset_registry.put("prop_blueprint", concept, payload, "blueprint", generator=stamp)
            return payload
        logger.info("Blueprint de %s recusado: %s", name, "; ".join(errors))
        messages = [*messages[:2], {"role": "assistant", "content": str(reply)[:4000]},
                    {"role": "user", "content": f"Recusado: {'; '.join(errors[:6])}. Corrija só isso e devolva o JSON inteiro."}]
    # Respondeu em JSON e não serviu: é o veredito. Resposta ilegível pode ser falha passageira.
    if "{" in str(reply):
        asset_registry.reject(key, stamp)
    return found
