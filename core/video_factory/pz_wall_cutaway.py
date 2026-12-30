"""Corte visual de paredes no estilo `FBORenderCutaways` do Project Zomboid.

O mapa é imutável: nada é retirado dos tiles. O corte só marca, por sprite de estrutura, quais arestas
(`N`/`W`) viram rodapé baixo e quais adornos presos à parede cortada deixam de ser desenhados.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, Iterable, Optional, Sequence, Set, Tuple

from core.video_factory.pz_map_prefabs import _WALL_PREFIXES
from core.video_factory.pz_navgrid import classify_wall_edges

Cell = Tuple[int, int]

HIDDEN = "hidden"
# Uma parede tem ~1,5 unidade de tela de altura e cada tile na diagonal sobe 0,5: encobre até 3 tiles
_OCCLUSION_DEPTH = 3

_LOW_PREFIXES = _WALL_PREFIXES + (
    "walls_", "fixtures_doors_frames_", "fencing_", "overlay_grime_wall_",
)
_WALL_FIXTURE_PREFIXES = (
    "fixtures_windows_", "fixtures_doors_", "curtains_", "walls_decoration_", "fixtures_awnings_", "roofs_",
    "lighting_outdoor_",
)
_CURTAIN_PREFIXES = ("curtains_", "fixtures_windows_curtains_")
_OVERHANG_PREFIXES = ("fixtures_awnings_", "roofs_")


def cells_covered_by_edge(cell: Cell, edge: str) -> Set[Cell]:
    """Células do piso que uma parede na aresta `N` ou `W` de `cell` encobre para a câmera."""
    x, y = cell
    out: Set[Cell] = set()
    for i in range(_OCCLUSION_DEPTH):
        if edge == "N":
            out.update({(x - i, y - 1 - i), (x - 1 - i, y - 1 - i)})
        else:
            out.update({(x - 1 - i, y - i), (x - 1 - i, y - 1 - i)})
    return out


def _attached_side(meta: Dict[str, Any]) -> str:
    sdef = meta.get("def") if isinstance(meta.get("def"), dict) else {}
    return str(sdef.get("attached") or sdef.get("facing") or "").strip().upper()


def _is_wall_object(meta: Dict[str, Any]) -> bool:
    sdef = meta.get("def") if isinstance(meta.get("def"), dict) else {}
    return str(sdef.get("move_type") or "") == "WallObject"


def plan_wall_cutaway(
    tiles: Dict[Cell, Sequence[str]],
    view_cells: Iterable[Sequence[float]],
    sprites: Dict[str, Dict[str, Any]],
    protected_cells: Optional[Set[Cell]] = None,
    open_curtain_cells: Optional[Set[Cell]] = None,
) -> Dict[Tuple[int, int, str], str]:
    """Retorna `{(gx, gy, sprite): "N" | "W" | "NW" | "hidden"}` para o que muda no desenho.

    `view_cells` é o que precisa ficar visível (cômodo ativo ou trajeto do ator). Só é cortado o segmento
    que o encobre. `protected_cells` guarda a parede da janela ativa, que nunca é rebaixada.
    """
    view = {(int(round(c[0])), int(round(c[1]))) for c in view_cells}
    protected = protected_cells or set()
    cuts: Dict[Cell, Set[str]] = {}
    for cell, stack in tiles.items():
        if cell in protected:
            continue
        own: Set[str] = set()
        for sp in stack:
            if str(sp or "").lower().startswith(_LOW_PREFIXES):
                own |= classify_wall_edges(sp, sprites.get(sp))
        hit = {e for e in own if cells_covered_by_edge(cell, e) & view}
        if hit:
            cuts[cell] = hit

    out: Dict[Tuple[int, int, str], str] = {}
    for cell, stack in tiles.items():
        x, y = cell
        cut = cuts.get(cell, set())
        for sp in stack:
            low = str(sp or "").lower()
            meta = sprites.get(sp) or {}
            if low.startswith(_CURTAIN_PREFIXES):
                side = _attached_side(meta)
                gone = (
                    cell in (open_curtain_cells or ())
                    or (side in ("", "S") and "N" in cuts.get((x, y + 1), ()))
                    or (side in ("", "E") and "W" in cuts.get((x + 1, y), ()))
                    or bool(cut & ({side} if side in ("N", "W") else set()))
                )
                if gone:
                    out[(x, y, sp)] = HIDDEN
                continue
            if cell in protected:
                continue
            if low.startswith(_OVERHANG_PREFIXES):
                if cut or any(cells_covered_by_edge(cell, e) & view for e in ("N", "W")):
                    out[(x, y, sp)] = HIDDEN
                continue
            if low.startswith(_LOW_PREFIXES) and not low.startswith("walls_decoration_"):
                edges = classify_wall_edges(sp, meta)
                if not edges:
                    # Pilar de quina ou sujeira: acompanha a parede a que está encostado
                    if low.startswith("overlay_"):
                        near = bool(cut)
                    else:
                        near = bool(cut) or "N" in cuts.get((x - 1, y), ()) or "W" in cuts.get((x, y - 1), ())
                    if near:
                        out[(x, y, sp)] = "NW"
                elif len(edges) == 1:
                    # A espessura do sprite invade a outra metade do tile: rebaixa o desenho inteiro
                    if edges & cut:
                        out[(x, y, sp)] = "NW"
                elif edges & cut:
                    out[(x, y, sp)] = "".join(e for e in ("N", "W") if e in cut)
                continue
            if cut and (low.startswith(_WALL_FIXTURE_PREFIXES) or _is_wall_object(meta)):
                edges = classify_wall_edges(sp, meta)
                if not edges or edges & cut:
                    out[(x, y, sp)] = HIDDEN
    return out


def world_map_hash(tiles: Dict[Cell, Sequence[str]]) -> str:
    """Impressão digital do mapa físico: idêntica em todas as cenas da mesma região."""
    rows = [[c[0], c[1], sorted(str(s) for s in stack)] for c, stack in sorted(tiles.items()) if stack]
    return hashlib.sha1(json.dumps(rows).encode("utf-8")).hexdigest()[:16]
