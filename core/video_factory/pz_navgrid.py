"""Grade de navegação (NavGrid) com paredes nas bordas de tile e BFS/flood-fill para Project Zomboid.

No Project Zomboid, paredes, portas e janelas ficam nas **arestas** (bordas N/W) entre dois tiles,
e não ocupando o centro do tile:
- borda `W` de `(x, y)` separa `(x, y)` de `(x - 1, y)` (logo é a borda `E` de `(x - 1, y)`);
- borda `N` de `(x, y)` separa `(x, y)` de `(x, y - 1)` (logo é a borda `S` de `(x, y - 1)`).

Módulo 100% Python puro (sem `bpy`), reutilizável pelo extrator de regiões, layout e testes.
"""

from __future__ import annotations

import hashlib
import math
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
        blocked_cells: Optional[Set[Tuple[int, int]]] = None,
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
        blocked = {(int(c[0]), int(c[1])) for c in (blocked_cells or ())}

        candidates: List[Tuple[int, int]] = []
        for cx, cy in comp:
            if (cx, cy) in blocked:
                continue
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

    def find_path(
        self,
        start: Tuple[int, int],
        goal: Tuple[int, int],
        allow_window: bool = False,
        max_steps: int = 64,
        blocked_cells: Optional[Set[Tuple[int, int]]] = None,
    ) -> List[Tuple[int, int]]:
        """Menor caminho BFS `[start, ..., goal]` respeitando arestas de parede/porta/janela."""
        s = (int(start[0]), int(start[1]))
        g = (int(goal[0]), int(goal[1]))
        if s == g:
            return [s] if self.is_walkable(s) else []
        if not self.is_walkable(s) or not self.is_walkable(g):
            return []
        blocked = {(int(c[0]), int(c[1])) for c in (blocked_cells or ())}
        if g in blocked:
            return []
        limit = max(1, int(max_steps))
        parent: Dict[Tuple[int, int], Optional[Tuple[int, int]]] = {s: None}
        depth: Dict[Tuple[int, int], int] = {s: 0}
        q: deque[Tuple[int, int]] = deque([s])
        while q:
            cur = q.popleft()
            d_cur = depth[cur]
            if d_cur >= limit:
                continue
            cx, cy = cur
            for dx, dy, _ek in _DIRS_4:
                nxt = (cx + dx, cy + dy)
                if nxt in parent or nxt in blocked:
                    continue
                if not self.passable(cur, nxt, allow_window=allow_window):
                    continue
                parent[nxt] = cur
                depth[nxt] = d_cur + 1
                if nxt == g:
                    path: List[Tuple[int, int]] = []
                    node: Optional[Tuple[int, int]] = g
                    while node is not None:
                        path.append(node)
                        node = parent[node]
                    path.reverse()
                    return path
                q.append(nxt)
        return []

    def find_object_use_cell(
        self,
        object_cell: Tuple[int, int],
        actor_start_cell: Optional[Tuple[int, int]] = None,
        prefer_same_zone: bool = True,
    ) -> Optional[Tuple[int, int]]:
        """Conveniência para `find_object_use_cell(self, ...)`."""
        return find_object_use_cell(
            self,
            object_cell=object_cell,
            actor_start_cell=actor_start_cell,
            prefer_same_zone=prefer_same_zone,
        )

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


def find_object_use_cell(
    nav: NavGrid,
    object_cell: Tuple[int, int],
    actor_start_cell: Optional[Tuple[int, int]] = None,
    prefer_same_zone: bool = True,
) -> Optional[Tuple[int, int]]:
    """Encontra célula adjacente (ou o próprio tile se andável) para interagir com `object_cell`.

    Exige: `in_bounds`, `walkable`, ausência de parede sólida entre a célula e o objeto, e
    acessibilidade BFS a partir de `actor_start_cell` quando este for fornecido e andável.
    """
    ox, oy = int(object_cell[0]), int(object_cell[1])
    if not nav.in_bounds((ox, oy)):
        return None
    obj_info = nav.get((ox, oy)) or {}
    obj_zone = str(obj_info.get("zone") or "")
    obj_room = str(obj_info.get("room_name") or "")

    start: Optional[Tuple[int, int]] = None
    comp: Optional[Set[Tuple[int, int]]] = None
    dist_map: Dict[Tuple[int, int], int] = {}
    if actor_start_cell is not None:
        sc = (int(actor_start_cell[0]), int(actor_start_cell[1]))
        if nav.is_walkable(sc):
            start = sc
            comp = {sc}
            dist_map[sc] = 0
            q: deque[Tuple[int, int]] = deque([sc])
            while q:
                cur = q.popleft()
                cx, cy = cur
                for dx, dy, _ek in _DIRS_4:
                    nxt = (cx + dx, cy + dy)
                    if nxt in comp:
                        continue
                    if nav.passable(cur, nxt, allow_window=False):
                        comp.add(nxt)
                        dist_map[nxt] = dist_map[cur] + 1
                        q.append(nxt)

    # Direção oposta: da célula vizinha para o objeto
    candidates: List[Tuple[int, int]] = []
    if nav.is_walkable((ox, oy)) and (comp is None or (ox, oy) in comp):
        candidates.append((ox, oy))

    for dx, dy, _ek_obj in _DIRS_4:
        nx, ny = ox + dx, oy + dy
        cand = (nx, ny)
        if not nav.in_bounds(cand) or not nav.is_walkable(cand):
            continue
        if comp is not None and cand not in comp:
            continue
        # Borda voltada ao objeto: (-dx, -dy) a partir de cand
        edge_to_obj = ""
        for ex, ey, ek in _DIRS_4:
            if ex == -dx and ey == -dy:
                edge_to_obj = ek
                break
        c_edges = (nav.get(cand) or {}).get("edges") or {}
        if str(c_edges.get(edge_to_obj) or "none") == "wall":
            continue
        candidates.append(cand)

    if not candidates:
        return None

    def _rank(c: Tuple[int, int]) -> Tuple[int, int, int, float, int, int]:
        ci = nav.get(c) or {}
        same_room = 0 if (obj_room and ci.get("room_name") == obj_room) else 1
        same_zone = 0 if (ci.get("zone") == obj_zone) else 1
        zone_pen = (same_room * 2 + same_zone) if prefer_same_zone else 0
        occ_pen = 1 if nav.is_front_occluded(c) else 0
        if start is not None:
            bfs_d = dist_map.get(c, 999)
            euc_d = ((c[0] - start[0]) ** 2 + (c[1] - start[1]) ** 2) ** 0.5
        else:
            bfs_d = 0 if c != (ox, oy) else 0
            euc_d = ((c[0] - ox) ** 2 + (c[1] - oy) ** 2) ** 0.5
        # Prefere ficar no próprio tile se for janela/porta/canteiro andável; caso contrário menor BFS
        self_tie = 0 if (c == (ox, oy) and nav.is_walkable((ox, oy))) else 1
        return (zone_pen, occ_pen, bfs_d, euc_d, self_tie, c[0] * 100 + c[1])

    candidates.sort(key=_rank)
    return candidates[0]


def find_locomotion_path(
    nav: NavGrid,
    start_cell: Tuple[int, int],
    target_cell: Optional[Tuple[int, int]] = None,
    min_tiles: int = 2,
    max_tiles: int = 5,
    zone_whitelist: Optional[Sequence[str]] = None,
    within_rect: Optional[Tuple[int, int, int, int]] = None,
    allow_window: bool = False,
    rng_seed: str = "move",
    cell_filter: Any = None,
    blocked_cells: Optional[Set[Tuple[int, int]]] = None,
) -> List[Tuple[int, int]]:
    """Encontra caminho real de deslocamento (`len >= 2`) no NavGrid para eliminar 'correr parado'."""
    s = (int(start_cell[0]), int(start_cell[1]))
    if not nav.is_walkable(s):
        return []
    blocked = {(int(c[0]), int(c[1])) for c in (blocked_cells or ())}
    max_t = max(1, int(max_tiles))
    min_t = max(1, min(int(min_tiles), max_t))

    if target_cell is not None:
        t = (int(target_cell[0]), int(target_cell[1]))
        if t != s and nav.is_walkable(t) and t not in blocked:
            full = nav.find_path(s, t, allow_window=allow_window, max_steps=64, blocked_cells=blocked)
            if len(full) >= 2:
                return full[: max_t + 1]

    allowed_zones = {str(z).strip().lower() for z in zone_whitelist} if zone_whitelist else None
    dist_map: Dict[Tuple[int, int], int] = {s: 0}
    q: deque[Tuple[int, int]] = deque([s])
    cands: List[Tuple[int, int, int]] = []
    while q:
        cur = q.popleft()
        d_cur = dist_map[cur]
        if d_cur >= max_t:
            continue
        cx, cy = cur
        for dx, dy, _ek in _DIRS_4:
            nxt = (cx + dx, cy + dy)
            if nxt in dist_map or nxt in blocked:
                continue
            if not nav.passable(cur, nxt, allow_window=allow_window):
                continue
            nd = d_cur + 1
            dist_map[nxt] = nd
            q.append(nxt)
            if nd < min_t:
                continue
            if nav.is_front_occluded(nxt):
                continue
            if allowed_zones is not None and nav.zone_of(nxt) not in allowed_zones:
                continue
            if within_rect is not None:
                rx0, ry0, rx1, ry1 = within_rect
                if not (rx0 <= nxt[0] <= rx1 and ry0 <= nxt[1] <= ry1):
                    continue
            if cell_filter is not None and not cell_filter(nxt):
                continue
            cands.append((nxt[0], nxt[1], nd))

    if not cands:
        # Relaxa `min_t` para 1 caso esteja em espaço apertado (ainda garante deslocamento real!)
        for cell, nd in dist_map.items():
            if nd < 1 or cell == s:
                continue
            if allowed_zones is not None and nav.zone_of(cell) not in allowed_zones:
                continue
            if within_rect is not None:
                rx0, ry0, rx1, ry1 = within_rect
                if not (rx0 <= cell[0] <= rx1 and ry0 <= cell[1] <= ry1):
                    continue
            if cell_filter is not None and not cell_filter(cell):
                continue
            cands.append((cell[0], cell[1], nd))
    if not cands:
        return []

    def _rank(item: Tuple[int, int, int]) -> Tuple[int, int, str]:
        tx, ty, nd = item
        straight = 0 if (tx == s[0] or ty == s[1]) else 1
        tie = hashlib.sha256(f"{rng_seed}:{tx},{ty}".encode("utf-8")).hexdigest()[:12]
        # Prefere caminhos mais longos (até max_t) e mais retos
        return (-nd, straight, tie)

    cands.sort(key=_rank)
    best = (cands[0][0], cands[0][1])
    return nav.find_path(s, best, allow_window=allow_window, max_steps=max_t + 2, blocked_cells=blocked)


def _interp_survivor_pos(
    survivor_waypoints: Sequence[Dict[str, Any]],
    frame: float,
) -> Tuple[float, float]:
    """Interpola a posição `(gx, gy)` do protagonista no `frame` especificado."""
    if not survivor_waypoints:
        return (0.0, 0.0)
    if len(survivor_waypoints) == 1:
        w0 = survivor_waypoints[0]
        return (float(w0.get("gx", 0.0)), float(w0.get("gy", 0.0)))
    f = float(frame)
    first = survivor_waypoints[0]
    if f <= float(first.get("frame", 1)):
        return (float(first.get("gx", 0.0)), float(first.get("gy", 0.0)))
    for i in range(len(survivor_waypoints) - 1):
        a = survivor_waypoints[i]
        b = survivor_waypoints[i + 1]
        fa = float(a.get("frame", 1))
        fb = float(b.get("frame", fa))
        if f <= fb:
            if fb <= fa:
                return (float(b.get("gx", 0.0)), float(b.get("gy", 0.0)))
            t = (f - fa) / (fb - fa)
            gx = float(a.get("gx", 0.0)) + (float(b.get("gx", 0.0)) - float(a.get("gx", 0.0))) * t
            gy = float(a.get("gy", 0.0)) + (float(b.get("gy", 0.0)) - float(a.get("gy", 0.0))) * t
            return (gx, gy)
    last = survivor_waypoints[-1]
    return (float(last.get("gx", 0.0)), float(last.get("gy", 0.0)))


def _min_seg_dist_to_survivor(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    f0: int,
    f1: int,
    survivor_waypoints: Sequence[Dict[str, Any]],
) -> float:
    """Retorna a menor distância euclidiana entre o segmento `p0->p1` e `survivor_pos(f)` em cada frame inteiro."""
    span = max(1, int(f1) - int(f0))
    best = float("inf")
    for f in range(int(f0), int(f1) + 1):
        t = (f - int(f0)) / float(span) if int(f1) > int(f0) else 1.0
        zx = p0[0] + (p1[0] - p0[0]) * t
        zy = p0[1] + (p1[1] - p0[1]) * t
        sx, sy = _interp_survivor_pos(survivor_waypoints, float(f))
        d = math.hypot(zx - sx, zy - sy)
        if d < best:
            best = d
    return best


def simulate_dynamic_pursuit(
    nav: NavGrid,
    survivor_waypoints: Sequence[Dict[str, Any]],
    zombie_starts: Sequence[Tuple[int, int]],
    fps: int = 24,
    duration_frames: int = 120,
    dt_sec: float = 0.25,
    behavior: str = "converge",
    zone_whitelist: Optional[Sequence[str]] = None,
) -> List[List[Dict[str, Any]]]:
    """Simula perseguição dinâmica por passos de tempo (`dt_sec`), seguindo `survivor_pos(t)` continuamente."""
    from blender_studio import iso_math as _iso_m

    if not zombie_starts or not survivor_waypoints:
        return [[] for _ in zombie_starts]

    eff_fps = max(1, int(fps))
    eff_dur = max(2, int(duration_frames))
    eff_dt = max(0.15, float(dt_sec))
    beh = str(behavior or "converge").strip().lower()
    stop_dist = 0.65 if beh == "surround_attack" else 1.05
    min_sep = 0.55
    allowed_zones = set(zone_whitelist) if zone_whitelist else None
    zone_blocked: Set[Tuple[int, int]] = (
        {c for c, info in nav.cells.items() if info.get("zone") not in allowed_zones}
        if allowed_zones is not None
        else set()
    )

    total_sec = (eff_dur - 1) / float(eff_fps)
    sample_times: List[float] = []
    t_cur = 0.0
    while t_cur < total_sec - 1e-6:
        sample_times.append(t_cur)
        t_cur += eff_dt
    sample_times.append(total_sec)

    z_pos: List[Tuple[float, float]] = [(float(z[0]), float(z[1])) for z in zombie_starts]
    z_speeds: List[float] = [0.78 + 0.06 * (i % 5) for i in range(len(zombie_starts))]
    trajectories: List[List[Dict[str, Any]]] = [[] for _ in zombie_starts]

    # Registra frame 1
    sx0, sy0 = _interp_survivor_pos(survivor_waypoints, 1.0)
    for zi, (zx, zy) in enumerate(z_pos):
        fdeg = float(_iso_m.facing_deg_between((zx, zy), (sx0, sy0), default=-125.0))
        trajectories[zi].append(
            {"frame": 1, "gx": round(zx, 3), "gy": round(zy, 3), "facing_deg": round(fdeg, 2)}
        )

    prev_frame_i = 1
    for ti in range(1, len(sample_times)):
        dt = sample_times[ti] - sample_times[ti - 1]
        frame_i = max(prev_frame_i, min(eff_dur, 1 + int(round(sample_times[ti] * eff_fps))))
        sx, sy = _interp_survivor_pos(survivor_waypoints, float(frame_i))
        goal_cell = (int(round(sx)), int(round(sy)))

        if (not nav.is_walkable(goal_cell)) or (allowed_zones is not None and nav.zone_of(goal_cell) not in allowed_zones):
            best_g = None
            best_d = float("inf")
            for dx in range(-2, 3):
                for dy in range(-2, 3):
                    cand = (goal_cell[0] + dx, goal_cell[1] + dy)
                    if (
                        nav.in_bounds(cand)
                        and nav.is_walkable(cand)
                        and (allowed_zones is None or nav.zone_of(cand) in allowed_zones)
                    ):
                        d_g = math.hypot(cand[0] - sx, cand[1] - sy)
                        if d_g < best_d:
                            best_d = d_g
                            best_g = cand
            if best_g is not None:
                goal_cell = best_g

        new_positions = list(z_pos)
        for zi, (zx, zy) in enumerate(z_pos):
            dist_s = math.hypot(sx - zx, sy - zy)
            step_budget = min(z_speeds[zi] * dt, max(0.0, dist_s - stop_dist))
            start_cell = (int(round(zx)), int(round(zy)))
            if not nav.is_walkable(start_cell) or (allowed_zones is not None and nav.zone_of(start_cell) not in allowed_zones):
                for dx, dy, _ek in _DIRS_4:
                    c_nb = (start_cell[0] + dx, start_cell[1] + dy)
                    if nav.in_bounds(c_nb) and nav.is_walkable(c_nb) and (allowed_zones is None or nav.zone_of(c_nb) in allowed_zones):
                        start_cell = c_nb
                        break
            nx, ny = zx, zy
            if step_budget > 0.02:
                path = nav.find_path(
                    start_cell,
                    goal_cell,
                    allow_window=False,
                    max_steps=24,
                    blocked_cells=zone_blocked,
                )
                if len(path) >= 2:
                    rem = step_budget
                    cx, cy = zx, zy
                    for wp in path[1:]:
                        wx, wy = float(wp[0]), float(wp[1])
                        seg_d = math.hypot(wx - cx, wy - cy)
                        if seg_d < 1e-4:
                            continue
                        if seg_d <= rem:
                            cx, cy = wx, wy
                            rem -= seg_d
                        else:
                            ratio = rem / seg_d
                            cx = cx + (wx - cx) * ratio
                            cy = cy + (wy - cy) * ratio
                            rem = 0.0
                            break
                    nx, ny = cx, cy
                else:
                    ux = (sx - zx) / max(1e-4, dist_s)
                    uy = (sy - zy) / max(1e-4, dist_s)
                    tx_c = zx + ux * step_budget
                    ty_c = zy + uy * step_budget
                    t_cell = (int(round(tx_c)), int(round(ty_c)))
                    if (
                        nav.in_bounds(t_cell)
                        and nav.is_walkable(t_cell)
                        and (allowed_zones is None or nav.zone_of(t_cell) in allowed_zones)
                        and nav.passable(start_cell, t_cell, allow_window=False)
                    ):
                        nx, ny = tx_c, ty_c

            # Guarda contínua frame-a-frame estritamente local/andável (NUNCA atravessa protagonista nem paredes!)
            if _min_seg_dist_to_survivor((zx, zy), (nx, ny), prev_frame_i, frame_i, survivor_waypoints) < stop_dist:
                hold_d = _min_seg_dist_to_survivor((zx, zy), (zx, zy), prev_frame_i, frame_i, survivor_waypoints)
                if hold_d >= stop_dist:
                    nx, ny = zx, zy
                else:
                    # Busca candidatos locais em volta de (zx, zy) — nunca salta para o lado oposto do protagonista!
                    unit_dirs: List[Tuple[float, float]] = []
                    rdx, rdy = zx - sx, zy - sy
                    rmag = math.hypot(rdx, rdy)
                    if rmag > 1e-4:
                        unit_dirs.append((rdx / rmag, rdy / rmag))
                    unit_dirs.extend([
                        (1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0),
                        (0.7071, 0.7071), (-0.7071, 0.7071), (0.7071, -0.7071), (-0.7071, -0.7071),
                    ])
                    best_score = (hold_d >= stop_dist, True, hold_d)
                    best_pt = (zx, zy)
                    for rad in (0.45, 0.75, 1.05):
                        for ex_d, ey_d in unit_dirs:
                            cx_e = zx + ex_d * rad
                            cy_e = zy + ey_d * rad
                            c_e = (int(round(cx_e)), int(round(cy_e)))
                            if not (nav.in_bounds(c_e) and nav.is_walkable(c_e)):
                                continue
                            if allowed_zones is not None and nav.zone_of(c_e) not in allowed_zones:
                                continue
                            if c_e != start_cell and not nav.passable(start_cell, c_e, allow_window=False):
                                continue
                            seg_d = _min_seg_dist_to_survivor((zx, zy), (cx_e, cy_e), prev_frame_i, frame_i, survivor_waypoints)
                            sep_ok = all(
                                zj == zi or math.hypot(cx_e - ox, cy_e - oy) >= min_sep
                                for zj, (ox, oy) in enumerate(new_positions)
                            )
                            sc = (seg_d >= stop_dist, sep_ok, seg_d)
                            if sc > best_score:
                                best_score = sc
                                best_pt = (cx_e, cy_e)
                    nx, ny = best_pt

            # Mantém separação mínima entre zumbis
            if any(zj != zi and math.hypot(nx - ox, ny - oy) < min_sep for zj, (ox, oy) in enumerate(new_positions)):
                if _min_seg_dist_to_survivor((zx, zy), (zx, zy), prev_frame_i, frame_i, survivor_waypoints) >= stop_dist:
                    nx, ny = zx, zy

            new_positions[zi] = (nx, ny)
            fdeg = float(_iso_m.facing_deg_between((nx, ny), (sx, sy), default=-125.0))
            if trajectories[zi] and trajectories[zi][-1]["frame"] == frame_i:
                trajectories[zi][-1] = {
                    "frame": frame_i,
                    "gx": round(nx, 3),
                    "gy": round(ny, 3),
                    "facing_deg": round(fdeg, 2),
                }
            else:
                trajectories[zi].append(
                    {"frame": frame_i, "gx": round(nx, 3), "gy": round(ny, 3), "facing_deg": round(fdeg, 2)}
                )
        z_pos = new_positions
        prev_frame_i = frame_i

    return trajectories
