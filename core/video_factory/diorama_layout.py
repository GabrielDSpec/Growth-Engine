"""Motor espacial 100% offline para montagem coerente do Diorama 2.5D do Project Zomboid.

Usa os metadados reais de `newtiledefinitions.tiles.txt` armazenados em `pz_index.json`:
- Agrupamento e validação rigorosa de móveis multi-tile (`SpriteGridPos`):
  nunca posiciona uma peça isolada de um sofá 2×1, guarda-roupa ou cama.
- Regras físicas para objetos de parede (`MoveType == "WallObject"`):
  * `is_corner=True` -> exclusivo do canto `(0, 0)`
  * `attached == "N"` -> apenas parede Norte (`gy == 0`)
  * `attached == "W"` -> apenas parede Oeste (`gx == 0`)
  * Depth bias positivo para frente da parede evitando z-fighting.
- Orientação de fachada (`Facing = S` para parede Norte, `Facing = E` para parede Oeste).
- Grade de ocupação independente (`floor_occupied`, `wall_n_occupied`, `wall_w_occupied`).
- Seleção local de tema pela narrativa da cena (zero APIs externas).
"""

import re
import unicodedata
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from core.video_factory.pz_pack_reader import build_or_load_pz_index, extract_tiles_by_prefixes

_TILESET_PREFIX_RE = re.compile(r"^(?P<tileset>.+)_(?P<idx>\d+)$")


def _normalize_text(raw: str) -> str:
    txt = unicodedata.normalize("NFD", str(raw or "").lower())
    return "".join(ch for ch in txt if unicodedata.category(ch) != "Mn")


def _tileset_of(sprite_name: str) -> str:
    m = _TILESET_PREFIX_RE.match(sprite_name)
    return m.group("tileset") if m else sprite_name


def select_diorama_theme(scene: Optional[Dict[str, Any]] = None) -> str:
    """Seleciona localmente o tema do diorama com base no `environment` explícito ou texto da cena."""
    sc = scene or {}
    env_map = {
        "safehouse_living": "safehouse_living",
        "safehouse_kitchen": "safehouse_kitchen",
        "street_night": "street_exterior",
        "corridor_panic": "corridor_panic",
    }
    explicit_env = str(sc.get("environment") or "").strip().lower()
    if explicit_env in env_map:
        return env_map[explicit_env]
    text = _normalize_text(f"{sc.get('headline') or ''} {sc.get('subheadline') or ''} {sc.get('narration') or ''}")
    if any(k in text for k in ("cozinha", "fome", "comida", "agua", "geladeira", "fogao", "cozinhar", "alimento")):
        return "safehouse_kitchen"
    if any(k in text for k in ("corredor", "encurral", "armadilha")):
        return "corridor_panic"
    if any(k in text for k in ("rua", "avenida", "carro", "extern", "fuga", "horda")):
        return "street_exterior"
    return "safehouse_living"


def build_furniture_catalog(sprites: Dict[str, Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """Classifica tiles em baldes validados (objetos de parede, 1×1 e multi-tile completos)."""
    multi_groups: Dict[Tuple[str, str, str, str], Dict[Tuple[int, int], str]] = defaultdict(dict)

    wall_objects_corner: List[Dict[str, Any]] = []
    wall_objects_n: List[Dict[str, Any]] = []
    wall_objects_w: List[Dict[str, Any]] = []
    floor_single_s: List[Dict[str, Any]] = []
    floor_single_e: List[Dict[str, Any]] = []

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


def build_diorama_plan(
    scene: Optional[Dict[str, Any]] = None,
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
    index: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Gera o plano espacial validado (tema + placements + PNGs extraídos em cache)."""
    idx = index if index is not None else build_or_load_pz_index(game_dir=game_dir, cache_dir=cache_dir)
    sprites: Dict[str, Dict[str, Any]] = idx.get("sprites") or {}
    theme = select_diorama_theme(scene)
    catalog = build_furniture_catalog(sprites)

    grid = DioramaGrid(width=6, height=6, interior_max=3)

    # 1. Pisos (layer=0): interior 0..3 x 0..3 + calçada/rua externa
    floor_interior = _pick_sprite(
        sprites,
        ("floors_interior_tilesandwood_01_0", "floors_interior_tilesandwood_01_1"),
        "floors",
    )
    floor_street = _pick_sprite(
        sprites,
        ("blends_street_01_0", "blends_street_01_96"),
        "street",
    ) or floor_interior

    for gx in range(grid.width):
        for gy in range(grid.height):
            is_in = grid.is_interior(gx, gy)
            sp = floor_interior if is_in else floor_street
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

    # 2. Paredes em L (layer=2): canto (0,0), parede Norte (1..3, 0), parede Oeste (0, 1..3)
    wall_corner = _pick_sprite(
        sprites,
        ("walls_exterior_house_01_2", "walls_interior_house_01_2"),
        "walls",
        predicate=lambda m: int(m.get("w") or 0) >= 100 and int(m.get("h") or 0) >= 150,
    )
    wall_n = _pick_sprite(
        sprites,
        ("walls_exterior_house_01_1", "walls_interior_house_01_1"),
        "walls",
        predicate=lambda m: int(m.get("offX") or 0) >= 30 and int(m.get("w") or 0) < 100 and int(m.get("h") or 0) >= 150,
    )
    wall_w = _pick_sprite(
        sprites,
        ("walls_exterior_house_01_0", "walls_interior_house_01_0"),
        "walls",
        predicate=lambda m: int(m.get("offX") or 0) < 30 and int(m.get("w") or 0) < 100 and int(m.get("h") or 0) >= 150,
    )
    if wall_corner:
        grid.placements.append({"name": "Wall_Corner_0_0", "sprite": wall_corner, "gx": 0, "gy": 0, "layer": 2.0, "sub_order": 0.0, "depth_bias": 0.0, "kind": "wall"})
    for gx in range(1, grid.interior_max + 1):
        if wall_n:
            grid.placements.append({"name": f"Wall_N_{gx}_0", "sprite": wall_n, "gx": gx, "gy": 0, "layer": 2.0, "sub_order": 0.1, "depth_bias": 0.0, "kind": "wall"})
    for gy in range(1, grid.interior_max + 1):
        if wall_w:
            grid.placements.append({"name": f"Wall_W_0_{gy}", "sprite": wall_w, "gx": 0, "gy": gy, "layer": 2.0, "sub_order": 0.2, "depth_bias": 0.0, "kind": "wall"})

    # 3. Objetos de parede com validação estrita (attachedN -> gy=0, attachedW -> gx=0, Corner -> (0,0))
    # Depth bias positivo empurra o objeto ligeiramente à frente da parede (zero z-fighting)
    corner_shelf = _pick_catalog_item(
        catalog["wall_objects_corner"],
        lambda it: it["tileset"] == "furniture_shelving_01" and it["attached"] == "N",
    ) or (catalog["wall_objects_corner"][0] if catalog["wall_objects_corner"] else None)
    if corner_shelf:
        grid.place_wall_object(
            "WallShelf_Corner_0_0",
            corner_shelf["sprite"],
            0,
            0,
            attached=corner_shelf["attached"],
            is_corner=True,
            layer=2.6,
            sub_order=1.0,
            depth_bias=0.04,
        )

    shelf_n = _pick_catalog_item(
        catalog["wall_objects_n"],
        lambda it: it["tileset"] == "furniture_shelving_01",
    ) or (catalog["wall_objects_n"][0] if catalog["wall_objects_n"] else None)
    if shelf_n:
        grid.place_wall_object(
            "WallShelf_N_2_0",
            shelf_n["sprite"],
            2,
            0,
            attached="N",
            is_corner=False,
            layer=2.6,
            sub_order=1.1,
            depth_bias=0.04,
        )

    shelf_w = _pick_catalog_item(
        catalog["wall_objects_w"],
        lambda it: it["tileset"] == "furniture_shelving_01",
    ) or (catalog["wall_objects_w"][0] if catalog["wall_objects_w"] else None)
    if shelf_w:
        grid.place_wall_object(
            "WallShelf_W_0_2",
            shelf_w["sprite"],
            0,
            2,
            attached="W",
            is_corner=False,
            layer=2.6,
            sub_order=1.2,
            depth_bias=0.04,
        )

    # 4. Móveis de chão completos e voltados para dentro da sala (layer=3.0)
    fridge_s = _pick_catalog_item(
        catalog["floor_single_s"],
        lambda it: "container:fridge" in it["room_tags"] and it["tileset"] == "appliances_refrigeration_01",
    ) or _pick_catalog_item(catalog["floor_single_s"], lambda it: "container:fridge" in it["room_tags"])

    stove_s = _pick_catalog_item(
        catalog["floor_single_s"],
        lambda it: "container:stove" in it["room_tags"] and it["tileset"] == "appliances_cooking_01",
    ) or _pick_catalog_item(catalog["floor_single_s"], lambda it: "container:stove" in it["room_tags"])

    couch_2x1_s = _pick_catalog_item(
        catalog["floor_multi_s"],
        lambda it: it["custom_name"].lower() == "couch" and it.get("width") == 2 and it.get("height") == 1,
    ) or _pick_catalog_item(
        catalog["floor_multi_s"],
        lambda it: "livingRoom" in it["room_tags"] and it.get("width") == 2 and it.get("height") == 1,
    )

    single_chair_e = _pick_catalog_item(
        catalog["floor_single_e"],
        lambda it: it["category"] == "furniture" and "chair" in it["custom_name"].lower(),
    ) or _pick_catalog_item(catalog["floor_single_e"], lambda it: it["category"] == "furniture")

    if theme == "safehouse_kitchen":
        if fridge_s:
            grid.place_floor_item("Fridge_0", 1, 0, fridge_s["parts"], zone="interior", facing="S", group_label=fridge_s["custom_name"])
        if stove_s:
            grid.place_floor_item("Stove_0", 2, 0, stove_s["parts"], zone="interior", facing="S", group_label=stove_s["custom_name"])
        if single_chair_e:
            grid.place_floor_item("SideItem_0", 0, 2, single_chair_e["parts"], zone="interior", facing="E", group_label=single_chair_e["custom_name"])
    elif theme == "corridor_panic":
        # Corredor enxuto de tensão com saída livre no centro e apenas um obstáculo lateral
        if single_chair_e:
            grid.place_floor_item("Barricade_W", 0, 1, single_chair_e["parts"], zone="interior", facing="E", group_label=single_chair_e["custom_name"])
        if fridge_s:
            grid.place_floor_item("EndBlock_N", 3, 0, fridge_s["parts"], zone="interior", facing="S", group_label=fridge_s["custom_name"])
    else:
        # safehouse_living (ou fallback para street_exterior)
        if fridge_s:
            grid.place_floor_item("Fridge_0", 3, 0, fridge_s["parts"], zone="interior", facing="S", group_label=fridge_s["custom_name"])
        if couch_2x1_s:
            # Sofá 2×1 COMPLETO posicionado inteiro em (1, 2) + (2, 2), voltado para a câmera (Facing=S)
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
        if single_chair_e and theme == "safehouse_living":
            grid.place_floor_item("Accent_W", 0, 1, single_chair_e["parts"], zone="interior", facing="E", group_label=single_chair_e["custom_name"])

    # 5. Área externa restrita à calçada/rua (gx >= 4 ou gy >= 4)
    veg_0 = _pick_sprite(sprites, ("vegetation_ornamental_01_0",), "vegetation")
    veg_1 = _pick_sprite(sprites, ("vegetation_ornamental_01_1",), "vegetation")
    street_sign = _pick_sprite(sprites, ("street_decoration_01_0",), "street")
    if veg_0:
        grid.place_floor_item("Veg_0", 4, 1, [{"dx": 0, "dy": 0, "sprite": veg_0}], zone="exterior", kind="vegetation")
    if veg_1:
        grid.place_floor_item("Veg_1", 1, 4, [{"dx": 0, "dy": 0, "sprite": veg_1}], zone="exterior", kind="vegetation")
    if street_sign:
        grid.place_floor_item("Street_Sign", 5, 3, [{"dx": 0, "dy": 0, "sprite": street_sign}], zone="exterior", kind="street")

    # 6. Extrai seletivamente apenas os tiles efetivamente posicionados (com cache em disco)
    unique_sprites = sorted({p["sprite"] for p in grid.placements if p.get("sprite")})
    extracted = extract_tiles_by_prefixes(
        tile_names=unique_sprites,
        game_dir=game_dir,
        cache_dir=cache_dir,
        index=idx,
    )
    tile_paths = extracted["tiles"]

    final_placements = []
    for pl in grid.placements:
        png_path = tile_paths.get(pl["sprite"], "")
        if not png_path:
            continue
        final_placements.append({**pl, "path": png_path})

    return {
        "theme": theme,
        "grid_size": {"width": grid.width, "height": grid.height, "interior_max": grid.interior_max},
        "placements": final_placements,
        "tiles_used": unique_sprites,
        "extracted_count": extracted["extracted_count"],
        "cached_count": extracted["cached_count"],
        "total_tiles_indexed": idx.get("total_tiles", 0),
    }
