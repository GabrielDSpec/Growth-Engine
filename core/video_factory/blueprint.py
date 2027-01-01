"""Objeto inédito como blueprint: só primitivas fechadas, validado antes de chegar ao palco.

O JSON aceito é desenhado por `stage3d/props/BlueprintMesh3D.tsx` e `stage2d/BlueprintProp2D.tsx`. `validate` também
normaliza (tamanho pela classe, base em y = 0, centro em x/z) e é idempotente: o contrato do palco o chama de novo.
"""

from __future__ import annotations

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
    "torus é um anel de frente para a câmera. Use de 3 a 14 peças, TODAS encostadas ou sobrepostas entre si, com cores distintas e a "
    "silhueta reconhecível de frente. A peça principal é volumosa (nunca um palito) e o que é inclinado usa turn: um telescópio é um tubo "
    "grosso inclinado (turn z perto de 55) sobre um tripé aberto."
)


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


def validate(raw: Any) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """`(blueprint normalizado, [])` ou `(None, motivos)`."""
    if isinstance(raw, str):
        found = re.search(r"\{.*\}", raw, re.S)
        try:
            raw = json.loads(found.group(0)) if found else None
        except ValueError:
            raw = None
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


def cached(concept: Any) -> Optional[Dict[str, Any]]:
    entry = asset_registry.get("prop_blueprint", concept)
    return validate(entry["payload"])[0] if entry else None


def obtain(concept: str, llm: Optional[Llm] = None, hint: str = "") -> Optional[Dict[str, Any]]:
    """Do registro; senão, do LLM com até `MAX_RETRIES` regerações dirigidas pelos motivos. Nada válido: None."""
    found = cached(concept)
    key = f"blueprint:{asset_registry.concept_key(concept)}"
    if found or not llm or asset_registry.rejected(key):
        return found
    name = str(concept).replace("_", " ")
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"Objeto: {name}. {hint}".strip()}]
    for _ in range(1 + MAX_RETRIES):
        try:
            reply = llm(messages)
        except Exception as exc:  # o LLM fora do ar nunca derruba o render
            logger.warning("Blueprint de %s sem LLM: %s", name, exc)
            return None
        payload, errors = validate(reply)
        # Móvel que é só uma haste não se lê no quadro vertical.
        if payload and payload["size_class"] == "furniture" and payload["size"][0] < MIN_ASPECT * payload["size"][1]:
            payload, errors = None, ["silhueta fina demais vista de frente: alargue a peça principal e incline com turn o que for inclinado"]
        if payload:
            asset_registry.put("prop_blueprint", concept, payload, "blueprint")
            return payload
        logger.info("Blueprint de %s recusado: %s", name, "; ".join(errors))
        messages = [*messages[:2], {"role": "assistant", "content": str(reply)[:4000]},
                    {"role": "user", "content": f"Recusado: {'; '.join(errors[:6])}. Corrija só isso e devolva o JSON inteiro."}]
    # Respondeu em JSON e não serviu: é o veredito. Resposta ilegível pode ser falha passageira.
    if "{" in str(reply):
        asset_registry.reject(key)
    return None
