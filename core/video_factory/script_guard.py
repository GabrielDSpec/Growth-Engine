import json
import math
import re
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from core.video_factory.logic_gate import merge_abbreviations
from core.video_factory.style_registry import UNIVERSAL_TEMPLATE_ID, universal_scene_prompt

from blender_studio.scene_fx import normalize_fx_type

from core.video_factory.script_planner import DURATION_PROFILES, spoiler_leaks

WORDS_PER_SEC_PTBR = 2.4
SHORTS_MAX_WORDS = 155

VALID_PZ_MOODLES = {"panic", "hunger", "thirst", "bleeding", "pain", "infected", "exhausted", "heavy_load"}
MOODLE_ALIASES = {
    "panico": "panic",
    "panic": "panic",
    "fome": "hunger",
    "hunger": "hunger",
    "sede": "thirst",
    "thirst": "thirst",
    "sangramento": "bleeding",
    "sangrando": "bleeding",
    "bleeding": "bleeding",
    "dor": "pain",
    "pain": "pain",
    "infeccao": "infected",
    "infectado": "infected",
    "infected": "infected",
    "doenca": "infected",
    "doente": "infected",
    "sick": "infected",
    "zumbi": "infected",
    "exaustao": "exhausted",
    "exausto": "exhausted",
    "cansado": "exhausted",
    "exhausted": "exhausted",
    "sobrecarga": "heavy_load",
    "peso": "heavy_load",
    "heavy_load": "heavy_load",
    "heavy": "heavy_load",
}

MOODLE_TRIGGER_PATTERNS: Dict[str, re.Pattern] = {
    "panic": re.compile(r"\b(?:panico|apavor\w*|desesper\w*|terror|medo|assust\w*)\b", re.IGNORECASE),
    "exhausted": re.compile(r"\b(?:exaust\w*|cansac\w*|cansad\w*|fadig\w*|folego|stamina|sem energia)\b", re.IGNORECASE),
    "bleeding": re.compile(r"\b(?:sangr\w*|sangue|hemorrag\w*|ferid\w*|corte\w*|queimad\w*)\b", re.IGNORECASE),
    "pain": re.compile(r"\b(?:dor|dores|doendo|machuc\w*|agonia|lesao|lesoes)\b", re.IGNORECASE),
    "hunger": re.compile(r"\b(?:fome|famint\w*|morrendo de fome)\b", re.IGNORECASE),
    "thirst": re.compile(r"\b(?:sede|sedent\w*|desidrat\w*|beber agua)\b", re.IGNORECASE),
    "heavy_load": re.compile(r"\b(?:sobrecarg\w*|peso demais|pesad\w*|mochila cheia|carregando muito)\b", re.IGNORECASE),
    "infected": re.compile(r"\b(?:infec\w*|doenc\w*|doente|mordid\w*|zumbific\w*|febre|nausea)\b", re.IGNORECASE),
}


def filter_contextual_moodles(
    raw_moodles: Any,
    narration: str,
    headline: str = "",
    max_moodles: int = 2,
) -> List[str]:
    """Mantém apenas moodles explicitamente citados na própria cena (`narration + headline`, máx. 2)."""
    if not isinstance(raw_moodles, list) or not raw_moodles:
        return []
    text = _strip_accents(f"{headline or ''} {narration or ''}").lower()
    kept: List[str] = []
    for m in raw_moodles:
        canon = _normalize_moodle_key(str(m))
        if not canon or canon not in VALID_PZ_MOODLES or canon in kept:
            continue
        pat = MOODLE_TRIGGER_PATTERNS.get(canon)
        if pat and pat.search(text):
            kept.append(canon)
        if len(kept) >= max_moodles:
            break
    return kept

VALID_VISUAL_TYPES = {"hook", "info", "chart", "alert", "gameplay", "cta"}
VALID_CAMERA_PRESETS = {"overview", "orbit", "zoom_in", "pan_left", "pan_right", "dramatic"}
VALID_LAYOUT_VARIANTS = ("hero_text", "split_compare", "big_stat", "timeline_step", "dossier_card", "clean_broll")
VALID_SCENE_MOODS = ("tense", "calm", "urgent", "revelation")

# 16 ambientes canônicos do Project Zomboid (4 famílias estruturais)
VALID_DIRECTOR_ENVIRONMENTS: Tuple[str, ...] = (
    # Residencial (interior)
    "safehouse_kitchen",
    "safehouse_living",
    "safehouse_bedroom",
    "corridor_interior",
    # Urbano & Prédios
    "city_street",
    "alley_urban",
    "apartment_building",
    "store_supermarket",
    "hospital_clinic",
    "gas_station",
    "house_exterior",
    # Subterrâneo & Fortificado (interior)
    "bunker_basement",
    "military_outpost",
    # Rural & Natureza (exterior)
    "forest_woods",
    "farm_barn",
    "vegetable_garden",
)

# Retrocompatibilidade com roteiros antigos
VALID_ENVIRONMENTS: Tuple[str, ...] = (
    *VALID_DIRECTOR_ENVIRONMENTS,
    "street_night",
    "corridor_panic",
    "auto",
)

INTERIOR_DIRECTOR_ENVIRONMENTS: Set[str] = {
    "safehouse_kitchen",
    "safehouse_living",
    "safehouse_bedroom",
    "corridor_interior",
    "apartment_building",
    "store_supermarket",
    "hospital_clinic",
    "bunker_basement",
    "military_outpost",
}
EXTERIOR_DIRECTOR_ENVIRONMENTS: Set[str] = {
    "city_street",
    "alley_urban",
    "gas_station",
    "house_exterior",
    "forest_woods",
    "farm_barn",
    "vegetable_garden",
}
WINDOWLESS_DIRECTOR_ENVIRONMENTS: Set[str] = {
    "forest_woods",
    "vegetable_garden",
    "bunker_basement",
    "military_outpost",
    "alley_urban",
}

VALID_TIME_OF_DAY: Tuple[str, ...] = ("day", "dusk", "night")
VALID_LIGHTING: Tuple[str, ...] = (
    "daylight",
    "overcast_outdoor",
    "warm_indoor",
    "fire_glow",
    "flashlight_dark",
    "night_street",
)
VALID_CAMERA_FRAMING: Tuple[str, ...] = (
    "wide_establishing",
    "medium_action",
    "closeup_focal",
    "low_tension",
)
VALID_CHARACTER_ACTION: Tuple[str, ...] = (
    "idle_alert",
    "loot_mid",
    "loot_low",
    "walk",
    "run",
    "climb_window",
    "climb_window_out",
    "pour_water",
    "extinguish",
    "flee_door",
    "look_around",
    "shove",
    "bandage",
    "sneak",
    "cook",
    "open_door",
    "melee_swing",
    "firearm_aim",
    "firearm_shoot",
    "reload",
    "carpentry_build",
    "farm_dig",
    "chop_tree",
    "eat_drink",
    "panic",
)
VALID_BEAT_ONLY_ACTIONS: Tuple[str, ...] = (
    "climb_window_start",
    "climb_window_end",
)
VALID_CHARACTER_FACING: Tuple[str, ...] = ("camera_3_4", "focal_object", "window")
VALID_HAND_ITEM: Tuple[str, ...] = (
    "none",
    "canned_soup",
    "extinguisher",
    "crowbar",
    "axe",
    "water_bottle",
    "pan",
    "flashlight",
    "bandage",
    "handgun",
    "hammer",
    "shovel",
)
VALID_FOCAL_OBJECT: Tuple[str, ...] = (
    "none",
    "microwave",
    "stove",
    "fridge",
    "counter",
    "window",
    "door",
    "wall_wood",
    "crops",
    "campfire",
    "crates",
    "car",
)
VALID_HAZARD_STATE: Tuple[str, ...] = (
    "none",
    "sparks",
    "fire_small",
    "fire_spreading",
    "smoke_only",
)
VALID_WEATHER: Tuple[str, ...] = ("none", "rain_day", "rain_night")

_DIRECTOR_ENV_ALIASES: Dict[str, str] = {
    "street_night": "city_street",
    "street_exterior": "city_street",
    "corridor_panic": "corridor_interior",
    "corridor": "corridor_interior",
    "kitchen": "safehouse_kitchen",
    "living": "safehouse_living",
    "bedroom": "safehouse_bedroom",
    "forest": "forest_woods",
    "woods": "forest_woods",
    "mato": "forest_woods",
    "floresta": "forest_woods",
    "garden": "vegetable_garden",
    "horta": "vegetable_garden",
    "farm": "farm_barn",
    "barn": "farm_barn",
    "fazenda": "farm_barn",
    "bunker": "bunker_basement",
    "basement": "bunker_basement",
    "porao": "bunker_basement",
    "military": "military_outpost",
    "hospital": "hospital_clinic",
    "clinic": "hospital_clinic",
    "store": "store_supermarket",
    "supermarket": "store_supermarket",
    "mercado": "store_supermarket",
    "gas": "gas_station",
    "apartment": "apartment_building",
    "predio": "apartment_building",
    "alley": "alley_urban",
    "beco": "alley_urban",
}

_EXTERIOR_ONLY_PROP_TAGS: Set[str] = {
    "trees",
    "tree",
    "arvore",
    "arvores",
    "stop_sign",
    "placa_stop",
    "bush",
    "bushes",
    "arbusto",
    "arbustos",
    "forest",
    "floresta",
}

_ROOM_PREFIX_MAP: Dict[str, str] = {
    "safehouse_kitchen": "kitchen",
    "safehouse_living": "living",
    "safehouse_bedroom": "bedroom",
    "corridor_interior": "corridor",
    "city_street": "city_street",
    "alley_urban": "alley",
    "apartment_building": "building",
    "store_supermarket": "store",
    "hospital_clinic": "hospital",
    "gas_station": "gas_station",
    "house_exterior": "house_ext",
    "bunker_basement": "bunker",
    "military_outpost": "outpost",
    "forest_woods": "forest",
    "farm_barn": "farm",
    "vegetable_garden": "garden",
}

_DEFAULT_FOCAL_BY_ENV: Dict[str, str] = {
    "safehouse_kitchen": "counter",
    "vegetable_garden": "crops",
    "forest_woods": "campfire",
    "bunker_basement": "crates",
    "military_outpost": "crates",
    "city_street": "car",
    "gas_station": "car",
    "house_exterior": "window",
}

_STAT_VALUE_RE = re.compile(r"([+\-]?\d+(?:[.,]\d+)?\s*(?:%|x|s|ms|min|h|k|m|t|dB|pts)?)")
_HIGHLIGHT_STOPWORDS: Set[str] = {
    "para", "como", "mais", "menos", "sobre", "entre", "antes", "depois",
    "quando", "donde", "porque", "porquê", "tambem", "também", "muito",
    "muita", "muitos", "muitas", "agora", "ainda", "mesmo", "mesma",
    "esse", "essa", "esses", "essas", "este", "esta", "estes", "estas",
    "aquele", "aquela", "voces", "vocês", "nosso", "nossa", "pelo", "pela",
    "pelos", "pelas", "cada", "todo", "toda", "todos", "todas", "pode",
    "podem", "fazer", "estar", "estao", "estão", "sendo", "foram", "tenho",
    "temos", "tiver", "sobre", "aqui", "onde", "qual", "quais", "entao",
    "então", "isso", "isto", "aquilo", "voce", "você", "eles", "elas",
    "sempre", "nunca", "apenas", "melhor", "maior", "menor", "outro", "outra",
}
_DANGLING_TAIL_WORDS: Set[str] = {
    "a", "o", "as", "os", "e", "ou", "de", "da", "do", "das", "dos",
    "em", "no", "na", "nos", "nas", "por", "para", "com", "sem", "que",
    "se", "um", "uma", "uns", "umas", "ao", "à",
}


def compact_text_preserve_words(text: str, max_chars: int) -> str:
    """Compacta texto até `max_chars` sem cortar palavras no meio."""
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if max_chars <= 0 or len(clean) <= max_chars:
        return clean
    words = clean.split(" ")
    kept: List[str] = []
    for w in words:
        candidate = " ".join([*kept, w]) if kept else w
        if len(candidate) <= max_chars:
            kept.append(w)
        else:
            break
    if not kept:
        return clean[:max_chars].rstrip(" ,;:-–—")
    while len(kept) > 1 and _strip_accents(kept[-1]).lower().strip(".,;:!?") in _DANGLING_TAIL_WORDS:
        kept.pop()
    return " ".join(kept).rstrip(" ,;:-–—")


def _extract_narration_word_tokens(narration: str) -> List[str]:
    """Extrai palavras limpas preservando sinais úteis como -95%, 3x, 60s."""
    raw_tokens = re.findall(r"[+\-]?\d+(?:[.,]\d+)?%?|[^\s,.;:!?()\[\]\"'«»]+", str(narration or ""))
    out: List[str] = []
    for tok in raw_tokens:
        cleaned = tok.strip(".,;:!?()[]{}\"'«»—–-")
        if tok.startswith("-") and cleaned and cleaned[0].isdigit():
            cleaned = "-" + cleaned
        elif tok.startswith("+") and cleaned and cleaned[0].isdigit():
            cleaned = "+" + cleaned
        if cleaned:
            out.append(cleaned)
    return out


def normalize_highlight_words(raw_words: Any, narration: str, max_words: int = 3) -> List[str]:
    """Mantém 1..3 palavras exatas presentes em `narration`; senão extrai até 2 termos de alto impacto."""
    nar_tokens = _extract_narration_word_tokens(narration)
    nar_norm_map: Dict[str, str] = {}
    nar_norm_text = _strip_accents(str(narration or "")).lower()
    for tok in nar_tokens:
        key = _strip_accents(tok).lower().strip(".,;:!?")
        if key and key not in nar_norm_map:
            nar_norm_map[key] = tok

    chosen: List[str] = []
    seen_norm: Set[str] = set()
    if isinstance(raw_words, list):
        for rw in raw_words:
            cand = str(rw or "").strip().strip(".,;:!?\"'")
            if not cand:
                continue
            cand_norm = _strip_accents(cand).lower()
            if cand_norm in seen_norm:
                continue
            if cand_norm in nar_norm_map:
                chosen.append(nar_norm_map[cand_norm])
                seen_norm.add(cand_norm)
            elif len(cand_norm) >= 3 and re.search(rf"(?<![a-z0-9]){re.escape(cand_norm)}(?![a-z0-9])", nar_norm_text):
                chosen.append(cand)
                seen_norm.add(cand_norm)
            if len(chosen) >= max_words:
                break

    if chosen:
        return chosen[:max_words]

    # Fallback automático: até 2 termos de alto impacto (números/% primeiro, depois palavras fortes >= 5 chars)
    numeric_hits = [
        tok for tok in nar_tokens
        if any(ch.isdigit() for ch in tok) and len(tok) <= 12
    ]
    for tok in numeric_hits:
        key = _strip_accents(tok).lower()
        if key not in seen_norm:
            chosen.append(tok)
            seen_norm.add(key)
        if len(chosen) >= 2:
            return chosen

    strong_words = [
        tok for tok in nar_tokens
        if len(_strip_accents(tok)) >= 5
        and _strip_accents(tok).lower() not in _HIGHLIGHT_STOPWORDS
        and any(ch.isalpha() for ch in tok)
    ]
    strong_words.sort(key=lambda t: len(_strip_accents(t)), reverse=True)
    for tok in strong_words:
        key = _strip_accents(tok).lower()
        if key not in seen_norm:
            chosen.append(tok)
            seen_norm.add(key)
        if len(chosen) >= 2:
            break
    return chosen


def normalize_stat_callout(raw_stat: Any) -> Optional[Dict[str, str]]:
    """Valida e compacta `stat_callout` ({value <= 12, label <= 32})."""
    if not isinstance(raw_stat, dict):
        return None
    raw_val = str(raw_stat.get("value") or "").strip()
    raw_lbl = str(raw_stat.get("label") or "").strip()
    val = compact_text_preserve_words(raw_val, 12)
    if not val:
        return None
    lbl = compact_text_preserve_words(raw_lbl, 32)
    return {"value": val, "label": lbl}


def _extract_stat_from_scene(scene_obj: Dict[str, Any]) -> Optional[Dict[str, str]]:
    existing = normalize_stat_callout(scene_obj.get("stat_callout"))
    if existing:
        return existing
    headline = str(scene_obj.get("headline") or "")
    match = _STAT_VALUE_RE.search(headline)
    if match and ("%" in match.group(1) or match.group(1).strip().endswith(("x", "s", "t"))):
        val = compact_text_preserve_words(match.group(1).strip(), 12)
        lbl = compact_text_preserve_words(str(scene_obj.get("subheadline") or headline.replace(match.group(1), "")).strip(" :-–—|"), 32)
        return {"value": val, "label": lbl or "Destaque"}
    chart = scene_obj.get("chart_data") or []
    if isinstance(chart, list) and chart and isinstance(chart[0], dict):
        top = max(chart, key=lambda c: float(c.get("value") or 0) if isinstance(c, dict) else 0)
        unit = str(top.get("unit") or "").strip()
        val_num = top.get("value", 0)
        val_str = f"{int(val_num) if float(val_num).is_integer() else val_num}{unit}"
        return {
            "value": compact_text_preserve_words(val_str, 12),
            "label": compact_text_preserve_words(str(top.get("label") or "Métrica principal"), 32),
        }
    return None


def infer_layout_variant(
    scene_obj: Dict[str, Any],
    idx: int,
    total_scenes: int,
    video_format: str = "long_16_9",
) -> str:
    """Normaliza ou infere `layout_variant` deterministicamente."""
    raw = str(scene_obj.get("layout_variant") or "").strip().lower()
    if raw in VALID_LAYOUT_VARIANTS:
        return raw
    vtype = str(scene_obj.get("visual_type") or "info").strip().lower()
    chart = scene_obj.get("chart_data") or []
    has_chart = isinstance(chart, list) and len(chart) > 0
    has_stat = normalize_stat_callout(scene_obj.get("stat_callout")) is not None
    headline = str(scene_obj.get("headline") or "")
    has_pct = bool(re.search(r"\d+\s*%", headline))
    broll_tag = str(scene_obj.get("broll_tag") or "").strip()
    chapter_title = str(scene_obj.get("chapter_title") or "").strip()

    if has_chart and len(chart) == 2:
        return "split_compare"
    if has_stat or has_pct or (has_chart and len(chart) >= 3):
        return "big_stat"
    if broll_tag and vtype == "gameplay":
        return "clean_broll"
    if vtype in {"hook", "cta"} or idx == 0:
        return "hero_text"
    if vtype == "alert":
        return "dossier_card"
    if chapter_title:
        return "timeline_step"
    fallback_cycle = (
        ("hero_text", "big_stat", "dossier_card", "split_compare", "timeline_step", "clean_broll")
        if video_format == "short_9_16"
        else ("hero_text", "dossier_card", "split_compare", "clean_broll", "timeline_step", "big_stat")
    )
    return fallback_cycle[idx % len(fallback_cycle)]


def infer_scene_mood(scene_obj: Dict[str, Any]) -> str:
    """Normaliza ou infere `scene_mood` deterministicamente."""
    raw = str(scene_obj.get("scene_mood") or "").strip().lower()
    if raw in VALID_SCENE_MOODS:
        return raw
    vtype = str(scene_obj.get("visual_type") or "info").strip().lower()
    moodles = " ".join(str(m).lower() for m in (scene_obj.get("moodles") or []))
    text = _strip_accents(f"{scene_obj.get('headline') or ''} {scene_obj.get('narration') or ''}").lower()
    if vtype in {"alert", "hook"} or any(k in moodles for k in ("bleeding", "infected")):
        return "urgent"
    if any(k in moodles for k in ("panic", "exhausted")) or any(
        k in text for k in ("erro", "perigo", "horda", "fatal", "morte", "cuidado", "panico", "alarme")
    ):
        return "tense"
    if vtype in {"chart", "cta"} or scene_obj.get("stat_callout"):
        return "revelation"
    return "calm"


def infer_environment(scene_obj: Dict[str, Any]) -> str:
    """Normaliza ou infere `environment` deterministicamente."""
    raw = str(scene_obj.get("environment") or "").strip().lower()
    if raw in VALID_ENVIRONMENTS:
        return raw
    if raw in _DIRECTOR_ENV_ALIASES:
        return _DIRECTOR_ENV_ALIASES[raw]
    text = _strip_accents(
        f"{scene_obj.get('headline') or ''} {scene_obj.get('subheadline') or ''} "
        f"{scene_obj.get('narration') or ''} {scene_obj.get('broll_tag') or ''}"
    ).lower()
    if any(k in text for k in ("horta", "plantacao", "colheita", "semente", "terra arada", "canteiro", "regar")):
        return "vegetable_garden"
    if any(k in text for k in ("floresta", "mato", "mata", "bosque", "arvore", "acampamento", "barraca", "fogueira")):
        return "forest_woods"
    if any(k in text for k in ("fazenda", "celeiro", "feno", "sitio", "curral")):
        return "farm_barn"
    if any(k in text for k in ("bunker", "porao", "subterraneo", "gerador", "abrigo subterraneo")):
        return "bunker_basement"
    if any(k in text for k in ("militar", "quartel", "posto avancado", "barricada militar")):
        return "military_outpost"
    if any(k in text for k in ("hospital", "clinica", "enfermaria", "medico", "maca", "farmacia")):
        return "hospital_clinic"
    if any(k in text for k in ("supermercado", "mercado", "loja", "prateleira", "enlatado")):
        return "store_supermarket"
    if any(k in text for k in ("posto de gasolina", "combustivel", "bomba de gasolina", "gasolina")):
        return "gas_station"
    if any(k in text for k in ("apartamento", "predio", "edificio", "segundo andar", "andar de cima")):
        return "apartment_building"
    if any(k in text for k in ("beco", "viela")):
        return "alley_urban"
    if any(k in text for k in ("cozinha", "geladeira", "fogao", "micro-ondas", "microondas", "comida", "fome", "alimento", "agua")):
        return "safehouse_kitchen"
    if any(k in text for k in ("quarto", "cama", "colchao", "dormir")):
        return "safehouse_bedroom"
    if any(k in text for k in ("corredor", "encurral", "escada", "armadilha")):
        return "corridor_panic"
    if any(k in text for k in ("rua", "avenida", "carro", "horda", "alarme", "espingarda", "tiro", "noite", "asfalto")):
        return "street_night"
    if any(k in text for k in ("safehouse", "base", "sala", "sofa", "abrigo", "interior")):
        return "safehouse_living"
    return "auto"


def _sanitize_room_id(raw_room_id: Any, env: str, prev_director: Optional[Dict[str, Any]] = None) -> str:
    txt = _strip_accents(str(raw_room_id or "")).lower().strip()
    slug = re.sub(r"[^a-z0-9_]+", "_", txt).strip("_")[:40]
    if slug and len(slug) >= 2 and re.match(r"^[a-z0-9_]{2,40}$", slug):
        return slug
    if prev_director and str(prev_director.get("environment") or "") == env and prev_director.get("room_id"):
        return str(prev_director["room_id"])
    prefix = _ROOM_PREFIX_MAP.get(env, "room")
    return f"{prefix}_01"


def _sanitize_props_tags(raw_tags: Any, is_interior: bool) -> List[str]:
    if not isinstance(raw_tags, list):
        return []
    out: List[str] = []
    seen: Set[str] = set()
    for item in raw_tags:
        clean = _strip_accents(str(item or "")).lower().strip()
        slug = re.sub(r"[^a-z0-9_]+", "_", clean).strip("_")[:28]
        if not slug or slug in seen:
            continue
        if is_interior and slug in _EXTERIOR_ONLY_PROP_TAGS:
            continue
        out.append(slug)
        seen.add(slug)
        if len(out) >= 4:
            break
    return out


def _coerce_director_env(raw_env: Any, scene_obj: Dict[str, Any]) -> str:
    cand = str(raw_env or "").strip().lower()
    if cand in VALID_DIRECTOR_ENVIRONMENTS:
        return cand
    if cand in _DIRECTOR_ENV_ALIASES:
        return _DIRECTOR_ENV_ALIASES[cand]
    inferred = infer_environment(scene_obj)
    if inferred in VALID_DIRECTOR_ENVIRONMENTS:
        return inferred
    if inferred in _DIRECTOR_ENV_ALIASES:
        return _DIRECTOR_ENV_ALIASES[inferred]
    return "safehouse_living"


def _default_lighting_for_env(env: str, time_of_day: str, hazard_state: str) -> str:
    if hazard_state in {"fire_small", "fire_spreading", "sparks"}:
        return "fire_glow"
    if env in EXTERIOR_DIRECTOR_ENVIRONMENTS:
        if time_of_day == "day":
            return "daylight"
        if time_of_day == "dusk":
            return "overcast_outdoor"
        return "night_street"
    if env in {"bunker_basement", "military_outpost"} and time_of_day == "night":
        return "flashlight_dark"
    return "warm_indoor"


def enforce_semantic_item_and_escape_coherence(
    scene_obj: Dict[str, Any],
    env: str,
    action: str,
    facing: str,
    hand_item: str,
    hazard: str,
) -> Tuple[str, str, str]:
    """Regras determinísticas genéricas de coerência roteiro ↔ ação ↔ item na mão ↔ travessia.

    Reutilizada tanto no `script_guard.py` quanto no runtime de `blender_renderer.py`
    (garantindo correção mesmo ao regerar `visual_only` de roteiros antigos).
    """
    text_norm = _strip_accents(
        f"{scene_obj.get('headline') or ''} {scene_obj.get('subheadline') or ''} {scene_obj.get('narration') or ''}"
    ).lower()

    hi = str(hand_item or "none").strip().lower()
    act = str(action or "idle_alert").strip().lower()
    fac = str(facing or "camera_3_4").strip().lower()
    haz = str(hazard or "none").strip().lower()
    env_l = str(env or "").strip().lower()

    # 1) Guarda de negação para extintor / abandono de base
    ext_negated = bool(
        re.search(r"\b(sem|nao\s+tem|nao\s+tiver|falta|nenhum|acabou)\b.{0,28}\bextintor\b", text_norm)
    )
    ext_positive = bool(
        re.search(r"\b(use|usar|com|pegue|pega|segure|segura|acione|aplique|apague|apagar)\b.{0,28}\bextintor\b", text_norm)
    ) and not ext_negated
    abandon_base = any(k in text_norm for k in ("abandone a base", "abandonar a base", "fuja da base", "sair correndo", "fuja do local", "abandone o local"))

    # 2) Guarda de negação para água / garrafa e porta / janela
    water_negated = bool(
        re.search(r"\b(sem|nao\s+tem|nao\s+tiver|falta|acabou)\b.{0,20}\b(agua|garrafa)\b", text_norm)
    )
    water_positive = bool(
        re.search(r"\b(agua|garrafa)\b", text_norm)
        and re.search(r"\b(joga|jogar|jogue|despeja|despejar|despeje|use|usar|tenta|tentar|conter|apague|apagar|apaga|balde|regar|molhar)\b", text_norm)
    ) and not water_negated

    door_blocked = bool(
        re.search(r"\b(bloquei\w*|trancad\w*|sem\s+porta|impede\w*|fechad\w*)\b.{0,20}\bporta\b|\bporta\b.{0,16}\b(bloquead\w*|trancad\w*|chamas|fogo)\b", text_norm)
    )
    flee_door_positive = bool(
        re.search(r"\b(fugir|fuja|correr|corra|sair|saia|escapar|escape|atravessar)\b.{0,24}\bporta\b", text_norm)
    ) and not door_blocked

    window_negated = bool(
        re.search(r"\b(nao\s+pul\w*|nunca\s+pul\w*|sem\s+janela|janela\s+fechada|janela\s+bloqueada)\b", text_norm)
    )
    window_escape_positive = bool(
        re.search(r"\b(pul\w*|salt\w*|sair|saia|escap\w*|fug\w*)\b.{0,24}\bjanela\b", text_norm)
    ) and not window_negated

    if ext_negated or (abandon_base and not ext_positive):
        if hi == "extinguisher":
            hi = "none"
        if water_positive:
            hi = "water_bottle"
            act = "pour_water"
            fac = "focal_object"
        elif hi in ("crowbar", "axe") and not any(k in text_norm for k in ("pe de cabra", "crowbar", "machado", "axe")):
            hi = "none"
        if act in ("walk", "idle_alert", "extinguish"):
            act = "run" if abandon_base else ("idle_alert" if act != "pour_water" else act)
    elif ext_positive:
        hi = "extinguisher"
        act = "extinguish"
        fac = "focal_object"

    # 3) Ação semântica explícita de água (respeitando negação e prioridade sobre idle_alert)
    if water_positive and not ext_positive and act not in ("climb_window_out", "flee_door"):
        hi = "water_bottle"
        act = "pour_water"
        fac = "focal_object"

    # 4) Ação semântica explícita de fuga pela janela (travessia real) ou pela porta
    if window_escape_positive and env_l not in WINDOWLESS_DIRECTOR_ENVIRONMENTS:
        act = "climb_window_out"
        fac = "window"
    elif flee_door_positive and act not in ("climb_window_out",):
        act = "flee_door"
        fac = "focal_object"

    # 5) Guarda de arma: nunca equipar pé-de-cabra/machado se a fala não citar a arma
    if hi == "crowbar" and not any(k in text_norm for k in ("pe de cabra", "pe-de-cabra", "crowbar", "arrombar")):
        hi = "none"
    elif hi == "axe" and not any(k in text_norm for k in ("machado", "axe", "quebrar porta")):
        hi = "none"

    # 6) Matching positivo de itens cotidianos quando mão está livre
    if hi == "none" and not ext_negated:
        if water_positive or (
            re.search(r"\b(agua|garrafa)\b", text_norm)
            and not water_negated
            and any(k in text_norm for k in ("inventario", "mao", "garrafa", "apague", "beber"))
        ):
            hi = "water_bottle"
        elif re.search(r"\b(lata|sopa|comida|enlatad\w*)\b", text_norm):
            hi = "canned_soup"
        elif re.search(r"\bfrigideira\b", text_norm):
            hi = "pan"

    # 7) Exterior com fogo: mantém `climb_window_out` (travessia real pra fora!), apenas
    # rebaixa `climb_window` legado genérico sem travessia quando não há janela de fuga.
    if env_l == "house_exterior" and haz != "none" and act == "climb_window" and not window_escape_positive:
        act = "run"
        fac = "camera_3_4"

    return act, fac, hi


def synthesize_director_beats(
    director: Dict[str, Any],
    scene_obj: Optional[Dict[str, Any]] = None,
    has_approach_path: bool = False,
) -> List[Dict[str, Any]]:
    """Sintetiza 2–3 beats determinísticos genéricos (`aproximar → agir → reagir`) quando ausentes."""
    existing = director.get("beats") if isinstance(director, dict) else None
    if isinstance(existing, list) and len(existing) >= 2:
        return list(existing)

    act = str((director or {}).get("character_action") or "idle_alert").strip().lower()
    fac = str((director or {}).get("character_facing") or "camera_3_4").strip().lower()
    haz = str((director or {}).get("hazard_state") or "none").strip().lower()
    hi = str((director or {}).get("hand_item") or "none").strip().lower()

    def _b(at: float, b_act: str, b_fac: str, b_haz: str = haz, b_hi: str = hi, off: Optional[List[int]] = None) -> Dict[str, Any]:
        return {
            "at": round(float(at), 3),
            "action": b_act,
            "facing": b_fac,
            "hazard": b_haz,
            "hand_item": b_hi,
            "cell_offset": list(off) if off else [0, 0],
        }

    if act in ("climb_window_out", "climb_window"):
        return [
            _b(0.0, "climb_window_start", "window"),
            _b(0.30, "climb_window_end", "window"),
        ]
    if act in ("pour_water", "extinguish"):
        if has_approach_path:
            return [
                _b(0.0, "walk", "focal_object"),
                _b(0.28, act, "focal_object"),
                _b(0.78, "look_around", "focal_object"),
            ]
        return [
            _b(0.0, act, "focal_object"),
            _b(0.68, "look_around", "focal_object"),
        ]
    if act in ("loot_mid", "loot_low"):
        if has_approach_path:
            return [
                _b(0.0, "walk", "focal_object"),
                _b(0.30, act, "focal_object"),
                _b(0.78, "look_around" if haz != "none" else "idle_alert", "focal_object"),
            ]
        return [
            _b(0.0, act, "focal_object"),
            _b(0.70, "look_around" if haz != "none" else "idle_alert", "focal_object"),
        ]
    if act == "flee_door":
        return [
            _b(0.0, "run", "focal_object"),
            _b(0.65, "idle_alert", "camera_3_4"),
        ]
    if act in ("walk", "run"):
        return [
            _b(0.0, act, fac),
            _b(0.65, act, fac),
        ]
    return [
        _b(0.0, "idle_alert" if act == "idle_alert" else act, fac),
        _b(0.55, "look_around", fac),
    ]


def normalize_director_beats(
    raw_beats: Any,
    base_director: Dict[str, Any],
    scene_obj: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Normaliza até 3 etapas sequenciais (`beats`) de processo dentro de uma cena."""
    if not isinstance(raw_beats, list) or not raw_beats:
        return []
    env = str(base_director.get("environment") or "safehouse_living").strip().lower()
    has_window_allowed = env not in WINDOWLESS_DIRECTOR_ENVIRONMENTS
    base_action = str(base_director.get("character_action") or "idle_alert").strip().lower()
    base_facing = str(base_director.get("character_facing") or "camera_3_4").strip().lower()
    base_hazard = str(base_director.get("hazard_state") or "none").strip().lower()
    base_item = str(base_director.get("hand_item") or "none").strip().lower()

    parsed: List[Dict[str, Any]] = []
    for raw_b in raw_beats[:6]:
        if not isinstance(raw_b, dict):
            continue
        try:
            at_val = float(raw_b.get("at", 0.0))
        except (TypeError, ValueError):
            at_val = 0.0
        at_val = max(0.0, min(0.95, at_val))

        act = str(raw_b.get("action") or base_action).strip().lower()
        if act not in VALID_CHARACTER_ACTION and act not in VALID_BEAT_ONLY_ACTIONS:
            act = base_action
        if not has_window_allowed and act in ("climb_window", "climb_window_out", "climb_window_start", "climb_window_end"):
            act = "walk"

        fac = str(raw_b.get("facing") or base_facing).strip().lower()
        if fac not in VALID_CHARACTER_FACING:
            fac = base_facing
        if not has_window_allowed and fac == "window":
            fac = "camera_3_4"

        haz = str(raw_b.get("hazard") or base_hazard).strip().lower()
        if haz not in VALID_HAZARD_STATE:
            haz = base_hazard

        hi = str(raw_b.get("hand_item") if raw_b.get("hand_item") is not None else base_item).strip().lower()
        if hi not in VALID_HAND_ITEM:
            hi = "none"

        # Não sobrescreve a etapa específica do beat (`climb_window_start/end`, `walk`, `look_around`, `idle_alert`):
        # apenas sanitiza `hand_item` contra negações/armas não citadas.
        _san_act, _san_fac, hi = enforce_semantic_item_and_escape_coherence(
            scene_obj=scene_obj,
            env=env,
            action=act,
            facing=fac,
            hand_item=hi,
            hazard=haz,
        )
        if act in VALID_BEAT_ONLY_ACTIONS or act in (
            "walk",
            "run",
            "idle_alert",
            "look_around",
            "pour_water",
            "extinguish",
            "loot_mid",
            "loot_low",
            "climb_window",
            "climb_window_out",
            "flee_door",
        ):
            pass
        else:
            act = _san_act
            fac = _san_fac

        # Deslocamento opcional (clamp -1..1) ou flag step_back
        raw_off = raw_b.get("cell_offset")
        cell_offset: List[int] = [0, 0]
        if isinstance(raw_off, (list, tuple)) and len(raw_off) == 2:
            try:
                cell_offset = [
                    max(-1, min(1, int(raw_off[0]))),
                    max(-1, min(1, int(raw_off[1]))),
                ]
            except (TypeError, ValueError):
                cell_offset = [0, 0]
        elif bool(raw_b.get("step_back")):
            cell_offset = [0, 1]

        parsed.append(
            {
                "at": round(at_val, 3),
                "action": act,
                "facing": fac,
                "hazard": haz,
                "hand_item": hi,
                "cell_offset": cell_offset,
            }
        )

    if not parsed:
        return []
    parsed.sort(key=lambda b: b["at"])
    # Garante máximo 3 beats com espaçamento mínimo >= 0.15
    spaced: List[Dict[str, Any]] = []
    for beat in parsed:
        if not spaced:
            if len(parsed) >= 2:
                beat["at"] = 0.0
            spaced.append(beat)
            continue
        if beat["at"] - spaced[-1]["at"] < 0.15:
            next_at = round(spaced[-1]["at"] + 0.15, 3)
            if next_at > 0.95:
                continue
            beat["at"] = next_at
        spaced.append(beat)
        if len(spaced) >= 3:
            break
    return spaced


def infer_zombie_behavior(
    scene_obj: Optional[Dict[str, Any]],
    director: Optional[Dict[str, Any]] = None,
) -> str:
    """Classifica semanticamente o comportamento da horda: ambient | converge | surround_attack."""
    raw = str((director or {}).get("zombie_behavior") or "").strip().lower()
    if raw in ("ambient", "converge", "surround_attack"):
        return raw
    sc = scene_obj or {}
    text = _strip_accents(
        f"{sc.get('headline') or ''} {sc.get('subheadline') or ''} {sc.get('narration') or ''} "
        f"{(director or {}).get('visual_beats') or ''}"
    ).lower()
    if re.search(r"\b(cercad\w*|cerco|encurralad\w*|mordid\w*|morder|captur\w*|ataq\w*|fim da run|morreu|morte)\b", text):
        return "surround_attack"
    if re.search(r"\b(horda\w*|atrai\w*|atraem|todos os zumbis|persegu\w*|barulho|clarao|chegam|aproximam|correm atras)\b", text):
        return "converge"
    return "ambient"


def normalize_scene_director(
    raw_director: Any,
    scene_obj: Dict[str, Any],
    idx: int = 0,
    prev_director: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Normaliza e autocorrige todos os 13 campos de `scene['director']`."""
    raw = raw_director if isinstance(raw_director, dict) else {}
    mood = str(scene_obj.get("scene_mood") or "").strip().lower()

    # 1. environment
    env = _coerce_director_env(raw.get("environment") or scene_obj.get("environment"), scene_obj)
    is_interior = env in INTERIOR_DIRECTOR_ENVIRONMENTS
    has_window_allowed = env not in WINDOWLESS_DIRECTOR_ENVIRONMENTS

    # 2. room_id
    room_id = _sanitize_room_id(raw.get("room_id"), env, prev_director=prev_director)

    # 3. time_of_day
    tod = str(raw.get("time_of_day") or "").strip().lower()
    if tod not in VALID_TIME_OF_DAY:
        if str(scene_obj.get("environment") or "").strip().lower() == "street_night":
            tod = "night"
        elif mood in {"urgent", "tense"} and env in {"city_street", "alley_urban", "bunker_basement", "house_exterior"}:
            tod = "night"
        else:
            tod = "day" if env in {"vegetable_garden", "farm_barn", "forest_woods"} else "night"

    # 4. hazard_state
    hazard = str(raw.get("hazard_state") or "none").strip().lower()
    if hazard not in VALID_HAZARD_STATE:
        hazard = "none"

    # 5. lighting (com autocorreção interior/exterior/fogo)
    lighting = str(raw.get("lighting") or "").strip().lower()
    if lighting not in VALID_LIGHTING:
        lighting = _default_lighting_for_env(env, tod, hazard)
    if not is_interior and lighting == "warm_indoor":
        lighting = _default_lighting_for_env(env, tod, hazard)
    if is_interior and lighting in {"daylight", "overcast_outdoor", "night_street"}:
        lighting = _default_lighting_for_env(env, tod, hazard)
    if hazard == "none" and lighting == "fire_glow":
        lighting = _default_lighting_for_env(env, tod, "none")

    # 6. camera_framing
    framing = str(raw.get("camera_framing") or "").strip().lower()
    if framing not in VALID_CAMERA_FRAMING:
        if idx == 0:
            framing = "wide_establishing"
        elif mood == "urgent":
            framing = "low_tension"
        elif hazard != "none":
            framing = "closeup_focal"
        else:
            framing = "medium_action"

    # 7. focal_object
    focal = str(raw.get("focal_object") or "").strip().lower()
    if focal not in VALID_FOCAL_OBJECT:
        focal = _DEFAULT_FOCAL_BY_ENV.get(env, "none")
    if not has_window_allowed and focal == "window":
        focal = _DEFAULT_FOCAL_BY_ENV.get(env, "none")

    # 8. character_action (autocorreção quando ambiente não possui janela)
    action = str(raw.get("character_action") or "").strip().lower()
    if action not in VALID_CHARACTER_ACTION:
        action = "idle_alert"
    if not has_window_allowed and action in ("climb_window", "climb_window_out"):
        action = "run" if mood == "urgent" else "walk"

    # 9. character_facing
    facing = str(raw.get("character_facing") or "camera_3_4").strip().lower()
    if facing not in VALID_CHARACTER_FACING:
        facing = "camera_3_4"
    if not has_window_allowed and facing == "window":
        facing = "camera_3_4"

    # 10. hand_item
    hand_item = str(raw.get("hand_item") or "none").strip().lower()
    if hand_item not in VALID_HAND_ITEM:
        hand_item = "none"

    # 10b. Coerência semântica estrita (negação de extintor, guarda de armas e fuga exterior)
    action, facing, hand_item = enforce_semantic_item_and_escape_coherence(
        scene_obj=scene_obj,
        env=env,
        action=action,
        facing=facing,
        hand_item=hand_item,
        hazard=hazard,
    )

    # 11. weather (autocorreção para interiores e período do dia)
    weather = str(raw.get("weather") or "none").strip().lower()
    if weather not in VALID_WEATHER:
        weather = "none"
    if is_interior:
        weather = "none"
    elif weather == "rain_night" and tod == "day":
        weather = "rain_day"
    elif weather == "rain_day" and tod == "night":
        weather = "rain_night"

    # 12. props_tags (bloqueia tags externas dentro de interiores)
    props_tags = _sanitize_props_tags(raw.get("props_tags"), is_interior=is_interior)

    # 13. visual_beats (direção visual curta em PT-BR, nunca entra na narration)
    raw_beats = sanitize_narration(str(raw.get("visual_beats") or ""))
    visual_beats = compact_text_preserve_words(raw_beats, 160) if raw_beats else (
        compact_text_preserve_words(f"{env.replace('_', ' ')} em plano {framing.replace('_', ' ')}.", 160)
    )

    director_out = {
        "room_id": room_id,
        "environment": env,
        "time_of_day": tod,
        "lighting": lighting,
        "camera_framing": framing,
        "character_action": action,
        "character_facing": facing,
        "hand_item": hand_item,
        "focal_object": focal,
        "hazard_state": hazard,
        "weather": weather,
        "props_tags": props_tags,
        "visual_beats": visual_beats,
    }
    # Efeitos visuais opcionais declarados pelo roteiro (nomes desconhecidos são descartados)
    raw_fx = raw.get("scene_fx")
    fx_items = raw_fx if isinstance(raw_fx, (list, tuple)) else ([raw_fx] if raw_fx else [])
    valid_fx: List[Any] = []
    for fx in fx_items[:4]:
        kind = normalize_fx_type(fx.get("type") if isinstance(fx, dict) else fx)
        if kind:
            valid_fx.append({**fx, "type": kind} if isinstance(fx, dict) else kind)
    if valid_fx:
        director_out["scene_fx"] = valid_fx
    director_out["zombie_behavior"] = infer_zombie_behavior(scene_obj, {**raw, **director_out})
    try:
        from core.video_factory.pz_dossier import validate_pz_lore_and_logic

        director_out, _lore_warnings = validate_pz_lore_and_logic(scene_obj, director_out)
    except Exception:
        pass
    norm_beats = normalize_director_beats(raw.get("beats"), director_out, scene_obj)
    if norm_beats:
        director_out["beats"] = norm_beats
    return director_out


def _compatible_rotation_candidates(scene_obj: Dict[str, Any], video_format: str) -> List[str]:
    has_chart = isinstance(scene_obj.get("chart_data"), list) and len(scene_obj.get("chart_data") or []) > 0
    has_stat = scene_obj.get("stat_callout") is not None
    has_broll = bool(str(scene_obj.get("broll_tag") or "").strip())
    if has_chart:
        return ["split_compare", "big_stat", "dossier_card", "timeline_step", "hero_text", "clean_broll"]
    if has_stat:
        return ["big_stat", "dossier_card", "hero_text", "split_compare", "timeline_step", "clean_broll"]
    if has_broll and video_format != "short_9_16":
        return ["clean_broll", "hero_text", "dossier_card", "timeline_step", "split_compare", "big_stat"]
    if video_format == "short_9_16":
        return ["hero_text", "dossier_card", "big_stat", "timeline_step", "split_compare", "clean_broll"]
    return ["dossier_card", "timeline_step", "clean_broll", "hero_text", "split_compare", "big_stat"]


def enforce_anti_monotony(
    scenes: List[Dict[str, Any]],
    video_format: str = "long_16_9",
) -> List[Dict[str, Any]]:
    """Garante que duas cenas consecutivas nunca usem o mesmo `layout_variant`."""
    if len(scenes) <= 1:
        return scenes
    prev_layout = ""
    for sc in scenes:
        cur = str(sc.get("layout_variant") or "hero_text")
        if cur not in VALID_LAYOUT_VARIANTS:
            cur = "hero_text"
        if cur == prev_layout:
            candidates = _compatible_rotation_candidates(sc, video_format)
            cur = next((c for c in candidates if c != prev_layout), "dossier_card")
        sc["layout_variant"] = cur
        prev_layout = cur
    return scenes


def apply_scene_director_defaults(
    scenes: List[Dict[str, Any]],
    video_format: str = "long_16_9",
    ensure_director: bool = False,
    synthesize_beats: bool = False,
) -> List[Dict[str, Any]]:
    """Aplica campos semânticos, guarda de overflow, anti-monotonia e validação de `scene['director']`."""
    vfmt = "short_9_16" if str(video_format or "").strip().lower() in {"short_9_16", "9:16", "short"} else "long_16_9"
    max_headline = 48 if vfmt == "short_9_16" else 64
    total = len(scenes)
    out: List[Dict[str, Any]] = []
    prev_director: Optional[Dict[str, Any]] = None
    for idx, raw in enumerate(scenes):
        sc = dict(raw)
        narration = str(sc.get("narration") or "")
        sc["headline"] = compact_text_preserve_words(
            str(sc.get("headline") or f"Cena {idx + 1}"),
            max_headline,
        ) or f"Cena {idx + 1}"
        if sc.get("subheadline"):
            sc["subheadline"] = compact_text_preserve_words(str(sc.get("subheadline") or ""), 96)

        stat = _extract_stat_from_scene(sc) if (sc.get("stat_callout") or sc.get("layout_variant") == "big_stat") else normalize_stat_callout(sc.get("stat_callout"))
        if stat is None and re.search(r"\d+\s*%", sc["headline"]):
            stat = _extract_stat_from_scene(sc)
        sc["stat_callout"] = stat

        raw_chapter = sanitize_narration(str(sc.get("chapter_title") or ""))
        sc["chapter_title"] = compact_text_preserve_words(raw_chapter, 40) if raw_chapter else ""
        sc["moodles"] = filter_contextual_moodles(sc.get("moodles") or [], narration, sc["headline"], max_moodles=2)
        sc["highlight_words"] = normalize_highlight_words(sc.get("highlight_words"), narration, max_words=3)
        sc["layout_variant"] = infer_layout_variant(sc, idx, total, video_format=vfmt)
        sc["scene_mood"] = infer_scene_mood(sc)

        has_director = isinstance(sc.get("director"), dict)
        if has_director or ensure_director:
            director_norm = normalize_scene_director(
                sc.get("director"),
                sc,
                idx=idx,
                prev_director=prev_director,
            )
            if synthesize_beats and not director_norm.get("beats"):
                auto_beats = synthesize_director_beats(director_norm, sc)
                if auto_beats:
                    director_norm["beats"] = auto_beats
            sc["director"] = director_norm
            sc["environment"] = director_norm["environment"]
            prev_director = director_norm
        else:
            sc["environment"] = infer_environment(sc)
            sc.pop("director", None)
        out.append(sc)
    return enforce_anti_monotony(out, video_format=vfmt)


def validate_and_enrich_script(
    script_data: Dict[str, Any],
    video_format: str = "long_16_9",
    target_duration_sec: Optional[int] = None,
    template_type: str = "dna_2d",
    ensure_director: bool = True,
    synthesize_beats: bool = False,
) -> Dict[str, Any]:
    """Valida o roteiro e enriquece todas as cenas com `scene['director']` validado e autocorrigido."""
    result = validate_script(
        script_data,
        video_format=video_format,
        target_duration_sec=target_duration_sec,
        template_type=template_type,
    )
    sanitized = dict(result.get("sanitized_script") or {})
    scenes = list(sanitized.get("scenes") or [])
    if scenes:
        sanitized["scenes"] = apply_scene_director_defaults(
            scenes,
            video_format=video_format,
            ensure_director=ensure_director,
            synthesize_beats=synthesize_beats,
        )
    result["sanitized_script"] = sanitized
    return result


def renormalize_script_for_visual_only(
    script_data: Dict[str, Any],
    video_format: str = "long_16_9",
    template_type: str = "pz_3d_isometric",
) -> Dict[str, Any]:
    """Renormaliza regras de direção, ações e auto-beats preservando `narration` idêntica (hashes TTS intactos)."""
    if not isinstance(script_data, dict):
        return {}
    out = dict(script_data)
    raw_scenes = list(out.get("scenes") or [])
    if not raw_scenes:
        return out
    orig_narrations = [sc.get("narration") if isinstance(sc, dict) else "" for sc in raw_scenes]
    ensure_dir = str(template_type or "").strip().lower() == "pz_3d_isometric"
    enriched = apply_scene_director_defaults(
        raw_scenes,
        video_format=video_format,
        ensure_director=ensure_dir,
        synthesize_beats=ensure_dir,
    )
    for sc, orig_nar in zip(enriched, orig_narrations):
        sc["narration"] = orig_nar
    out["scenes"] = enriched
    return out

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", flags=re.DOTALL | re.IGNORECASE)
_UNCLOSED_THINK_RE = re.compile(r"^.*?<think>.*?(?=\{)", flags=re.DOTALL | re.IGNORECASE)
_FENCED_JSON_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", flags=re.DOTALL | re.IGNORECASE)
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")

_BRACKET_RUBRICA_RE = re.compile(r"\[[^\]]{1,90}\]")
_PAREN_RUBRICA_RE = re.compile(
    r"\((?:[^()]{0,80}(?:pausa|musica|música|som|sfx|efeito|riso|suspiro|tom|voz|corte|zoom|cena|fade|silencio|silêncio|camera|câmera|transicao|transição|suspense|dramatic|dramátic|alerta|sussurr|grit)[^()]{0,80})\)",
    flags=re.IGNORECASE,
)
_SPEAKER_PREFIX_RE = re.compile(
    r"^\s*(?:narrador|locutor|locutora|voz(?:\s+off)?|apresentador|host|roteiro|fala|cena\s*\d+)\s*[:\-–—]\s*",
    flags=re.IGNORECASE,
)
_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0000FE0F"
    "]+",
    flags=re.UNICODE,
)
_NON_LATIN_GARBAGE_RE = re.compile(r"[\u4E00-\u9FFF\u3040-\u30FF\uAC00-\uD7AF\u0400-\u04FF\u0600-\u06FF]{2,}")

_PLACEHOLDER_PATTERNS = (
    re.compile(r"^\s*\.{2,}\s*$"),
    re.compile(r"\b(?:tbd|todo|lorem ipsum|inserir texto|coloque aqui|texto aqui|escreva aqui|placeholder)\b", re.IGNORECASE),
)

_EN_STOPWORDS: Set[str] = {
    "the", "and", "that", "with", "this", "from", "they", "have", "would",
    "there", "their", "what", "about", "which", "when", "your", "into",
    "because", "really", "should", "could", "people", "before", "after",
    "you", "are", "not", "but", "for", "was", "were", "been", "will",
    "here", "how", "why", "where", "then", "than", "very", "just", "know",
    "make", "take", "survival", "zombie", "night", "first", "never", "always",
}
_ES_MARKERS: Set[str] = {
    "pero", "porque", "tambien", "hacia", "donde", "siempre", "nunca",
    "ahora", "entonces", "cuando", "quien", "estos", "estas", "sobrevivir",
    "primero", "noche", "ellos", "nosotros", "usted", "ustedes", "aqui",
}
_PT_MARKERS: Set[str] = {
    "que", "nao", "não", "para", "com", "uma", "como", "mais", "voce", "você",
    "isso", "pelo", "pela", "dos", "das", "nos", "nas", "seu", "sua", "sao",
    "são", "esta", "está", "aqui", "porque", "quando", "sobre", "tambem",
    "também", "entre", "muito", "agora", "tudo", "entao", "então", "mas",
    "por", "um", "os", "as", "da", "do", "na", "no", "voce", "tem", "pode",
    "voce", "voce", "vai", "fazer", "antes", "depois", "primeira", "noite",
    "numero", "numeros", "dados", "canal", "video", "vídeo", "cena",
}


def _strip_accents(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFD", str(text or ""))
        if unicodedata.category(ch) != "Mn"
    )


def _tokenize_norm(text: str) -> List[str]:
    clean = _strip_accents(text).lower()
    return re.findall(r"[a-z0-9]+", clean)


def _escape_raw_newlines_in_json_strings(text: str) -> str:
    out: List[str] = []
    in_str = False
    escaped = False
    for ch in text:
        if escaped:
            out.append(ch)
            escaped = False
            continue
        if ch == "\\":
            out.append(ch)
            escaped = True
            continue
        if ch == '"':
            in_str = not in_str
            out.append(ch)
            continue
        if in_str and ch == "\n":
            out.append("\\n")
        elif in_str and ch == "\r":
            out.append("\\r")
        else:
            out.append(ch)
    return "".join(out)


def extract_and_repair_json(raw_text: str) -> Dict[str, Any]:
    """Extrai e repara objeto JSON de respostas de LLMs locais (remove <think>, markdown, vírgulas sobrando)."""
    text = str(raw_text or "").strip()
    if not text:
        raise ValueError("Resposta vazia do modelo LLM.")

    text = _THINK_BLOCK_RE.sub("", text).strip()
    if "<think>" in text.lower() and "{" in text:
        text = _UNCLOSED_THINK_RE.sub("", text).strip()

    fenced = list(_FENCED_JSON_RE.finditer(text))
    if fenced:
        candidate = fenced[-1].group(1).strip()
    else:
        start = text.find("{")
        end = text.rfind("}")
        if 0 <= start < end:
            candidate = text[start:end + 1].strip()
        else:
            raise ValueError("Nenhum objeto JSON encontrado na resposta do modelo LLM.")

    candidate = _CONTROL_CHARS_RE.sub(" ", candidate)
    candidate = _TRAILING_COMMA_RE.sub(r"\1", candidate)

    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        repaired = _escape_raw_newlines_in_json_strings(candidate)
        repaired = _TRAILING_COMMA_RE.sub(r"\1", repaired)
        try:
            parsed = json.loads(repaired)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Não foi possível reparar o JSON retornado pelo LLM: {exc}") from exc

    if not isinstance(parsed, dict):
        raise ValueError("O JSON retornado pelo modelo deve ser um objeto na raiz.")
    return parsed


def sanitize_narration(text: str) -> str:
    """Remove rubricas cênicas ([pausa], (música)), prefixos 'Narrador:', markdown e emojis excessivos."""
    raw = str(text or "")
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    cleaned_lines: List[str] = []
    for line in lines:
        line = _SPEAKER_PREFIX_RE.sub("", line)
        line = _BRACKET_RUBRICA_RE.sub(" ", line)
        line = _PAREN_RUBRICA_RE.sub(" ", line)
        line = re.sub(r"[*_`#]+", "", line)
        line = _EMOJI_RE.sub(" ", line)
        line = re.sub(r"\s+([,.;:!?])", r"\1", line)
        line = re.sub(r"\s+", " ", line).strip()
        if line:
            cleaned_lines.append(line)
    result = " ".join(cleaned_lines)
    result = _SPEAKER_PREFIX_RE.sub("", result)
    return re.sub(r"\s+", " ", result).strip()


def _detect_intra_scene_loop(text: str) -> Optional[str]:
    tokens = _tokenize_norm(text)
    if len(tokens) < 4:
        return None

    # 1. Mesma palavra repetida 4+ vezes consecutivas
    run = 1
    for i in range(1, len(tokens)):
        if tokens[i] == tokens[i - 1]:
            run += 1
            if run >= 4:
                return f"Palavra '{tokens[i]}' repetida {run}x em sequência."
        else:
            run = 1

    # 2. N-grama de 3 a 5 palavras repetido >= 3 vezes na mesma fala
    for n in (5, 4, 3):
        if len(tokens) < n * 3:
            continue
        counts: Dict[Tuple[str, ...], int] = {}
        for i in range(len(tokens) - n + 1):
            gram = tuple(tokens[i:i + n])
            counts[gram] = counts.get(gram, 0) + 1
            if counts[gram] >= 3:
                phrase = " ".join(gram)
                return f"Trecho em loop repetido {counts[gram]}x na mesma cena: '{phrase}'."

    # 3. Frases idênticas repetidas >= 2x dentro da mesma cena (com >= 4 palavras)
    clauses = [c.strip() for c in re.split(r"[.!?;]+", text) if len(_tokenize_norm(c)) >= 4]
    seen_clauses: Set[str] = set()
    for cl in clauses:
        norm_cl = " ".join(_tokenize_norm(cl))
        if norm_cl in seen_clauses:
            return f"Frase duplicada dentro da mesma cena: '{cl[:60]}'."
        seen_clauses.add(norm_cl)

    return None


def _ngrams(tokens: List[str], n: int = 4) -> Set[Tuple[str, ...]]:
    if not tokens:
        return set()
    eff_n = min(n, len(tokens))
    return {tuple(tokens[i:i + eff_n]) for i in range(len(tokens) - eff_n + 1)}


def _detect_language_drift(text: str) -> Optional[str]:
    if _NON_LATIN_GARBAGE_RE.search(text):
        return "Caracteres não-latinos inesperados detectados no meio da narração PT-BR."

    tokens = _tokenize_norm(text)
    if len(tokens) < 5:
        return None

    en_hits = sum(1 for tok in tokens if tok in _EN_STOPWORDS)
    pt_hits = sum(1 for tok in tokens if tok in _PT_MARKERS)
    es_hits = sum(1 for tok in tokens if tok in _ES_MARKERS)

    en_ratio = en_hits / len(tokens)
    if (en_hits >= 3 and en_ratio >= 0.25 and en_hits > pt_hits) or (en_hits >= 4 and pt_hits == 0):
        return f"Fuga de idioma detectada (inglês no roteiro PT-BR: {en_hits} termos EN vs {pt_hits} PT)."

    es_ratio = es_hits / len(tokens)
    if es_hits >= 3 and es_ratio >= 0.25 and pt_hits == 0:
        return "Fuga de idioma detectada (espanhol no roteiro PT-BR)."

    return None


def _normalize_moodle_key(raw: str) -> Optional[str]:
    key = _strip_accents(str(raw or "")).strip().lower()
    if not key:
        return None
    if key in MOODLE_ALIASES:
        return MOODLE_ALIASES[key]
    for alias, canon in MOODLE_ALIASES.items():
        if alias in key:
            return canon
    return None


def _sanitize_chart_data(raw_items: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw_items, list):
        return []
    out: List[Dict[str, Any]] = []
    for item in raw_items[:6]:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "").strip()
        if not label:
            continue
        try:
            val = float(item.get("value", 0))
            if not math.isfinite(val):
                val = 0.0
        except (TypeError, ValueError):
            val = 0.0
        entry: Dict[str, Any] = {"label": label[:48], "value": round(val, 2)}
        if item.get("max") is not None:
            try:
                mx = float(item["max"])
                if math.isfinite(mx) and mx > 0:
                    entry["max"] = round(mx, 2)
            except (TypeError, ValueError):
                pass
        if item.get("color") and isinstance(item["color"], str):
            entry["color"] = item["color"].strip()[:24]
        if item.get("unit") and isinstance(item["unit"], str):
            entry["unit"] = item["unit"].strip()[:12]
        out.append(entry)
    return out


def validate_script(
    script_data: Dict[str, Any],
    video_format: str = "long_16_9",
    target_duration_sec: Optional[int] = None,
    template_type: str = "dna_2d",
) -> Dict[str, Any]:
    """Sanitiza e valida cena a cena contra rubricas, loops, repetição inter-cena, fuga de idioma e orçamento de duração."""
    if not isinstance(script_data, dict):
        return {
            "valid": False,
            "first_bad_index": 0,
            "issues": [{"scene_index": 0, "code": "invalid_root", "message": "Roteiro inválido (não é objeto JSON)."}],
            "sanitized_script": {"title": "", "hook": "", "description": "", "tags": [], "scenes": []},
            "estimated_duration_sec": 0.0,
            "total_words": 0,
        }

    raw_scenes = script_data.get("scenes")
    if not isinstance(raw_scenes, list) or not raw_scenes:
        return {
            "valid": False,
            "first_bad_index": 0,
            "issues": [{"scene_index": 0, "code": "no_scenes", "message": "Roteiro sem nenhuma cena em 'scenes'."}],
            "sanitized_script": {**script_data, "scenes": []},
            "estimated_duration_sec": 0.0,
            "total_words": 0,
        }

    vfmt = "short_9_16" if str(video_format or "").strip().lower() in {"short_9_16", "9:16", "short"} else "long_16_9"
    issues: List[Dict[str, Any]] = []
    sanitized_scenes: List[Dict[str, Any]] = []
    prev_ngrams: List[Tuple[int, str, Set[Tuple[str, ...]]]] = []

    total_words = 0
    overflow_scene_idx: Optional[int] = None
    max_words_budget = (
        SHORTS_MAX_WORDS
        if vfmt == "short_9_16"
        else max(240, int((int(target_duration_sec or 120)) * WORDS_PER_SEC_PTBR * 1.65))
    )

    # Roteiro do planner: o limite de palavras é o do perfil de duração escolhido.
    profile = DURATION_PROFILES.get(str(script_data.get("duration_profile") or ""))
    if profile:
        max_words_budget = int(profile["words"][1] * 1.05)

    for idx, raw_scene in enumerate(raw_scenes):
        scene_obj = dict(raw_scene) if isinstance(raw_scene, dict) else {}
        raw_narration = str(scene_obj.get("narration") or "")
        clean_narration = sanitize_narration(raw_narration)
        words = _tokenize_norm(clean_narration)
        total_words += len(words)

        if overflow_scene_idx is None and total_words > max_words_budget:
            overflow_scene_idx = idx

        # 1. Placeholder ou narração vazia
        if len(words) < 2 or any(pat.search(clean_narration) for pat in _PLACEHOLDER_PATTERNS):
            issues.append(
                {
                    "scene_index": idx,
                    "code": "empty_or_placeholder",
                    "message": f"Cena {idx + 1} possui narração vazia ou placeholder inválido.",
                }
            )
        else:
            # 2. Loop intra-cena
            loop_reason = _detect_intra_scene_loop(clean_narration)
            if loop_reason:
                issues.append(
                    {
                        "scene_index": idx,
                        "code": "intra_scene_loop",
                        "message": f"Cena {idx + 1}: {loop_reason}",
                    }
                )

            # 3. Duplicação / similaridade inter-cena (Jaccard 4-grams >= 0.55)
            norm_full = " ".join(words)
            cur_grams = _ngrams(words, n=4)
            for prev_idx, prev_norm, prev_set in prev_ngrams:
                if norm_full == prev_norm:
                    issues.append(
                        {
                            "scene_index": idx,
                            "code": "duplicate_scene",
                            "message": f"Cena {idx + 1} duplicou integralmente a cena {prev_idx + 1}.",
                        }
                    )
                    break
                if cur_grams and prev_set:
                    inter = len(cur_grams & prev_set)
                    union = len(cur_grams | prev_set)
                    jaccard = inter / union if union else 0.0
                    if jaccard >= 0.55:
                        issues.append(
                            {
                                "scene_index": idx,
                                "code": "duplicate_scene",
                                "message": (
                                    f"Cena {idx + 1} repetiu conteúdo muito similar à cena {prev_idx + 1} "
                                    f"(similaridade {jaccard:.0%})."
                                ),
                            }
                        )
                        break
            prev_ngrams.append((idx, norm_full, cur_grams))

            # 4. Guarda de idioma PT-BR
            lang_err = _detect_language_drift(clean_narration)
            if lang_err:
                issues.append(
                    {
                        "scene_index": idx,
                        "code": "language_drift",
                        "message": f"Cena {idx + 1}: {lang_err}",
                    }
                )

        # 5. Sanitização de schema visual
        visual_type = str(scene_obj.get("visual_type") or "info").strip().lower()
        if visual_type not in VALID_VISUAL_TYPES:
            visual_type = "info"
        camera_preset = str(scene_obj.get("camera_preset") or "overview").strip().lower()
        if camera_preset not in VALID_CAMERA_PRESETS:
            camera_preset = "overview"

        headline = sanitize_narration(str(scene_obj.get("headline") or f"Cena {idx + 1}"))[:80] or f"Cena {idx + 1}"
        subheadline = sanitize_narration(str(scene_obj.get("subheadline") or ""))[:120]
        clean_moodles = filter_contextual_moodles(scene_obj.get("moodles") or [], clean_narration, headline, max_moodles=2)

        sc_entry: Dict[str, Any] = {
            "id": str(scene_obj.get("id") or f"cena_{idx + 1}").strip(),
            "narration": clean_narration,
            "visual_type": visual_type,
            "headline": headline,
            "subheadline": subheadline,
            "moodles": clean_moodles,
            "chart_data": _sanitize_chart_data(scene_obj.get("chart_data")),
            "camera_preset": camera_preset,
            "broll_tag": str(scene_obj.get("broll_tag") or "").strip()[:48],
            "layout_variant": str(scene_obj.get("layout_variant") or "").strip().lower(),
            "scene_mood": str(scene_obj.get("scene_mood") or "").strip().lower(),
            "environment": str(scene_obj.get("environment") or "").strip().lower(),
            "highlight_words": scene_obj.get("highlight_words"),
            "stat_callout": scene_obj.get("stat_callout"),
            "chapter_title": str(scene_obj.get("chapter_title") or "").strip(),
        }
        if isinstance(scene_obj.get("director"), dict):
            sc_entry["director"] = dict(scene_obj["director"])
        if isinstance(scene_obj.get("visual_elements"), dict):
            sc_entry["visual_elements"] = dict(scene_obj["visual_elements"])
        if isinstance(scene_obj.get("step"), dict):
            sc_entry["step"] = dict(scene_obj["step"])
        sanitized_scenes.append(sc_entry)

    sanitized_scenes = apply_scene_director_defaults(sanitized_scenes, video_format=vfmt)

    estimated_duration_sec = round(total_words / WORDS_PER_SEC_PTBR, 2)

    blueprint = script_data.get("blueprint") if isinstance(script_data.get("blueprint"), dict) else {}
    if blueprint.get("spoiler_terms"):
        for idx, scene in enumerate(sanitized_scenes[:-1]):
            leaks = spoiler_leaks(scene["narration"], blueprint)
            if leaks:
                issues.append({"scene_index": idx, "code": "spoiler_leak", "message": f"Cena {idx + 1} revela antes da hora: {', '.join(leaks)}."})

    if total_words > max_words_budget:
        bad_idx = overflow_scene_idx if overflow_scene_idx is not None else max(0, len(sanitized_scenes) - 1)
        issues.append(
            {
                "scene_index": bad_idx,
                "code": "duration_overflow",
                "message": (
                    f"Orçamento excedido para {'Shorts 9:16' if vfmt == 'short_9_16' else 'Vídeo Longo 16:9'}: "
                    f"{total_words} palavras (~{estimated_duration_sec:.1f}s), limite {max_words_budget} palavras."
                ),
            }
        )
    elif total_words < 4:
        issues.append(
            {
                "scene_index": 0,
                "code": "too_short",
                "message": f"Roteiro curto demais ({total_words} palavras).",
            }
        )

    first_bad_index: Optional[int] = None
    if issues:
        first_bad_index = min(int(item.get("scene_index", 0)) for item in issues)

    sanitized_script = {
        "title": sanitize_narration(str(script_data.get("title") or sanitized_scenes[0]["headline"]))[:110],
        "hook": sanitize_narration(str(script_data.get("hook") or sanitized_scenes[0]["narration"]))[:220],
        "description": str(script_data.get("description") or "").strip(),
        "tags": [str(t).strip()[:30] for t in (script_data.get("tags") or []) if str(t).strip()][:15],
        "template_type": str(script_data.get("template_type") or template_type).strip().lower(),
        "scenes": sanitized_scenes,
    }
    if script_data.get("style_id"):
        sanitized_script["style_id"] = str(script_data["style_id"]).strip().lower()
    for key in ("script_structure", "duration_profile", "blueprint", "cast_bible", "key_props"):
        if script_data.get(key):
            sanitized_script[key] = script_data[key]

    return {
        "valid": len(issues) == 0,
        "first_bad_index": first_bad_index,
        "issues": issues,
        "sanitized_script": sanitized_script,
        "estimated_duration_sec": estimated_duration_sec,
        "total_words": total_words,
    }


def _dedupe_narration_loops(text: str) -> str:
    """Remove frases/trechos repetidos em loop dentro de uma mesma narração."""
    clauses = merge_abbreviations([c.strip() for c in re.split(r"(?<=[.!?;])\s+", text) if c.strip()])
    if len(clauses) > 1:
        kept: List[str] = []
        seen: Set[str] = set()
        for cl in clauses:
            norm = " ".join(_tokenize_norm(cl))
            if not norm or norm in seen:
                continue
            seen.add(norm)
            kept.append(cl)
        text = " ".join(kept)

    # Colapsa n-gramas repetidos consecutivamente (ex.: "cuidado na noite cuidado na noite")
    words = text.split()
    out: List[str] = []
    for w in words:
        out.append(w)
        for n in (5, 4, 3, 2, 1):
            if len(out) >= n * 2:
                a = [_strip_accents(x).lower().strip(".,;:!?") for x in out[-n:]]
                b = [_strip_accents(x).lower().strip(".,;:!?") for x in out[-2 * n:-n]]
                if a == b:
                    del out[-n:]
                    break
    return " ".join(out).strip()


def _deterministic_repair_script(
    script_data: Dict[str, Any],
    video_format: str = "long_16_9",
    target_duration_sec: Optional[int] = None,
    template_type: str = "dna_2d",
    frozen_count: int = 0,
) -> Tuple[Dict[str, Any], List[str]]:
    """Reparo determinístico local para garantir roteiro válido mesmo após esgotar retries do LLM."""
    warnings: List[str] = []
    vfmt = "short_9_16" if str(video_format or "").strip().lower() in {"short_9_16", "9:16", "short"} else "long_16_9"
    repaired = json.loads(json.dumps(script_data))
    scenes = repaired.get("scenes") or []
    title = str(repaired.get("title") or "este assunto").strip()

    seen_norms: List[Set[Tuple[str, ...]]] = []
    for idx, sc in enumerate(scenes):
        text = sanitize_narration(sc.get("narration") or "")
        if idx < frozen_count:
            seen_norms.append(_ngrams(_tokenize_norm(text), n=4))
            sc["narration"] = text
            continue

        deduped = _dedupe_narration_loops(text)
        if deduped != text:
            warnings.append(f"Cena {idx + 1}: repetições em loop removidas localmente.")
            text = deduped

        lang_err = _detect_language_drift(text)
        words = _tokenize_norm(text)
        is_placeholder = len(words) < 2 or any(pat.search(text) for pat in _PLACEHOLDER_PATTERNS)

        cur_grams = _ngrams(words, n=4)
        is_dup = False
        for prev_set in seen_norms:
            if cur_grams and prev_set:
                jaccard = len(cur_grams & prev_set) / max(1, len(cur_grams | prev_set))
                if jaccard >= 0.55:
                    is_dup = True
                    break

        if lang_err or is_placeholder or is_dup:
            headline = str(sc.get("headline") or f"Ponto {idx + 1}").strip()
            text = (
                f"No passo {idx + 1}, observe o ponto decisivo sobre {headline.lower()} "
                f"para dominar {title.lower()} sem cometer erros comuns."
            )
            warnings.append(f"Cena {idx + 1}: reconstruída localmente após falha persistente do LLM.")
            words = _tokenize_norm(text)
            cur_grams = _ngrams(words, n=4)

        sc["narration"] = text
        seen_norms.append(cur_grams)

    # Apara excesso se estourar orçamento de palavras (especialmente Shorts 9:16)
    budget = (
        150
        if vfmt == "short_9_16"
        else max(240, int((int(target_duration_sec or 120)) * WORDS_PER_SEC_PTBR * 1.55))
    )
    running_words = 0
    for idx, sc in enumerate(scenes):
        raw_words = str(sc.get("narration") or "").split()
        if running_words + len(raw_words) <= budget:
            running_words += len(raw_words)
            continue
        remaining = max(0, budget - running_words)
        if remaining >= 6:
            trimmed = " ".join(raw_words[:remaining]).rstrip(",;:") + "."
            sc["narration"] = trimmed
            running_words += remaining
            warnings.append(f"Cena {idx + 1}: aparada para respeitar orçamento de duração ({budget} palavras).")
        elif idx >= max(1, frozen_count):
            sc["_drop"] = True
            warnings.append(f"Cena {idx + 1}: removida por ultrapassar o teto de duração.")

    repaired["scenes"] = [sc for sc in scenes if not sc.get("_drop")]
    if not repaired["scenes"]:
        repaired["scenes"] = [
            {
                "id": "cena_1",
                "narration": f"Entenda os pontos principais sobre {title} de forma direta e prática.",
                "visual_type": "hook",
                "headline": title[:60],
                "subheadline": "",
                "moodles": [],
                "chart_data": [],
                "camera_preset": "overview",
                "broll_tag": "",
            }
        ]
    for sc in repaired["scenes"]:
        sc.pop("_drop", None)

    final_check = validate_script(
        repaired,
        video_format=vfmt,
        target_duration_sec=target_duration_sec,
        template_type=template_type,
    )
    return final_check["sanitized_script"], warnings


def regenerate_from_scene(
    channel: Dict[str, Any],
    base_script: Dict[str, Any],
    scene_index: int,
    llm_caller: Callable[..., str],
    issues: Optional[List[Dict[str, Any]]] = None,
    video_format: str = "long_16_9",
    target_duration_sec: Optional[int] = None,
    template_type: str = "dna_2d",
    max_retries: int = 3,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Congela cenas 0..scene_index-1 e regenera cirurgicamente apenas da cena scene_index em diante."""
    raw_scenes = list(base_script.get("scenes") or [])
    idx = max(0, min(int(scene_index), len(raw_scenes)))
    frozen_scenes = raw_scenes[:idx]
    target_total = max(len(raw_scenes), idx + 1)
    needed_tail_count = max(1, target_total - idx)

    frozen_summary = [
        {
            "cena": i + 1,
            "id": sc.get("id") or f"cena_{i + 1}",
            "headline": sc.get("headline") or "",
            "narration": sc.get("narration") or "",
        }
        for i, sc in enumerate(frozen_scenes)
    ]

    vfmt = "short_9_16" if str(video_format or "").strip().lower() in {"short_9_16", "9:16", "short"} else "long_16_9"
    current_issues = list(issues or [])
    issues_resolved: List[str] = [str(it.get("message") or it) for it in current_issues]
    warnings: List[str] = []
    attempts = 0
    best_script = json.loads(json.dumps(base_script))
    scene_example = (
        '{"id": "cena_X", "narration": "...", "visual_type": "info", '
        '"headline": "...", "subheadline": "", "moodles": [], "chart_data": [], "camera_preset": "overview", "broll_tag": ""}'
    )
    scene_rules = ""
    if template_type == UNIVERSAL_TEMPLATE_ID:
        scene_example, scene_rules = universal_scene_prompt(base_script.get("style_id"))
        scene_rules = f"{scene_rules}\n"

    for attempt in range(1, max(1, int(max_retries)) + 1):
        attempts = attempt
        repeat_penalty = round(1.12 + (attempt - 1) * 0.1, 2)
        frequency_penalty = round(0.25 + (attempt - 1) * 0.25, 2)

        issues_text = "\n".join(f"- {it.get('message') if isinstance(it, dict) else it}" for it in current_issues) or (
            f"- Reescreva a partir da cena {idx + 1} com progressão inédita, ritmo forte e 100% em PT-BR."
        )
        budget_note = (
            f"FORMATO CURTO 9:16: o roteiro INTEIRO (incluindo as cenas congeladas) deve ficar abaixo de {SHORTS_MAX_WORDS} palavras."
            if vfmt == "short_9_16"
            else f"FORMATO LONGO 16:9: mantenha progressão clara e duração alvo próxima de {target_duration_sec or 90}s."
        )

        messages = [
            {
                "role": "system",
                "content": (
                    "Você é um roteirista sênior brasileiro. Responda EXCLUSIVAMENTE com um JSON válido em PT-BR, "
                    "sem <think>, sem markdown e sem rubricas cênicas entre colchetes na narração."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Canal: {channel.get('nome', '')} | Nicho: {channel.get('nicho', '') or 'geral'}\n"
                    f"Título do vídeo: {base_script.get('title', '')}\n"
                    f"Template: {template_type} | {budget_note}\n\n"
                    f"CENAS JÁ CONGELADAS E APROVADAS (NÃO reescreva nem repita o conteúdo delas):\n"
                    f"{json.dumps(frozen_summary, ensure_ascii=False, indent=2)}\n\n"
                    f"PROBLEMAS DETECTADOS A CORRIGIR:\n{issues_text}\n\n"
                    f"Reescreva SOMENTE as {needed_tail_count} cena(s) a partir da cena {idx + 1} até o final.\n"
                    f"{scene_rules}"
                    f'Retorne EXATAMENTE o JSON: {{"scenes": [{scene_example}]}}'
                ),
            },
        ]

        try:
            raw_reply = llm_caller(
                messages,
                attempt=attempt,
                repeat_penalty=repeat_penalty,
                frequency_penalty=frequency_penalty,
            )
            parsed = extract_and_repair_json(raw_reply)
            tail_scenes = parsed.get("scenes")
            if not isinstance(tail_scenes, list) or not tail_scenes:
                raise ValueError("LLM não retornou lista 'scenes' na regeneração parcial.")

            # Se o LLM devolveu o roteiro inteiro por engano, recorta só a cauda
            if len(tail_scenes) >= len(frozen_scenes) + 1 and frozen_scenes:
                first_frozen_norm = " ".join(_tokenize_norm(frozen_scenes[0].get("narration") or ""))
                first_ret_norm = " ".join(_tokenize_norm(str((tail_scenes[0] or {}).get("narration") or "")))
                if first_frozen_norm and first_frozen_norm == first_ret_norm:
                    tail_scenes = tail_scenes[len(frozen_scenes):]

            merged = {
                **base_script,
                "scenes": [*frozen_scenes, *tail_scenes],
            }
            check = validate_script(
                merged,
                video_format=vfmt,
                target_duration_sec=target_duration_sec,
                template_type=template_type,
            )
            best_script = check["sanitized_script"]
            if check["valid"]:
                return best_script, {
                    "status": "corrigido",
                    "valid": True,
                    "attempts": attempts,
                    "frozen_count": len(frozen_scenes),
                    "fixed_from_scene": idx + 1,
                    "issues_resolved": issues_resolved,
                    "warnings": warnings,
                    "repaired_locally": False,
                    "estimated_duration_sec": check["estimated_duration_sec"],
                }
            current_issues = check["issues"]
        except Exception as exc:
            warnings.append(f"Tentativa {attempt} de regeneração parcial falhou: {exc}")

    repaired_script, repair_warnings = _deterministic_repair_script(
        best_script,
        video_format=vfmt,
        target_duration_sec=target_duration_sec,
        template_type=template_type,
        frozen_count=len(frozen_scenes),
    )
    warnings.extend(repair_warnings)
    final_check = validate_script(
        repaired_script,
        video_format=vfmt,
        target_duration_sec=target_duration_sec,
        template_type=template_type,
    )
    return final_check["sanitized_script"], {
        "status": "reparado_localmente",
        "valid": final_check["valid"],
        "attempts": attempts,
        "frozen_count": len(frozen_scenes),
        "fixed_from_scene": idx + 1,
        "issues_resolved": issues_resolved,
        "warnings": warnings,
        "repaired_locally": True,
        "estimated_duration_sec": final_check["estimated_duration_sec"],
    }


def generate_guarded_script(
    channel: Dict[str, Any],
    initial_messages: List[Dict[str, str]],
    llm_caller: Callable[..., str],
    video_format: str = "long_16_9",
    target_duration_sec: Optional[int] = None,
    template_type: str = "dna_2d",
    max_retries: int = 3,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Executa geração inicial via LLM, valida cena a cena e aplica regeneração cirúrgica se houver loop/alucinação."""
    raw_initial = llm_caller(
        initial_messages,
        attempt=0,
        repeat_penalty=1.08,
        frequency_penalty=0.15,
    )
    parsed_initial = extract_and_repair_json(raw_initial)
    check = validate_script(
        parsed_initial,
        video_format=video_format,
        target_duration_sec=target_duration_sec,
        template_type=template_type,
    )
    if check["valid"]:
        return check["sanitized_script"], {
            "status": "validado",
            "valid": True,
            "attempts": 1,
            "frozen_count": len(check["sanitized_script"].get("scenes") or []),
            "fixed_from_scene": None,
            "issues_resolved": [],
            "warnings": [],
            "repaired_locally": False,
            "estimated_duration_sec": check["estimated_duration_sec"],
        }

    bad_idx = int(check["first_bad_index"] or 0)
    fixed_script, report = regenerate_from_scene(
        channel=channel,
        base_script=check["sanitized_script"],
        scene_index=bad_idx,
        llm_caller=llm_caller,
        issues=check["issues"],
        video_format=video_format,
        target_duration_sec=target_duration_sec,
        template_type=template_type,
        max_retries=max_retries,
    )
    report["attempts"] = int(report.get("attempts", 0)) + 1
    return fixed_script, report
