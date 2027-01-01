"""Lugar e espécie que as tabelas não têm: o LLM preenche um esquema fechado, o código valida e o registro guarda.

Roda antes da trava de lógica. Sem `llm`, só o que já está no registro vale. O que não passa na validação fica de fora,
e a trava bloqueia com o motivo (C1). Aves e tentaculados nunca são gerados.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import os
import re
from typing import Any, Dict, List, Optional

from core.video_factory import asset_registry, blueprint, places, species
from core.video_factory.blueprint import Llm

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


def pipeline_llm() -> Optional[Llm]:
    """LLM local do render; `VF_ON_DEMAND_LLM=0` deixa valer só o que já está no registro."""
    return None if (os.environ.get("VF_ON_DEMAND_LLM") or "").strip() == "0" else default_llm


def default_llm(messages: List[Dict[str, str]]) -> str:
    from core.video_factory.script_generator import call_llm_chat

    return call_llm_chat(messages, temperature=0.2, timeout=180)


def _ask(llm: Llm, system: str, user: str) -> Dict[str, Any]:
    try:
        reply = llm([{"role": "system", "content": system}, {"role": "user", "content": user}])
        found = re.search(r"\{.*\}", str(reply), re.S)
        data = json.loads(found.group(0)) if found else {}
    except Exception as exc:  # LLM fora do ar ou resposta ilegível: a trava decide
        logger.warning("Geração sob demanda sem resposta: %s", exc)
        return {}
    return data if isinstance(data, dict) else {}


def _luminance(color: str) -> float:
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(a: str, b: str) -> float:
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def validate_place(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Linha de lugar no formato de `places.json`, sem as âncoras novas ainda desenhadas; None se fugir do esquema."""
    palette = raw.get("palette") if isinstance(raw.get("palette"), dict) else {}
    colors = {k: str(palette.get(k) or "").upper() for k in places.PALETTE_KEYS}
    if raw.get("shell") not in places.SHELLS or raw.get("lighting") not in places.LIGHTING:
        return None
    if not all(re.fullmatch(r"#[0-9A-F]{6}", c) for c in colors.values()):
        return None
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
    if known in places.all_places():
        return known
    key = asset_registry.concept_key(name)
    if not llm or not key or known != "unknown":
        return ""
    label = " ".join(str(name).split())[:40]
    system = _PLACE_SYSTEM.format(
        shells="|".join(places.SHELLS), lights="|".join(places.LIGHTING), slots="|".join(places.SLOTS), known=", ".join(places.ANCHOR_KINDS))
    row, asked = None, f"Lugar: {label}"
    for _ in range(1 + blueprint.MAX_RETRIES):
        answer = _ask(llm, system, asked)
        if not answer:
            break
        row = validate_place(answer)
        if row:
            break
        asked = f"Lugar: {label}. A resposta anterior fugiu do formato ou ficou sem contraste: siga o formato à risca."
    if not row:
        return ""
    drawn = [
        [kind, slot] for kind, slot in row["anchors"]
        if kind in places.ANCHOR_KINDS or blueprint.obtain(kind, llm, f"Móvel ou equipamento de cenário de {label}. Use size_class furniture.")
    ]
    if len(drawn) < places.MIN_ANCHORS:
        return ""
    asset_registry.put("place", key, {**row, "anchors": drawn, "label": label}, "dynamic_place")
    return key


def unsupported_animal(word: str) -> bool:
    return bool(re.search(rf"\b(?:{_UNSUPPORTED})\b", species.fold(word)))


def ensure_species(word: str, llm: Optional[Llm]) -> str:
    """Id da espécie na tabela ou no registro; gera ficha só para plano corporal que o estúdio monta."""
    said = species.fold(word).strip()
    found = species.species_of(said) or species.ALIASES.get(said, "")
    key = asset_registry.concept_key(said)
    if found or key in species.table():
        return found or key
    if not llm or not key or unsupported_animal(said):
        return ""
    system = _SPECIES_SYSTEM.format(
        sizes="|".join(species.SIZE_CLASSES),
        parts=", ".join(f'"{k}": "{"|".join(v)}"' for k, v in species.PARTS.items()),
        colors=", ".join(f'"{k}": "#RRGGBB"' for k in species.PART_COLORS),
    )
    asked = f"Bicho: {said}"
    for _ in range(1 + blueprint.MAX_RETRIES):
        answer = _ask(llm, system, asked)
        raw = answer.get("parts") if isinstance(answer.get("parts"), dict) else {}
        parts = species._parts(raw)
        # Valor fora das listas não é descartado calado: volta para o modelo corrigir.
        wrong = [f'{k}="{str(raw[k])[:30]}" (use {"|".join(species.PARTS[k])})' for k in species.PARTS if raw.get(k) and k not in parts]
        if not answer or not wrong:
            break
        asked = f"Bicho: {said}. Valores fora da lista: {'; '.join(wrong[:4])}. Devolva o JSON inteiro só com valores das listas."
    plan = answer.get("body_plan")
    if plan not in GENERATED_PLANS or not parts.get("fur_color") or not parts.get("head_shape"):
        return ""
    row: Dict[str, Any] = {"body_plan": plan, "words": rf"{re.escape(said)}s?", "parts": parts}
    if plan == "quadruped":
        row["size_class"] = answer.get("size_class") if answer.get("size_class") in species.SIZE_CLASSES else "medium"
    asset_registry.put("species", key, row, "species_sheet")
    return key


def _detected(narration: str, llm: Llm) -> Dict[str, Any]:
    """Lugar e bichos que as palavras-chave não pegam; a resposta fica guardada pelo hash da fala."""
    path = asset_registry.generated_dir() / "detect" / f"{hashlib.sha256(narration.encode('utf-8')).hexdigest()[:16]}.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    answer = _ask(llm, _DETECT_SYSTEM, narration)
    if answer:
        try:
            asset_registry.write_json(path, answer)
        except OSError as exc:
            logger.warning("Leitura da fala não guardada: %s", exc)
    return answer


def ensure_assets(script: Dict[str, Any], llm: Optional[Llm] = None) -> Dict[str, Any]:
    """Cópia do roteiro com os lugares novos montados e as fichas de bichos novos no registro."""
    out = copy.deepcopy(script)
    manifest = {str(m.get("scene")): m for m in out.get("semantic_manifest") or [] if isinstance(m, dict)}
    for index, scene in enumerate(out.get("scenes") or []):
        if not isinstance(scene, dict):
            continue
        narration = str(scene.get("narration") or "")
        stage = (scene.get("visual_elements") or {}).get("stage")
        if not isinstance(stage, dict):
            continue
        listed = (manifest.get(str(scene.get("id") or f"cena_{index + 1}")) or {}).get("place") or {}
        asked = str((stage.get("set_3d") or {}).get("place") or "") or str(listed.get("name") or "")
        lexical = places.named(narration) or places.other_place(narration)
        seen = _detected(narration, llm) if llm and narration else {}
        if not lexical:
            name = asked or str(seen.get("place") or "")
            place = ensure_place(name, llm) if name else ""
            if place in places.dynamic() and str(stage.get("world") or "") in ("", "room", "dark_reveal", "street"):
                stage.pop("backdrop", None)
                stage["set_3d"] = places.set_for(place)
                if stage["set_3d"]["shell"] in places.INDOOR_SHELLS:
                    stage["world"] = "room"
        for animal in seen.get("animals") or []:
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
    return out
