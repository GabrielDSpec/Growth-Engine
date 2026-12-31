"""Registro universal de estilos 2D/WebGL: fonte única lida pelo backend, pela UI e pelo Remotion."""

import copy
import json
import math
import os
import re
import unicodedata
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

from core.video_factory.grounding import concept_icon
from core.video_factory.icon_resolver import icon_paths
from core.video_factory.prop_names import canonical_prop
from core.video_factory.visual_asset_router import icon_motion, route_asset
from core.video_factory.stage_contract import STAGE_EXAMPLE, STAGE_NARRATION, STAGE_RULES, normalize_stage
from core.video_factory.style_vocabulary import CHARACTER_POSES, EXPRESSIONS, ICONS

REGISTRY_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "style_registry.json")
UNIVERSAL_TEMPLATE_ID = "universal_styles"

_DIRECTOR_POSES = {
    "walk": "walk", "sneak": "walk", "run": "run", "sprint": "run", "panic": "scared",
    "idle_alert": "idle", "loot_mid": "hold", "loot_low": "hold", "eat_drink": "hold", "cook": "hold",
}
_ICON_KEYWORDS = (
    ("money", ("dinheiro", "preco", "custo", "lucro", "salario", "renda", "divida", "investi", "juros")),
    ("clock", ("tempo", "hora", "minuto", "prazo", "rotina", "semana", "relogio")),
    ("brain", ("cerebro", "mente", "foco", "memoria", "atencao", "habito", "pensa")),
    ("phone", ("celular", "aplicativo", "rede social", "redes sociais", "telefone", "notifica")),
    ("alert", ("perigo", "risco", "erro", "cuidado", "alerta", "problema", "crise")),
    ("lock", ("senha", "seguranca", "privacidade", "bloque", "segredo")),
    ("heart", ("saude", "coracao", "amor", "relacionamento")),
    ("book", ("livro", "estud", "aprend", "historia", "escola", "leitura")),
    ("globe", ("mundo", "pais", "planeta", "global", "internet")),
    ("home", ("casa", "moradia", "aluguel")),
    ("rocket", ("lancamento", "crescimento", "startup", "acelera", "espaco")),
    ("target", ("meta", "objetivo", "alvo", "estrategia")),
    ("gear", ("sistema", "processo", "maquina", "tecnologia", "automa")),
    ("chart", ("dados", "numeros", "estatistica", "mercado", "pesquisa")),
    ("fire", ("fogo", "incendio", "calor", "queima")),
    ("person", ("pessoa", "gente", "voce", "cliente")),
)
_EMPTY = {"", "none", "null", "nenhum", "nenhuma", "n/a", "na", "opcional", "-"}

# Exemplo de cena usado nos prompts (geração inicial e regeneração parcial).
UNIVERSAL_SCENE_EXAMPLE = (
    '{"id": "cena_1", "narration": "Texto natural falado nesta cena", "visual_type": "hook | info | chart | alert | cta", '
    '"headline": "Manchete curta", "subheadline": "", "chapter_title": "", "visual_elements": {'
    '"headline": "Manchete na tela, até 8 palavras", '
    '"metric": {"value": "75%", "label": "o que o número mede"} ou null, '
    '"chart_points": [{"label": "2023", "value": 12, "unit": "mil"}, {"label": "2024", "value": 18, "unit": "mil"}] ou [], '
    '"map_focus": {"label": "Local citado", "origin": "Ponto de partida, se houver"} ou null, '
    f'"character_pose": "{" | ".join(CHARACTER_POSES)}", '
    f'"expression": "{" | ".join(EXPRESSIONS)}", '
    f'"icon": "{" | ".join(ICONS)}", '
    '"callout": "Frase de fechamento, até 7 palavras", '
    '"highlight_words": ["1 a 3 palavras que aparecem na manchete"], '
    f"{STAGE_EXAMPLE}}}}}"
)
UNIVERSAL_SCENE_RULES = (
    "O vídeo é montado por código a partir de `visual_elements`: cada cena mostra UM visual, escolhido nesta ordem: "
    "`map_focus`, `chart_points` (mínimo 2 itens), `metric`, `icon`. Varie o visual entre cenas seguidas. "
    "Use `metric` e `chart_points` SOMENTE com números ditos na `narration` da própria cena; sem número na fala, deixe null e []. "
    "NUNCA invente estatística, data ou lugar. Use `map_focus` só quando a fala citar um lugar. "
    "Em histórias, cada cena avança com um fato concreto e a última entrega a resposta prometida no gancho, sem frases vagas: se há um segredo, uma voz ou um culpado, a fala diz QUAL é. "
    "`headline` e `callout` não repetem a narração palavra por palavra. "
    f"{STAGE_RULES}"
)


@lru_cache(maxsize=1)
def _registry() -> Dict[str, Any]:
    with open(REGISTRY_PATH, "r", encoding="utf-8") as handle:
        return json.load(handle)


def default_style_id() -> str:
    return str(_registry()["default_style"])


def list_families() -> List[Dict[str, Any]]:
    """Famílias na ordem do registro, cada uma com seus estilos (os pilotos primeiro)."""
    styles = list_styles()
    return [
        {**family, "styles": sorted((s for s in styles if s["family"] == family["id"]), key=lambda s: not s["pilot"])}
        for family in copy.deepcopy(_registry()["families"])
    ]


def list_styles() -> List[Dict[str, Any]]:
    return [{"id": key, **copy.deepcopy(value)} for key, value in _registry()["styles"].items()]


def normalize_style_id(raw: Any) -> str:
    """Id válido, ou vazio quando não informado; nome desconhecido é erro de entrada."""
    key = str(raw or "").strip().lower()
    if not key:
        return ""
    if key not in _registry()["styles"]:
        raise ValueError(f"Estilo visual '{key}' não existe no registro de estilos.")
    return key


def get_style(style_id: Any = None) -> Dict[str, Any]:
    key = normalize_style_id(style_id) or default_style_id()
    return {"id": key, **copy.deepcopy(_registry()["styles"][key])}


def resolve_style_id(*candidates: Any) -> str:
    """Primeiro candidato válido, na ordem de prioridade recebida; senão o padrão do registro."""
    for candidate in candidates:
        key = str(candidate or "").strip().lower()
        if key in _registry()["styles"]:
            return key
    return default_style_id()


def apply_style_to_script(script: Dict[str, Any], style_id: Any) -> Dict[str, Any]:
    """Grava estilo e família no roteiro e garante `visual_elements` em todas as cenas."""
    style = get_style(style_id)
    scenes, issues = [], {}
    for index, scene in enumerate(script.get("scenes") or []):
        losses: List[str] = []
        scenes.append({**scene, "visual_elements": normalize_visual_elements(scene, losses)})
        if losses:
            issues[str(scene.get("id") or index + 1)] = losses
    # A segunda passada recebe cenas já limpas: o que a primeira descartou continua registrado.
    return {**script, "style_id": style["id"], "family_id": style["family"], "scenes": scenes, **({"stage_issues": issues} if issues else {})}


_NUMBER_WORDS = re.compile(
    r"\b(dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|quatorze|catorze|quinze|dezesseis|dezessete|dezoito|dezenove|vinte|"
    r"trinta|quarenta|cinquenta|sessenta|setenta|oitenta|noventa|cem|cento|\w+entos|\w+entas|mil|milhao|milhoes|bilhao|bilhoes|metade|dobro|triplo|terco)\b"
)


_RADIATION = re.compile(r"radia|radio(ativ|log)|nuclear|atom|particul|isotop|uranio|plutonio|geiger|\b(alfa|gama|beta)\b|raios? x")
_RADIATION_FX = {"radiation_aura", "particles_bounce", "beam_pierce", "geiger_dial", "glowing_handprints"}
_BONES = re.compile(r"\b(ossos?|esqueletos?|fratura\w*)\b")


def drop_unspoken_facts(script: Dict[str, Any]) -> Dict[str, Any]:
    """Roteiro do LLM: número numa cena cuja fala não diz número nenhum, e lugar que a fala não cita, são inventados e saem da tela."""
    scenes, issues = [], dict(script.get("stage_issues") or {})
    radioactive = _RADIATION.search(_plain(" ".join(str(s.get("narration") or "") for s in script.get("scenes") or [])))
    for index, scene in enumerate(script.get("scenes") or []):
        visual = scene.get("visual_elements") or {}
        said = _plain(str(scene.get("narration") or ""))
        if (visual.get("metric") or visual.get("chart_points")) and not re.search(r"\d", said) and not _NUMBER_WORDS.search(said):
            key = str(scene.get("id") or index + 1)
            issues[key] = [*issues.get(key, []), "número que a fala não diz"]
            visual = {**visual, "metric": None, "chart_points": []}
        place = [w for w in re.findall(r"\w+", _plain(str((visual.get("map_focus") or {}).get("label") or ""))) if len(w) > 3]
        if visual.get("map_focus") and not all(word in said for word in place):
            key = str(scene.get("id") or index + 1)
            issues[key] = [*issues.get(key, []), f"lugar que a fala não cita: {visual['map_focus']['label']}"]
            visual = {**visual, "map_focus": None}
        stage = visual.get("stage") or {}
        loose = [] if radioactive else [e["type"] for e in stage.get("fx") or [] if e["type"] in _RADIATION_FX]
        if loose:
            key = str(scene.get("id") or index + 1)
            issues[key] = [*issues.get(key, []), f"efeito de radiação numa história sem radiação: {', '.join(loose)}"]
            visual = {**visual, "stage": {**stage, "fx": [e for e in stage["fx"] if e["type"] not in loose]}}
        # O palco dividido desenha Alfa e Gama por conta própria; o de raio X, um esqueleto.
        stage = visual.get("stage") or {}
        world = stage.get("world")
        fallback = ((script.get("blueprint") or {}).get("allowed_worlds") or ["studio_paper"])[0]
        if not radioactive and (world == "split_diagram" or world == "xray_dark" and not _BONES.search(said)):
            key = str(scene.get("id") or index + 1)
            issues[key] = [*issues.get(key, []), f"palco de radiação numa história sem radiação: {world}"]
            visual = {**visual, "stage": {**stage, "world": fallback}}
        if visual:
            scene = {**scene, "visual_elements": visual}
        scenes.append(scene)
    return {**script, "scenes": scenes, **({"stage_issues": issues} if issues else {})}


def supports_stage(style_id: Any) -> bool:
    """O estilo desenha `visual_elements.stage`: motor de palco, ou `stage` ligado no registro."""
    style = get_style(style_id)
    return style["engine"] in {"stage2d", "stage3d"} or bool(style.get("stage"))


def universal_scene_prompt(style_id: Any = None, staged: bool = True) -> Tuple[str, str]:
    """Exemplo e regras de cena; sem palco (ou quando ele é dirigido depois), não gasta tokens com o contrato `stage`."""
    if staged and supports_stage(style_id):
        return UNIVERSAL_SCENE_EXAMPLE.replace("Texto natural falado nesta cena", STAGE_NARRATION), UNIVERSAL_SCENE_RULES
    return UNIVERSAL_SCENE_EXAMPLE.replace(f", {STAGE_EXAMPLE}", ""), UNIVERSAL_SCENE_RULES.replace(f" {STAGE_RULES}", "")


def is_dark_style(style_id: Any) -> bool:
    """Fundo quase preto de propósito: a checagem de tela preta não se aplica."""
    bg = get_style(style_id)["palette"]["bg"].lstrip("#")
    return max(int(bg[i:i + 2], 16) for i in (0, 2, 4)) < 48


def _text(value: Any, limit: int) -> str:
    from core.video_factory.script_guard import compact_text_preserve_words

    clean = re.sub(r"\s+", " ", str(value or "")).strip() if isinstance(value, (str, int, float)) else ""
    return "" if clean.lower() in _EMPTY else compact_text_preserve_words(clean, limit)


def _choice(value: Any, options: Any) -> str:
    key = str(value or "").strip().lower()
    return key if key in options else ""


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")


def _infer_icon(scene: Dict[str, Any]) -> str:
    # O substantivo concreto da fala vale mais que o tema geral; sem desenho no acervo, segue a tabela.
    concept = concept_icon(scene.get("narration"))
    if concept and (concept in ICONS or icon_paths([concept])):
        return concept
    text = _plain(f"{scene.get('headline') or ''} {scene.get('narration') or ''}")
    for icon, words in _ICON_KEYWORDS:
        if any(re.search(rf"\b{re.escape(word)}", text) for word in words):
            return icon
    return "alert" if scene.get("visual_type") == "alert" else "idea"


def _chart_points(raw: Any) -> List[Dict[str, Any]]:
    points: List[Dict[str, Any]] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or isinstance(item.get("value"), bool):
            continue
        label = _text(item.get("label"), 28)
        try:
            value = float(str(item.get("value")).strip().replace(",", "."))
        except ValueError:
            continue
        if label and math.isfinite(value):
            points.append({"label": label, "value": round(value, 2), "unit": _text(item.get("unit"), 10)})
    return points[:6]


def _metric(raw: Any) -> Optional[Dict[str, str]]:
    if not isinstance(raw, dict):
        return None
    value = _text(raw.get("value"), 12)
    return {"value": value, "label": _text(raw.get("label"), 48)} if value else None


def normalize_visual_elements(scene: Dict[str, Any], losses: Optional[List[str]] = None) -> Dict[str, Any]:
    """Elementos visuais da cena, completados com os campos antigos do roteiro e sem criar dado novo."""
    raw = scene.get("visual_elements") if isinstance(scene.get("visual_elements"), dict) else {}
    director = scene.get("director") if isinstance(scene.get("director"), dict) else {}

    points = _chart_points(raw.get("chart_points")) or _chart_points(scene.get("chart_data"))
    metric = _metric(raw.get("metric"))
    if metric is None and not points:
        metric = _metric(scene.get("stat_callout"))
    if len(points) == 1:
        # Um ponto só não compara nada: vira número em destaque.
        only = points[0]
        number = f"{only['value']:g}".replace(".", ",")
        metric = metric or {"value": _text(f"{number}{only['unit'] if only['unit'][:1] in '%°xX' else ' ' + only['unit']}", 12), "label": only["label"]}
        points = []

    focus = raw.get("map_focus")
    if isinstance(focus, str):
        focus = {"label": focus}
    focus = focus if isinstance(focus, dict) else {}
    place = _text(focus.get("label"), 32)

    words = raw.get("highlight_words") if isinstance(raw.get("highlight_words"), list) else []
    words = [w for w in (_text(item, 28) for item in words) if w]
    if not words:
        headline = _plain(str(raw.get("headline") or scene.get("headline") or ""))
        words = [w for w in (scene.get("highlight_words") or []) if isinstance(w, str) and w and _plain(w) in headline]

    # Sem `stage` no roteiro, o palco padrão é derivado no render (`stage/timeline.ts`): gravá-lo aqui
    # congelaria pose, expressão e ícone caso a cena fosse editada depois.
    stage = normalize_stage(raw.get("stage"), scene.get("narration"), losses)

    icon = _choice(raw.get("icon"), ICONS)
    saved = raw.get("icon_paths")
    if not icon and _text(raw.get("icon"), 32):
        # Fora do vocabulário: vale se o acervo local tem o desenho.
        icon = next(iter(icon_paths([canonical_prop(raw["icon"])], saved)), "")
    icon = icon or _infer_icon(scene)
    callout = _text(raw.get("callout"), 60) or _text(scene.get("subheadline"), 60)
    headline = _text(raw.get("headline"), 60) or _text(scene.get("headline"), 60)
    # Gancho, loop, objeção e tarja de alerta: o roteador escolhe a animação.
    step = str((scene.get("step") or {}).get("key") or "")
    banner = next((str(e.get("label") or "") for e in (stage or {}).get("fx") or () if e["type"] == "alert_banner"), None)
    trigger = {"gancho": "hook", "abertura": "hook", "loop": "alert", "objecao": "alert"}.get(step) or ("alert" if banner is not None else "")
    alert = route_asset(banner or callout or headline, trigger, raw.get("asset_mode"))["lottie"] if trigger else ""
    # Ícone de selo, tópico, legenda ou quadro: estático, salvo se o roteiro pedir animado.
    mark = route_asset(icon, "legend" if points else "badge", raw.get("asset_mode")) if icon else {"renderer": "", "lottie": ""}
    wanted = [icon if mark["renderer"] == "iconify" else "", *(a.get("prop_in_hand") for a in (stage or {}).get("actors") or ()), *(p["kind"] for p in (stage or {}).get("props") or ())]
    drawings = icon_paths([w for w in wanted if w and w not in ("shirt", "hazard_bag")], saved)

    return {
        "headline": headline,
        "metric": metric,
        "chart_points": points,
        "map_focus": {"label": place, "origin": _text(focus.get("origin"), 28)} if place else None,
        "character_pose": _choice(raw.get("character_pose"), CHARACTER_POSES)
        or _DIRECTOR_POSES.get(str(director.get("character_action") or "").strip().lower(), ""),
        "expression": _choice(raw.get("expression"), EXPRESSIONS),
        "icon": icon,
        "icon_motion": "static" if raw.get("icon_motion") == "static" else icon_motion(icon, raw.get("asset_mode")),
        "callout": callout,
        **({"alert_lottie": alert} if alert else {}),
        **({"icon_lottie": mark["lottie"]} if mark["renderer"] != "iconify" and mark["lottie"] else {}),
        "highlight_words": words[:4],
        **({"stage": stage} if stage else {}),
        **({"icon_paths": drawings} if drawings else {}),
    }


def style_prompt_block(style_id: Any) -> str:
    """Contexto do estilo escolhido para o roteirista."""
    style = get_style(style_id)
    family = next(f for f in _registry()["families"] if f["id"] == style["family"])
    return f"Estilo visual: {style['nome']} ({style['descricao']}) Família: {family['nome']}."
