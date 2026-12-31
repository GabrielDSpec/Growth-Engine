"""A imagem segue a fala: ícone e objeto literais, cenários coerentes com a história e apresentação contida em aula."""

import re
import unicodedata
from typing import Any, Dict, List, Sequence, Tuple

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
    cited = [k for k in spoken_objects(narration) if k not in held][:limit]
    if not cited:
        return stage
    listed = [p if isinstance(p, dict) else {"kind": p} for p in (stage.get("props") if isinstance(stage.get("props"), list) else [])]
    kinds = [canonical_prop(p.get("kind") or p.get("id")) for p in listed]
    # O citado vem primeiro: se passar do limite do palco, quem sai é o enfeite.
    props = [listed[kinds.index(k)] if k in kinds else {"kind": k} for k in cited]
    props += [p for p, kind in zip(listed, kinds) if kind not in cited]
    out = {**stage, "props": props[:limit]}

    actors = [a for a in out.get("actors") or [] if isinstance(a, dict)]
    actions = [dict(a) for a in out.get("actions") or [] if isinstance(a, dict)]
    first = cited[0]
    if actors and not any(canonical_prop(a.get("target_prop")) == first for a in actions):
        lead = actors[0].get("id")
        action = {"actor": lead, "do": "inspect_prop", "target_prop": first, **_cue_word(narration, first)}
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
            kept = {k: v for k, v in action.items() if k not in ("target", "target_prop", "to")}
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
            swapped = {k: v for k, v in action.items() if k not in ("to", "target", "target_prop")}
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
    for index, scene in enumerate(scenes):
        stage = (scene.get("visual_elements") or {}).get("stage")
        if not isinstance(stage, dict):
            continue
        stage.pop("backdrop", None)
        current = stage.get("set_3d")
        if not (isinstance(current, dict) and current.get("biome")):
            if not (biome and wants_backdrop(str(stage.get("world") or ""), scene.get("narration"), plan)):
                continue
            stage["set_3d"] = current = set_3d_for(biome, story)
        used.append({"scene": str(scene.get("id") or f"cena_{index + 1}"), "biome": current["biome"]})
    return used

