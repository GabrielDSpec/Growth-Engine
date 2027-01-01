"""O que é cada nome da história: objeto (nunca vira gente), bicho (nunca vira gente) ou pessoa com gênero, idade e ofício.

Só léxico e regra, sem LLM. O que não está aqui é classificado por `on_demand.py`, com cache. Bicho de corpo sem rig
(ave, polvo, peixe, inseto, réptil) fica nas linhas de `species.json`; `FAUNA` traz os mamíferos que o estúdio monta
mas ainda não têm ficha.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Sequence

from core.video_factory.prop_names import slug


def fold(text: Any) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(text or "").lower()) if unicodedata.category(c) != "Mn")


# ---------------------------------------------------------------------------
# Objetos
# ---------------------------------------------------------------------------

_THINGS = frozenset(
    "relogio bau arca flor planta martelo lanterna lampiao chave cadeado livro carta bilhete foto retrato porta portao janela mesa "
    "bancada cadeira cama telefone orelhao celular radio tv televisao camera carro caixa computador mapa vela faca espada coroa anel "
    "moeda pedra cristal mala mochila garrafa vaso quadro estatua boneca pacote envelope documento pergaminho artefato tesouro colar "
    "machado balde xicara engrenagem maquina painel escudo barco navio foguete casa predio escada elevador mensagem luz lampada sino "
    "fita gravador espelho ampulheta bussola lupa microscopio frasco seringa caneta lapis caderno diario corda pa moinho trofeu".split()
)
# Também são nome de gente: só contam como objeto quando a história os usa em minúscula ("a flor", "uma rosa").
_ALSO_NAMES = ("flor", "rosa")
_NOT_THINGS = ("porta_voz", "porta_bandeira", "porta_estandarte")


def is_thing(name: Any, story: Any = "") -> bool:
    """O nome é de um objeto inanimado: `relogio_quebrado`, `Flor Rara`, `baú`. `story` desempata `Rosa` e `Flor`."""
    words = [w for w in slug(name, 48).split("_") if w and not w.isdigit()]
    if not words or "_".join(words[:2]) in _NOT_THINGS:
        return False
    head = re.sub(r"(?<=[aeiou])s$", "", words[0])
    if head in _ALSO_NAMES:
        told = str(story or "")
        if re.search(rf"(?<![\w]){head}s?\b", "".join(c for c in unicodedata.normalize("NFD", told) if unicodedata.category(c) != "Mn")):
            return True
        # Sem história, `Flor Rara` é planta e `Rosa` sozinha é gente.
        return not told and (len(words) > 1 or head == "flor")
    return head in _THINGS


# ---------------------------------------------------------------------------
# Bichos montáveis sem ficha
# ---------------------------------------------------------------------------

# `(id da ficha, palavras)`. O plano corporal sai da ficha gerada; sem ficha, o bicho bloqueia em C1.
FAUNA = (
    ("castor", r"castor(?:es)?"), ("esquilo", r"esquilos?"), ("guaxinim", r"guaxin(?:im|ins)"), ("panda", r"pandas?"),
    ("tigre", r"tigres?"), ("onca", r"oncas?"), ("leopardo", r"leopardos?"), ("pantera", r"panteras?"), ("lince", r"linces?"),
    ("girafa", r"girafas?"), ("zebra", r"zebras?"), ("hipopotamo", r"hipopotamos?"), ("rinoceronte", r"rinocerontes?"),
    ("porco", r"(?<!e )porcos?|porquinhos?"), ("ovelha", r"ovelhas?|carneiros?"), ("cabra", r"cabras?|bodes?"),
    ("camelo", r"camelos?|dromedarios?"), ("lhama", r"lhamas?|alpacas?"), ("canguru", r"cangurus?"), ("coala", r"coalas?"),
    ("lontra", r"lontras?"), ("doninha", r"doninhas?"), ("texugo", r"texugos?"), ("tatu", r"tatus?"), ("tamandua", r"tamanduas?"),
    ("toupeira", r"toupeiras?"), ("ourico", r"ouricos?"), ("hamster", r"hamsters?"), ("hiena", r"hienas?"), ("alce", r"alces?"),
    ("cervo", r"cervos?"),
)


def fauna_of(word: Any) -> str:
    said = fold(word).strip()
    return next((name for name, pattern in FAUNA if re.fullmatch(pattern, said)), "")


# ---------------------------------------------------------------------------
# Ofícios e tema
# ---------------------------------------------------------------------------

# `(id em inglês, palavras)`.
PROFESSIONS = (
    ("archaeologist", r"arqueolog[oa]s?"), ("watchmaker", r"relojoeir[oa]s?"), ("gardener", r"jardineir[oa]s?"),
    ("scientist", r"cientistas?|pesquisador(?:a|es|as)?"), ("detective", r"detetives?|investigador(?:a|es)?"),
    ("doctor", r"medic[oa]s?|doutor(?:a|es)?"), ("nurse", r"enfermeir[oa]s?"), ("teacher", r"professor(?:a|es)?"),
    ("firefighter", r"bombeir[oa]s?"), ("cook", r"cozinheir[oa]s?"), ("astronaut", r"astronautas?"),
    ("explorer", r"explorador(?:a|es)?"), ("pirate", r"piratas?"), ("judge", r"juiz(?:a|es)?"), ("police", r"policiais|policial"),
    ("sailor", r"marinheir[oa]s?"), ("diver", r"mergulhador(?:a|es)?"), ("farmer", r"fazendeir[oa]s?"), ("painter", r"pintor(?:a|es)?"),
    ("mechanic", r"mecanic[oa]s?"), ("engineer", r"engenheir[oa]s?"), ("baker", r"padeir[oa]s?"), ("fisher", r"pescador(?:a|es)?"),
    ("pilot", r"pilot[oa]s?"), ("soldier", r"soldad[oa]s?"), ("knight", r"cavaleir[oa]s?"), ("wizard", r"mag[oa]s?"),
    ("librarian", r"bibliotecari[oa]s?"), ("historian", r"historiador(?:a|es)?"), ("geologist", r"geolog[oa]s?"),
    ("biologist", r"biolog[oa]s?"), ("inventor", r"inventor(?:a|es)?"), ("guard", r"vigias?|guardas?|vigilantes?"),
    ("reporter", r"reporter|jornalistas?"),
)
_PEOPLE = r"homem|mulher|menin[oa]|criancas?|garot[oa]|rapaz|moca|senhora?|idos[oa]|velh[oa]|vovo"
_ELDER = r"idos[oa]|velh[oa]|anciao|ancia|grisalh[oa]|vovo"
_CHILD = r"crianca|menin[oa]|bebe|garotinh[oa]|filhote"
_FEMALE = r"mulher|menina|garota|moca|senhora|idosa|velha|grisalha|ancia|garotinha|vovo(?= )"
_MALE = r"homem|menino|garoto|rapaz|senhor|idoso|velho|grisalho|anciao|garotinho"
_ARTICLE_F, _ARTICLE_M = r"uma|a", r"um|o"


def profession_of(word: Any) -> str:
    said = fold(word).strip()
    return next((name for name, pattern in PROFESSIONS if re.fullmatch(pattern, said)), "")


def is_person_word(word: Any) -> bool:
    return bool(profession_of(word) or re.fullmatch(_PEOPLE, fold(word).strip()))


def _animal(word: str) -> bool:
    from core.video_factory import species as sp  # species importa este módulo

    return bool(fauna_of(word) or sp.species_of(word) not in ("", "human"))


def theme_attributes(theme: Any) -> Dict[str, str]:
    """O que o tema afirma do protagonista: `{noun, profession, gender, age}`; vazio quando não há pessoa no tema."""
    words = re.findall(r"[a-z]+", fold(theme))
    index = next((i for i, w in enumerate(words) if is_person_word(w)), None)
    if index is None:
        return {}
    # "velha arqueóloga": o substantivo é o ofício; o adjetivo fica na vizinhança.
    for ahead in range(index + 1, min(index + 3, len(words))):
        if profession_of(words[ahead]) and not profession_of(words[index]):
            index = ahead
            break
    noun = words[index]
    # "Uma águia detetive": o sujeito é o bicho. O ofício é dele; o artigo não dá gênero nem idade a ninguém.
    if any(_animal(w) for w in words[max(0, index - 2):index]):
        return {k: v for k, v in {"noun": words[index], "profession": profession_of(words[index])}.items() if v}
    # O sintagma do sujeito: dois termos antes (artigo, adjetivo) e dois depois; "descobre um baú velho" fica de fora.
    window = words[max(0, index - 2):index + 3]
    near = " ".join(window) + " "
    age = "elder" if re.search(rf"\b(?:{_ELDER})\b", near) else "child" if re.search(rf"\b(?:{_CHILD})\b", near) else ""
    before = words[max(0, index - 2):index]
    gender = ""
    if re.search(rf"\b(?:{_FEMALE})\b", near):
        gender = "female"
    elif re.search(rf"\b(?:{_MALE})\b", near):
        gender = "male"
    elif any(re.fullmatch(_ARTICLE_F, w) for w in before) or re.search(r"(loga|eira|ora|juiza|sora|tora)s?$", noun):
        gender = "female"
    elif any(re.fullmatch(_ARTICLE_M, w) for w in before) or re.search(r"(logo|eiro|dor|tor|sor)$", noun):
        gender = "male"
    out = {"noun": noun, "profession": profession_of(noun), "gender": gender, "age": age}
    return {k: v for k, v in out.items() if v}


# Roupa de trabalho por ofício, dentro das opções de `appearance.py`.
_OUTFITS = {
    **dict.fromkeys(("archaeologist", "explorer", "geologist", "biologist"), {"top": "jacket", "top_color": "#A8956A", "bottom": "trousers", "bottom_color": "#5E6B3A"}),
    "gardener": {"top": "shirt", "top_color": "#3F7D4E", "bottom": "jeans", "bottom_color": "#3E5C8A"},
}
_FORMAL = ("judge",)


def dress(appearance: Dict[str, Any], traits: Dict[str, str]) -> Dict[str, Any]:
    """Aparência com o gênero, a idade e o ofício do tema por cima do sorteio."""
    look = dict(appearance or {})
    if traits.get("age") == "elder":
        look["hair_color"] = "#C9CCD3"
    if traits.get("gender") == "female":
        if look.get("hair_style") not in ("long", "curly", "bun", "ponytail", "medium"):
            look["hair_style"] = "bun" if traits.get("age") == "elder" else "long"
        look["facial_hair"] = "none"
    outfit = _OUTFITS.get(traits.get("profession", ""))
    if outfit:
        look.update(outfit)
    elif look.get("top") == "suit" and traits.get("profession") and traits["profession"] not in _FORMAL:
        look["top"] = "jacket"
    return look


def protagonist(bible: Sequence[Dict[str, Any]], traits: Dict[str, str]) -> int:
    """Índice de quem o tema descreve: pelo ofício ou substantivo, senão o herói."""
    noun = traits.get("noun", "")
    for i, member in enumerate(bible):
        words = re.findall(r"[a-z]+", fold(f"{member.get('actor_id')} {member.get('name')} {' '.join(member.get('aliases') or [])}"))
        if any(w == noun or traits.get("profession") and profession_of(w) == traits["profession"] for w in words):
            return i
    return next((i for i, m in enumerate(bible) if m.get("role") == "hero"), 0)


_GRAY_HAIR = frozenset(("#C9CCD3", "#8F9298", "#E9E9EC", "#C2C6CC"))
_NOT_FEMALE_HAIR = ("short", "buzz", "bald")


def _dark(color: Any) -> bool:
    """Roupa quase preta: num ofício de campo lê como terno."""
    text = str(color or "")
    return bool(re.fullmatch(r"#[0-9A-Fa-f]{6}", text)) and max(int(text[i:i + 2], 16) for i in (1, 3, 5)) < 0x48


def recohere(member: Dict[str, Any], theme: Any) -> Dict[str, Any]:
    """Aparência congelada num roteiro antigo que contradiz o tema é refeita; coerente, volta como veio.

    Só vale para a pessoa que o tema descreve. A ficha do canal (`cast_profile`) manda e nunca é tocada.
    """
    traits = theme_attributes(theme)
    if not traits or member.get("cast_profile") or member.get("species") not in (None, "", "human"):
        return member
    # Gênero ou idade divergentes do tema são barrados em C3, não maquiados aqui.
    if any(member.get(k) and traits.get(k) and member[k] != traits[k] for k in ("gender", "age")):
        return member
    known = {**traits, **{k: member[k] for k in ("gender", "age", "profession") if member.get(k)}}
    look = member.get("appearance") or {}
    wrong = (
        known.get("age") == "elder" and str(look.get("hair_color") or "").upper() not in _GRAY_HAIR
        or known.get("gender") == "female" and (look.get("facial_hair") not in (None, "", "none") or look.get("hair_style") in _NOT_FEMALE_HAIR)
        or known.get("profession") in _OUTFITS and (look.get("top") == "suit" or _dark(look.get("top_color")))
    )
    return {**member, "appearance": dress(look, known)} if wrong else member


def lock_theme(bible: Sequence[Dict[str, Any]], theme: Any, override: bool = True) -> List[Dict[str, Any]]:
    """Elenco com os atributos do tema travados no protagonista.

    `override` vale na criação da bíblia. Depois dela só se preenche o vazio: quem divergir é barrado em C3.
    """
    out = [dict(m) for m in bible or []]
    traits = theme_attributes(theme)
    if not out or not traits:
        return out
    index = protagonist(out, traits)
    member = out[index]
    if member.get("species") not in (None, "", "human"):
        return out
    for key in ("gender", "age", "profession"):
        if traits.get(key) and (override or not member.get(key)):
            member[key] = traits[key]
    if override:
        member["appearance"] = dress(member.get("appearance") or {}, traits)
    return out
