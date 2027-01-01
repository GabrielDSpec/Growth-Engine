"""Ficha de personagem: espécie, plano corporal, partes anexáveis, idade, traços e figurino.

A espécie é dado (`species.json`): um bípede novo nasce de `{body_plan, parts, cores}` sem código. Plano que o estúdio
ainda não monta (`bird`, `tentacled`, `other`) continua marcado na ficha, para nunca virar gente calado.

Bicho em pé ou de quatro patas, na ordem: a fala diz "quatro patas"; traço antropomórfico; ofício grudado no bicho
(animal de trabalho, como cão policial, segue de quatro); verbo que pede mãos; por fim, a tabela.
"""

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.video_factory import asset_registry, entities

DATA_FILE = Path(__file__).with_name("species.json")

BODY_PLANS = ("human_biped", "animal_biped", "robot_biped", "quadruped", "bird", "tentacled", "other")
SUPPORTED_PLANS = ("human_biped", "animal_biped", "robot_biped", "quadruped")
# Mesmos valores de `stage/quadruped.ts`: `(altura até o alto da cabeça em % de um adulto, raio da cabeça em fração dela)`.
SIZE_CLASSES = ("tiny", "small", "medium", "large", "huge")
QUAD_SIZES = {"tiny": (22, 0.22), "small": (38, 0.22), "medium": (58, 0.19), "large": (105, 0.13), "huge": (155, 0.16)}
# `(comprimento, raio)` do tronco e comprimento do pescoço, em fração da altura.
QUAD_TORSO = {"compact": (0.52, 0.15), "long": (0.7, 0.135), "robust": (0.68, 0.19)}
QUAD_NECK = {"short": 0.1, "medium": 0.17, "long": 0.23}
# Bicho em pé também tem porte: fração da altura de um adulto. Espelha `stage/creature.ts`.
BIPED_SCALE = {"tiny": 0.5, "small": 0.68, "medium": 0.82, "large": 1.0, "huge": 1.12}
_FOUR_LEGS = r"\b(quatro patas|quadrupede)\b"
_HAND_VERBS = (
    r"\b(consert(a|am|ou|ar|ando)|escrev(e|em|eu|er|endo)|cozinh(ar|ando|ou|am)|cozinha (o|a|um|uma)\b|"
    r"dirig(e|em|indo|ir|iu)(?![ -]se)(?! (o olhar|a palavra|a atencao))|pilot(a|am|ar|ando|ou)\b|costur(a|am|ar|ando|ou))\b"
)
# Quem trabalha de quatro patas: o ofício não põe o bicho em pé.
_WORKING = {"dog": ("police", "guard"), "horse": ("police",)}
# Nome em inglês que não é a chave da tabela; em português "mouse" é o do computador, por isso fica fora das `words`.
ALIASES = {"mouse": "rat", "mice": "rat", "puppy": "dog", "kitten": "cat"}
PARTS = {
    "snout": ("none", "muzzle", "short_snout", "long_snout", "broad"),
    "ears": ("human", "round_side", "round_top", "pointed", "long_upright", "antennae", "floppy", "large_flat"),
    "tail": ("none", "long_curled", "bushy", "short_round", "cat_long", "wagging", "tufted"),
    "torso_ratio": ("compact", "long", "robust"),
    "leg_length": ("short", "medium", "long"),
    "neck_length": ("short", "medium", "long"),
    "trunk": ("none", "trunk"),
    "mane": ("none", "crest", "ruff"),
    "horns": ("none", "horns"),
    "feet": ("paw", "hoof"),
    "pattern": ("none", "spotted", "striped"),
    "head_shape": ("human", "primate", "rounded", "angular_bot"),
    "build": ("slim", "average", "heavy"),
    "tail_shape": ("none", "flat", "ringed"),
    "face_markings": ("none", "bandit_mask", "eye_patches", "buck_teeth"),
}
PART_COLORS = ("fur_color", "muzzle_color", "pattern_color", "limb_color", "ear_color")
# O que se pede ao modelo local: as marcas ricas ficam só nas fichas do estúdio, para não pesar o pedido.
ASKED_PARTS = tuple(k for k in PARTS if k not in ("tail_shape", "face_markings"))
ASKED_COLORS = ("fur_color", "muzzle_color", "pattern_color")
AGES = ("child", "adult", "elder")
TRAITS = ("blind", "closed_eyes", "dark_glasses", "white_cane", "injury", "bandage", "collar", "anthropomorphic")
WARDROBE = ("lab_coat", "suit", "apron", "casual")

# Gente citada na fala (texto sem acento): o substantivo diz de quem são os traços que vêm depois.
_PEOPLE = (
    r"cientistas?|pesquisador(?:a|es|as)?|medic[oa]s?|doutora?|dra?\b\.?|professora?|homem|mulher|menin[oa]|criancas?|bebes?|garot[oa]|"
    r"rapaz|moca|senhora?|idos[oa]|velh[oa]\b|juiz(?:a)?|policial|vigia|guarda|astronauta|reporter|detetive"
)
_TRAIT_WORDS = (
    # "Às cegas", "ponto cego" e "cego de raiva" não tiram a visão de ninguém.
    ("blind", r"(?<!as )(?<!ponto )(?<!teste )(?<!duplo )\bceg[oa]s?\b(?! de (raiva|odio|amor|ciume))|\bnao (enxerga|consegue ver)\b|\bperdeu a visao\b"),
    ("closed_eyes", r"\bolhos fechados\b|\bfechou os olhos\b"),
    ("dark_glasses", r"\boculos escuros\b"),
    ("white_cane", r"\bbengala\b"),
    ("injury", r"\b(ferid[oa]s?|machucad[oa]s?)\b"),
    ("bandage", r"\b(curativos?|ataduras?|bandagens?|bandagem)\b"),
    ("collar", r"\bcoleiras?\b"),
    ("anthropomorphic", r"\bantropomorf\w*|\b(em|sobre) (duas patas|as patas traseiras)\b"),
)
_WARDROBE_WORDS = (("lab_coat", r"\bjaleco\b"), ("suit", r"\b(terno|toga)\b"), ("apron", r"\bavental\b"))
_AGE_WORDS = (("child", r"\b(crianca|menin[oa]|bebe|filhote|garotinh[oa])\b"), ("elder", r"\b(idos[oa]|velh[oa]|anciao|ancia|grisalh[oa])\b"))
# Adjetivo que vem antes do substantivo pertence a quem vem depois.
_BEFORE = r"\b(velh[oa]|idos[oa]|pequen[oa]|jovem|ceg[oa]|o|a|um|uma)\s+$"
_GENERIC_ACTORS = ("hero", "ator_1", "protagonista", "personagem", "narrador", "apresentador")


def fold(text: Any) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(text or "").lower()) if unicodedata.category(c) != "Mn")


def _slug(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", fold(value)).strip("_")[:32]


@lru_cache(maxsize=1)
def _base() -> Dict[str, Dict[str, Any]]:
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


def table() -> Dict[str, Dict[str, Any]]:
    """`species.json` mais as fichas geradas sob demanda; a tabela do estúdio tem prioridade."""
    made = {k: e["payload"] for k, e in asset_registry.entries("species").items() if e["payload"].get("body_plan") in SUPPORTED_PLANS}
    return {**made, **_base()} if made else _base()


def in_studio(key: str) -> bool:
    """Ficha da tabela do estúdio: nunca é refeita pelo modelo."""
    return key in _base()


def species_of(word: Any) -> str:
    said = fold(word)
    return next((name for name, row in table().items() if row["words"] and re.fullmatch(row["words"], said)), "")


def split_species(phrase: Any) -> Tuple[str, str]:
    """`robô jardineiro` → `("robot", "gardener")`: a espécie reaproveita a ficha e o ofício fica à parte.

    Bicho sem ficha volta pelo id de `entities.FAUNA`; nada conhecido, `("", "")`.
    """
    said = " ".join(re.split(r"[\s_-]+", fold(phrase))).strip()
    if not said:
        return "", ""
    rows = [(name, row) for name, row in table().items() if row["words"]]
    # Nome composto que é um bicho só (`cavalo marinho`) vale antes da primeira palavra.
    whole = species_of(said) or entities.fauna_of(said)
    if whole:
        return whole, ""
    rows.sort(key=lambda item: item[1]["body_plan"] in SUPPORTED_PLANS)
    for name, row in rows:
        if row["body_plan"] not in SUPPORTED_PLANS and re.search(rf"\b(?:{row['words']})\b", said):
            return name, ""
    words = said.split()
    for index, word in enumerate(words):
        found = species_of(word) or entities.fauna_of(word)
        if found:
            rest = [w for i, w in enumerate(words) if i != index]
            job = next((entities.profession_of(w) for w in rest if entities.profession_of(w)), "")
            return found, job
    return "", ""


def _parts(raw: Any) -> Dict[str, str]:
    raw = raw if isinstance(raw, dict) else {}
    out = {key: _slug(raw.get(key)) for key, options in PARTS.items() if _slug(raw.get(key)) in options}
    out.update({k: str(raw[k]).upper() for k in PART_COLORS if re.fullmatch(r"#[0-9A-Fa-f]{6}", str(raw.get(k) or ""))})
    return out


def _listed(raw: Any, options: Sequence[str]) -> List[str]:
    return [v for v in options if v in {_slug(i) for i in raw}] if isinstance(raw, (list, tuple)) else []


def stance(species: str, row_plan: str, text: str, traits: Sequence[str], jobs: Sequence[str]) -> Tuple[str, bool]:
    """`(plano corporal, a história decidiu)`; sem nada na fala, vale a tabela."""
    if row_plan not in ("quadruped", "animal_biped"):
        return row_plan, False
    if re.search(_FOUR_LEGS, text):
        return "quadruped", True
    if "anthropomorphic" in traits:
        return "animal_biped", True
    working = _WORKING.get(species, ())
    if any(j not in working for j in jobs):
        return "animal_biped", True
    if not (working and (jobs or re.search(r"\bde (guarda|policia)\b", text))) and re.search(_HAND_VERBS, text):
        return "animal_biped", True
    return row_plan, False


def biped_scale(actor: Dict[str, Any]) -> float:
    return BIPED_SCALE.get(actor.get("size_class"), 1.0) if actor.get("body_plan") == "animal_biped" else 1.0


def hold_socket(actor: Dict[str, Any]) -> str:
    """Onde o objeto do ator vai preso: quem não tem mão leva na boca."""
    return "mouth" if actor.get("body_plan") == "quadruped" else "hand"


def normalize_character(item: Dict[str, Any]) -> Dict[str, Any]:
    """Campos de personagem válidos de um ator do roteiro. Gente sem nada a declarar não ganha campo nenhum."""
    parts = _parts(item.get("parts"))
    species = _slug(item.get("species"))
    job = _slug(item.get("profession"))
    if species and not species_of(species):
        base, said_job = split_species(species)
        species, job = base or species, job or said_job
    species = species_of(species) or ALIASES.get(species, species)
    plan = _slug(item.get("body_plan"))
    plan = plan if plan in BODY_PLANS else ""
    out: Dict[str, Any] = {}
    if species or plan not in ("", "human_biped"):
        row = table().get(species)
        species = species or "creature"
        # Espécie fora da tabela vale quando traz as partes; sem plano nem partes, fica marcada como não montável.
        plan = plan or (row["body_plan"] if row else "animal_biped" if parts else "other")
        if item.get("decided_plan") in SUPPORTED_PLANS:
            plan = item["decided_plan"]
        elif row and row["body_plan"] == "quadruped":
            # Vale também para roteiro salvo quando gato e cachorro ainda eram bípedes.
            plan = stance(species, "quadruped", "", _listed(item.get("traits"), TRAITS), [job] if job else [])[0]
        if species != "human" or plan != "human_biped":
            out = {"species": species, "body_plan": plan, "parts": {**(row["parts"] if row else {}), **parts}}
            size = _slug(item.get("size_class"))
            size = size if size in SIZE_CLASSES else (row or {}).get("size_class", "")
            if plan == "quadruped":
                out["size_class"] = size or "medium"
            elif plan == "animal_biped" and size:
                out["size_class"] = size
    age = _slug(item.get("age"))
    if age in AGES and age != "adult":
        out["age"] = age
    for key, options in (("traits", TRAITS), ("wardrobe", WARDROBE)):
        found = _listed(item.get(key), options)
        if found:
            out[key] = found
    if job:
        out["profession"] = job
    return out


def _mentions(sentence: str, names: Dict[str, str]) -> List[Dict[str, Any]]:
    """Personagens citados na frase, cada um com o trecho que fala dele."""
    said = fold(sentence)
    patterns = [(species, rf"\b(?:{row['words']})\b") for species, row in table().items() if row["words"]]
    # Bicho que o estúdio monta mas ainda não tem ficha: marcado, para nunca virar gente.
    patterns += [(name, rf"\b(?:{words})\b") for name, words in entities.FAUNA if name not in table()]
    patterns.append(("human", rf"\b(?:{_PEOPLE})|\b(?:{'|'.join(words for _, words in entities.PROFESSIONS)})\b"))
    patterns += [(f"name:{actor}", rf"\b{re.escape(word)}\b") for word, actor in names.items()]
    found: List[Tuple[int, int, str, str]] = []
    for species, pattern in patterns:
        found += [(m.start(), m.end(), species, m.group().strip(" .")) for m in re.finditer(pattern, said)]
    found.sort()
    merged: List[Dict[str, Any]] = []
    for start, end, species, word in found:
        last = merged[-1] if merged else None
        # "polvo juiz", "macaco cientista", "cientista Ana": um personagem só, e a espécie manda.
        if last and (start <= last["end"] or not said[last["end"]:start].strip(" -")):
            last["end"] = max(end, last["end"])
            last["words"].append(word)
            if species not in ("human",) and not species.startswith("name:") and last["species"] in ("human", ""):
                last["species"], last["key"] = species, word
            if species.startswith("name:"):
                last["actor"] = species[5:]
            continue
        named = species.startswith("name:")
        merged.append({"start": start, "end": end, "species": "" if named else species, "key": word, "words": [word], "actor": species[5:] if named else ""})
    for index, item in enumerate(merged):
        # O adjetivo e o artigo grudados antes do nome são dele.
        begin = item["start"]
        floor = merged[index - 1]["end"] if index else 0
        while True:
            before = re.search(_BEFORE, said[floor:begin])
            if not before:
                break
            begin = floor + before.start()
        item["begin"] = begin
    for index, item in enumerate(merged):
        stop = merged[index + 1]["begin"] if index + 1 < len(merged) else len(said)
        item["text"] = said[item["begin"]:stop]
        item["species"] = item["species"] or "human"
    return merged


def _gender(text: str, word: str) -> str:
    """Gênero pelo artigo, pelo próprio substantivo ou pelo pronome; título (`Dr.`/`Dra.`) não conta: é o que se confere."""
    if re.search(rf"\b(o|um)\s+(?:\w+\s+)?{re.escape(word)}\b|\bele\b|\bhomem\b", text) and not re.fullmatch(r"dra?|doutora?", word):
        return "male"
    if re.search(rf"\b(a|uma)\s+(?:\w+\s+)?{re.escape(word)}\b|\bela\b|\bmulher\b", text) and not re.fullmatch(r"dra?|doutora?", word):
        return "female"
    return ""


def actor_words(member: Dict[str, Any]) -> List[str]:
    raw = [member.get("actor_id") or member.get("id"), member.get("name"), *(member.get("aliases") or [])]
    words = [w for value in raw for w in re.findall(r"[a-z]+", fold(value))]
    return [w for w in dict.fromkeys(words) if len(w) > 2 and w not in ("dra", "doutor", "doutora", "ator")]


def characters(texts: Sequence[Any], bible: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """Personagens da história com tudo que a fala afirma deles. `texts` são as falas (e o título) em ordem."""
    from core.video_factory.logic_gate import split_sentences

    names: Dict[str, str] = {}
    for member in bible:
        for word in actor_words(member):
            if not species_of(word) and not entities.fauna_of(word) and not re.fullmatch(_PEOPLE, word):
                names[word] = str(member.get("actor_id") or member.get("id"))
    found: Dict[str, Dict[str, Any]] = {}
    last: Optional[str] = None
    for text in texts:
        for sentence in split_sentences(text):
            mentions = _mentions(sentence, names)
            if not mentions and last:
                mentions = [{"species": found[last]["species"], "key": found[last]["key"], "words": [], "actor": "", "text": fold(sentence), "carry": last}]
            for item in mentions:
                key = item.get("carry") or item["actor"] or (item["species"] if item["species"] != "human" else item["key"].rstrip("s."))
                # Quem a bíblia chama pelo nome e a fala pelo ofício é a mesma pessoa.
                if not item.get("carry") and not item["actor"]:
                    key = next((str(m.get("actor_id")) for m in bible if set(item["words"]) & set(actor_words(m))), key)
                row = found.setdefault(key, {
                    "id": key, "key": item["key"], "species": item["species"], "gender": "", "age": "", "traits": [], "wardrobe": [],
                    "words": [], "evidence": " ".join(sentence.split()), "said": "",
                })
                if item["species"] != "human":
                    row["species"] = item["species"]
                row["words"] = list(dict.fromkeys([*row["words"], *item["words"]]))
                said = item["text"]
                row["said"] = f"{row['said']} {said}"
                row["traits"] = [t for t, p in _TRAIT_WORDS if t in row["traits"] or re.search(p, said)]
                row["wardrobe"] = [w for w, p in _WARDROBE_WORDS if w in row["wardrobe"] or re.search(p, said)]
                row["age"] = row["age"] or next((a for a, p in _AGE_WORDS if re.search(p, said)), "")
                row["gender"] = row["gender"] or _gender(said, item["key"])
                last = key
    for row in found.values():
        sheet = table().get(row["species"]) or {"body_plan": "other", "parts": {}}
        member = next((m for m in bible if str(m.get("actor_id")) == row["id"]), {})
        named = [w for w in [*row["words"], *actor_words(member)] if entities.profession_of(w)]
        jobs = [entities.profession_of(w) for w in named] + ([member["profession"]] if member.get("profession") else [])
        row["body_plan"], row["decided"] = stance(row["species"], sheet["body_plan"], row.pop("said"), row["traits"], jobs)
        row["parts"] = dict(sheet["parts"])
    return list(found.values())


def character_of(actor: Dict[str, Any], story: Sequence[Dict[str, Any]], bible: Sequence[Dict[str, Any]], alone: bool) -> Optional[Dict[str, Any]]:
    """De qual personagem da história este ator é. `alone`: é o único boneco da cena."""
    actor_id = str(actor.get("id") or "")
    member = next((m for m in bible if m.get("actor_id") == actor_id), {})
    words = set(actor_words({**member, "actor_id": actor_id}))
    for row in story:
        if row["id"] == actor_id or words & {row["key"], *row["words"]}:
            return row
    if alone and actor_id in _GENERIC_ACTORS and len(story) == 1 and not story[0]["key"].endswith("s"):
        return story[0]
    return None


def story_of(script: Dict[str, Any]) -> List[Dict[str, Any]]:
    texts = [script.get("tema"), script.get("title"), *((s or {}).get("narration") for s in script.get("scenes") or [] if isinstance(s, dict))]
    return characters([t for t in texts if t], script.get("cast_bible") or [])


def apply_sheets(script: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """Grava a ficha em cada ator do palco, igual em todas as cenas. Não altera o roteiro recebido."""
    story = story_of(script)
    # O que o tema afirma completa a bíblia; o que ela já diz diferente fica e é barrado em C3.
    bible = entities.lock_theme(script.get("cast_bible") or [], script.get("tema"), override=False)
    changed: List[str] = []
    # Roteiro antigo: o visual que o modelo inventou e contradiz o tema é refeito, na bíblia e em todas as cenas.
    redressed: Dict[str, Dict[str, Any]] = {}
    if bible:
        index = entities.protagonist(bible, entities.theme_attributes(script.get("tema")))
        fixed = entities.recohere(bible[index], script.get("tema"))
        if fixed is not bible[index]:
            bible[index] = fixed
            redressed[fixed.get("actor_id")] = fixed["appearance"]
            changed.append(f"{fixed.get('actor_id')}: cabelo e figurino refeitos pelo tema")
        script = {**script, "cast_bible": bible}
    scenes: List[Any] = []
    for scene in script.get("scenes") or []:
        visual = scene.get("visual_elements") if isinstance(scene, dict) else None
        stage = visual.get("stage") if isinstance(visual, dict) else None
        if isinstance(stage, dict):
            actors = []
            listed = [a for a in stage.get("actors") or [] if isinstance(a, dict)]
            for actor in listed:
                look = redressed.get(actor.get("id"))
                if look:
                    actor = {**actor, "appearance": {**(actor.get("appearance") or {}), **look}, "shirt_color": look.get("top_color", "")}
                row = character_of(actor, story, bible, len(listed) == 1)
                member = next((m for m in bible if m.get("actor_id") == actor.get("id")), {})
                told = {k: v for k, v in (row or {}).items() if k in ("species", "body_plan", "parts", "age", "traits", "wardrobe") and v}
                # O que o roteiro escreveu no ator vale; a fala completa; a bíblia pode trazer a espécie.
                sheet = normalize_character({
                    **{k: member[k] for k in ("species", "body_plan", "age", "profession") if member.get(k)}, **told, **{k: v for k, v in actor.items() if v},
                    "traits": [*(actor.get("traits") or []), *told.get("traits", [])], "wardrobe": [*(actor.get("wardrobe") or []), *told.get("wardrobe", [])],
                    # O que a história diz sobre ficar em pé vale sobre o plano gravado num roteiro antigo.
                    "decided_plan": row["body_plan"] if row and row.get("decided") else "",
                })
                if sheet and any(actor.get(k) != v for k, v in sheet.items()):
                    actor = {**actor, **sheet, **({"scale": min(float(actor.get("scale") or 1), 0.72)} if sheet.get("age") == "child" else {})}
                    said = [sheet.get("species", ""), *sheet.get("traits", []), *sheet.get("wardrobe", [])]
                    note = f"{actor.get('id')}: {', '.join(v for v in said if v)}"
                    if note not in changed:
                        changed.append(note)
                actors.append(actor)
            scene = {**scene, "visual_elements": {**visual, "stage": {**stage, "actors": actors}}}
        scenes.append(scene)
    return {**script, "scenes": scenes}, changed


def gender_conflicts(script: Dict[str, Any]) -> List[Tuple[int, str]]:
    """C3: `(cena, motivo)` quando o título (`Dr.`/`Dra.`) contradiz o gênero do personagem."""
    scenes = [s if isinstance(s, dict) else {} for s in script.get("scenes") or []]
    bible = script.get("cast_bible") or []
    story = story_of(script)
    people = [r for r in story if r["species"] == "human" and not re.fullmatch(r"dra?|doutora?", r["key"])]
    known: Dict[str, str] = {}
    for member in bible:
        said = fold(member.get("gender"))
        gender = "male" if said in ("male", "masculino", "homem") else "female" if said in ("female", "feminino", "mulher") else ""
        if not gender:
            gender = next((r["gender"] for r in story if r["id"] == member.get("actor_id")), "")
        if not gender and (member.get("appearance") or {}).get("facial_hair") not in (None, "", "none"):
            gender = "male"
        if gender:
            for word in actor_words(member):
                known[word] = gender
    # Sem nome no título, só há certeza quando a história tem uma pessoa só.
    only = ""
    if len(bible) == 1:
        only = next((known[w] for w in actor_words(bible[0]) if w in known), "")
    elif len(people) == 1:
        only = people[0]["gender"]
    titled = re.compile(r"\b(Dra|Doutora|Dr|Doutor)\b\.?(?:\s+([A-ZÀ-Ý][\wÀ-ÿ]+))?", re.UNICODE)
    seen: Dict[str, str] = {}
    out: List[Tuple[int, str]] = []
    texts = [(0, script.get("title"))] + [(i, s.get(k)) for i, s in enumerate(scenes) for k in ("narration", "headline")]
    for index, text in texts:
        for match in titled.finditer(str(text or "")):
            title, name = match.group(1), fold(match.group(2))
            gender = "female" if fold(title) in ("dra", "doutora") else "male"
            before = seen.setdefault(name, gender) if name else gender
            expected = known.get(name) or only
            if before != gender:
                out.append((index, f"“{match.group().strip()}” muda o gênero de quem já foi chamado de outro jeito"))
            elif expected and expected != gender:
                out.append((index, f"“{match.group().strip()}” não combina com o personagem {'feminino' if expected == 'female' else 'masculino'}"))
    return out + theme_conflicts(script)


def theme_conflicts(script: Dict[str, Any]) -> List[Tuple[int, str]]:
    """C3: o elenco contradiz o gênero ou a idade que o tema declarou para o protagonista."""
    traits = entities.theme_attributes(script.get("tema"))
    bible = script.get("cast_bible") or []
    if not bible or not (traits.get("gender") or traits.get("age")):
        return []
    member = bible[entities.protagonist(bible, traits)]
    if member.get("species") not in (None, "", "human"):
        return []
    out: List[Tuple[int, str]] = []
    said = fold(member.get("gender"))
    gender = "male" if said in ("male", "masculino", "homem") else "female" if said in ("female", "feminino", "mulher") else ""
    if traits.get("gender") and gender and gender != traits["gender"]:
        out.append((0, f"o tema pede {'uma mulher' if traits['gender'] == 'female' else 'um homem'} e o elenco trocou o gênero de {member.get('name')}"))
    if traits.get("age"):
        for index, scene in enumerate(script.get("scenes") or []):
            stage = ((scene or {}).get("visual_elements") or {}).get("stage") or {}
            for actor in stage.get("actors") or []:
                if actor.get("id") == member.get("actor_id") and (actor.get("age") or "adult") != traits["age"]:
                    out.append((index, f"o tema pede idade “{traits['age']}” e {member.get('name')} saiu como “{actor.get('age') or 'adult'}”"))
    return out
