"""Lugar, espécie e objeto que as tabelas não têm: o LLM preenche um esquema fechado, o código valida e o registro guarda.

Roda antes da trava de lógica. Sem `llm`, só o que já está no registro vale. O que não passa na validação fica de fora,
e a trava bloqueia com o motivo (C1). Aves e tentaculados nunca são gerados. Toda resposta fica guardada (a vazia
também): roteiro repetido não chama o LLM de novo.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
from typing import Any, Dict, List, Optional

from core.video_factory import asset_registry, asset_resolver, blueprint, entities, places, species
from core.video_factory import semantic_manifest as sm
from core.video_factory.blueprint import Llm
from core.video_factory.icon_resolver import icon_paths, resolve_icon
from core.video_factory.prop_names import canonical_prop, is_known_prop
from core.video_factory.style_vocabulary import ICONS

logger = logging.getLogger(__name__)

# Planos que o estúdio monta com partes prontas; protagonista humano nunca é gerado.
GENERATED_PLANS = ("animal_biped", "quadruped", "robot_biped")
# Bicho cujo corpo o estúdio não monta: nem chega a ser perguntado ao LLM.
_UNSUPPORTED = (
    r"aves?|passaros?|pardal|pombos?|corvos?|corujas?|aguias?|falc(ao|oes)|gavi(ao|oes)|papagaios?|tucanos?|pinguins?|galinhas?|"
    r"galos?|patos?|gansos?|cisnes?|flamingos?|avestruz(es)?|perus?|polvos?|lulas?|aguas?[ -]vivas?|anemonas?"
)
# Só estes ficam presos ao teto.
_HUNG = ("ceiling_lamp", "pipe", "banner")
MIN_CONTRAST = {("wall", "floor"): 1.25, ("wall", "trim"): 1.4}

_PLACE_SYSTEM = (
    "Você descreve um cenário de animação. Responda SOMENTE um JSON: "
    '{{"label": "nome em português", "shell": "{shells}", "lighting": "{lights}", '
    '"palette": {{"wall": "#RRGGBB", "floor": "#RRGGBB", "ceiling": "#RRGGBB", "accent": "#RRGGBB", "trim": "#RRGGBB"}}, '
    '"anchors": [{{"concept": "nome_em_ingles", "slot": "{slots}"}}]}}. '
    "shell: room para qualquer lugar fechado (museu, oficina, observatório); hull_tunnel para veículo ou túnel; hall_podium para salão "
    "solene; outdoor_terrain só a céu aberto; water_deck só em cais. De 4 a 6 objetos que identifiquem o lugar, o mais característico "
    "primeiro e em left_side; cada objeto de chão num slot diferente (wall_mount pode repetir, para o que é pendurado). "
    "Quando servir, use estes nomes prontos: {known}. Cores de tinta, sem preto nem branco puros; parede, piso e acabamento contrastam."
)
_SPECIES_SYSTEM = (
    "Você preenche a ficha de um bicho ou robô de animação escolhendo SOMENTE valores das listas. Responda SOMENTE um JSON: "
    '{{"body_plan": "animal_biped|quadruped|robot_biped|bird|tentacled|other", "size_class": "{sizes}", "parts": {{{parts}, {colors}}}}}. '
    "Bicho que anda em quatro patas é quadruped; um que fica em pé como gente numa animação (panda, guaxinim, macaco) é animal_biped. "
    "pattern é obrigatório para bicho de duas cores: spotted para manchas (vaca, dálmata, as orelhas e olheiras pretas do panda), "
    "striped para listras (tigre, zebra), none só para bicho de uma cor. muzzle_color difere de fur_color. "
    "Ave é bird e polvo ou lula é tentacled."
)
_DETECT_SYSTEM = (
    'Leia a fala e responda SOMENTE um JSON: {"place": "lugar onde a cena acontece, em português, ou vazio", '
    '"animals": ["bichos ou robôs citados como personagens, no singular"]}. Só o que a fala diz ou descreve claramente.'
)
_TRANSLATE_SYSTEM = (
    'Traduza o nome de um objeto de cena para o inglês. Responda SOMENTE um JSON: {"en": "substantivo em inglês, '
    'minúsculo, com _ entre palavras"}. Se não for um objeto físico que se possa desenhar, responda {}.'
)
_CLASSIFY_SYSTEM = (
    'Diga o que é o personagem de uma história. Responda SOMENTE um JSON: {"kind": "person|animal|object", '
    '"word": "a palavra do nome que diz qual bicho ou objeto é, ou vazio", '
    '"body_plan": "animal_biped|quadruped|robot_biped|bird|tentacled|other"}. Nome próprio e profissão são person.'
)

def _object(**properties: Any) -> Dict[str, Any]:
    return {"type": "object", "additionalProperties": False, "required": list(properties), "properties": properties}


def _enum(values: Any) -> Dict[str, Any]:
    return {"type": "string", "enum": list(values)}


_TEXT: Dict[str, Any] = {"type": "string"}
_PLANS = ("animal_biped", "quadruped", "robot_biped", "bird", "tentacled", "other")
_PLACE_SCHEMA = _object(
    label=_TEXT, shell=_enum(places.SHELLS), lighting=_enum(places.LIGHTING), palette=_object(**{k: _TEXT for k in places.PALETTE_KEYS}),
    anchors={"type": "array", "minItems": 3, "maxItems": 6, "items": _object(concept=_TEXT, slot=_enum(places.SLOTS))},
)
_SPECIES_SCHEMA = _object(
    body_plan=_enum(_PLANS), size_class=_enum(species.SIZE_CLASSES),
    parts=_object(**{k: _enum(species.PARTS[k]) for k in species.ASKED_PARTS}, **{k: _TEXT for k in species.ASKED_COLORS}),
)
_DETECT_SCHEMA = _object(place=_TEXT, animals={"type": "array", "items": _TEXT})
_TRANSLATE_SCHEMA = _object(en=_TEXT)
_CLASSIFY_SCHEMA = _object(kind=_enum(("person", "animal", "object")), word=_TEXT, body_plan=_enum(_PLANS))
# Mundos de aula: não são lugar nenhum.
_LESSON = ("studio_paper", "xray_dark", "split_diagram")
_SPOTS = ("center_right", "right", "center_left", "left", "center")
# Caverna, estação e nave são fechadas, o que quer que o modelo responda.
_ENCLOSED = r"\b(caverna|gruta|estacao|nave|base|masmorra)\b"


def pipeline_llm() -> Optional[Llm]:
    """LLM local do render; `VF_ON_DEMAND_LLM=0` deixa valer só o que já está no registro."""
    return None if (os.environ.get("VF_ON_DEMAND_LLM") or "").strip() == "0" else default_llm


def default_llm(messages: List[Dict[str, str]], response_schema: Optional[Dict[str, Any]] = None) -> str:
    from core.video_factory.script_generator import call_llm_chat

    return call_llm_chat(messages, temperature=0.2, timeout=180, response_schema=response_schema)


def _ask(llm: Llm, system: str, user: str, schema: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """JSON respondido (`{}` vale como resposta); None quando o LLM falhou ou a resposta veio ilegível."""
    try:
        reply = blueprint.call(llm, [{"role": "system", "content": system}, {"role": "user", "content": user}], schema)
        found = re.search(r"\{.*\}", str(reply), re.S)
        # O modelo local comenta o JSON com `//`; texto entre aspas fica como está.
        data = json.loads(re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*', lambda m: m.group(1) or "", found.group(0))) if found else None
    except Exception as exc:  # LLM fora do ar ou resposta ilegível: a trava decide
        logger.warning("Geração sob demanda sem resposta: %s", exc)
        return None
    return data if isinstance(data, dict) else None


def _read(kind: str, system: str, text: str, llm: Llm, schema: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    replies: List[str] = []

    def heard(messages: List[Dict[str, str]], response_schema: Optional[Dict[str, Any]] = None) -> str:
        replies.append(blueprint.call(llm, messages, response_schema))
        return replies[-1]

    def produce() -> Optional[Dict[str, Any]]:
        told = _ask(heard, system, text, schema)
        if told is None and replies:
            told = _ask(heard, system, text, schema)
        # Duas respostas ilegíveis valem como vazia e ficam guardadas; LLM fora do ar não grava nada.
        return {} if told is None and len(replies) == 2 else told

    return asset_registry.reading(kind, text, asset_registry.impression(system), produce) or {}


def _luminance(color: str) -> float:
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(a: str, b: str) -> float:
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _repair_contrast(fixed: str, moving: str, low: float) -> str:
    """`moving` mais claro ou mais escuro, o mínimo necessário para contrastar com `fixed`, sem sair da faixa de tinta."""
    if _contrast(fixed, moving) >= low:
        return moving
    targets = (0, 255) if _luminance(fixed) > 0.18 else (255, 0)
    for step in range(1, 21):
        for target in targets:
            mixed = "#" + "".join(f"{round(int(moving[i:i + 2], 16) * (1 - step / 20) + target * step / 20):02X}" for i in (1, 3, 5))
            if _contrast(fixed, mixed) >= low and 0.015 <= _luminance(mixed) <= 0.85:
                return mixed
    return moving


def _into_range(color: str) -> str:
    """A mesma cor, escurecida ou clareada até caber na faixa de tinta."""
    target = 0 if _luminance(color) > 0.85 else 255
    for step in range(0, 20):
        mixed = "#" + "".join(f"{round(int(color[i:i + 2], 16) * (1 - step / 20) + target * step / 20):02X}" for i in (1, 3, 5))
        if 0.015 <= _luminance(mixed) <= 0.85:
            return mixed
    return color


def validate_place(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Linha de lugar no formato de `places.json`, sem as âncoras novas ainda desenhadas; None se fugir do esquema."""
    palette = raw.get("palette") if isinstance(raw.get("palette"), dict) else {}
    colors = {k: str(palette.get(k) or "").upper() for k in places.PALETTE_KEYS}
    if raw.get("shell") not in places.SHELLS or raw.get("lighting") not in places.LIGHTING:
        return None
    if not all(re.fullmatch(r"#[0-9A-F]{6}", c) for c in colors.values()):
        return None
    # Noite, porão e espaço não combinam com parede clara: a mesma cor, escurecida.
    if raw["lighting"] in places.DARK_LIGHTING:
        colors.update({k: places.darkened(colors[k], places.MAX_DARK_LUMINANCE[k]) for k in places.MAX_DARK_LUMINANCE})
    # Tom e contraste se consertam aqui, sem gastar outra chamada; parede e piso iguais seguem recusados.
    if colors["wall"] != colors["floor"]:
        colors["wall"] = _into_range(colors["wall"])
        colors["floor"] = _repair_contrast(colors["wall"], _into_range(colors["floor"]), MIN_CONTRAST[("wall", "floor")])
    colors["trim"] = _repair_contrast(colors["wall"], colors["trim"], MIN_CONTRAST[("wall", "trim")])
    if any(_contrast(colors[a], colors[b]) < low for (a, b), low in MIN_CONTRAST.items()):
        return None
    if any(not 0.015 <= _luminance(colors[k]) <= 0.85 for k in ("wall", "floor")):
        return None
    anchors: List[List[str]] = []
    for item in raw.get("anchors") or []:
        item = item if isinstance(item, dict) else {}
        concept, slot = asset_registry.concept_key(item.get("concept")), item.get("slot")
        if not concept or slot not in places.SLOTS or concept in [a[0] for a in anchors]:
            continue
        # Dois móveis no mesmo ponto se atravessam: o repetido vai para um lugar livre.
        taken = [a[1] for a in anchors]
        if slot != "wall_mount" and slot in taken:
            slot = next((s for s in ("left_side", "right_side", "back_wall", "center_table") if s not in taken), "wall_mount")
        if slot == "ceiling" and concept not in _HUNG:
            slot = "wall_mount"
        anchors.append([concept, slot])
    # O móvel que identifica o lugar fica de lado: no centro o elenco o taparia.
    if anchors and anchors[0][1] in ("back_wall", "center_table"):
        other = next((a for a in anchors if a[1] == "left_side"), None)
        if other:
            other[1] = anchors[0][1]
        anchors[0][1] = "left_side"
    if not 3 <= len(anchors) <= 6:
        return None
    return {"shell": raw["shell"], "lighting": raw["lighting"], "palette": colors, "anchors": anchors}


def ensure_place(name: str, llm: Optional[Llm]) -> str:
    """Id do lugar (tabela, registro ou recém-gerado); vazio quando não há como montar."""
    known = places.classify(name)
    if known in places.table():
        return known
    made = known if known in places.dynamic() else ""
    key = made or asset_registry.concept_key(name)
    if not llm or not key or (not made and known != "unknown"):
        return made
    system = _PLACE_SYSTEM.format(
        shells="|".join(places.SHELLS), lights="|".join(places.LIGHTING), slots="|".join(places.SLOTS), known=", ".join(places.ANCHOR_KINDS))
    stamp = asset_registry.impression(system)
    entry = asset_registry.get("place", key)
    if (entry and not asset_registry.stale(entry, stamp)) or asset_registry.rejected(f"place:{key}", stamp):
        return made
    label = " ".join(str((entry or {}).get("payload", {}).get("label") or name).split())[:40]
    row, asked, answered = None, f"Lugar: {label}", False
    for _ in range(1 + blueprint.MAX_RETRIES):
        answer = _ask(llm, system, asked, _PLACE_SCHEMA)
        if not answer:
            break
        answered = True
        if re.search(_ENCLOSED, places.fold(label)) and answer.get("shell") not in places.INDOOR_SHELLS:
            answer = {**answer, "shell": "room"}
        row = validate_place(answer)
        if row:
            break
        asked = f"Lugar: {label}. A resposta anterior fugiu do formato ou ficou sem contraste: siga o formato à risca."
    if not row:
        if answered:
            asset_registry.reject(f"place:{key}", stamp)
        return made
    drawn: List[List[str]] = []
    for kind, slot in row["anchors"]:
        if kind not in places.ANCHOR_KINDS and not blueprint.obtain(kind, llm, f"Móvel ou equipamento de cenário de {label}. Use size_class furniture."):
            # Um objeto que não saiu não derruba o lugar: entra o móvel do estúdio que cabe no mesmo ponto.
            logger.warning("Cenário %s: sem desenho para %s; entra um móvel do estúdio", label, kind)
            kind = places.stand_in(slot, [a[0] for a in drawn])
        drawn.append([kind, slot])
    if len(drawn) < places.MIN_ANCHORS:
        return made
    asset_registry.put("place", key, {**row, "anchors": drawn, "label": label}, "dynamic_place", generator=stamp)
    return key


def unsupported_animal(word: str) -> bool:
    return bool(re.search(rf"\b(?:{_UNSUPPORTED})\b", species.fold(word)))


def ensure_species(word: str, llm: Optional[Llm]) -> str:
    """Id da espécie na tabela ou no registro; gera ficha só para plano corporal que o estúdio monta.

    O ofício fica fora da ficha: `robô jardineiro` é o `robot` da tabela, `castor relojoeiro` é a ficha do castor.
    """
    said = species.fold(word).strip()
    if entities.is_person_word(said):
        return ""
    base, _ = species.split_species(said)
    found = base or species.ALIASES.get(said, "")
    if species.in_studio(found):
        return found
    said = found or said
    key = found if found in species.table() else asset_registry.concept_key(said)
    if species.in_studio(key):
        return key
    made = key if key in species.table() else ""
    if not llm or not key or unsupported_animal(said):
        return made
    system = _SPECIES_SYSTEM.format(
        sizes="|".join(species.SIZE_CLASSES),
        parts=", ".join(f'"{k}": "{"|".join(species.PARTS[k])}"' for k in species.ASKED_PARTS),
        colors=", ".join(f'"{k}": "#RRGGBB"' for k in species.ASKED_COLORS),
    )
    stamp = asset_registry.impression(system)
    entry = asset_registry.get("species", key)
    if (entry and not asset_registry.stale(entry, stamp)) or asset_registry.rejected(f"species:{key}", stamp):
        return made
    asked = f"Bicho: {said}"
    for _ in range(1 + blueprint.MAX_RETRIES):
        answer = _ask(llm, system, asked, _SPECIES_SCHEMA) or {}
        raw = answer.get("parts") if isinstance(answer.get("parts"), dict) else {}
        parts = species._parts(raw)
        # Valor fora das listas não é descartado calado: volta para o modelo corrigir.
        wrong = [f'{k}="{str(raw[k])[:30]}" (use {"|".join(species.PARTS[k])})' for k in species.PARTS if raw.get(k) and k not in parts]
        if not answer or not wrong:
            break
        asked = f"Bicho: {said}. Valores fora da lista: {'; '.join(wrong[:4])}. Devolva o JSON inteiro só com valores das listas."
    plan = answer.get("body_plan")
    if plan not in GENERATED_PLANS or not parts.get("fur_color") or not parts.get("head_shape"):
        if plan:
            asset_registry.reject(f"species:{key}", stamp)
        return made
    row: Dict[str, Any] = {"body_plan": plan, "words": rf"{re.escape(said)}(?:s|es)?", "parts": parts}
    if plan in ("quadruped", "animal_biped"):
        row["size_class"] = answer.get("size_class") if answer.get("size_class") in species.SIZE_CLASSES else "medium"
    asset_registry.put("species", key, row, "species_sheet", generator=stamp)
    return key


def _detected(narration: str, llm: Llm) -> Dict[str, Any]:
    """Lugar e bichos que as palavras-chave não pegam; a resposta (vazia também) fica guardada pela fala."""
    return _read("detect", _DETECT_SYSTEM, narration, llm, _DETECT_SCHEMA)


def translate(name: Any, llm: Optional[Llm]) -> str:
    """Nome em inglês de um objeto fora do léxico, ou vazio."""
    said = " ".join(str(name or "").replace("_", " ").split()).lower()[:60]
    if not said or not llm:
        return ""
    english = _read("translate", _TRANSLATE_SYSTEM, said, llm, _TRANSLATE_SCHEMA).get("en")
    return canonical_prop(english) if isinstance(english, str) else ""


def _drawable(kind: str) -> bool:
    return kind in asset_resolver.NATIVE_3D or kind in asset_resolver.NATIVE_2D or kind in ICONS or bool(blueprint.cached(kind)) or bool(resolve_icon(kind))


def _free_spot(props: List[Dict[str, Any]]) -> str:
    used = [p.get("x") for p in props]
    return next((s for s in _SPOTS if s not in used), "right")


def _classify_cast(script: Dict[str, Any], llm: Optional[Llm]) -> Dict[str, str]:
    """Bíblia sem objetos e com os bichos marcados; devolve `{id: nome}` do que era objeto."""
    story = " ".join(str(s.get("narration") or "") for s in script.get("scenes") or [] if isinstance(s, dict))
    bible: List[Dict[str, Any]] = []
    objects: Dict[str, str] = {}
    for member in script.get("cast_bible") or []:
        actor_id, name = str(member.get("actor_id") or ""), str(member.get("name") or member.get("actor_id") or "")
        if entities.is_thing(actor_id, story) or entities.is_thing(name, story):
            objects[actor_id] = name
            continue
        words = re.findall(r"[a-z]+", species.fold(f"{actor_id} {name}"))
        known = any(entities.is_person_word(w) or entities.fauna_of(w) or species.species_of(w) for w in words)
        if llm and words and not known and member.get("species") in (None, "", "human"):
            told = _read("classify", _CLASSIFY_SYSTEM, f"Personagem: {name}", llm, _CLASSIFY_SCHEMA)
            word = species.fold(told.get("word")).strip()
            # O modelo só vale quando aponta uma palavra que está mesmo no nome.
            if word in words and told.get("kind") == "object":
                objects[actor_id] = name
                continue
            if word in words and told.get("kind") == "animal":
                plan = told.get("body_plan")
                key = ensure_species(word, llm) if plan in GENERATED_PLANS else ""
                member = {**member, "species": key or word}
                if not key:
                    member["body_plan"] = plan if plan in ("bird", "tentacled") else "other"
        bible.append(member)
    if script.get("cast_bible"):
        script["cast_bible"] = bible
    return objects


def _unseat(stage: Dict[str, Any], objects: Dict[str, str]) -> None:
    """Ator que era objeto vira peça de cena; sem ninguém sobrando, o plano é do objeto."""
    actors = [a for a in stage.get("actors") or [] if isinstance(a, dict)]
    gone = [a for a in actors if a.get("id") in objects]
    if not gone:
        return
    stage["actors"] = [a for a in actors if a not in gone] or [
        {"id": "plano_objeto", "role": "extra", "scale": 0.9, "start_at": "center", "hidden": True}]
    stage["actions"] = [a for a in stage.get("actions") or [] if a.get("actor") not in objects]
    stage["camera"] = [{k: v for k, v in c.items() if not (k in ("target", "actor") and v in objects)} for c in stage.get("camera") or []]
    props = list(stage.get("props") or [])
    for actor in gone:
        # `relogio_quebrado` chamado "Relógio de Bolso" é o de bolso, não o de parede.
        named = canonical_prop(objects[actor["id"]])
        kind = named if is_known_prop(named) else canonical_prop(actor["id"])
        if len(props) < 4 and not any(canonical_prop(p.get("kind")) == kind for p in props):
            props.append({"id": kind, "kind": kind, "x": _free_spot(props)})
    if props:
        stage["props"] = props


def _theme_home(theme: Any, llm: Optional[Llm]) -> str:
    """Id do lugar que o tema afirma e a tabela não tem; vazio se não há ou não dá para montar."""
    stated = places.theme_place(theme)
    if not stated or places.classify(stated) not in ("unknown", *places.dynamic()):
        return ""
    return ensure_place(stated, llm)


def _ensure_props(stage: Dict[str, Any], narration: str, listed: List[Dict[str, Any]], llm: Llm) -> None:
    """Objeto fora do léxico ganha o nome em inglês que o resolver entende; o que a mão pega na fala não some."""
    props = list(stage.get("props") or [])
    for prop in props:
        kind = canonical_prop(prop.get("kind"))
        if kind and not is_known_prop(kind) and not _drawable(kind):
            prop["kind"] = translate(kind, llm) or prop["kind"]
    actors = [a for a in stage.get("actors") or [] if isinstance(a, dict) and not a.get("hidden")]
    for actor in actors:
        kind = canonical_prop(actor.get("prop_in_hand"))
        if kind and not is_known_prop(kind) and not _drawable(kind):
            actor["prop_in_hand"] = translate(kind, llm) or actor["prop_in_hand"]
    # Objeto de que a história trata e que o estúdio não desenha: é desenhado agora, antes da trava conferir.
    for item in sm.scene_props(narration):
        kind = item["name_en"]
        if kind in sm.STORY_OBJECTS and not _drawable(kind) and not asset_resolver.find_asset(kind):
            blueprint.obtain(kind, llm)
    # Objeto que o manifesto viu alguém manusear e que o léxico não conhece.
    for item in listed:
        kind = canonical_prop(item.get("name_en"))
        if (kind and kind not in dict(sm._OBJECTS) and sm.handled_verb(str(item.get("evidence"))) and len(props) < 4
                and not any(canonical_prop(p.get("kind")) == kind for p in props)
                and not any(canonical_prop(a.get("prop_in_hand")) == kind for a in actors)):
            props.append({"id": kind, "kind": kind, "x": _free_spot(props)})
    # "Gira a manivela": o complemento que o léxico não conhece vai para a mão de quem age.
    for sentence in sm.sentences(narration):
        noun = sm.unknown_object(sentence)
        if not noun or sm.objects_in(sentence) or sm.recoverable(noun) or not actors or actors[0].get("prop_in_hand"):
            continue
        kind = translate(noun, llm)
        if kind and (_drawable(kind) or asset_resolver.find_asset(kind) or blueprint.obtain(kind, llm)):
            actors[0]["prop_in_hand"] = kind
    if props:
        stage["props"] = props


def ensure_assets(script: Dict[str, Any], llm: Optional[Llm] = None) -> Dict[str, Any]:
    """Cópia do roteiro com lugares, fichas de bichos e nomes de objetos resolvidos."""
    out = copy.deepcopy(script)
    manifest = {str(m.get("scene")): m for m in out.get("semantic_manifest") or [] if isinstance(m, dict)}
    objects = _classify_cast(out, llm)
    # Bicho que a história cita e a tabela não tem ganha ficha; sem ela, fica marcado e bloqueia em C1.
    for row in species.story_of(out):
        if row["species"] != "human" and row["species"] not in species.table():
            ensure_species(row["species"], llm)
    home = _theme_home(out.get("tema"), llm)
    for index, scene in enumerate(out.get("scenes") or []):
        if not isinstance(scene, dict):
            continue
        narration = str(scene.get("narration") or "")
        visual = scene.get("visual_elements") or {}
        stage = visual.get("stage")
        if not isinstance(stage, dict):
            continue
        _unseat(stage, objects)
        listed = manifest.get(str(scene.get("id") or f"cena_{index + 1}")) or {}
        asked = str((stage.get("set_3d") or {}).get("place") or "") or str((listed.get("place") or {}).get("name") or "")
        described = places.custom(narration)
        if described:
            at = places.fold(narration).find(described)
            if len(places.fold(narration)) == len(narration):
                described = narration[at:at + len(described)].lower()
        lexical = places.named(narration) or (not described and places.other_place(narration))
        seen = _detected(narration, llm) if llm and narration else {}
        world = str(stage.get("world") or "")
        if not lexical:
            name = described or asked or ("" if home else str(seen.get("place") or ""))
            place = ensure_place(name, llm) if name else "" if places.other_place(narration) else home
            # Lugar dito com todas as letras vale mais que o mundo que a direção escolheu.
            allowed = world not in _LESSON if described else world in ("", "room", "dark_reveal", "street")
            if place in places.dynamic() and allowed:
                stage.pop("backdrop", None)
                stage["set_3d"] = places.set_for(place)
                if stage["set_3d"]["shell"] in places.INDOOR_SHELLS:
                    stage["world"] = "room"
        for animal in seen.get("animals") or []:
            if not entities.is_thing(animal):
                ensure_species(str(animal), llm)
        for actor in stage.get("actors") or []:
            if not isinstance(actor, dict) or not actor.get("species"):
                continue
            key = ensure_species(str(actor["species"]), llm)
            # O contrato marca bicho sem ficha como `other`: a ficha gerada passa a valer.
            if key and key in asset_registry.entries("species") and actor.get("body_plan") in (None, "", "other"):
                actor["species"] = key
                actor.pop("body_plan", None)
                actor.pop("parts", None)
        if llm:
            _ensure_props(stage, narration, listed.get("props") or [], llm)
            kinds = [p.get("kind") for p in stage.get("props") or []] + [a.get("prop_in_hand") for a in stage.get("actors") or []]
            drawings = icon_paths([k for k in kinds if k], visual.get("icon_paths"))
            if drawings:
                visual["icon_paths"] = {**(visual.get("icon_paths") or {}), **drawings}
    return out
