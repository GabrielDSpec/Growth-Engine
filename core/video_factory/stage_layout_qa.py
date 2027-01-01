"""Auditoria de enquadramento dos Estilos Universais.

Antes do render, refaz em Python a conta das faixas do palco (`stage/useStage.ts`) e aponta ator fora de quadro e
painéis que se sobrepõem, saem da área segura ou cobrem o rosto. Depois do render, mede em quadros do MP4 a leitura da
legenda e textos cortados na borda da área segura.
"""

from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Tuple

import cv2
import numpy as np

from core.video_factory.grounding import (
    LESSON_WORLDS, drop_stray_comment, drop_unspoken_props, ground_objects, hold_concept,
    justify_actions, label_comment, lock_world, present_only, stale_icon,
)
from core.video_factory.icon_resolver import icon_paths
from core.video_factory.species import QUAD_NECK, QUAD_SIZES, QUAD_TORSO, biped_scale
from core.video_factory.stage_contract import PROP_ACTIONS, normalize_stage
from core.video_factory.story_bible import hung_up
from core.video_factory.style_registry import get_style

# Mesmos valores de `primitives/layout.ts`, `stage/contract.ts`, `stage/useStage.ts` e `stage/camera.ts` (há teste de sincronia).
POSITIONS = {"left": 0.14, "center_left": 0.32, "center": 0.5, "center_right": 0.68, "right": 0.86}
HUD_HEIGHT = {"bar_graph": 300, "geiger_dial": 290, "stopwatch": 230, "visual": 330}
ZOOM = {
    "wide": 1.0, "follow": 1.14, "zoom_punch": 1.32, "closeup": 2.7, "pan": 1.16, "split": 1.0,
    "over_the_shoulder": 1.75, "shot_reverse_shot": 1.75, "low_angle": 1.45, "high_angle": 1.05, "dutch_angle": 1.4, "fixed_cam": 1.0, "third_person": 1.35, "detail_handle": 3.1,
}
MOVES = ("walk_to", "run_to", "step_back", "hug_cling")

# Os mesmos de `clearFaces` (`stage/camera.ts`).
HEADROOM_FLOOR = 160
MIN_FACE_ZOOM = 0.9
# Como em `stage/camera.ts`: plano fechado tem piso, e o soco fecha sobre o plano anterior.
CLOSE_MIN, CLOSE_FLOOR, PUNCH_STEP, PUNCH_MAX = 2.3, 1.6, 1.2, 3.8
FACE_SLACK_PX = 8

MIN_TITLE_PX = 30
MIN_CAPTION_CONTRAST = 3.0
SAMPLES_PER_SCENE = 2


class Rect(NamedTuple):
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h


def screen_layout(vertical: bool) -> Dict[str, Any]:
    if vertical:
        return {"W": 1080, "H": 1920, "safe": Rect(100, 220, 880, 1280), "content": Rect(100, 220, 880, 1020), "caption": Rect(100, 1290, 880, 200)}
    return {"W": 1920, "H": 1080, "safe": Rect(96, 54, 1728, 972), "content": Rect(96, 60, 1728, 770), "caption": Rect(260, 868, 1400, 140)}


def _issue(code: str, detail: str) -> Dict[str, Any]:
    return {"code": code, "detail": detail}


# ---------------------------------------------------------------------------
# Caixas: título, painéis, legenda e cabeça do ator
# ---------------------------------------------------------------------------


def _overlap(a: Rect, b: Rect) -> float:
    return max(0.0, min(a.right, b.right) - max(a.x, b.x)) * max(0.0, min(a.bottom, b.bottom) - max(a.y, b.y))


def find_box_issues(boxes: Dict[str, Rect], safe: Rect, head: Optional[Rect] = None, slack: float = 4.0) -> List[Dict[str, Any]]:
    """Compara as caixas do HUD entre si, com a área segura e com o rosto do ator principal."""
    issues = []
    names = list(boxes)
    for i, name in enumerate(names):
        box = boxes[name]
        over = max(safe.x - box.x, safe.y - box.y, box.right - safe.right, box.bottom - safe.bottom)
        if over > slack:
            issues.append(_issue("hud_outside_safe", f"{name} passa {over:.0f}px da área segura"))
        for other in names[i + 1:]:
            if _overlap(box, boxes[other]) > 0.02 * min(box.w * box.h, boxes[other].w * boxes[other].h):
                issues.append(_issue("hud_overlap", f"{name} sobre {other}"))
        if head and name != "legenda" and _overlap(box, head) > 0.25 * head.w * head.h:
            issues.append(_issue("hud_over_head", f"{name} cobre o rosto do ator principal"))
    return issues


def _fit_title(text: str, width: float, height: float, max_size: float) -> Tuple[float, float]:
    """Corpo e altura estimados da manchete (largura média de 0,58 em por letra, como nas fontes do registro)."""
    size = max_size
    while True:
        lines, room = 1, width
        for word in text.split():
            w = len(word) * size * 0.58
            if room < w and room < width:
                lines, room = lines + 1, width
            room -= w + size * 0.27
        if lines * size * 1.08 <= height or size <= 16:
            return size, lines * size * 1.08
        size = int(size * 0.94)


def stage_boxes(scene: Dict[str, Any], vertical: bool) -> Tuple[Dict[str, Rect], float, float, Tuple[float, float], float]:
    """`(caixas, topo livre, chão, (x, largura) do palco, corpo da manchete)` de uma cena com `stage`."""
    layout = screen_layout(vertical)
    c: Rect = layout["content"]
    visual = scene.get("visual_elements") or {}
    stage = visual.get("stage") or {}
    fx = stage.get("fx") or []
    headline = str(visual.get("headline") or scene.get("headline") or "")
    boxes: Dict[str, Rect] = {}
    top, size = c.y, 0.0
    if headline:
        size, height = _fit_title(headline, c.w - 20, 150 if vertical else 96, 74 if vertical else 72)
        boxes["título"] = Rect(c.x + 10, c.y, c.w - 20, height)
        top = c.y + height
    if next((f.get("label") for f in fx if f.get("type") == "alert_banner" and f.get("label")), "") or visual.get("callout"):
        boxes["tarja"] = Rect(c.x if vertical else c.x + (c.w - 1100) / 2, top + 16, c.w if vertical else 1100, 84)
        top += 100
    top += 18
    panels = list(dict.fromkeys(f.get("type") for f in fx if f.get("type") in HUD_HEIGHT))
    if vertical:
        ground = c.bottom - 16
        height = max([HUD_HEIGHT[p] for p in panels] or [0])
        n = max(1, len(panels))
        for i, panel in enumerate(panels):
            boxes[panel] = Rect(c.x + i * (c.w + 16) / n, top, (c.w - 16 * (n - 1)) / n, height)
        return {**boxes, "legenda": layout["caption"]}, top + (height + 16 if height else 0), ground, (c.x, c.w), size
    ground = c.bottom - 26
    marks = [a.get("to") for a in stage.get("actions") or []] + [a.get("start_at") for a in stage.get("actors") or []]
    right, left = "off_right" in marks, "off_left" in marks
    on_left = right and not left
    room = ground + 34 - top if right and left else min(ground - top - 20, 400 * len(panels))
    n = max(1, len(panels))
    for i, panel in enumerate(panels):
        boxes[panel] = Rect(c.x if on_left else c.x + c.w * 0.6, top + i * (room + 16) / n, c.w * 0.4, (room - 16 * (n - 1)) / n)
    width = c.w * 0.58 if panels else c.w
    return {**boxes, "legenda": layout["caption"]}, top, ground, (c.right - width if panels and on_left else c.x, width), size


# ---------------------------------------------------------------------------
# Atores e câmera
# ---------------------------------------------------------------------------


def _place(value: Any, area: Tuple[float, float], screen: float, fallback: float = 0.5) -> float:
    if value == "off_left":
        return -0.16 * screen
    if value == "off_right":
        return 1.16 * screen
    share = float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else POSITIONS.get(str(value or ""), fallback)
    return area[0] + area[1] * share


def actor_height(actor: Dict[str, Any]) -> float:
    """Altura do ator em relação a um adulto padrão, já com a ficha de aparência."""
    return float(actor.get("scale") or 1) * float((actor.get("appearance") or {}).get("height_scale") or 1) * biped_scale(actor)


def quad_half(actor: Dict[str, Any]) -> float:
    """Meio comprimento do quadrúpede, do focinho à anca (`quadShape` em `stage/quadruped.ts`)."""
    height, share = QUAD_SIZES.get(actor.get("size_class"), QUAD_SIZES["medium"])
    parts = actor.get("parts") or {}
    length, radius = QUAD_TORSO.get(parts.get("torso_ratio"), QUAD_TORSO["compact"])
    body = height * length / 2
    front = body + height * QUAD_NECK.get(parts.get("neck_length"), QUAD_NECK["medium"]) + height * share
    return (front + body + height * radius) / 2


def head_metrics(actor: Dict[str, Any]) -> Tuple[float, float, float, float]:
    """`(altura, foco, topo, meia largura da cabeça)` em unidades do ator, como em `stage/rig.ts`."""
    if actor.get("body_plan") != "quadruped":
        return 100.0, 76.0, 100.0, 13.0
    height, share = QUAD_SIZES.get(actor.get("size_class"), QUAD_SIZES["medium"])
    head = height * share
    center = height - head * 1.05
    return float(height), center, center + head * 1.1, head


def stand_height(actor: Dict[str, Any]) -> float:
    """Altura do que aparece em cena em relação a um adulto: o elefante passa dele, o rato mal chega à canela."""
    return actor_height(actor) * head_metrics(actor)[0] / 100


def fit_cast(actors: Sequence[Dict[str, Any]], width: float, adult: float) -> float:
    """Espelho de `fitCast` em `stage/quadruped.ts`: bicho grande encolhe o elenco inteiro para caber lado a lado."""
    if not any(a.get("body_plan") == "quadruped" and head_metrics(a)[0] >= 80 for a in actors):
        return adult
    units = sum((quad_half(a) * 2 if a.get("body_plan") == "quadruped" else 34) * actor_height(a) for a in actors)
    return max(adult * 0.75, min(adult, width * 100 / units))


def _actor_issues(stage: Dict[str, Any], area: Tuple[float, float], screen: float) -> List[Dict[str, Any]]:
    """Entrar e sair de cena é legítimo; ficar fora sem querer, não."""
    issues = []
    actions = stage.get("actions") or []
    props = {p.get("id"): p for p in stage.get("props") or []}
    on_stage_at_end = 0
    actors = stage.get("actors") or []
    ends: Dict[str, float] = {}
    for actor in actors:
        ends[actor["id"]] = _place(actor.get("start_at"), area, screen)

    def visible(x: float) -> bool:
        return 0 <= x <= screen

    entered = {name: visible(x) for name, x in ends.items()}
    # Na ordem do roteiro: quem corre até alguém chega onde esse alguém está naquele momento.
    for action in actions:
        name = action.get("actor")
        prop = props.get(action.get("target_prop")) if action.get("do") in PROP_ACTIONS else None
        if action.get("do") not in MOVES and prop is None or name not in ends:
            continue
        if prop is not None and action.get("to") in (None, ""):
            x = _place(prop.get("x"), area, screen)
        elif action.get("to") not in (None, ""):
            x = _place(action["to"], area, screen)
        elif action.get("target") in ends:
            x = ends[action["target"]]
        elif action.get("target"):
            x = _place(action["target"], area, screen)
        elif action["do"] == "step_back":
            continue
        else:
            x = _place("right" if ends[name] < area[0] + area[1] / 2 else "left", area, screen)
        ends[name] = x
        entered[name] = entered[name] or visible(x)
        if isinstance(action.get("to"), (int, float)) and not visible(x):
            issues.append(_issue("actor_out_of_frame", f"{name} vai para fora da tela sem ser uma saída de cena"))
    for actor in actors:
        if not entered[actor["id"]]:
            issues.append(_issue("actor_out_of_frame", f"{actor['id']} começa fora da tela e nunca entra"))
        on_stage_at_end += visible(ends[actor["id"]])
    if actors and not on_stage_at_end and not issues:
        issues.append(_issue("actor_out_of_frame", "a cena termina sem nenhum ator visível"))
    return issues


def _spots(stage: Dict[str, Any], area: Tuple[float, float], screen: float) -> List[Dict[str, float]]:
    """Onde cada ator está no começo e no fim da cena, em pixels."""
    start = {a["id"]: _place(a.get("start_at"), area, screen) for a in stage.get("actors") or []}
    end = dict(start)
    for action in stage.get("actions") or []:
        name = action.get("actor")
        if name not in end or action.get("do") not in (*MOVES, *PROP_ACTIONS):
            continue
        if action.get("to") not in (None, ""):
            end[name] = _place(action["to"], area, screen)
        elif action.get("target") in end:
            near = end[action["target"]]
            end[name] = near - 0.25 * area[1] if end[name] < near else near + 0.25 * area[1]
        elif action.get("target_prop"):
            prop = next((p for p in stage.get("props") or [] if p.get("id") == action["target_prop"]), None)
            if prop:
                x = _place(prop.get("x"), area, screen)
                end[name] = x - 0.2 * area[1] if x > area[0] + area[1] / 2 else x + 0.2 * area[1]
    return [start, end]


# Espelho de `frameBystanders` em `stage/camera.ts`.
BODY_HALF, EDGE_PX = 1.4, 6


def frame_bystanders(lead: float, others: Sequence[Tuple[float, float]], cx: float, zoom: float, middle: float, screen: float) -> Tuple[float, float]:
    """`(cx, zoom)` de um close em que nenhum vizinho `(x, meia largura da cabeça)` fica cortado na borda."""
    bodies = [(x, half * BODY_HALF) for x, half in others]

    def cut(c: float, z: float) -> bool:
        for x, half in bodies:
            left, right = middle + (x - half - c) * z, middle + (x + half - c) * z
            if left < 0 < right or left < screen < right:
                return True
        return False

    if not cut(cx, zoom):
        return cx, zoom
    for step in range(9):
        z = zoom * (1 - step * 0.05)
        options = [cx]
        for x, half in bodies:
            options += [x - half - (EDGE_PX - middle) / z, x + half - (screen - EDGE_PX - middle) / z,
                        x + half - (-EDGE_PX - middle) / z, x - half - (screen + EDGE_PX - middle) / z]
        options = [c for c in options if screen * 0.25 <= middle + (lead - c) * z <= screen * 0.75 and not cut(c, z)]
        if options:
            return min(options, key=lambda c: abs(c - cx)), z
    return cx, zoom


def face_framing(scene: Dict[str, Any], vertical: bool) -> List[Dict[str, Any]]:
    """Projeta a cabeça de todos os atores em cada plano: quanto entraria sob a manchete ou a tarja e quanto sobra depois do ajuste de câmera."""
    stage = (scene.get("visual_elements") or {}).get("stage")
    if not isinstance(stage, dict) or not stage.get("actors") or stage.get("world") == "split_diagram":
        return []
    layout = screen_layout(vertical)
    _, free, ground, area, _ = stage_boxes(scene, vertical)
    bottom = ground + (44 if vertical else 34)
    actors = stage["actors"]
    tallest = max(1.0, *(stand_height(a) for a in actors))
    adult = fit_cast(actors, area[1], min(640 if vertical else 560, (ground - free) * 0.9) / tallest)
    units = {a["id"]: adult * actor_height(a) / 100 for a in actors}
    body = {a["id"]: head_metrics(a) for a in actors}
    max_zoom = max(0.1, (ground - free) / (max(units[name] * body[name][0] / 100 for name in units) * 114))
    middle = area[0] + area[1] / 2
    found = []
    for spots in _spots(stage, area, layout["W"]):
        before = 1.0
        for shot in stage.get("camera") or [{"shot": "wide"}]:
            floor = 0.0
            kind = shot.get("shot") or "wide"
            target = shot.get("target") if shot.get("target") in spots else actors[0]["id"]
            zoom = float(shot.get("zoom") or ZOOM.get(kind, 1.0))
            tx = min(area[0] + area[1], max(area[0], spots[target]))
            if kind in ("wide", "follow", "pan", "split"):
                zoom = min(zoom, max_zoom)
                cx = tx if kind == "follow" else middle
                cy = vy = ground
            elif kind in ("low_angle", "high_angle", "dutch_angle", "fixed_cam"):
                height = {"low_angle": 1.1, "high_angle": 0.85, "dutch_angle": 1.15, "fixed_cam": 0.95}[kind]
                cx, cy, vy = tx, ground - height / 1.8 * units[target] * body[target][0], (free + bottom) / 2
            else:
                cx, cy = spots[target], ground - body[target][1] * units[target]
                vy = free + (bottom - free) * (0.45 if kind in ("over_the_shoulder", "shot_reverse_shot") else 0.5)
                if kind == "closeup":
                    others = [(x, body[name][3] * units[name]) for name, x in spots.items() if name != target]
                    cx, zoom = frame_bystanders(spots[target], others, cx, zoom, middle, layout["W"])
                    # Cabeça pequena pede a lente mais perto.
                    boost = min(1.6, max(1.0, 12 / body[target][3])) if body[target][0] != 100 or body[target][3] != 13 else 1.0
                    zoom, floor = max(CLOSE_MIN, zoom) * boost, CLOSE_FLOOR
                elif kind == "zoom_punch":
                    zoom = floor = max(zoom, min(PUNCH_MAX, before * PUNCH_STEP))
            before = zoom
            back = shot.get("actor") if kind in ("over_the_shoulder", "shot_reverse_shot") else None
            moved, scale, worst = vy, zoom, {}
            for name, x in spots.items():
                if name == back or (back is None and kind in ("over_the_shoulder", "shot_reverse_shot") and name != target):
                    continue
                half = body[name][3] * units[name] * scale
                sx = middle + (x - cx) * scale
                seen = min(1.0, max(0.0, (min(sx, layout["W"] - sx) + half) / (half / 2)))
                top = ground - body[name][2] * units[name]
                raw = (free - (vy + (top - cy) * zoom)) * seen
                if raw > worst.get(name, (0, 0))[0]:
                    worst[name] = (raw, seen)
                hidden = (free - (moved + (top - cy) * scale)) * seen
                if hidden <= 0:
                    continue
                down = min(hidden, max(vy, bottom - HEADROOM_FLOOR) - moved)
                moved += down
                if hidden - down > 0 and cy - top > 0:
                    scale = max(min(zoom, MIN_FACE_ZOOM), min(zoom, floor), scale - (hidden - down) / (cy - top))
            for name, (raw, seen) in worst.items():
                left = (free - (moved + (ground - body[name][2] * units[name] - cy) * scale)) * seen
                found.append({"actor": name, "shot": kind, "before_px": round(raw), "after_px": max(0, round(left))})
    return found


def audit_scene_layout(scene: Dict[str, Any], vertical: bool) -> List[Dict[str, Any]]:
    """Problemas de enquadramento de uma cena com `stage`, calculados só com o roteiro."""
    visual = scene.get("visual_elements") or {}
    stage = visual.get("stage")
    if not isinstance(stage, dict) or not stage.get("actors"):
        return []
    layout = screen_layout(vertical)
    boxes, free, ground, area, size = stage_boxes(scene, vertical)
    issues = _actor_issues(stage, area, layout["W"])
    if size and size < MIN_TITLE_PX:
        issues.append(_issue("title_too_small", f"manchete cai para {size:.0f}px de altura de letra; encurte o texto"))

    lead = stage["actors"][0]
    tallest = max(1.0, *(stand_height(a) for a in stage["actors"]))
    height = min(640 if vertical else 560, (ground - free) * 0.9) * stand_height(lead) / tallest
    split = stage.get("world") == "split_diagram"
    head = None if split else Rect(_place(lead.get("start_at"), area, layout["W"]) - height * 0.13, ground - height, height * 0.26, height * 0.26)
    issues += find_box_issues(boxes, layout["safe"], head)

    hidden = {f["actor"]: f for f in face_framing(scene, vertical) if f["after_px"] > FACE_SLACK_PX}
    issues += [_issue("face_under_headline", f"o rosto de {name} fica {f['after_px']}px sob a manchete no plano {f['shot']}") for name, f in hidden.items()]

    x = head.x + head.w / 2 if head else 0
    for shot in stage.get("camera") or []:
        kind = shot.get("shot")
        if split or kind not in ("wide", "pan") or lead.get("start_at") in ("off_left", "off_right"):
            continue
        # Plano aberto promete todo mundo em quadro; os demais enquadram um alvo de propósito.
        half = layout["W"] / 2 / float(shot.get("zoom") or ZOOM[kind])
        middle = area[0] + area[1] / 2
        moves = any(a.get("actor") == lead["id"] and a.get("do") in MOVES for a in stage.get("actions") or [])
        if not moves and abs(x - middle) > half:
            issues.append(_issue("actor_out_of_frame", f"{lead['id']} fica fora do enquadramento do plano {kind}"))
            break
    return issues


def audit_semantic_coherence(script: Dict[str, Any], style_id: Any) -> Tuple[Dict[str, Any], List[str]]:
    """`(roteiro corrigido, o que foi corrigido)` antes do render: a imagem de cada cena precisa caber na fala.

    Só vale para roteiro planejado (`blueprint.mode`); o escrito à mão fica como está.
    """
    blueprint = script.get("blueprint") or {}
    mode = blueprint.get("mode")
    if mode not in ("educativo", "historia"):
        return script, []
    lesson = mode == "educativo"
    engine = get_style(style_id)["engine"]
    worlds = (["studio_paper"] if engine not in ("stage2d", "stage3d") else list(LESSON_WORLDS)) if lesson else list(blueprint.get("allowed_worlds") or [])
    scenes, issues, previous, on_call = [], [], "", False
    last = len(script.get("scenes") or []) - 1
    for index, scene in enumerate(script.get("scenes") or []):
        narration = scene.get("narration")
        visual = dict(scene.get("visual_elements") or {})
        name = str(scene.get("id") or f"cena_{index + 1}")
        stage = visual.get("stage")
        if isinstance(stage, dict):
            fixed = stage
            steps = (
                ("cenário fora do tom", lambda s: lock_world(s, worlds, previous)),
                ("balão de comentário sem motivo", lambda s: drop_stray_comment(s, narration, str((scene.get("step") or {}).get("key") or ""))),
                ("objeto citado fora de cena", lambda s: ground_objects(s, narration)),
                *((("objeto que a fala não cita", lambda s: drop_unspoken_props(s, narration)),) if lesson else ()),
                ("ação sem motivo na fala", lambda s: justify_actions(s, narration, on_call)),
                ("comentário sem texto", lambda s: label_comment(s, narration, visual.get("headline") or scene.get("headline"))),
                *((("teatro numa aula", present_only),) if lesson else ()),
                *((("apresentador sem o assunto na mão", lambda s: hold_concept(s, narration)),) if lesson and index in (0, last) else ()),
            )
            for label, repair in steps:
                after = repair(fixed)
                # Lista vazia de `vfx` e afins não conta como correção.
                if any((after.get(k) or None) != (fixed.get(k) or None) for k in ("world", "actors", "actions", "camera", "props", "vfx")):
                    issues.append(f"{name}: {label}")
                    fixed = after
            if fixed is not stage:
                stage = visual["stage"] = normalize_stage(fixed, narration) or fixed
                held = [a["prop_in_hand"] for a in stage.get("actors") or [] if a.get("prop_in_hand")]
                drawn = icon_paths([*(p["kind"] for p in stage.get("props") or []), *held], visual.get("icon_paths"))
                if drawn:
                    visual["icon_paths"] = {**(visual.get("icon_paths") or {}), **drawn}
            previous = stage.get("world") or previous
            did = {a.get("do") for a in stage.get("actions") or []}
            on_call = not hung_up(narration) and ("answer_phone" in did or on_call and "listen_closely" in did)
        icon = stale_icon(str(visual.get("icon") or ""), narration) if lesson else ""
        if icon:
            issues.append(f"{name}: ícone genérico trocado por {icon}")
            visual["icon"] = icon
            visual["icon_paths"] = {**(visual.get("icon_paths") or {}), **icon_paths([icon])}
        scenes.append({**scene, "visual_elements": visual})
    return {**script, "scenes": scenes}, issues


def audit_stage_layout(scenes: Sequence[Dict[str, Any]], vertical: bool) -> Dict[str, List[Dict[str, Any]]]:
    """Problemas por id de cena; roteiro malformado nunca derruba a produção."""
    found: Dict[str, List[Dict[str, Any]]] = {}
    for index, scene in enumerate(scenes):
        try:
            issues = audit_scene_layout(scene, vertical)
        except (TypeError, ValueError, KeyError, AttributeError) as exc:
            issues = [_issue("layout_unreadable", str(exc)[:120])]
        if issues:
            found[str(scene.get("id") or f"cena_{index + 1}")] = issues
    return found


def framing_adjustments(scenes: Sequence[Dict[str, Any]], vertical: bool) -> Dict[str, List[Dict[str, Any]]]:
    """Cenas em que a câmera precisa descer ou abrir para nenhum rosto ficar sob a manchete."""
    found: Dict[str, List[Dict[str, Any]]] = {}
    for index, scene in enumerate(scenes):
        try:
            moved = [f for f in face_framing(scene, vertical) if f["before_px"] > FACE_SLACK_PX]
        except (TypeError, ValueError, KeyError, AttributeError):
            continue
        if moved:
            found[str(scene.get("id") or f"cena_{index + 1}")] = moved
    return found


# ---------------------------------------------------------------------------
# Quadros do MP4
# ---------------------------------------------------------------------------


def _crop(frame: np.ndarray, box: Rect) -> np.ndarray:
    k = frame.shape[1] / (1080 if frame.shape[0] > frame.shape[1] else 1920)
    return frame[int(box.y * k):int(box.bottom * k), int(box.x * k):int(box.right * k)]


def _luminance(image: np.ndarray) -> np.ndarray:
    rgb = image[..., ::-1].astype(np.float32) / 255.0
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return linear @ np.array([0.2126, 0.7152, 0.0722], np.float32)


def caption_contrast(frame: np.ndarray) -> float:
    """Contraste (1 a 21) entre a letra e o que está encostado nela na faixa da legenda.

    Só contam os pontos de transição forte, que são as bordas das letras; um degradê de fundo não vira contraste.
    """
    vertical = frame.shape[0] > frame.shape[1]
    lum = _luminance(_crop(frame, screen_layout(vertical)["caption"]))
    kernel = np.ones((7, 7), np.uint8)
    high, low = cv2.dilate(lum, kernel), cv2.erode(lum, kernel)
    ratio = (high + 0.05) / (low + 0.05)
    # A letra ocupa ao menos 1% da faixa: o percentil ignora riscos soltos do cenário.
    return float(np.percentile(ratio, 97))


def _jumps(line: np.ndarray) -> np.ndarray:
    return (np.abs(np.diff(line.astype(np.int16))) > 40).astype(np.int32)


def edge_cuts(frame: np.ndarray, window: int = 130) -> List[str]:
    """Lados da área segura em que letras ou traços terminam de repente: agitado por dentro, liso logo por fora.

    Uma letra apenas encostada na borda não conta: o corte de verdade some inteiro em uma única linha de pixels.
    """
    vertical = frame.shape[0] > frame.shape[1]
    layout = screen_layout(vertical)
    k = frame.shape[1] / layout["W"]
    safe: Rect = layout["safe"]
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    top, bottom, left, right = (int(round(v * k)) for v in (safe.y, safe.bottom, safe.x, safe.right))
    span = max(8, int(window * k))
    pairs = {
        "esquerda": (gray[top:bottom, left + 2], gray[top:bottom, left - 3]),
        "direita": (gray[top:bottom, right - 3], gray[top:bottom, right + 2]),
        "superior": (gray[top + 2, left:right], gray[top - 3, left:right]),
        "inferior": (gray[bottom - 3, left:right], gray[bottom + 2, left:right]),
    }
    signed = gray.astype(np.int16)

    def sheer(axis: int, edge: int) -> bool:
        """O degrau entre dentro e fora se concentra exatamente na borda, e não nas linhas vizinhas."""
        area = signed[:, left:right] if axis == 0 else signed[top:bottom]
        steps = [int((np.abs(area.take(edge + d, axis) - area.take(edge + d - 1, axis)) > 40).sum()) for d in range(-3, 4)]
        peak = max(steps[2:5])
        return peak >= 24 * k and max(steps[:2] + steps[5:]) <= 0.5 * peak

    sheers = {"esquerda": (1, left), "direita": (1, right), "superior": (0, top), "inferior": (0, bottom)}
    cut = []
    for side, (inside, outside) in pairs.items():
        box = np.ones(span, np.int32)
        busy, calm = np.convolve(_jumps(inside), box, "valid"), np.convolve(_jumps(outside), box, "valid")
        if np.any((busy >= 6) & (calm == 0)) and sheer(*sheers[side]):
            cut.append(side)
    return cut


def _sample_frames(scene: Dict[str, Any], captions: Sequence[Dict[str, Any]]) -> List[int]:
    """Meio das legendas mais longas da segunda metade da cena, quando tudo já entrou."""
    start, end = scene["start_frame"], scene["start_frame"] + scene["duration_frames"]
    middle = start + (end - start) * 0.4
    delay = float((((scene.get("visual_elements") or {}).get("stage") or {}).get("caption_delay_sec")) or 0)
    cues = [
        c for c in captions
        if "start_frame" in c and c["start_frame"] >= start + delay * 30 and c["end_frame"] <= end and (c["start_frame"] + c["end_frame"]) / 2 >= middle
    ]
    cues.sort(key=lambda c: c["start_frame"] - c["end_frame"])
    return sorted(int((c["start_frame"] + c["end_frame"]) / 2) for c in cues[:SAMPLES_PER_SCENE])


def audit_frames(mp4_path: str, props: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """Legenda pouco legível e texto cortado, por cena, em até dois quadros de cada uma."""
    found: Dict[str, List[Dict[str, Any]]] = {}
    capture = cv2.VideoCapture(mp4_path)
    minimal = get_style(props.get("styleId"))["caption"] == "minimal"
    try:
        if not capture.isOpened():
            return found
        for scene in props["scenes"]:
            contrasts, sides = [], []
            for index in _sample_frames(scene, props.get("captions") or ()):
                capture.set(cv2.CAP_PROP_POS_FRAMES, index)
                ok, frame = capture.read()
                if ok:
                    contrasts.append(caption_contrast(frame))
                    sides.append(set(edge_cuts(frame)))
            issues = []
            # A legenda minimalista apaga de propósito as palavras que não estão sendo ditas.
            if contrasts and max(contrasts) < MIN_CAPTION_CONTRAST * (0.8 if minimal else 1):
                issues.append({**_issue("low_caption_contrast", f"contraste {max(contrasts):.1f}:1 na faixa da legenda"), "value": round(max(contrasts), 2)})
            steady = set.intersection(*sides) if sides else set()
            if steady:
                issues.append(_issue("cut_at_safe_edge", f"texto ou painel cortado na borda {', '.join(sorted(steady))} da área segura"))
            if issues:
                found[scene["id"]] = issues
    finally:
        capture.release()
    return found
