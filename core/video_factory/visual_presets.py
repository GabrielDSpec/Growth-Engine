import copy
import json
from typing import Any, Dict, List, Optional

VISUAL_PRESETS: Dict[str, Dict[str, Any]] = {
    "pz_dark_isometric": {
        "id": "pz_dark_isometric",
        "name": "Project Zomboid / LEMMiNO 3D Atmosférico",
        "description": "Diorama escuro isométrico com chuva/neblina, bloom sutil nos alertas, film grain leve e vinheta cinematográfica.",
        "recommended_template": "pz_3d_isometric",
        "palette": {
            "bg": "#080C0E",
            "surface": "#0E1519",
            "primary": "#1B2823",
            "accent": "#B7F34D",
            "text": "#F8FAFC",
            "fog": "#080C0E",
        },
        "typography": {
            "headingFont": "Plus Jakarta Sans, Segoe UI, sans-serif",
            "bodyFont": "DM Mono, Consolas, monospace",
            "captionStyle": "tactical",
        },
        "motion": {
            "posterizeFps": 0,
            "cameraShake": 0.08,
            "cutGlitchFrames": 2,
        },
        "shader": {
            "mode": "pz_dark_isometric",
            "grain": 0.14,
            "vignette": 0.42,
            "chromaticAberration": 0.08,
            "scanlines": 0.0,
            "crtCurvature": 0.0,
            "dithering": 0.0,
            "colorQuantize": 0.0,
            "bloom": 0.26,
            "halftone": 0.0,
            "selectiveRed": 0.0,
            "spotlight": 0.15,
            "temperature": 0.46,
        },
    },
    "retro_vhs_crt": {
        "id": "retro_vhs_crt",
        "name": "Analog Horror / VHS & CRT Retro",
        "description": "Scanlines analógicas, curvatura CRT, aberração cromática RGB, tracking VHS nos cortes e grão de fita.",
        "recommended_template": "pz_3d_isometric",
        "palette": {
            "bg": "#0A0910",
            "surface": "#151221",
            "primary": "#261B36",
            "accent": "#38F2AF",
            "text": "#F1F5F9",
            "fog": "#0E0B18",
        },
        "typography": {
            "headingFont": "DM Mono, Consolas, monospace",
            "bodyFont": "DM Mono, Consolas, monospace",
            "captionStyle": "vhs",
        },
        "motion": {
            "posterizeFps": 24,
            "cameraShake": 0.16,
            "cutGlitchFrames": 5,
        },
        "shader": {
            "mode": "retro_vhs_crt",
            "grain": 0.28,
            "vignette": 0.50,
            "chromaticAberration": 0.42,
            "scanlines": 0.45,
            "crtCurvature": 0.18,
            "dithering": 0.0,
            "colorQuantize": 0.0,
            "bloom": 0.18,
            "halftone": 0.0,
            "selectiveRed": 0.0,
            "spotlight": 0.0,
            "temperature": 0.40,
        },
    },
    "ps1_dither_diorama": {
        "id": "ps1_dither_diorama",
        "name": "Retro 3D / Bayer Dithering (PS1/Indie)",
        "description": "Ordered Bayer 4×4 dithering autêntico, quantização de paleta 6 níveis, pixel scale estilizado e contraste forte.",
        "recommended_template": "pz_3d_isometric",
        "palette": {
            "bg": "#0C1016",
            "surface": "#18202B",
            "primary": "#243447",
            "accent": "#FACC15",
            "text": "#F8FAFC",
            "fog": "#111824",
        },
        "typography": {
            "headingFont": "DM Mono, Consolas, monospace",
            "bodyFont": "DM Mono, Consolas, monospace",
            "captionStyle": "pixel",
        },
        "motion": {
            "posterizeFps": 15,
            "cameraShake": 0.05,
            "cutGlitchFrames": 3,
        },
        "shader": {
            "mode": "ps1_dither_diorama",
            "grain": 0.12,
            "vignette": 0.35,
            "chromaticAberration": 0.10,
            "scanlines": 0.14,
            "crtCurvature": 0.0,
            "dithering": 0.75,
            "colorQuantize": 6.0,
            "bloom": 0.08,
            "halftone": 0.0,
            "selectiveRed": 0.0,
            "spotlight": 0.0,
            "temperature": 0.45,
        },
    },
    "vox_editorial_collage": {
        "id": "vox_editorial_collage",
        "name": "Vox / Editorial & Papel Tátil",
        "description": "Paleta editorial creme/amarelo/carvão, textura tátil de papel + halftone e animação stop-motion a 12 fps.",
        "recommended_template": "dna_2d",
        "palette": {
            "bg": "#F5EFE2",
            "surface": "#FFFBF2",
            "primary": "#202124",
            "accent": "#EAB308",
            "text": "#171717",
            "fog": "#E6DEC8",
        },
        "typography": {
            "headingFont": "Plus Jakarta Sans, Segoe UI, sans-serif",
            "bodyFont": "Plus Jakarta Sans, Segoe UI, sans-serif",
            "captionStyle": "editorial",
        },
        "motion": {
            "posterizeFps": 12,
            "cameraShake": 0.0,
            "cutGlitchFrames": 0,
        },
        "shader": {
            "mode": "vox_editorial_collage",
            "grain": 0.16,
            "vignette": 0.18,
            "chromaticAberration": 0.0,
            "scanlines": 0.0,
            "crtCurvature": 0.0,
            "dithering": 0.0,
            "colorQuantize": 0.0,
            "bloom": 0.0,
            "halftone": 0.25,
            "selectiveRed": 0.0,
            "spotlight": 0.0,
            "temperature": 0.65,
        },
    },
    "noir_investigative": {
        "id": "noir_investigative",
        "name": "Noir Investigativo / MagnatesMedia",
        "description": "Alto contraste monocromático com destaque seletivo em vermelho carmesim, holofote tungstênio animado e grão 35mm.",
        "recommended_template": "pz_3d_isometric",
        "palette": {
            "bg": "#070709",
            "surface": "#121216",
            "primary": "#1E1E24",
            "accent": "#DC2626",
            "text": "#F4F4F5",
            "fog": "#09090C",
        },
        "typography": {
            "headingFont": "Plus Jakarta Sans, Segoe UI, sans-serif",
            "bodyFont": "DM Mono, Consolas, monospace",
            "captionStyle": "noir",
        },
        "motion": {
            "posterizeFps": 24,
            "cameraShake": 0.10,
            "cutGlitchFrames": 4,
        },
        "shader": {
            "mode": "noir_investigative",
            "grain": 0.30,
            "vignette": 0.62,
            "chromaticAberration": 0.14,
            "scanlines": 0.0,
            "crtCurvature": 0.0,
            "dithering": 0.0,
            "colorQuantize": 0.0,
            "bloom": 0.12,
            "halftone": 0.0,
            "selectiveRed": 0.90,
            "spotlight": 0.65,
            "temperature": 0.56,
        },
    },
    "cyber_dark_tech": {
        "id": "cyber_dark_tech",
        "name": "Dark Tech / Neon Bloom",
        "description": "Obsidian profundo (#070B14) com neon ciano/magenta, bloom intenso, scanlines ultrafinas e legendas cinéticas.",
        "recommended_template": "dna_2d",
        "palette": {
            "bg": "#070B14",
            "surface": "#0F172A",
            "primary": "#162447",
            "accent": "#22D3EE",
            "text": "#F8FAFC",
            "fog": "#070B14",
        },
        "typography": {
            "headingFont": "Plus Jakarta Sans, Segoe UI, sans-serif",
            "bodyFont": "DM Mono, Consolas, monospace",
            "captionStyle": "neon",
        },
        "motion": {
            "posterizeFps": 0,
            "cameraShake": 0.04,
            "cutGlitchFrames": 3,
        },
        "shader": {
            "mode": "cyber_dark_tech",
            "grain": 0.10,
            "vignette": 0.34,
            "chromaticAberration": 0.22,
            "scanlines": 0.12,
            "crtCurvature": 0.0,
            "dithering": 0.0,
            "colorQuantize": 0.0,
            "bloom": 0.55,
            "halftone": 0.0,
            "selectiveRed": 0.0,
            "spotlight": 0.20,
            "temperature": 0.35,
        },
    },
}

UNIT_SHADER_KEYS = {
    "grain",
    "vignette",
    "chromaticAberration",
    "scanlines",
    "crtCurvature",
    "dithering",
    "bloom",
    "halftone",
    "selectiveRed",
    "spotlight",
    "temperature",
}


def list_visual_presets() -> List[Dict[str, Any]]:
    return [copy.deepcopy(p) for p in VISUAL_PRESETS.values()]


def _clamp(value: Any, low: float, high: float, default: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return round(max(low, min(high, num)), 4)


def resolve_visual_preset(
    preset_id: Optional[str] = None,
    overrides: Optional[Dict[str, Any]] = None,
    channel: Optional[Dict[str, Any]] = None,
    template_type: Optional[str] = None,
) -> Dict[str, Any]:
    """Resolve preset visual efetivo (override explícito > padrão do canal > template) com clamp 0..1."""
    chosen_id = str(preset_id or "").strip().lower()

    if not chosen_id and channel:
        dna_cfg = channel.get("dna_config")
        if not isinstance(dna_cfg, dict):
            try:
                dna_cfg = json.loads(channel.get("dna_config_json") or "{}")
            except (TypeError, ValueError):
                dna_cfg = {}
        chosen_id = str(
            channel.get("visual_preset")
            or (dna_cfg.get("visual_preset") if isinstance(dna_cfg, dict) else "")
            or ""
        ).strip().lower()

    if chosen_id not in VISUAL_PRESETS:
        if str(template_type or "").strip().lower() == "pz_3d_isometric":
            chosen_id = "pz_dark_isometric"
        else:
            chosen_id = "cyber_dark_tech"

    resolved = copy.deepcopy(VISUAL_PRESETS[chosen_id])

    if isinstance(overrides, dict):
        shader = resolved["shader"]
        for key, raw_val in overrides.items():
            if raw_val is None or raw_val == "":
                continue
            if key in UNIT_SHADER_KEYS:
                shader[key] = _clamp(raw_val, 0.0, 1.0, float(shader.get(key, 0.0)))
            elif key == "colorQuantize":
                shader[key] = _clamp(raw_val, 0.0, 32.0, float(shader.get(key, 0.0)))
            elif key == "mode":
                mode_str = str(raw_val).strip()
                if mode_str in VISUAL_PRESETS or mode_str == "none":
                    shader["mode"] = mode_str
            elif key == "posterizeFps":
                resolved["motion"]["posterizeFps"] = int(_clamp(raw_val, 0, 30, 0))

    return resolved
