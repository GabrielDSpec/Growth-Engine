"""Lugares como dado (`places.json`): casca, paleta, luz e de 3 a 6 âncoras em posições nomeadas.

Lugar novo = uma linha na tabela; os dois palcos montam a mesma casca a partir de `stage.set_3d`. O LLM só pode nomear
o lugar: cor e posição nunca vêm dele. Os biomas antigos (farol, floresta, hospital...) seguem em `grounding.py`.
"""

from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Sequence

from core.video_factory import asset_registry, blueprint

DATA_FILE = Path(__file__).with_name("places.json")

SHELLS = ("room", "hull_tunnel", "hall_podium", "outdoor_terrain", "water_deck")
LIGHTING = ("bright_clinical", "warm_indoor", "dim_industrial", "moonlit", "daylight", "alarm_tint")
SLOTS = ("back_wall", "left_side", "right_side", "center_table", "wall_mount", "ceiling")
PALETTE_KEYS = ("wall", "floor", "ceiling", "accent", "trim")
# Mesmos ids de `stage/places.ts`, que tem a medida e o desenho de cada um.
ANCHOR_KINDS = (
    "lab_bench", "microscope", "test_tube_rack", "beaker", "monitor", "whiteboard", "porthole", "pipe", "control_panel",
    "periscope", "sonar", "judge_bench", "lectern", "flag", "scales", "column", "banner", "bookshelf", "desk",
    "filing_cabinet", "globe", "blackboard", "stove", "fridge", "kitchen_sink", "window", "bed", "wardrobe",
    "ceiling_lamp", "bench", "bush", "lamp_post", "barrel", "crate",
)
MIN_ANCHORS = 2
# Noite, porão e alarme: parede clara apagaria a luz do lugar. Teto de luminância por superfície.
DARK_LIGHTING = ("moonlit", "dim_industrial", "alarm_tint")
MAX_DARK_LUMINANCE = {"wall": 0.3, "floor": 0.35, "ceiling": 0.45}
# Miolo das peças de parede, decidido por código. Mesmos ids de `stage/places.ts`.
SURFACE_DETAILS = ("frame_art", "gauges", "window_panes", "stars")
_DETAIL_OF = {"monitor": "gauges", "control_panel": "gauges", "sonar": "gauges", "whiteboard": "frame_art", "blackboard": "frame_art", "banner": "frame_art"}
_SPACE = r"\b(espacial|orbital|lunar|nave|cosmic[oa])\b"
# Céu de noite do lado de fora: nenhuma peça de parede mostra paisagem ou vidraça de dia.
_NIGHT_SKY = r"\b(observatorio|planetario|astronomic[oa]|noturn[oa]|noite)\b"
# Móvel do estúdio que ocupa o lugar de um objeto sem desenho.
_STAND_INS = {"wall_mount": ("window", "whiteboard", "banner"), "ceiling": ("ceiling_lamp",), "": ("crate", "barrel", "desk", "bench")}
# Interiores trocam o palco para o cômodo; os demais mantêm o mundo.
INDOOR_SHELLS = ("room", "hull_tunnel", "hall_podium")

# Fonte de verdade dos biomas montados de fato (`stage3d/CustomSet3D.tsx` e `stage2d/Sets2D.tsx`) e como a fala os cita.
MOUNTED_BIOMES = {
    "coast_lighthouse": r"farol|lighthouse|ilha",
    "forest": r"floresta|forest|mata|selva|bosque",
    "ocean_boat": r"barco|navio|ship|mar|sea|ocean|oceano|praia|beach|litoral|costa",
    "mountain": r"montanha|mountain|serra|penhasco",
    "desert": r"deserto|desert|dunas?",
    "cave": r"caverna|cave|gruta",
    "hospital": r"hospital|enfermaria|uti",
    "train": r"trem|train|vagao|ferrovia|estacao de (?:trem|metro)",
}
# Atendidos pelos mundos do palco (rua, beco, corredor), sem bioma.
_WORLD_PLACES = r"rua|street|avenida|beco|calcada|corredor|corridor|cidade|city"
_BIOME_PLACES = "|".join((*MOUNTED_BIOMES.values(), _WORLD_PLACES))
# Sala de casa é o próprio cômodo com sofá.
_DOMESTIC = r"sala|sala de estar|living room|room|casa|house|home|apartamento|apartment|lar|porao|sotao|cabana"
# Qualificador que muda a cara do bioma: "caverna de gelo" não é a caverna marrom.
_MODIFIER = (
    r"de (?:gelo|neve|cristal|cristais|lava|fogo|coral|doces|neon|ossos|ouro)|"
    r"(?:congelad|gelad|nevad|submers|vulcanic|alienigena|espacial|magic|encantad|radioativ|toxic|cristalin)[a-z]*"
)
_MODIFIED = re.compile(rf"\b(?:{_BIOME_PLACES}) (?:{_MODIFIER})\b")
# Lugares comuns que nenhum bioma monta. Os que também servem de assunto só contam com "na", "no", "da", "do".
_UNBUILT = re.compile(
    r"\b(?:estacao (?:espacial|lunar|orbital|polar|cientifica)|nave espacial|base (?:lunar|espacial|secreta|militar)|"
    r"(?:(?<=\bna )|(?<=\bno )|(?<=\bda )|(?<=\bdo )|(?<=\bnuma )|(?<=\bnum ))"
    r"(?:museu|castelo|igreja|templo|mercado(?! (?:de trabalho|financeiro))|fabrica|aeroporto|circo|teatro|vulcao|geleira|iceberg|"
    r"pantano|cemiterio|masmorra|foguete|oficina|fazenda|sitio|planeta [a-z]+))\b"
)


def fold(text: Any) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(text or "").lower()) if unicodedata.category(c) != "Mn")


@lru_cache(maxsize=1)
def table() -> Dict[str, Dict[str, Any]]:
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


def dynamic() -> Dict[str, Dict[str, Any]]:
    """Lugares gerados sob demanda (`on_demand.py`), no mesmo formato da tabela."""
    out: Dict[str, Dict[str, Any]] = {}
    for key, entry in asset_registry.entries("place").items():
        row = entry["payload"]
        if key not in table() and row.get("shell") in SHELLS and row.get("lighting") in LIGHTING:
            biome = next((r.get("biome") for r in table().values() if r["shell"] == row["shell"] and r.get("biome")), "")
            out[key] = {**row, "words": re.escape(fold(row.get("label") or key)), **({"biome": biome} if biome else {})}
    return out


def story_places() -> Dict[str, Dict[str, Any]]:
    """Lugares que pertencem à história (gerados ou marcados `story`): valem nas cenas seguintes e sobre qualquer mundo."""
    return {**{k: r for k, r in table().items() if r.get("story")}, **dynamic()}


def darkened(color: str, limit: float) -> str:
    """A mesma cor, escurecida até a luminância caber em `limit`."""
    rgb = [int(color[i:i + 2], 16) for i in (1, 3, 5)]

    def lum(values: Sequence[float]) -> float:
        lin = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (c / 255 for c in values)]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    for _ in range(40):
        if lum(rgb) <= limit:
            break
        rgb = [round(c * 0.93) for c in rgb]
    return "#" + "".join(f"{c:02X}" for c in rgb)


def stand_in(slot: str, taken: Sequence[str]) -> str:
    options = _STAND_INS.get(slot) or _STAND_INS[""]
    return next((k for k in options if k not in taken), options[0])


def surface_detail(kind: str, slot: str, lighting: str, label: str) -> str:
    """Miolo da peça de parede (`SURFACE_DETAILS`), ou vazio para o que não é de parede."""
    said = fold(label).replace("_", " ")
    night = lighting == "moonlit" or bool(re.search(_SPACE, said) or re.search(_NIGHT_SKY, said))
    if kind == "porthole":
        return "stars" if night else "window_panes"
    if kind == "window":
        return "stars" if night else "window_panes"
    detail = _DETAIL_OF.get(kind) or ("frame_art" if slot == "wall_mount" and kind not in ANCHOR_KINDS else "")
    return "stars" if night and detail == "frame_art" else detail


def all_places() -> Dict[str, Dict[str, Any]]:
    return {**table(), **dynamic()}


def pattern_of(place: str) -> str:
    return rf"\b(?:{all_places()[place]['words']})\b"


def named(text: Any) -> str:
    """Lugar da tabela que a fala cita (o primeiro da tabela), ou vazio."""
    said = fold(text)
    return next((name for name in all_places() if re.search(pattern_of(name), said)), "")


def custom(text: Any) -> str:
    """Lugar que a fala descreve e o estúdio não tem pronto ("caverna de gelo", "estação espacial"), ou vazio."""
    said = fold(text)
    found = _MODIFIED.search(said) or _UNBUILT.search(said)
    return found.group(0) if found else ""


_THEME_PLACE = re.compile(r"\b(?:dentro d(?:e uma?|a|o)|no interior d(?:e uma?|a|o)) ([a-z]+(?: de [a-z]+| [a-z]+)?)")


def theme_place(theme: Any) -> str:
    """Onde o tema diz que a história se passa ("dentro de uma relojoaria antiga"), ou vazio."""
    from core.video_factory import entities

    plain = " ".join(str(theme or "").split())
    said = fold(plain)
    for found in _THEME_PLACE.finditer(said):
        name = found.group(1)
        if entities.is_thing(name.split()[0]):
            continue
        return plain[found.start(1):found.end(1)].lower() if len(said) == len(plain) else name
    return ""


def other_place(text: Any) -> bool:
    """A fala leva a cena para um lugar fora da tabela que o estúdio já desenha (bioma, rua ou sala de casa)."""
    return bool(re.search(rf"\b(?:{_BIOME_PLACES}|sala|casa)\b", fold(text)))


def classify(name: Any) -> str:
    """Nome de lugar do manifesto: id da tabela, `biome`, `domestic`, vazio (nenhum) ou `unknown`."""
    said = " ".join(fold(name).replace("_", " ").split())
    if not said:
        return ""
    rows = all_places()
    if said.replace(" ", "_") in rows:
        return said.replace(" ", "_")
    found = next((k for k, row in rows.items() if re.search(pattern_of(k), said) or fold(row["label"]) == said), "")
    if found:
        return found
    # Modificador ambiental pede cenário próprio, mesmo com nome de bioma pronto.
    if custom(f"na {said}"):
        return "unknown"
    if re.fullmatch(_DOMESTIC, said):
        return "domestic"
    return "biome" if re.search(rf"\b(?:{_BIOME_PLACES})\b", said) else "unknown"


def set_for(place: str) -> Dict[str, Any]:
    """`stage.set_3d` do lugar, pronto para os dois palcos."""
    row = all_places()[place]
    anchors: List[Dict[str, Any]] = []
    for index, (kind, slot) in enumerate(row["anchors"]):
        drawn = None if kind in ANCHOR_KINDS else blueprint.cached(kind)
        if not drawn and kind not in ANCHOR_KINDS:
            # Sem desenho, o móvel do estúdio segura o ponto: o lugar não se desfaz.
            kind = stand_in(slot, [a["kind"] for a in anchors])
        anchor: Dict[str, Any] = {"id": f"{kind}_{index + 1}", "kind": kind, "slot": slot}
        if drawn:
            anchor["blueprint"] = drawn
        detail = surface_detail(kind, slot, row["lighting"], row.get("label") or place)
        if detail:
            anchor["surface_detail"] = detail
        anchors.append(anchor)
    out: Dict[str, Any] = {"place": place, "shell": row["shell"], "lighting": row["lighting"], "palette": dict(row["palette"]), "anchors": anchors}
    if row.get("biome"):
        # Terreno e cais reaproveitam o bioma existente.
        out.update(biome=row["biome"], time="day" if row["lighting"] == "daylight" else "night")
    return out


def resolved_anchors(set_3d: Any) -> Sequence[Dict[str, Any]]:
    """Âncoras que de fato vão aparecer: tipo que o estúdio desenha, em posição válida, sem o resolver ter desistido."""
    anchors = set_3d.get("anchors") if isinstance(set_3d, dict) else None
    return [a for a in anchors or [] if isinstance(a, dict) and (a.get("kind") in ANCHOR_KINDS or a.get("blueprint")) and a.get("slot") in SLOTS and a.get("source") != "missing"]
