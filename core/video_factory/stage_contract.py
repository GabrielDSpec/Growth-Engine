"""Contrato `visual_elements.stage`: palco com atores, ações, câmera e efeitos, só com ids fechados."""

import math
import re
import unicodedata
from typing import Any, Dict, List, Optional

from core.video_factory.style_vocabulary import EXPRESSIONS, ICONS

# Mesmos ids de `remotion_studio/src/styles/stage/contract.ts`.
STAGE_WORLDS = ("street", "room", "xray_dark", "split_diagram", "dark_reveal", "studio_paper")
# Cenários montados com pacotes do Packsmith (`packsmith_bridge.py`).
PACK_WORLDS = ("nocturnal_alley", "retro_bedroom", "dim_corridor")
ALL_WORLDS = STAGE_WORLDS + PACK_WORLDS
STAGE_ACTIONS = (
    "idle", "walk_to", "run_to", "step_back", "hug_cling", "panic", "wave", "point",
    "look_down", "shock", "toss_prop", "shower", "explain", "celebrate", "fall",
)
STAGE_SHOTS = (
    "wide", "follow", "zoom_punch", "closeup", "pan", "split",
    "over_the_shoulder", "shot_reverse_shot", "low_angle", "high_angle", "dutch_angle", "fixed_cam",
)
_DIALOGUE_SHOTS = ("over_the_shoulder", "shot_reverse_shot")
STAGE_FX = (
    "radiation_aura", "particles_bounce", "beam_pierce", "stopwatch", "geiger_dial", "bar_graph",
    "glowing_handprints", "alert_banner", "dust", "water_drops", "heat_target",
)
STAGE_POSITIONS = ("off_left", "left", "center_left", "center", "center_right", "right", "off_right")
STAGE_ROLES = ("hero", "partner", "short", "extra")
STAGE_RIGS = ("stick", "flat", "silhouette")
STAGE_FACINGS = ("left", "right", "front")
STAGE_PROPS = ("shirt", "hazard_bag", *ICONS)

_ROLE_SCALE = {"hero": 1.0, "partner": 0.95, "short": 0.55, "extra": 0.9}
_COLORS = {
    "red": "#E5484D", "vermelho": "#E5484D", "blue": "#3B82F6", "azul": "#3B82F6", "green": "#39FF6A", "verde": "#39FF6A",
    "yellow": "#FFD21F", "amarelo": "#FFD21F", "orange": "#FF8A3D", "laranja": "#FF8A3D", "purple": "#8B5CF6", "roxo": "#8B5CF6",
    "pink": "#F472B6", "rosa": "#F472B6", "white": "#FFFFFF", "branco": "#FFFFFF", "black": "#1B1B1F", "preto": "#1B1B1F",
    "gray": "#8A8F98", "cinza": "#8A8F98", "cyan": "#22D3EE", "ciano": "#22D3EE", "brown": "#8A5A3B", "marrom": "#8A5A3B",
}
MAX_ACTORS, MAX_ACTIONS, MAX_SHOTS, MAX_FX = 4, 12, 6, 6
MAX_CAPTION_DELAY_SEC = 3.0

STAGE_EXAMPLE = (
    '"stage": {"world": "' + " | ".join(ALL_WORLDS) + '", '
    '"actors": [{"id": "a", "role": "' + " | ".join(STAGE_ROLES) + '", "start_at": "' + " | ".join(STAGE_POSITIONS) + '", '
    '"shirt_color": "blue", "glow_color": "green ou vazio", "expression": "happy", "prop_in_hand": "phone ou vazio", "speaking": false}], '
    '"actions": [{"actor": "a", "do": "' + " | ".join(STAGE_ACTIONS) + '", "target": "id de outro ator, se houver", '
    '"to": "posição, só para andar", "at_word": "palavra da narration que dispara a ação"}], '
    '"camera": [{"shot": "' + " | ".join(STAGE_SHOTS) + '", "target": "a", "at_word": "palavra"}], '
    '"fx": [{"type": "' + " | ".join(STAGE_FX) + '", "anchor": "a", "at_word": "palavra", "label": "texto curto", "value_from": 0, "value_to": 100}], '
    '"caption_delay_sec": 0} ou null'
)
STAGE_RULES = (
    "`stage` encena a fala com personagens: use nas cenas com pessoas ou acontecimentos e deixe null nas que são só dado. "
    "Use APENAS os ids listados, nunca coordenadas. De 1 a 3 atores, 2 a 4 ações por cena, com `at_word` copiada da `narration` da cena. "
    "Todo ator citado em `actions`, `camera` ou `fx` precisa existir em `actors`. Mude `world` ou a ação entre cenas seguidas. "
    "`value_from` e `value_to` só com números ditos na fala; `bar_graph` sem valores mostra a queda com o quadrado da distância entre dois atores. "
    "`speaking` só é true quando o ator conversa em cena; na narração em off deixe false. "
    "`caption_delay_sec` (até 1) só quando a imagem deve revelar a surpresa antes do texto."
)


def _plain(value: Any) -> str:
    text = unicodedata.normalize("NFD", str(value or "").lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def _pick(value: Any, options: Any) -> str:
    key = str(value or "").strip().lower()
    return key if key in options else ""


def _number(value: Any, low: float, high: float) -> Optional[float]:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(str(value).strip().replace(",", ".").rstrip("%"))
    except ValueError:
        return None
    return round(min(high, max(low, number)), 3) if math.isfinite(number) else None


def _color(value: Any) -> str:
    text = str(value or "").strip()
    return text.upper() if re.fullmatch(r"#[0-9A-Fa-f]{6}", text) else _COLORS.get(text.lower(), "")


def _position(value: Any) -> Any:
    """Id de posição ou fração 0..1 da largura do palco (para roteiros feitos à mão)."""
    return _pick(value, STAGE_POSITIONS) or _number(value, -0.5, 1.5)


def _flag(value: Any) -> bool:
    return value is True or str(value).strip().lower() == "true"


def _items(raw: Any, limit: int) -> List[Dict[str, Any]]:
    return [item for item in raw if isinstance(item, dict)][:limit] if isinstance(raw, list) else []


def _tokens(text: Any) -> List[str]:
    return [t for t in (re.sub(r"[^\w²³]+", "", part) for part in _plain(text).split()) if t]


def _when(item: Dict[str, Any], spoken: List[str]) -> Dict[str, Any]:
    """`at` em segundos e `at_word` como índice ou palavra que existe mesmo na fala."""
    out: Dict[str, Any] = {}
    at = _number(item.get("at"), 0, 600)
    if at is not None:
        out["at"] = at
    word = item.get("at_word")
    if isinstance(word, int) and not isinstance(word, bool):
        if spoken:
            out["at_word"] = min(max(word, 0), len(spoken) - 1)
    elif word:
        token = next((t for t in _tokens(word) if t in spoken), "")
        if token:
            out["at_word"] = token
    return out


def _actor(item: Dict[str, Any], index: int, taken: List[str]) -> Dict[str, Any]:
    role = _pick(item.get("role"), STAGE_ROLES) or ("hero" if index == 0 else "partner")
    actor_id = re.sub(r"[^a-z0-9_]+", "_", _plain(item.get("id"))).strip("_")[:24] or f"ator_{index + 1}"
    if actor_id in taken:
        actor_id = f"{actor_id}_{index + 1}"
    start = _position(item.get("start_at"))
    out: Dict[str, Any] = {
        "id": actor_id,
        "role": role,
        "scale": _number(item.get("scale"), 0.35, 1.3) or _ROLE_SCALE[role],
        "start_at": ("center_left", "center_right", "left", "right")[index] if start in (None, "") else start,
        "facing": _pick(item.get("facing"), STAGE_FACINGS),
        "expression": _pick(item.get("expression"), EXPRESSIONS),
        "prop_in_hand": _pick(item.get("prop_in_hand"), STAGE_PROPS),
        "rig": _pick(item.get("rig"), STAGE_RIGS),
    }
    for key in ("color", "shirt_color", "glow_color"):
        out[key] = _color(item.get(key))
    # A narração é em off: a boca só acompanha a fala quando o roteiro pede.
    if _flag(item.get("speaking")):
        out["speaking"] = True
    return {key: value for key, value in out.items() if value != ""}


def normalize_stage(raw: Any, narration: Any = "") -> Optional[Dict[str, Any]]:
    """Palco válido e enxuto, ou None. Id desconhecido, ator inexistente e palavra fora da fala são descartados."""
    if not isinstance(raw, dict):
        return None
    spoken = _tokens(narration)
    world = _pick(raw.get("world"), ALL_WORLDS)

    actors: List[Dict[str, Any]] = []
    ids: Dict[str, str] = {}
    for index, item in enumerate(_items(raw.get("actors"), MAX_ACTORS)):
        actor = _actor(item, index, [a["id"] for a in actors])
        ids.setdefault(str(item.get("id") or actor["id"]).strip().lower(), actor["id"])
        ids.setdefault(actor["id"], actor["id"])
        actors.append(actor)

    def ref(value: Any) -> str:
        return ids.get(str(value or "").strip().lower(), "")

    actions = []
    for item in _items(raw.get("actions"), MAX_ACTIONS):
        do = _pick(item.get("do"), STAGE_ACTIONS)
        actor_id = ref(item.get("actor")) or (actors[0]["id"] if len(actors) == 1 or not item.get("actor") and actors else "")
        if not do or not actor_id:
            continue
        action: Dict[str, Any] = {"actor": actor_id, "do": do, **_when(item, spoken)}
        target = ref(item.get("target")) or _pick(item.get("target"), STAGE_POSITIONS)
        if target and target != actor_id:
            action["target"] = target
        to = _position(item.get("to"))
        if to not in (None, ""):
            action["to"] = to
        elif ref(item.get("to")) and "target" not in action:
            action["target"] = ref(item.get("to"))
        duration = _number(item.get("duration_sec"), 0.2, 60)
        if duration:
            action["duration_sec"] = duration
        actions.append(action)

    camera = []
    for item in _items(raw.get("camera"), MAX_SHOTS):
        shot = _pick(item.get("shot"), STAGE_SHOTS)
        if not shot:
            continue
        target = ref(item.get("target_actor")) or ref(item.get("target"))
        if shot in _DIALOGUE_SHOTS and len(actors) < 2:
            # Conversa de um ator só não existe: vira o plano fechado nele.
            shot = "closeup"
        cue: Dict[str, Any] = {"shot": shot, **_when(item, spoken)}
        if target:
            cue["target"] = target
        if shot in _DIALOGUE_SHOTS:
            shoulder = ref(item.get("actor"))
            if shoulder and shoulder != target:
                cue["actor"] = shoulder
        elif not target and ref(item.get("actor")):
            cue["target"] = ref(item.get("actor"))
        for key in ("cut", "handheld"):
            if _flag(item.get(key)):
                cue[key] = True
        for key, low, high in (("zoom", 0.8, 2.5), ("shake", 0, 1)):
            value = _number(item.get(key), low, high)
            if value is not None:
                cue[key] = value
        camera.append(cue)

    fx = []
    for item in _items(raw.get("fx"), MAX_FX):
        kind = _pick(item.get("type"), STAGE_FX)
        if not kind:
            continue
        effect: Dict[str, Any] = {"type": kind, **_when(item, spoken)}
        anchor = ref(item.get("anchor")) or _pick(item.get("anchor"), STAGE_POSITIONS)
        if anchor:
            effect["anchor"] = anchor
        label = re.sub(r"\s+", " ", str(item.get("label") or "")).strip()
        if label and label.lower() not in {"none", "null"}:
            from core.video_factory.script_guard import compact_text_preserve_words

            effect["label"] = compact_text_preserve_words(label, 40)
        for key in ("value_from", "value_to"):
            value = _number(item.get(key), -1e6, 1e6)
            if value is not None:
                effect[key] = value
        fx.append(effect)

    if not (actors or fx or world):
        return None
    if not actors:
        actors = [_actor({"start_at": "center"}, 0, [])]
    stage: Dict[str, Any] = {"world": world or "studio_paper", "actors": actors, "actions": actions, "camera": camera, "fx": fx}
    delay = _number(raw.get("caption_delay_sec"), 0, MAX_CAPTION_DELAY_SEC)
    if delay:
        stage["caption_delay_sec"] = delay
    return stage
