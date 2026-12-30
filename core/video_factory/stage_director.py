"""Segunda etapa do roteiro: com a história pronta, o LLM só encena.

Num JSON único, os modelos locais economizam: um ator parado e um plano por cena. Uma cena por
chamada, só com o palco para preencher, eles seguem as regras; a que ainda vier pobre volta uma vez com a lista do que faltou.
"""

import logging
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.video_factory.stage_contract import STAGE_EXAMPLE, STAGE_NARRATION, STAGE_ROLES, STAGE_RULES, guard_tone, is_tense, normalize_stage
from core.video_factory.story_bible import bible_prompt, enforce_continuity, hung_up

logger = logging.getLogger(__name__)

MIN_ACTIONS = MIN_SHOTS = 2
# `split` só existe no comparativo científico; os demais entram na ordem que mais muda a cena.
_VARIETY = ("fixed_cam", "dutch_angle", "low_angle", "shot_reverse_shot", "high_angle", "zoom_punch", "follow", "pan")
_SYSTEM = (
    "Você é diretor de cena e de fotografia de curtas animados. Recebe a narração pronta e decide atores, ações e câmera. "
    "Responda EXCLUSIVAMENTE com um objeto JSON válido e compacto, sem comentários."
)


def missing_in(stage: Dict[str, Any]) -> List[str]:
    """O que falta para a cena ter movimento e montagem."""
    faults = []
    actions = stage.get("actions") or []
    if len(actions) < MIN_ACTIONS:
        faults.append(f"só {len(actions)} ação; precisa de 2 a 4")
    elif all(a["do"] == "idle" for a in actions):
        faults.append("todas as ações são `idle`; ninguém faz nada")
    if len(stage.get("camera") or []) < MIN_SHOTS:
        faults.append(f"só {len(stage.get('camera') or [])} plano de câmera; precisa de 2 ou 3")
    return faults


def _prompt(scenes: List[Dict[str, Any]], scene: Dict[str, Any], used: List[str], faults: List[str], fresh: List[str], locked: str = "") -> str:
    story = "\n".join(f"{s['id']}: {s.get('narration')}" for s in scenes)
    memory = "Já dirigido (mantenha `id` e `shirt_color` dos personagens; varie planos e ações):\n" + "\n".join(used) + "\n\n" if used else ""
    again = f"\nSua versão anterior foi recusada: {'; '.join(faults)}." if faults else ""
    # Sem isto, o modelo repete em todas as cenas a sequência de planos do exemplo.
    vary = f" Inclua `{fresh[0]}` ou outro plano ainda não usado no vídeo ({', '.join(fresh[1:])}) e não copie a sequência das cenas anteriores." if used and len(fresh) > 1 else ""
    worlds = [line.split(": ", 1)[1].split(";", 1)[0] for line in used]
    if len(worlds) > 2 and len(set(worlds[-3:])) == 1:
        vary += f" `{worlds[-1]}` já apareceu em {worlds.count(worlds[-1])} cenas: se a fala permitir, leve a ação para outro cenário."
    who = "" if "ELENCO FIXO" in locked else ", e toda pessoa citada nela é um ator, mesmo a voz do outro lado do telefone ou quem está escondido"
    return (
        f"História completa:\n{story}\n\n{STAGE_RULES}\n\n{locked}"
        f"Exemplo para a fala \"{STAGE_NARRATION}\":\n{{{STAGE_EXAMPLE.removesuffix(' ou null')}}}\n\n{memory}"
        f"Dirija agora SOMENTE a {scene['id']}, com a fala \"{scene.get('narration')}\". São de 2 a 4 ações e 2 ou 3 planos{who}.{vary}{again}\n"
        'Retorne {"headline": "manchete de 2 a 5 palavras sobre o que acontece nesta fala", "stage": {...}}.'
    )


def _recast(stage: Dict[str, Any], cast: Dict[str, Dict[str, str]]) -> Dict[str, Any]:
    """O mesmo personagem sai igual em todas as cenas: papel (corpo e cabelo) e camisa são os da primeira aparição."""
    actors = []
    for actor in stage.get("actors") or []:
        if not isinstance(actor, dict):
            continue
        key = str(actor.get("id") or "").strip().lower()
        if key and key not in cast:
            roles = [c["role"] for c in cast.values()]
            wanted = str(actor.get("role") or "").strip().lower()
            free = [r for r in ("hero", "partner", "extra") if r not in roles]
            cast[key] = {"role": free[0] if free and wanted != "short" and (wanted in roles or wanted not in STAGE_ROLES) else wanted, "shirt_color": str(actor.get("shirt_color") or "")}
        actors.append({**actor, **{k: v for k, v in cast.get(key, {}).items() if v}})
    return {**stage, "actors": actors}


def _summary(scene_id: str, stage: Dict[str, Any]) -> str:
    cast = ", ".join(f"{a['id']} {a.get('shirt_color', '')}".strip() for a in stage["actors"])
    return f"{scene_id}: {stage['world']}; atores {cast}; ações {', '.join(a['do'] for a in stage['actions'])}; planos {', '.join(c['shot'] for c in stage['camera'])}"


def direct_scenes(script: Dict[str, Any], llm_caller: Callable[[List[Dict[str, str]]], str]) -> Dict[str, Any]:
    """Roteiro com `visual_elements.stage` escrito pelo LLM. Cena sem direção aproveitável fica com o palco automático do estúdio."""
    from core.video_factory.script_guard import extract_and_repair_json

    scenes = script.get("scenes") or []
    used: List[str] = []
    seen: set = set()
    cast: Dict[str, Dict[str, str]] = {}
    issues: Dict[str, List[str]] = {}
    titles: Dict[str, str] = {}
    bible = script.get("cast_bible") or []
    key_props = script.get("key_props") or []
    locked = bible_prompt(bible, key_props)
    # O clima é da história: uma fala neutra no meio do suspense continua sem aceno nem comemoração.
    tense = any(is_tense(s.get("narration")) for s in scenes)
    world = ""
    on_call = False
    home = ""

    def ask(scene: Dict[str, Any], faults: List[str]) -> Optional[Dict[str, Any]]:
        messages = [{"role": "system", "content": _SYSTEM}, {"role": "user", "content": _prompt(scenes, scene, used, faults, [s for s in _VARIETY if s not in seen], locked)}]
        try:
            answer = extract_and_repair_json(llm_caller(messages))
        except (ValueError, RuntimeError, OSError) as exc:
            logger.warning("Direção da %s não veio: %s", scene["id"], exc)
            return None
        if not isinstance(answer, dict):
            return None
        title = str(answer.get("headline") or "").strip()
        if title:
            titles[scene["id"]] = title
        return answer["stage"] if isinstance(answer.get("stage"), dict) else answer if answer.get("actors") else None

    def keep_continuity(raw: Any, scene: Dict[str, Any]) -> Tuple[Any, List[str]]:
        notes: List[str] = []
        if isinstance(raw, dict) and (bible or key_props):
            raw, notes = enforce_continuity(raw, scene.get("narration"), bible, key_props, on_call=on_call, home=home)
        if isinstance(raw, dict) and tense:
            guard_tone(raw.get("actors") or [], raw.get("actions") or [], scene.get("narration"), notes, tense=True)
        return raw, notes

    directed = []
    for scene in scenes:
        best, faults, notes = None, ["sem direção do LLM; o palco automático assume"], []
        for _ in range(2):
            raw, adjusted = keep_continuity(ask(scene, faults if best else []), scene)
            clean = normalize_stage(raw, scene.get("narration"))
            if clean and (best is None or len(missing_in(clean)) <= len(faults)):
                best, faults, notes = raw, missing_in(clean), adjusted
            if best and not faults:
                break
        if not best and bible:
            # Sem direção, o palco automático traria um boneco qualquer no lugar do elenco.
            best, notes = keep_continuity({"world": world or "studio_paper", "actors": [], "actions": [], "camera": []}, scene)
        if best:
            if not bible:
                best = _recast(best, cast)
            final = normalize_stage(best, scene.get("narration"))
            world = final["world"]
            if not home and any(p["kind"] == "payphone" for p in final.get("props") or []):
                home = world
            # A ligação continua enquanto as cenas seguintes ainda usam o telefone.
            did = {a["do"] for a in final["actions"]}
            on_call = not hung_up(scene.get("narration")) and ("answer_phone" in did or on_call and "listen_closely" in did)
            used.append(_summary(scene["id"], final))
            seen.update(cue["shot"] for cue in final["camera"])
        if faults or notes:
            issues[scene["id"]] = [*faults, *notes]
        # O bruto segue adiante: quem limpa e registra o que foi descartado é `apply_style_to_script`.
        visual = {**(scene.get("visual_elements") or {}), "stage": best}
        if titles.get(scene["id"]) and re.fullmatch(r"(cena \d+)?", str(visual.get("headline") or "").strip().lower()):
            # O modelo pulou a manchete no roteiro: `Cena 3` na tela não diz nada.
            visual = {**visual, "headline": titles[scene["id"]], "highlight_words": []}
            scene = {**scene, "headline": titles[scene["id"]]}
        directed.append({**scene, "visual_elements": visual})
    return {**script, "scenes": directed, "direction_issues": issues}
