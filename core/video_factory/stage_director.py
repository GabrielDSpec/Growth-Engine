"""Segunda etapa do roteiro: com a história pronta, o LLM só encena.

Num JSON único, os modelos locais economizam: um ator parado e um plano por cena. Uma cena por
chamada, só com o palco para preencher, eles seguem as regras; a que ainda vier pobre volta uma vez com a lista do que faltou.
"""

import logging
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.video_factory.stage_contract import (
    ALL_WORLDS, STAGE_ACTIONS, STAGE_EXAMPLE, STAGE_NARRATION, STAGE_POSITIONS, STAGE_ROLES, STAGE_RULES, STAGE_SHOTS, STAGE_VFX,
    guard_tone, is_tense, normalize_stage,
)
from core.video_factory.story_bible import bible_prompt, enforce_continuity, hung_up
from core.video_factory.style_vocabulary import EXPRESSIONS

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


class _Director:
    """Memória da direção: elenco, continuidade e o que já foi usado. Serve à direção cena a cena e à em lotes."""

    def __init__(self, script: Dict[str, Any]) -> None:
        self.scenes = script.get("scenes") or []
        self.used: List[str] = []
        self.seen: set = set()
        self.cast: Dict[str, Dict[str, str]] = {}
        self.issues: Dict[str, List[str]] = {}
        self.titles: Dict[str, str] = {}
        self.bible = script.get("cast_bible") or []
        self.key_props = script.get("key_props") or []
        self.locked = bible_prompt(self.bible, self.key_props)
        # O clima é da história: uma fala neutra no meio do suspense continua sem aceno nem comemoração.
        self.tense = any(is_tense(s.get("narration")) for s in self.scenes)
        self.world = ""
        self.on_call = False
        self.home = ""
        self.last: Dict[str, Any] = {}

    def keep_continuity(self, raw: Any, scene: Dict[str, Any]) -> Tuple[Any, List[str]]:
        notes: List[str] = []
        if isinstance(raw, dict) and (self.bible or self.key_props):
            raw, notes = enforce_continuity(raw, scene.get("narration"), self.bible, self.key_props, on_call=self.on_call, home=self.home)
        if isinstance(raw, dict) and self.tense:
            guard_tone(raw.get("actors") or [], raw.get("actions") or [], scene.get("narration"), notes, tense=True)
        return raw, notes

    def accept(self, scene: Dict[str, Any], best: Any, faults: List[str], notes: List[str]) -> Dict[str, Any]:
        """Cena com o palco escolhido (bruto) e a memória atualizada."""
        if not best and self.bible:
            # Sem direção, o palco automático traria um boneco qualquer no lugar do elenco.
            best, notes = self.keep_continuity({"world": self.world or "studio_paper", "actors": [], "actions": [], "camera": []}, scene)
        if best:
            if not self.bible:
                best = _recast(best, self.cast)
            final = normalize_stage(best, scene.get("narration"))
            self.world = final["world"]
            self.last = final
            if not self.home and any(p["kind"] == "payphone" for p in final.get("props") or []):
                self.home = self.world
            # A ligação continua enquanto as cenas seguintes ainda usam o telefone.
            did = {a["do"] for a in final["actions"]}
            self.on_call = not hung_up(scene.get("narration")) and ("answer_phone" in did or self.on_call and "listen_closely" in did)
            self.used.append(_summary(scene["id"], final))
            self.seen.update(cue["shot"] for cue in final["camera"])
        if faults or notes:
            self.issues[scene["id"]] = [*faults, *notes]
        # O bruto segue adiante: quem limpa e registra o que foi descartado é `apply_style_to_script`.
        visual = {**(scene.get("visual_elements") or {}), "stage": best}
        title = self.titles.get(scene["id"])
        if title and re.fullmatch(r"(cena \d+)?", str(visual.get("headline") or "").strip().lower()):
            # O modelo pulou a manchete no roteiro: `Cena 3` na tela não diz nada.
            visual = {**visual, "headline": title, "highlight_words": []}
            scene = {**scene, "headline": title}
        return {**scene, "visual_elements": visual}

    def end_state(self) -> str:
        """Como a última cena dirigida termina, para o próximo lote continuar dali."""
        if not self.last:
            return ""
        spots = {a["id"]: a.get("start_at") for a in self.last["actors"]}
        for action in self.last["actions"]:
            spot = action.get("to") if action.get("to") not in (None, "") else action.get("target_prop")
            if spot and action["actor"] in spots:
                spots[action["actor"]] = spot
        props = ", ".join(p["kind"] for p in self.last.get("props") or []) or "nenhum"
        where = "; ".join(f"`{name}` em `{spot}`" for name, spot in spots.items())
        call = " Há uma ligação em andamento." if self.on_call else ""
        return f"ESTADO NO FIM DA CENA ANTERIOR: `world` {self.last['world']}; {where}; objetos ativos: {props}.{call} A primeira cena deste lote começa exatamente daí.\n\n"


def direct_scenes(script: Dict[str, Any], llm_caller: Callable[[List[Dict[str, str]]], str]) -> Dict[str, Any]:
    """Roteiro com `visual_elements.stage` escrito pelo LLM. Cena sem direção aproveitável fica com o palco automático do estúdio."""
    from core.video_factory.script_guard import extract_and_repair_json

    director = _Director(script)
    scenes = director.scenes

    def ask(scene: Dict[str, Any], faults: List[str]) -> Optional[Dict[str, Any]]:
        messages = [{"role": "system", "content": _SYSTEM}, {"role": "user", "content": _prompt(scenes, scene, director.used, faults, [s for s in _VARIETY if s not in director.seen], director.locked)}]
        try:
            answer = extract_and_repair_json(llm_caller(messages))
        except (ValueError, RuntimeError, OSError) as exc:
            logger.warning("Direção da %s não veio: %s", scene["id"], exc)
            return None
        if not isinstance(answer, dict):
            return None
        title = str(answer.get("headline") or "").strip()
        if title:
            director.titles[scene["id"]] = title
        return answer["stage"] if isinstance(answer.get("stage"), dict) else answer if answer.get("actors") else None

    directed = []
    for scene in scenes:
        best, faults, notes = None, ["sem direção do LLM; o palco automático assume"], []
        for _ in range(2):
            raw, adjusted = director.keep_continuity(ask(scene, faults if best else []), scene)
            clean = normalize_stage(raw, scene.get("narration"))
            if clean and (best is None or len(missing_in(clean)) <= len(faults)):
                best, faults, notes = raw, missing_in(clean), adjusted
            if best and not faults:
                break
        directed.append(director.accept(scene, best, faults, notes))
    return {**script, "scenes": directed, "direction_issues": director.issues}


def _list(items: Dict[str, Any], low: int, high: int) -> Dict[str, Any]:
    return {"type": "array", "items": items, "minItems": low, "maxItems": high}


def batch_schema(ids: List[str], locked: bool = False) -> Dict[str, Any]:
    """Esquema do lote: uma chave por cena, só com ids que o palco conhece."""
    text = {"type": "string"}
    # Uma palavra só: sem o teto, o modelo copia a frase inteira e o gatilho nem casa.
    word = {"type": "string", "maxLength": 18}
    pick = lambda options: {"type": "string", "enum": list(options)}
    obj = lambda props, need: {"type": "object", "properties": props, "required": need, "additionalProperties": False}
    stage = obj({
        "world": pick(ALL_WORLDS),
        # Com elenco fixo, o papel vem da bíblia: pedir de novo só gasta tokens.
        "actors": _list(obj({"id": text, **({} if locked else {"role": pick(STAGE_ROLES)}), "start_at": pick(STAGE_POSITIONS), "expression": pick(EXPRESSIONS)}, ["id", "start_at", "expression"]), 1, 3),
        "actions": _list(obj({"actor": text, "do": pick(STAGE_ACTIONS), "to": pick(STAGE_POSITIONS), "target_prop": text, "at_word": word}, ["actor", "do", "at_word"]), 2, 3),
        "camera": _list(obj({"shot": pick(STAGE_SHOTS), "target": text, "at_word": word}, ["shot", "target"]), 2, 2),
        "props": _list(obj({"kind": text}, ["kind"]), 0, 3),
        "vfx": _list(pick(STAGE_VFX), 0, 2),
    }, ["world", "actors", "actions", "camera"])
    return obj({i: stage for i in ids}, list(ids))


def direct_batches(script: Dict[str, Any], llm: Callable[[List[Dict[str, str]], float, Dict[str, Any]], str]) -> Dict[str, Any]:
    """Direção em duas chamadas: a primeira metade trava o elenco; a segunda começa onde a primeira parou."""
    from core.video_factory.script_guard import extract_and_repair_json

    director = _Director(script)
    scenes = director.scenes
    half = (len(scenes) + 1) // 2
    story = "\n".join(f"{s['id']}: {s.get('narration')}" for s in scenes)
    directed = []
    for batch in (scenes[:half], scenes[half:]):
        if not batch:
            continue
        ids = [s["id"] for s in batch]
        memory = "Já dirigido (mantenha os `id` dos personagens; varie planos e ações):\n" + "\n".join(director.used) + "\n\n" if director.used else ""
        lines = "\n".join(f"{s['id']}: \"{s.get('narration')}\"" for s in batch)
        prompt = (
            f"História completa:\n{story}\n\n{STAGE_RULES}\n\n{director.locked}{memory}{director.end_state()}"
            f"Dirija as cenas {', '.join(ids)}, cada uma com a sua fala:\n{lines}\n\n"
            "Cada cena tem 2 ou 3 ações e 2 planos, com `at_word` sendo UMA palavra copiada da fala dela; varie planos e ações entre as cenas. "
            "Retorne um objeto com uma chave por cena (" + ", ".join(ids) + "), cada uma com o `stage` dela."
        )
        answer: Any = {}
        try:
            answer = extract_and_repair_json(llm([{"role": "system", "content": _SYSTEM}, {"role": "user", "content": prompt}], 0.15, batch_schema(ids, bool(director.bible))))
        except (ValueError, RuntimeError, OSError) as exc:
            logger.warning("Direção do lote %s não veio: %s", ids, exc)
        answer = answer if isinstance(answer, dict) else {}
        for scene in batch:
            raw = answer.get(scene["id"])
            raw = raw.get("stage", raw) if isinstance(raw, dict) else None
            step = (scene.get("step") or {}).get("key")
            if raw is not None and step == "objecao" and (script.get("blueprint") or {}).get("mode") == "educativo":
                # A dúvida respondida aparece na tela como um comentário.
                raw = {**raw, "props": [{"kind": "comment_card"}, *(raw.get("props") or [])]}
            raw, notes = director.keep_continuity(raw, scene)
            clean = normalize_stage(raw, scene.get("narration"))
            faults = missing_in(clean) if clean else ["sem direção do LLM; o palco automático assume"]
            directed.append(director.accept(scene, raw if clean else None, faults, notes))
    return {**script, "scenes": directed, "direction_issues": director.issues}
