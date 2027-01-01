"""Manifesto semântico por cena: quem, onde, que objetos e que sons a fala realmente traz.

Todo item carrega `evidence`, um trecho literal da fala da cena ou do blueprint; sem ele o item é descartado, venha do
LLM ou do léxico. O léxico em português roda sempre: cobre o roteiro sem LLM e o que o LLM esquecer.
"""

import hashlib
import json
import logging
import re
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from core.video_factory.prop_names import canonical_prop, is_known_prop

logger = logging.getLogger(__name__)

SOCKETS = ("hand", "table", "wall", "floor")

# Substantivos comuns (texto sem acento) → id em inglês. Os de laboratório vêm antes dos genéricos.
_OBJECTS: Tuple[Tuple[str, str], ...] = (
    ("test_tube", r"\btubos? de ensaio\b"),
    ("lab_notebook", r"\b(cadern(?:o|os|eta|etas)(?: de (?:laboratorio|anotacoes|campo))?|blocos? de (?:notas|anotacoes)|lab notebook)\b"),
    ("petri_dish", r"\bplacas? de petri\b"),
    ("microscope", r"\bmicroscopios?\b"),
    ("compass", r"\bbussolas?\b"),
    ("magnifying_glass", r"\blupas?\b"),
    ("flask", r"\b(frascos?|erlenmeyer|balao volumetrico)\b"),
    ("syringe", r"\bseringas?\b"),
    ("clipboard", r"\bpranchetas?\b"),
    ("pencil", r"\blapis\b"),
    ("pen", r"\bcanetas?\b"),
    ("laptop", r"\b(laptops?|computador(?:es)? porta(?:til|teis))\b"),
    ("computer", r"\bcomputador(?:es)?\b(?! porta)"),
    ("diary", r"\bdiarios?\b(?! oficial)"),
    ("book", r"\blivros?\b"),
    ("key", r"(?<!palavra )\bchaves?\b"),
    ("letter", r"\b(cartas?|bilhetes?|envelopes?|documentos?)\b"),
    ("photo", r"\b(fotos?|fotografias?|retratos?)\b"),
    ("flashlight", r"\blanternas?\b"),
    ("candle", r"\bvelas?\b"),
    ("lantern", r"\b(lampiao|candeeiro)\b"),
    ("knife", r"\b(facas?|punhal)\b"),
    ("map", r"\bmapas?\b"),
    ("bottle", r"\bgarrafas?\b"),
    ("vhs_tape", r"\bfitas?\b"),
    ("suitcase", r"\b(malas?|maletas?)\b"),
    ("crate", r"\b(caixas?|caixotes?)\b"),
    ("door", r"\b(portas?|portao)\b"),
    ("mirror", r"\bespelhos?\b"),
    ("clock", r"\brelogios?\b"),
    ("control_panel", r"\bpainel\b"),
    ("payphone", r"\borelhao\b"),
    ("radio", r"\bradio\b"),
    ("tv", r"\b(televisao|televisor|tv)\b"),
    ("table", r"\b(mesas?|bancadas?|balcao)\b"),
    ("chair", r"\b(cadeiras?|poltronas?)\b"),
    ("bed", r"\bcamas?\b"),
    ("lamp", r"\b(abajur|luminarias?|lampadas?)\b"),
)
# Peças que ninguém pega: ficam no chão ou na parede, qualquer que seja o verbo.
_FURNITURE = ("door", "table", "chair", "bed", "payphone", "tv", "control_panel", "mirror", "clock", "lamp")
_WALL = ("door", "control_panel", "mirror", "clock")

# Verbos de manuseio do roteiro, em texto sem acento.
HOLD_VERBS = (
    r"\b(peg(?:a|am|ou|aram|ando|ava|ar)|segur(?:a|am|ou|aram|ando|ava|ar)|toc(?:a|am|ou|aram|ando|ar)"
    r"|examin(?:a|am|ou|aram|ando|ava|ar))\b"
)
WRITE_VERBS = r"\b(anot(?:a|am|ou|aram|ando|ava|ar)|escrev(?:e|em|eu|eram|endo|ia|er))\b"
# O mesmo verbo sem ninguém pegando nada: expressões feitas, telefone tocando e convite ao espectador.
_IDIOMS = re.compile(
    r"\bpeg\w+ (fogo|no sono|de surpresa|carona|onibus|o (onibus|aviao|trem|caminho))\b"
    r"|\btoc(a|ou|ando|ava) (o |a )?(telefone|celular|sino|campainha|alarme|musica|radio|coracao)\b"
    r"|\b(telefone|celular|sino|campainha|alarme|musica|radio|coracao|orelhao)\b[^.!?]{0,20}\btoc\w+"
    r"|\bsegur\w+ (a (respiracao|barra|onda)|o (folego|choro))\b"
    r"|\b(anota|escreve)\w* (ai|aqui)\b"
)
# Complementos que não são objeto de mão: corpo, ambiente e abstrações.
# Pedido ao espectador não põe nada na mão de ninguém.
_TO_VIEWER = r"\bcomentari\w*|\bcomenta\b"
_NOT_A_THING = frozenset(
    "mao maos braco rosto cabeca corpo ombro peito pele olho olhos boca dedo dedos parede chao piso vidro teto agua terra ar "
    "fogo vida morte assunto fundo ponto tempo verdade historia ideia atencao coragem vez nada tudo isso aquilo ele ela "
    "eles elas voce alguem ninguem dia hora coisa coisas mundo fim comeco jeito lado limite resposta pergunta".split()
)
_DIRECT_OBJECT = re.compile(r"^\s+(?:o|a|os|as|um|uma|uns|umas|seu|sua|esse|essa|este|esta|aquele|aquela)\s+([a-z]{3,})")

_ANIMALS: Tuple[Tuple[str, str, str], ...] = (
    ("monkey", "biped_animal", r"\b(macac[oa]s?|chimpanze\w*|gorilas?)\b"),
    ("dog", "quadruped", r"\b(cachorr[oa]s?|caes|cao|cadelas?)\b"),
    ("cat", "quadruped", r"\bgat[oa]s?\b"),
    ("rat", "quadruped", r"\b(ratos?|camundongos?)\b"),
    ("horse", "quadruped", r"\b(cavalos?|eguas?)\b"),
    ("elephant", "quadruped", r"\belefantes?\b"),
    ("bird", "bird", r"\b(passaros?|aves?|pombos?|corvos?|papagaios?)\b"),
    ("insect", "other", r"\b(abelhas?|formigas?|moscas?|mosquitos?)\b"),
    ("sea_animal", "other", r"\b(polvos?|golfinhos?|baleias?|tubaroes|tubarao|peixes?)\b"),
)
_WARDROBE = (
    ("lab_coat", r"\bjaleco\b"), ("glasses", r"\boculos\b"), ("gloves", r"\bluvas?\b"), ("hat", r"\bchapeu\b"),
    ("helmet", r"\bcapacete\b"), ("apron", r"\bavental\b"), ("uniform", r"\b(uniforme|farda)\b"), ("mask", r"\bmascara\b"),
    ("backpack", r"\bmochila\b"), ("suit", r"\bterno\b"), ("dress", r"\bvestido\b"),
)
_TRAITS = (("bearded", r"\bbarb(a|udo)\b"), ("bald", r"\bcarec[ao]\b"), ("red_hair", r"\bruiv[oa]\b"), ("blond", r"\bloir[oa]\b"), ("tall", r"\bmuito alt[oa]\b"))
_PLACES = (
    ("laboratory", "interior", r"\blaboratorio\b"), ("library", "interior", r"\bbiblioteca\b"), ("office", "interior", r"\bescritorio\b"),
    ("hospital", "interior", r"\bhospital\b"), ("bedroom", "interior", r"\bquarto\b"), ("kitchen", "interior", r"\bcozinha\b"),
    ("room", "interior", r"\bsala\b"), ("cave", "interior", r"\bcaverna\b"), ("corridor", "interior", r"\bcorredor\b"),
    ("lighthouse", "exterior", r"\bfarol\b"), ("forest", "exterior", r"\b(floresta|mata|selva)\b"), ("beach", "exterior", r"\bpraia\b"),
    ("desert", "exterior", r"\bdeserto\b"), ("street", "exterior", r"\b(rua|avenida|calcada|beco)\b"), ("mountain", "exterior", r"\bmontanha\b"),
)
_ANCHORS = (("table", r"\b(mesa|bancada|balcao)\b"), ("window", r"\bjanela\b"), ("door", r"\b(porta|portao)\b"), ("shelf", r"\b(estante|prateleira)\b"))
_SOUNDS = (
    ("phone_ring", r"\b(telefone|orelhao|celular)\b[^.!?]{0,20}\btoc\w+|\btoc\w+ o (telefone|celular)\b"),
    ("door_creak", r"\brang(e|eu|endo|ia)\b"), ("thunder", r"\btrov(ao|oes)\b"), ("rain", r"\b(chuva|chove\w*)\b"),
    ("footsteps", r"\bpassos\b"), ("scream", r"\b(grito|gritou|grita)\b"), ("bark", r"\b(latiu|late|latido)\b"),
    ("explosion", r"\bexplo(sao|diu)\b"), ("knock", r"\b(batidas?|bateu na porta)\b"),
)


def fold(text: Any) -> str:
    """Minúsculas sem acento, com o mesmo comprimento palavra a palavra."""
    return "".join(c for c in unicodedata.normalize("NFD", str(text or "").lower()) if unicodedata.category(c) != "Mn")


def _literal(text: Any) -> str:
    return " ".join(str(text or "").split()).casefold()


def sentences(text: Any) -> List[str]:
    from core.video_factory.logic_gate import split_sentences

    return [s for s in split_sentences(text) if s.strip()]


def has_evidence(evidence: Any, *sources: Any) -> bool:
    """O trecho existe, letra por letra (sem contar caixa e espaços), em alguma das fontes."""
    wanted = _literal(evidence)
    return len(wanted) >= 3 and any(wanted in _literal(source) for source in sources)


def handled_verb(sentence: str) -> str:
    """`write`, `hold` ou vazio: o que a frase manda a mão fazer."""
    said = _IDIOMS.sub(" ", fold(sentence))
    if re.search(_TO_VIEWER, said):
        return ""
    if re.search(WRITE_VERBS, said):
        return "write"
    return "hold" if re.search(HOLD_VERBS, said) else ""


def unknown_object(sentence: str) -> str:
    """Complemento direto de um verbo de manuseio que o léxico não conhece e que não é corpo, ambiente ou abstração."""
    said = _IDIOMS.sub(" ", fold(sentence))
    if re.search(_TO_VIEWER, said):
        return ""
    for match in re.finditer(HOLD_VERBS, said):
        found = _DIRECT_OBJECT.match(said[match.end():])
        if found and found.group(1) not in _NOT_A_THING:
            return found.group(1)
    return ""


def objects_in(sentence: str) -> List[str]:
    """Objetos citados na frase, na ordem em que são ditos."""
    said = fold(sentence)
    found = [(m.start(), kind) for kind, pattern in _OBJECTS for m in [re.search(pattern, said)] if m]
    return [kind for _, kind in sorted(found)]


def _name_pt(sentence: str, kind: str) -> str:
    pattern = dict(_OBJECTS).get(kind)
    match = pattern and re.search(pattern, fold(sentence))
    if not match:
        return kind
    plain = " ".join(str(sentence).split())
    folded = fold(plain)
    match = re.search(pattern, folded)
    return plain[match.start():match.end()] if match and len(folded) == len(plain) else kind


def _socket_for(kind: str, verb: str, sentence: str) -> str:
    if kind in _WALL:
        return "wall"
    if kind in _FURNITURE:
        return "floor"
    said = fold(sentence)
    if verb == "write" and kind in ("pen", "pencil"):
        return "hand"
    if verb == "write" or re.search(r"\b(sobre|na|em cima da) (mesa|bancada|balcao)\b", said):
        return "table"
    return "hand" if verb == "hold" else "table"


def scene_props(narration: Any) -> List[Dict[str, str]]:
    """Objetos de cada frase, com o encaixe que o verbo pede. Escrever sem dizer onde pede um caderno."""
    out: List[Dict[str, str]] = []
    for sentence in sentences(narration):
        verb = handled_verb(sentence)
        kinds = objects_in(sentence)
        if verb == "write" and not set(kinds) & {"lab_notebook", "diary", "book", "letter", "clipboard"}:
            kinds.append("lab_notebook")
        for kind in kinds:
            # Em "anota no caderno enquanto segura o tubo", o verbo de escrever é só do papel.
            mine = verb
            if verb == "write" and kind not in ("lab_notebook", "diary", "book", "letter", "clipboard", "pen", "pencil"):
                mine = "hold" if re.search(HOLD_VERBS, _IDIOMS.sub(" ", fold(sentence))) else ""
            # Móvel não se pega: "sobre a bancada" é o apoio do caderno, não mais um objeto a manusear.
            if kind in _FURNITURE:
                mine = ""
            item = {
                "name_pt": _name_pt(sentence, kind), "name_en": kind, "socket": _socket_for(kind, mine, sentence),
                "action": mine, "evidence": " ".join(sentence.split()),
            }
            known = next((i for i, p in enumerate(out) if p["name_en"] == kind), None)
            if known is None:
                out.append(item)
            elif item["action"] and not out[known]["action"]:
                out[known] = item
    return out


def _first_sentence(narration: Any, pattern: str) -> str:
    return next((" ".join(s.split()) for s in sentences(narration) if re.search(pattern, fold(s))), "")


def _cast(narration: str, bible: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    cast: List[Dict[str, Any]] = []

    def add(actor_id: str, species: str, body: str, evidence: str) -> None:
        said = fold(evidence)
        gender = "female" if re.search(r"\b(ela|mulher|moca|menina|a (pesquisadora|cientista|doutora|professora))\b", said) else (
            "male" if re.search(r"\b(ele|homem|rapaz|menino|o (pesquisador|cientista|doutor|professor))\b", said) else "")
        age = "child" if re.search(r"\b(crianca|menin[oa]|bebe)\b", said) else "elderly" if re.search(r"\bidos[oa]\b", said) else ""
        cast.append({
            "id": actor_id, "species": species, "body_plan": body, "gender": gender, "age": age,
            "traits": [t for t, p in _TRAITS if re.search(p, said)], "wardrobe": [w for w, p in _WARDROBE if re.search(p, said)], "evidence": evidence,
        })

    for species, body, pattern in _ANIMALS:
        evidence = _first_sentence(narration, pattern)
        if evidence:
            add(species, species, body, evidence)
    for member in bible:
        words = [w for w in (fold(a) for a in [member.get("actor_id"), *(member.get("aliases") or [])] if a) if len(w) > 2]
        evidence = next((" ".join(s.split()) for s in sentences(narration) if any(re.search(rf"\b{re.escape(w)}\b", fold(s)) for w in words)), "")
        animal = any(re.search(p, " ".join(words)) for _, _, p in _ANIMALS)
        if evidence and not animal:
            add(str(member.get("actor_id")), "human", "biped_human", evidence)
    return cast


def deterministic_scene(narration: Any, bible: Sequence[Dict[str, Any]] = ()) -> Dict[str, Any]:
    text = str(narration or "")
    place: Dict[str, Any] = {}
    for name, shell, pattern in _PLACES:
        evidence = _first_sentence(text, pattern)
        if evidence:
            said = fold(text)
            light = "night" if re.search(r"\b(noite|madrugada|escur\w+)\b", said) else "day" if re.search(r"\b(manha|tarde|sol)\b", said) else ""
            place = {"name": name, "shell": shell, "light": light, "anchors": [a for a, p in _ANCHORS if re.search(p, said)], "evidence": evidence}
            break
    sounds = []
    for name, pattern in _SOUNDS:
        evidence = _first_sentence(text, pattern)
        if evidence:
            word = next((w for w in evidence.split() if re.search(pattern, fold(w))), evidence.split()[-1])
            sounds.append({"name": name, "trigger_word": re.sub(r"[^\w-]+", "", word), "evidence": evidence})
    return {"cast": _cast(text, bible), "place": place, "props": scene_props(text), "sounds": sounds}


def _trusted(raw: Any, sources: Sequence[Any]) -> Dict[str, Any]:
    """Resposta do LLM só com o que a fala ou o blueprint sustentam."""
    raw = raw if isinstance(raw, dict) else {}

    def keep(items: Any) -> List[Dict[str, Any]]:
        return [dict(i) for i in items if isinstance(i, dict) and has_evidence(i.get("evidence"), *sources)] if isinstance(items, list) else []

    props = []
    for item in keep(raw.get("props")):
        kind = canonical_prop(item.get("name_en") or item.get("name_pt"))
        spoken = fold(item.get("name_pt"))
        # O nome do objeto também tem de estar no trecho: evidência real não avaliza objeto inventado.
        if not kind or not (spoken and spoken in fold(item.get("evidence")) or kind in objects_in(str(item.get("evidence")))):
            continue
        socket = item.get("socket") if item.get("socket") in SOCKETS else _socket_for(kind, handled_verb(str(item.get("evidence"))), str(item.get("evidence")))
        props.append({"name_pt": item.get("name_pt") or kind, "name_en": kind, "socket": socket, "action": str(item.get("action") or ""), "evidence": item["evidence"]})
    place = raw.get("place")
    return {
        "cast": [c for c in keep(raw.get("cast")) if c.get("id")],
        "place": dict(place) if isinstance(place, dict) and has_evidence(place.get("evidence"), *sources) else {},
        "props": props,
        "sounds": [s for s in keep(raw.get("sounds")) if s.get("name")],
    }


def _merge(llm: Dict[str, Any], lexicon: Dict[str, Any]) -> Dict[str, Any]:
    """O LLM descreve melhor; o léxico repõe o que ele esqueceu e manda no nome em inglês e no encaixe de manuseio."""
    out = {key: list(llm.get(key) or []) for key in ("cast", "props", "sounds")}
    out["place"] = llm.get("place") or lexicon["place"]
    for key, field in (("cast", "species"), ("sounds", "name")):
        have = {str(i.get(field)) for i in out[key]}
        out[key] += [i for i in lexicon[key] if str(i.get(field)) not in have]
    for item in lexicon["props"]:
        known = next((i for i, p in enumerate(out["props"]) if p["name_en"] == item["name_en"]), None)
        if known is None:
            out["props"].append(item)
        elif item["action"]:
            out["props"][known] = item
    return out


_SYSTEM = "Você extrai fatos visuais de um roteiro. Responda EXCLUSIVAMENTE com um objeto JSON válido."
_SCHEMA = (
    '{"scenes": [{"id": "...", "cast": [{"id": "", "species": "", "body_plan": "", "gender": "", "age": "", "traits": [], "wardrobe": [], "evidence": ""}], '
    '"place": {"name": "", "shell": "interior | exterior", "light": "", "anchors": [], "evidence": ""}, '
    '"props": [{"name_pt": "", "name_en": "", "socket": "hand | table | wall | floor", "action": "", "evidence": ""}], '
    '"sounds": [{"name": "", "trigger_word": "", "evidence": ""}]}]}'
)


def build_manifest(script: Dict[str, Any], llm_caller: Optional[Callable[[List[Dict[str, str]]], str]] = None) -> List[Dict[str, Any]]:
    """`[{scene, cast, place, props, sounds}]`, uma entrada por cena. Sem LLM, ou com ele fora do ar, vale o léxico."""
    scenes = [s for s in script.get("scenes") or [] if isinstance(s, dict)]
    blueprint = json.dumps(script.get("blueprint") or {}, ensure_ascii=False)
    bible = script.get("cast_bible") or []
    answers: Dict[str, Any] = {}
    if llm_caller and scenes:
        from core.video_factory.script_guard import extract_and_repair_json

        told = "\n".join(f"{s.get('id')}: {s.get('narration')}" for s in scenes)
        prompt = f"Roteiro por cena:\n{told}\n\nEm `evidence`, copie o trecho literal da fala. Não invente nada. Formato: {_SCHEMA}"
        try:
            reply = extract_and_repair_json(llm_caller([{"role": "system", "content": _SYSTEM}, {"role": "user", "content": prompt}]))
            answers = {str(s.get("id")): s for s in (reply.get("scenes") or []) if isinstance(s, dict)}
        except Exception as exc:  # o manifesto nunca derruba o roteiro
            logger.warning("Manifesto semântico sem LLM: %s", exc)
    out = []
    for index, scene in enumerate(scenes):
        name = str(scene.get("id") or f"cena_{index + 1}")
        narration = str(scene.get("narration") or "")
        lexicon = deterministic_scene(narration, bible)
        found = _merge(_trusted(answers.get(name), (narration, blueprint)), lexicon) if name in answers else lexicon
        out.append({"scene": name, "text_hash": _hash(narration), **found})
    return out


def _hash(narration: Any) -> str:
    return hashlib.sha256(_literal(narration).encode("utf-8")).hexdigest()[:16]


def is_current(script: Dict[str, Any]) -> bool:
    """O manifesto gravado ainda descreve as falas do roteiro (edição ou regeneração o invalida)."""
    saved = [m.get("text_hash") for m in script.get("semantic_manifest") or [] if isinstance(m, dict)]
    return bool(saved) and saved == [_hash(s.get("narration")) for s in script.get("scenes") or [] if isinstance(s, dict)]


def recoverable(word: str) -> str:
    """Id de um complemento fora do léxico que o estúdio ainda sabe desenhar."""
    kind = canonical_prop(word)
    return kind if is_known_prop(kind) else ""
