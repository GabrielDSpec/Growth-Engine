"""Grade de navegação (NavGrid) com paredes nas bordas de tile e BFS/flood-fill para Project Zomboid.

No Project Zomboid, paredes, portas e janelas ficam nas **arestas** (bordas N/W) entre dois tiles,
e não ocupando o centro do tile:
- borda `W` de `(x, y)` separa `(x, y)` de `(x - 1, y)` (logo é a borda `E` de `(x - 1, y)`);
- borda `N` de `(x, y)` separa `(x, y)` de `(x, y - 1)` (logo é a borda `S` de `(x, y - 1)`).

Módulo 100% Python puro (sem `bpy`), reutilizável pelo extrator de regiões, layout e testes.
"""

from __future__ import annotations

import hashlib
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

_FLOOR_PREFIXES = (
    "floors_interior_",
    "floors_exterior_",
    "blends_natural_",
    "blends_street_",
)
_STREET_FLOOR_PREFIXES = ("blends_street_", "floors_exterior_street_")
_WALL_EDGE_PREFIXES = ("walls_", "fixtures_doors_frames_", "fencing_")
_WALL_IGNORE_PREFIXES = (
    "walls_interior_detailing_",
    "walls_decoration_",
    "walls_detailing_",
)
_WATER_FLOOR_PREFIXES = ("blends_natural_02_", "floors_exterior_water_")

# Precedência por aresta: uma folha de porta ou janela transforma a parede sólida em passagem
_EDGE_PRIORITY = {
    "none": 0,
    "wall": 1,
    "window": 2,
    "door": 3,
}

_DIRS_4 = (
    (0, -1, "wall_n"),
    (-1, 0, "wall_w"),
    (0, 1, "wall_s"),
    (1, 0, "wall_e"),
)


def _sprite_def(meta: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not isinstance(meta, dict):
        return {}
    sdef = meta.get("def")
    return sdef if isinstance(sdef, dict) else {}


def _is_water_sprite(sprite: str, meta: Optional[Dict[str, Any]]) -> bool:
    sp = sprite.lower()
    if sp.startswith(_WATER_FLOOR_PREFIXES):
        return True
    sdef = _sprite_def(meta)
    gname = str(sdef.get("group_name") or "").lower()
    cname = str(sdef.get("custom_name") or "").lower()
    return "water" in gname or "water" in cname


def _edge_kind_for_sprite(sprite: str, meta: Optional[Dict[str, Any]]) -> str:
    sp = sprite.lower()
    sdef = _sprite_def(meta)
    if sp.startswith("fixtures_windows_") or str(sdef.get("move_type") or "") == "Window":
        return "window"
    if sp.startswith("fixtures_doors_") and not sp.startswith("fixtures_doors_frames_"):
        return "door"
    if sp.startswith(_WALL_IGNORE_PREFIXES):
        return "none"
    if sp.startswith(_WALL_EDGE_PREFIXES):
        return "wall"
    return "none"


def classify_wall_edges(sprite: str, meta: Optional[Dict[str, Any]] = None) -> Set[str]:
    """Classifica em quais bordas (`{"W"}`, `{"N"}`, `{"W","N"}` ou vazio) um sprite de aresta atua.

    Paredes no `pz_index.json` frequentemente não têm `def`; usamos a geometria 2× (`w`, `offX`):
    - pilar (`w <= 12`) -> conjunto vazio;
    - canto NW (`w >= 110`) -> `{"W", "N"}`;
    - `offX >= 35` -> `{"N"}`;
    - caso contrário -> `{"W"}`.
    Para portas e janelas, priorizamos `def.attached` (`"W"` ou `"N"`).
    """
    sp = str(sprite or "").lower()
    if not sp:
        return set()
    kind = _edge_kind_for_sprite(sp, meta)
    if kind == "none":
        return set()

    sdef = _sprite_def(meta)
    if kind in ("door", "window"):
        att = str(sdef.get("attached") or sdef.get("facing") or "").strip().upper()
        if att in ("W", "N"):
            return {att}
        # Fallback geométrico caso `attached` não esteja presente no índice sintético/real
        if isinstance(meta, dict) and meta.get("w") is not None:
            w = int(meta.get("w") or 0)
            off_x = int(meta.get("offX") or 0)
            if w >= 110:
                return {"W", "N"}
            if off_x >= 35:
                return {"N"}
            return {"W"}
        return set()

    # Paredes, batentes de porta e cercas
    if not isinstance(meta, dict):
        return set()
    w = int(meta.get("w") or 0)
    off_x = int(meta.get("offX") or 0)
    if w <= 0:
        return set()
    if w <= 12:
        return set()
    if w >= 110:
        return {"W", "N"}
    if off_x >= 35:
        return {"N"}
    return {"W"}


def _set_edge(edges: Dict[str, str], key: str, kind: str) -> None:
    cur = edges.get(key, "none")
    if _EDGE_PRIORITY.get(kind, 0) > _EDGE_PRIORITY.get(cur, 0):
        edges[key] = kind


def _is_blocking_object(sprite: str, sdef: Dict[str, Any]) -> bool:
    """Replica a classificação de bloqueio físico de piso sem criar import circular."""
    from core.video_factory.pz_map_prefabs import _classify_sprite_layer

    _layer, _sub, _bias, _kind, is_blocking = _classify_sprite_layer(
        sprite,
        sdef,
        stack_idx=0,
        is_surround=False,
        has_counter_below=False,
    )
    if is_blocking:
        return True
    sp = sprite.lower()
    if sp.startswith("vehicles_") or "vehicle" in str(sdef.get("custom_name") or "").lower():
        return True
    return False


@dataclass
class NavGrid:
    """Grade de navegação 2D com bordas de parede, zonas, cômodos e BFS."""

    width: int
    height: int
    cells: Dict[Tuple[int, int], Dict[str, Any]] = field(default_factory=dict)

    def in_bounds(self, cell: Tuple[int, int]) -> bool:
        x, y = int(cell[0]), int(cell[1])
        return 0 <= x < self.width and 0 <= y < self.height

    def get(self, cell: Tuple[int, int]) -> Optional[Dict[str, Any]]:
        return self.cells.get((int(cell[0]), int(cell[1])))

    def is_walkable(self, cell: Tuple[int, int]) -> bool:
        info = self.get(cell)
        return bool(info and info.get("walkable"))

    def zone_of(self, cell: Tuple[int, int]) -> str:
        info = self.get(cell)
        return str(info.get("zone") or "exterior") if info else "void"

    def room_of(self, cell: Tuple[int, int]) -> str:
        info = self.get(cell)
        return str(info.get("room_name") or "") if info else ""

    def passable(
        self,
        a: Tuple[int, int],
        b: Tuple[int, int],
        allow_window: bool = False,
    ) -> bool:
        """Verifica se é possível caminhar diretamente entre duas células ortogonalmente vizinhas."""
        ax, ay = int(a[0]), int(a[1])
        bx, by = int(b[0]), int(b[1])
        dx, dy = bx - ax, by - ay
        if abs(dx) + abs(dy) != 1:
            return False
        ca = self.cells.get((ax, ay))
        cb = self.cells.get((bx, by))
        if not ca or not cb:
            return False
        if not ca.get("walkable") or not cb.get("walkable"):
            return False
        edge_key = ""
        for ex, ey, ek in _DIRS_4:
            if ex == dx and ey == dy:
                edge_key = ek
                break
        if not edge_key:
            return False
        edge_state = str((ca.get("edges") or {}).get(edge_key) or "none")
        if edge_state in ("none", "door"):
            return True
        if edge_state == "window":
            return bool(allow_window)
        return False

    def component_from(
        self,
        start_cell: Tuple[int, int],
        allow_window: bool = False,
    ) -> Set[Tuple[int, int]]:
        """Executa BFS a partir de `start_cell` respeitando arestas de parede/porta/janela."""
        sx, sy = int(start_cell[0]), int(start_cell[1])
        start = (sx, sy)
        if not self.is_walkable(start):
            return set()
        visited: Set[Tuple[int, int]] = {start}
        q: deque[Tuple[int, int]] = deque([start])
        while q:
            cx, cy = q.popleft()
            for dx, dy, _ek in _DIRS_4:
                nxt = (cx + dx, cy + dy)
                if nxt in visited:
                    continue
                if self.passable((cx, cy), nxt, allow_window=allow_window):
                    visited.add(nxt)
                    q.append(nxt)
        return visited

    def is_front_occluded(self, cell: Tuple[int, int]) -> bool:
        """Retorna True se a borda S ou E da célula tem parede/janela/porta ainda presente (câmera SE)."""
        info = self.get(cell)
        if not info:
            return True
        edges = info.get("edges") or {}
        if str(edges.get("wall_s") or "none") != "none":
            return True
        if str(edges.get("wall_e") or "none") != "none":
            return True
        return False

    def pick_spawn_cells(
        self,
        protagonist_cell: Tuple[int, int],
        count: int,
        zone_whitelist: Optional[Sequence[str]] = None,
        within_rect: Optional[Tuple[int, int, int, int]] = None,
        min_dist: int = 2,
        rng_seed: str = "default",
        cell_filter: Any = None,
    ) -> List[Tuple[int, int]]:
        """Seleciona células acessíveis ao protagonista (mesma componente BFS), nunca atrás de parede/vazio."""
        target_count = max(0, int(count))
        if target_count <= 0:
            return []
        px, py = int(protagonist_cell[0]), int(protagonist_cell[1])
        comp = self.component_from((px, py), allow_window=False)
        if not comp:
            return []
        allowed_zones = {str(z).strip().lower() for z in zone_whitelist} if zone_whitelist else None

        candidates: List[Tuple[int, int]] = []
        for cx, cy in comp:
            if not self.is_walkable((cx, cy)):
                continue
            if self.is_front_occluded((cx, cy)):
                continue
            if allowed_zones is not None and self.zone_of((cx, cy)) not in allowed_zones:
                continue
            if within_rect is not None:
                rx0, ry0, rx1, ry1 = within_rect
                if not (rx0 <= cx <= rx1 and ry0 <= cy <= ry1):
                    continue
            cheb_prot = max(abs(cx - px), abs(cy - py))
            if cheb_prot < int(min_dist):
                continue
            if cell_filter is not None and not cell_filter((cx, cy)):
                continue
            candidates.append((cx, cy))

        if not candidates:
            return []

        def _rank(c: Tuple[int, int]) -> Tuple[str, int, int]:
            h = hashlib.sha256(f"{rng_seed}:{c[0]},{c[1]}".encode("utf-8")).hexdigest()[:12]
            return (h, c[0], c[1])

        candidates.sort(key=_rank)
        picked: List[Tuple[int, int]] = []
        for cand in candidates:
            if any(max(abs(cand[0] - q[0]), abs(cand[1] - q[1])) < 1 for q in picked):
                continue
            # Evita sobreposição exata ou colar dois zumbis na mesma direção imediata quando há espaço
            if any(abs(cand[0] - q[0]) + abs(cand[1] - q[1]) < 2 for q in picked) and len(candidates) > target_count * 2:
                continue
            picked.append(cand)
            if len(picked) >= target_count:
                break
        return picked

    def summary(self, protagonist_cell: Optional[Tuple[int, int]] = None) -> Dict[str, Any]:
        walkable_count = sum(1 for c in self.cells.values() if c.get("walkable"))
        comp_size = 0
        if protagonist_cell is not None and self.in_bounds(protagonist_cell):
            comp_size = len(self.component_from(protagonist_cell))
        return {
            "width": self.width,
            "height": self.height,
            "total_cells": len(self.cells),
            "walkable_count": walkable_count,
            "protagonist_component_size": comp_size,
        }


def build_navgrid(
    tiles: Dict[Tuple[int, int], Sequence[str]],
    rooms_rects_local: Sequence[Dict[str, Any]],
    sprites: Dict[str, Dict[str, Any]],
    width: int,
    height: int,
) -> NavGrid:
    """Constrói `NavGrid` completo a partir dos tiles decodificados e rects dos cômodos de nível 0."""
    w = max(1, int(width))
    h = max(1, int(height))

    # Mapeamento célula -> room_name por contenção em rect (não depende de `ints[0]` do lotpack)
    room_map: Dict[Tuple[int, int], str] = {}
    for rm in rooms_rects_local or ():
        if not isinstance(rm, dict):
            continue
        rname = str(rm.get("name") or "").strip().lower()
        for rect in rm.get("rects") or ():
            if not isinstance(rect, (list, tuple)) or len(rect) != 4:
                continue
            rx, ry, rw, rh = int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3])
            for gx in range(max(0, rx), min(w, rx + rw)):
                for gy in range(max(0, ry), min(h, ry + rh)):
                    room_map[(gx, gy)] = rname

    cells: Dict[Tuple[int, int], Dict[str, Any]] = {}
    for gx in range(w):
        for gy in range(h):
            stack = list(tiles.get((gx, gy)) or ())
            has_floor = False
            has_water = False
            has_street = False
            has_blocking = False
            for sp in stack:
                sp_l = str(sp or "").lower()
                if not sp_l:
                    continue
                meta = sprites.get(sp)
                sdef = _sprite_def(meta)
                if sp_l.startswith(_FLOOR_PREFIXES):
                    has_floor = True
                    if _is_water_sprite(sp_l, meta):
                        has_water = True
                    if sp_l.startswith(_STREET_FLOOR_PREFIXES):
                        has_street = True
                elif sp_l.startswith(("street_curbs_", "street_trafficlines_")):
                    has_street = True
                elif _is_blocking_object(sp_l, sdef):
                    has_blocking = True

            rname = room_map.get((gx, gy), "")
            if rname:
                zone = "interior"
            elif has_street:
                zone = "street"
            else:
                zone = "exterior"

            cells[(gx, gy)] = {
                "walkable": bool(has_floor and not has_blocking and not has_water),
                "zone": zone,
                "room_name": rname,
                "edges": {
                    "wall_n": "none",
                    "wall_w": "none",
                    "wall_s": "none",
                    "wall_e": "none",
                },
            }

    # Propaga arestas N/W de cada célula para as duas pontas (N<->S e W<->E)
    for (gx, gy), stack in tiles.items():
        x, y = int(gx), int(gy)
        if not (0 <= x < w and 0 <= y < h):
            continue
        for sp in stack or ():
            if not sp:
                continue
            meta = sprites.get(sp)
            kind = _edge_kind_for_sprite(str(sp), meta)
            if kind == "none":
                continue
            sides = classify_wall_edges(str(sp), meta)
            if "N" in sides:
                _set_edge(cells[(x, y)]["edges"], "wall_n", kind)
                if y - 1 >= 0:
                    _set_edge(cells[(x, y - 1)]["edges"], "wall_s", kind)
            if "W" in sides:
                _set_edge(cells[(x, y)]["edges"], "wall_w", kind)
                if x - 1 >= 0:
                    _set_edge(cells[(x - 1, y)]["edges"], "wall_e", kind)

    return NavGrid(width=w, height=h, cells=cells)
