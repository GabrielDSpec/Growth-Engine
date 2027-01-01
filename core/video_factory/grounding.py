"""A imagem segue a fala: ícone e objeto literais, cenários coerentes com a história e apresentação contida em aula."""

import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.video_factory import stage_telemetry
from core.video_factory.prop_names import canonical_prop

# Do mais específico ao mais genérico: num vídeo sobre bateria, "bateria" está em quase toda fala
# e não pode esconder o assunto da frase (GPS, brilho, modo avião).
_CONCEPTS: Tuple[Tuple[str, str], ...] = (
    ("airplane", r"\bavi(ao|oes)\b"),
    ("map_marker", r"\b(localizacao|gps|mapas?)\b"),
    ("wifi", r"\bwi ?fi\b"),
    ("signal", r"\b(sinal|antenas?|rede movel|4g|5g)\b"),
    ("brightness", r"\b(brilho|telas?|sol|claridade)\b"),
    ("key", r"(?<!palavra )\bchaves?\b"),
    ("door", r"\b(portas?|portao)\b"),
    ("book", r"\blivros?\b"),
    ("cassette", r"\bfitas?\b"),
    ("music", r"\b(musicas?|cancao)\b"),
    ("fire", r"\b(fogo|incendio|chamas?)\b"),
    ("water", r"\bagua\b"),
    ("coffee", r"\b(cafe|cafeina)\b"),
    ("bed", r"\b(sono|cama|dormir|dorme)\b"),
    ("car", r"\b(carros?|automovel)\b"),
    ("money", r"\b(dinheiro|custos?|precos?|salario)\b"),
    ("clock", r"\b(relogio|tempo|horas?(?! de\b)|minutos?)\b"),
    ("alert", r"\b(alerta|perigo|cuidado)\b"),
    ("battery", r"\b(baterias?|carregador|recarga|carregar)\b"),
    ("phone", r"\b(celular|telefone|smartphone|aparelho)\b"),
)

# Só substantivos sem duplo sentido: "banco" e "nota" ficam de fora.
_OBJECTS: Tuple[Tuple[str, str], ...] = (
    ("key", r"(?<!palavra )\bchaves?\b"),
    ("clock", r"\brelogios?\b"),
    ("control_panel", r"\bpainel\b"),
    ("door", r"\b(portas?|portao)\b"),
    ("letter", r"\b(cartas?|bilhetes?|envelope|documentos?)\b"),
    ("photo", r"\b(fotos?|fotografia|retrato)\b"),
    ("vhs_tape", r"\bfitas?\b"),
    ("payphone", r"\borelhao\b"),
    ("flashlight", r"\blanterna\b"),
    ("radio", r"\bradio\b"),
    ("tv", r"\b(televisao|televisor|tv)\b"),
    ("suitcase", r"\b(mala|maleta)\b"),
    ("mirror", r"\bespelho\b"),
    ("bed", r"\bcama\b"),
    ("crate", r"\b(caixa|caixote)\b"),
    ("chair", r"\b(cadeira|poltrona)\b"),
    ("table", r"\b(mesa|balcao)\b"),
    ("lamp", r"\b(abajur|luminaria|lampada)\b"),
    ("diary", r"\bdiario\b(?! oficial)"),
    ("book", r"\blivros?\b"),
    ("map", r"\bmapa\b"),
    ("knife", r"\b(faca|punhal)\b"),
    ("candle", r"\bvela\b"),
    ("lantern", r"\b(lampiao|candeeiro)\b"),
    ("ladder", r"\bescada de mao\b"),
    ("computer", r"\bcomputador\b"),
    ("car", r"\b(carro|automovel)\b"),
)

_BEFORE_INSPECT = ("idle", "explain", "point", "look_down")

LESSON_WORLDS = ("studio_paper", "room")
LESSON_ACTIONS = ("idle", "explain", "point", "look_down", "walk_to", "inspect_prop")
LESSON_SHOTS = ("wide", "closeup", "pan", "zoom_punch", "follow")

# Nunca numa história: palco neutro e palcos científicos.
_NOT_A_PLACE = ("studio_paper", "xray_dark", "split_diagram")
_CITY = ("nocturnal_alley", "dim_corridor", "street")
_REMOTE = r"\b(farol|praia|litoral|costa|mar|ilha|navio|barco|floresta|mata|montanha|deserto|cabana|fazenda|sitio|caverna|campo)\b"
_CITY_WORDS = r"\b(beco|rua|avenida|cidade|predio|apartamento|corredor|elevador|calcada|orelhao|metro)\b"
_PLACES: Tuple[Tuple[str, str], ...] = (
    ("nocturnal_alley", r"\b(beco|orelhao)\b"),
    ("street", r"\b(rua|avenida|calcada|cidade)\b"),
    ("dim_corridor", r"\b(corredor|predio|elevador|apartamento)\b"),
    ("retro_bedroom", r"\b(quarto|cama)\b"),
    ("room", r"\b(sala|casa|cozinha|escritorio|farol|cabana|porao|sotao)\b"),
)


# Gesto forte só quando a fala o justifica.
_PHONE = r"\b(telefon\w*|celular|orelhao|ligac\w*|ligou|chamada|chamando|tocou|atend\w*|linha|voz|gravacao|fone|gancho)\b"
_DOOR = r"\b(portas?|portao|entrada)\b"
_FALL = (
    r"\b(cai|caiu|caindo|queda|ajoelh\w*|joelhos?|ferid\w*|feriu|sangr\w*|machuc\w*|dor|dores|exaust\w*|cansad\w*|"
    r"desmai\w*|desab\w*|tomb\w*|escond\w*|agach\w*|abaix\w*|deitad\w*)\b"
)
_FEAR = (
    r"\b(medo|assust\w*|sustos?|panico|pavor|apavor\w*|terror\w*|ameac\w*|perigo\w*|fug\w*|corr(e|eu|er|endo)|grit\w*|socorro|"
    r"desesper\w*|arrepi\w*|espinha|estranh\w*|sussurr\w*|observad\w*|sumi\w*|desaparec\w*|surpre\w*|de repente|recu\w*|trem(e|eu|endo))\b"
)
_COMMENT = r"\bcomentari\w*|\bcomentou\b|\bcomenta\b"
_FALLING = ("kneel", "injured_crouch", "collapse", "fall")
_STARTLED = ("panic", "shock", "step_back", "run_to")


def _said(text: Any) -> str:
    plain = "".join(c for c in unicodedata.normalize("NFD", str(text or "").lower()) if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", plain).split())


def concept_icon(narration: Any) -> str:
    """Nome do ícone do assunto concreto da frase, ou vazio."""
    said = _said(narration)
    return next((icon for icon, pattern in _CONCEPTS if re.search(pattern, said)), "")


def spoken_objects(narration: Any) -> List[str]:
    """Objetos que a fala cita, na ordem em que são ditos."""
    said = _said(narration)
    found = [(m.start(), kind) for kind, pattern in _OBJECTS for m in [re.search(pattern, said)] if m]
    return [kind for _, kind in sorted(found)]


def _cue_word(narration: Any, kind: str) -> Dict[str, str]:
    pattern = dict(_OBJECTS)[kind]
    for word in str(narration or "").split():
        if re.search(pattern, _said(word)):
            return {"at_word": re.sub(r"[^\w-]+", "", word)}
    return {}


def ground_objects(stage: Dict[str, Any], narration: Any, limit: int = 4) -> Dict[str, Any]:
    """Palco bruto com os objetos citados em cena; o ator principal examina o primeiro."""
    held = {canonical_prop(a.get("prop_in_hand")) for a in stage.get("actors") or [] if isinstance(a, dict) and a.get("prop_in_hand")}
    listed = [p if isinstance(p, dict) else {"kind": p} for p in (stage.get("props") if isinstance(stage.get("props"), list) else [])]
    kinds = [canonical_prop(p.get("kind") or p.get("id")) for p in listed]
    cited = spoken_objects(narration)
    # "Relógio" com o de bolso em cena (ou dito "de bolso") é ele, nunca um segundo relógio de parede.
    if "pocket_watch" in held or "pocket_watch" in kinds or re.search(r"\brelogios?\b (?:antigos? )?de bolso", _said(narration)):
        cited = list(dict.fromkeys("pocket_watch" if k == "clock" else k for k in cited))
    cited = [k for k in cited if k not in held][:limit]
    if not cited:
        return stage
    # O citado vem primeiro: se passar do limite do palco, quem sai é o enfeite.
    props = [listed[kinds.index(k)] if k in kinds else {"kind": k} for k in cited]
    props += [p for p, kind in zip(listed, kinds) if kind not in cited]
    out = {**stage, "props": props[:limit]}

    actors = [a for a in out.get("actors") or [] if isinstance(a, dict)]
    actions = [dict(a) for a in out.get("actions") or [] if isinstance(a, dict)]
    first = cited[0]
    ids = {first, str(props[0].get("id") or first)}
    if actors and not any(a.get("target_prop") in ids or canonical_prop(a.get("target_prop")) == first for a in actions):
        lead = actors[0].get("id")
        cue = _cue_word(narration, "clock" if first == "pocket_watch" else first)
        action = {"actor": lead, "do": "inspect_prop", "target_prop": str(props[0].get("id") or first), **cue}
        spare = next((i for i, a in enumerate(actions) if a.get("actor") == lead and not a.get("target_prop") and a.get("do") in _BEFORE_INSPECT), None)
        if spare is None:
            actions.append(action)
        else:
            actions[spare] = action
        out["actions"] = actions
    return out


def story_worlds(mode: str, wanted: Any, story: Any, known: Sequence[str], science: bool = False) -> List[str]:
    """1 a 3 cenários coerentes com o gênero e o lugar da história. `wanted` é a escolha do modelo."""
    if mode == "educativo":
        return list(LESSON_WORLDS)
    said = _said(story)
    remote = bool(re.search(_REMOTE, said)) and not re.search(_CITY_WORDS, said)
    banned = set(() if science else _NOT_A_PLACE) | set(_CITY if remote else ())
    fits = lambda world: world in known and world not in banned
    picked = [w for w in dict.fromkeys(wanted if isinstance(wanted, list) else []) if fits(w)]
    if not picked:
        picked = [w for w, pattern in _PLACES if re.search(pattern, said) and fits(w)]
    if not picked:
        picked = ["room", "dark_reveal"]
    elif remote and len(picked) == 1:
        picked.append(next(w for w in ("dark_reveal", "room") if w not in picked))
    return picked[:3]


def lock_world(stage: Dict[str, Any], allowed: Sequence[str], previous: str = "") -> Dict[str, Any]:
    """Cenário fora da lista não teleporta ninguém: fica onde a cena anterior estava."""
    if not allowed or stage.get("world") in allowed:
        return stage
    return {**stage, "world": previous if previous in allowed else allowed[0]}


def is_fearful(narration: Any) -> bool:
    return bool(re.search(_FEAR, _said(narration)))


def justify_actions(stage: Dict[str, Any], narration: Any, on_call: bool = False) -> Dict[str, Any]:
    """Ação sem motivo na fala (ou sem o objeto dela) vira gesto neutro."""
    said = _said(narration)
    props = [p for p in stage.get("props") or [] if isinstance(p, dict)]
    names = {str(n) for p in props for n in (p.get("id"), p.get("kind")) if n}
    door = any(canonical_prop(p.get("kind")) == "door" for p in props)
    calling = on_call or any(canonical_prop(p.get("kind")) == "payphone" for p in props) or bool(re.search(_PHONE, said))
    actions: List[Dict[str, Any]] = []
    last: Dict[Any, str] = {}
    for action in stage.get("actions") or []:
        do, actor, aim = action.get("do"), action.get("actor"), action.get("target_prop")
        unjustified = (
            do == "answer_phone" and not calling
            or do == "open_door" and not (door and re.search(_DOOR, said))
            or do == "inspect_prop" and not (props and (not aim or aim in names))
            or do in _FALLING and not re.search(_FALL, said)
            or do in _STARTLED and not re.search(_FEAR, said)
            or do == "step_back" and last.get(actor) == "step_back"
        )
        if unjustified:
            kept = {k: v for k, v in action.items() if k not in ("target", "target_prop", "to", "to_z")}
            if do == "run_to":
                action = {**action, "do": "walk_to"}
            elif aim in names:
                action = {**kept, "do": "inspect_prop", "target_prop": aim}
            else:
                action = {**kept, "do": "look_down" if last.get(actor) == "explain" else "explain"}
        last[actor] = action.get("do")
        actions.append(action)
    return {**stage, "actions": actions}


def drop_stray_comment(stage: Dict[str, Any], narration: Any, step: str) -> Dict[str, Any]:
    """O balão de comentário é da objeção; fora dela, só quando a fala cita comentários."""
    props = stage.get("props") or []
    if step == "objecao" or re.search(_COMMENT, _said(narration)):
        return stage
    kept = [p for p in props if canonical_prop(p.get("kind") if isinstance(p, dict) else p) != "comment_card"]
    return stage if len(kept) == len(props) else {**stage, "props": kept}


def drop_unspoken_props(stage: Dict[str, Any], narration: Any) -> Dict[str, Any]:
    """Aula: enfeite que a fala não cita sai; o balão de comentário tem regra própria."""
    props = stage.get("props") or []
    kept_kinds = {"comment_card", *spoken_objects(narration)}
    kept = [p for p in props if canonical_prop(p.get("kind") if isinstance(p, dict) else p) in kept_kinds]
    return stage if len(kept) == len(props) else {**stage, "props": kept}


def comment_label(narration: Any, headline: Any = "", limit: int = 60) -> str:
    """A dúvida da cena em uma linha: a primeira pergunta da fala, senão a manchete."""
    sentences = re.findall(r"[^.!?…]+[.!?…]*", str(narration or ""))
    text = next((s.strip() for s in sentences if s.strip().endswith("?")), "") or str(headline or "").strip()
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0].rstrip(",;:")
    return f"{cut}…"


def label_comment(stage: Dict[str, Any], narration: Any, headline: Any = "") -> Dict[str, Any]:
    """Escreve a dúvida no balão e separa os lados: o apresentador à esquerda não tapa o texto à direita."""
    props = stage.get("props") or []
    label = comment_label(narration, headline)
    is_card = lambda p: isinstance(p, dict) and canonical_prop(p.get("kind")) == "comment_card"
    if not any(map(is_card, props)):
        return stage
    props = [{**p, "x": "center_right", **({} if p.get("label") or not label else {"label": label})} if is_card(p) else p for p in props]
    out = {**stage, "props": props}
    actors = stage.get("actors") or []
    if actors:
        lead = actors[0].get("id")
        out["actors"] = [{**actors[0], "start_at": "left"}, *actors[1:]]
        out["actions"] = [
            {**a, "do": "explain" if a.get("do") in ("walk_to", "run_to") else a.get("do"), **{"to": None}} if a.get("actor") == lead and (a.get("to") or a.get("do") in ("walk_to", "run_to")) else a
            for a in stage.get("actions") or []
        ]
        out["actions"] = [{k: v for k, v in a.items() if v is not None} for a in out["actions"]]
    return out


def hold_concept(stage: Dict[str, Any], narration: Any) -> Dict[str, Any]:
    """Abertura e fecho de aula: o apresentador segura o assunto que está falando."""
    concept = concept_icon(narration)
    actors = stage.get("actors") or []
    if not concept or not actors or actors[0].get("prop_in_hand") == concept:
        return stage
    return {**stage, "actors": [{**actors[0], "prop_in_hand": concept}, *actors[1:]]}


def stale_icon(icon: str, narration: Any) -> str:
    """Ícone que deveria substituir um genérico, ou um assunto que a fala não cita mais. Vazio se o atual serve."""
    wanted = concept_icon(narration)
    patterns = dict(_CONCEPTS)
    if not wanted or wanted == icon:
        return ""
    if icon in ("", "idea") or icon in patterns and not re.search(patterns[icon], _said(narration)):
        return wanted
    return ""


def present_only(stage: Dict[str, Any]) -> Dict[str, Any]:
    """Aula: gestos de apresentador e câmera limpa, sem suspense nem queda."""
    lead_moves = ("explain", "point", "look_down")
    actions: List[Dict[str, Any]] = []
    for action in stage.get("actions") or []:
        if action.get("do") not in LESSON_ACTIONS:
            previous = actions[-1]["do"] if actions else ""
            swapped = {k: v for k, v in action.items() if k not in ("to", "to_z", "target", "target_prop")}
            action = {**swapped, "do": next(d for d in lead_moves if d != previous)}
        actions.append(action)
    camera: List[Dict[str, Any]] = []
    for cue in stage.get("camera") or []:
        cue = {k: v for k, v in cue.items() if k not in ("handheld", "shake")}
        if cue.get("shot") not in LESSON_SHOTS:
            previous = camera[-1]["shot"] if camera else ""
            cue.pop("actor", None)
            cue["shot"] = next(s for s in ("closeup", "wide", "zoom_punch") if s != previous)
        camera.append(cue)
    calm = [{**a, "expression": "neutral"} if a.get("expression") in ("scared", "angry", "sad") else a for a in stage.get("actors") or []]
    return {**stage, "actors": calm, "actions": actions, "camera": camera, "vfx": []}


# Cenários que o palco não tem prontos: (chave, palavras da fala, descrição em inglês, chão, luz ambiente, névoa).
BACKDROP_SETTINGS: Tuple[Tuple[str, str, str, str, str, str], ...] = (
    ("lighthouse", r"\b(farol(?! (do carro|vermelho|verde))|ilha)\b",
     "lone lighthouse on a rocky island at night, calm sea, sweeping light beam", "#2B2A36", "#9FB2E0", "#1B2748"),
    ("ship", r"\b(barcos?|navios?|cais|naufragio)\b",
     "old ship moored at a dark harbor, water reflections, moody horizon", "#2A2C33", "#93A8C8", "#1C2A3C"),
    ("sea", r"\b(mar|oceano|praia|litoral)\b",
     "empty beach facing the open ocean at dusk, rolling waves", "#8A7558", "#D9C4B0", "#4A5878"),
    ("forest", r"\b(florestas?|bosque|(na|da|pela|uma) mata|mata (fechada|escura|densa))\b",
     "deep misty pine forest, layered trees, pale moonlight shafts", "#232B22", "#A9C4A8", "#2C3F36"),
    ("mountain", r"\b(montanhas?|serra|penhasco)\b",
     "layered mountain range with a rocky foreground ledge, low clouds", "#3A3630", "#C3CCE0", "#53617C"),
    ("desert", r"\b(deserto|dunas?)\b",
     "vast desert with layered sand dunes under a low sun", "#B98A52", "#F0D3A8", "#C8875A"),
    ("cave", r"\b(caverna|gruta)\b",
     "inside a rocky cave with stalactites and a distant bright opening", "#2A231F", "#B9A58C", "#211B1A"),
    ("hospital", r"\b(hospital|enfermaria|uti)\b",
     "empty hospital corridor with doors and cold fluorescent light", "#8E9AA0", "#D6E4E8", "#6E828C"),
    ("train", r"\b(trem|vagao|estacao de trem|ferrovia)\b",
     "night train station platform with a train and distant lamps", "#2E2C2E", "#C9B79C", "#24263A"),
)

_INDOOR_WORLDS = ("room", "retro_bedroom", "dim_corridor")
_CITY_WORLDS = ("nocturnal_alley", "street")
_NO_BACKDROP = ("studio_paper", "xray_dark", "split_diagram")
_INSIDE = r"\b(dentro|sala|quarto|cozinha|casa|porao|sotao|corredor|escritorio|portas?|portao)\b"
_HOME = r"\b(sala|quarto|cozinha|casa)\b"
_INTERIOR_SETTINGS = ("cave", "hospital", "train")


def backdrop_setting(story: Any) -> Dict[str, str]:
    """O lugar mais citado entre os que o palco não desenha sozinho, com descrição e paleta. Vazio se não houver."""
    said = _said(story)
    hits = [(len(re.findall(pattern, said)), -index, index) for index, (_, pattern, *_rest) in enumerate(BACKDROP_SETTINGS)]
    count, _, index = max(hits)
    if not count:
        return {}
    key, pattern, prompt, floor, ambient, fog = BACKDROP_SETTINGS[index]
    return {"setting": key, "pattern": pattern, "prompt": prompt, "floor_color": floor, "ambient_color": ambient, "fog_color": fog}


def wants_backdrop(world: str, narration: Any, setting: Dict[str, str]) -> bool:
    """A cena se passa no lugar da história? Cômodo fechado e cidade só trocam de fundo quando a fala leva para fora."""
    if world in _NO_BACKDROP:
        return False
    said = _said(narration)
    named = bool(setting.get("pattern")) and bool(re.search(setting["pattern"], said))
    if setting.get("setting") in _INTERIOR_SETTINGS:
        return not re.search(_HOME, said)
    if world in _INDOOR_WORLDS:
        # Lugar descrito só pelo blueprint não tem palavra para conferir: vale a ausência de cômodo na fala.
        return (named or not setting.get("pattern")) and not re.search(_INSIDE, said)
    return named if world in _CITY_WORLDS else True


# Cenário 3D: o que cada lugar da história vira no palco 3D, com as peças atrás dos atores (`[tipo, x, z, escala, giro]`).
_BIOMES = {"lighthouse": "coast_lighthouse", "ship": "ocean_boat", "sea": "ocean_boat"}
_COAST = r"\b(praia|litoral|(na|pela|da) costa)\b"
_SET_PIECES = {
    "coast_lighthouse": (("rock", -2.1, -3.0, 1.1, 0.4), ("rock", 2.3, -2.8, 0.8, 2.1), ("boat", -2.0, -6.4, 1.5, 0.5), ("rock", -4.6, -14.0, 2.4, 1.2)),
    "forest": (("rock", -1.9, -2.9, 1.0, 0.7), ("rock", 2.2, -4.2, 1.4, 2.4), ("pine_tree", -2.4, -4.8, 1.1, 0.2)),
    "ocean_boat": (("barrel", -1.8, -2.6, 1.0, 0.3), ("crate", 1.9, -2.7, 1.0, 0.6), ("boat", 4.6, -13.0, 1.0, -0.7)),
    "mountain": (("rock", -2.0, -2.8, 1.3, 0.9), ("rock", 2.3, -3.2, 0.9, 2.6), ("pine_tree", 2.9, -6.0, 0.9, 0.0)),
    "desert": (("cactus", -1.9, -4.5, 1.0, 0.3), ("cactus", 2.4, -7.0, 1.2, 2.0), ("rock", 1.8, -2.8, 0.7, 1.1), ("cactus", -3.6, -10.0, 1.4, 1.0)),
    "cave": (("rock", -2.1, -2.8, 1.5, 0.5), ("rock", 2.2, -3.1, 1.1, 2.2), ("rock", -1.2, -5.0, 0.8, 1.4)),
    "hospital": (("hospital_bed", -1.8, -2.9, 1.0, 0.0), ("hospital_bed", 1.9, -2.9, 1.0, 0.0)),
    "train": (("bench", -1.9, -2.6, 1.0, 0.0), ("barrel", 2.0, -2.7, 0.9, 0.0)),
}


def set_setting(story: Any) -> str:
    """Bioma 3D do lugar mais citado, ou vazio."""
    said = _said(story)
    key = backdrop_setting(story).get("setting") or ""
    if re.search(_COAST, said) and key in ("", "sea"):
        return "coast_lighthouse"
    return _BIOMES.get(key, key)


def set_3d_for(biome: str, story: Any) -> Dict[str, Any]:
    said = _said(story)
    night = re.search(r"\b(noite|noturn\w*|madrugada|escur\w*|lua)\b", said)
    time = "night" if night else "dusk" if re.search(r"\b(entardecer|crepusculo|por do sol)\b", said) else (
        "day" if re.search(r"\b(manha|meio dia|de dia|sol)\b", said) else "night")
    pieces = [{"id": f"{kind}_{i + 1}", "kind": kind, "x": x, "z": z, "scale": scale, "rot_y": turn}
              for i, (kind, x, z, scale, turn) in enumerate(_SET_PIECES.get(biome, ()))]
    return {"biome": biome, "time": time, "pieces": pieces}


def prepare_sets_3d(script: Dict[str, Any]) -> List[Dict[str, str]]:
    """Palco 3D: troca qualquer imagem pintada por geometria. Altera `script` e devolve o bioma de cada cena.

    Só a história troca de lugar, e cômodo em que a fala está dentro continua cômodo (mesma regra do 2D).
    """
    scenes = script.get("scenes") or []
    story = " ".join([str(script.get("title") or ""), *(str(s.get("narration") or "") for s in scenes)])
    plan = backdrop_setting(story)
    biome = set_setting(story) if (script.get("blueprint") or {}).get("mode") == "historia" else ""
    used: List[Dict[str, str]] = []
    outside = False  # a cena anterior estava do lado de fora, no farol
    for index, scene in enumerate(scenes):
        stage = (scene.get("visual_elements") or {}).get("stage")
        if not isinstance(stage, dict):
            continue
        stage.pop("backdrop", None)
        current = stage.get("set_3d")
        if isinstance(current, dict) and current.get("shell"):
            # Lugar por dados (`places.json`) já é o cenário da cena.
            outside = False
            used.append({"scene": str(scene.get("id") or f"cena_{index + 1}"), "biome": str(current.get("place") or current["shell"])})
            continue
        if not (isinstance(current, dict) and current.get("biome")):
            said = _said(scene.get("narration"))
            entered = bool(re.search(_ENTERED, said))
            # Caminho e porta do farol ainda são o lado de fora; só a fala que entra troca pelo cômodo.
            stays = biome == "coast_lighthouse" and not entered and (outside or bool(re.search(r"\bfarol\b", said)))
            if not (stays or biome and wants_backdrop(str(stage.get("world") or ""), scene.get("narration"), plan)):
                if outside and entered:
                    stage["world"] = "room"
                outside = False
                continue
            stage["set_3d"] = current = set_3d_for(biome, story)
        outside = current["biome"] == "coast_lighthouse"
        used.append({"scene": str(scene.get("id") or f"cena_{index + 1}"), "biome": current["biome"]})
    return used



# Continuidade entre cenas. As medidas repetem `remotion_studio/src/styles/stage/props.ts`.
WALL_PROPS = ("door", "control_panel", "mirror", "clock")
_WALL_Z, _LIGHTHOUSE_Z, _APPROACH_GAP, _DOOR_GAP = -3.65, -5.0, 0.65, 0.45
_FRACTIONS = {"left": 0.14, "center_left": 0.32, "center": 0.5, "center_right": 0.68, "right": 0.86}
# Onde o ator fica, em fração do palco, ao chegar à porta do farol.
_LIGHTHOUSE_SPOT = 0.66
_ENTERED = r"\b(dentro|interior|sala|quarto|cozinha|casa|porao|sotao|corredor|escritorio|escadaria|entrou|entrar|entraram|entra|entramos)\b"
# "Lembram da pergunta?" fala com o espectador: só a lembrança de alguém muda o tempo.
_NEW_TIME = r"\b(flashback|lembrou|lembrava|lembrancas?|anos? (atras|antes|depois)|dia seguinte|manha seguinte|enquanto isso)\b"
_APPROACH = r"\b(camin\w+|andou|andaram|andando|segui\w+|avanc\w+|aproxim\w+|chega\w*|chegou|correu|correram|subi\w+|rumo|em direcao|foi ate|foram ate)\b"
_ARRIVED = r"\b(chegou|chegaram|diante|porta|entrada)\b"
_OPENS = r"\b(abr[aeiu]\w*)\b.*\b(porta|portao)\b"
_SPEAKS = r"\b(disse|perguntou|respondeu|falou|sussurrou|gritou)\b"
_TOWERING = r"\b(farol|torre|montanha|penhasco)\b"
_MOVES = ("walk_to", "run_to")

# O que se vê pela porta aberta, por lugar de destino: parede, piso, luz e o objeto em destaque.
_PORTAL_LOOKS = {
    "room": ("#C98E5A", "#7A4A2A", "#FFD08A", "lamp"),
    "hall": ("#2B3150", "#171A2A", "#9FB6F0", "chair"),
    "coast_lighthouse": ("#1F3A66", "#69647A", "#CFE0FF", "crate"),
    "forest": ("#1E3A2C", "#2F4A26", "#BFE3B0", "crate"),
    "cave": ("#3A2F2A", "#2A211C", "#FFB066", "fire"),
    "hospital": ("#CFE3E8", "#8FA8B0", "#F2FFFF", "bed"),
    "outside": ("#5A78B8", "#77726A", "#FFF2CC", "crate"),
}


def _door_portal(stage: Dict[str, Any], following: Optional[Dict[str, Any]], narration: Any) -> None:
    """A porta da cena mostra, do outro lado, o lugar da cena seguinte."""
    door = next((p for p in stage.get("props") or [] if canonical_prop(p.get("kind")) == "door"), None)
    if not door:
        return
    here = (stage.get("set_3d") or {}).get("biome") or str(stage.get("world") or "")
    after = (following or {}).get("visual_elements", {}).get("stage") or {}
    biome = (after.get("set_3d") or {}).get("biome")
    place = biome or str(after.get("world") or "")
    # Quem está fora entra num cômodo aceso; quem já está num cômodo vê um corredor escuro ou o que vem depois.
    if not place or place == here:
        place = "hall" if here in _INDOOR_WORLDS else "room"
    look = place if place in _PORTAL_LOOKS else "room" if place in _INDOOR_WORLDS else "outside"
    wall, floor, light, preview = _PORTAL_LOOKS[look]
    said = _said(f"{narration} {(following or {}).get('narration') or ''}")
    if re.search(r"\bchaves?\b", said):
        preview = "key"
    elif re.search(r"\b(painel|controle|console)\b", said) or here == "coast_lighthouse":
        preview = "control_panel"
    else:
        preview = next((canonical_prop(p.get("kind")) for p in after.get("props") or [] if canonical_prop(p.get("kind")) not in (None, "", "door")), preview)
    palette = (after.get("set_3d") or {}).get("palette")
    if palette:
        # Lugar por dados: pela porta se veem a parede e o piso dele.
        wall, floor = palette["wall"], palette["floor"]
    door["portal"] = {"target_world": str(after.get("world") or "room") if place != "hall" else "dim_corridor", **({"target_biome": biome} if biome and place == biome else {}),
                      "wall_color": wall, "floor_color": floor, "light_color": light, "preview_prop": preview}


def _approach_lighthouse(stage: Dict[str, Any], narration: Any) -> None:
    """Caminho até o farol: a fala que anda leva os atores para o fundo, e a que abre a porta põe a porta lá."""
    said = _said(narration)
    actors = stage.get("actors") or []
    actions = [dict(a) for a in stage.get("actions") or []]
    if not actors:
        return
    lead = actors[0]["id"]
    if re.search(_OPENS, said) or any(a["do"] == "open_door" for a in actions):
        props = list(stage.get("props") or [])
        door = next((p for p in props if canonical_prop(p.get("kind")) == "door"), None)
        if not door:
            door = {"id": "door", "kind": "door", "x": "center_right"}
            stage["props"] = [door, *props][:4]
        opening = next((a for a in actions if a["do"] == "open_door"), None)
        if not opening:
            spare = next((i for i, a in enumerate(actions) if a["actor"] == lead and a["do"] in _BEFORE_INSPECT + _MOVES + ("inspect_prop",)), None)
            opening = {"actor": lead, "do": "open_door", "at": 0.3}
            if spare is None:
                actions.insert(0, opening)
            else:
                actions[spare] = opening
        opening["target_prop"] = door["id"]
        opening.pop("to", None)
        # Quem acompanha chega perto também: parado na metade do caminho, sairia do enquadramento.
        for actor in actors[1:2]:
            if float(actor.get("start_z") or 0) > -3.6 and not any(a["actor"] == actor["id"] and a["do"] in _MOVES for a in actions):
                actions.append({"actor": actor["id"], "do": "walk_to", "to": 0.4, "to_z": -3.6, "at": 0.2})
    elif re.search(_APPROACH, said):
        depth = -4.2 if re.search(_ARRIVED, said) else -3.0
        for order, actor in enumerate(actors[:2]):
            mine = [i for i, a in enumerate(actions) if a["actor"] == actor["id"]]
            walk = next((i for i in mine if actions[i]["do"] in _MOVES), None)
            step = {"actor": actor["id"], "do": "walk_to", "to": (0.62, 0.34)[order], "to_z": depth + 0.35 * order, "at": 0.2 + 0.25 * order, "duration_sec": 3.5}
            if walk is not None:
                actions[walk] = {**actions[walk], **{k: step[k] for k in ("to", "to_z", "duration_sec")}}
                actions[walk].pop("target_prop", None)
                continue
            spare = next((i for i in mine if actions[i]["do"] in _BEFORE_INSPECT), None)
            if spare is None:
                actions.insert(order, step)
            else:
                actions[spare] = step
    stage["actions"] = actions[:12]


def semantic_camera(stage: Dict[str, Any], narration: Any) -> List[Dict[str, Any]]:
    """Plano que a fala e a ação pedem: quem anda é acompanhado, o objeto examinado ganha close, o medo entorta o quadro."""
    actors = stage.get("actors") or []
    camera = [dict(c) for c in stage.get("camera") or []]
    if not actors:
        return camera
    said = _said(narration)
    actions = stage.get("actions") or []
    lead = actors[0]["id"]
    opening = next((a for a in actions if a["do"] == "open_door" and a.get("target_prop")), None)
    mover = next((a for a in actions if a["do"] in _MOVES + ("open_door",)), None)
    studied = next((a for a in actions if a["do"] == "inspect_prop" and a.get("target_prop")), None)
    fear = is_fearful(narration)
    if opening:
        # Por cima do ombro até a porta, com o close na maçaneta no meio; os tempos saem do gesto (`stage/door.ts`).
        third = {"shot": "third_person", "target": opening["actor"], "at": 0}
        return [third, {"shot": "detail_handle", "target": opening["target_prop"]}]
    if mover and float(mover.get("to_z") or 0) <= -1:
        return [{"shot": "third_person", "target": mover["actor"], "at": 0}, *(c for c in camera[1:] if c["shot"] == "zoom_punch")]
    if mover:
        # Travelling contínuo: sobrevivem só os cortes de susto e de conversa.
        follow = {"shot": "follow", "target": mover["actor"], "at": 0, **({"handheld": True} if fear else {})}
        return [follow, *(c for c in camera[1:] if c["shot"] in ("zoom_punch", "over_the_shoulder", "shot_reverse_shot"))]
    first = None
    if fear:
        first = {"shot": "dutch_angle", "target": lead, "handheld": True}
    elif len(actors) > 1 and re.search(_SPEAKS, said):
        first = {"shot": "over_the_shoulder", "actor": actors[1]["id"], "target": lead}
    elif re.search(_TOWERING, said):
        # Lente baixa sem fechar: o marco e o elenco inteiro cabem no quadro.
        first = {"shot": "low_angle", "target": lead, "zoom": 1.0}
    if first:
        camera = [{**first, "at": 0}, *camera[1:]]
    if studied:
        close = {"shot": "closeup", "target": studied["target_prop"], "cut": True, **{k: studied[k] for k in ("at", "at_word") if k in studied}}
        if "at" not in close and "at_word" not in close:
            close["at"] = 1.5
        camera = [*(camera[:1] or [{"shot": "wide", "at": 0}]), close, *camera[2:]]
    return camera[:6]


def _ending(stage: Dict[str, Any], narration: Any = "") -> Dict[str, Dict[str, Any]]:
    """Onde cada ator termina a cena, para onde olha e o que ainda tem na mão."""
    state = _planned_ending(stage)
    # Quem manda é o motor: a posição desenhada no último quadro.
    said = str(narration or "").split()
    duration = max(3.0, len(said) / 2.15)
    words = [(_said(w).replace(" ", ""), round(duration * i / len(said), 3)) for i, w in enumerate(said)]
    telemetry = stage_telemetry.export([{"stage": stage, "duration": round(duration, 3), "words": words}])
    for actor in (telemetry[0]["actors"] if telemetry else []):
        me = state.get(actor["id"])
        if me:
            end = actor["end"]
            me["x"], me["z"] = round(min(1.0, max(0.0, end["x"])), 3), end["z"]
            if abs(end["dir"]) > 0.5:
                me["facing"] = "right" if end["dir"] > 0 else "left"
    return state


def _spot(x: Any) -> float:
    """Posição em fração do palco."""
    if isinstance(x, (int, float)):
        return float(x)
    return _FRACTIONS.get(str(x), {"off_left": -0.16, "off_right": 1.16}.get(str(x), 0.5))


def _planned_ending(stage: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """A mesma conta sem Node, pelas regras de `stage/timeline.ts`."""
    props = {p["id"]: p for p in stage.get("props") or []}
    coast = (stage.get("set_3d") or {}).get("biome") == "coast_lighthouse"
    state = {a["id"]: {"x": a.get("start_at"), "z": a.get("start_z") or 0.0, "held": a.get("prop_in_hand")} for a in stage.get("actors") or []}
    for action in stage.get("actions") or []:
        me = state.get(action.get("actor"))
        if not me:
            continue
        do, prop = action["do"], props.get(action.get("target_prop"))
        if do == "toss_prop":
            me["held"] = None
        if prop and do in _MOVES + ("answer_phone", "inspect_prop", "open_door"):
            kind = canonical_prop(prop.get("kind"))
            if coast and kind == "door":
                me["x"], me["z"] = _LIGHTHOUSE_SPOT, _LIGHTHOUSE_Z + _DOOR_GAP
            elif kind == "door" and do == "open_door":
                # Ao lado da maçaneta, como no palco (`DOOR_STAND` em `stage/door.ts`).
                spot = _FRACTIONS.get(prop.get("x"), prop.get("x"))
                if isinstance(spot, (int, float)):
                    me["x"] = round(min(0.9, spot + 0.18), 3)
                me["z"] = round(_WALL_Z + _DOOR_GAP, 3)
            else:
                depth = _WALL_Z if kind in WALL_PROPS else float(prop.get("z") or -0.65)
                spot = _FRACTIONS.get(prop.get("x"), prop.get("x"))
                if isinstance(spot, (int, float)):
                    me["x"] = round(spot + (-0.18 if spot >= 0.5 else 0.18), 3)
                me["z"] = min(0.0, round(depth + _APPROACH_GAP, 3))
        elif do in _MOVES:
            other = state.get(action.get("target"))
            if action.get("to") is not None:
                me["x"] = action["to"]
            elif other is not None and other is not me:
                here, there = _spot(me["x"]), _spot(other["x"])
                me["x"] = round(there + (0.22 if here > there else -0.22), 3)
            elif action.get("target") is not None:
                me["x"] = action["target"]
            elif action.get("to_z") is None:
                # Sem destino o motor atravessa para o outro lado.
                me["x"] = "right" if _spot(me["x"]) < 0.5 else "left"
            me["z"] = action.get("to_z", me["z"])
        elif do == "step_back":
            here = _spot(me["x"])
            near = min((_spot(o["x"]) for o in state.values() if o is not me), key=lambda x: abs(x - here), default=0.5)
            me["x"] = action["to"] if action.get("to") is not None else round(min(0.9, max(0.1, here + (0.15 if here >= near else -0.15))), 3)
    for me in state.values():
        if str(me["x"]).startswith("off_"):
            me["x"] = me["x"][4:]
    return state


def link_continuous_scenes(script: Dict[str, Any], repairs: Optional[List[Dict[str, Any]]] = None) -> List[str]:
    """Cenas seguidas no mesmo lugar começam onde a anterior terminou. Altera `script` e devolve as cenas ligadas.

    Só para história planejada: roteiro feito à mão fica como foi escrito.
    """
    if (script.get("blueprint") or {}).get("mode") != "historia":
        return []
    linked: List[str] = []
    place, ends = "", {}
    for index, scene in enumerate(script.get("scenes") or []):
        stage = (scene.get("visual_elements") or {}).get("stage")
        if not isinstance(stage, dict) or not stage.get("actors"):
            place, ends = "", {}
            continue
        narration = scene.get("narration")
        biome = (stage.get("set_3d") or {}).get("biome")
        here = (stage.get("set_3d") or {}).get("place") or biome or str(stage.get("world") or "")
        carries = here == place and not re.search(_NEW_TIME, _said(narration))
        if carries:
            actors = []
            for actor in stage["actors"]:
                was = ends.get(actor["id"])
                if was:
                    actor = {k: v for k, v in actor.items() if k != "start_z"}
                    name = str(scene.get("id") or f"cena_{index + 1}")
                    if repairs is not None and abs(_spot(actor.get("start_at")) - _spot(was["x"])) > 0.05:
                        repairs.append({"code": "V4", "action": "R", "scene": name, "reason": f"{actor['id']} começa onde terminou a cena anterior, sem teleporte"})
                    actor["start_at"] = was["x"]
                    if was.get("facing"):
                        actor["facing"] = was["facing"]
                    if was["z"]:
                        actor["start_z"] = was["z"]
                    if was["held"] and not actor.get("prop_in_hand"):
                        actor["prop_in_hand"] = was["held"]
                actors.append(actor)
            stage["actors"] = actors
            stage["continuous"] = True
            linked.append(str(scene.get("id") or f"cena_{index + 1}"))
        if biome == "coast_lighthouse":
            _approach_lighthouse(stage, narration)
        stage["camera"] = semantic_camera(stage, narration)
        if carries and stage["camera"] and stage["camera"][0]["shot"] in ("wide", "pan"):
            # Entra já acompanhando, no enquadramento em que a cena anterior parou.
            stage["camera"][0] = {**{k: v for k, v in stage["camera"][0].items() if k != "cut"}, "shot": "follow", "target": stage["actors"][0]["id"]}
        place, ends = here, _ending(stage, narration)
    # Depois de todas as cenas prontas: cada porta mostra o lugar da cena seguinte.
    scenes = script.get("scenes") or []
    for index, scene in enumerate(scenes):
        stage = (scene.get("visual_elements") or {}).get("stage")
        if isinstance(stage, dict):
            _door_portal(stage, scenes[index + 1] if index + 1 < len(scenes) else None, scene.get("narration"))
    return linked
