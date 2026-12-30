"""Motor espacial 100% offline para montagem dinâmica do Diorama 2.5D do Project Zomboid.

Usa os metadados reais de `newtiledefinitions.tiles.txt` armazenados em `pz_index.json`:
- Extrator semântico local por cena (`extract_scene_elements`): lê `narration`, `headline`,
  `environment`, `scene_mood` e `broll_tag` de CADA cena para montar um cenário único e coerente.
- Agrupamento e validação rigorosa de móveis multi-tile (`SpriteGridPos`):
  nunca posiciona uma peça isolada de um sofá 2×1, guarda-roupa, mesa ou cama.
- Suporte a itens de bancada (`place_countertop_item`, ex.: micro-ondas sobre balcão),
  paredes dinâmicas (`window` / `door`), células livres para personagem Mixamo (`find_free_cell`),
  efeitos contextuais ancorados (`fire` / `smoke` / `rain`) e `layout_hash` determinístico por cena.
"""

import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from core.video_factory.pz_pack_reader import build_or_load_pz_index, extract_tiles_by_prefixes

_TILESET_PREFIX_RE = re.compile(r"^(?P<tileset>.+)_(?P<idx>\d+)$")

_EXTRA_CATALOG_KEYWORDS = (
    "counter", "crate", "bed", "table", "shelves", "wardrobe", "drawers",
    "microwave", "fridge", "stove", "window", "door", "chair", "couch", "sofa",
)

_OBJECT_KEYWORDS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("microwave", ("micro-ondas", "microondas", "micro ondas")),
    ("stove", ("fogao", "panela", "cozinhar", "cozinha")),
    ("fridge", ("geladeira", "freezer", "alimento", "comida", "cozinha")),
    ("counter", ("balcao", "bancada", "pia", "cozinha", "micro-ondas", "microondas")),
    ("couch", ("sofa", "sala", "descans")),
    ("table", ("mesa", "escrivaninha", "jantar")),
    ("bed", ("cama", "dormir", "quarto", "colchao")),
    ("crate", ("caixa", "caixote", "estoque", "suprimento", "equipamento", "mochila")),
    ("cabinet", ("armario", "estante", "prateleira", "guarda-roupa", "guarda roupa")),
    ("car", ("carro", "veiculo", "transito", "estrada", "fuga")),
    ("tree", ("arvore", "floresta", "mato", "rua", "quintal")),
)


def _normalize_text(raw: str) -> str:
    txt = unicodedata.normalize("NFD", str(raw or "").lower())
    return "".join(ch for ch in txt if unicodedata.category(ch) != "Mn")


def _tileset_of(sprite_name: str) -> str:
    m = _TILESET_PREFIX_RE.match(sprite_name)
    return m.group("tileset") if m else sprite_name


def extract_scene_elements(scene: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Extrai elementos semânticos (móveis, paredes e efeitos) diretamente do texto de UMA cena."""
    sc = scene or {}
    env = str(sc.get("environment") or "auto").strip().lower()
    mood = str(sc.get("scene_mood") or "calm").strip().lower()
    raw_blob = " ".join(
        str(sc.get(k) or "")
        for k in ("narration", "headline", "subheadline", "broll_tag")
    )
    text = _normalize_text(raw_blob)

    objects: List[str] = []
    for obj_key, kws in _OBJECT_KEYWORDS:
        if any(kw in text for kw in kws):
            if obj_key not in objects:
                objects.append(obj_key)

    wall_features: List[str] = []
    if any(kw in text for kw in ("janela", "pular", "vidro")):
        wall_features.append("window")
    if any(kw in text for kw in ("porta", "corredor", "entrada", "saida")) or env == "corridor_panic":
        wall_features.append("door")

    has_fire = any(
        kw in text
        for kw in (
            "fogo", "incendio", "faisca", "cinzas", "queimad",
            "chama", "extintor", "micro-ondas", "microondas", "fumaca",
        )
    )
    has_rain = (
        env == "street_night"
        or any(kw in text for kw in ("chuva", "tempestade", "noite", "rua", "fuga", "avenida"))
    )

    return {
        "objects": objects,
        "wall_features": wall_features,
        "effects": {
            "fire": bool(has_fire),
            "smoke": bool(has_fire),
            "rain": bool(has_rain),
        },
        "environment": env,
        "scene_mood": mood,
    }


# 4 famílias estruturais / 16 ambientes canônicos + aliases legados
ENVIRONMENT_FAMILIES: Dict[str, Dict[str, Any]] = {
    # Residencial (interior)
    "safehouse_kitchen": {"family": "residential", "is_interior": True, "has_walls": True, "allow_window": True, "allow_exterior_decor": False, "wall_style": "house", "floor_style": "kitchen"},
    "safehouse_living": {"family": "residential", "is_interior": True, "has_walls": True, "allow_window": True, "allow_exterior_decor": False, "wall_style": "house", "floor_style": "wood"},
    "safehouse_bedroom": {"family": "residential", "is_interior": True, "has_walls": True, "allow_window": True, "allow_exterior_decor": False, "wall_style": "house", "floor_style": "wood"},
    "corridor_interior": {"family": "residential", "is_interior": True, "has_walls": True, "allow_window": True, "allow_exterior_decor": False, "wall_style": "house", "floor_style": "wood"},
    "corridor_panic": {"family": "residential", "is_interior": True, "has_walls": True, "allow_window": True, "allow_exterior_decor": False, "wall_style": "house", "floor_style": "wood"},
    # Urbano & Prédios
    "city_street": {"family": "urban", "is_interior": False, "has_walls": True, "allow_window": True, "allow_exterior_decor": True, "wall_style": "commercial", "floor_style": "street"},
    "street_exterior": {"family": "urban", "is_interior": False, "has_walls": True, "allow_window": True, "allow_exterior_decor": True, "wall_style": "house", "floor_style": "street"},
    "alley_urban": {"family": "urban", "is_interior": False, "has_walls": True, "allow_window": False, "allow_exterior_decor": True, "wall_style": "commercial", "floor_style": "street"},
    "apartment_building": {"family": "urban", "is_interior": True, "has_walls": True, "allow_window": True, "allow_exterior_decor": False, "wall_style": "commercial", "floor_style": "wood"},
    "store_supermarket": {"family": "urban", "is_interior": True, "has_walls": True, "allow_window": True, "allow_exterior_decor": False, "wall_style": "commercial", "floor_style": "concrete"},
    "hospital_clinic": {"family": "urban", "is_interior": True, "has_walls": True, "allow_window": True, "allow_exterior_decor": False, "wall_style": "commercial", "floor_style": "kitchen"},
    "gas_station": {"family": "urban", "is_interior": False, "has_walls": True, "allow_window": True, "allow_exterior_decor": True, "wall_style": "commercial", "floor_style": "street"},
    "house_exterior": {"family": "urban", "is_interior": False, "has_walls": True, "allow_window": True, "allow_exterior_decor": True, "wall_style": "house", "floor_style": "street"},
    # Subterrâneo & Fortificado (interior sem janela)
    "bunker_basement": {"family": "underground", "is_interior": True, "has_walls": True, "allow_window": False, "allow_exterior_decor": False, "wall_style": "bunker", "floor_style": "concrete"},
    "military_outpost": {"family": "underground", "is_interior": True, "has_walls": True, "allow_window": False, "allow_exterior_decor": False, "wall_style": "bunker", "floor_style": "concrete"},
    # Rural & Natureza (exterior)
    "forest_woods": {"family": "rural", "is_interior": False, "has_walls": False, "allow_window": False, "allow_exterior_decor": True, "wall_style": "none", "floor_style": "grass"},
    "farm_barn": {"family": "rural", "is_interior": False, "has_walls": True, "allow_window": True, "allow_exterior_decor": True, "wall_style": "wood", "floor_style": "dirt"},
    "vegetable_garden": {"family": "rural", "is_interior": False, "has_walls": False, "allow_window": False, "allow_exterior_decor": True, "wall_style": "none", "floor_style": "dirt"},
}

_INTERIOR_THEMES: Set[str] = {k for k, v in ENVIRONMENT_FAMILIES.items() if v["is_interior"]}
DEFAULT_CHARACTER_FACING_DEG = -125.0
WINDOW_ACTION_FACING_DEG = -20.0
FOCAL_OBJECT_FACING_DEG = -35.0

_PROP_TAG_ALIASES: Dict[str, str] = {
    "crops": "crops",
    "crop": "crops",
    "plantacao": "crops",
    "plantacoes": "crops",
    "horta": "crops",
    "terra_arada": "plowed_dirt",
    "plowed_dirt": "plowed_dirt",
    "canteiro": "crops",
    "wooden_fence": "wooden_fence",
    "fence": "wooden_fence",
    "cerca": "wooden_fence",
    "cercas": "wooden_fence",
    "trees": "trees",
    "tree": "trees",
    "arvore": "trees",
    "arvores": "trees",
    "forest": "trees",
    "bush": "bush",
    "bushes": "bush",
    "arbusto": "bush",
    "arbustos": "bush",
    "campfire": "campfire",
    "fogueira": "campfire",
    "tent": "tent",
    "barraca": "tent",
    "crates": "crates",
    "crate": "crates",
    "caixa": "crates",
    "caixas": "crates",
    "caixote": "crates",
    "caixotes": "crates",
    "generator": "generator",
    "gerador": "generator",
    "shelves": "shelves",
    "shelf": "shelves",
    "prateleira": "shelves",
    "prateleiras": "shelves",
    "canned_food": "shelves",
    "mercado": "shelves",
    "medical": "medical",
    "hospital": "medical",
    "maca": "medical",
    "gas_pump": "gas_pump",
    "bomba": "gas_pump",
    "combustivel": "gas_pump",
    "dumpster": "dumpster",
    "lixeira": "dumpster",
    "trash": "dumpster",
    "barrels": "barrels",
    "barrel": "barrels",
    "barril": "barrels",
    "barris": "barrels",
    "hay": "hay",
    "feno": "hay",
    "car": "car",
    "carro": "car",
    "stop_sign": "stop_sign",
    "placa_stop": "stop_sign",
    "sandbags": "barricade",
    "barricade": "barricade",
    "barricada": "barricade",
}

_EXTERIOR_ONLY_CANON_TAGS: Set[str] = {"trees", "bush", "stop_sign"}


def _resolve_scene_theme_explicit(scene: Optional[Dict[str, Any]] = None) -> Tuple[str, bool]:
    """Retorna `(tema, eh_explicito_no_texto)` dando prioridade absoluta a `scene['director']`."""
    sc = scene or {}
    director = sc.get("director") if isinstance(sc.get("director"), dict) else None
    if director and director.get("environment"):
        d_env = str(director["environment"]).strip().lower()
        if d_env in ENVIRONMENT_FAMILIES:
            return d_env, True

    env_map = {
        "safehouse_living": "safehouse_living",
        "safehouse_kitchen": "safehouse_kitchen",
        "safehouse_bedroom": "safehouse_bedroom",
        "street_night": "street_exterior",
        "street_exterior": "street_exterior",
        "corridor_panic": "corridor_interior",
        "corridor_interior": "corridor_interior",
        "city_street": "city_street",
        "alley_urban": "alley_urban",
        "apartment_building": "apartment_building",
        "store_supermarket": "store_supermarket",
        "hospital_clinic": "hospital_clinic",
        "gas_station": "gas_station",
        "house_exterior": "house_exterior",
        "bunker_basement": "bunker_basement",
        "military_outpost": "military_outpost",
        "forest_woods": "forest_woods",
        "farm_barn": "farm_barn",
        "vegetable_garden": "vegetable_garden",
    }
    text = _normalize_text(f"{sc.get('headline') or ''} {sc.get('subheadline') or ''} {sc.get('narration') or ''} {sc.get('broll_tag') or ''}")
    if any(k in text for k in ("horta", "plantacao", "colheita", "semente", "terra arada", "canteiro")):
        return "vegetable_garden", True
    if any(k in text for k in ("floresta", "mato", "bosque", "acampamento", "barraca", "fogueira")):
        return "forest_woods", True
    if any(k in text for k in ("fazenda", "celeiro", "feno", "sitio")):
        return "farm_barn", True
    if any(k in text for k in ("bunker", "porao", "subterraneo", "gerador")):
        return "bunker_basement", True
    if any(k in text for k in ("militar", "quartel", "posto avancado")):
        return "military_outpost", True
    if any(k in text for k in ("hospital", "clinica", "enfermaria", "maca")):
        return "hospital_clinic", True
    if any(k in text for k in ("supermercado", "mercado", "loja", "prateleira")):
        return "store_supermarket", True
    if any(k in text for k in ("posto de gasolina", "bomba de gasolina", "combustivel")):
        return "gas_station", True
    if any(k in text for k in ("apartamento", "predio", "edificio")):
        return "apartment_building", True
    if any(k in text for k in ("beco", "viela")):
        return "alley_urban", True
    if any(k in text for k in ("cozinha", "micro-ondas", "microondas", "fogao", "geladeira", "panela", "cozinhar", "alimento", "sopa")):
        return "safehouse_kitchen", True
    if any(k in text for k in ("quarto", "cama", "colchao", "dormir")):
        return "safehouse_bedroom", True
    if any(k in text for k in ("sala", "sofa", "estar", "tv")):
        return "safehouse_living", True
    if any(k in text for k in ("rua", "avenida", "estrada", "calcada", "carro", "extern", "fora da base", "pula a janela", "pular a janela")):
        return "street_exterior", True
    if any(k in text for k in ("corredor", "escada", "hall")):
        return "corridor_interior", True
    explicit_env = str(sc.get("environment") or "").strip().lower()
    if explicit_env in env_map:
        return env_map[explicit_env], False
    return "safehouse_living", False


def select_diorama_theme(scene: Optional[Dict[str, Any]] = None) -> str:
    """Seleciona localmente o tema do diorama com base no `environment` explícito ou texto da cena."""
    theme, _ = _resolve_scene_theme_explicit(scene)
    return theme


def _is_relevant_other_def(sdef: Dict[str, Any]) -> bool:
    cname = str(sdef.get("custom_name") or "").lower()
    gname = str(sdef.get("group_name") or "").lower()
    tags = " ".join(str(t).lower() for t in (sdef.get("room_tags") or []))
    blob = f"{cname} {gname} {tags}"
    return any(kw in blob for kw in _EXTRA_CATALOG_KEYWORDS)


def build_furniture_catalog(sprites: Dict[str, Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """Classifica tiles em baldes validados (objetos de parede, 1×1, bancada e multi-tile completos)."""
    multi_groups: Dict[Tuple[str, str, str, str], Dict[Tuple[int, int], str]] = defaultdict(dict)

    wall_objects_corner: List[Dict[str, Any]] = []
    wall_objects_n: List[Dict[str, Any]] = []
    wall_objects_w: List[Dict[str, Any]] = []
    floor_single_s: List[Dict[str, Any]] = []
    floor_single_e: List[Dict[str, Any]] = []
    floor_any: List[Dict[str, Any]] = []

    for name in sorted(sprites.keys()):
        meta = sprites[name]
        sdef = meta.get("def") or {}
        if not isinstance(sdef, dict) or not sdef:
            continue
        cat = str(meta.get("category") or "")
        move_type = str(sdef.get("move_type") or "")
        attached = str(sdef.get("attached") or "").upper()
        facing = str(sdef.get("facing") or "").upper()
        is_corner = bool(sdef.get("is_corner"))
        sgp = sdef.get("sprite_grid_pos")
        group_name = str(sdef.get("group_name") or "")
        custom_name = str(sdef.get("custom_name") or "")
        room_tags = list(sdef.get("room_tags") or [])

        if move_type == "WallObject":
            if cat not in ("furniture", "appliances", "other"):
                continue
            item = {
                "sprite": name,
                "tileset": _tileset_of(name),
                "facing": facing,
                "attached": attached,
                "is_corner": is_corner,
                "group_name": group_name,
                "custom_name": custom_name,
                "room_tags": room_tags,
                "category": cat,
            }
            if is_corner and attached in ("N", "W"):
                wall_objects_corner.append(item)
            elif not is_corner and attached == "N":
                wall_objects_n.append(item)
            elif not is_corner and attached == "W":
                wall_objects_w.append(item)
            continue

        if cat not in ("furniture", "appliances"):
            if not (cat == "other" and _is_relevant_other_def(sdef)):
                continue

        if isinstance(sgp, list) and len(sgp) == 2:
            try:
                dx, dy = int(sgp[0]), int(sgp[1])
            except (TypeError, ValueError):
                continue
            if dx >= 0 and dy >= 0:
                key = (_tileset_of(name), group_name, custom_name, facing)
                multi_groups[key][(dx, dy)] = name
            continue

        # Móvel ou eletrodoméstico 1×1 (standalone completo)
        item_single = {
            "sprite": name,
            "tileset": _tileset_of(name),
            "facing": facing,
            "group_name": group_name,
            "custom_name": custom_name,
            "room_tags": room_tags,
            "category": cat,
            "parts": [{"dx": 0, "dy": 0, "sprite": name}],
        }
        if facing == "S":
            floor_single_s.append(item_single)
        elif facing == "E":
            floor_single_e.append(item_single)
        elif not facing:
            floor_any.append(item_single)

    # Validação multi-tile estrita: descarta qualquer grupo com peça faltando
    floor_multi_s: List[Dict[str, Any]] = []
    floor_multi_e: List[Dict[str, Any]] = []
    for (tileset, group_name, custom_name, facing), cell_map in sorted(multi_groups.items()):
        if facing not in ("S", "E"):
            continue
        if len(cell_map) < 2:
            continue
        max_dx = max(c[0] for c in cell_map.keys())
        max_dy = max(c[1] for c in cell_map.keys())
        expected_count = (max_dx + 1) * (max_dy + 1)
        if len(cell_map) != expected_count:
            continue
        complete = True
        parts = []
        for dy in range(max_dy + 1):
            for dx in range(max_dx + 1):
                sp = cell_map.get((dx, dy))
                if not sp or sp not in sprites:
                    complete = False
                    break
                parts.append({"dx": dx, "dy": dy, "sprite": sp})
            if not complete:
                break
        if not complete:
            continue
        first_def = sprites[parts[0]["sprite"]].get("def") or {}
        entry = {
            "tileset": tileset,
            "facing": facing,
            "group_name": group_name,
            "custom_name": custom_name,
            "room_tags": list(first_def.get("room_tags") or []),
            "category": str(sprites[parts[0]["sprite"]].get("category") or "furniture"),
            "width": max_dx + 1,
            "height": max_dy + 1,
            "parts": parts,
        }
        if facing == "S":
            floor_multi_s.append(entry)
        else:
            floor_multi_e.append(entry)

    return {
        "wall_objects_corner": wall_objects_corner,
        "wall_objects_n": wall_objects_n,
        "wall_objects_w": wall_objects_w,
        "floor_single_s": floor_single_s,
        "floor_single_e": floor_single_e,
        "floor_any": floor_any,
        "floor_multi_s": floor_multi_s,
        "floor_multi_e": floor_multi_e,
    }


class DioramaGrid:
    """Grade de ocupação física (piso + parede Norte + parede Oeste) para impedir colisões."""

    def __init__(self, width: int = 6, height: int = 6, interior_max: int = 3) -> None:
        self.width = int(width)
        self.height = int(height)
        self.interior_max = int(interior_max)
        self.floor_occupied: Set[Tuple[int, int]] = set()
        self.wall_n_occupied: Set[Tuple[int, int]] = set()
        self.wall_w_occupied: Set[Tuple[int, int]] = set()
        self.placements: List[Dict[str, Any]] = []

    def is_interior(self, gx: int, gy: int) -> bool:
        return 0 <= gx <= self.interior_max and 0 <= gy <= self.interior_max

    def is_exterior(self, gx: int, gy: int) -> bool:
        return 0 <= gx < self.width and 0 <= gy < self.height and not self.is_interior(gx, gy)

    def can_place_floor(
        self,
        gx: int,
        gy: int,
        parts: Sequence[Dict[str, Any]],
        zone: str = "interior",
    ) -> bool:
        if not parts:
            return False
        for part in parts:
            tx = gx + int(part.get("dx", 0))
            ty = gy + int(part.get("dy", 0))
            if tx < 0 or ty < 0 or tx >= self.width or ty >= self.height:
                return False
            if zone == "interior" and not self.is_interior(tx, ty):
                return False
            if zone == "exterior" and not self.is_exterior(tx, ty):
                return False
            if (tx, ty) in self.floor_occupied:
                return False
        return True

    def place_floor_item(
        self,
        name_prefix: str,
        gx: int,
        gy: int,
        parts: Sequence[Dict[str, Any]],
        zone: str = "interior",
        layer: float = 3.0,
        sub_order: float = 1.0,
        depth_bias: float = 0.0,
        kind: str = "furniture",
        facing: str = "",
        group_label: str = "",
    ) -> bool:
        if not self.can_place_floor(gx, gy, parts, zone=zone):
            return False
        for idx, part in enumerate(parts):
            tx = gx + int(part.get("dx", 0))
            ty = gy + int(part.get("dy", 0))
            self.floor_occupied.add((tx, ty))
            self.placements.append(
                {
                    "name": f"{name_prefix}_{idx}" if len(parts) > 1 else name_prefix,
                    "sprite": str(part["sprite"]),
                    "gx": tx,
                    "gy": ty,
                    "layer": float(layer),
                    "sub_order": float(sub_order) + idx * 0.05,
                    "depth_bias": float(depth_bias),
                    "kind": kind,
                    "facing": facing,
                    "group_label": group_label,
                }
            )
        return True

    def place_countertop_item(
        self,
        name: str,
        sprite: str,
        gx: int,
        gy: int,
        layer: float = 3.6,
        sub_order: float = 2.0,
        depth_bias: float = 0.06,
        kind: str = "countertop",
        facing: str = "S",
        group_label: str = "",
    ) -> bool:
        """Posiciona um aparelho (ex.: micro-ondas) sobre uma célula já ocupada por balcão."""
        if not sprite or gx < 0 or gy < 0 or gx >= self.width or gy >= self.height:
            return False
        self.placements.append(
            {
                "name": name,
                "sprite": sprite,
                "gx": int(gx),
                "gy": int(gy),
                "layer": float(layer),
                "sub_order": float(sub_order),
                "depth_bias": float(depth_bias),
                "kind": kind,
                "facing": facing,
                "group_label": group_label,
            }
        )
        return True

    def find_free_cell(self, zone: str = "interior", exclude: Optional[set] = None) -> Tuple[int, int]:
        """Retorna uma célula livre fora de `floor_occupied` e de `exclude` para personagens."""
        blocked = set(self.floor_occupied)
        if exclude:
            blocked.update(tuple(c) for c in exclude)
        if zone == "exterior":
            preferred = [(4, 3), (3, 4), (4, 4), (5, 2), (2, 5)]
            for cell in preferred:
                if self.is_exterior(*cell) and cell not in blocked:
                    return cell
            for gx in range(self.width):
                for gy in range(self.height):
                    if self.is_exterior(gx, gy) and (gx, gy) not in blocked:
                        return (gx, gy)
        else:
            preferred = [(2, 2), (1, 1), (2, 1), (1, 2), (2, 3), (3, 2), (3, 3)]
            for cell in preferred:
                if self.is_interior(*cell) and cell not in blocked:
                    return cell
            for gx in range(1, self.interior_max + 1):
                for gy in range(1, self.interior_max + 1):
                    if (gx, gy) not in blocked:
                        return (gx, gy)
        # Fallback: qualquer célula livre do mapa
        for gx in range(self.width):
            for gy in range(self.height):
                if (gx, gy) not in blocked:
                    return (gx, gy)
        return (2, 2)

    def place_wall_object(
        self,
        name: str,
        sprite: str,
        gx: int,
        gy: int,
        attached: str,
        is_corner: bool = False,
        layer: float = 2.6,
        sub_order: float = 1.0,
        depth_bias: float = 0.04,
    ) -> bool:
        att = str(attached or "").upper()
        if is_corner:
            if (gx, gy) != (0, 0) or att not in ("N", "W"):
                return False
            if (0, 0) in self.wall_n_occupied or (0, 0) in self.wall_w_occupied:
                return False
            self.wall_n_occupied.add((0, 0))
            self.wall_w_occupied.add((0, 0))
        elif att == "N":
            if gy != 0 or not (0 <= gx <= self.interior_max):
                return False
            if (gx, gy) in self.wall_n_occupied:
                return False
            self.wall_n_occupied.add((gx, gy))
        elif att == "W":
            if gx != 0 or not (0 <= gy <= self.interior_max):
                return False
            if (gx, gy) in self.wall_w_occupied:
                return False
            self.wall_w_occupied.add((gx, gy))
        else:
            return False

        self.placements.append(
            {
                "name": name,
                "sprite": sprite,
                "gx": int(gx),
                "gy": int(gy),
                "layer": float(layer),
                "sub_order": float(sub_order),
                "depth_bias": float(depth_bias),
                "kind": "wall_object",
                "attached": att,
                "is_corner": bool(is_corner),
            }
        )
        return True


def _pick_sprite(sprites: Dict[str, Dict[str, Any]], preferred: Sequence[str], category: str, predicate=None) -> str:
    for cand in preferred:
        if cand in sprites:
            return cand
    for name in sorted(sprites.keys()):
        meta = sprites[name]
        if category and meta.get("category") != category:
            continue
        if predicate is None or predicate(meta):
            return name
    return ""


def _pick_catalog_item(items: Sequence[Dict[str, Any]], predicate) -> Optional[Dict[str, Any]]:
    for item in items:
        if predicate(item):
            return item
    return None


def _detect_zombie_count(scene: Optional[Dict[str, Any]]) -> int:
    """Spawn estritamente fiel ao roteiro: só cria zumbi quando o texto citar zumbi/horda/infectado."""
    if not isinstance(scene, dict):
        return 0
    raw = " ".join(
        [
            str(scene.get("headline") or ""),
            str(scene.get("subheadline") or ""),
            str(scene.get("narration") or ""),
            str(scene.get("broll_tag") or ""),
        ]
    )
    text = _normalize_text(raw)
    multi_triggers = (
        r"\bhorda\b",
        r"\bhordas\b",
        r"\bzumbis\b",
        r"\bzombies\b",
        r"\binfectados\b",
        r"\bmortos[\s\-]vivos\b",
        r"\bbando de zumbi\w*\b",
        r"\bcercado de zumbi\w*\b",
        r"\bmuitos zumbi\w*\b",
    )
    if any(re.search(pat, text) for pat in multi_triggers):
        return 2
    single_triggers = (
        r"\bzumbi\b",
        r"\bzombie\b",
        r"\binfectado\b",
        r"\bmordida\b",
        r"\bmordido\b",
        r"\bmorto[\s\-]vivo\b",
    )
    if any(re.search(pat, text) for pat in single_triggers):
        return 1
    return 0


def _pick_by_prefix(
    sprites: Dict[str, Dict[str, Any]],
    prefixes: Sequence[str],
    min_h: int = 0,
    min_w: int = 0,
    custom_substr: str = "",
) -> str:
    low_sub = custom_substr.lower().strip()
    for pref in prefixes:
        matches = [k for k in sorted(sprites.keys()) if k.startswith(pref)]
        if low_sub:
            named = [
                k for k in matches
                if low_sub in f"{(sprites[k].get('def') or {}).get('custom_name', '')} {(sprites[k].get('def') or {}).get('group_name', '')}".lower()
            ]
            if named:
                matches = named
        for k in matches:
            m = sprites[k]
            if min_h and int(m.get("h") or 0) < min_h:
                continue
            if min_w and int(m.get("w") or 0) < min_w:
                continue
            return k
    return ""


def _build_building_palette(sprites: Dict[str, Dict[str, Any]]) -> Dict[str, str]:
    """Fixa paletas arquiteturais reais (residencial, urbana, subterrânea e rural) para o vídeo inteiro."""
    floor_wood = _pick_sprite(sprites, ("floors_interior_tilesandwood_01_0", "floors_interior_tilesandwood_01_2"), "floors")
    floor_kitchen = _pick_sprite(sprites, ("floors_interior_tilesandwood_01_1", "floors_interior_tilesandwood_01_32", "floors_interior_tilesandwood_01_0"), "floors")
    floor_street = _pick_sprite(sprites, ("blends_street_01_0", "blends_street_01_96"), "street")
    floor_sidewalk = _pick_sprite(sprites, ("floors_exterior_street_01_16", "floors_exterior_street_01_0", "blends_street_01_48"), "street")
    floor_concrete = _pick_sprite(sprites, ("floors_exterior_tilesandstone_01_0", "floors_exterior_tilesandstone_01_1", "floors_exterior_street_01_0"), "floors") or floor_sidewalk or floor_street
    floor_grass = _pick_sprite(sprites, ("blends_natural_01_16", "blends_natural_01_21", "blends_natural_01_32", "floors_exterior_natural_01_10"), "floors") or floor_wood
    floor_dirt = _pick_sprite(sprites, ("blends_natural_01_64", "blends_natural_01_0", "floors_exterior_natural_01_10"), "floors") or floor_grass

    wall_corner = _pick_sprite(sprites, ("walls_exterior_house_01_2", "walls_interior_house_01_2"), "walls", predicate=lambda m: int(m.get("w") or 0) >= 100 and int(m.get("h") or 0) >= 150)
    wall_n = _pick_sprite(sprites, ("walls_exterior_house_01_1", "walls_interior_house_01_1"), "walls", predicate=lambda m: int(m.get("offX") or 0) >= 30 and int(m.get("w") or 0) < 100 and int(m.get("h") or 0) >= 150)
    wall_w = _pick_sprite(sprites, ("walls_exterior_house_01_0", "walls_interior_house_01_0"), "walls", predicate=lambda m: int(m.get("offX") or 0) < 30 and int(m.get("w") or 0) < 100 and int(m.get("h") or 0) >= 150)

    comm_corner = _pick_by_prefix(sprites, ("walls_exterior_house_02_2", "walls_house_brick_01_2", "walls_house_brick_01_"), min_w=100, min_h=150) or wall_corner
    comm_n = _pick_by_prefix(sprites, ("walls_exterior_house_02_1", "walls_house_brick_01_1"), min_h=150) or wall_n
    comm_w = _pick_by_prefix(sprites, ("walls_exterior_house_02_0", "walls_house_brick_01_0"), min_h=150) or wall_w
    comm_window_n = _pick_sprite(sprites, ("walls_exterior_house_02_9", "walls_exterior_house_01_9", "walls_interior_house_01_9"), "walls")
    comm_door_w = _pick_sprite(sprites, ("walls_exterior_house_02_10", "walls_exterior_house_01_10", "walls_interior_house_01_10"), "walls")
    comm_door_n = _pick_sprite(sprites, ("walls_exterior_house_02_11", "walls_exterior_house_01_11", "walls_interior_house_01_11"), "walls")

    bunker_corner = _pick_by_prefix(sprites, ("walls_garage_01_2", "walls_house_blocks_01_2"), min_h=150) or comm_corner or wall_corner
    bunker_n = _pick_by_prefix(sprites, ("walls_garage_01_1", "walls_house_blocks_01_1"), min_h=150) or comm_n or wall_n
    bunker_w = _pick_by_prefix(sprites, ("walls_garage_01_0", "walls_house_blocks_01_0"), min_h=150) or comm_w or wall_w

    wood_corner = _pick_by_prefix(sprites, ("walls_exterior_wooden_01_2", "walls_exterior_wooden_01_0"), min_h=150) or wall_corner
    wood_n = _pick_by_prefix(sprites, ("walls_exterior_wooden_01_1",), min_h=150) or wall_n
    wood_w = _pick_by_prefix(sprites, ("walls_exterior_wooden_01_0",), min_h=150) or wall_w

    return {
        "floor_wood": floor_wood,
        "floor_kitchen": floor_kitchen,
        "floor_street": floor_street,
        "floor_sidewalk": floor_sidewalk,
        "floor_concrete": floor_concrete,
        "floor_grass": floor_grass,
        "floor_dirt": floor_dirt,
        "wall_corner": wall_corner,
        "wall_n": wall_n,
        "wall_w": wall_w,
        "comm_corner": comm_corner,
        "comm_n": comm_n,
        "comm_w": comm_w,
        "comm_window_n": comm_window_n,
        "comm_door_w": comm_door_w,
        "comm_door_n": comm_door_n,
        "bunker_corner": bunker_corner,
        "bunker_n": bunker_n,
        "bunker_w": bunker_w,
        "wood_corner": wood_corner,
        "wood_n": wood_n,
        "wood_w": wood_w,
        "wall_window_n": _pick_sprite(sprites, ("walls_exterior_house_01_9", "walls_interior_house_01_9"), "walls"),
        "window_overlay_n": _pick_sprite(sprites, ("fixtures_windows_01_1", "fixtures_windows_01_11"), "other"),
        "wall_door_w": _pick_sprite(sprites, ("walls_exterior_house_01_10", "walls_interior_house_01_10"), "walls"),
        "wall_door_n": _pick_sprite(sprites, ("walls_exterior_house_01_11", "walls_interior_house_01_11"), "walls"),
        "door_leaf_w": _pick_sprite(sprites, ("fixtures_doors_01_0", "fixtures_doors_01_4", "fixtures_doors_01_8"), "appliances"),
        "door_leaf_n": _pick_sprite(sprites, ("fixtures_doors_01_1", "fixtures_doors_01_5", "fixtures_doors_01_9"), "appliances"),
        "kitchen_upper_n": _pick_sprite(sprites, ("fixtures_counters_01_146", "fixtures_counters_01_150", "fixtures_counters_01_158"), "appliances"),
        "kitchen_upper_w": _pick_sprite(sprites, ("fixtures_counters_01_147", "fixtures_counters_01_151", "fixtures_counters_01_159"), "appliances"),
        "counter_corner": _pick_sprite(sprites, ("fixtures_counters_01_12", "fixtures_counters_01_4", "fixtures_counters_01_10"), "appliances"),
        "counter_s": _pick_sprite(sprites, ("fixtures_counters_01_13", "fixtures_counters_01_5"), "appliances"),
        "counter_e": _pick_sprite(sprites, ("fixtures_counters_01_11", "fixtures_counters_01_3"), "appliances"),
        "sink_s": _pick_sprite(sprites, ("fixtures_sinks_01_2", "fixtures_sinks_01_9", "fixtures_sinks_01_5"), "appliances"),
        "sink_e": _pick_sprite(sprites, ("fixtures_sinks_01_1", "fixtures_sinks_01_8", "fixtures_sinks_01_4"), "appliances"),
        "kitchen_table": _pick_sprite(sprites, ("furniture_tables_high_01_6", "furniture_tables_high_01_7", "furniture_tables_high_01_4"), "furniture"),
        "kitchen_chair_s": _pick_sprite(sprites, ("furniture_seating_indoor_02_0", "furniture_seating_indoor_02_5", "furniture_seating_indoor_01_9"), "furniture"),
        "kitchen_chair_e": _pick_sprite(sprites, ("furniture_seating_indoor_02_1", "furniture_seating_indoor_02_4", "furniture_seating_indoor_01_8"), "furniture"),
        "residential_shelf_0": _pick_sprite(sprites, ("furniture_shelving_01_9", "furniture_shelving_01_1"), "furniture"),
        "veg_0": _pick_sprite(sprites, ("vegetation_ornamental_01_0", "vegetation_foliage_01_0"), "vegetation"),
        "veg_1": _pick_sprite(sprites, ("vegetation_ornamental_01_1", "vegetation_foliage_01_1"), "vegetation"),
        "street_sign": _pick_sprite(sprites, ("street_decoration_01_0",), "street"),
        "street_lamp_n": _pick_sprite(sprites, ("lighting_outdoor_01_24", "lighting_outdoor_01_32", "lighting_outdoor_01_26"), "other"),
        "street_post_0": _pick_by_prefix(sprites, ("lighting_outdoor_01_0", "lighting_outdoor_01_1", "lighting_outdoor_01_2")),
        "street_curb_n": _pick_by_prefix(sprites, ("street_curbs_01_8", "street_curbs_01_9")),
        "street_line_0": _pick_by_prefix(sprites, ("street_trafficlines_01_14", "street_trafficlines_01_6", "street_trafficlines_01_0")),
        "mailbox_0": _pick_sprite(sprites, ("street_decoration_01_8", "street_decoration_01_4"), "street"),
        # Sprites reais dos novos ambientes (com fallback vazio se ausentes em índices sintéticos)
        "tree_0": _pick_by_prefix(sprites, ("e_dogwood_1_", "e_carolinasilverbell_1_", "e_yellowwood_1_"), min_h=120) or _pick_by_prefix(sprites, ("e_dogwood_1_", "e_carolinasilverbell_1_")),
        "tree_1": _pick_by_prefix(sprites, ("e_yellowwood_1_", "e_carolinasilverbell_1_", "e_dogwood_1_"), min_h=120),
        "bush_0": _pick_by_prefix(sprites, ("vegetation_foliage_01_0", "vegetation_ornamental_01_0")),
        "crop_0": _pick_by_prefix(sprites, ("vegetation_farming_01_1", "vegetation_farming_01_0", "vegetation_gardening_01_0")),
        "crop_1": _pick_by_prefix(sprites, ("vegetation_farming_01_10", "vegetation_farming_01_2", "vegetation_gardening_01_10")),
        "fence_0": _pick_by_prefix(sprites, ("fencing_01_0", "fencing_01_1", "fencing_01_10")),
        "barricade_0": _pick_by_prefix(sprites, ("fencing_01_100", "fencing_01_101")),
        "tent_0": _pick_by_prefix(sprites, ("camping_01_0",), custom_substr="Tent"),
        "generator_0": _pick_by_prefix(sprites, ("appliances_misc_01_1", "appliances_misc_01_0"), custom_substr="Generator"),
        "military_crate_0": _pick_by_prefix(sprites, ("location_military_generic_01_0", "location_military_generic_01_1"), custom_substr="Crate"),
        "barrel_0": _pick_by_prefix(sprites, ("location_military_generic_01_14", "location_military_generic_01_15"), custom_substr="Barrel"),
        "shop_shelf_0": _pick_by_prefix(sprites, ("location_shop_generic_01_1", "location_shop_generic_01_0"), custom_substr="Shelves"),
        "medical_prop_0": _pick_by_prefix(sprites, ("location_community_medical_01_102", "location_community_medical_01_10")),
        "gas_pump_0": _pick_by_prefix(sprites, ("location_shop_gas2go_01_0", "location_shop_gas2go_01_1")),
        # Lixeira 1-tile completa por padrão + par 2-tile explícito para cenas urbanas
        "dumpster_0": _pick_sprite(sprites, ("trashcontainers_01_0",), "other"),
        "dumpster_2x1_0": "trashcontainers_01_10" if "trashcontainers_01_10" in sprites else "",
        "dumpster_2x1_1": "trashcontainers_01_11" if "trashcontainers_01_11" in sprites else "",
        "farm_prop_0": _pick_by_prefix(sprites, ("location_farm_accesories_01_", "farm_01_")),
        "bunker_prop_0": _pick_by_prefix(sprites, ("industry_bunker_01_0", "industry_bunker_01_1")),
        "campfire_0": _pick_by_prefix(sprites, ("camping_01_10", "camping_01_11"), custom_substr="Table") or _pick_by_prefix(sprites, ("Fire_01_0",)),
    }


def resolve_props_tags_sprites(
    props_tags: Sequence[str],
    sprites: Dict[str, Dict[str, Any]],
    palette: Dict[str, str],
    is_interior: bool = False,
    family: str = "",
) -> List[Dict[str, str]]:
    """Resolve até 4 tags semânticas `props_tags` em sprites reais do `pz_index.json`."""
    tag_map: Dict[str, Tuple[str, str]] = {
        "crops": ("crop_0", "crop"),
        "plowed_dirt": ("crop_1", "crop"),
        "wooden_fence": ("fence_0", "fence"),
        "trees": ("tree_0", "tree"),
        "bush": ("bush_0", "vegetation"),
        "campfire": ("campfire_0", "campfire"),
        "tent": ("tent_0", "tent"),
        "crates": ("military_crate_0", "crate"),
        "generator": ("generator_0", "appliance"),
        "shelves": ("residential_shelf_0" if (is_interior and family == "residential") else "shop_shelf_0", "shelf"),
        "medical": ("medical_prop_0", "medical"),
        "gas_pump": ("gas_pump_0", "appliance"),
        "dumpster": ("dumpster_0", "street"),
        "barrels": ("barrel_0", "barrel"),
        "hay": ("farm_prop_0", "farm"),
        "barricade": ("barricade_0", "barricade"),
        "stop_sign": ("street_sign", "street"),
    }
    resolved: List[Dict[str, str]] = []
    seen_sprites: Set[str] = set()
    for raw_tag in (props_tags or ())[:4]:
        norm = _normalize_text(str(raw_tag)).replace("-", "_").replace(" ", "_").strip("_")
        canon = _PROP_TAG_ALIASES.get(norm, norm)
        if is_interior and canon in _EXTERIOR_ONLY_CANON_TAGS:
            continue
        if is_interior and family == "residential" and canon in ("barricade", "dumpster", "gas_pump"):
            continue
        info = tag_map.get(canon)
        if not info:
            continue
        pal_key, kind = info
        sp_name = str(palette.get(pal_key) or "")
        if is_interior and family == "residential" and sp_name.startswith(("location_shop_generic_", "street_decoration_")):
            continue
        if not sp_name or sp_name not in sprites or sp_name in seen_sprites:
            continue
        resolved.append({"tag": canon, "sprite": sp_name, "kind": kind})
        seen_sprites.add(sp_name)
    return resolved


def _validate_layout_integrity(
    placements: List[Dict[str, Any]],
    sprites: Dict[str, Dict[str, Any]],
    palette: Dict[str, str],
    is_interior: bool,
    family: str,
    wall_style: str = "house",
) -> List[Dict[str, Any]]:
    """Invariantes arquiteturais obrigatórios antes de exportar qualquer layout ao Blender:
    1) Zero peça multi-tile órfã (toda peça com `sprite_grid_pos` deve ter suas irmãs presentes).
    2) Zero móvel comercial/de rua dentro de interiores residenciais.
    3) Zero porta bloqueada por móvel/eletrodoméstico e no máximo 1 porta por cômodo interno.
    4) Folha da porta (`fixtures_doors_01_0`/`_1`) obrigatória em toda abertura de porta.
    """
    _, wall_n_fb, wall_w_fb = _wall_triplet_for_style(palette, wall_style)
    door_leaf_w = str(palette.get("door_leaf_w") or "")
    door_leaf_n = str(palette.get("door_leaf_n") or "")

    # 2) Segregação residencial x comercial
    filtered: List[Dict[str, Any]] = []
    for pl in placements:
        sp = str(pl.get("sprite") or "")
        if is_interior and family == "residential" and sp.startswith(("location_shop_generic_", "street_decoration_")):
            continue
        filtered.append(dict(pl))

    # 1) Zero peça multi-tile órfã (agrupa por tileset + group_name + custom_name + facing)
    group_counts: Dict[Tuple[str, str, str, str], int] = defaultdict(int)
    pl_meta_keys: List[Optional[Tuple[str, str, str, str]]] = []
    group_cells: Dict[Tuple[str, str, str, str], Set[Tuple[int, int]]] = defaultdict(set)
    for pl in filtered:
        sp = str(pl.get("sprite") or "")
        sdef = (sprites.get(sp) or {}).get("def") or {}
        sgp = sdef.get("sprite_grid_pos") if isinstance(sdef, dict) else None
        if isinstance(sgp, list) and len(sgp) == 2:
            key = (
                _tileset_of(sp),
                str(sdef.get("group_name") or ""),
                str(sdef.get("custom_name") or ""),
                str(sdef.get("facing") or ""),
            )
            group_counts[key] += 1
            group_cells[key].add((int(pl.get("gx", 0)), int(pl.get("gy", 0))))
            pl_meta_keys.append(key)
        else:
            pl_meta_keys.append(None)

    no_orphans: List[Dict[str, Any]] = []
    for pl, gkey in zip(filtered, pl_meta_keys):
        if gkey is not None and group_counts[gkey] < 2:
            continue
        no_orphans.append(pl)

    # 3) Zero porta bloqueada por móvel/eletrodoméstico + máx. 1 porta em cômodo interno
    blocked_cells: Set[Tuple[int, int]] = set()
    for pl in no_orphans:
        if float(pl.get("layer", 0.0)) >= 3.0 and str(pl.get("kind") or "") not in ("wall_object", "door_leaf"):
            blocked_cells.add((int(pl.get("gx", 0)), int(pl.get("gy", 0))))

    doors_kept = 0
    existing_door_leaves: Set[Tuple[int, int]] = {
        (int(pl.get("gx", 0)), int(pl.get("gy", 0)))
        for pl in no_orphans
        if str(pl.get("kind") or "") == "door_leaf"
    }
    valid_door_entries: List[Dict[str, Any]] = []
    final_list: List[Dict[str, Any]] = []

    for pl in no_orphans:
        if str(pl.get("kind") or "") == "wall_door":
            gx, gy = int(pl.get("gx", 0)), int(pl.get("gy", 0))
            is_west = ("_W_" in str(pl.get("name") or "")) or (gx == 0 and gy > 0)
            is_blocked = (gx, gy) in blocked_cells
            exceeds_max = is_interior and doors_kept >= 1
            if is_blocked or exceeds_max:
                repl_sprite = wall_w_fb if is_west else wall_n_fb
                if repl_sprite:
                    pl["sprite"] = repl_sprite
                    pl["kind"] = "wall"
                    pl["name"] = str(pl.get("name") or "Wall").replace("Door_", "")
                final_list.append(pl)
                continue
            doors_kept += 1
            valid_door_entries.append(pl)
        final_list.append(pl)

    # 4) Folha de porta obrigatória em toda abertura válida (W -> _0, N -> _1)
    for dpl in valid_door_entries:
        gx, gy = int(dpl.get("gx", 0)), int(dpl.get("gy", 0))
        if (gx, gy) in existing_door_leaves:
            continue
        is_west = ("_W_" in str(dpl.get("name") or "")) or (gx == 0 and gy > 0)
        leaf_sprite = door_leaf_w if is_west else door_leaf_n
        if not leaf_sprite:
            continue
        final_list.append(
            {
                "name": f"Door_Leaf_{'W' if is_west else 'N'}_{gx}_{gy}",
                "sprite": leaf_sprite,
                "gx": gx,
                "gy": gy,
                "layer": 2.25,
                "sub_order": 0.25,
                "depth_bias": 0.02,
                "kind": "door_leaf",
                "attached": "W" if is_west else "N",
            }
        )
        existing_door_leaves.add((gx, gy))

    # Remove folhas de porta órfãs se alguma porta foi convertida em parede sólida
    valid_door_coords = {(int(d.get("gx", 0)), int(d.get("gy", 0))) for d in valid_door_entries}
    cleaned_list = [
        pl for pl in final_list
        if str(pl.get("kind") or "") != "door_leaf" or (int(pl.get("gx", 0)), int(pl.get("gy", 0))) in valid_door_coords
    ]
    return cleaned_list


def _wall_triplet_for_style(palette: Dict[str, str], style: str) -> Tuple[str, str, str]:
    if style == "bunker":
        return palette.get("bunker_corner") or "", palette.get("bunker_n") or "", palette.get("bunker_w") or ""
    if style == "commercial":
        return palette.get("comm_corner") or "", palette.get("comm_n") or "", palette.get("comm_w") or ""
    if style == "wood":
        return palette.get("wood_corner") or "", palette.get("wood_n") or "", palette.get("wood_w") or ""
    return palette.get("wall_corner") or "", palette.get("wall_n") or "", palette.get("wall_w") or ""


def _floor_for_style(palette: Dict[str, str], style: str) -> str:
    if style == "kitchen":
        return palette.get("floor_kitchen") or palette.get("floor_wood") or ""
    if style == "concrete":
        return palette.get("floor_concrete") or palette.get("floor_sidewalk") or palette.get("floor_wood") or ""
    if style == "grass":
        return palette.get("floor_grass") or palette.get("floor_wood") or ""
    if style == "dirt":
        return palette.get("floor_dirt") or palette.get("floor_grass") or palette.get("floor_wood") or ""
    if style == "street":
        return palette.get("floor_street") or palette.get("floor_wood") or ""
    return palette.get("floor_wood") or ""


def _pick_primary_interior_theme(raw_themes: Sequence[Tuple[str, bool]]) -> str:
    """Escolhe o cômodo interno protagonista do vídeo para manter continuidade espacial."""
    counts: Dict[str, int] = defaultdict(int)
    first_explicit = ""
    for theme, is_exp in raw_themes:
        if theme in _INTERIOR_THEMES:
            weight = 3 if is_exp else 1
            counts[theme] += weight
            if is_exp and not first_explicit:
                first_explicit = theme
    if first_explicit and counts.get(first_explicit, 0) >= 3:
        return max(counts.items(), key=lambda kv: (kv[1], kv[0] == first_explicit))[0]
    if counts:
        return max(counts.items(), key=lambda kv: kv[1])[0]
    return "safehouse_living"


def build_video_director_bible(
    scenes: Sequence[Dict[str, Any]],
    index: Optional[Dict[str, Any]] = None,
    use_map_prefabs: bool = True,
    cache_dir: Optional[str] = None,
    seed: str = "",
) -> Dict[str, Any]:
    """Cria a Bíblia de Direção (`VideoDirectorBible`) persistente para o vídeo inteiro.

    Quando a cena traz `scene['director']`, respeita `environment` e `room_id` com prioridade
    absoluta (sem override por regex de narração). Sem `director`, mantém inferência retrocompatível.
    """
    sprites = (index or {}).get("sprites") or {}
    scene_list = [sc if isinstance(sc, dict) else {} for sc in (scenes or ())]
    raw_themes = [_resolve_scene_theme_explicit(sc) for sc in scene_list]
    primary_interior = _pick_primary_interior_theme(raw_themes)

    resolved_scene_themes: List[str] = []
    resolved_room_ids: List[str] = []
    for sc, (raw_t, is_exp) in zip(scene_list, raw_themes):
        director = sc.get("director") if isinstance(sc.get("director"), dict) else None
        if director and director.get("environment"):
            d_env = str(director["environment"]).strip().lower()
            r_theme = d_env if d_env in ENVIRONMENT_FAMILIES else raw_t
            r_room = str(director.get("room_id") or "").strip().lower() or r_theme
            resolved_scene_themes.append(r_theme)
            resolved_room_ids.append(r_room)
        else:
            if raw_t == "street_exterior":
                r_theme = "street_exterior"
            elif is_exp:
                r_theme = raw_t
            else:
                r_theme = primary_interior
            resolved_scene_themes.append(r_theme)
            resolved_room_ids.append(r_theme)

    env_objects: Dict[str, Set[str]] = defaultdict(set)
    env_wall_features: Dict[str, Set[str]] = defaultdict(set)
    env_props_tags: Dict[str, List[str]] = defaultdict(list)
    for sc, r_theme, r_room in zip(scene_list, resolved_scene_themes, resolved_room_ids):
        el = extract_scene_elements(sc)
        env_objects[r_room].update(el["objects"])
        env_wall_features[r_room].update(el["wall_features"])
        env_objects[r_theme].update(el["objects"])
        env_wall_features[r_theme].update(el["wall_features"])
        director = sc.get("director") if isinstance(sc.get("director"), dict) else None
        if director:
            focal = str(director.get("focal_object") or "").strip().lower()
            d_facing = str(director.get("character_facing") or "").strip().lower()
            d_action = str(director.get("character_action") or "").strip().lower()
            env_allow_win = bool(ENVIRONMENT_FAMILIES.get(r_theme, {}).get("allow_window", True))
            if env_allow_win and (focal == "window" or d_facing == "window" or d_action == "climb_window"):
                env_wall_features[r_room].add("window")
            elif focal == "door":
                env_wall_features[r_room].add("door")
            elif focal in {"microwave", "stove", "fridge", "counter", "crates", "car"}:
                env_objects[r_room].add(focal.rstrip("s") if focal == "crates" else focal)
            for tag in (director.get("props_tags") or ()):
                t_str = str(tag).strip().lower()
                if t_str and t_str not in env_props_tags[r_room]:
                    env_props_tags[r_room].append(t_str)

    protagonist_archetype = "survivor_default"
    try:
        from core.video_factory.pz_anim_catalog import resolve_pz_archetype

        protagonist_archetype = str(resolve_pz_archetype(scene_list, role="survivor").get("id") or "survivor_default")
    except Exception:
        pass

    world_regions_by_group: Dict[str, Dict[str, Any]] = {}
    if use_map_prefabs and scene_list:
        try:
            cache_data = _load_prefabs_cache_cached(cache_dir=cache_dir)
            regions_map = cache_data.get("world_regions") or {}
            if isinstance(regions_map, dict) and regions_map:
                from core.video_factory.pz_world_region import select_world_region

                eff_seed = str(seed or "|".join(str(s.get("headline") or s.get("id") or "") for s in scene_list))
                world_regions_by_group = select_world_region(
                    scene_list,
                    regions_map,
                    sprites,
                    seed=eff_seed,
                    scene_themes=resolved_scene_themes,
                )
        except Exception:
            world_regions_by_group = {}

    focal_requests: List[List[Any]] = []
    for sc, r_theme in zip(scene_list, resolved_scene_themes):
        focal = str((sc.get("director") or {}).get("focal_object") or "").strip().lower()
        req = [r_theme, focal, bool(ENVIRONMENT_FAMILIES.get(r_theme, {}).get("is_interior", True))]
        if focal not in ("", "none") and req not in focal_requests:
            focal_requests.append(req)

    return {
        "bible_version": "2.0",
        "focal_requests": focal_requests,
        "primary_interior_theme": primary_interior,
        "scene_themes": resolved_scene_themes,
        "scene_room_ids": resolved_room_ids,
        "building_palette": _build_building_palette(sprites),
        "env_objects": {k: sorted(v) for k, v in env_objects.items()},
        "env_wall_features": {k: sorted(v) for k, v in env_wall_features.items()},
        "env_props_tags": dict(env_props_tags),
        "rooms_cache": {},
        "room_visits": {},
        "fire_history": {},
        "escape_windows_by_region": {},
        "world_regions_by_group": world_regions_by_group,
        "protagonist_variant": 0,
        "protagonist_archetype": protagonist_archetype,
    }


def build_video_world_state(
    scenes: Sequence[Dict[str, Any]],
    index: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Alias retrocompatível para `build_video_director_bible`."""
    return build_video_director_bible(scenes=scenes, index=index)


def _compute_layout_hash(
    theme: str,
    placements: Sequence[Dict[str, Any]],
    effects: Dict[str, Any],
    character_cell: Tuple[int, int],
    zombie_cells: Sequence[Tuple[int, int]] = (),
    room_id: str = "",
    lighting: str = "",
    time_of_day: str = "",
    camera_framing: str = "",
    region_id: str = "",
    render_window: Optional[Dict[str, Any]] = None,
) -> str:
    payload = {
        "theme": theme,
        "room_id": room_id,
        "lighting": lighting,
        "time_of_day": time_of_day,
        "camera_framing": camera_framing,
        "region_id": region_id,
        "render_window": render_window,
        "placements": [
            (p.get("name"), p.get("sprite"), p.get("gx"), p.get("gy"), p.get("layer"), p.get("depth_bias"))
            for p in placements
        ],
        "effects": effects,
        "character_cell": list(character_cell),
        "zombie_cells": [list(c) for c in zombie_cells],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def _camera_from_framing(
    camera_framing: str,
    focal_cell: Tuple[int, int],
    is_exterior: bool,
) -> Tuple[Optional[List[int]], float]:
    fr = str(camera_framing or "").strip().lower()
    if fr == "closeup_focal":
        return [int(focal_cell[0]), int(focal_cell[1])], 0.78
    if fr == "low_tension":
        return [int(focal_cell[0]), int(focal_cell[1])], 0.84
    if fr == "medium_action":
        return [2, 2], 0.94
    if fr == "wide_establishing":
        return [2, 2], (1.06 if is_exterior else 1.02)
    return ([2, 2], 1.04) if is_exterior else (None, 1.0)


_PREFABS_MEM_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}


def _load_prefabs_cache_cached(cache_dir: Optional[str] = None) -> Dict[str, Any]:
    """Lê `pz_prefabs_cache.json` com cache em memória invalidado apenas por `mtime`."""
    try:
        import os as _os
        from core.video_factory.pz_map_prefabs import get_prefabs_cache_path

        path = get_prefabs_cache_path(cache_dir)
        if not path or not _os.path.isfile(path):
            return {}
        mtime = float(_os.path.getmtime(path))
        cached = _PREFABS_MEM_CACHE.get(path)
        if cached and cached[0] == mtime:
            return cached[1]
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return {}
        _PREFABS_MEM_CACHE[path] = (mtime, data)
        return data
    except Exception:
        return {}


def _pick_real_map_prefab(
    theme: str,
    focal_obj: str,
    room_key: str,
    sprites: Dict[str, Dict[str, Any]],
    cache_dir: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Seleciona o melhor prefab real do mapa compatível com `theme`, `focal_obj` e `sprites`."""
    data = _load_prefabs_cache_cached(cache_dir=cache_dir)
    bucket = (data.get("prefabs") or {}).get(theme) or []
    if not isinstance(bucket, list) or not bucket:
        return None
    f_norm = str(focal_obj or "").strip().lower()
    f_norm = "wall" if f_norm == "wall_wood" else f_norm
    candidates: List[Tuple[int, int, Dict[str, Any]]] = []
    for pf in bucket:
        if not isinstance(pf, dict):
            continue
        pls = pf.get("placements") or []
        if not pls or not pf.get("walkable_cells"):
            continue
        sp_names = [str(p.get("sprite") or "") for p in pls if p.get("sprite")]
        if not sp_names:
            continue
        cov = sum(1 for sp in sp_names if sp in sprites) / float(len(sp_names))
        # Isola índices sintéticos de testes unitários (sem vazar prefabs reais em mocks pequenos)
        if cov < 0.95:
            continue
        anchors = pf.get("anchors") or {}
        has_focal = 1 if (f_norm and f_norm != "none" and f_norm in anchors) else 0
        candidates.append((has_focal, int(pf.get("score") or 0), pf))
    if not candidates:
        return None
    candidates.sort(key=lambda t: (-t[0], -t[1], str(t[2].get("id") or "")))
    # Seleção determinística estável por `room_key` quando há empate de foco
    top_focal = candidates[0][0]
    top_group = [t[2] for t in candidates if t[0] == top_focal]
    pick_idx = int(hashlib.sha256(str(room_key or theme).encode("utf-8")).hexdigest()[:8], 16) % len(top_group)
    return top_group[pick_idx]


def build_diorama_plan(
    scene: Optional[Dict[str, Any]] = None,
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
    index: Optional[Dict[str, Any]] = None,
    world_state: Optional[Dict[str, Any]] = None,
    scene_index: int = 0,
    use_map_prefabs: bool = True,
    width: int = 1080,
    height: int = 1920,
    cutscene: bool = True,
) -> Dict[str, Any]:
    """Gera plano espacial dinâmico para os 16 ambientes PZ com continuidade por `room_id` e regiões reais."""
    idx = index if index is not None else build_or_load_pz_index(game_dir=game_dir, cache_dir=cache_dir)
    sprites: Dict[str, Dict[str, Any]] = idx.get("sprites") or {}
    sc = scene if isinstance(scene, dict) else {}
    director = sc.get("director") if isinstance(sc.get("director"), dict) else None
    elements = extract_scene_elements(sc)
    state = (
        world_state
        if world_state is not None
        else build_video_director_bible([sc], index=idx, use_map_prefabs=use_map_prefabs, cache_dir=cache_dir)
    )

    scene_themes_list = state.get("scene_themes") or []
    scene_rooms_list = state.get("scene_room_ids") or []
    if director and director.get("environment"):
        d_env = str(director["environment"]).strip().lower()
        theme = d_env if d_env in ENVIRONMENT_FAMILIES else select_diorama_theme(sc)
        room_key = str(director.get("room_id") or "").strip().lower() or theme
    elif isinstance(scene_themes_list, list) and 0 <= scene_index < len(scene_themes_list):
        theme = str(scene_themes_list[scene_index] or select_diorama_theme(sc))
        room_key = (
            str(scene_rooms_list[scene_index])
            if (isinstance(scene_rooms_list, list) and 0 <= scene_index < len(scene_rooms_list) and scene_rooms_list[scene_index])
            else theme
        )
    else:
        theme = select_diorama_theme(sc)
        room_key = theme

    if theme == "corridor_panic":
        theme = "corridor_interior"
    env_cfg = ENVIRONMENT_FAMILIES.get(theme, ENVIRONMENT_FAMILIES["safehouse_living"])
    family = str(env_cfg["family"])
    is_interior_scene = bool(env_cfg["is_interior"])
    is_exterior_scene = not is_interior_scene
    has_walls = bool(env_cfg["has_walls"])
    allow_window = bool(env_cfg["allow_window"])
    allow_exterior_decor = bool(env_cfg["allow_exterior_decor"])

    palette = state.get("building_palette") or _build_building_palette(sprites)
    rooms_cache: Dict[str, Dict[str, Any]] = state.setdefault("rooms_cache", {})
    room_visits: Dict[str, int] = state.setdefault("room_visits", {})
    fire_history: Dict[str, int] = state.setdefault("fire_history", {})

    visit_num = int(room_visits.get(room_key, 0)) + 1
    room_visits[room_key] = visit_num

    # Prioridade máxima: região contínua de chunks do mapa compartilhada entre cenas do mesmo local
    if use_map_prefabs:
        wr_map = state.get("world_regions_by_group") or {}
        if wr_map:
            from core.video_factory.pz_world_region import (
                build_plan_from_world_region,
                location_group_for_theme,
            )

            loc_grp = location_group_for_theme(theme)
            chosen_region = wr_map.get(loc_grp) if loc_grp else None
            if isinstance(chosen_region, dict) and chosen_region.get("tiles"):
                d_tod = str((director or {}).get("time_of_day") or elements.get("time_of_day") or "night").strip().lower()
                d_light = str((director or {}).get("lighting") or ("night_street" if is_exterior_scene else "warm_indoor")).strip().lower()
                d_cam = str((director or {}).get("camera_framing") or "medium_action").strip().lower()
                d_hand = str((director or {}).get("hand_item") or "none").strip().lower()
                d_haz = str((director or {}).get("hazard_state") or "").strip().lower()
                d_weather = str((director or {}).get("weather") or "").strip().lower()
                r_has_fire = (d_haz not in ("", "none")) if director else bool((elements.get("effects") or {}).get("fire"))
                r_has_smoke = r_has_fire
                r_has_rain = (d_weather in ("rain", "rain_night", "storm")) if director else (is_exterior_scene and bool((elements.get("effects") or {}).get("rain")))
                r_fire_int = 1.45 if d_haz == "fire_spreading" else (0.85 if d_haz == "sparks" else (1.0 if r_has_fire else 0.0))
                d_fac = str((director or {}).get("character_facing") or "").strip().lower()
                r_facing_deg = (
                    WINDOW_ACTION_FACING_DEG
                    if d_fac == "window"
                    else (FOCAL_OBJECT_FACING_DEG if d_fac == "focal_object" else DEFAULT_CHARACTER_FACING_DEG)
                )
                return build_plan_from_world_region(
                    scene=sc,
                    director=director,
                    theme=theme,
                    region=chosen_region,
                    sprites=sprites,
                    width=int(width),
                    height=int(height),
                    cutscene=bool(cutscene),
                    world_state=state,
                    game_dir=game_dir,
                    cache_dir=cache_dir,
                    index=idx,
                    room_key=room_key,
                    visit_num=visit_num,
                    elements=elements,
                    lighting=d_light,
                    time_of_day=d_tod,
                    camera_framing=d_cam,
                    hand_item=d_hand,
                    hazard_state=d_haz or ("fire_small" if r_has_fire else "none"),
                    has_fire=r_has_fire,
                    has_smoke=r_has_smoke,
                    has_rain=r_has_rain,
                    fire_intensity=r_fire_int,
                    zombie_count=_detect_zombie_count(sc),
                    is_interior_scene=is_interior_scene,
                    family=family,
                    char_facing_deg=r_facing_deg,
                )

    wanted_objs = (
        set(elements["objects"])
        | set((state.get("env_objects") or {}).get(room_key) or ())
        | set((state.get("env_objects") or {}).get(theme) or ())
    )
    wall_feats = (
        set(elements["wall_features"])
        | set((state.get("env_wall_features") or {}).get(room_key) or ())
        | set((state.get("env_wall_features") or {}).get(theme) or ())
    )
    if not allow_window:
        wall_feats.discard("window")

    combined_props_tags: List[str] = []
    for t in list((director.get("props_tags") if director else None) or ()) + list((state.get("env_props_tags") or {}).get(room_key) or ()):
        ts = str(t).strip().lower()
        if ts and ts not in combined_props_tags:
            combined_props_tags.append(ts)

    prefab_source = "procedural"
    walkable_list: List[Tuple[int, int]] = []
    cached_room = rooms_cache.get(room_key)
    real_prefab = None
    if cached_room is None and use_map_prefabs:
        dir_focal_hint = str((director or {}).get("focal_object") or "")
        if not dir_focal_hint and "microwave" in wanted_objs:
            dir_focal_hint = "microwave"
        real_prefab = _pick_real_map_prefab(theme, dir_focal_hint, room_key, sprites, cache_dir=cache_dir)

    if cached_room is not None:
        raw_placements = [dict(p) for p in cached_room["placements"]]
        occupied_set: Set[Tuple[int, int]] = set(tuple(c) for c in cached_room["floor_occupied"])
        focal_cells_by_obj: Dict[str, Tuple[int, int]] = {
            k: tuple(v) for k, v in dict(cached_room["focal_cells_by_obj"]).items()
        }
        default_focal_cell: Tuple[int, int] = tuple(cached_room["default_focal_cell"])
        character_cell: Tuple[int, int] = tuple(cached_room["character_cell"])
        grid_w = int(cached_room["grid_size"]["width"])
        grid_h = int(cached_room["grid_size"]["height"])
        interior_max = int(cached_room["grid_size"]["interior_max"])
        prefab_source = str(cached_room.get("prefab_source") or "procedural")
        walkable_list = [tuple(c) for c in (cached_room.get("walkable_cells") or [])]
    elif real_prefab is not None:
        prefab_source = str(real_prefab.get("id") or "lotpack")
        raw_placements = [dict(p) for p in (real_prefab.get("placements") or [])]
        gs = real_prefab.get("grid_size") or {}
        grid_w = int(gs.get("width") or 5)
        grid_h = int(gs.get("height") or 5)
        interior_max = int(gs.get("interior_max") or max(grid_w, grid_h) - 1)
        focal_cells_by_obj = {
            str(k): (int(v[0]), int(v[1]))
            for k, v in (real_prefab.get("anchors") or {}).items()
            if isinstance(v, (list, tuple)) and len(v) == 2
        }
        # Se a cozinha real tem balcão mas não micro-ondas e o roteiro pede micro-ondas, apoia sobre o balcão real
        if theme == "safehouse_kitchen" and "microwave" in wanted_objs and "microwave" not in focal_cells_by_obj and "counter" in focal_cells_by_obj:
            mw_sp = _pick_sprite(sprites, ("appliances_cooking_01_0",), "appliances", predicate=lambda m: "microwave" in str((m.get("def") or {}).get("custom_name") or "").lower())
            if mw_sp:
                cx_m, cy_m = focal_cells_by_obj["counter"]
                raw_placements.append(
                    {"name": "Microwave_RealCounter", "sprite": mw_sp, "gx": cx_m, "gy": cy_m, "layer": 3.6, "sub_order": 2.0, "depth_bias": 0.06, "kind": "countertop"}
                )
                focal_cells_by_obj["microwave"] = (cx_m, cy_m)

        walkable_list = [
            (int(c[0]), int(c[1]))
            for c in (real_prefab.get("walkable_cells") or [])
            if isinstance(c, (list, tuple)) and len(c) == 2
        ]
        walk_set = set(walkable_list)
        occupied_set = {
            (gx, gy)
            for gx in range(grid_w)
            for gy in range(grid_h)
            if (gx, gy) not in walk_set
        }
        default_focal_cell = (
            focal_cells_by_obj.get("microwave")
            or focal_cells_by_obj.get("stove")
            or focal_cells_by_obj.get("counter")
            or focal_cells_by_obj.get("window")
            or focal_cells_by_obj.get("wall")
            or (grid_w // 2, 0)
        )
        # Prefere célula caminhável mais central para o protagonista
        mid_x, mid_y = grid_w * 0.48, grid_h * 0.52
        character_cell = min(
            walkable_list,
            key=lambda c: (c[0] - mid_x) ** 2 + (c[1] - mid_y) ** 2,
        ) if walkable_list else (2, 2)

        rooms_cache[room_key] = {
            "placements": [dict(p) for p in raw_placements],
            "floor_occupied": [list(c) for c in sorted(occupied_set)],
            "focal_cells_by_obj": {k: list(v) for k, v in focal_cells_by_obj.items()},
            "default_focal_cell": list(default_focal_cell),
            "character_cell": list(character_cell),
            "grid_size": {"width": grid_w, "height": grid_h, "interior_max": interior_max},
            "prefab_source": prefab_source,
            "walkable_cells": [list(c) for c in walkable_list],
        }
    else:
        catalog = build_furniture_catalog(sprites)
        is_kitchen_room = (theme == "safehouse_kitchen")
        grid = DioramaGrid(width=6, height=6, interior_max=(4 if is_kitchen_room else 3))

        # 1. Pisos (layer=0): interior puro + anel exterior atrás das paredes N/W (zero vazio preto pela janela!)
        floor_primary = _floor_for_style(palette, str(env_cfg["floor_style"]))
        floor_street = palette.get("floor_street") or floor_primary
        floor_sidewalk = palette.get("floor_sidewalk") or floor_street
        floor_grass = palette.get("floor_grass") or floor_primary
        floor_dirt = palette.get("floor_dirt") or floor_grass

        if is_interior_scene and has_walls:
            surround_sp = floor_grass if family == "residential" else floor_sidewalk
            if surround_sp:
                s_max = grid.interior_max + 2
                surround_cells: List[Tuple[int, int]] = []
                for gx in range(-2, s_max):
                    for gy in (-2, -1):
                        surround_cells.append((gx, gy))
                for gx in (-2, -1):
                    for gy in range(0, s_max):
                        surround_cells.append((gx, gy))
                for sx_g, sy_g in surround_cells:
                    grid.placements.append(
                        {
                            "name": f"Surround_{sx_g}_{sy_g}",
                            "sprite": surround_sp,
                            "gx": sx_g,
                            "gy": sy_g,
                            "layer": -0.2,
                            "sub_order": 0.0,
                            "depth_bias": 0.0,
                            "kind": "floor_exterior_surround",
                        }
                    )
                if family == "residential" and palette.get("bush_0"):
                    for bx, by in ((2, -2), (-2, 1)):
                        grid.placements.append(
                            {
                                "name": f"YardBush_{bx}_{by}",
                                "sprite": palette["bush_0"],
                                "gx": bx,
                                "gy": by,
                                "layer": 0.6,
                                "sub_order": 0.0,
                                "depth_bias": 0.0,
                                "kind": "vegetation",
                            }
                        )

        for gx in range(grid.width):
            for gy in range(grid.height):
                if theme in ("forest_woods",):
                    sp = floor_dirt if (2 <= gx <= 3 and 2 <= gy <= 3) else floor_grass
                elif theme == "vegetable_garden":
                    sp = floor_dirt if (1 <= gx <= 4 and 1 <= gy <= 4) else floor_grass
                elif theme == "farm_barn":
                    sp = floor_dirt if (gy <= 2 and gx <= 3) else floor_grass
                elif theme == "house_exterior":
                    sp = floor_sidewalk if gy == 1 else (floor_grass if gy in (2, 3) else floor_street)
                elif theme in ("city_street", "alley_urban", "gas_station"):
                    sp = floor_sidewalk if gy in (0, 1, 2) else floor_street
                elif is_exterior_scene:
                    sp = floor_sidewalk if (gy <= 1 or gx == 0) else floor_street
                else:
                    if not grid.is_interior(gx, gy):
                        continue
                    sp = floor_primary
                if sp:
                    grid.placements.append(
                        {
                            "name": f"Floor_{gx}_{gy}",
                            "sprite": sp,
                            "gx": gx,
                            "gy": gy,
                            "layer": 0.0,
                            "sub_order": 0.0,
                            "depth_bias": 0.0,
                            "kind": "floor",
                        }
                    )

        # Faixas de trânsito e meio-fio em ruas urbanas
        if theme in ("city_street", "alley_urban", "gas_station"):
            curb_sp = palette.get("street_curb_n") or ""
            line_sp = palette.get("street_line_0") or ""
            if curb_sp:
                for gx in range(grid.width):
                    grid.placements.append({"name": f"StreetCurb_{gx}", "sprite": curb_sp, "gx": gx, "gy": 2, "layer": 0.15, "sub_order": 0.2, "depth_bias": 0.0, "kind": "street"})
            if line_sp:
                for gx in range(1, grid.width - 1):
                    grid.placements.append({"name": f"StreetLine_{gx}", "sprite": line_sp, "gx": gx, "gy": 4, "layer": 0.2, "sub_order": 0.3, "depth_bias": 0.0, "kind": "street"})

        # 2. Paredes em L (layer=2) — ZERO paredes domésticas em forest_woods / vegetable_garden!
        wall_corner, wall_n, wall_w = _wall_triplet_for_style(palette, str(env_cfg["wall_style"]))
        if str(env_cfg["wall_style"]) == "commercial":
            wall_window_n = palette.get("comm_window_n") or palette.get("wall_window_n") or ""
            wall_door_w = palette.get("comm_door_w") or palette.get("wall_door_w") or ""
            wall_door_n = palette.get("comm_door_n") or palette.get("wall_door_n") or ""
        else:
            wall_window_n = palette.get("wall_window_n") or ""
            wall_door_w = palette.get("wall_door_w") or ""
            wall_door_n = palette.get("wall_door_n") or ""
        window_overlay_n = palette.get("window_overlay_n") or ""
        focal_cells_by_obj: Dict[str, Tuple[int, int]] = {}

        if has_walls:
            if is_exterior_scene:
                if wall_corner:
                    grid.placements.append({"name": "Facade_Corner_0_0", "sprite": wall_corner, "gx": 0, "gy": 0, "layer": 2.0, "sub_order": 0.0, "depth_bias": 0.0, "kind": "wall"})
                for gx in range(1, 5):
                    if allow_window and ("window" in wall_feats or theme in ("house_exterior", "city_street")) and gx == 2 and wall_window_n:
                        grid.placements.append({"name": f"Facade_Window_N_{gx}_0", "sprite": wall_window_n, "gx": gx, "gy": 0, "layer": 2.0, "sub_order": 0.1, "depth_bias": 0.0, "kind": "wall_window"})
                        if window_overlay_n:
                            grid.placements.append({"name": f"Window_Frame_N_{gx}_0", "sprite": window_overlay_n, "gx": gx, "gy": 0, "layer": 2.3, "sub_order": 0.15, "depth_bias": 0.02, "kind": "window_overlay"})
                        focal_cells_by_obj["window"] = (gx, 0)
                    elif gx == 4 and wall_door_n and theme in ("house_exterior", "city_street"):
                        grid.placements.append({"name": f"Facade_Door_N_{gx}_0", "sprite": wall_door_n, "gx": gx, "gy": 0, "layer": 2.0, "sub_order": 0.1, "depth_bias": 0.0, "kind": "wall_door"})
                        focal_cells_by_obj.setdefault("door", (gx, 0))
                    elif wall_n:
                        grid.placements.append({"name": f"Facade_N_{gx}_0", "sprite": wall_n, "gx": gx, "gy": 0, "layer": 2.0, "sub_order": 0.1, "depth_bias": 0.0, "kind": "wall"})
                        focal_cells_by_obj.setdefault("wall", (gx, 0))
                if theme in ("city_street", "house_exterior") and palette.get("street_lamp_n"):
                    grid.place_wall_object("ExtLamp_N_3_0", palette["street_lamp_n"], 3, 0, attached="N", is_corner=False, layer=2.7, sub_order=1.0, depth_bias=0.05)
            else:
                if wall_corner:
                    grid.placements.append({"name": "Wall_Corner_0_0", "sprite": wall_corner, "gx": 0, "gy": 0, "layer": 2.0, "sub_order": 0.0, "depth_bias": 0.0, "kind": "wall"})
                # Cozinha 5×5 sempre tem 1 janela na parede Norte (mostrando quintal) e 1 porta livre na parede Oeste
                kitchen_door_gy = 3 if is_kitchen_room else 2
                for gx in range(1, grid.interior_max + 1):
                    if allow_window and ("window" in wall_feats or is_kitchen_room) and gx == 2 and wall_window_n:
                        grid.placements.append({"name": f"Wall_Window_N_{gx}_0", "sprite": wall_window_n, "gx": gx, "gy": 0, "layer": 2.0, "sub_order": 0.1, "depth_bias": 0.0, "kind": "wall_window"})
                        if window_overlay_n:
                            grid.placements.append({"name": f"Window_Frame_N_{gx}_0", "sprite": window_overlay_n, "gx": gx, "gy": 0, "layer": 2.3, "sub_order": 0.15, "depth_bias": 0.02, "kind": "window_overlay"})
                        focal_cells_by_obj["window"] = (gx, 0)
                    elif wall_n:
                        grid.placements.append({"name": f"Wall_N_{gx}_0", "sprite": wall_n, "gx": gx, "gy": 0, "layer": 2.0, "sub_order": 0.1, "depth_bias": 0.0, "kind": "wall"})
                        focal_cells_by_obj.setdefault("wall", (gx, 0))
                for gy in range(1, grid.interior_max + 1):
                    if (("door" in wall_feats) or is_kitchen_room) and gy == kitchen_door_gy and wall_door_w:
                        grid.placements.append({"name": f"Wall_Door_W_0_{gy}", "sprite": wall_door_w, "gx": 0, "gy": gy, "layer": 2.0, "sub_order": 0.2, "depth_bias": 0.0, "kind": "wall_door"})
                        focal_cells_by_obj.setdefault("door", (0, gy))
                    elif wall_w:
                        grid.placements.append({"name": f"Wall_W_0_{gy}", "sprite": wall_w, "gx": 0, "gy": gy, "layer": 2.0, "sub_order": 0.2, "depth_bias": 0.0, "kind": "wall"})

        # 3. Objetos de parede coerentes (apenas em interiores residenciais/prédios)
        if is_interior_scene and family == "residential" and ("cabinet" in wanted_objs or theme == "safehouse_living"):
            corner_shelf = _pick_catalog_item(
                catalog["wall_objects_corner"],
                lambda it: it["tileset"] == "furniture_shelving_01" and it["attached"] == "N",
            ) or (catalog["wall_objects_corner"][0] if catalog["wall_objects_corner"] else None)
            if corner_shelf:
                grid.place_wall_object("WallShelf_Corner_0_0", corner_shelf["sprite"], 0, 0, attached=corner_shelf["attached"], is_corner=True, layer=2.6, sub_order=1.0, depth_bias=0.04)

        if is_interior_scene and family == "residential" and "window" not in wall_feats and ("cabinet" in wanted_objs or theme == "safehouse_living"):
            shelf_n = _pick_catalog_item(catalog["wall_objects_n"], lambda it: it["tileset"] == "furniture_shelving_01") or (
                catalog["wall_objects_n"][0] if catalog["wall_objects_n"] else None
            )
            if shelf_n:
                grid.place_wall_object("WallShelf_N_2_0", shelf_n["sprite"], 2, 0, attached="N", is_corner=False, layer=2.6, sub_order=1.1, depth_bias=0.04)

        if is_interior_scene and family == "residential" and "door" not in wall_feats and ("cabinet" in wanted_objs or theme == "safehouse_living"):
            shelf_w = _pick_catalog_item(catalog["wall_objects_w"], lambda it: it["tileset"] == "furniture_shelving_01") or (
                catalog["wall_objects_w"][0] if catalog["wall_objects_w"] else None
            )
            if shelf_w:
                grid.place_wall_object("WallShelf_W_0_2", shelf_w["sprite"], 0, 2, attached="W", is_corner=False, layer=2.6, sub_order=1.2, depth_bias=0.04)

        # 4. Mobília/props base específicos de cada um dos 16 ambientes
        fridge_s = _pick_catalog_item(
            catalog["floor_single_s"],
            lambda it: "container:fridge" in it["room_tags"] and it["tileset"] == "appliances_refrigeration_01",
        ) or _pick_catalog_item(catalog["floor_single_s"], lambda it: "container:fridge" in it["room_tags"])
        stove_s = _pick_catalog_item(
            catalog["floor_single_s"],
            lambda it: "container:stove" in it["room_tags"] and it["tileset"] == "appliances_cooking_01",
        ) or _pick_catalog_item(catalog["floor_single_s"], lambda it: "container:stove" in it["room_tags"])
        counter_s = _pick_catalog_item(
            catalog["floor_single_s"],
            lambda it: it["custom_name"].lower() == "counter" and "corner" not in it["group_name"].lower(),
        ) or _pick_catalog_item(catalog["floor_single_s"], lambda it: "container:counter" in it["room_tags"])
        microwave_s = _pick_catalog_item(
            catalog["floor_single_s"],
            lambda it: "microwave" in it["custom_name"].lower() or "container:microwave" in it["room_tags"],
        )
        couch_2x1_s = _pick_catalog_item(
            catalog["floor_multi_s"],
            lambda it: it["custom_name"].lower() == "couch" and it.get("width") == 2 and it.get("height") == 1,
        ) or _pick_catalog_item(
            catalog["floor_multi_s"],
            lambda it: "livingRoom" in it["room_tags"] and it.get("width") == 2 and it.get("height") == 1,
        )
        bed_s = _pick_catalog_item(catalog["floor_multi_s"], lambda it: "bed" in it["custom_name"].lower())
        table_s = _pick_catalog_item(catalog["floor_multi_s"], lambda it: "table" in it["custom_name"].lower()) or _pick_catalog_item(
            catalog["floor_single_s"], lambda it: "table" in it["custom_name"].lower()
        )
        crate_item = _pick_catalog_item(catalog["floor_single_s"], lambda it: "crate" in it["custom_name"].lower()) or _pick_catalog_item(
            catalog["floor_any"], lambda it: "crate" in it["custom_name"].lower()
        )
        single_chair_e = _pick_catalog_item(
            catalog["floor_single_e"],
            lambda it: it["category"] == "furniture" and "chair" in it["custom_name"].lower(),
        ) or _pick_catalog_item(catalog["floor_single_e"], lambda it: it["category"] == "furniture")

        default_focal_cell: Tuple[int, int] = (2, 2) if not has_walls else (1, 0)

        def _place_pal_prop(name: str, pal_key: str, gx: int, gy: int, kind: str, zone: str = "any", focal_key: str = ""):
            sp = palette.get(pal_key) or ""
            if not sp:
                return False
            use_zone = "interior" if (zone == "interior" or (zone == "any" and is_interior_scene)) else "exterior"
            if zone == "any" and not has_walls:
                if (gx, gy) in grid.floor_occupied:
                    return False
                grid.floor_occupied.add((gx, gy))
                grid.placements.append({"name": name, "sprite": sp, "gx": gx, "gy": gy, "layer": 3.0, "sub_order": 1.0, "depth_bias": 0.0, "kind": kind})
                ok = True
            else:
                ok = grid.place_floor_item(name, gx, gy, [{"dx": 0, "dy": 0, "sprite": sp}], zone=use_zone, kind=kind)
            if ok and focal_key:
                focal_cells_by_obj[focal_key] = (gx, gy)
            return ok

        if theme == "forest_woods":
            _place_pal_prop("Tree_0", "tree_0", 0, 0, "tree", zone="any")
            _place_pal_prop("Tree_1", "tree_1", 4, 0, "tree", zone="any")
            _place_pal_prop("Tree_2", "tree_0", 0, 4, "tree", zone="any")
            _place_pal_prop("Bush_0", "bush_0", 5, 2, "vegetation", zone="any")
            if _place_pal_prop("Campfire_0", "campfire_0", 2, 2, "campfire", zone="any", focal_key="campfire"):
                default_focal_cell = (2, 2)
            _place_pal_prop("Tent_0", "tent_0", 1, 1, "tent", zone="any")
        elif theme == "vegetable_garden":
            for cx, cy in ((1, 1), (2, 1), (1, 2), (2, 2), (3, 1)):
                sp_crop = palette.get("crop_0") if (cx + cy) % 2 == 0 else palette.get("crop_1")
                if sp_crop:
                    grid.floor_occupied.add((cx, cy))
                    grid.placements.append({"name": f"Crop_{cx}_{cy}", "sprite": sp_crop, "gx": cx, "gy": cy, "layer": 1.5, "sub_order": 0.5, "depth_bias": 0.0, "kind": "crop"})
                    focal_cells_by_obj.setdefault("crops", (cx, cy))
            for fx in (0, 1, 2, 3):
                _place_pal_prop(f"Fence_N_{fx}", "fence_0", fx, 0, "fence", zone="any")
            _place_pal_prop("Garden_Crate", "military_crate_0", 4, 1, "crate", zone="any", focal_key="crates")
            default_focal_cell = focal_cells_by_obj.get("crops") or (2, 2)
        elif theme == "farm_barn":
            _place_pal_prop("Barn_Prop_0", "farm_prop_0", 1, 0, "farm", zone="interior")
            _place_pal_prop("Barn_Fence_0", "fence_0", 4, 1, "fence", zone="exterior")
            _place_pal_prop("Barn_Crate_0", "military_crate_0", 2, 0, "crate", zone="interior", focal_key="crates")
            default_focal_cell = focal_cells_by_obj.get("crates") or (2, 0)
        elif theme == "bunker_basement":
            if _place_pal_prop("Bunker_Crate_0", "military_crate_0", 1, 0, "crate", zone="interior", focal_key="crates"):
                default_focal_cell = (1, 0)
            _place_pal_prop("Bunker_Gen_0", "generator_0", 2, 0, "appliance", zone="interior")
            _place_pal_prop("Bunker_Barrel_0", "barrel_0", 3, 0, "barrel", zone="interior")
            _place_pal_prop("Bunker_Prop_0", "bunker_prop_0", 0, 2, "industrial", zone="interior")
        elif theme == "military_outpost":
            if _place_pal_prop("Mil_Crate_0", "military_crate_0", 1, 0, "crate", zone="interior", focal_key="crates"):
                default_focal_cell = (1, 0)
            _place_pal_prop("Mil_Barricade_0", "barricade_0", 2, 0, "barricade", zone="interior")
            _place_pal_prop("Mil_Barrel_0", "barrel_0", 3, 0, "barrel", zone="interior")
            _place_pal_prop("Mil_Gen_0", "generator_0", 0, 2, "appliance", zone="interior")
        elif theme == "store_supermarket":
            if _place_pal_prop("Shop_Shelf_0", "shop_shelf_0", 1, 0, "shelf", zone="interior", focal_key="counter"):
                default_focal_cell = (1, 0)
            _place_pal_prop("Shop_Shelf_1", "shop_shelf_0", 2, 0, "shelf", zone="interior")
            if counter_s:
                grid.place_floor_item("Shop_Counter_0", 3, 0, counter_s["parts"], zone="interior", facing="S", kind="counter")
        elif theme == "hospital_clinic":
            if _place_pal_prop("Med_Prop_0", "medical_prop_0", 1, 0, "medical", zone="interior", focal_key="counter"):
                default_focal_cell = (1, 0)
            if bed_s:
                grid.place_floor_item("Med_Bed_0", 2, 0, bed_s["parts"][:1], zone="interior", kind="furniture", facing="S")
            if single_chair_e:
                grid.place_floor_item("Med_Chair_0", 0, 2, single_chair_e["parts"], zone="interior", facing="E")
        elif theme == "apartment_building":
            if couch_2x1_s:
                grid.place_floor_item("Apt_Couch_2x1", 1, 2, couch_2x1_s["parts"], zone="interior", kind="furniture_multi", facing="S")
            if table_s:
                grid.place_floor_item("Apt_Table_0", 1, 0, table_s["parts"][:1], zone="interior", kind="furniture", facing="S")
                default_focal_cell = (1, 0)
            if crate_item:
                grid.place_floor_item("Apt_Crate_0", 3, 0, crate_item["parts"], zone="interior", kind="crate")
        elif theme == "gas_station":
            _place_pal_prop("Gas_Pump_0", "gas_pump_0", 2, 2, "appliance", zone="exterior", focal_key="car")
            _place_pal_prop("Gas_Dumpster_0", "dumpster_0", 4, 1, "street", zone="exterior")
            default_focal_cell = focal_cells_by_obj.get("car") or (2, 2)
        elif theme in ("city_street", "alley_urban"):
            # Lixeira azul 2-tile COMPLETA (trashcontainers_01_10 + _11) na calçada (zone="any")
            d0 = palette.get("dumpster_2x1_0") or ""
            d1 = palette.get("dumpster_2x1_1") or ""
            if d0 and d1:
                placed_dump = grid.place_floor_item(
                    "Urban_Dumpster_2x1",
                    0,
                    1,
                    [{"dx": 0, "dy": 0, "sprite": d0}, {"dx": 1, "dy": 0, "sprite": d1}],
                    zone="any",
                    kind="street",
                    facing="S",
                )
                if placed_dump:
                    focal_cells_by_obj.setdefault("crates", (0, 1))
            else:
                _place_pal_prop("Urban_Bin_0", "dumpster_0", 0, 1, "street", zone="any", focal_key="crates")
            if palette.get("mailbox_0"):
                _place_pal_prop("Urban_Mailbox_0", "mailbox_0", 4, 1, "street", zone="any")
            if palette.get("street_post_0"):
                _place_pal_prop("Street_LampPost_0", "street_post_0", 5, 2, "street", zone="any")
            default_focal_cell = focal_cells_by_obj.get("window") or focal_cells_by_obj.get("crates") or (2, 0)
        elif theme == "house_exterior":
            if palette.get("mailbox_0"):
                _place_pal_prop("House_Mailbox_0", "mailbox_0", 4, 2, "street", zone="exterior")
            default_focal_cell = focal_cells_by_obj.get("window") or (2, 0)
        elif is_exterior_scene:
            default_focal_cell = focal_cells_by_obj.get("window") or (2, 0)
        elif theme == "safehouse_kitchen":
            c_corner = palette.get("counter_corner") or (counter_s["sprite"] if counter_s else "")
            c_s = palette.get("counter_s") or (counter_s["sprite"] if counter_s else "")
            c_e = palette.get("counter_e") or c_s
            sink_s = palette.get("sink_s") or ""
            up_n = palette.get("kitchen_upper_n") or ""
            up_w = palette.get("kitchen_upper_w") or ""
            k_table = palette.get("kitchen_table") or ""
            k_chair_s = palette.get("kitchen_chair_s") or ""
            k_chair_e = palette.get("kitchen_chair_e") or ""

            # Bancada em L completa (norte + oeste), sem jamais obstruir a porta em (0, 3)
            if c_corner:
                grid.place_floor_item("Counter_Corner_0_0", 0, 0, [{"dx": 0, "dy": 0, "sprite": c_corner}], zone="interior", facing="S", kind="counter", group_label="Counter")
            if c_s:
                grid.place_floor_item("Counter_N_1_0", 1, 0, [{"dx": 0, "dy": 0, "sprite": c_s}], zone="interior", facing="S", kind="counter", group_label="Counter")
                focal_cells_by_obj["counter"] = (1, 0)
                default_focal_cell = (1, 0)
                if microwave_s:
                    grid.place_countertop_item("Microwave_0", microwave_s["sprite"], 1, 0, layer=3.6, sub_order=2.0, depth_bias=0.06, facing="S", group_label="Microwave")
                    focal_cells_by_obj["microwave"] = (1, 0)
                grid.place_floor_item("Counter_N_2_0", 2, 0, [{"dx": 0, "dy": 0, "sprite": c_s}], zone="interior", facing="S", kind="counter", group_label="Counter")
                if sink_s:
                    grid.place_countertop_item("Sink_N_2_0", sink_s, 2, 0, layer=3.55, sub_order=1.9, depth_bias=0.05, kind="countertop", facing="S", group_label="Sink")
            if c_e:
                grid.place_floor_item("Counter_W_0_1", 0, 1, [{"dx": 0, "dy": 0, "sprite": c_e}], zone="interior", facing="E", kind="counter", group_label="Counter")
                grid.place_floor_item("Counter_W_0_2", 0, 2, [{"dx": 0, "dy": 0, "sprite": c_e}], zone="interior", facing="E", kind="counter", group_label="Counter")
            # Armários aéreos de parede à frente do tijolo/madeira (layer=2.8, depth_bias=0.06)
            if up_w:
                grid.place_wall_object("WallCabinet_W_0_1", up_w, 0, 1, attached="W", is_corner=False, layer=2.8, sub_order=1.2, depth_bias=0.06)
                grid.place_wall_object("WallCabinet_W_0_2", up_w, 0, 2, attached="W", is_corner=False, layer=2.8, sub_order=1.25, depth_bias=0.06)
            if up_n:
                grid.place_wall_object("WallCabinet_N_3_0", up_n, 3, 0, attached="N", is_corner=False, layer=2.8, sub_order=1.3, depth_bias=0.06)
            if stove_s:
                if grid.place_floor_item("Stove_0", 3, 0, stove_s["parts"], zone="interior", facing="S", kind="appliance", group_label=stove_s["custom_name"]):
                    focal_cells_by_obj["stove"] = (3, 0)
                    if "microwave" not in focal_cells_by_obj:
                        default_focal_cell = (3, 0)
            if fridge_s:
                if grid.place_floor_item("Fridge_0", 4, 0, fridge_s["parts"], zone="interior", facing="S", kind="appliance", group_label=fridge_s["custom_name"]):
                    focal_cells_by_obj["fridge"] = (4, 0)
            # Mesa de jantar + 2 cadeiras no canto sudeste livre
            if k_table:
                grid.place_floor_item("Kitchen_Table_0", 3, 3, [{"dx": 0, "dy": 0, "sprite": k_table}], zone="interior", kind="furniture", group_label="Table")
            if k_chair_s:
                grid.place_floor_item("Kitchen_Chair_0", 3, 2, [{"dx": 0, "dy": 0, "sprite": k_chair_s}], zone="interior", facing="S", kind="furniture", group_label="Chair")
            if k_chair_e:
                grid.place_floor_item("Kitchen_Chair_1", 2, 3, [{"dx": 0, "dy": 0, "sprite": k_chair_e}], zone="interior", facing="E", kind="furniture", group_label="Chair")
        elif theme == "corridor_interior":
            if crate_item and "crate" in wanted_objs:
                grid.place_floor_item("Barricade_Crate_W", 0, 1, crate_item["parts"], zone="interior", kind="crate", group_label="Crate")
            elif single_chair_e:
                grid.place_floor_item("Corridor_Chair_W", 0, 1, single_chair_e["parts"], zone="interior", facing="E", group_label=single_chair_e["custom_name"])
            default_focal_cell = focal_cells_by_obj.get("window") or focal_cells_by_obj.get("wall") or (2, 0)
        elif theme == "safehouse_bedroom":
            if bed_s:
                grid.place_floor_item("Bed_Multi", 1, 0, bed_s["parts"], zone="interior", kind="furniture_multi", facing="S", group_label=bed_s["custom_name"])
            if table_s:
                grid.place_floor_item("Nightstand_0", 3, 0, table_s["parts"][:1], zone="interior", kind="furniture", facing="S", group_label=table_s["custom_name"])
                default_focal_cell = (3, 0)
            elif single_chair_e:
                grid.place_floor_item("Chair_0", 0, 2, single_chair_e["parts"], zone="interior", facing="E", group_label=single_chair_e["custom_name"])
        else:
            if table_s and "table" in wanted_objs:
                grid.place_floor_item("Table_0", 1, 1, table_s["parts"], zone="interior", kind="furniture", facing="S", group_label=table_s["custom_name"])
                default_focal_cell = (1, 1)
            if couch_2x1_s:
                grid.place_floor_item(
                    "Couch_2x1",
                    1,
                    2,
                    couch_2x1_s["parts"],
                    zone="interior",
                    layer=3.0,
                    sub_order=1.5,
                    kind="furniture_multi",
                    facing="S",
                    group_label=f"{couch_2x1_s['group_name']} {couch_2x1_s['custom_name']}".strip(),
                )
            elif single_chair_e:
                grid.place_floor_item("Chair_0", 1, 2, single_chair_e["parts"], zone="interior", facing="E", group_label=single_chair_e["custom_name"])
            if single_chair_e:
                grid.place_floor_item("Accent_W", 0, 1, single_chair_e["parts"], zone="interior", facing="E", group_label=single_chair_e["custom_name"])

        # 4b. Resolução dinâmica de `props_tags` nas células livres (sem vazar tags externas/comerciais p/ interiores residenciais)
        tag_items = resolve_props_tags_sprites(
            combined_props_tags, sprites, palette, is_interior=is_interior_scene, family=family
        )
        prop_slots = (
            [(1, 3), (4, 2), (4, 3), (3, 4)]
            if is_kitchen_room
            else ([(0, 3), (3, 2), (2, 3), (3, 3)] if is_interior_scene else [(4, 2), (1, 4), (4, 3), (5, 1)])
        )
        used_prop_sprites = {p["sprite"] for p in grid.placements}
        slot_cursor = 0
        for t_item in tag_items:
            if t_item["sprite"] in used_prop_sprites:
                continue
            # Evita colocar lixeira/shelves duplicados quando o cômodo já tem bancada/armários dedicados
            if is_kitchen_room and t_item["tag"] in ("shelves", "dumpster"):
                continue
            while slot_cursor < len(prop_slots):
                px, py = prop_slots[slot_cursor]
                slot_cursor += 1
                if (px, py) in grid.floor_occupied:
                    continue
                if not has_walls:
                    grid.floor_occupied.add((px, py))
                    grid.placements.append({"name": f"TagProp_{t_item['tag']}_{px}_{py}", "sprite": t_item["sprite"], "gx": px, "gy": py, "layer": 3.0, "sub_order": 1.2, "depth_bias": 0.0, "kind": t_item["kind"]})
                    used_prop_sprites.add(t_item["sprite"])
                    break
                zone_use = "interior" if is_interior_scene else "exterior"
                if grid.place_floor_item(f"TagProp_{t_item['tag']}_{px}_{py}", px, py, [{"dx": 0, "dy": 0, "sprite": t_item["sprite"]}], zone=zone_use, kind=t_item["kind"]):
                    used_prop_sprites.add(t_item["sprite"])
                    break

        # 5. Vegetação e placa STOP somente em ruas/postos externos (nunca em frente a fachada limpa de casa!)
        if allow_exterior_decor and theme not in ("forest_woods", "vegetable_garden", "house_exterior", "city_street"):
            veg_0 = palette.get("veg_0") or ""
            veg_1 = palette.get("veg_1") or ""
            street_sign = palette.get("street_sign") or ""
            if veg_0:
                grid.place_floor_item("Veg_0", 4, 1, [{"dx": 0, "dy": 0, "sprite": veg_0}], zone="exterior", kind="vegetation")
            if veg_1:
                grid.place_floor_item("Veg_1", 1, 4, [{"dx": 0, "dy": 0, "sprite": veg_1}], zone="exterior", kind="vegetation")
            if street_sign and theme in ("street_exterior", "gas_station"):
                grid.place_floor_item("Street_Sign", 5, 3, [{"dx": 0, "dy": 0, "sprite": street_sign}], zone="exterior", kind="street")

        char_zone = "exterior" if is_exterior_scene else "interior"
        if is_exterior_scene and "window" in focal_cells_by_obj:
            wx, wy = focal_cells_by_obj["window"]
            cand = (wx, wy + 2) if (wx, wy + 2) not in grid.floor_occupied else (wx, wy + 1)
            character_cell = cand if (0 <= cand[0] < grid.width and 0 <= cand[1] < grid.height and cand not in grid.floor_occupied) else grid.find_free_cell(zone=char_zone)
        elif theme in ("forest_woods", "vegetable_garden"):
            character_cell = (3, 3) if (3, 3) not in grid.floor_occupied else grid.find_free_cell(zone="interior")
        elif is_kitchen_room:
            character_cell = (2, 2) if (2, 2) not in grid.floor_occupied else grid.find_free_cell(zone="interior")
        else:
            character_cell = grid.find_free_cell(zone=char_zone)

        # Validação obrigatória de integridade arquitetural (zero multi-tile órfão, porta livre + folha, zero loja em casa)
        raw_placements = _validate_layout_integrity(
            grid.placements,
            sprites,
            palette,
            is_interior=is_interior_scene,
            family=family,
            wall_style=str(env_cfg["wall_style"]),
        )
        occupied_set = set(grid.floor_occupied)
        grid_w, grid_h, interior_max = grid.width, grid.height, grid.interior_max

        rooms_cache[room_key] = {
            "placements": [dict(p) for p in raw_placements],
            "floor_occupied": [list(c) for c in sorted(occupied_set)],
            "focal_cells_by_obj": {k: list(v) for k, v in focal_cells_by_obj.items()},
            "default_focal_cell": list(default_focal_cell),
            "character_cell": list(character_cell),
            "grid_size": {"width": grid_w, "height": grid_h, "interior_max": interior_max},
        }

    # 6. Resolve âncora física obrigatória e efeitos (prioridade absoluta de `director`)
    if director:
        hazard_state = str(director.get("hazard_state") or "none").strip().lower()
        has_fire = hazard_state in {"sparks", "fire_small", "fire_spreading"}
        has_smoke = has_fire or hazard_state == "smoke_only"
        weather_val = str(director.get("weather") or "none").strip().lower()
        has_rain = (weather_val in {"rain_day", "rain_night"}) and is_exterior_scene
        time_of_day = str(director.get("time_of_day") or "night").strip().lower()
        lighting = str(director.get("lighting") or ("daylight" if is_exterior_scene and time_of_day == "day" else "warm_indoor")).strip().lower()
        camera_framing = str(director.get("camera_framing") or "medium_action").strip().lower()
        char_facing_mode = str(director.get("character_facing") or "camera_3_4").strip().lower()
        hand_item = str(director.get("hand_item") or "none").strip().lower()
        dir_focal = str(director.get("focal_object") or "none").strip().lower()
    else:
        has_fire = bool(elements["effects"]["fire"])
        has_smoke = has_fire
        hazard_state = "fire_small" if has_fire else "none"
        has_rain = bool(elements["effects"]["rain"]) and is_exterior_scene
        time_of_day = "day" if theme in ("vegetable_garden", "farm_barn") else "night"
        lighting = "fire_glow" if has_fire else ("night_street" if is_exterior_scene else "warm_indoor")
        camera_framing = "wide_establishing" if visit_num == 1 else "closeup_focal"
        char_facing_mode = "camera_3_4"
        hand_item = "none"
        dir_focal = "none"

    scene_objs = set(elements["objects"])
    fire_anchor_cell = default_focal_cell
    fire_anchor_type = "none"
    if has_fire or has_smoke:
        _focal_aliases = {"wall_wood": "wall"}
        norm_focal = _focal_aliases.get(dir_focal, dir_focal)
        matched_anchor_key = ""
        if norm_focal != "none" and norm_focal in focal_cells_by_obj:
            fire_anchor_cell = focal_cells_by_obj[norm_focal]
            matched_anchor_key = norm_focal
        if not matched_anchor_key:
            for pref_key in ("campfire", "microwave", "stove", "window", "counter", "crates", "wall"):
                if pref_key in scene_objs or (pref_key == "window" and "window" in elements["wall_features"]):
                    if pref_key in focal_cells_by_obj:
                        fire_anchor_cell = focal_cells_by_obj[pref_key]
                        matched_anchor_key = pref_key
                        break
        if not matched_anchor_key:
            for fallback_key in ("campfire", "microwave", "stove", "window", "counter", "crates", "wall"):
                if fallback_key in focal_cells_by_obj:
                    fire_anchor_cell = focal_cells_by_obj[fallback_key]
                    matched_anchor_key = fallback_key
                    break

        if not matched_anchor_key:
            has_fire = False
            has_smoke = False
            fire_anchor_type = "none"
        elif matched_anchor_key in ("microwave", "stove", "counter"):
            fire_anchor_type = "countertop"
        elif matched_anchor_key == "window":
            fire_anchor_type = "window"
        elif matched_anchor_key == "wall":
            fire_anchor_type = "wall"
        else:
            fire_anchor_type = "floor"

    fire_intensity = 1.0
    if has_fire:
        if hazard_state == "fire_spreading":
            fire_intensity = 1.45
        elif hazard_state == "sparks":
            fire_intensity = 0.85
        else:
            prev_count = int(fire_history.get(room_key, 0))
            fire_history[room_key] = prev_count + 1
            fire_intensity = round(min(1.6, 1.0 + prev_count * 0.25), 2)

    has_window = allow_window and ("window" in focal_cells_by_obj)
    window_cell = list(focal_cells_by_obj["window"]) if has_window else None
    if char_facing_mode == "window" and has_window:
        char_facing_deg = WINDOW_ACTION_FACING_DEG
    elif char_facing_mode == "focal_object":
        char_facing_deg = FOCAL_OBJECT_FACING_DEG
    else:
        char_facing_deg = DEFAULT_CHARACTER_FACING_DEG

    # 7. Zumbis estritamente fiéis ao roteiro, com espaçamento mínimo >= 2 do protagonista
    helper_grid = DioramaGrid(width=grid_w, height=grid_h, interior_max=interior_max)
    helper_grid.floor_occupied = set(occupied_set)
    char_zone = "exterior" if is_exterior_scene else "interior"
    zombie_count = _detect_zombie_count(sc)
    zombie_cells: List[Tuple[int, int]] = []
    used_cells = {character_cell}
    # Bloqueia vizinhança imediata do protagonista para zumbi não sobrepor atrás da cabeça
    cx0, cy0 = int(character_cell[0]), int(character_cell[1])
    blocked_near_char = {
        (gx_b, gy_b)
        for gx_b in range(grid_w)
        for gy_b in range(grid_h)
        if abs(gx_b - cx0) + abs(gy_b - cy0) < 2
    }
    alt_zone = "interior" if char_zone == "exterior" else "exterior"
    for z_idx in range(zombie_count):
        exclude_set = used_cells | blocked_near_char
        if walkable_list:
            z_candidates = [c for c in walkable_list if c not in exclude_set]
            if not z_candidates:
                z_candidates = [c for c in walkable_list if c not in used_cells]
            z_cell = z_candidates[z_idx % len(z_candidates)] if z_candidates else character_cell
        elif is_exterior_scene:
            pref_list = [(4, 3), (1, 4), (3, 4), (4, 4), (0, 3), (2, 4)]
            z_cell = next(
                (c for c in pref_list if 0 <= c[0] < grid_w and 0 <= c[1] < grid_h and c not in occupied_set and c not in exclude_set),
                helper_grid.find_free_cell(zone=char_zone, exclude=exclude_set),
            )
        else:
            pref_zone = char_zone if z_idx == 0 else alt_zone
            z_cell = helper_grid.find_free_cell(zone=pref_zone, exclude=exclude_set)
            if z_cell in used_cells:
                z_cell = helper_grid.find_free_cell(zone=alt_zone, exclude=used_cells)
        if z_cell not in used_cells:
            zombie_cells.append(z_cell)
            used_cells.add(z_cell)

    effects = {
        **elements["effects"],
        "fire": has_fire,
        "smoke": has_smoke,
        "rain": has_rain,
        "hazard_state": hazard_state,
        "fire_intensity": fire_intensity,
        "fire_anchor_type": fire_anchor_type,
        "focal_gx": int(fire_anchor_cell[0]),
        "focal_gy": int(fire_anchor_cell[1]),
    }

    # 8. Extrai seletivamente apenas os tiles posicionados (com cache em disco)
    unique_sprites = sorted({p["sprite"] for p in raw_placements if p.get("sprite")})
    extracted = extract_tiles_by_prefixes(
        tile_names=unique_sprites,
        game_dir=game_dir,
        cache_dir=cache_dir,
        index=idx,
    )
    tile_paths = extracted["tiles"]

    final_placements = []
    for pl in raw_placements:
        png_path = tile_paths.get(pl["sprite"], "")
        if not png_path:
            continue
        final_placements.append({**pl, "path": png_path})

    if director:
        camera_focus_cell, camera_zoom_mult = _camera_from_framing(
            camera_framing, fire_anchor_cell, is_exterior_scene
        )
        if theme == "safehouse_kitchen" and camera_framing == "wide_establishing":
            camera_zoom_mult = max(camera_zoom_mult, 1.14)
    else:
        camera_focus_cell = None
        camera_zoom_mult = 1.0
        if is_exterior_scene:
            camera_focus_cell = [2, 2]
            camera_zoom_mult = 1.04
        elif visit_num >= 2 or (theme == "safehouse_kitchen" and has_fire and elements["scene_mood"] == "tense"):
            camera_focus_cell = [int(fire_anchor_cell[0]), int(fire_anchor_cell[1])]
            camera_zoom_mult = 0.86

    layout_hash = _compute_layout_hash(
        theme,
        final_placements,
        effects,
        character_cell,
        zombie_cells,
        room_id=room_key,
        lighting=lighting,
        time_of_day=time_of_day,
        camera_framing=camera_framing,
    )

    return {
        "theme": theme,
        "room_id": room_key,
        "family": family,
        "prefab_source": prefab_source,
        "director_applied": bool(director),
        "is_interior": is_interior_scene,
        "visit_num": visit_num,
        "time_of_day": time_of_day,
        "lighting": lighting,
        "camera_framing": camera_framing,
        "hand_item": hand_item,
        "elements": elements,
        "effects": effects,
        "has_window": has_window,
        "window_cell": window_cell,
        "character_cell": list(character_cell),
        "character_facing_deg": char_facing_deg,
        "zombie_cells": [list(c) for c in zombie_cells],
        "zombie_count": len(zombie_cells),
        "camera_focus_cell": camera_focus_cell,
        "camera_zoom_mult": camera_zoom_mult,
        "layout_hash": layout_hash,
        "grid_size": {"width": grid_w, "height": grid_h, "interior_max": interior_max},
        "placements": final_placements,
        "tiles_used": unique_sprites,
        "extracted_count": extracted["extracted_count"],
        "cached_count": extracted["cached_count"],
        "total_tiles_indexed": idx.get("total_tiles", 0),
    }
