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
# Interiores trocam o palco para o cômodo; os demais mantêm o mundo.
INDOOR_SHELLS = ("room", "hull_tunnel", "hall_podium")

# Lugares que os biomas e mundos antigos já atendem: não são "cenário que o estúdio não tem".
_BIOME_PLACES = (
    r"farol|lighthouse|floresta|forest|mata|selva|praia|beach|litoral|costa|deserto|desert|montanha|mountain|caverna|cave|"
    r"hospital|enfermaria|uti|trem|train|estacao|mar|sea|ocean|oceano|navio|barco|ship|ilha|rua|street|avenida|beco|calcada|"
    r"corredor|corridor|cidade|city|campo|fazenda|sitio|cabana"
)
# Sala de casa é o próprio cômodo com sofá.
_DOMESTIC = r"sala|sala de estar|living room|room|casa|house|home|apartamento|apartment|lar|porao|sotao"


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


def all_places() -> Dict[str, Dict[str, Any]]:
    return {**table(), **dynamic()}


def pattern_of(place: str) -> str:
    return rf"\b(?:{all_places()[place]['words']})\b"


def named(text: Any) -> str:
    """Lugar da tabela que a fala cita (o primeiro da tabela), ou vazio."""
    said = fold(text)
    return next((name for name in all_places() if re.search(pattern_of(name), said)), "")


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
    if re.fullmatch(_DOMESTIC, said):
        return "domestic"
    return "biome" if re.search(rf"\b(?:{_BIOME_PLACES})\b", said) else "unknown"


def set_for(place: str) -> Dict[str, Any]:
    """`stage.set_3d` do lugar, pronto para os dois palcos."""
    row = all_places()[place]
    anchors: List[Dict[str, Any]] = []
    for index, (kind, slot) in enumerate(row["anchors"]):
        anchor: Dict[str, Any] = {"id": f"{kind}_{index + 1}", "kind": kind, "slot": slot}
        drawn = None if kind in ANCHOR_KINDS else blueprint.cached(kind)
        if drawn:
            anchor["blueprint"] = drawn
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
