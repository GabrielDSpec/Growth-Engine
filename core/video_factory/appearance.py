"""Ficha de aparência de um personagem (`appearance`): só ids fechados e cores, iguais aos de `stage/appearance.ts`."""

import re
import unicodedata
from typing import Any, Dict

BUILDS = ("slim", "average", "athletic", "heavy")
HAIR_STYLES = ("bald", "buzz", "short", "medium", "long", "curly", "bun", "ponytail")
FACIAL_HAIR = ("none", "stubble", "goatee", "full_beard", "mustache", "handlebar")
EYE_STYLES = ("normal", "narrow", "wide")
GLASSES = ("none", "round", "square", "sunglasses")
HATS = ("none", "cap", "beanie", "fedora")
TOPS = ("tshirt", "hoodie", "jacket", "suit", "shirt", "tank")
BOTTOMS = ("jeans", "trousers", "shorts", "skirt")
MIN_HEIGHT, MAX_HEIGHT = 0.75, 1.25

OPTIONS: Dict[str, tuple] = {
    "build": BUILDS, "hair_style": HAIR_STYLES, "facial_hair": FACIAL_HAIR, "eye_style": EYE_STYLES,
    "glasses": GLASSES, "hat": HATS, "top": TOPS, "bottom": BOTTOMS,
}
COLOR_KEYS = ("skin_tone", "hair_color", "facial_hair_color", "eye_color", "top_color", "bottom_color", "shoes_color")

COLORS = {
    "red": "#E5484D", "vermelho": "#E5484D", "blue": "#3B82F6", "azul": "#3B82F6", "green": "#39FF6A", "verde": "#39FF6A",
    "yellow": "#FFD21F", "amarelo": "#FFD21F", "orange": "#FF8A3D", "laranja": "#FF8A3D", "purple": "#8B5CF6", "roxo": "#8B5CF6",
    "pink": "#F472B6", "rosa": "#F472B6", "white": "#FFFFFF", "branco": "#FFFFFF", "black": "#1B1B1F", "preto": "#1B1B1F",
    "gray": "#8A8F98", "cinza": "#8A8F98", "cyan": "#22D3EE", "ciano": "#22D3EE", "brown": "#8A5A3B", "marrom": "#8A5A3B",
}
# Tons de roupa que não existem no vocabulário curto do palco; verde e azul de tecido são menos acesos que os de efeito.
CLOTHES = {
    **COLORS, "grey": "#8A8F98", "green": "#3F7D4E", "verde": "#3F7D4E", "navy": "#26355E", "azul marinho": "#26355E", "marinho": "#26355E", "dark blue": "#26355E",
    "azul escuro": "#26355E", "beige": "#D8C3A0", "bege": "#D8C3A0", "khaki": "#A8956A", "caqui": "#A8956A", "olive": "#5E6B3A", "oliva": "#5E6B3A",
    "dark green": "#2F5238", "verde escuro": "#2F5238", "burgundy": "#7A2436", "vinho": "#7A2436", "cream": "#F1E6CF", "creme": "#F1E6CF",
    "dark gray": "#4A4D55", "dark grey": "#4A4D55", "cinza escuro": "#4A4D55", "light gray": "#C4C8CE", "cinza claro": "#C4C8CE", "denim": "#3E5C8A", "teal": "#2A8C8C",
}
SKINS = {
    "porcelain": "#F8DCC8", "porcelana": "#F8DCC8", "light": "#F2C9A5", "clara": "#F2C9A5", "fair": "#F2C9A5", "pale": "#F8DCC8", "palida": "#F8DCC8", "white": "#F2C9A5", "branca": "#F2C9A5",
    "medium": "#E0A878", "media": "#E0A878", "tan": "#C98E5E", "bronzeada": "#C98E5E", "morena": "#B87B4C", "olive": "#C99B6B", "oliva": "#C99B6B",
    "brown": "#9A6240", "parda": "#B87B4C", "marrom": "#9A6240", "dark": "#6E4229", "escura": "#6E4229", "negra": "#6E4229", "black": "#5A3522", "preta": "#5A3522", "deep": "#4A2B1B",
}
HAIRS = {
    "black": "#1E1B22", "preto": "#1E1B22", "dark": "#2E2420", "dark brown": "#3A2517", "castanho escuro": "#3A2517", "brown": "#5A3821", "castanho": "#5A3821", "marrom": "#5A3821",
    "light brown": "#8A5E38", "castanho claro": "#8A5E38", "blonde": "#D9B45A", "blond": "#D9B45A", "loiro": "#D9B45A", "red": "#A8432A", "ruivo": "#B5502A", "ginger": "#C9622B", "auburn": "#7E3322",
    "gray": "#8F9298", "grey": "#8F9298", "grisalho": "#8F9298", "cinza": "#8F9298", "white": "#E9E9EC", "branco": "#E9E9EC", "silver": "#C2C6CC",
}
EYES = {
    "brown": "#5B3A22", "castanho": "#5B3A22", "castanhos": "#5B3A22", "dark": "#2A1C14", "black": "#1C1512", "preto": "#1C1512", "hazel": "#8A6A34", "mel": "#9A7030", "amber": "#B07A2A",
    "green": "#3E8E5A", "verde": "#3E8E5A", "verdes": "#3E8E5A", "blue": "#3C7DD9", "azul": "#3C7DD9", "azuis": "#3C7DD9", "gray": "#7C8894", "grey": "#7C8894", "cinza": "#7C8894", "red": "#C0302B", "vermelho": "#C0302B",
}
_PALETTES = {"skin_tone": SKINS, "hair_color": HAIRS, "facial_hair_color": HAIRS, "eye_color": EYES}

# Como os modelos de linguagem costumam chamar cada opção.
_ALIASES: Dict[str, Dict[str, str]] = {
    "build": {"thin": "slim", "skinny": "slim", "lean": "slim", "magro": "slim", "magra": "slim", "normal": "average", "medium": "average", "medio": "average", "muscular": "athletic", "strong": "athletic",
              "forte": "athletic", "atletico": "athletic", "atletica": "athletic", "fat": "heavy", "large": "heavy", "stocky": "heavy", "overweight": "heavy", "gordo": "heavy", "gorda": "heavy", "robusto": "heavy", "robusta": "heavy"},
    "hair_style": {"none": "bald", "careca": "bald", "shaved": "buzz", "raspado": "buzz", "curto": "short", "medio": "medium", "bob": "medium", "shoulder_length": "medium", "longo": "long", "comprido": "long",
                   "afro": "curly", "wavy": "curly", "cacheado": "curly", "crespo": "curly", "coque": "bun", "rabo_de_cavalo": "ponytail", "pony_tail": "ponytail", "messy": "short", "straight": "medium"},
    "facial_hair": {"clean": "none", "clean_shaven": "none", "sem_barba": "none", "barba": "full_beard", "beard": "full_beard", "barba_cheia": "full_beard", "barba_por_fazer": "stubble", "cavanhaque": "goatee",
                    "bigode": "mustache", "moustache": "mustache", "short_beard": "stubble"},
    "eye_style": {"round": "wide", "big": "wide", "large": "wide", "grandes": "wide", "squinted": "narrow", "tired": "narrow", "puxados": "narrow", "small": "narrow", "almond": "normal"},
    "glasses": {"no": "none", "false": "none", "sem_oculos": "none", "yes": "round", "true": "round", "oculos": "round", "redondos": "round", "quadrados": "square", "rectangular": "square", "reading": "square",
                "escuros": "sunglasses", "oculos_escuros": "sunglasses", "dark": "sunglasses"},
    "hat": {"no": "none", "false": "none", "sem_chapeu": "none", "bone": "cap", "baseball_cap": "cap", "quepe": "cap", "touca": "beanie", "gorro": "beanie", "chapeu": "fedora", "hat": "fedora"},
    "top": {"t_shirt": "tshirt", "tee": "tshirt", "camiseta": "tshirt", "blouse": "shirt", "blusa": "shirt", "camisa": "shirt", "polo": "shirt", "uniform": "shirt", "uniforme": "shirt", "sweater": "hoodie", "moletom": "hoodie",
            "sweatshirt": "hoodie", "coat": "jacket", "jaqueta": "jacket", "casaco": "jacket", "trench_coat": "jacket", "blazer": "suit", "terno": "suit", "tank_top": "tank", "regata": "tank", "vest": "tank"},
    "bottom": {"pants": "trousers", "calca": "trousers", "slacks": "trousers", "cargo": "trousers", "jean": "jeans", "short": "shorts", "bermuda": "shorts", "saia": "skirt", "dress": "skirt", "vestido": "skirt"},
}


def plain_key(value: Any) -> str:
    text = unicodedata.normalize("NFD", str(value or "").strip().lower())
    return re.sub(r"[^a-z0-9]+", "_", "".join(c for c in text if unicodedata.category(c) != "Mn")).strip("_")


def color_of(value: Any, palette: Dict[str, str]) -> str:
    """Cor em `#RRGGBB` a partir de um hex ou de um nome em português ou inglês; vazio quando não existe."""
    text = str(value or "").strip()
    if re.fullmatch(r"#[0-9A-Fa-f]{6}", text):
        return text.upper()
    words = plain_key(text).replace("_", " ")
    return palette.get(words) or next((palette[w] for w in words.split() if w in palette), "")


def normalize_appearance(raw: Any) -> Dict[str, Any]:
    """Ficha válida só com o que foi informado; o resto fica com o visual padrão do estilo."""
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, Any] = {}
    for key, options in OPTIONS.items():
        name = plain_key(raw.get(key))
        name = name if name in options else _ALIASES[key].get(name, "")
        if name:
            out[key] = name
    for key in COLOR_KEYS:
        color = color_of(raw.get(key), _PALETTES.get(key, CLOTHES))
        if color:
            out[key] = color
    height = raw.get("height_scale")
    if isinstance(height, (int, float)) and not isinstance(height, bool) and height > 0:
        out["height_scale"] = round(min(MAX_HEIGHT, max(MIN_HEIGHT, float(height))), 3)
    return out
