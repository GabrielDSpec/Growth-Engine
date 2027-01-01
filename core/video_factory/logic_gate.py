"""Trava de lógica do roteiro, determinística e sem rede, antes de gastar voz e render.

- T1: abreviação não encerra frase; fala cortada numa abreviação é reprovada.
- T2: nenhuma cena vazia nem abaixo de 70% do mínimo de palavras da etapa.
- T3: o clímax ou o desfecho responde ao título, com o sujeito e um fato do blueprint.
- T4: manchete na tela nunca é rótulo interno de estrutura.

Ações: `R` repara aqui mesmo; `G` pede nova redação focada (o planner tenta `MAX_GATE_RETRIES` vezes);
`B` bloqueia o job com o motivo. Quem não tem LLM à mão trata `G` como `B`.
"""

import hashlib
import json
import os
import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.video_factory import places
from core.video_factory.prop_names import canonical_prop
from core.video_factory.species import apply_sheets, gender_conflicts

MAX_GATE_RETRIES = 2
REPORT_FILENAME = "gate_report.json"
BLOCKED_STATUS = "blocked"


def _plain(text: Any) -> str:
    value = unicodedata.normalize("NFD", str(text or "").lower())
    return "".join(c for c in value if unicodedata.category(c) != "Mn")


# ---------------------------------------------------------------------------
# T1 — frases
# ---------------------------------------------------------------------------

_TITLES = r"dr|dra|sr|sra|prof|profa|av|st|mr|mrs"
_NOT_AN_END = re.compile(
    rf"(?:^|[\s(\[\"'“‘])(?:(?i:{_TITLES}|etc|nº|n°|p\.\s?ex|p)\.|(?i:p\.)\s?(?i:ex)\.|[A-ZÀ-Ý]\.)$"
)
_CUT_OFF = re.compile(rf"(?:^|\s)(?:{_TITLES})\.$", re.IGNORECASE)


def merge_abbreviations(pieces: Sequence[str]) -> List[str]:
    """Junta de volta o que foi cortado depois de uma abreviação ou inicial."""
    out: List[str] = []
    for piece in pieces:
        if out and _NOT_AN_END.search(out[-1]):
            out[-1] = f"{out[-1]} {piece}"
        else:
            out.append(piece)
    return out


def split_sentences(text: Any) -> List[str]:
    return merge_abbreviations([p for p in re.split(r"(?<=[.!?…])\s+", str(text or "").strip()) if p])


def is_truncated(narration: Any) -> bool:
    """A fala termina numa abreviação de tratamento: o resto foi cortado."""
    return bool(_CUT_OFF.search(str(narration or "").strip()))


# ---------------------------------------------------------------------------
# T4 — manchetes
# ---------------------------------------------------------------------------

_STRUCTURE = (
    r"gancho|climax|desfecho|introducao|contexto|complicacao|virada|abertura|resultado|conclusao|cta|loop|objetivo|objecao|payoff"
)
_INTERNAL_HEADLINES = tuple(re.compile(p) for p in (
    rf"^(?:o |a )?(?:{_STRUCTURE})(?: (?:aberto|aberta|fechado|final|principal|inicial|questionado|revelado))?$",
    r"^loop (?:aberto|fechado)\b",
    r"^objetivo \w+$",
    r"^ponte(?: de \w+)?$",
    r"^(?:entrega|chamada|resposta) final$",
    r"^chamada (?:para|a) (?:a )?acao$",
    r"^cta\b|\bcta$",
    r"^(?:primeiro|segundo|outro) valor$",
    r"^abertura do outro$",
    r"^responde\b.*\bobjecao$",
    r"^cena \d+$",
))
_LABEL_PREFIX = re.compile(
    r"^\s*(?:\d+\s*[.)-]\s*)?(?:gancho|cl[ií]max|desfecho|introdu[cç][aã]o|loop|ponte|cta|objetivo|resultado|chamada final|entrega final)\s*[:–—|-]\s*",
    re.IGNORECASE,
)
_DANGLING = frozenset("a o as os um uma de da do das dos e em no na nos nas que se sem com para por sobre ao à mas seu sua".split())


def _headline_key(text: Any) -> str:
    plain = re.sub(r"^\s*\d+\s*[.)-]\s*", "", _plain(text))
    return " ".join(re.findall(r"[a-z0-9]+", plain))


def headline_is_internal(headline: Any) -> bool:
    key = _headline_key(headline)
    return bool(key) and any(p.search(key) for p in _INTERNAL_HEADLINES)


def _headline_from(narration: Any, title: Any) -> str:
    for source in (narration, title):
        if is_truncated(source):
            continue
        sentences = split_sentences(source)
        words = re.split(r"[,;:]", sentences[0])[0].split()[:5] if sentences else []
        while words and _plain(words[-1].strip(".!?…")) in _DANGLING:
            words.pop()
        text = " ".join(words).rstrip(".!?…")
        if len(words) >= 2 and not headline_is_internal(text):
            return text[0].upper() + text[1:]
    return ""


def sanitize_headline(headline: Any, narration: Any, title: Any = "") -> str:
    """A manchete como está, sem o rótulo na frente, ou uma nova tirada da fala."""
    text = str(headline or "").strip()
    stripped = _LABEL_PREFIX.sub("", text).strip()
    if stripped and stripped != text and not headline_is_internal(stripped):
        return stripped
    return _headline_from(narration, title) if headline_is_internal(text) else text


def sanitize_stage_cameras(script: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """V3: close na maçaneta sem porta em cena vira `closeup`. Não altera o roteiro recebido."""
    repairs: List[Dict[str, Any]] = []
    scenes: List[Any] = []
    for index, scene in enumerate(script.get("scenes") or []):
        visual = scene.get("visual_elements") if isinstance(scene, dict) else None
        stage = visual.get("stage") if isinstance(visual, dict) else None
        if isinstance(stage, dict) and not any(canonical_prop(p.get("kind")) == "door" for p in stage.get("props") or [] if isinstance(p, dict)):
            camera = stage.get("camera") or []
            if any(c.get("shot") == "detail_handle" for c in camera):
                ids = [a.get("id") for a in stage.get("actors") or []]
                fixed = [
                    {**c, "shot": "closeup", "target": c.get("target") if c.get("target") in ids else (ids[0] if ids else None)}
                    if c.get("shot") == "detail_handle" else c
                    for c in camera
                ]
                scene = {**scene, "visual_elements": {**visual, "stage": {**stage, "camera": fixed}}}
                repairs.append({"code": "V3", "action": "R", "scene": str(scene.get("id") or f"cena_{index + 1}"), "reason": "close na maçaneta sem porta virou closeup"})
        scenes.append(scene)
    return {**script, "scenes": scenes}, repairs


def sanitize_headlines(script: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """`(roteiro com manchetes limpas, reparos)`. Não altera o roteiro recebido."""
    title = str(script.get("title") or "").strip()
    repairs: List[Dict[str, Any]] = []
    scenes: List[Any] = []
    for index, scene in enumerate(script.get("scenes") or []):
        if not isinstance(scene, dict):
            scenes.append(scene)
            continue
        scene = dict(scene)
        name = str(scene.get("id") or f"cena_{index + 1}")
        visual = scene.get("visual_elements") if isinstance(scene.get("visual_elements"), dict) else None
        seen = []
        for holder in (scene, visual):
            old = str((holder or {}).get("headline") or "").strip()
            if not old:
                continue
            new = sanitize_headline(old, scene.get("narration"), title)
            if new == old:
                continue
            if holder is visual:
                visual = {**visual, "headline": new, "highlight_words": []}
                scene["visual_elements"] = visual
            else:
                scene["headline"] = new
            if old not in seen:
                seen.append(old)
                repairs.append({"code": "T4", "action": "R", "scene": name, "reason": f"manchete interna “{old}” trocada por “{new}”"})
        scenes.append(scene)
    return {**script, "scenes": scenes}, repairs


# ---------------------------------------------------------------------------
# T2 e T3
# ---------------------------------------------------------------------------

# Onde a história tem de responder ao título.
_ANSWER_KEYS = ("valor_2", "resultado", "climax", "desfecho")
_CALL_TO_ACTION = re.compile(r"\b(deixe|deixa|comente|conta aqui|conte)\b.*\bcomentarios?\b|\bsiga o canal\b|\bse inscreva\b")
# Pergunta ou convite grudado na frase anterior, sem ponto.
_GLUED = re.compile(r"\s+(?=(?:Quais|Qual|Deixe|Comente|E você)\b)")
_COMMON = frozenset(
    "para como quando porque pelo pela esse essa isso este esta mais menos muito sobre entre depois antes tambem ainda apenas "
    "todo toda cada quem qual onde sera estava foram fazer tudo nada mesmo outro outra".split()
)


def _stems(text: Any) -> set:
    return {w[:5] for w in re.findall(r"[a-z0-9]+", _plain(text)) if len(w) > 3 and w not in _COMMON}


def _statements(narration: Any) -> str:
    """Só o que a fala afirma: pergunta ao espectador e pedido de comentário não respondem nada."""
    parts = [piece for sentence in split_sentences(narration) for piece in _GLUED.split(sentence)]
    return " ".join(p for p in parts if not p.rstrip().endswith("?") and not _CALL_TO_ACTION.search(_plain(p)))


def _scene_key(scene: Dict[str, Any]) -> str:
    return str((scene.get("step") or {}).get("key") or "")


def answer_faults(script: Dict[str, Any]) -> List[str]:
    """T3: o que falta para o clímax ou desfecho responder ao gancho do título."""
    blueprint = script.get("blueprint") or {}
    scenes = [s for s in script.get("scenes") or [] if isinstance(s, dict)]
    answering = [s for s in scenes if _scene_key(s) in _ANSWER_KEYS]
    if not blueprint or not answering:
        return []
    said = _stems(" ".join(_statements(s.get("narration")) for s in answering))
    cast = script.get("cast_bible") or blueprint.get("cast_bible") or []
    hero = next((c for c in cast if c.get("role") == "hero"), cast[0] if cast else {})
    title = _stems(script.get("title"))
    subject = _stems(f"{hero.get('actor_id', '')} {hero.get('name', '')}") | title
    faults = []
    if subject and not subject & said:
        faults.append("o desfecho não afirma nada sobre o sujeito do título: " + str(hero.get("name") or script.get("title")))
    # Palavra que o título ou a própria pergunta já diziam não é resposta.
    known = subject | _stems(blueprint.get("open_loop"))
    facts = [str(f) for f in [blueprint.get("secret_reveal"), *(blueprint.get("facts_anchor") or [])] if f]
    wanted = [(fact, _stems(fact) - known) for fact in facts]
    wanted = [(fact, stems) for fact, stems in wanted if stems]
    if wanted and not any(len(stems & said) >= min(2, len(stems)) for _, stems in wanted):
        faults.append("o desfecho não traz nenhum fato concreto do blueprint; afirme um destes: " + " | ".join(f for f, _ in wanted[:3]))
    return faults


def word_floors(script: Dict[str, Any]) -> List[int]:
    """Mínimo de palavras de cada cena: 70% do orçamento da etapa no roteiro planejado; nos demais, só não pode ser vazia."""
    from core.video_factory.script_planner import DURATION_PROFILES, STEPS, step_budgets

    scenes = script.get("scenes") or []
    structure, profile = script.get("script_structure"), script.get("duration_profile")
    if structure not in STEPS or profile not in DURATION_PROFILES:
        return [2] * len(scenes)
    budgets = step_budgets(structure, profile)
    by_key = {step[0]: round(budgets[i][0] * 0.7) for i, step in enumerate(STEPS[structure])}
    return [by_key.get(_scene_key(s), 2) if isinstance(s, dict) else 2 for s in scenes]


def evaluate(script: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Falhas de T1, T2 e T3, sem alterar nada."""
    findings: List[Dict[str, Any]] = []
    floors = word_floors(script)
    scenes = script.get("scenes") or []

    def add(code: str, action: str, index: int, reason: str) -> None:
        scene = scenes[index] if isinstance(scenes[index], dict) else {}
        findings.append({"code": code, "action": action, "index": index, "scene": str(scene.get("id") or f"cena_{index + 1}"), "reason": reason})

    for index, scene in enumerate(scenes):
        narration = str((scene or {}).get("narration") or "").strip() if isinstance(scene, dict) else ""
        words, floor = len(narration.split()), floors[index]
        if is_truncated(narration):
            add("T1", "G", index, f"fala cortada numa abreviação: “{narration[-40:]}”")
        if words < max(2, floor):
            add("T2", "G", index, f"fala vazia ou curta demais: {words} palavra(s), mínimo {max(2, floor)}")
    for index, reason in gender_conflicts(script):
        if scenes:
            add("C3", "G", index, reason)
    faults = answer_faults(script)
    if faults:
        index = max(i for i, s in enumerate(scenes) if isinstance(s, dict) and _scene_key(s) in _ANSWER_KEYS)
        for fault in faults:
            add("T3", "G", index, fault)
    return findings


# ---------------------------------------------------------------------------
# V1 (mãos ocupadas) e C1/C2 (fidelidade do elenco, só aviso)
# ---------------------------------------------------------------------------

_SMALL_EXCLUDED = ("door", "table", "chair", "bed", "payphone", "tv", "control_panel", "mirror", "clock", "lamp", "crate", "chest")
_GENERIC_GESTURES = ("idle", "explain", "point", "look_down")
_SPOTS = ("center_right", "right", "center_left", "left", "center")


def _word(narration: str, kind: str) -> Dict[str, str]:
    from core.video_factory.semantic_manifest import HOLD_VERBS, WRITE_VERBS, fold

    for token in narration.split():
        if re.search(WRITE_VERBS if kind == "write" else HOLD_VERBS, fold(token)):
            return {"at_word": re.sub(r"[^\w-]+", "", token)}
    return {}


def _bind_scene(stage: Dict[str, Any], narration: str) -> Tuple[Dict[str, Any], List[str], str]:
    """`(palco com os objetos nos encaixes, o que foi ligado, motivo do bloqueio)`."""
    from core.video_factory import semantic_manifest as sm

    actors = [dict(a) for a in stage.get("actors") or [] if isinstance(a, dict)]
    actions = [dict(a) for a in stage.get("actions") or [] if isinstance(a, dict)]
    props = [dict(p) for p in stage.get("props") or [] if isinstance(p, dict)]
    # Plano só de objeto: não há mão para ocupar.
    if actors and all(a.get("hidden") for a in actors):
        return stage, [], ""
    inspects = [a for a in actions if a.get("do") == "inspect_prop"]
    verbs = [v for v in (sm.handled_verb(s) for s in sm.sentences(narration)) if v]
    if not actors or not (verbs or inspects):
        return stage, [], ""
    done: List[str] = []
    lead = next((a for a in actors if inspects and a.get("id") == inspects[0].get("actor")), actors[0])
    wanted = [p for p in sm.scene_props(narration) if p["action"]]
    for sentence in sm.sentences(narration):
        noun = sm.unknown_object(sentence)
        if noun and not sm.objects_in(sentence) and sm.recoverable(noun):
            wanted.append({"name_en": sm.recoverable(noun), "socket": "hand", "action": "hold"})

    def same(prop: Dict[str, Any], kind: str) -> bool:
        return canonical_prop(prop.get("kind") or prop.get("id")) == kind

    def gesture(target: Dict[str, Any], verb: str) -> None:
        names = (target.get("id"), target.get("kind"))
        if any(a.get("target_prop") in names for a in actions):
            return
        new = {"actor": lead.get("id"), "do": "inspect_prop", "target_prop": target["id"], **_word(narration, verb)}
        spare = next((i for i, a in enumerate(actions) if a.get("actor") == lead.get("id") and not a.get("target_prop")
                      and a.get("do") in (*_GENERIC_GESTURES, "inspect_prop")), None)
        if spare is None:
            actions.append(new)
        else:
            actions[spare] = new

    # Papel primeiro na mesa, depois o que fica na mão: o gesto de examinar aponta para a mesa.
    for item in sorted(wanted, key=lambda p: p["socket"] != "hand"):
        kind, socket = item["name_en"], item["socket"]
        if socket == "hand":
            held = canonical_prop(lead.get("prop_in_hand")) if lead.get("prop_in_hand") else ""
            if held == kind:
                continue
            if held and any(p["name_en"] == held and p["socket"] == "hand" for p in wanted):
                socket = "table"
            else:
                lead["prop_in_hand"] = kind
                gone = [p for p in props if same(p, kind)]
                props = [p for p in props if p not in gone]
                for action in actions:
                    if any(action.get("target_prop") in (p.get("id"), p.get("kind")) for p in gone):
                        del action["target_prop"]
                done.append(f"{kind} na mão de {lead.get('id')}")
                continue
        found = next((p for p in props if same(p, kind)), None)
        if found is None:
            used = [p.get("x") for p in props]
            found = {"id": kind, "kind": kind, "x": next((s for s in _SPOTS if s not in used and s != lead.get("start_at")), "right")}
            props.insert(0, found)
            done.append(f"{kind} em cena ({socket})")
        found.setdefault("id", kind)
        if found.get("socket") != socket:
            found["socket"] = socket
            done.append(f"{kind} preso ao encaixe {socket}")
        gesture(found, "write" if item["action"] == "write" else "hold")

    # Só com o objeto na mão, o gesto de examinar é o que o levanta para a câmera.
    if done and any(p["socket"] == "hand" for p in wanted) and not any(a.get("do") == "inspect_prop" and a.get("actor") == lead.get("id") for a in actions):
        spare = next((i for i, a in enumerate(actions) if a.get("actor") == lead.get("id") and a.get("do") in _GENERIC_GESTURES), None)
        if spare is not None:
            actions[spare] = {"actor": lead.get("id"), "do": "inspect_prop", **_word(narration, "hold")}

    # `inspect_prop` que já tinha alvo: objeto pequeno ganha a mesa; móvel e peça de parede já têm o seu lugar.
    for action in actions:
        if action.get("do") != "inspect_prop" or not action.get("target_prop"):
            continue
        target = next((p for p in props if action["target_prop"] in (p.get("id"), p.get("kind"))), None)
        if target is not None and not target.get("socket"):
            kind = canonical_prop(target.get("kind") or target.get("id"))
            if kind not in _SMALL_EXCLUDED:
                target["socket"] = "table"
                done.append(f"{kind} preso ao encaixe table")

    # Baú, porta, telefone: móvel não vai para a mão; quem age examina o que está no palco.
    said_here = [p for p in sm.scene_props(narration) if p["socket"] == "floor"]
    for item in said_here:
        found = next((p for p in props if same(p, item["name_en"])), None)
        if found is not None and verbs:
            found.setdefault("id", item["name_en"])
            before = len(actions), [a.get("target_prop") for a in actions]
            gesture(found, "hold")
            if before != (len(actions), [a.get("target_prop") for a in actions]):
                done.append(f"gesto voltado para {item['name_en']}")

    aimed = {a.get("target_prop") for a in inspects + actions if a.get("target_prop")}
    busy = any(a.get("prop_in_hand") for a in actors) or any(p.get("socket") or p.get("id") in aimed or p.get("kind") in aimed for p in props)
    if not busy:
        unknown = next((n for n in (sm.unknown_object(s) for s in sm.sentences(narration)) if n), "")
        if unknown:
            return stage, [], f"a fala manda manusear “{unknown}”, que o estúdio não sabe desenhar: mãos vazias"
        if any(not a.get("target_prop") for a in inspects):
            return stage, [], "ação de examinar objeto sem nenhum objeto em cena"
        return stage, [], ""
    if not done:
        return stage, [], ""
    out = {**stage, "actors": actors, "actions": actions}
    if props:
        out["props"] = props[:4]
    else:
        out.pop("props", None)
    return out, done, ""


def place_story_objects(script: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """V1: o objeto de foco que a fala cita (baú, flor, martelo) está no palco. Não altera a entrada."""
    from core.video_factory import semantic_manifest as sm
    from core.video_factory.icon_resolver import icon_paths

    repairs: List[Dict[str, Any]] = []
    scenes: List[Any] = []
    for index, scene in enumerate(script.get("scenes") or []):
        visual = scene.get("visual_elements") if isinstance(scene, dict) else None
        stage = visual.get("stage") if isinstance(visual, dict) else None
        if isinstance(stage, dict):
            wanted = [p["name_en"] for p in sm.scene_props(scene.get("narration")) if p["name_en"] in sm.STORY_OBJECTS]
            props = [dict(p) for p in stage.get("props") or [] if isinstance(p, dict)]
            done: List[str] = []
            # O relógio do tema é o de bolso, mesmo quando a fala só diz "o relógio".
            themed = any(p["name_en"] == "pocket_watch" for p in sm.scene_props(script.get("tema")))
            if "pocket_watch" in wanted or themed and "parede" not in sm.fold(scene.get("narration")):
                # "Relógio de bolso" não é o relógio de parede que a direção escolheu.
                for prop in props:
                    if canonical_prop(prop.get("kind")) == "clock":
                        prop["kind"] = "pocket_watch"
                        prop["socket"] = "table"
                        done.append("relógio de parede virou relógio de bolso")
            held = {canonical_prop(a.get("prop_in_hand")) for a in stage.get("actors") or [] if a.get("prop_in_hand")}
            for kind in wanted:
                if kind in held or len(props) >= 4 or any(canonical_prop(p.get("kind")) == kind for p in props):
                    continue
                used = [p.get("x") for p in props]
                props.append({"id": kind, "kind": kind, "x": next((s for s in _SPOTS if s not in used), "right")})
                done.append(f"{kind} em cena")
            # Objeto de que a história trata: o palco garante que ele apareça (lado livre, tamanho, profundidade).
            focus = set(wanted) | {p["name_en"] for p in sm.scene_props(script.get("tema")) if p["name_en"] in sm.STORY_OBJECTS}
            marked = False
            for prop in props:
                if canonical_prop(prop.get("kind")) in focus and not prop.get("focus"):
                    prop["focus"] = marked = True
            if marked and not done:
                scene = {**scene, "visual_elements": {**visual, "stage": {**stage, "props": props}}}
            if done:
                drawings = icon_paths([p.get("kind") for p in props], visual.get("icon_paths"))
                visual = {**visual, "stage": {**stage, "props": props}, **({"icon_paths": {**(visual.get("icon_paths") or {}), **drawings}} if drawings else {})}
                scene = {**scene, "visual_elements": visual}
                repairs.append({"code": "V1", "action": "R", "scene": str(scene.get("id") or f"cena_{index + 1}"), "reason": "; ".join(done)})
        scenes.append(scene)
    return {**script, "scenes": scenes}, repairs


def story_object_findings(script: Dict[str, Any]) -> List[Dict[str, Any]]:
    """V1: objeto de foco sem desenho nenhum (nem blueprint, nem ícone) não vira caixa genérica: bloqueia."""
    from core.video_factory import asset_resolver, blueprint
    from core.video_factory.icon_resolver import resolve_icon
    from core.video_factory.style_vocabulary import ICONS

    out: List[Dict[str, Any]] = []
    for index, scene in enumerate(script.get("scenes") or []):
        stage = (((scene or {}).get("visual_elements") or {}).get("stage")) or {}
        for prop in stage.get("props") or []:
            kind = canonical_prop(prop.get("kind"))
            if not prop.get("focus") or kind in asset_resolver.NATIVE_3D or kind in asset_resolver.NATIVE_2D or kind in ICONS:
                continue
            if not (resolve_icon(kind) or blueprint.cached(kind) or asset_resolver.find_asset(kind)):
                out.append({"code": "V1", "action": "B", "index": index, "scene": str(scene.get("id") or f"cena_{index + 1}"),
                            "reason": f"a história trata de “{kind}”, que o estúdio não sabe desenhar"})
    return out


def check_handling(script: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """V1: `(roteiro, reparos, bloqueios)`. Quem manuseia na fala tem o objeto na mão ou na mesa. Não altera a entrada."""
    from core.video_factory.icon_resolver import icon_paths

    repairs: List[Dict[str, Any]] = []
    blocks: List[Dict[str, Any]] = []
    scenes: List[Any] = []
    for index, scene in enumerate(script.get("scenes") or []):
        visual = scene.get("visual_elements") if isinstance(scene, dict) else None
        stage = visual.get("stage") if isinstance(visual, dict) else None
        if isinstance(stage, dict):
            name = str(scene.get("id") or f"cena_{index + 1}")
            fixed, done, reason = _bind_scene(stage, str(scene.get("narration") or ""))
            if reason:
                blocks.append({"code": "V1", "action": "B", "index": index, "scene": name, "reason": reason})
            elif done:
                kinds = [p.get("kind") for p in fixed.get("props") or []] + [a.get("prop_in_hand") for a in fixed.get("actors") or []]
                drawings = icon_paths([k for k in kinds if k], visual.get("icon_paths"))
                visual = {**visual, "stage": fixed, **({"icon_paths": {**(visual.get("icon_paths") or {}), **drawings}} if drawings else {})}
                scene = {**scene, "visual_elements": visual}
                repairs.append({"code": "V1", "action": "R", "scene": name, "reason": "; ".join(done)})
        scenes.append(scene)
    return {**script, "scenes": scenes}, repairs, blocks


def cast_findings(script: Dict[str, Any]) -> List[Dict[str, Any]]:
    """C1 (espécie) e C2 (traços e figurino): o que a história afirma contra a ficha que vai para o renderizador.

    Plano corporal que o estúdio não monta bloqueia (`B`) quando o bicho é personagem da cena; citado de passagem, ou
    ficha incompleta, é aviso (`W`). O cenário é conferido em `place_findings`.
    """
    from core.video_factory import species as sp

    out: List[Dict[str, Any]] = []
    bible = script.get("cast_bible") or []
    story = sp.story_of(script)
    for index, scene in enumerate(script.get("scenes") or []):
        visual = scene.get("visual_elements") if isinstance(scene, dict) else None
        stage = visual.get("stage") if isinstance(visual, dict) else None
        if not isinstance(stage, dict):
            continue
        name = str(scene.get("id") or f"cena_{index + 1}")
        actors = [a for a in stage.get("actors") or [] if isinstance(a, dict)]

        def add(code: str, action: str, reason: str) -> None:
            finding = {"code": code, "action": action, "index": index, "scene": name, "reason": reason}
            if finding not in out:
                out.append(finding)

        for actor in actors:
            plan = actor.get("body_plan")
            if plan and plan not in sp.SUPPORTED_PLANS:
                add("C1", "B", f"{actor.get('id')} é {actor.get('species')} ({plan}): plano corporal sem rig; não vira gente")
        for row in sp.characters([scene.get("narration")], bible):
            member = next((m for m in bible if m.get("actor_id") == row["id"]), None)
            mine = [a for a in actors if sp.character_of(a, [row], bible, len(actors) == 1)]
            if row["species"] != "human":
                if row["body_plan"] not in sp.SUPPORTED_PLANS:
                    if not mine:
                        add("C1", "B" if member else "W", f"{row['species']} ({row['body_plan']}) sem rig: “{row['evidence'][:80]}”")
                elif not any(a.get("species") == row["species"] and a.get("body_plan") == row["body_plan"] for a in actors):
                    add("C1", "W", f"a fala traz {row['species']} e nenhum boneco da cena tem essa ficha: “{row['evidence'][:80]}”")
            whole = next((r for r in story if r["id"] == row["id"]), row)
            for actor in mine:
                missing = [t for t in whole["traits"] if t not in (actor.get("traits") or [])]
                missing += [w for w in whole["wardrobe"] if w not in (actor.get("wardrobe") or [])]
                if missing:
                    add("C2", "W", f"{actor.get('id')}: faltam na ficha {', '.join(missing)}")
            if not mine and (row["traits"] or row["wardrobe"]):
                add("C2", "W", f"{row['id']}: {', '.join([*row['traits'], *row['wardrobe']])} sem boneco correspondente")
    # O bicho sem rig que dá nome à história bloqueia mesmo que nenhuma fala o repita.
    headline = [t for t in (script.get("tema"), script.get("title")) if t]
    if script.get("scenes") and not any(f["code"] == "C1" and f["action"] == "B" for f in out):
        for row in sp.characters(headline, bible):
            if row["species"] != "human" and row["body_plan"] not in sp.SUPPORTED_PLANS:
                first = script["scenes"][0]
                out.append({"code": "C1", "action": "B", "index": 0, "scene": str(first.get("id") or "cena_1"),
                            "reason": f"o tema traz {row['species']} ({row['body_plan']}), sem rig ou ficha: não vira gente"})
    return out


# Mundo que é o próprio lugar (quadro de aula, pacote, rua): nada a montar nem a cobrar.
_PLACE_WORLDS = ("", "room", "dark_reveal")
_LESSON_WORLDS = ("studio_paper", "xray_dark", "split_diagram")
# Lugar gerado para a história vale também sobre os cenários prontos de corredor, quarto e beco.
_PACK_WORLDS = ("nocturnal_alley", "retro_bedroom", "dim_corridor")


def _requested_places(script: Dict[str, Any]) -> List[Tuple[str, str]]:
    """Por cena, `(lugar pedido, nome dito)`. A fala manda; depois o manifesto; sem nenhum, continua o lugar anterior."""
    manifest = {str(m.get("scene")): m for m in script.get("semantic_manifest") or [] if isinstance(m, dict)}
    out: List[Tuple[str, str]] = []
    # O lugar que o tema afirma e o estúdio não tem pronto vale do começo, mesmo que a fala não o repita.
    stated = places.theme_place(script.get("tema"))
    home = places.classify(stated)
    if home == "unknown":
        home = next((k for k in places.story_places() if places.fold(places.all_places()[k]["label"]) == places.fold(stated)), home)
    last = home if home in places.story_places() else ""
    for index, scene in enumerate(script.get("scenes") or []):
        scene = scene if isinstance(scene, dict) else {}
        narration = scene.get("narration")
        said = places.named(narration)
        # Lugar gerado a partir de uma descrição indireta já vem gravado no palco.
        built = str((((scene.get("visual_elements") or {}).get("stage") or {}).get("set_3d") or {}).get("place") or "")
        if not said and built in places.story_places():
            said = built
        listed = (manifest.get(str(scene.get("id") or f"cena_{index + 1}")) or {}).get("place") or {}
        name = said or places.custom(narration) or str(listed.get("name") or "")
        kind = said or places.classify(name)
        # "Na caverna", depois de "caverna de gelo", continua sendo a mesma.
        if last in places.story_places() and kind in ("", "biome"):
            head = places.fold(places.all_places()[last]["label"]).split()[0]
            if re.search(rf"\b{re.escape(head)}\b", places.fold(narration)):
                kind = last
        if kind in places.all_places():
            last = kind
        elif kind or places.other_place(narration):
            last = ""
        if home == "unknown" and not kind and not places.other_place(narration):
            kind, name = home, stated
        out.append((kind if kind == "unknown" else last, name))
    # A abertura que ainda não nomeou o lugar já se passa nele.
    first = next((p for p, _ in out if p in places.story_places()), "")
    for index, (place, name) in enumerate(out):
        if place or not first or places.other_place((script["scenes"][index] or {}).get("narration")):
            break
        out[index] = (first, name)
    return out


def apply_places(script: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Monta `set_3d` das cenas que pedem um lugar de `places.json`, no lugar da sala com sofá. Não altera a entrada."""
    repairs: List[Dict[str, Any]] = []
    scenes: List[Any] = []
    for index, (scene, (place, _)) in enumerate(zip(script.get("scenes") or [], _requested_places(script))):
        visual = scene.get("visual_elements") if isinstance(scene, dict) else None
        stage = visual.get("stage") if isinstance(visual, dict) else None
        if isinstance(stage, dict) and place in places.all_places():
            row = places.all_places()[place]
            worlds = _PLACE_WORLDS if row["shell"] in places.INDOOR_SHELLS else (*_PLACE_WORLDS, "street")
            if place in places.story_places():
                worlds = (*worlds, "street", *_PACK_WORLDS)
            if str(stage.get("world") or "") in worlds and (stage.get("set_3d") or {}).get("place") != place:
                fixed = {k: v for k, v in stage.items() if k != "backdrop"}
                fixed["set_3d"] = places.set_for(place)
                if row["shell"] in places.INDOOR_SHELLS:
                    fixed["world"] = "room"
                scene = {**scene, "visual_elements": {**visual, "stage": fixed}}
                name = str(scene.get("id") or f"cena_{index + 1}")
                repairs.append({"code": "C1", "action": "R", "scene": name, "reason": f"cenário montado por dados: {row['label']}"})
        stage = ((scene.get("visual_elements") or {}).get("stage")) if isinstance(scene, dict) else None
        built = stage.get("set_3d") if isinstance(stage, dict) else None
        if isinstance(built, dict) and built.get("place") in places.all_places() and built.get("anchors"):
            # Roteiro antigo guarda o miolo das peças: ele é refeito pela regra atual do lugar.
            row = places.all_places()[built["place"]]
            anchors = []
            for anchor in built["anchors"]:
                detail = places.surface_detail(anchor.get("kind"), anchor.get("slot"), row["lighting"], row.get("label") or built["place"])
                anchors.append({**anchor, "surface_detail": detail} if detail and anchor.get("surface_detail") not in (None, detail) else anchor)
            if anchors != built["anchors"]:
                scene = {**scene, "visual_elements": {**scene["visual_elements"], "stage": {**stage, "set_3d": {**built, "anchors": anchors}}}}
                repairs.append({"code": "C2", "action": "R", "scene": str(scene.get("id") or f"cena_{index + 1}"), "reason": "miolo das peças de parede ajustado à hora do lugar"})
        scenes.append(scene)
    return {**script, "scenes": scenes}, repairs


def place_findings(script: Dict[str, Any]) -> List[Dict[str, Any]]:
    """C1 (casca) e C2 (âncoras) do cenário: lugar pedido não pode virar sala doméstica nem ficar sem o que o identifica."""
    out: List[Dict[str, Any]] = []
    for index, (scene, (place, said)) in enumerate(zip(script.get("scenes") or [], _requested_places(script))):
        visual = scene.get("visual_elements") if isinstance(scene, dict) else None
        stage = visual.get("stage") if isinstance(visual, dict) else None
        if not isinstance(stage, dict):
            continue
        name = str(scene.get("id") or f"cena_{index + 1}")
        built = stage.get("set_3d") if isinstance(stage.get("set_3d"), dict) else {}
        world = str(stage.get("world") or "")

        def add(code: str, reason: str) -> None:
            out.append({"code": code, "action": "B", "index": index, "scene": name, "reason": reason})

        if place == "unknown":
            # Sem cenário montado não há aprovação, qualquer que seja o mundo escolhido.
            if world not in _LESSON_WORLDS and not built.get("shell"):
                add("C1", f"a história pede “{said[:40]}”, que o estúdio não sabe montar: a cena cairia num cenário genérico")
            continue
        if place not in places.all_places() or world not in (*_PLACE_WORLDS, "street") or not (built or world == "room"):
            continue
        row = places.all_places()[place]
        if built.get("place") != place or built.get("shell") != row["shell"]:
            got = built.get("place") or built.get("biome") or "a sala doméstica com sofá"
            add("C1", f"a fala pede {row['label']} e o palco mostraria {got}")
        elif len(places.resolved_anchors(built)) < places.MIN_ANCHORS:
            add("C2", f"{row['label']} com menos de {places.MIN_ANCHORS} objetos que identifiquem o lugar")
    return out


# ---------------------------------------------------------------------------
# Execução e relatório
# ---------------------------------------------------------------------------


def fingerprint(script: Dict[str, Any]) -> str:
    """Identifica o texto aprovado à força: mudou a fala, o aval deixa de valer."""
    said = [script.get("title"), *((s or {}).get("narration") for s in script.get("scenes") or [])]
    return hashlib.sha256(json.dumps(said, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:16]


def run_gate(script: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """`(roteiro reparado, relatório)`. Sem LLM: o que pediria nova redação aqui já bloqueia."""
    repaired, repairs = sanitize_headlines(script)
    repaired, cameras = sanitize_stage_cameras(repaired)
    repairs += cameras
    repaired, focused = place_story_objects(repaired)
    repairs += focused
    repaired, handled, empty_handed = check_handling(repaired)
    repairs += handled
    repaired, sheets = apply_sheets(repaired)
    repairs += [{"code": "C2", "action": "R", "scene": "elenco", "reason": note} for note in sheets]
    repaired, built = apply_places(repaired)
    repairs += built
    findings = cast_findings(repaired) + place_findings(repaired) + story_object_findings(repaired)
    blocks = [{**f, "action": "B"} for f in evaluate(repaired)] + empty_handed + [f for f in findings if f["action"] == "B"]
    report = {
        "status": BLOCKED_STATUS if blocks else "ok",
        "blocks": blocks,
        "repairs": repairs,
        "warnings": [f for f in findings if f["action"] == "W"],
        "fingerprint": fingerprint(repaired),
        "forced": False,
    }
    return repaired, report


def apply_to_guard_report(guard_report: Dict[str, Any], gate: Dict[str, Any]) -> Dict[str, Any]:
    """Roteiro reprovado na trava nunca sai como válido."""
    blocks = gate.get("blocks") or []
    if not blocks:
        return dict(guard_report)
    warnings = [*(guard_report.get("warnings") or [])]
    warnings += [w for w in (f"Trava de lógica — {describe([b])}" for b in blocks) if w not in warnings]
    return {**guard_report, "status": "bloqueado", "valid": False, "warnings": warnings, "gate_blocks": blocks}


def describe(findings: Sequence[Dict[str, Any]], limit: Optional[int] = None) -> str:
    lines = [f"{f['code']} {f['scene']}: {f['reason']}" for f in findings]
    if limit and len(lines) > limit:
        lines = [*lines[:limit], f"e mais {len(lines) - limit}"]
    return "; ".join(lines)


def record_repairs(job_dir: str, repairs: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Acrescenta ao `gate_report.json` os reparos feitos depois da trava (palco, câmera e som), sem repetir."""
    try:
        with open(os.path.join(job_dir, REPORT_FILENAME), encoding="utf-8") as handle:
            report = json.load(handle)
    except (OSError, ValueError):
        report = {"status": "ok", "blocks": [], "repairs": [], "forced": False}
    known = report.get("repairs") or []
    report["repairs"] = [*known, *(r for i, r in enumerate(repairs) if r not in known and r not in repairs[:i])]
    write_report(job_dir, report)
    return report


def record_missing_sfx(job_dir: str, names: Sequence[str]) -> Dict[str, Any]:
    """Sons pedidos que ficaram mudos, em `missing_sfx` do `gate_report.json`."""
    report = record_repairs(job_dir, [])
    report["missing_sfx"] = sorted({*(report.get("missing_sfx") or []), *names})
    write_report(job_dir, report)
    return report


def write_report(job_dir: str, report: Dict[str, Any]) -> str:
    path = os.path.join(job_dir, REPORT_FILENAME)
    with open(f"{path}.tmp", "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    os.replace(f"{path}.tmp", path)
    return path
