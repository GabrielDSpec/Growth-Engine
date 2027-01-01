"""Contrato `visual_elements.stage`: palco com atores, ações, câmera e efeitos, só com ids fechados."""

import difflib
import math
import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from core.video_factory import entities, places
from core.video_factory.grounding import is_fearful
from core.video_factory.appearance import COLORS as _COLORS, normalize_appearance
from core.video_factory import blueprint
from core.video_factory.icon_resolver import resolve_icon
from core.video_factory.prop_names import PROP_KINDS, canonical_prop, is_known_prop, slug
from core.video_factory.semantic_manifest import SOCKETS
from core.video_factory.species import normalize_character
from core.video_factory.style_vocabulary import EXPRESSIONS, ICONS
from core.video_factory.visual_asset_router import ASSET_MODES, STAGE_PROP_ANIMS, route_stage_props

# Mesmos ids de `remotion_studio/src/styles/stage/contract.ts`.
STAGE_WORLDS = ("street", "room", "xray_dark", "split_diagram", "dark_reveal", "studio_paper")
# Cenários montados com pacotes do Packsmith (`packsmith_bridge.py`).
PACK_WORLDS = ("nocturnal_alley", "retro_bedroom", "dim_corridor")
ALL_WORLDS = STAGE_WORLDS + PACK_WORLDS
STAGE_ACTIONS = (
    "idle", "walk_to", "run_to", "step_back", "hug_cling", "panic", "wave", "point",
    "look_down", "shock", "toss_prop", "shower", "explain", "celebrate", "fall",
    "answer_phone", "listen_closely", "inspect_prop", "open_door", "kneel", "injured_crouch", "collapse",
)
# Ações que primeiro levam o ator até o `target_prop`.
PROP_ACTIONS = ("answer_phone", "inspect_prop", "open_door")
# Partículas e luz volumétrica do palco 3D; sem `stage.vfx`, o estúdio deduz do cenário.
STAGE_VFX = ("rain", "fog_wisps", "sparks", "smoke", "fire_glow", "dust_motes", "snow")
MAX_VFX = 3
STAGE_SHOTS = (
    "wide", "follow", "zoom_punch", "closeup", "pan", "split",
    "over_the_shoulder", "shot_reverse_shot", "low_angle", "high_angle", "dutch_angle", "fixed_cam", "third_person", "detail_handle",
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
# Nomes que os modelos locais escrevem no lugar dos ids da lista.
_WORLD_ALIASES = {
    "alley": "nocturnal_alley", "beco": "nocturnal_alley", "bedroom": "retro_bedroom", "quarto": "retro_bedroom", "corridor": "dim_corridor",
    "hallway": "dim_corridor", "corredor": "dim_corridor", "city_street": "street", "rua": "street", "living_room": "room", "sala": "room",
    "house": "room", "casa": "room", "dark": "dark_reveal", "studio": "studio_paper",
}
_ACTION_ALIASES = {
    "walk": "walk_to", "enter": "walk_to", "approach": "walk_to", "follow": "walk_to", "run": "run_to", "flee": "run_to", "escape": "run_to", "chase": "run_to",
    "hug": "hug_cling", "cling": "hug_cling", "retreat": "step_back", "back_away": "step_back", "look_at": "point", "talk": "explain", "speak": "explain",
    "say": "explain", "think": "idle", "stand": "idle", "wait": "idle", "listen": "idle", "look_around": "idle", "read": "look_down", "look": "look_down",
    "surprised": "shock", "gasp": "shock", "scream": "panic", "scared": "panic", "jump": "celebrate", "throw": "toss_prop", "drop": "toss_prop",
    "answer": "answer_phone", "pick_up_phone": "answer_phone", "atender": "answer_phone", "listen_carefully": "listen_closely", "eavesdrop": "listen_closely",
    "inspect": "inspect_prop", "examine": "inspect_prop", "investigate": "inspect_prop", "examinar": "inspect_prop", "open": "open_door", "abrir_porta": "open_door",
    "crouch": "kneel", "ajoelhar": "kneel", "hurt": "injured_crouch", "injured": "injured_crouch", "faint": "collapse", "desmaiar": "collapse",
}
_VFX_ALIASES = {
    "chuva": "rain", "fog": "fog_wisps", "mist": "fog_wisps", "neblina": "fog_wisps", "nevoa": "fog_wisps", "faiscas": "sparks", "fumaca": "smoke", "fire": "fire_glow",
    "fogo": "fire_glow", "dust": "dust_motes", "poeira": "dust_motes", "neve": "snow",
}
_SHOT_ALIASES = {
    "dolly": "follow", "dolly_in": "follow", "close_up": "closeup", "close": "closeup", "zoom": "zoom_punch", "zoom_in": "zoom_punch", "wide_shot": "wide", "establishing": "wide", "tracking": "follow",
    "ots": "over_the_shoulder", "third": "third_person", "3rd_person": "third_person", "handle_closeup": "detail_handle", "over_shoulder": "over_the_shoulder", "reverse_shot": "shot_reverse_shot", "shot_reverse": "shot_reverse_shot",
    "low": "low_angle", "high": "high_angle", "dutch": "dutch_angle", "tilt": "dutch_angle", "fixed": "fixed_cam", "security_cam": "fixed_cam", "static": "fixed_cam",
}
_EXPRESSION_ALIASES = {
    "alert": "surprised", "shocked": "surprised", "curious": "surprised", "afraid": "scared", "fear": "scared", "terrified": "scared", "nervous": "scared",
    "worried": "scared", "concerned": "scared", "desperate": "scared", "anxious": "scared", "confused": "thinking", "hesitant": "thinking", "suspicious": "thinking", "determined": "neutral", "serious": "neutral",
    "calm": "neutral", "mysterious": "neutral", "relieved": "happy", "grateful": "happy", "excited": "happy", "desperation": "scared", "crying": "sad", "furious": "angry", "threatening": "angry", "menacing": "angry",
}
# Coisas que o modelo escala como se fossem gente; no palco elas são cenário ou `prop_in_hand`.
_THINGS = re.compile(
    r"^(telefone|orelhao|celular|phone|payphone|telephone|fita|tape|vhs|tv|televisao|television|camera|carta|letter|bilhete|note|porta|door|janela|window|casa|house|"
    r"carro|car|luz|light|lampada|caixa|box|livro|book|mesa|table|foto|photo|computador|computer|chave|key|radio|relogio|clock|envelope|pacote|package|mensagem|message|som|"
    r"barulho|escada|elevador|elevator|predio|building|beco|rua)(_|\d|$)"
)
# Plano só de objeto: um lugar no palco sem boneco desenhado, para a câmera e as contas terem referência.
OBJECT_SHOT_ID = "plano_objeto"
_ENTER = ("walk_to", "run_to", "hug_cling")
# Numa fala de susto ou ferimento, ninguém acena nem comemora.
_TENSE = re.compile(r"\b(ferid|sangr|medo|socorro|escur|sust|assust|assalt|terror|aterroriz|desesper)")
_HURT = re.compile(r"\b(ferid|sangr)")
_GRIM = ("scared", "sad", "angry")
MAX_ACTORS, MAX_ACTIONS, MAX_SHOTS, MAX_FX, MAX_PROPS = 4, 12, 6, 6, 4

# Ritmo: um plano novo a cada 4–6 s e um gesto a cada ~6 s de fala.
_SHOT_CYCLE = ("closeup", "low_angle", "over_the_shoulder", "dutch_angle", "zoom_punch", "fixed_cam", "high_angle")
_CUT_SHOTS = ("closeup", "low_angle", "high_angle", "dutch_angle", "over_the_shoulder", "shot_reverse_shot", "fixed_cam", "detail_handle")
# Planos de movimento: a câmera desliza até eles, sem corte seco.
_GLIDE_SHOTS = ("wide", "follow", "pan", "third_person")
MAX_STATIC_SEC = 6.5
# Palavras que cabem num plano só, no ritmo medido da voz (~2,2 por segundo).
_MAX_SHOT_WORDS = 13


def speech_seconds(narration: Any) -> float:
    return max(3.0, len(str(narration or "").split()) / 2.4)


def pacing_minimums(narration: Any) -> Tuple[int, int]:
    """`(planos, ações)` mínimos de uma cena, pela duração estimada da fala."""
    seconds = speech_seconds(narration)
    return min(MAX_SHOTS, max(2, round(seconds / 5.0))), min(6, max(2, round(seconds / 6.0)))


def _word_index(cue: Dict[str, Any], spoken: List[str], fallback: int) -> int:
    word = cue.get("at_word")
    if isinstance(word, int):
        return word
    return spoken.index(word) if word in spoken else fallback


def _gap_slot(taken: List[int], boundaries: List[int], total: int) -> Optional[int]:
    """Palavra livre no meio do maior intervalo, puxada para o começo de frase ou de trecho mais próximo."""
    marks = sorted({0, *taken, total})
    left, right = max(zip(marks, marks[1:]), key=lambda pair: pair[1] - pair[0])
    if right - left < 2:
        return None
    middle = (left + right) // 2
    near = [b for b in boundaries if left < b < right and b not in taken and abs(b - middle) <= (right - left) // 4]
    return min(near, key=lambda b: abs(b - middle)) if near else middle


def _longest_gap(taken: Any, total: int) -> int:
    marks = sorted({0, *taken, total})
    return max(b - a for a, b in zip(marks, marks[1:]))


def _respace(camera: Dict[int, Dict[str, Any]], boundaries: List[int], total: int) -> Dict[int, Dict[str, Any]]:
    """Mesmos planos, na mesma ordem, repartidos por igual e puxados para a pausa mais próxima."""
    step = total / len(camera)
    out: Dict[int, Dict[str, Any]] = {}
    for n, key in enumerate(sorted(camera)):
        ideal = round(n * step)
        near = [b for b in boundaries if abs(b - ideal) <= step / 4 and b not in out]
        out[min(near, key=lambda b: abs(b - ideal)) if n and near else ideal] = camera[key]
    return out


def enrich_cadence(stage: Dict[str, Any], narration: Any, locked: bool = False) -> Dict[str, Any]:
    """Completa uma cena parada com planos e gestos presos às pausas da fala, sem LLM. `stage` já normalizado."""
    spoken = _tokens(narration)
    actors = stage.get("actors") or []
    if not spoken or not actors or actors[0].get("hidden"):
        return stage
    total, seconds = len(spoken), speech_seconds(narration)
    words = [w for w in str(narration).split() if re.sub(r"[^\w²³]+", "", w)]
    boundaries = [i + 1 for i, w in enumerate(words[:-1]) if w[-1] in ".!?…;:,"]
    min_shots, min_actions = pacing_minimums(narration)
    lead = actors[0]["id"]
    tense = is_tense(narration)

    # Planos: ordenados pela palavra; dois na mesma palavra são um só.
    camera: Dict[int, Dict[str, Any]] = {}
    listed = stage.get("camera") or [{"shot": "wide"}]
    for i, cue in enumerate(listed):
        camera.setdefault(_word_index(cue, spoken, total * i // len(listed)), dict(cue))
    wanted = max(min_shots, min(MAX_SHOTS, int(-(-seconds // MAX_STATIC_SEC))))
    # O primeiro plano já está na tela desde o início da cena: contar o intervalo a partir dele.
    first = min(camera)
    camera[0] = camera.pop(first)
    while len(camera) < wanted or (len(camera) < MAX_SHOTS and _longest_gap(camera, total) > _MAX_SHOT_WORDS):
        slot = _gap_slot(list(camera), boundaries, total)
        if slot is None:
            break
        camera[slot] = {"shot": "", "at_word": slot}
    if _longest_gap(camera, total) > _MAX_SHOT_WORDS + 3:
        camera = _respace(camera, boundaries, total)
    cameras = [{**camera[i], "at_word": i} for i in sorted(camera)][:MAX_SHOTS]
    previous = ""
    for position, cue in enumerate(cameras):
        following = cameras[position + 1]["shot"] if position + 1 < len(cameras) else ""
        if not cue["shot"] or cue["shot"] == previous:
            options = [s for s in _SHOT_CYCLE if s not in (previous, following) and (len(actors) > 1 or s != "over_the_shoulder")]
            unused = [s for s in options if s not in {c["shot"] for c in cameras}]
            cue["shot"] = (unused or options)[position % len(unused or options)]
            cue["target"] = cue.get("target") or lead
        if position and cue["shot"] in _CUT_SHOTS:
            cue["cut"] = True
        if cue["shot"] in _GLIDE_SHOTS:
            cue.pop("cut", None)
        previous = cue["shot"]

    # Gestos: só os que o clima e os objetos da cena permitem.
    actions = [dict(a) for a in stage.get("actions") or []]
    active = sum(a["do"] != "idle" for a in actions)
    if active < min_actions:
        props = stage.get("props") or []
        on_phone = any(a["do"] in ("answer_phone", "listen_closely") for a in actions)
        pool = ["look_down", "step_back"] if tense and is_fearful(narration) else ["explain", "look_down"]
        if props and not on_phone:
            pool.append("inspect_prop")
        if any(p["kind"] == "payphone" for p in props):
            pool.append("listen_closely")
        anchors = [_word_index(a, spoken, total * i // len(actions)) for i, a in enumerate(actions)]
        timeline = list(zip(anchors, actions))
        while active < min_actions and len(timeline) < MAX_ACTIONS:
            slot = _gap_slot([i for i, _ in timeline], boundaries, total)
            if slot is None:
                break
            before = [a["do"] for i, a in sorted(timeline, key=lambda t: t[0]) if i <= slot]
            after = [a["do"] for i, a in sorted(timeline, key=lambda t: t[0]) if i > slot]
            used = [a["do"] for _, a in timeline]
            options = [d for d in pool if d not in (before[-1:] + after[:1])] or pool
            do = min(options, key=used.count)
            action: Dict[str, Any] = {"actor": lead, "do": do, "at_word": slot}
            if do == "inspect_prop":
                action["target_prop"] = props[0]["id"]
            timeline.append((slot, action))
            active += 1
        actions = [a for _, a in sorted(timeline, key=lambda t: t[0])]
    return {**stage, "camera": cameras, "actions": actions}
# Faixa de profundidade sem nenhuma peça de cenário: um objeto aqui nunca fica dentro da parede.
PROP_DEPTH = (-1.0, 0.9)
# Profundidade dos atores: 0 é a linha da frente, -8 o fundo do cenário.
STAGE_DEPTH = (-8.0, 1.5)
_PROP_SLOTS = ("right", "left", "center_right", "center_left", "center")
_GLB_REF = re.compile(r"assets/props_cache/[a-z0-9][a-z0-9-]*\.glb")
_CAST_REF = re.compile(r"assets/cast/[a-z0-9][a-z0-9_-]*/[a-z0-9][a-z0-9_-]*\.glb")
MAX_CAPTION_DELAY_SEC = 3.0
MAX_PROP_LABEL = 72
# Só arquivo local gerado para o cenário: sem `..`, sem barra inicial e sem URL.
BACKDROP_IMAGE_PATTERN = r"assets/worlds_cache/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.(?:jpg|png|webp)"
BACKDROP_COLORS = ("floor_color", "ambient_color", "fog_color")
# Cenário 3D de verdade (`stage3d/CustomSet3D.tsx`); os mesmos ids estão em `stage/contract.ts`.
SET_BIOMES = tuple(places.MOUNTED_BIOMES)
SET_TIMES = ("night", "dusk", "day")
SET_PIECE_KINDS = ("lighthouse", "pine_tree", "rock", "boat", "dock", "cactus", "hospital_bed", "bench", "barrel", "crate")
SET_COLOR_KEYS = ("ground_color", "water_color", "sky_top", "sky_bottom", "fog_color", "accent_light")
MAX_SET_PIECES = 8
# Peça de cenário só fica atrás dos atores ou nas laterais: o corredor onde eles andam e a lente ficam livres.
SET_CORRIDOR_Z = -2.2
SET_FLANK_X = 3.5

# Exemplo preenchido: com listas `a | b | c` no esquema, os modelos locais devolvem um ator parado por cena.
STAGE_NARRATION = "A vizinha entrou na sala e o técnico apontou para a parede. Ela recuou, porque alguém batia do outro lado."
STAGE_EXAMPLE = (
    '"stage": {"world": "room", "actors": ['
    '{"id": "vizinha", "role": "hero", "start_at": "off_left", "shirt_color": "red", "expression": "scared", "prop_in_hand": "phone"}, '
    '{"id": "tecnico", "role": "partner", "start_at": "center_right", "shirt_color": "gray", "expression": "surprised"}], '
    '"actions": [{"actor": "vizinha", "do": "walk_to", "to": "center_left", "at_word": "entrou"}, '
    '{"actor": "tecnico", "do": "point", "to": "right", "at_word": "apontou"}, {"actor": "vizinha", "do": "step_back", "at_word": "recuou"}], '
    '"camera": [{"shot": "wide"}, {"shot": "over_the_shoulder", "actor": "vizinha", "target": "tecnico", "at_word": "apontou", "cut": true}, '
    '{"shot": "closeup", "target": "vizinha", "at_word": "recuou", "handheld": true}], "fx": []} ou null'
)
STAGE_RULES = (
    "A cena do esquema é só um EXEMPLO de preenchimento: copie a riqueza dela, nunca a história. "
    "`stage` encena a fala com personagens: use nas cenas com pessoas ou acontecimentos e deixe null nas que são só dado. "
    "Use APENAS estes ids, nunca coordenadas. `world`: " + ", ".join(ALL_WORLDS) + ". `do`: " + ", ".join(STAGE_ACTIONS) + ". `shot`: " + ", ".join(STAGE_SHOTS) + ". "
    "`start_at` e `to`: " + ", ".join(STAGE_POSITIONS) + ". `role`: " + ", ".join(STAGE_ROLES) + ". `expression`: " + ", ".join(EXPRESSIONS) + ". `prop_in_hand`: " + ", ".join(STAGE_PROPS) + ". `fx.type`: " + ", ".join(STAGE_FX) + ". "
    "Toda cena com `stage` tem de 1 a 3 atores, de 2 a 4 ações e 2 ou 3 planos, com `at_word` copiada da `narration` da própria cena. "
    "Escolha a ação que ilustra a fala: `idle` escuta ou espera parado, `look_down` olha o que tem na mão ou no chão, `point` aponta para algo, `explain` conversa gesticulando, "
    "`shock` leva um susto, `panic` entra em desespero, `step_back` recua com medo, `hug_cling` agarra ou abraça, `wave` acena de longe, `fall` cai, `celebrate` comemora, "
    "`toss_prop` JOGA FORA o objeto da mão, `shower` só no banho. Quem usa telefone, livro ou ferramenta segura o objeto em `prop_in_hand`. "
    "`answer_phone` atende o telefone, `listen_closely` escuta com atenção, `inspect_prop` examina um objeto, `open_door` abre a porta, `kneel` ajoelha, "
    "`injured_crouch` se curva ferido, `collapse` desaba no chão. Com um objeto em `stage.props`, use `target_prop` para o ator ir até ele. "
    "`vfx` (opcional, até 3): " + ", ".join(STAGE_VFX) + "; só quando a fala pede clima, e [] para nenhum. "
    "`role`: `hero` é o protagonista, `partner` e `extra` são adultos, `short` é só criança ou anão. Atores são só pessoas ou criaturas, nunca telefone, porta ou carro. Se a fala cita duas pessoas, as duas são atores; o mesmo personagem mantém `id` e `shirt_color` no vídeo inteiro. "
    "Comece com `off_left` ou `off_right` só quem entra andando com `walk_to` ou `run_to`; os outros já começam na tela. "
    "Cenários: `street` rua de dia, `nocturnal_alley` beco à noite, `dim_corridor` corredor de prédio mal iluminado, `retro_bedroom` quarto à noite com TV, "
    "`room` sala ou banheiro, `dark_reveal` escuridão, `studio_paper` neutro; `xray_dark` e `split_diagram` só para ciência. "
    "Câmera: não repita a mesma sequência de planos em cenas seguidas. `wide` abre o lugar; `closeup` e `zoom_punch` mostram reação; "
    "`over_the_shoulder` e `shot_reverse_shot` são conversa ou confronto e exigem 2 atores; `fixed_cam` é câmera de vigilância; "
    "`dutch_angle` diz que algo está errado; `low_angle` dá poder ou ameaça; `high_angle` deixa a pessoa pequena; `follow` acompanha quem anda. "
    "`cut` true troca de plano em corte seco; `handheld` true treme a câmera em fuga ou medo. "
    "`fx` só quando a fala trata daquilo: `stopwatch` tempo correndo, `alert_banner` aviso, `dust` poeira, `radiation_aura` e `geiger_dial` radiação; senão []. "
    "Todo ator citado em `actions`, `camera` ou `fx` precisa existir em `actors`. Use pelo menos 2 cenários diferentes no vídeo e nunca repita a mesma ação em cenas seguidas. "
    "`value_from` e `value_to` só com números ditos na fala; `bar_graph` sem valores mostra a queda com o quadrado da distância entre dois atores. "
    "`speaking` só é true quando o ator conversa em cena; na narração em off deixe false. "
    "`caption_delay_sec` (até 1) só quando a imagem deve revelar a surpresa antes do texto."
)


def _plain(value: Any) -> str:
    text = unicodedata.normalize("NFD", str(value or "").lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def _pick(value: Any, options: Any, aliases: Optional[Dict[str, str]] = None) -> str:
    key = str(value or "").strip().lower()
    if key in options or not aliases:
        return key if key in options else ""
    key = re.sub(r"[^a-z0-9]+", "_", _plain(key)).strip("_")
    return key if key in options else aliases.get(key, "")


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
        wanted = _tokens(word)
        token = next((t for t in wanted if t in spoken), "")
        if not token:
            # Outra flexão da palavra dita: `chega` no lugar de `chegou`.
            token = next((m[0] for m in (difflib.get_close_matches(t, spoken, 1, 0.72) for t in wanted if len(t) > 3) if m), "")
        if token:
            out["at_word"] = token
    return out


def _vfx(raw: Any, dropped: List[str]) -> Optional[List[str]]:
    """Lista de efeitos pedidos; [] desliga, None deixa o estúdio deduzir do cenário."""
    if raw is None:
        return None
    if raw is False:
        return []
    listed = raw if isinstance(raw, list) else str(raw).split(",")
    found: List[str] = []
    unknown = 0
    for item in listed:
        kind = _pick(item, STAGE_VFX, _VFX_ALIASES)
        if kind and kind not in found:
            found.append(kind)
        elif not kind and _plain(item).strip() not in {"", "none", "null", "off", "nenhum", "vazio"}:
            unknown += 1
            dropped.append(f"vfx desconhecido: {item}")
    if len(found) > MAX_VFX:
        dropped.append(f"vfx: além do limite de {MAX_VFX}")
    return None if unknown and not found else found[:MAX_VFX]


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
        "expression": _pick(item.get("expression"), EXPRESSIONS, _EXPRESSION_ALIASES),
        "prop_in_hand": _hand_prop(item.get("prop_in_hand")),
        "rig": _pick(item.get("rig"), STAGE_RIGS),
    }
    for key in ("color", "shirt_color", "glow_color"):
        out[key] = _color(item.get(key))
    out.update(normalize_character(item))
    look = normalize_appearance(item.get("appearance"))
    if look:
        out["appearance"] = look
    depth = _number(item.get("start_z"), *STAGE_DEPTH)
    if depth:
        out["start_z"] = depth
    # Modelo do elenco: só entra o que `cast_manager` escreve.
    if _CAST_REF.fullmatch(str(item.get("model_glb") or "")):
        out["model_glb"] = item["model_glb"]
        offset = _number(item.get("y_offset"), -1, 1)
        if offset:
            out["y_offset"] = offset
        if isinstance(item.get("clip_map"), dict):
            out["clip_map"] = {k: str(v)[:80] for k, v in item["clip_map"].items() if k in STAGE_ACTIONS and v}
    if item.get("hidden") is True:
        out["hidden"] = True
    # A narração é em off: a boca só acompanha a fala quando o roteiro pede.
    if _flag(item.get("speaking")):
        out["speaking"] = True
    return {key: value for key, value in out.items() if value != ""}


def _label(value: Any) -> str:
    from core.video_factory.script_guard import compact_text_preserve_words

    text = " ".join(re.sub(r"[\x00-\x1f\x7f<>]+", " ", value).split()) if isinstance(value, str) else ""
    return compact_text_preserve_words(text, MAX_PROP_LABEL) if text else ""


def _backdrop(raw: Any, dropped: List[str]) -> Optional[Dict[str, str]]:
    if not isinstance(raw, dict):
        return None
    image = str(raw.get("image") or "")
    if not re.fullmatch(BACKDROP_IMAGE_PATTERN, image):
        dropped.append(f"imagem de cenário recusada: {image[:80]}")
        return None
    out = {"image": image}
    for key in BACKDROP_COLORS:
        value = str(raw.get(key) or "").strip()
        if re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            out[key] = value
    prompt = " ".join(str(raw.get("prompt") or "").split())[:300]
    return {**out, "prompt": prompt} if prompt else out


def _piece(item: Dict[str, Any], index: int, dropped: List[str]) -> Optional[Dict[str, Any]]:
    kind = str(item.get("kind") or "").strip().lower()
    x, z = _number(item.get("x"), -30, 30), _number(item.get("z"), -60, 2)
    if kind not in SET_PIECE_KINDS or x is None or z is None:
        dropped.append(f"peça de cenário sem tipo ou lugar válido: {kind[:40] or '?'}")
        return None
    if z > SET_CORRIDOR_Z and abs(x) < SET_FLANK_X:
        dropped.append(f"peça de cenário no caminho dos atores: {kind}")
        return None
    out: Dict[str, Any] = {"id": slug(item.get("id")) or f"{kind}_{index + 1}", "kind": kind, "x": x, "z": z}
    for key, low, high in (("y", -3, 12), ("scale", 0.2, 4), ("rot_y", -6.284, 6.284)):
        number = _number(item.get(key), low, high)
        if number is not None:
            out[key] = number
    if _GLB_REF.fullmatch(str(item.get("glb") or "")):
        out["glb"] = item["glb"]
    return out


def _set_3d(raw: Any, dropped: List[str]) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    place = str(raw.get("place") or "").strip().lower()
    if place in places.all_places():
        # Lugar da tabela: casca, cores e posições são as dela; do roteiro só vale o modelo já ligado a cada âncora.
        out = places.set_for(place)
        saved = {a.get("id"): a for a in _items(raw.get("anchors"), len(out["anchors"]))}
        for anchor in out["anchors"]:
            old = saved.get(anchor["id"]) or {}
            if _GLB_REF.fullmatch(str(old.get("glb") or "")):
                anchor.update({k: old[k] for k in ("glb", "size", "source") if old.get(k)})
            elif anchor.get("blueprint") and old.get("source"):
                anchor["source"] = old["source"]
        return out
    biome = str(raw.get("biome") or "").strip().lower()
    if biome not in SET_BIOMES:
        dropped.append(f"cenário 3D desconhecido: {biome[:40] or '?'}")
        return None
    time = str(raw.get("time") or "").strip().lower()
    out: Dict[str, Any] = {"biome": biome, "time": time if time in SET_TIMES else "night"}
    for key in SET_COLOR_KEYS:
        value = str(raw.get(key) or "").strip()
        if re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            out[key] = value
    pieces = [p for p in (_piece(item, i, dropped) for i, item in enumerate(_items(raw.get("pieces"), MAX_SET_PIECES))) if p]
    if pieces:
        out["pieces"] = pieces
    return out


# Jeitos de o modelo dizer "nada".
_NO_PROP = ("", "none", "null", "vazio", "nenhum", "nenhuma", "nada", "n_a", "empty", "nothing")


def _hand_prop(value: Any) -> str:
    """Objeto na mão: o nome pedido é preservado; quem acha o desenho é o resolver (`asset_resolver`)."""
    known = _pick(value, STAGE_PROPS)
    if known or not str(value or "").strip():
        return known
    kind = canonical_prop(value)
    return "" if kind in _NO_PROP else kind


def _portal(raw: Any) -> Dict[str, str]:
    """O lugar atrás da porta: só entra completo, com cores em hexadecimal."""
    if not isinstance(raw, dict):
        return {}
    colors = {k: str(raw.get(k) or "") for k in ("wall_color", "floor_color", "light_color")}
    world = slug(raw.get("target_world"), 24)
    if not world or not all(re.fullmatch(r"#[0-9A-Fa-f]{6}", v) for v in colors.values()):
        return {}
    extra = {k: slug(raw.get(k), 32) for k in ("target_biome", "preview_prop")}
    return {"target_world": world, **colors, **{k: v for k, v in extra.items() if v}}


def _normalize_props(raw: Any, extra: List[Any], starts: List[Any], dropped: List[str]) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
    """Objetos do cenário, cada um num lugar livre do palco, e os nomes pelos quais a cena pode chamá-los."""
    listed = list(raw) if isinstance(raw, list) else []
    props: List[Dict[str, Any]] = []
    names: Dict[str, str] = {}
    def drawable(item: Any) -> bool:
        kind = canonical_prop((item.get("kind") or item.get("id")) if isinstance(item, dict) else item)
        return is_known_prop(kind) or kind in ICONS or bool(resolve_icon(kind)) or bool(blueprint.cached(kind))

    # Objeto inédito segue no palco até o resolver; se estourar o limite, quem já tem desenho entra primeiro.
    for item in sorted([*listed, *extra], key=lambda i: not drawable(i)):
        entry = item if isinstance(item, dict) else {"kind": item}
        name = entry.get("kind") or entry.get("id")
        kind = canonical_prop(name)
        if kind in _NO_PROP:
            continue
        if item in extra and any(p["kind"] == kind for p in props):
            names.setdefault(slug(name), next(p["id"] for p in props if p["kind"] == kind))
            continue
        if len(props) == MAX_PROPS:
            dropped.append(f"props: além do limite de {MAX_PROPS}")
            break
        prop_id = slug(entry.get("id") or name, 24) or kind
        if any(p["id"] == prop_id for p in props):
            prop_id = f"{prop_id}_{len(props) + 1}"
        prop: Dict[str, Any] = {"id": prop_id, "kind": kind}
        x = _pick(entry.get("x") or entry.get("at"), _PROP_SLOTS)
        if not x and _number(entry.get("x"), 0.06, 0.94) is not None:
            x = _number(entry.get("x"), 0.06, 0.94)
        used = [p["x"] for p in props]
        free = [s for s in _PROP_SLOTS if s not in used and s not in starts]
        if not x or (x in used or x in starts) and free:
            x = free[0] if free else next((s for s in _PROP_SLOTS if s not in used), "right")
        prop["x"] = x
        z = _number(entry.get("z"), *PROP_DEPTH)
        if z is not None:
            prop["z"] = z
        if _GLB_REF.fullmatch(str(entry.get("glb") or "")):
            prop["glb"] = entry["glb"]
            size = entry.get("size")
            if isinstance(size, list) and len(size) == 3 and all(isinstance(v, (int, float)) and 0 < v < 50 for v in size):
                prop["size"] = size
        for key, options in (("anim", STAGE_PROP_ANIMS), ("asset_mode", ASSET_MODES)):
            value = _pick(entry.get(key), options)
            if value:
                prop[key] = value
        socket = _pick(entry.get("socket"), SOCKETS)
        if socket:
            prop["socket"] = socket
        if entry.get("focus") is True:
            prop["focus"] = True
        drawn = blueprint.validate(entry["blueprint"])[0] if entry.get("blueprint") else None
        if drawn:
            prop.update(blueprint=drawn, source="blueprint")
        label = _label(entry.get("label"))
        if label:
            prop["label"] = label
        portal = _portal(entry.get("portal"))
        if portal and kind == "door":
            prop["portal"] = portal
        props.append(prop)
        for alias in (prop_id, kind, slug(name), slug(entry.get("id"))):
            if alias:
                names.setdefault(alias, prop_id)
    return props, names


def _into_hand(props: List[Dict[str, Any]], actors: List[Dict[str, Any]], actions: List[Dict[str, Any]]) -> None:
    """Objeto com encaixe `hand` sai do cenário e vai para a mão de quem o examina (ou do primeiro ator livre)."""
    for prop in [p for p in props if p.get("socket") == "hand"]:
        users = [a["actor"] for a in actions if a.get("target_prop") == prop["id"]]
        owner = next((a for a in actors if a["id"] in users), None) or next((a for a in actors if not a.get("hidden")), None)
        if not owner or owner.get("prop_in_hand") not in (None, "", prop["kind"]):
            prop["socket"] = "table"
            continue
        owner["prop_in_hand"] = prop["kind"]
        props.remove(prop)
        for action in actions:
            if action.get("target_prop") == prop["id"]:
                del action["target_prop"]


def _place_actors(actors: List[Dict[str, Any]], actions: List[Dict[str, Any]]) -> None:
    """Ninguém fica fora da tela a cena inteira, a cena não abre vazia e dois atores não nascem no mesmo ponto."""
    def enters(a: Dict[str, Any]) -> bool:
        return a["do"] in _ENTER or a["do"] in PROP_ACTIONS and bool(a.get("target_prop"))

    entering = {a["actor"] for a in actions if enters(a)}
    homes = ("center_left", "center_right", "left", "right")
    for index, actor in enumerate(actors):
        taken = [a["start_at"] for a in actors if a is not actor]
        hidden = str(actor["start_at"]).startswith("off_") and actor["id"] not in entering
        doubled = actor["start_at"] in STAGE_POSITIONS and actor["start_at"] in [a["start_at"] for a in actors[:index]]
        if hidden or doubled and not str(actor["start_at"]).startswith("off_"):
            actor["start_at"] = "center" if len(actors) == 1 else next(h for h in (homes[index], *homes) if h not in taken)
    if actors and all(str(a["start_at"]).startswith("off_") for a in actors):
        first = next((a for a in actions if enters(a)), None)
        if first and not first.get("at"):
            first.pop("at_word", None)
            first["at"] = 0.0
    # Quem sai por último para na beirada: depois dele a cena ficaria vazia até o corte.
    last = {a["actor"]: a for a in actions if a["do"] in ("walk_to", "run_to")}
    if actors and all(str(last.get(a["id"], {}).get("to", "")).startswith("off_") for a in actors):
        final = [a for a in actions if last.get(a["actor"]) is a][-1]
        final["to"] = final["to"][4:]


def is_tense(narration: Any) -> bool:
    return bool(_TENSE.search(_plain(narration)))


def guard_tone(actors: List[Any], actions: List[Any], narration: Any, dropped: List[str], tense: bool = False) -> None:
    """Troca no lugar a ação ou a expressão que quebra o clima da cena e registra a troca. `tense` estende o clima da história."""
    tense = tense or is_tense(narration)
    moods: Dict[str, str] = {}
    for actor in actors:
        if not isinstance(actor, dict):
            continue
        mood = _pick(actor.get("expression"), EXPRESSIONS, _EXPRESSION_ALIASES)
        if mood == "happy" and tense:
            actor["expression"] = mood = "scared"
            dropped.append(f"ajuste de tom: {actor.get('id')} não sorri numa cena tensa")
        moods[str(actor.get("id") or "").strip().lower()] = mood
    hurt = bool(_HURT.search(_plain(narration)))
    for action in actions:
        if not isinstance(action, dict):
            continue
        do = _pick(action.get("do"), STAGE_ACTIONS, _ACTION_ALIASES)
        if do not in ("wave", "celebrate") or not (tense or moods.get(str(action.get("actor") or "").strip().lower()) in _GRIM):
            continue
        # O clima da história não basta para um recuo: a fala ou a cara do ator precisam mostrar ameaça.
        threat = is_tense(narration) or moods.get(str(action.get("actor") or "").strip().lower()) in ("scared", "angry")
        action["do"] = "injured_crouch" if hurt else "shock" if do == "celebrate" else "step_back" if threat else "explain"
        for key in ("to", "target"):
            action.pop(key, None)
        dropped.append(f"ajuste de tom: {do} virou {action['do']}")


# Quem socorre não desaba no lugar da vítima.
_HELPERS = r"(policia\w*|vigia|vigilante|segurancas?|guarda|bombeir\w+|medic[oa]|enfermeir[oa]|paramedic\w+|socorrista)"
_DOWN = ("collapse", "injured_crouch", "fall")
_FELL = r"(caiu|cai|desmaiou|desmaia|desabou|desaba|tombou|se feriu|se machucou|(?:ficou|foi|esta|estava) (?:ferid|atingid|balead|machucad|esfaquead)\w*)"


def guard_roles(actions: List[Dict[str, Any]], narration: Any, dropped: List[str]) -> None:
    """Policial, vigia e afins só caem quando a fala diz que foram ELES que caíram ou se feriram."""
    said = " ".join(re.sub(r"[^a-z0-9.!?]+", " ", _plain(narration)).split())
    for action in actions:
        helper = re.search(_HELPERS, _plain(action.get("actor")))
        if action.get("do") not in _DOWN or not helper:
            continue
        name = helper.group(1)
        if re.search(rf"\b{name[:5]}\w*(?: (?!(?:e|que|quando|enquanto|o|a|um|uma)\b)\w+){{0,3}}? {_FELL}\b", said):
            continue
        dropped.append(f"ajuste de papel: {action['actor']} socorre, não sofre {action['do']}")
        action["do"] = "kneel"


def is_object(actor: Dict[str, Any], narration: Any = "") -> bool:
    """O ator é uma coisa (telefone, relógio, flor), não alguém."""
    name = actor.get("id")
    return bool(_THINGS.match(re.sub(r"[^a-z0-9]+", "_", _plain(name)).strip("_"))) or entities.is_thing(name, narration)


def normalize_stage(raw: Any, narration: Any = "", losses: Optional[List[str]] = None) -> Optional[Dict[str, Any]]:
    """Palco válido e enxuto, ou None. O que não pode ser usado sai do palco e fica descrito em `losses`."""
    dropped = losses if losses is not None else []
    if not isinstance(raw, dict):
        return None
    spoken = _tokens(narration)
    world = _pick(raw.get("world"), ALL_WORLDS, _WORLD_ALIASES)
    if raw.get("world") and not world:
        dropped.append(f"cenário desconhecido: {raw['world']}")
    for key, limit in (("actors", MAX_ACTORS), ("actions", MAX_ACTIONS), ("camera", MAX_SHOTS), ("fx", MAX_FX)):
        size = len(raw[key]) if isinstance(raw.get(key), list) else 0
        if size > limit:
            dropped.append(f"{key}: {size - limit} além do limite de {limit}")

    actors: List[Dict[str, Any]] = []
    ids: Dict[str, str] = {}
    cast = _items(raw.get("actors"), MAX_ACTORS)
    people = [item for item in cast if item.get("hidden") is True or not is_object(item, narration)]
    things = {str(item.get("id")).strip().lower() for item in cast if item not in people}
    moved = [item.get("id") for item in cast if item not in people]
    dropped.extend(f"objeto escalado como ator: {name}" for name in moved)
    for index, item in enumerate(people):
        actor = _actor(item, index, [a["id"] for a in actors])
        for key, label in (("expression", "expressão"), ("prop_in_hand", "objeto na mão")):
            if key not in actor and _plain(item.get(key)).strip() not in {"", "none", "null", "vazio", "nenhum"}:
                dropped.append(f"{label} desconhecida: {item[key]}" if key == "expression" else f"{label} desconhecido: {item[key]}")
        ids.setdefault(str(item.get("id") or actor["id"]).strip().lower(), actor["id"])
        ids.setdefault(actor["id"], actor["id"])
        actors.append(actor)

    def ref(value: Any) -> str:
        return ids.get(str(value or "").strip().lower(), "")

    props, prop_names = _normalize_props(raw.get("props"), moved, [a["start_at"] for a in actors], dropped)

    def prop_ref(value: Any) -> str:
        name = slug(value)
        return prop_names.get(name) or prop_names.get(canonical_prop(value), "") if name else ""

    actions = []
    for item in _items(raw.get("actions"), MAX_ACTIONS):
        do = _pick(item.get("do"), STAGE_ACTIONS, _ACTION_ALIASES)
        actor_id = ref(item.get("actor")) or (actors[0]["id"] if len(actors) == 1 or not item.get("actor") and actors else "")
        if str(item.get("actor")).strip().lower() in things:
            dropped.append(f"ação {do} do objeto {item['actor']}")
            continue
        if not do or not actor_id:
            dropped.append(f"ação desconhecida: {item.get('do')}" if not do else f"ação {do} de ator inexistente: {item.get('actor')}")
            continue
        action: Dict[str, Any] = {"actor": actor_id, "do": do, **_when(item, spoken)}
        target = ref(item.get("target")) or _pick(item.get("target"), STAGE_POSITIONS)
        if target and target != actor_id:
            action["target"] = target
        aim = prop_ref(item.get("target_prop")) or next((p for p in (prop_ref(item.get(k)) for k in ("target", "to")) if p and not target), "")
        if aim:
            action["target_prop"] = aim
        elif item.get("target_prop"):
            dropped.append(f"objeto que não está na cena: {item['target_prop']}")
        to = _position(item.get("to"))
        if to not in (None, ""):
            action["to"] = to
        elif ref(item.get("to")) and "target" not in action:
            action["target"] = ref(item.get("to"))
        to_z = _number(item.get("to_z"), *STAGE_DEPTH)
        if to_z is not None:
            action["to_z"] = to_z
        duration = _number(item.get("duration_sec"), 0.2, 60)
        if duration:
            action["duration_sec"] = duration
        actions.append(action)

    camera = []
    for item in _items(raw.get("camera"), MAX_SHOTS):
        shot = _pick(item.get("shot"), STAGE_SHOTS, _SHOT_ALIASES)
        if not shot:
            dropped.append(f"plano de câmera desconhecido: {item.get('shot')}")
            continue
        target = ref(item.get("target_actor")) or ref(item.get("target"))
        if shot in _DIALOGUE_SHOTS and len(actors) < 2:
            # Conversa de um ator só não existe: vira o plano fechado nele.
            shot = "closeup"
        cue: Dict[str, Any] = {"shot": shot, **_when(item, spoken)}
        if not target and shot in ("closeup", "zoom_punch", "detail_handle"):
            # A fala destaca um objeto: o plano fechado pode mirar nele.
            target = prop_ref(item.get("target_prop")) or prop_ref(item.get("target"))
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

    # Abrir porta ou atender sem dizer qual: é a porta ou o telefone da cena.
    door = next((p["id"] for p in props if p["kind"] == "door"), "")
    phone = next((p["id"] for p in props if p["kind"] == "payphone"), "")
    for action in actions:
        aim = door if action["do"] == "open_door" else phone if action["do"] in ("answer_phone", "listen_closely") else ""
        if aim and "target_prop" not in action:
            action["target_prop"] = aim
    guard_tone(actors, actions, narration, dropped)
    guard_roles(actions, narration, dropped)
    route_stage_props(props, actions, narration)

    fx = []
    for item in _items(raw.get("fx"), MAX_FX):
        kind = _pick(item.get("type"), STAGE_FX)
        if not kind:
            if _plain(item.get("type")) not in {"", "none", "null", "vazio"}:
                dropped.append(f"efeito desconhecido: {item.get('type')}")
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

    # Sem objeto na mão não há o que jogar; só a cena de descontaminação joga a própria roupa.
    for action in actions:
        if action["do"] == "hug_cling" and len(actors) < 2:
            action["do"] = "look_down"
    _into_hand(props, actors, actions)
    armed = {a["id"] for a in actors if a.get("prop_in_hand")}
    if not any(e["type"] in ("radiation_aura", "geiger_dial") for e in fx):
        for action in actions:
            if action["do"] == "toss_prop" and action["actor"] not in armed:
                action["do"] = "point"

    vfx = _vfx(raw.get("vfx"), dropped)
    if not (actors or fx or world or props or vfx):
        return None
    if not actors:
        # Só objeto em foco: ninguém é inventado para ocupar a cena.
        actors = [_actor({"id": OBJECT_SHOT_ID, "role": "extra", "hidden": True, "start_at": "center"}, 0, [])] if moved else [_actor({"start_at": "center"}, 0, [])]
    _place_actors(actors, actions)
    stage: Dict[str, Any] = {"world": world or "studio_paper", "actors": actors, "actions": actions, "camera": camera, "fx": fx, **({"props": props} if props else {})}
    if vfx is not None:
        stage["vfx"] = vfx
    backdrop = _backdrop(raw.get("backdrop"), dropped)
    if backdrop:
        stage["backdrop"] = backdrop
    set_3d = _set_3d(raw.get("set_3d"), dropped)
    if set_3d:
        stage["set_3d"] = set_3d
    if _flag(raw.get("continuous")):
        stage["continuous"] = True
    delay = _number(raw.get("caption_delay_sec"), 0, MAX_CAPTION_DELAY_SEC)
    if delay:
        stage["caption_delay_sec"] = delay
    return stage
