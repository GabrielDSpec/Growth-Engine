"""Refinador determinístico de DNA de Animação (somente FORMA, zero vazamento de conteúdo).

Responsabilidades:
- Normalizar e validar enums/hexadecimais vindos de VLMs locais (ex.: `qwen3.5:4b`).
- Aplicar Regras da Fábrica invioláveis:
  * Resolução sempre Full HD (`1080x1920` ou `1920x1080` a `30 fps`) — descarta resoluções < 720px;
  * `persistent_hud: False` e `contextual_overlays_only: True`;
  * `safe_zones_enforced: True`;
  * Classificação matemática real de `rhythm_label` e `hook_cut_density` a partir do FFprobe.
- Filtrar vazamentos de tema/jogos/itens da referência (ex.: "Stardew Valley", "ovo", "batata").
- Gerar `DNA_ANIMACAO.md` exclusivamente a partir do `dna_config.json` sanitizado + métricas FFprobe.
"""

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.video_factory.dna_continuous import CONTINUOUS_DNA_KEYS, continuous_directives

DNA_GUARD_VERSION = "1.0"

CAMERA_MOTIONS = ("static", "slow_ken_burns", "punch_in_emphasis", "dynamic_pan")
MOTION_ENERGIES = ("low", "medium", "high")
CUT_STYLES = ("hard_cut", "zoom_cut", "soft_fade")
TRANSITION_TYPES = ("hard_cut", "crossfade", "zoom_punch", "whip")
CAPTION_POSITIONS = ("bottom_safe", "center_lower", "center")
CAPTION_EMPHASIS = ("keyword_color", "scale_pop", "box_highlight", "clean")
CAPTION_WEIGHTS = ("bold", "heavy")
CAPTION_CASINGS = ("uppercase", "sentence")
CAPTION_STROKES = ("strong", "medium")
SUBJECT_ANCHORS = ("center", "center_left", "rule_of_thirds")
GRADE_MOODS = ("dark_cinematic", "high_contrast", "warm_gritty", "clean_vibrant")
RHYTHM_LABELS = ("slow", "medium", "fast")

PRESERVED_CHANNEL_KEYS = (
    "default_template",
    "visual_preset",
    "style_id",
    "scene_mode",
    "protagonist_character_id",
    "canal",
    "extracao",
)

_HEX_RE = re.compile(r"^#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})$")
_RES_RE = re.compile(r"\b(\d{3,4})\s*[x×]\s*(\d{3,4})\b", re.IGNORECASE)

# Termos de conteúdo literal / jogos / objetos que não pertencem ao DNA de forma
_CONTENT_LEAK_TERMS = (
    "stardew valley",
    "stardew",
    "minecraft",
    "roblox",
    "fortnite",
    "gta",
    "valorant",
    "terraria",
    "sims",
    "skyrim",
    "witcher",
    "elden ring",
    "pokemon",
    "pokémon",
    "mario",
    "zelda",
    "ovo",
    "ovos",
    "batata",
    "batatas",
    "agricultor",
    "fazenda",
    "colheita",
    "galinha",
    "galinhas",
    "vaca",
    "vacas",
    "trator",
    "semente",
    "sementes",
    "horta",
    "cenoura",
    "tomate",
    "milho",
    "abobora",
    "abóbora",
    "enxada",
    "regador",
    "personagem principal da referencia",
    "personagem principal da referência",
)
_CONTENT_LEAK_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(t) for t in _CONTENT_LEAK_TERMS) + r")\b",
    re.IGNORECASE,
)

_GRADE_DEFAULT_PALETTES: Dict[str, Dict[str, str]] = {
    "dark_cinematic": {
        "accent_alert": "#EF4444",
        "accent_positive": "#B7F34D",
        "text_primary": "#F8FAFC",
        "bg": "#0B1018",
        "secondary": "#38BDF8",
    },
    "high_contrast": {
        "accent_alert": "#FF3B30",
        "accent_positive": "#32D74B",
        "text_primary": "#FFFFFF",
        "bg": "#05070A",
        "secondary": "#FFD60A",
    },
    "warm_gritty": {
        "accent_alert": "#EA580C",
        "accent_positive": "#EAB308",
        "text_primary": "#FAF7F2",
        "bg": "#14110E",
        "secondary": "#D97706",
    },
    "clean_vibrant": {
        "accent_alert": "#F43F5E",
        "accent_positive": "#10B981",
        "text_primary": "#F8FAFC",
        "bg": "#0F172A",
        "secondary": "#60A5FA",
    },
}

_CAMERA_ALIASES = {
    "static": "static",
    "estatico": "static",
    "estático": "static",
    "fixo": "static",
    "fixa": "static",
    "slow_ken_burns": "slow_ken_burns",
    "ken_burns": "slow_ken_burns",
    "ken burns": "slow_ken_burns",
    "zoom suave": "slow_ken_burns",
    "zoom_in": "slow_ken_burns",
    "zoom lento": "slow_ken_burns",
    "pan lento": "slow_ken_burns",
    "punch_in_emphasis": "punch_in_emphasis",
    "punch_in": "punch_in_emphasis",
    "punch in": "punch_in_emphasis",
    "zoom impacto": "punch_in_emphasis",
    "enfase": "punch_in_emphasis",
    "dynamic_pan": "dynamic_pan",
    "pan": "dynamic_pan",
    "pan dinamico": "dynamic_pan",
    "pan dinâmico": "dynamic_pan",
    "movimento continuo": "dynamic_pan",
    "orbit": "dynamic_pan",
}

_ENERGY_ALIASES = {
    "low": "low",
    "baixa": "low",
    "baixo": "low",
    "calma": "low",
    "lento": "low",
    "medium": "medium",
    "media": "medium",
    "média": "medium",
    "moderada": "medium",
    "moderado": "medium",
    "high": "high",
    "alta": "high",
    "alto": "high",
    "intensa": "high",
    "rapida": "high",
    "rápida": "high",
}

_CUT_STYLE_ALIASES = {
    "hard_cut": "hard_cut",
    "corte seco": "hard_cut",
    "seco": "hard_cut",
    "direto": "hard_cut",
    "zoom_cut": "zoom_cut",
    "corte com zoom": "zoom_cut",
    "zoom": "zoom_cut",
    "soft_fade": "soft_fade",
    "fade": "soft_fade",
    "dissolve": "soft_fade",
    "suave": "soft_fade",
}

_TRANSITION_ALIASES = {
    "hard_cut": "hard_cut",
    "corte seco": "hard_cut",
    "cut": "hard_cut",
    "seco": "hard_cut",
    "crossfade": "crossfade",
    "dissolve": "crossfade",
    "fade": "crossfade",
    "zoom_punch": "zoom_punch",
    "zoom": "zoom_punch",
    "punch": "zoom_punch",
    "whip": "whip",
    "whip_pan": "whip",
    "chicote": "whip",
}

_CAPTION_POS_ALIASES = {
    "bottom_safe": "bottom_safe",
    "bottom": "bottom_safe",
    "inferior": "bottom_safe",
    "base": "bottom_safe",
    "terco inferior": "bottom_safe",
    "terço inferior": "bottom_safe",
    "center_lower": "center_lower",
    "centro inferior": "center_lower",
    "media inferior": "center_lower",
    "média inferior": "center_lower",
    "center": "center",
    "centro": "center",
    "meio": "center",
}

_CAPTION_EMPHASIS_ALIASES = {
    "keyword_color": "keyword_color",
    "cor": "keyword_color",
    "destaque de cor": "keyword_color",
    "color": "keyword_color",
    "scale_pop": "scale_pop",
    "pop": "scale_pop",
    "escala": "scale_pop",
    "zoom": "scale_pop",
    "box_highlight": "box_highlight",
    "box": "box_highlight",
    "caixa": "box_highlight",
    "fundo": "box_highlight",
    "clean": "clean",
    "limpo": "clean",
    "simples": "clean",
}

_CAPTION_WEIGHT_ALIASES = {
    "bold": "bold",
    "negrito": "bold",
    "medium": "bold",
    "heavy": "heavy",
    "extra_bold": "heavy",
    "extrabold": "heavy",
    "black": "heavy",
    "pesado": "heavy",
}

_CAPTION_CASING_ALIASES = {
    "uppercase": "uppercase",
    "upper": "uppercase",
    "maiuscula": "uppercase",
    "maiúscula": "uppercase",
    "caixa alta": "uppercase",
    "sentence": "sentence",
    "normal": "sentence",
    "mista": "sentence",
    "title": "sentence",
}

_CAPTION_STROKE_ALIASES = {
    "strong": "strong",
    "forte": "strong",
    "alto": "strong",
    "grossa": "strong",
    "medium": "medium",
    "medio": "medium",
    "médio": "medium",
    "suave": "medium",
}

_ANCHOR_ALIASES = {
    "center": "center",
    "centro": "center",
    "centralizado": "center",
    "center_left": "center_left",
    "esquerda": "center_left",
    "centro esquerda": "center_left",
    "rule_of_thirds": "rule_of_thirds",
    "tercos": "rule_of_thirds",
    "terços": "rule_of_thirds",
    "regra dos tercos": "rule_of_thirds",
    "regra dos terços": "rule_of_thirds",
}

_GRADE_ALIASES = {
    "dark_cinematic": "dark_cinematic",
    "dark": "dark_cinematic",
    "escuro": "dark_cinematic",
    "noturno": "dark_cinematic",
    "cinematic": "dark_cinematic",
    "cinematografico": "dark_cinematic",
    "high_contrast": "high_contrast",
    "alto contraste": "high_contrast",
    "contrastado": "high_contrast",
    "warm_gritty": "warm_gritty",
    "quente": "warm_gritty",
    "gritty": "warm_gritty",
    "vintage": "warm_gritty",
    "clean_vibrant": "clean_vibrant",
    "clean": "clean_vibrant",
    "vibrant": "clean_vibrant",
    "vibrante": "clean_vibrant",
    "limpo": "clean_vibrant",
}

_RHYTHM_ALIASES = {
    "slow": "slow",
    "lento": "slow",
    "calmo": "slow",
    "medium": "medium",
    "medio": "medium",
    "médio": "medium",
    "moderado": "medium",
    "fast": "fast",
    "rapido": "fast",
    "rápido": "fast",
    "agil": "fast",
    "ágil": "fast",
}

_LABELS_PT: Dict[str, Dict[str, str]] = {
    "camera_motion": {
        "static": "Câmera estática",
        "slow_ken_burns": "Ken Burns suave (zoom/pan lento)",
        "punch_in_emphasis": "Punch-in de ênfase",
        "dynamic_pan": "Pan dinâmico contínuo",
    },
    "motion_energy": {
        "low": "Baixa",
        "medium": "Média",
        "high": "Alta",
    },
    "cut_style": {
        "hard_cut": "Corte seco",
        "zoom_cut": "Corte com zoom",
        "soft_fade": "Dissolução suave",
    },
    "transition": {
        "hard_cut": "Corte seco (hard cut)",
        "crossfade": "Crossfade suave",
        "zoom_punch": "Zoom punch",
        "whip": "Whip pan",
    },
    "caption_position": {
        "bottom_safe": "Base segura (bottom safe)",
        "center_lower": "Centro-inferior",
        "center": "Centro",
    },
    "caption_emphasis": {
        "keyword_color": "Cor em palavra-chave",
        "scale_pop": "Pop de escala",
        "box_highlight": "Caixa de destaque",
        "clean": "Limpa (sem destaque extra)",
    },
    "caption_weight": {
        "bold": "Negrito (Bold)",
        "heavy": "Extra-pesado (Heavy/Black)",
    },
    "caption_casing": {
        "uppercase": "Caixa alta (UPPERCASE)",
        "sentence": "Frase normal (Sentence case)",
    },
    "caption_stroke": {
        "strong": "Forte (alto contraste mobile)",
        "medium": "Médio",
    },
    "subject_anchor": {
        "center": "Centralizado",
        "center_left": "Centro-esquerda",
        "rule_of_thirds": "Regra dos terços",
    },
    "grade_mood": {
        "dark_cinematic": "Escuro cinematográfico",
        "high_contrast": "Alto contraste",
        "warm_gritty": "Quente e texturizado",
        "clean_vibrant": "Limpo e vibrante",
    },
    "rhythm_label": {
        "slow": "Lento (< 5 cortes/min)",
        "medium": "Moderado (5–12 cortes/min)",
        "fast": "Rápido (> 12 cortes/min)",
    },
}


def _normalize_enum(value: Any, allowed: Sequence[str], aliases: Dict[str, str], default: str) -> str:
    raw = str(value or "").strip().lower()
    if not raw:
        return default
    if raw in allowed:
        return raw
    if raw in aliases:
        return aliases[raw]
    for alias, target in aliases.items():
        if alias in raw:
            return target
    return default


def _contains_content_leak(text: Any) -> bool:
    s = str(text or "").strip()
    if not s:
        return False
    return bool(_CONTENT_LEAK_RE.search(s))


def _sanitize_note_text(text: Any) -> str:
    s = re.sub(r"\s+", " ", str(text or "").strip())
    if not s or _contains_content_leak(s):
        return ""
    # Rejeita trechos que sugerem baixa resolução
    for m in _RES_RE.finditer(s):
        try:
            if min(int(m.group(1)), int(m.group(2))) < 720:
                return ""
        except ValueError:
            continue
    return s[:160]


def _normalize_hex(value: Any, fallback: str) -> str:
    raw = str(value or "").strip()
    match = _HEX_RE.match(raw)
    if not match:
        return fallback
    body = match.group(1)
    if len(body) == 3:
        body = "".join(ch * 2 for ch in body)
    return f"#{body.upper()}"


def _safe_float(value: Any, default: float) -> float:
    try:
        v = float(value)
        return v if v == v and v >= 0.0 else default
    except (TypeError, ValueError):
        return default


def _safe_int(value: Any, default: int, lo: int, hi: int) -> int:
    try:
        v = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


def _resolve_aspect_and_delivery(
    channel: Optional[Dict[str, Any]],
    ffprobe_metrics: Optional[Dict[str, Any]],
) -> Tuple[str, str]:
    ch = channel or {}
    fmt = str(ch.get("formato") or "").strip()
    if fmt == "9:16":
        return "1080x1920", "9:16"
    if fmt == "16:9":
        return "1920x1080", "16:9"
    dom = str((ffprobe_metrics or {}).get("resolucao_referencia") or "")
    if "x" in dom.lower():
        try:
            w, h = [int(p) for p in dom.lower().split("x", 1)]
            if h > w:
                return "1080x1920", "9:16"
        except ValueError:
            pass
    return "1920x1080", "16:9"


def _detect_low_res_claim(raw: Dict[str, Any]) -> Optional[str]:
    candidates: List[str] = []
    ds = raw.get("delivery_specs")
    if isinstance(ds, dict) and ds.get("resolution"):
        candidates.append(str(ds["resolution"]))
    rm = raw.get("ritmo_medido")
    if isinstance(rm, dict) and rm.get("resolucao_render_alvo"):
        candidates.append(str(rm["resolucao_render_alvo"]))
    for key in ("resolution", "resolucao", "resolucao_saida", "output_resolution"):
        if raw.get(key):
            candidates.append(str(raw[key]))
    for rule in (raw.get("regras_producao") or []):
        candidates.append(str(rule))

    for cand in candidates:
        for m in _RES_RE.finditer(cand):
            try:
                w, h = int(m.group(1)), int(m.group(2))
                if min(w, h) < 720:
                    return f"{w}x{h}"
            except ValueError:
                continue
    return None


def _detect_persistent_hud_claim(raw: Dict[str, Any]) -> bool:
    fo = raw.get("framing_and_overlays")
    if isinstance(fo, dict) and fo.get("persistent_hud") is True:
        return True
    if raw.get("persistent_hud") is True:
        return True
    blob_parts: List[str] = []
    for k in ("regras_producao", "notes", "observacoes"):
        val = raw.get(k)
        if isinstance(val, list):
            blob_parts.extend(str(x) for x in val)
        elif val:
            blob_parts.append(str(val))
    est = raw.get("estilo_visual")
    if isinstance(est, dict) and est.get("elementos_recorrentes"):
        val = est["elementos_recorrentes"]
        if isinstance(val, list):
            blob_parts.extend(str(x) for x in val)
        else:
            blob_parts.append(str(val))
    blob = " ".join(blob_parts).lower()
    return any(
        phrase in blob
        for phrase in (
            "hud fixo",
            "ui overlay obrigatório",
            "ui overlay obrigatorio",
            "overlay persistente",
            "barra de progresso fixa",
            "hud permanente",
            "persistent hud",
        )
    )


def _detect_content_leak_in_payload(raw: Dict[str, Any]) -> bool:
    def _walk(obj: Any) -> bool:
        if isinstance(obj, str):
            return _contains_content_leak(obj)
        if isinstance(obj, list):
            return any(_walk(x) for x in obj)
        if isinstance(obj, dict):
            return any(_walk(v) for k, v in obj.items() if k not in ("canal", "extracao", "metricas_ffmpeg"))
        return False

    return _walk(raw)


def _classify_rhythm(cuts_per_min: float) -> str:
    if cuts_per_min < 5.0:
        return "slow"
    if cuts_per_min <= 12.0:
        return "medium"
    return "fast"


def _classify_hook_density(hook_asl_sec: float) -> Tuple[str, str]:
    if hook_asl_sec >= 4.5:
        return "continuous_shot", "gancho em plano contínuo"
    if hook_asl_sec >= 2.2:
        return "moderate_cuts", "gancho com cortes moderados"
    return "rapid_cuts", "gancho com cortes rápidos"


def _get_nested(obj: Optional[Dict[str, Any]], *keys: str) -> Any:
    cur: Any = obj
    for k in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def _extract_override(overrides: Optional[Dict[str, Any]], dotted: str, flat_keys: Sequence[str] = ()) -> Any:
    if not isinstance(overrides, dict):
        return None
    parts = dotted.split(".")
    val = _get_nested(overrides, *parts)
    if val is not None and val != "":
        return val
    for fk in flat_keys:
        if fk in overrides and overrides[fk] is not None and overrides[fk] != "":
            return overrides[fk]
    return None


def refine_dna_payload(
    raw_vlm_data: Optional[Dict[str, Any]],
    ffprobe_metrics: Optional[Dict[str, Any]] = None,
    existing_config: Optional[Dict[str, Any]] = None,
    channel: Optional[Dict[str, Any]] = None,
    overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Sanitiza e normaliza payload de DNA mantendo exclusivamente FORMA + Regras da Fábrica."""
    raw = dict(raw_vlm_data) if isinstance(raw_vlm_data, dict) else {}
    existing = dict(existing_config) if isinstance(existing_config, dict) else {}
    metrics = dict(ffprobe_metrics) if isinstance(ffprobe_metrics, dict) else {}
    if not metrics and isinstance(existing.get("metricas_ffmpeg"), dict):
        metrics = dict(existing["metricas_ffmpeg"])

    notes: List[str] = []
    target_res, target_aspect = _resolve_aspect_and_delivery(channel, metrics)
    ref_res = str(metrics.get("resolucao_referencia") or _get_nested(existing, "delivery_specs", "reference_resolution") or "desconhecida")

    # 1. Delivery specs (sempre Full HD 30fps)
    low_res_claim = _detect_low_res_claim(raw)
    if low_res_claim:
        notes.append(
            f"Resolução travada em {target_res} a 30 fps (baixa resolução '{low_res_claim}' descartada)"
        )
    elif ref_res != "desconhecida" and ref_res != target_res:
        notes.append(
            f"Resolução de saída travada em {target_res} (referência original: {ref_res})"
        )

    delivery_specs = {
        "resolution": target_res,
        "aspect_ratio": target_aspect,
        "fps": 30,
        "reference_resolution": ref_res,
    }

    # 2. Pacing (calculado matematicamente a partir do FFprobe)
    has_ffprobe_pacing = any(
        k in metrics for k in ("asl_primeiros_5s_seg", "asl_geral_seg", "cortes_por_minuto_medio")
    )
    prev_pacing = existing.get("pacing") if isinstance(existing.get("pacing"), dict) else {}
    hook_asl = _safe_float(
        metrics.get("asl_primeiros_5s_seg") if has_ffprobe_pacing else prev_pacing.get("hook_asl_sec"),
        3.5,
    )
    body_asl = _safe_float(
        (
            metrics.get("asl_restante_seg")
            if metrics.get("asl_restante_seg") is not None
            else metrics.get("asl_geral_seg")
        )
        if has_ffprobe_pacing
        else prev_pacing.get("body_asl_sec"),
        5.0,
    )
    cuts_per_min = _safe_float(
        metrics.get("cortes_por_minuto_medio") if has_ffprobe_pacing else prev_pacing.get("cuts_per_min"),
        8.0,
    )

    computed_rhythm = _classify_rhythm(cuts_per_min)
    ov_rhythm = _extract_override(overrides, "pacing.rhythm_label", ("rhythm_label", "cadencia"))
    rhythm_label = (
        _normalize_enum(ov_rhythm, RHYTHM_LABELS, _RHYTHM_ALIASES, computed_rhythm)
        if ov_rhythm
        else computed_rhythm
    )
    hook_density, hook_density_label = _classify_hook_density(hook_asl)

    raw_hook_hint = str(
        _get_nested(raw, "pacing_hint", "hook_style")
        or _get_nested(raw, "ritmo", "gancho_5s_estilo")
        or _get_nested(raw, "pacing", "hook_cut_density_label")
        or ""
    ).lower()
    if hook_asl >= 4.5 and any(
        tok in raw_hook_hint for tok in ("corte frequente", "cortes frequentes", "corte rapido", "cortes rápidos", "cortes rapidos", "frenetico", "frenético")
    ):
        notes.append(
            f"Gancho reclassificado como '{hook_density_label}' (ASL medido nos 5s iniciais: {hook_asl:.2f}s)"
        )

    pacing = {
        "hook_asl_sec": round(hook_asl, 2),
        "body_asl_sec": round(body_asl, 2),
        "cuts_per_min": round(cuts_per_min, 2),
        "rhythm_label": rhythm_label,
        "hook_cut_density": hook_density,
        "hook_cut_density_label": hook_density_label,
    }

    # 3. Animation style
    raw_anim = raw.get("animation_style") if isinstance(raw.get("animation_style"), dict) else {}
    raw_ritmo = raw.get("ritmo") if isinstance(raw.get("ritmo"), dict) else {}
    default_cam = "slow_ken_burns" if rhythm_label != "fast" else "punch_in_emphasis"
    default_energy = "low" if rhythm_label == "slow" else ("high" if rhythm_label == "fast" else "medium")

    cam_in = _extract_override(overrides, "animation_style.camera_motion", ("camera_motion", "movimento_camera"))
    if cam_in is None:
        cam_in = raw_anim.get("camera_motion") or raw_ritmo.get("movimento_camera")
    energy_in = _extract_override(overrides, "animation_style.motion_energy", ("motion_energy",))
    if energy_in is None:
        energy_in = raw_anim.get("motion_energy") or raw_ritmo.get("densidade_visual")
    cut_in = _extract_override(overrides, "animation_style.cut_style", ("cut_style",))
    if cut_in is None:
        cut_in = raw_anim.get("cut_style")

    animation_style = {
        "camera_motion": _normalize_enum(cam_in, CAMERA_MOTIONS, _CAMERA_ALIASES, default_cam),
        "motion_energy": _normalize_enum(energy_in, MOTION_ENERGIES, _ENERGY_ALIASES, default_energy),
        "cut_style": _normalize_enum(cut_in, CUT_STYLES, _CUT_STYLE_ALIASES, "hard_cut"),
    }

    # 4. Transitions
    raw_tr = raw.get("transitions") if isinstance(raw.get("transitions"), dict) else {}
    tr_primary_in = _extract_override(overrides, "transitions.primary", ("transition_primary", "transicao_padrao"))
    if tr_primary_in is None:
        tr_primary_in = raw_tr.get("primary") or raw_ritmo.get("transicao_padrao")
    tr_primary = _normalize_enum(tr_primary_in, TRANSITION_TYPES, _TRANSITION_ALIASES, "hard_cut")
    default_dur = 0 if tr_primary == "hard_cut" else 180
    tr_dur_in = _extract_override(overrides, "transitions.duration_ms", ("transition_duration_ms",))
    if tr_dur_in is None:
        tr_dur_in = raw_tr.get("duration_ms")
    tr_between_in = _extract_override(overrides, "transitions.between_topics", ("between_topics",))
    if tr_between_in is None:
        tr_between_in = raw_tr.get("between_topics")
    transitions = {
        "primary": tr_primary,
        "duration_ms": _safe_int(tr_dur_in, default_dur, 0, 400),
        "between_topics": _normalize_enum(tr_between_in, TRANSITION_TYPES, _TRANSITION_ALIASES, "crossfade" if tr_primary == "hard_cut" else tr_primary),
    }

    # 5. Captions
    raw_cap = raw.get("captions") if isinstance(raw.get("captions"), dict) else {}
    raw_tip = raw.get("tipografia") if isinstance(raw.get("tipografia"), dict) else {}
    cap_pos_in = _extract_override(overrides, "captions.position", ("caption_position",))
    if cap_pos_in is None:
        cap_pos_in = raw_cap.get("position") or raw_tip.get("posicao_padrao")
    cap_emph_in = _extract_override(overrides, "captions.emphasis_style", ("caption_emphasis", "emphasis_style"))
    if cap_emph_in is None:
        cap_emph_in = raw_cap.get("emphasis_style") or raw_tip.get("estilo")
    cap_weight_in = _extract_override(overrides, "captions.weight", ("caption_weight",))
    if cap_weight_in is None:
        cap_weight_in = raw_cap.get("weight") or raw_tip.get("peso")
    cap_case_in = _extract_override(overrides, "captions.casing", ("caption_casing",))
    if cap_case_in is None:
        cap_case_in = raw_cap.get("casing") or ("uppercase" if raw_tip.get("caixa_alta") is True else "sentence" if raw_tip.get("caixa_alta") is False else "")
    cap_words_in = _extract_override(overrides, "captions.max_words_per_line", ("max_words_per_line",))
    if cap_words_in is None:
        cap_words_in = raw_cap.get("max_words_per_line")
    cap_stroke_in = _extract_override(overrides, "captions.stroke_shadow", ("stroke_shadow",))
    if cap_stroke_in is None:
        cap_stroke_in = raw_cap.get("stroke_shadow")

    captions = {
        "position": _normalize_enum(cap_pos_in, CAPTION_POSITIONS, _CAPTION_POS_ALIASES, "bottom_safe"),
        "emphasis_style": _normalize_enum(cap_emph_in, CAPTION_EMPHASIS, _CAPTION_EMPHASIS_ALIASES, "keyword_color"),
        "weight": _normalize_enum(cap_weight_in, CAPTION_WEIGHTS, _CAPTION_WEIGHT_ALIASES, "bold"),
        "casing": _normalize_enum(cap_case_in, CAPTION_CASINGS, _CAPTION_CASING_ALIASES, "uppercase"),
        "max_words_per_line": _safe_int(cap_words_in, 3 if target_aspect == "9:16" else 5, 2, 5),
        "stroke_shadow": _normalize_enum(cap_stroke_in, CAPTION_STROKES, _CAPTION_STROKE_ALIASES, "strong"),
    }

    # 6. Framing & Overlays (regras invioláveis da Fábrica)
    raw_fo = raw.get("framing_and_overlays") if isinstance(raw.get("framing_and_overlays"), dict) else {}
    if _detect_persistent_hud_claim(raw):
        notes.append("HUD fixo desativado (regra da Fábrica: overlays apenas contextuais)")
    anchor_in = _extract_override(overrides, "framing_and_overlays.subject_anchor", ("subject_anchor",))
    if anchor_in is None:
        anchor_in = raw_fo.get("subject_anchor")
    framing_and_overlays = {
        "subject_anchor": _normalize_enum(anchor_in, SUBJECT_ANCHORS, _ANCHOR_ALIASES, "center"),
        "safe_zones_enforced": True,
        "persistent_hud": False,
        "contextual_overlays_only": True,
    }

    # 7. Color & Contrast (sem cores literais de cenário)
    raw_cc = raw.get("color_and_contrast") if isinstance(raw.get("color_and_contrast"), dict) else {}
    raw_pal = raw.get("paleta_cores") if isinstance(raw.get("paleta_cores"), dict) else {}
    mood_in = _extract_override(overrides, "color_and_contrast.grade_mood", ("grade_mood",))
    if mood_in is None:
        mood_in = raw_cc.get("grade_mood")
    grade_mood = _normalize_enum(mood_in, GRADE_MOODS, _GRADE_ALIASES, "dark_cinematic")
    defaults = _GRADE_DEFAULT_PALETTES[grade_mood]

    color_and_contrast = {
        "grade_mood": grade_mood,
        "accent_alert": _normalize_hex(raw_cc.get("accent_alert") or raw_pal.get("destaque"), defaults["accent_alert"]),
        "accent_positive": _normalize_hex(raw_cc.get("accent_positive") or raw_pal.get("primaria"), defaults["accent_positive"]),
        "text_primary": _normalize_hex(raw_cc.get("text_primary") or raw_pal.get("texto"), defaults["text_primary"]),
    }

    if _detect_content_leak_in_payload(raw):
        notes.append("Referências a jogos/objetos/enredo literal descartadas (DNA restrito à forma)")

    # Monta objeto final preservando chaves de configuração do canal
    refined: Dict[str, Any] = {}
    for pk in PRESERVED_CHANNEL_KEYS:
        if pk in existing:
            refined[pk] = existing[pk]
    for ck in CONTINUOUS_DNA_KEYS:
        if isinstance(existing.get(ck), (dict, list)) and existing[ck]:
            refined[ck] = existing[ck]

    if channel and "canal" not in refined:
        refined["canal"] = {
            "id": channel.get("id"),
            "slug": channel.get("slug"),
            "nome": channel.get("nome"),
            "formato": channel.get("formato", target_aspect),
        }

    refined["dna_guard_version"] = DNA_GUARD_VERSION
    refined["delivery_specs"] = delivery_specs
    refined["pacing"] = pacing
    refined["animation_style"] = animation_style
    refined["transitions"] = transitions
    refined["captions"] = captions
    refined["framing_and_overlays"] = framing_and_overlays
    refined["color_and_contrast"] = color_and_contrast
    refined["refinement_notes"] = notes

    # Projeção retrocompatível para Remotion (`DnaMotion2D.tsx` / `types.ts`)
    refined["paleta_cores"] = {
        "primaria": color_and_contrast["accent_positive"],
        "secundaria": defaults["secondary"],
        "destaque": color_and_contrast["accent_alert"],
        "fundo": defaults["bg"],
        "texto": color_and_contrast["text_primary"],
    }
    refined["tipografia"] = {
        "estilo": captions["emphasis_style"],
        "peso": captions["weight"],
        "caixa_alta": captions["casing"] == "uppercase",
        "posicao_padrao": captions["position"],
    }
    refined["ritmo"] = {
        "gancho_5s_estilo": hook_density_label,
        "transicao_padrao": transitions["primary"],
        "densidade_visual": animation_style["motion_energy"],
        "movimento_camera": animation_style["camera_motion"],
    }
    refined["ritmo_medido"] = {
        "asl_geral_seg": round(_safe_float(metrics.get("asl_geral_seg"), body_asl), 2),
        "asl_primeiros_5s_seg": pacing["hook_asl_sec"],
        "asl_restante_seg": pacing["body_asl_sec"],
        "cortes_por_minuto_medio": pacing["cuts_per_min"],
        "fps_medio": round(_safe_float(metrics.get("fps_medio"), 30.0), 2),
        "resolucao_referencia": ref_res,
        "resolucao_render_alvo": target_res,
        "proporcao_alvo": target_aspect,
    }
    if metrics:
        refined["metricas_ffmpeg"] = metrics
    return refined


# Aliases descritivos
extract_form_dna = refine_dna_payload
sanitize_dna_config = refine_dna_payload


def render_dna_markdown(
    channel_name: str,
    dna_config: Dict[str, Any],
    ffprobe_metrics: Optional[Dict[str, Any]] = None,
) -> str:
    """Gera `DNA_ANIMACAO.md` 100% determinístico a partir do `dna_config.json` sanitizado."""
    cfg = dna_config if isinstance(dna_config, dict) else {}
    metrics = ffprobe_metrics if isinstance(ffprobe_metrics, dict) else (cfg.get("metricas_ffmpeg") or {})
    ds = cfg.get("delivery_specs") or {}
    pc = cfg.get("pacing") or {}
    an = cfg.get("animation_style") or {}
    tr = cfg.get("transitions") or {}
    cp = cfg.get("captions") or {}
    fo = cfg.get("framing_and_overlays") or {}
    cc = cfg.get("color_and_contrast") or {}
    notes = cfg.get("refinement_notes") or []
    ext = cfg.get("extracao") or {}

    lbl = _LABELS_PT
    ch_title = str(channel_name or _get_nested(cfg, "canal", "nome") or "Canal").strip()
    total_refs = metrics.get("total_videos_referencia", 0)
    dur_med = metrics.get("duracao_media_seg", "—")
    fps_ref = metrics.get("fps_medio", ds.get("fps", 30))
    asl_geral = metrics.get("asl_geral_seg", pc.get("body_asl_sec", "—"))
    ref_res = ds.get("reference_resolution") or metrics.get("resolucao_referencia") or "desconhecida"
    target_res = ds.get("resolution") or "1080x1920"
    target_aspect = ds.get("aspect_ratio") or "9:16"
    target_fps = ds.get("fps", 30)

    lines = [
        f"# DNA de Animação — {ch_title}",
        "",
        "> Documento gerado automaticamente a partir da **forma** extraída (sem conteúdo literal de vídeos de referência) e validado pelas **Regras da Fábrica**.",
        "",
        "## 1. Métricas Reais (FFmpeg/FFprobe)",
        "",
        f"- **Vídeos de referência analisados:** `{total_refs}`",
        f"- **Saída obrigatória (Full HD):** `{target_res}` (`{target_aspect}`) a `{target_fps} fps`",
        f"- **Resolução original da referência (apenas proporção):** `{ref_res}`",
        f"- **FPS médio medido:** `{fps_ref}`",
        f"- **Duração média:** `{dur_med}s`",
        f"- **ASL geral:** `{asl_geral}s`",
        f"- **ASL nos 5s iniciais (gancho):** `{pc.get('hook_asl_sec', '—')}s`",
        f"- **ASL no corpo:** `{pc.get('body_asl_sec', '—')}s`",
        f"- **Cortes por minuto:** `{pc.get('cuts_per_min', '—')}`",
    ]
    if ext.get("modelo"):
        lines.append(f"- **Modelo de visão:** `{ext['modelo']}` · **Extraído em (UTC):** `{ext.get('extraido_em_utc', '—')}`")

    lines += [f"- **{part.replace('=', ':** ', 1)}" for part in continuous_directives(cfg)]

    lines.extend([
        "",
        "## 2. Estilo de Animação & Movimento de Câmera",
        "",
        f"- **Movimento de câmera:** {lbl['camera_motion'].get(an.get('camera_motion', ''), an.get('camera_motion', '—'))} (`{an.get('camera_motion', '—')}`)",
        f"- **Energia de movimento:** {lbl['motion_energy'].get(an.get('motion_energy', ''), an.get('motion_energy', '—'))} (`{an.get('motion_energy', '—')}`)",
        f"- **Estilo de corte:** {lbl['cut_style'].get(an.get('cut_style', ''), an.get('cut_style', '—'))} (`{an.get('cut_style', '—')}`)",
        "",
        "## 3. Transições & Ritmo de Edição (Pacing)",
        "",
        f"- **Cadência classificada:** {lbl['rhythm_label'].get(pc.get('rhythm_label', ''), pc.get('rhythm_label', '—'))} (`{pc.get('rhythm_label', '—')}`)",
        f"- **Diagnóstico real do gancho (0–5s):** {pc.get('hook_cut_density_label', '—')} (`{pc.get('hook_cut_density', '—')}`)",
        f"- **Transição principal:** {lbl['transition'].get(tr.get('primary', ''), tr.get('primary', '—'))} (`{tr.get('primary', '—')}`, `{tr.get('duration_ms', 0)} ms`)",
        f"- **Transição entre tópicos:** {lbl['transition'].get(tr.get('between_topics', ''), tr.get('between_topics', '—'))} (`{tr.get('between_topics', '—')}`)",
        "",
        "## 4. Legendas & Tipografia Mobile-First",
        "",
        f"- **Posição:** {lbl['caption_position'].get(cp.get('position', ''), cp.get('position', '—'))} (`{cp.get('position', '—')}`)",
        f"- **Ênfase:** {lbl['caption_emphasis'].get(cp.get('emphasis_style', ''), cp.get('emphasis_style', '—'))} (`{cp.get('emphasis_style', '—')}`)",
        f"- **Peso tipográfico:** {lbl['caption_weight'].get(cp.get('weight', ''), cp.get('weight', '—'))} (`{cp.get('weight', '—')}`)",
        f"- **Caixa do texto:** {lbl['caption_casing'].get(cp.get('casing', ''), cp.get('casing', '—'))} (`{cp.get('casing', '—')}`)",
        f"- **Máximo de palavras por linha:** `{cp.get('max_words_per_line', 3)}`",
        f"- **Contorno / sombra:** {lbl['caption_stroke'].get(cp.get('stroke_shadow', ''), cp.get('stroke_shadow', '—'))} (`{cp.get('stroke_shadow', '—')}`)",
        "",
        "## 5. Composição, Enquadramento & Regra de Overlays Contextuais",
        "",
        f"- **Âncora do sujeito:** {lbl['subject_anchor'].get(fo.get('subject_anchor', ''), fo.get('subject_anchor', '—'))} (`{fo.get('subject_anchor', '—')}`)",
        f"- **Safe zones obrigatórias:** `{'Ativado' if fo.get('safe_zones_enforced', True) else 'Desativado'}`",
        f"- **HUD / UI persistente fixo:** `{'Desativado (regra inviolável)' if not fo.get('persistent_hud', False) else 'Ativado'}`",
        f"- **Overlays apenas contextuais (Moodles / gráficos / callouts):** `{'Ativado' if fo.get('contextual_overlays_only', True) else 'Desativado'}`",
        "",
        "## 6. Grade de Cor & Regras Obrigatórias da Fábrica",
        "",
        f"- **Clima de cor:** {lbl['grade_mood'].get(cc.get('grade_mood', ''), cc.get('grade_mood', '—'))} (`{cc.get('grade_mood', '—')}`)",
        f"- **Cor de destaque / alerta:** `{cc.get('accent_alert', '#EF4444')}`",
        f"- **Cor positiva / primária:** `{cc.get('accent_positive', '#B7F34D')}`",
        f"- **Cor primária de texto:** `{cc.get('text_primary', '#F8FAFC')}`",
        f"- **Versão do refinador:** `dna_guard v{cfg.get('dna_guard_version', DNA_GUARD_VERSION)}`",
    ])

    if notes:
        lines.extend(["", "### Ajustes aplicados pelas Regras da Fábrica", ""])
        for n in notes:
            lines.append(f"- {n}")

    return "\n".join(lines).strip() + "\n"
