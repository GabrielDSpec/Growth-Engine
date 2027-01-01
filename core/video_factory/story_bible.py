"""Continuidade da história: elenco fixo (`cast_bible`) e objetos-chave (`key_props`).

O roteiro define quem existe e o que importa; a direção de cena só encena. Aqui o que o LLM dirigiu é alinhado de volta
à bíblia, sem sorteio: o mesmo personagem sai com o mesmo id, corpo e roupa em todas as cenas, e o objeto citado na fala
está no palco e é usado.
"""

import json
import logging
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from core.video_factory import entities
from core.video_factory.appearance import normalize_appearance, plain_key
from core.video_factory.cast_manager import actor_key
from core.video_factory.prop_names import canonical_prop, is_known_prop

logger = logging.getLogger(__name__)

MAX_CAST, MAX_KEY_PROPS = 4, 4
# Jeitos de o modelo chamar o mesmo personagem de uma cena para outra.
_SYNONYMS = (
    ("vigia", "guarda", "seguranca", "vigilante", "porteiro", "zelador"),
    ("reporter", "jornalista"),
    ("policial", "policia", "delegado", "detetive", "investigador"),
    ("homem", "rapaz", "senhor", "cara"),
    ("mulher", "moca", "senhora", "garota"),
)
_GENERIC = {"noturno", "noturna", "antigo", "antiga", "velho", "velha", "novo", "nova", "de", "da", "do", "o", "a", "um", "uma"}
# Vozes e presenças que a bíblia não lista não ganham corpo.
_DISEMBODIED = re.compile(r"^(voz|voice|alguem|desconhecid|misterio|chamador|interlocutor|ligacao|narrador)")
_CHILD = re.compile(r"\b(crianc|menin|garotinh|bebe|filh[oa]\b|net[oa]\b|[1-9] anos\b|1[0-2] anos\b)")
_DEFAULT_LOOKS = (
    {"build": "average", "hair_style": "short", "hair_color": "#2E2420", "top": "jacket", "top_color": "#26355E", "bottom": "trousers", "bottom_color": "#3A3A46"},
    {"build": "slim", "hair_style": "medium", "hair_color": "#5A3821", "top": "shirt", "top_color": "#7A2436", "bottom": "jeans", "bottom_color": "#3E5C8A"},
    {"build": "heavy", "hair_style": "buzz", "hair_color": "#8F9298", "top": "hoodie", "top_color": "#5E6B3A", "bottom": "trousers", "bottom_color": "#4A4D55"},
    {"build": "athletic", "hair_style": "curly", "hair_color": "#1E1B22", "top": "tshirt", "top_color": "#2A8C8C", "bottom": "jeans", "bottom_color": "#26355E"},
)

# Como a fala cita cada objeto (texto sem acento).
_MENTIONS = {
    "payphone": r"\b(orelhao|telefone|gancho|fone|ligacao|atende\w*|atendeu)\b",
    "vhs_tape": r"\b(fitas?|vhs|videocassete)\b",
    "door": r"\b(portas?|portao)\b",
    "flashlight": r"\blanterna\b",
    "letter": r"\b(carta|bilhete|envelope|nota|recado)\b",
    "photo": r"\b(foto|fotografia|retrato)\b",
    "radio": r"\bradio\b",
    "tv": r"\b(tv|televisao|televisor)\b",
    "tape_player": r"\b(gravador|toca fitas)\b",
    "suitcase": r"\b(mala|maleta)\b",
    "mirror": r"\bespelho\b",
    "bed": r"\bcama\b",
    "crate": r"\b(caixa|caixote)\b",
    "chair": r"\b(cadeira|poltrona)\b",
    "table": r"\b(mesa|balcao)\b",
    "lamp": r"\b(abajur|luminaria)\b",
}
# Cada objeto fica no mesmo lugar do palco em todas as cenas.
_SLOTS = {"payphone": "right", "door": "left", "tv": "left", "bed": "left"}
# Marcos da rua: continuam lá mesmo quando a fala não os cita.
_LANDMARKS = ("payphone",)
_OUTDOORS = ("street", "nocturnal_alley")
# Falas que só fazem sentido do lado de fora.
_OUTSIDE = r"\b(beco|rua|calcada|poste|orelhao)\b"
_PHONE_VERBS = (("answer_phone", r"\b(atend\w*|tira\w* o fone|tirou o fone|pega\w* o fone|pegou o fone|levanta\w* o fone|levantou o fone|(na|da|a) linha|voz|gravacao)"), ("listen_closely", r"\b(escut\w*|ouv\w*|voz|sussurr\w*)\b"))
_PHONE_ACTIONS = ("answer_phone", "listen_closely")
_HANG_UP = r"\b(deslig\w+|cort\w+ a ligacao|bate o fone|bateu o fone|poe o (fone|telefone) no gancho|colocou o (fone|telefone) no gancho)"
_GENERIC_ACTIONS = ("idle", "explain", "point", "look_down", "wave", "celebrate")
_WEATHER = (
    ("rain", r"\b(chuva|chove\w*|chovia|temporal)\b"),
    ("fog_wisps", r"\b(neblina|nevoa)\b"),
    ("sparks", r"\b(faisca\w*|curto circuito|fio cortado|fios cortados)\b"),
    ("smoke", r"\bfumaca\b"),
    ("fire_glow", r"\b(fogo|incendio|chamas)\b"),
    ("snow", r"\b(neve|nevava)\b"),
)

BIBLE_SYSTEM = "Você é o continuísta de um curta. Responda EXCLUSIVAMENTE com um objeto JSON válido, sem comentários."
BIBLE_SCHEMA = (
    '"cast_bible": [{"actor_id": "id_curto_sem_espaco (ex.: vigia)", "name": "Nome ou função", "role": "hero | partner | extra | short (short é só criança)", "gender": "male | female", "species": "human ou o bicho, em inglês (monkey, fox, robot...)", '
    '"appearance": {"build": "slim | average | athletic | heavy", "hair_style": "bald | short | medium | long | curly", "hair_color": "#RRGGBB", '
    '"top": "jacket | shirt | hoodie | tshirt | suit", "top_color": "#RRGGBB", "bottom_color": "#RRGGBB"}}], '
    '"key_props": ["payphone | vhs_tape | door | flashlight | letter | photo | radio | tv | chair | table"]'
)


def _spoken(text: Any) -> str:
    return plain_key(text).replace("_", " ")


def mentioned_props(narration: Any, key_props: Sequence[str]) -> List[str]:
    said = _spoken(narration)
    return [k for k in key_props if k in _MENTIONS and re.search(_MENTIONS[k], said)]


def normalize_key_props(raw: Any, story: Any = "") -> List[str]:
    """Objetos listados pelo roteiro e os que a história cita, só com ids que o palco sabe montar."""
    found: List[str] = []
    for item in raw if isinstance(raw, list) else []:
        kind = canonical_prop(item.get("kind") or item.get("id") if isinstance(item, dict) else item)
        if kind and is_known_prop(kind) and kind not in found:
            found.append(kind)
    said = _spoken(story)
    found += [k for k, pattern in _MENTIONS.items() if k not in found and re.search(pattern, said) and k in ("payphone", "vhs_tape", "door", "flashlight", "letter")]
    return found[:MAX_KEY_PROPS]


def _words(*texts: Any) -> set:
    words = {w for text in texts for w in _spoken(text).split() if w not in _GENERIC and len(w) > 2}
    for group in _SYNONYMS:
        if words & set(group):
            words |= set(group)
    return words


def normalize_cast_bible(raw: Any, story: Any = "", profiles: Sequence[Dict[str, Any]] = (), tema: Any = "") -> List[Dict[str, Any]]:
    """Personagens fixos: ficha completa, criança só quando a história fala em criança e a ficha do canal por cima.

    Objeto nunca entra no elenco; gênero, idade e ofício que o `tema` declara ficam travados no protagonista.
    """
    child_story = bool(_CHILD.search(_spoken(f"{story} {tema}")))
    bible: List[Dict[str, Any]] = []
    removed = False
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        actor_id = actor_key(item.get("actor_id") or item.get("id") or item.get("name"))
        if not actor_id or _DISEMBODIED.match(actor_id) or any(c["actor_id"] == actor_id for c in bible):
            continue
        if entities.is_thing(actor_id, story) or entities.is_thing(item.get("name"), story):
            removed = True
            continue
        name = " ".join(str(item.get("name") or actor_id).split())[:60]
        role = str(item.get("role") or "").strip().lower()
        if role == "short" and not child_story:
            role = ""
        if role not in ("hero", "partner", "extra", "short"):
            role = ("hero", "partner", "extra", "extra")[len(bible)]
        words = _words(actor_id, name)
        wanted = actor_key(item.get("cast_profile"))
        profile = next((p for p in profiles if p["actor_id"] in (wanted, actor_id) or words & _words(p["actor_id"], p.get("name"))), None)
        if profile and any(c["actor_id"] == profile["actor_id"] for c in bible):
            profile = None
        look = {**_DEFAULT_LOOKS[len(bible)], **normalize_appearance(item.get("appearance")), **((profile or {}).get("appearance") or {})}
        entry: Dict[str, Any] = {"actor_id": profile["actor_id"] if profile else actor_id, "name": name, "role": role, "appearance": look}
        entry["aliases"] = sorted(words | {actor_id})
        for key in ("species", "body_plan", "gender", "age", "profession"):
            if item.get(key):
                entry[key] = plain_key(item[key])
        if profile:
            entry["cast_profile"] = profile["actor_id"]
        bible.append(entry)
        if len(bible) == MAX_CAST:
            break
    # Os objetos que saíram podiam ser o "herói": o papel passa para quem sobrou.
    if removed and bible and not any(c["role"] == "hero" for c in bible):
        bible[0]["role"] = "hero"
    return entities.lock_theme(bible, tema)


def attach_bible(
    script: Dict[str, Any],
    draft: Any,
    llm_caller: Callable[[List[Dict[str, str]]], str],
    profiles: Sequence[Dict[str, Any]] = (),
) -> Dict[str, Any]:
    """Roteiro com `cast_bible` e `key_props`. `draft` é a resposta da etapa da história; sem elenco nela, pede só o elenco."""
    from core.video_factory.script_guard import extract_and_repair_json

    story = "\n".join(str(s.get("narration") or "") for s in script.get("scenes") or [])
    source = {k: script.get(k) or (draft or {}).get(k) for k in ("cast_bible", "key_props")}
    tema = script.get("tema") or ""
    bible = normalize_cast_bible(source["cast_bible"], story, profiles, tema)
    if not bible:
        known = f"Personagens já cadastrados no canal (reaproveite o actor_id se for o mesmo): {', '.join(p['actor_id'] for p in profiles)}.\n" if profiles else ""
        prompt = (
            f"História:\n{story}\n\n{known}Liste SOMENTE quem aparece de corpo presente (nunca vozes, telefones ou objetos como personagem) e os objetos "
            f"que a história manipula ou cita.\nRetorne {{{BIBLE_SCHEMA}}}."
        )
        try:
            answer = extract_and_repair_json(llm_caller([{"role": "system", "content": BIBLE_SYSTEM}, {"role": "user", "content": prompt}]))
        except (ValueError, RuntimeError, OSError) as exc:
            logger.warning("Elenco fixo da história não veio: %s", exc)
            answer = {}
        if isinstance(answer, dict):
            bible = normalize_cast_bible(answer.get("cast_bible"), story, profiles, tema)
            source["key_props"] = source["key_props"] or answer.get("key_props")
    out = dict(script)
    if bible:
        out["cast_bible"] = bible
    keys = normalize_key_props(source["key_props"], story)
    if keys:
        out["key_props"] = keys
    return out


def hung_up(narration: Any) -> bool:
    return bool(re.search(_HANG_UP, _spoken(narration)))


def bible_prompt(bible: Sequence[Dict[str, Any]], key_props: Sequence[str]) -> str:
    """Trecho do pedido de direção que trava elenco e objetos."""
    text = ""
    if bible:
        cast = "; ".join(f"id `{c['actor_id']}` ({c['name']}, role `{c['role']}`)" for c in bible)
        text += f"ELENCO FIXO da história: {cast}. Use SOMENTE esses `id`, sem trocar `role` nem criar outra pessoa; vozes não são atores.\n"
    if key_props:
        text += (
            f"OBJETOS DA HISTÓRIA: {', '.join(f'`{k}`' for k in key_props)}. Quando a fala citar um deles, coloque-o em `stage.props` e use `target_prop` com "
            "`answer_phone`, `listen_closely`, `inspect_prop`, `open_door`, `step_back`, `kneel`, `injured_crouch` ou `collapse`, e um `vfx` que combine.\n"
        )
    if text:
        text += "Enquanto a fala não disser que a pessoa saiu dali, mantenha o mesmo `world` da cena anterior.\n"
    return f"{text}\n" if text else ""


def _lock_cast(stage: Dict[str, Any], bible: Sequence[Dict[str, Any]], narration: str, losses: List[str]) -> Dict[str, Any]:
    said = set(_spoken(narration).split())
    by_id = {c["actor_id"]: c for c in bible}
    renamed: Dict[str, str] = {}
    actors: List[Dict[str, Any]] = []
    unknown: List[Dict[str, Any]] = []

    def dress(actor: Dict[str, Any], entry: Dict[str, Any]) -> Dict[str, Any]:
        kept = {k: v for k, v in actor.items() if k not in ("scale", "color", "shirt_color", "appearance", "cast_profile", "hidden")}
        species = {"species": entry["species"]} if entry.get("species") not in (None, "", "human") else {}
        species.update({k: entry[k] for k in ("body_plan", "age", "profession") if entry.get(k)})
        return {**kept, **species, "id": entry["actor_id"], "role": entry["role"], "appearance": dict(entry["appearance"]), "shirt_color": entry["appearance"].get("top_color", "")}

    def take(actor: Dict[str, Any], entry: Dict[str, Any]) -> None:
        renamed[str(actor.get("id") or "").strip().lower()] = entry["actor_id"]
        if not any(a["id"] == entry["actor_id"] for a in actors):
            actors.append(dress(actor, entry))

    listed = [a for a in stage.get("actors") or [] if isinstance(a, dict)]
    # Objeto escalado como ator vira peça de cena: não herda o corpo do protagonista nem age.
    things = [a for a in listed if actor_key(a.get("id")) not in by_id and entities.is_thing(a.get("id"), narration)]
    listed = [a for a in listed if a not in things]
    gone = {str(a.get("id") or "").strip().lower() for a in things}
    if things:
        props = stage.get("props") if isinstance(stage.get("props"), list) else []
        stage = {**stage, "props": [*props, *(str(a.get("id")) for a in things)], "actions": [
            a for a in stage.get("actions") or [] if not (isinstance(a, dict) and str(a.get("actor") or "").strip().lower() in gone)]}
    for actor in listed:
        key = actor_key(actor.get("id"))
        words = _words(key)
        entry = by_id.get(key) or next((c for c in bible if words & set(c.get("aliases") or [c["actor_id"]])), None)
        if entry:
            take(actor, entry)
        else:
            unknown.append(actor)
    for actor in unknown:
        name = str(actor.get("id") or "")
        key = actor_key(name)
        free = [c for c in bible if c["actor_id"] not in renamed.values()]
        if len(bible) == 1 and free and not _DISEMBODIED.match(key):
            take(actor, free[0])
        elif not _DISEMBODIED.match(key) and _words(key) & said:
            # Figurante que a fala cita: entra, mas nunca vira criança por sorteio.
            role = "extra" if str(actor.get("role") or "") != "short" or _CHILD.search(_spoken(narration)) is None else "short"
            actors.append({**actor, "role": role, **({} if role == "short" else {"scale": None})})
        else:
            renamed[name.strip().lower()] = ""
            losses.append(f"personagem fora do elenco: {name}")
    if not actors and bible:
        actors = [dress({"start_at": "center"}, bible[0])]
    lead = actors[0]["id"] if actors else ""

    def ref(value: Any) -> Any:
        key = str(value or "").strip().lower()
        return renamed.get(key, value) if key else value

    out = {**stage, "actors": actors}
    for part, fields in (("actions", ("actor", "target", "to")), ("camera", ("actor", "target", "target_actor")), ("fx", ("anchor",))):
        items = []
        for item in stage.get(part) or []:
            if not isinstance(item, dict):
                continue
            item = dict(item)
            for field in fields:
                if field in item:
                    item[field] = ref(item[field])
                    if item[field] == "":
                        del item[field]
            if part == "actions" and not item.get("actor"):
                item["actor"] = lead
            items.append(item)
        out[part] = items
    return out


def _trigger(narration: str, pattern: str) -> Dict[str, Any]:
    """`at_word` com a palavra dita que disparou a ação."""
    for word in str(narration or "").split():
        if re.search(pattern, _spoken(word)):
            return {"at_word": re.sub(r"[^\w-]+", "", word)}
    return {}


def _one_call(actions: List[Dict[str, Any]], lead: Any, on_call: bool) -> List[Dict[str, Any]]:
    """Uma ligação por cena: atende uma vez, escuta uma vez e não larga o fone para andar ou examinar o aparelho."""
    mine = [a for a in actions if a.get("actor") == lead]
    if on_call:
        first = next((a for a in mine if a.get("do") in _PHONE_ACTIONS), None)
        if first:
            # Quem já estava na linha começa a cena com o fone na mão.
            actions = [{**first, "do": "answer_phone"}, *(a for a in actions if a is not first)]
    kept: List[Dict[str, Any]] = []
    done: set = set()
    for action in actions:
        do = action.get("do")
        if action.get("actor") == lead:
            if do in done or "answer_phone" in done and do in ("walk_to", "run_to", "inspect_prop"):
                continue
            if do in _PHONE_ACTIONS:
                done.add(do)
        kept.append(action)
    return kept


def _place_key_props(stage: Dict[str, Any], key_props: Sequence[str], narration: str, on_call: bool = False, home: str = "") -> Dict[str, Any]:
    cited = mentioned_props(narration, key_props)
    calling = "payphone" in key_props and any(isinstance(a, dict) and a.get("do") in _PHONE_ACTIONS for a in stage.get("actions") or [])
    if calling and "payphone" not in cited:
        cited = ["payphone", *cited]
    # O orelhão é da rua: a ligação não muda de lugar no meio.
    if ("payphone" in cited or re.search(_OUTSIDE, _spoken(narration))) and str(stage.get("world") or "") not in _OUTDOORS:
        stage = {**stage, "world": "nocturnal_alley"}
    # O orelhão não muda de endereço: vale o lugar onde ele apareceu primeiro.
    if home and "payphone" in key_props and ("payphone" in cited or str(stage.get("world") or "") in _OUTDOORS):
        stage = {**stage, "world": home}
    outdoors = str(stage.get("world") or "") in _OUTDOORS
    wanted = cited + [k for k in key_props if k in _LANDMARKS and outdoors and k not in cited]
    listed = [p if isinstance(p, dict) else {"kind": p} for p in (stage.get("props") if isinstance(stage.get("props"), list) else [])]
    kinds = [canonical_prop(p.get("kind") or p.get("id")) for p in listed]
    fixed = [{**(listed[kinds.index(k)] if k in kinds else {}), "kind": k, "x": _SLOTS.get(k, "center_right")} for k in wanted]
    props = fixed + [p for p, kind in zip(listed, kinds) if kind not in wanted]
    out = {**stage, **({"props": props} if props else {})}

    actors = out.get("actors") or []
    actions = [dict(a) for a in out.get("actions") or [] if isinstance(a, dict)]
    if not actors:
        return out
    lead = actors[0].get("id")
    said = _spoken(narration)
    for kind in cited:
        names = {kind, *(str(p.get("id")) for p in props if canonical_prop(p.get("kind")) == kind and p.get("id"))}
        aimed = [a for a in actions if a.get("target_prop") in names or canonical_prop(a.get("target_prop")) == kind]
        if kind == "payphone":
            verbs = [(do, pattern) for do, pattern in _PHONE_VERBS if re.search(pattern, said)] or ([] if calling else [("inspect_prop", _MENTIONS[kind])])
            if re.search(_HANG_UP, said):
                verbs = []
        elif kind == "door" and re.search(r"\babr\w+", said):
            verbs = [("open_door", r"\babr\w+")]
        else:
            verbs = [("inspect_prop", _MENTIONS[kind])]
        for do, pattern in verbs:
            if any(a.get("do") == do for a in aimed):
                continue
            action = {"actor": lead, "do": do, "target_prop": kind, **_trigger(narration, pattern)}
            spare = next((i for i, a in enumerate(actions) if a.get("actor") == lead and a.get("do") in _GENERIC_ACTIONS), None)
            if spare is None:
                actions.append(action)
            else:
                actions[spare] = action
            aimed.append(action)
    slots = {p["x"]: p["kind"] for p in fixed}
    for action in actions:
        # Andar até o lugar onde o objeto está é parar ao lado dele, não em cima.
        if action.get("do") in ("walk_to", "run_to") and action.get("to") in slots:
            action["target_prop"] = slots[action.pop("to")]
    if "payphone" in wanted:
        actions = _one_call(actions, lead, on_call)
        if re.search(_HANG_UP, said):
            # Desligar acontece no aparelho, antes da reação.
            actions = [a for a in actions if not (a.get("actor") == lead and a.get("do") in (*_PHONE_ACTIONS, "inspect_prop"))]
            actions.insert(0, {"actor": lead, "do": "inspect_prop", "target_prop": "payphone", "duration_sec": 1.2, **_trigger(narration, _HANG_UP)})
        if on_call and any(a.get("actor") == lead and a.get("do") in ("answer_phone", "inspect_prop") for a in actions):
            out["actors"] = [{**actors[0], "start_at": "center_right"}, *actors[1:]]
    out["actions"] = actions
    return out


def enforce_continuity(
    raw: Any,
    narration: Any,
    bible: Sequence[Dict[str, Any]] = (),
    key_props: Sequence[str] = (),
    losses: Optional[List[str]] = None,
    on_call: bool = False,
    home: str = "",
) -> Tuple[Dict[str, Any], List[str]]:
    """Palco bruto do LLM alinhado à bíblia, e o que precisou ser ajustado."""
    dropped = losses if losses is not None else []
    stage = json.loads(json.dumps(raw)) if isinstance(raw, dict) else {}
    if bible:
        stage = _lock_cast(stage, bible, str(narration or ""), dropped)
    if key_props:
        stage = _place_key_props(stage, key_props, str(narration or ""), on_call, home)
    if stage and not stage.get("vfx"):
        said = _spoken(narration)
        weather = [kind for kind, pattern in _WEATHER if re.search(pattern, said)]
        if weather:
            stage["vfx"] = weather[:3]
    return stage, dropped
