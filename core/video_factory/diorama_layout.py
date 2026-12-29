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


_INTERIOR_THEMES: Set[str] = {
    "safehouse_kitchen",
    "safehouse_living",
    "safehouse_bedroom",
    "corridor_interior",
    "corridor_panic",
}
DEFAULT_CHARACTER_FACING_DEG = -125.0
WINDOW_ACTION_FACING_DEG = -20.0


def _resolve_scene_theme_explicit(scene: Optional[Dict[str, Any]] = None) -> Tuple[str, bool]:
    """Retorna `(tema, eh_explicito_no_texto)` para detectar transições reais de cômodo."""
    sc = scene or {}
    env_map = {
        "safehouse_living": "safehouse_living",
        "safehouse_kitchen": "safehouse_kitchen",
        "safehouse_bedroom": "safehouse_bedroom",
        "street_night": "street_exterior",
        "street_exterior": "street_exterior",
        "corridor_panic": "corridor_interior",
        "corridor_interior": "corridor_interior",
    }
    text = _normalize_text(f"{sc.get('headline') or ''} {sc.get('subheadline') or ''} {sc.get('narration') or ''} {sc.get('broll_tag') or ''}")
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
        if meta.get("category") != category:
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


def _build_building_palette(sprites: Dict[str, Dict[str, Any]]) -> Dict[str, str]:
    """Fixa uma única família arquitetural (paredes, pisos, portas e janelas) para o vídeo inteiro."""
    return {
        "floor_wood": _pick_sprite(sprites, ("floors_interior_tilesandwood_01_0", "floors_interior_tilesandwood_01_2"), "floors"),
        "floor_kitchen": _pick_sprite(sprites, ("floors_interior_tilesandwood_01_1", "floors_interior_tilesandwood_01_32", "floors_interior_tilesandwood_01_0"), "floors"),
        "floor_street": _pick_sprite(sprites, ("blends_street_01_0", "blends_street_01_96"), "street"),
        "floor_sidewalk": _pick_sprite(sprites, ("floors_exterior_street_01_16", "floors_exterior_street_01_0", "blends_street_01_48"), "street"),
        "wall_corner": _pick_sprite(sprites, ("walls_exterior_house_01_2", "walls_interior_house_01_2"), "walls", predicate=lambda m: int(m.get("w") or 0) >= 100 and int(m.get("h") or 0) >= 150),
        "wall_n": _pick_sprite(sprites, ("walls_exterior_house_01_1", "walls_interior_house_01_1"), "walls", predicate=lambda m: int(m.get("offX") or 0) >= 30 and int(m.get("w") or 0) < 100 and int(m.get("h") or 0) >= 150),
        "wall_w": _pick_sprite(sprites, ("walls_exterior_house_01_0", "walls_interior_house_01_0"), "walls", predicate=lambda m: int(m.get("offX") or 0) < 30 and int(m.get("w") or 0) < 100 and int(m.get("h") or 0) >= 150),
        "wall_window_n": _pick_sprite(sprites, ("walls_exterior_house_01_9", "walls_interior_house_01_9"), "walls"),
        "window_overlay_n": _pick_sprite(sprites, ("fixtures_windows_01_1", "fixtures_windows_01_11"), "other"),
        "wall_door_w": _pick_sprite(sprites, ("walls_exterior_house_01_10", "walls_interior_house_01_10"), "walls"),
        "wall_door_n": _pick_sprite(sprites, ("walls_exterior_house_01_11", "walls_interior_house_01_11"), "walls"),
        "veg_0": _pick_sprite(sprites, ("vegetation_ornamental_01_0",), "vegetation"),
        "veg_1": _pick_sprite(sprites, ("vegetation_ornamental_01_1",), "vegetation"),
        "street_sign": _pick_sprite(sprites, ("street_decoration_01_0",), "street"),
    }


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
        # Prioriza o cômodo mais citado explicitamente
        best = max(counts.items(), key=lambda kv: (kv[1], kv[0] == first_explicit))[0]
        return best
    if counts:
        return max(counts.items(), key=lambda kv: kv[1])[0]
    return "safehouse_living"


def build_video_director_bible(
    scenes: Sequence[Dict[str, Any]],
    index: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Cria a Bíblia de Direção (`VideoDirectorBible`) persistente para o vídeo inteiro.

    Garante:
    - Paleta arquitetural única (`building_palette`) entre interior e fachada externa;
    - Continuidade de cômodo entre cenas intermediárias da mesma ação (evita teleporte
      cozinha -> corredor com geladeira -> sala com sofá -> rua);
    - União dos objetos/paredes por cômodo para que a planta nasça completa desde a 1ª visita;
    - Memória de evolução de fogo (`fire_history`).
    """
    sprites = (index or {}).get("sprites") or {}
    scene_list = [sc if isinstance(sc, dict) else {} for sc in (scenes or ())]
    raw_themes = [_resolve_scene_theme_explicit(sc) for sc in scene_list]
    primary_interior = _pick_primary_interior_theme(raw_themes)

    resolved_scene_themes: List[str] = []
    for raw_t, is_exp in raw_themes:
        if raw_t == "street_exterior":
            resolved_scene_themes.append("street_exterior")
        elif is_exp:
            resolved_scene_themes.append(raw_t)
        else:
            # Cena interna sem cômodo explícito distinto herda o cômodo protagonista do vídeo
            resolved_scene_themes.append(primary_interior)

    env_objects: Dict[str, Set[str]] = defaultdict(set)
    env_wall_features: Dict[str, Set[str]] = defaultdict(set)
    for sc, r_theme in zip(scene_list, resolved_scene_themes):
        el = extract_scene_elements(sc)
        env_objects[r_theme].update(el["objects"])
        env_wall_features[r_theme].update(el["wall_features"])

    protagonist_archetype = "survivor_default"
    try:
        from core.video_factory.pz_anim_catalog import resolve_pz_archetype

        protagonist_archetype = str(resolve_pz_archetype(scene_list, role="survivor").get("id") or "survivor_default")
    except Exception:
        pass
    return {
        "bible_version": "1.0",
        "primary_interior_theme": primary_interior,
        "scene_themes": resolved_scene_themes,
        "building_palette": _build_building_palette(sprites),
        "env_objects": {k: sorted(v) for k, v in env_objects.items()},
        "env_wall_features": {k: sorted(v) for k, v in env_wall_features.items()},
        "rooms_cache": {},
        "room_visits": {},
        "fire_history": {},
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
) -> str:
    payload = {
        "theme": theme,
        "placements": [
            (p.get("name"), p.get("sprite"), p.get("gx"), p.get("gy"), p.get("layer"), p.get("depth_bias"))
            for p in placements
        ],
        "effects": effects,
        "character_cell": list(character_cell),
        "zombie_cells": [list(c) for c in zombie_cells],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def build_diorama_plan(
    scene: Optional[Dict[str, Any]] = None,
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
    index: Optional[Dict[str, Any]] = None,
    world_state: Optional[Dict[str, Any]] = None,
    scene_index: int = 0,
) -> Dict[str, Any]:
    """Gera plano espacial dinâmico com continuidade de mundo (`world_state`) entre cenas do mesmo vídeo."""
    idx = index if index is not None else build_or_load_pz_index(game_dir=game_dir, cache_dir=cache_dir)
    sprites: Dict[str, Dict[str, Any]] = idx.get("sprites") or {}
    theme = select_diorama_theme(scene)
    elements = extract_scene_elements(scene)
    state = world_state if world_state is not None else build_video_director_bible([scene or {}], index=idx)
    scene_themes_list = state.get("scene_themes") or []
    if isinstance(scene_themes_list, list) and 0 <= scene_index < len(scene_themes_list):
        theme = str(scene_themes_list[scene_index] or select_diorama_theme(scene))
    else:
        theme = select_diorama_theme(scene)
    if theme == "corridor_panic":
        theme = "corridor_interior"
    palette = state.get("building_palette") or _build_building_palette(sprites)
    rooms_cache: Dict[str, Dict[str, Any]] = state.setdefault("rooms_cache", {})
    room_visits: Dict[str, int] = state.setdefault("room_visits", {})
    fire_history: Dict[str, int] = state.setdefault("fire_history", {})

    visit_num = int(room_visits.get(theme, 0)) + 1
    room_visits[theme] = visit_num

    # Elementos persistentes do ambiente (união de todas as cenas naquele cômodo)
    wanted_objs = set(elements["objects"]) | set((state.get("env_objects") or {}).get(theme) or ())
    wall_feats = set(elements["wall_features"]) | set((state.get("env_wall_features") or {}).get(theme) or ())
    is_exterior_scene = theme == "street_exterior"
    is_interior_scene = not is_exterior_scene

    cached_room = rooms_cache.get(theme)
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
    else:
        catalog = build_furniture_catalog(sprites)
        grid = DioramaGrid(width=6, height=6, interior_max=3)

        # 1. Pisos (layer=0): interior puro só renderiza células internas (corte diorama limpo)
        floor_wood = palette.get("floor_wood") or ""
        floor_kitchen = palette.get("floor_kitchen") or floor_wood
        floor_street = palette.get("floor_street") or floor_wood
        floor_sidewalk = palette.get("floor_sidewalk") or floor_street
        floor_interior = floor_kitchen if theme == "safehouse_kitchen" else floor_wood

        for gx in range(grid.width):
            for gy in range(grid.height):
                if is_exterior_scene:
                    sp = floor_sidewalk if (gy <= 1 or gx == 0) else floor_street
                else:
                    if not grid.is_interior(gx, gy):
                        continue
                    sp = floor_interior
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

        # 2. Paredes em L (layer=2) — mesma família de paredes da casa no vídeo inteiro
        wall_corner = palette.get("wall_corner") or ""
        wall_n = palette.get("wall_n") or ""
        wall_w = palette.get("wall_w") or ""
        wall_window_n = palette.get("wall_window_n") or ""
        window_overlay_n = palette.get("window_overlay_n") or ""
        wall_door_w = palette.get("wall_door_w") or ""
        wall_door_n = palette.get("wall_door_n") or ""
        focal_cells_by_obj = {}

        if is_exterior_scene:
            if wall_corner:
                grid.placements.append({"name": "Facade_Corner_0_0", "sprite": wall_corner, "gx": 0, "gy": 0, "layer": 2.0, "sub_order": 0.0, "depth_bias": 0.0, "kind": "wall"})
            for gx in range(1, 5):
                if "window" in wall_feats and gx == 2 and wall_window_n:
                    grid.placements.append({"name": f"Facade_Window_N_{gx}_0", "sprite": wall_window_n, "gx": gx, "gy": 0, "layer": 2.0, "sub_order": 0.1, "depth_bias": 0.0, "kind": "wall_window"})
                    if window_overlay_n:
                        grid.placements.append({"name": f"Window_Frame_N_{gx}_0", "sprite": window_overlay_n, "gx": gx, "gy": 0, "layer": 2.3, "sub_order": 0.15, "depth_bias": 0.02, "kind": "window_overlay"})
                    focal_cells_by_obj["window"] = (gx, 0)
                elif wall_n:
                    grid.placements.append({"name": f"Facade_N_{gx}_0", "sprite": wall_n, "gx": gx, "gy": 0, "layer": 2.0, "sub_order": 0.1, "depth_bias": 0.0, "kind": "wall"})
        else:
            if wall_corner:
                grid.placements.append({"name": "Wall_Corner_0_0", "sprite": wall_corner, "gx": 0, "gy": 0, "layer": 2.0, "sub_order": 0.0, "depth_bias": 0.0, "kind": "wall"})
            for gx in range(1, grid.interior_max + 1):
                if "window" in wall_feats and gx == 2 and wall_window_n:
                    grid.placements.append({"name": f"Wall_Window_N_{gx}_0", "sprite": wall_window_n, "gx": gx, "gy": 0, "layer": 2.0, "sub_order": 0.1, "depth_bias": 0.0, "kind": "wall_window"})
                    if window_overlay_n:
                        grid.placements.append({"name": f"Window_Frame_N_{gx}_0", "sprite": window_overlay_n, "gx": gx, "gy": 0, "layer": 2.3, "sub_order": 0.15, "depth_bias": 0.02, "kind": "window_overlay"})
                    focal_cells_by_obj["window"] = (gx, 0)
                elif "door" in wall_feats and gx == 3 and wall_door_n and "window" in wall_feats:
                    grid.placements.append({"name": f"Wall_Door_N_{gx}_0", "sprite": wall_door_n, "gx": gx, "gy": 0, "layer": 2.0, "sub_order": 0.1, "depth_bias": 0.0, "kind": "wall_door"})
                elif wall_n:
                    grid.placements.append({"name": f"Wall_N_{gx}_0", "sprite": wall_n, "gx": gx, "gy": 0, "layer": 2.0, "sub_order": 0.1, "depth_bias": 0.0, "kind": "wall"})
                    focal_cells_by_obj.setdefault("wall", (gx, 0))
            for gy in range(1, grid.interior_max + 1):
                if "door" in wall_feats and gy == 2 and wall_door_w:
                    grid.placements.append({"name": f"Wall_Door_W_0_{gy}", "sprite": wall_door_w, "gx": 0, "gy": gy, "layer": 2.0, "sub_order": 0.2, "depth_bias": 0.0, "kind": "wall_door"})
                elif wall_w:
                    grid.placements.append({"name": f"Wall_W_0_{gy}", "sprite": wall_w, "gx": 0, "gy": gy, "layer": 2.0, "sub_order": 0.2, "depth_bias": 0.0, "kind": "wall"})

        # 3. Objetos de parede coerentes (apenas em interiores)
        if is_interior_scene and ("cabinet" in wanted_objs or theme == "safehouse_living"):
            corner_shelf = _pick_catalog_item(
                catalog["wall_objects_corner"],
                lambda it: it["tileset"] == "furniture_shelving_01" and it["attached"] == "N",
            ) or (catalog["wall_objects_corner"][0] if catalog["wall_objects_corner"] else None)
            if corner_shelf:
                grid.place_wall_object("WallShelf_Corner_0_0", corner_shelf["sprite"], 0, 0, attached=corner_shelf["attached"], is_corner=True, layer=2.6, sub_order=1.0, depth_bias=0.04)

        if is_interior_scene and "window" not in wall_feats and ("cabinet" in wanted_objs or theme == "safehouse_living"):
            shelf_n = _pick_catalog_item(catalog["wall_objects_n"], lambda it: it["tileset"] == "furniture_shelving_01") or (
                catalog["wall_objects_n"][0] if catalog["wall_objects_n"] else None
            )
            if shelf_n:
                grid.place_wall_object("WallShelf_N_2_0", shelf_n["sprite"], 2, 0, attached="N", is_corner=False, layer=2.6, sub_order=1.1, depth_bias=0.04)

        if is_interior_scene and "door" not in wall_feats and ("cabinet" in wanted_objs or theme == "safehouse_living"):
            shelf_w = _pick_catalog_item(catalog["wall_objects_w"], lambda it: it["tileset"] == "furniture_shelving_01") or (
                catalog["wall_objects_w"][0] if catalog["wall_objects_w"] else None
            )
            if shelf_w:
                grid.place_wall_object("WallShelf_W_0_2", shelf_w["sprite"], 0, 2, attached="W", is_corner=False, layer=2.6, sub_order=1.2, depth_bias=0.04)

        # 4. Catálogo de móveis reais persistentes (whitelist estrita por cômodo)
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

        default_focal_cell = (1, 0)

        if is_exterior_scene:
            default_focal_cell = focal_cells_by_obj.get("window") or (2, 0)
        elif theme == "safehouse_kitchen":
            if counter_s:
                grid.place_floor_item("Counter_Kitchen_1_0", 1, 0, counter_s["parts"], zone="interior", facing="S", kind="counter", group_label="Counter")
                focal_cells_by_obj["counter"] = (1, 0)
                default_focal_cell = (1, 0)
                if "microwave" in wanted_objs and microwave_s:
                    grid.place_countertop_item("Microwave_0", microwave_s["sprite"], 1, 0, layer=3.6, sub_order=2.0, depth_bias=0.06, facing="S", group_label="Microwave")
                    focal_cells_by_obj["microwave"] = (1, 0)
            elif "microwave" in wanted_objs and microwave_s:
                grid.place_floor_item("Microwave_0", 1, 0, microwave_s["parts"], zone="interior", facing="S", kind="appliance", group_label="Microwave")
                focal_cells_by_obj["microwave"] = (1, 0)
                default_focal_cell = (1, 0)
            if stove_s:
                if grid.place_floor_item("Stove_0", 2, 0, stove_s["parts"], zone="interior", facing="S", kind="appliance", group_label=stove_s["custom_name"]):
                    focal_cells_by_obj["stove"] = (2, 0)
                    if "microwave" not in focal_cells_by_obj:
                        default_focal_cell = (2, 0)
            if fridge_s:
                if grid.place_floor_item("Fridge_0", 3, 0, fridge_s["parts"], zone="interior", facing="S", kind="appliance", group_label=fridge_s["custom_name"]):
                    focal_cells_by_obj["fridge"] = (3, 0)
            if single_chair_e and "door" not in wall_feats:
                grid.place_floor_item("SideItem_0", 0, 2, single_chair_e["parts"], zone="interior", facing="E", group_label=single_chair_e["custom_name"])
        elif theme == "corridor_interior":
            # Whitelist estrita de corredor: ZERO geladeira, ZERO fogão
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
            # safehouse_living: whitelist de sala (ZERO geladeira/fogão)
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

        # 5. Vegetação e placa STOP EXCLUSIVAMENTE em cenas externas
        if is_exterior_scene:
            veg_0 = palette.get("veg_0") or ""
            veg_1 = palette.get("veg_1") or ""
            street_sign = palette.get("street_sign") or ""
            if veg_0:
                grid.place_floor_item("Veg_0", 4, 1, [{"dx": 0, "dy": 0, "sprite": veg_0}], zone="exterior", kind="vegetation")
            if veg_1:
                grid.place_floor_item("Veg_1", 1, 4, [{"dx": 0, "dy": 0, "sprite": veg_1}], zone="exterior", kind="vegetation")
            if street_sign:
                grid.place_floor_item("Street_Sign", 5, 3, [{"dx": 0, "dy": 0, "sprite": street_sign}], zone="exterior", kind="street")

        char_zone = "exterior" if is_exterior_scene else "interior"
        if is_exterior_scene and "window" in focal_cells_by_obj:
            wx, wy = focal_cells_by_obj["window"]
            cand = (wx, wy + 1)
            character_cell = cand if (grid.is_interior(*cand) or grid.is_exterior(*cand)) and cand not in grid.floor_occupied else grid.find_free_cell(zone=char_zone)
        else:
            character_cell = grid.find_free_cell(zone=char_zone)
        raw_placements = [dict(p) for p in grid.placements]
        occupied_set = set(grid.floor_occupied)
        grid_w, grid_h, interior_max = grid.width, grid.height, grid.interior_max

        rooms_cache[theme] = {
            "placements": [dict(p) for p in raw_placements],
            "floor_occupied": [list(c) for c in sorted(occupied_set)],
            "focal_cells_by_obj": {k: list(v) for k, v in focal_cells_by_obj.items()},
            "default_focal_cell": list(default_focal_cell),
            "character_cell": list(character_cell),
            "grid_size": {"width": grid_w, "height": grid_h, "interior_max": interior_max},
        }

    # 6. Resolve âncora física obrigatória e evolução real do fogo (zero fogo flutuando!)
    scene_objs = set(elements["objects"])
    has_fire = bool(elements["effects"]["fire"])
    fire_anchor_cell = default_focal_cell
    fire_anchor_type = "none"
    if has_fire:
        matched_anchor_key = ""
        for pref_key in ("microwave", "stove", "window", "counter", "wall"):
            if pref_key in scene_objs or (pref_key == "window" and "window" in elements["wall_features"]):
                if pref_key in focal_cells_by_obj:
                    fire_anchor_cell = focal_cells_by_obj[pref_key]
                    matched_anchor_key = pref_key
                    break
        if not matched_anchor_key:
            for fallback_key in ("microwave", "stove", "window", "counter", "wall"):
                if fallback_key in focal_cells_by_obj:
                    fire_anchor_cell = focal_cells_by_obj[fallback_key]
                    matched_anchor_key = fallback_key
                    break

        if not matched_anchor_key:
            # Sem alvo físico real na planta -> proíbe fogo flutuando!
            has_fire = False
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
        prev_count = int(fire_history.get(theme, 0))
        fire_history[theme] = prev_count + 1
        fire_intensity = round(min(1.6, 1.0 + prev_count * 0.25), 2)

    has_window = "window" in focal_cells_by_obj
    window_cell = list(focal_cells_by_obj["window"]) if has_window else None
    char_facing_deg = DEFAULT_CHARACTER_FACING_DEG
    if has_window and is_exterior_scene:
        char_facing_deg = DEFAULT_CHARACTER_FACING_DEG

    # 7. Zumbis estritamente fiéis ao roteiro (zero zumbi fantasma em pânico/fogo/fuga)
    helper_grid = DioramaGrid(width=grid_w, height=grid_h, interior_max=interior_max)
    helper_grid.floor_occupied = set(occupied_set)
    char_zone = "exterior" if is_exterior_scene else "interior"
    zombie_count = _detect_zombie_count(scene)
    zombie_cells: List[Tuple[int, int]] = []
    used_cells = {character_cell}
    alt_zone = "interior" if char_zone == "exterior" else "exterior"
    for z_idx in range(zombie_count):
        pref_zone = char_zone if z_idx == 0 else alt_zone
        z_cell = helper_grid.find_free_cell(zone=pref_zone, exclude=used_cells)
        if z_cell in used_cells:
            z_cell = helper_grid.find_free_cell(zone=alt_zone, exclude=used_cells)
        if z_cell not in used_cells:
            zombie_cells.append(z_cell)
            used_cells.add(z_cell)

    effects = {
        **elements["effects"],
        "fire": has_fire,
        "smoke": has_fire,
        "rain": bool(elements["effects"]["rain"]) and is_exterior_scene,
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

    # Varia apenas enquadramento da câmera em visitas repetidas ao mesmo ambiente (mantendo móveis idênticos!)
    camera_focus_cell = None
    camera_zoom_mult = 1.0
    if is_exterior_scene:
        camera_focus_cell = [2, 2]
        camera_zoom_mult = 1.04
    elif visit_num >= 2 or (theme == "safehouse_kitchen" and has_fire and elements["scene_mood"] == "tense"):
        camera_focus_cell = [int(fire_anchor_cell[0]), int(fire_anchor_cell[1])]
        camera_zoom_mult = 0.86

    layout_hash = _compute_layout_hash(theme, final_placements, effects, character_cell, zombie_cells)

    return {
        "theme": theme,
        "is_interior": is_interior_scene,
        "visit_num": visit_num,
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
