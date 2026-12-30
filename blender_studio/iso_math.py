"""Matemática isométrica 2:1 pura (sem dependência de `bpy`) compartilhada entre layout e Blender.

Fonte única da verdade para:
- projeção grade ↔ tela dos cards PZ `128×256` (escala `1.0 × 2.0` unidades);
- centro exato do losango do piso (px `224` de `256` -> `sy - 0.75`);
- ordenação de profundidade (Painter's Algorithm ao longo de `-cam_f`, sem afetar posição na tela);
- altura proporcional do personagem vinculada à altura real da porta (`72%–80%`);
- cálculo do `ortho_scale` e do retângulo visível em tela/grade para recorte dinâmico por cena.
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

TILE_PX = 128
TILE_HEIGHT_PX = 256
FLOOR_DIAMOND_CENTER_PX = 224
# (128 - 224) / 128 = -0.75 unidades no eixo vertical da tela a partir do centro do card 1×2
FLOOR_CENTER_SY_OFFSET = -(FLOOR_DIAMOND_CENTER_PX - TILE_PX) / float(TILE_PX)

CAM_PITCH_DEG = 60.0
VERTICAL_SCREEN_FACTOR = math.sin(math.radians(CAM_PITCH_DEG))

# ACTOR_LAYER e ACTOR_DEPTH_BIAS controlam SOMENTE a ordem de desenho (Painter's Algorithm
# ao longo de `-cam_f`), nunca a posição projetada dos pés na câmera ortográfica.
ACTOR_LAYER = 3.2
ACTOR_DEPTH_BIAS = 0.32

DOOR_RATIO_TARGET = 0.76
DOOR_RATIO_MIN = 0.72
DOOR_RATIO_MAX = 0.80

CHAR_HEIGHT_MIN = 1.10
CHAR_HEIGHT_MAX = 1.45
DEFAULT_CHARACTER_TARGET_HEIGHT = 1.30
DEFAULT_DOOR_HEIGHT_PX = 199.0


def tile_screen_xy(gx: float, gy: float) -> Tuple[float, float]:
    """Retorna o centro `(sx, sy)` do card 128×256 (1.0 × 2.0 unidades) no plano da câmera."""
    gx_f = float(gx)
    gy_f = float(gy)
    return (gx_f - gy_f) * 0.5, -(gx_f + gy_f) * 0.25


def cell_floor_center_screen(gx: float, gy: float) -> Tuple[float, float]:
    """Retorna o centro exato do losango do piso (px 224) da célula `(gx, gy)` em coordenadas de tela."""
    sx, sy = tile_screen_xy(gx, gy)
    return sx, sy + FLOOR_CENTER_SY_OFFSET


def screen_to_grid(u: float, v: float) -> Tuple[float, float]:
    """Inverso exato de `tile_screen_xy(gx, gy)`."""
    u_f = float(u)
    v_f = float(v)
    return u_f - 2.0 * v_f, -u_f - 2.0 * v_f


def floor_screen_to_grid(u: float, v: float) -> Tuple[float, float]:
    """Inverso exato de `cell_floor_center_screen(gx, gy)`."""
    return screen_to_grid(u, float(v) - FLOOR_CENTER_SY_OFFSET)


def tile_depth(
    gx: float,
    gy: float,
    layer: float = 0.0,
    sub_order: float = 0.0,
    depth_bias: float = 0.0,
) -> float:
    """Profundidade estritamente ao longo de `-cam_f` (Painter's Algorithm ortográfico)."""
    return (
        ((float(gx) + float(gy)) * 10.0 + float(layer) * 1.5 + float(sub_order) * 0.15) * 0.08
        + float(depth_bias) * 4.0
    )


def actor_depth(gx: float, gy: float) -> float:
    """Profundidade de ordenação de desenho de um ator na célula `(gx, gy)`.

    Usa `ACTOR_LAYER` + `ACTOR_DEPTH_BIAS` apenas para evitar clipping/z-fighting com os cards 2D.
    """
    return tile_depth(gx, gy, layer=ACTOR_LAYER, sub_order=0.0, depth_bias=0.0) + ACTOR_DEPTH_BIAS


# Rodapé das paredes cortadas: fração inferior que continua visível (a parede tem 192 px no canvas 2×)
WALL_HEIGHT_PX = 192
WALL_STUB_RATIO = 0.22
# Profundidade de desenho ganha ao avançar 1 tile em direção à câmera (ver `tile_depth`)
TILE_DEPTH_STEP = 0.8


def wall_cut_faces(cut: str) -> List[List[Tuple[float, float]]]:
    """Faces do card em UV `(u, v)` quando a parede `N` (metade direita) e/ou `W` (esquerda) é rebaixada.

    O topo do rodapé acompanha a linha isométrica da base: px 224 nas bordas e px 192 no vértice central.
    """
    stub = WALL_HEIGHT_PX * WALL_STUB_RATIO
    v_edge = 1.0 - (FLOOR_DIAMOND_CENTER_PX - stub) / TILE_HEIGHT_PX
    v_apex = 1.0 - (WALL_HEIGHT_PX - stub) / TILE_HEIGHT_PX
    left = (v_edge, v_apex) if "W" in cut else (1.0, 1.0)
    right = (v_apex, v_edge) if "N" in cut else (1.0, 1.0)
    return [
        [(0.0, 0.0), (0.5, 0.0), (0.5, left[1]), (0.0, left[0])],
        [(0.5, 0.0), (1.0, 0.0), (1.0, right[1]), (0.5, right[0])],
    ]


def wall_plane_between(cell_a: Sequence[float], cell_b: Sequence[float]) -> Dict[str, object]:
    """Plano da parede entre duas células vizinhas: eixo, coordenada na grade e profundidade de desenho."""
    axis = "x" if abs(float(cell_a[0]) - float(cell_b[0])) >= abs(float(cell_a[1]) - float(cell_b[1])) else "y"
    # A parede é desenhada na aresta N/W do tile que está mais perto da câmera
    front = max(cell_a, cell_b, key=lambda c: float(c[0]) + float(c[1]))
    coord = float(front[0] if axis == "x" else front[1]) - 0.5
    return {"axis": axis, "coord": coord, "depth": round(tile_depth(front[0], front[1], layer=2.0, sub_order=1.0), 4)}


def depth_across_wall(plane: Dict[str, object], gx: float, gy: float) -> float:
    """Profundidade de um ponto do ator medida a partir do plano da parede (0 = exatamente no vão)."""
    pos = float(gx) if plane["axis"] == "x" else float(gy)
    return float(plane["depth"]) + TILE_DEPTH_STEP * (pos - float(plane["coord"]))


def door_screen_height_from_meta(h_px: float) -> float:
    """Converte a altura real da porta em pixels (canvas 2×) para unidades verticais de tela."""
    return max(0.5, (float(h_px) - 16.0) / float(TILE_PX))


def clamp_character_height(char_world_h: float) -> float:
    """Restringe a altura mundial do personagem ao intervalo seguro `[1.10, 1.45]`."""
    return max(CHAR_HEIGHT_MIN, min(CHAR_HEIGHT_MAX, float(char_world_h)))


def character_world_height_for_door(door_screen_h: float, ratio: float = DOOR_RATIO_TARGET) -> float:
    """Calcula a altura mundial do personagem para que ele projete `ratio` (padrão 76%) da porta."""
    eff_door = max(0.2, float(door_screen_h))
    raw_h = (float(ratio) * eff_door) / VERTICAL_SCREEN_FACTOR
    return round(clamp_character_height(raw_h), 4)


def door_ratio(char_world_h: float, door_screen_h: float) -> float:
    """Proporção projetada na tela entre personagem e altura da porta."""
    eff_door = max(1e-6, float(door_screen_h))
    return (float(char_world_h) * VERTICAL_SCREEN_FACTOR) / eff_door


def ortho_scale_for(
    width: int,
    height: int,
    zoom_mult: float = 1.0,
    cutscene: bool = False,
) -> float:
    """Replica exatamente o cálculo de `cam.data.ortho_scale` do `render_diorama.py`."""
    w = max(1, int(width))
    h = max(1, int(height))
    base = (7.4 if h > w else 8.2) * max(0.68, min(1.25, float(zoom_mult)))
    if cutscene:
        base *= 0.86
    return float(base)


def visible_screen_rect(
    focus_cell: Tuple[float, float],
    ortho_scale: float,
    width: int,
    height: int,
) -> Tuple[float, float, float, float]:
    """Retorna `(u0, u1, v0, v1)` visível pela câmera ortográfica centrada no piso de `focus_cell`.

    No Blender, `ortho_scale` corresponde à MAIOR dimensão da imagem; a menor é proporcional ao aspecto.
    """
    w = float(max(1, int(width)))
    h = float(max(1, int(height)))
    scale = max(0.1, float(ortho_scale))
    if h >= w:
        span_v = scale
        span_u = scale * (w / h)
    else:
        span_u = scale
        span_v = scale * (h / w)
    cu, cv = cell_floor_center_screen(focus_cell[0], focus_cell[1])
    return (cu - span_u * 0.5, cu + span_u * 0.5, cv - span_v * 0.5, cv + span_v * 0.5)


EDGE_DELTAS = {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}

# Calibrado empiricamente no Blender com MaleBody.x + Bob_Idle.X/Bob_ClimbWindow.X/Bob_Walk.x:
# em rotation_euler=(0,0,0), o vetor foot->toe aponta para +Y (Grid N, tela NE).
# Logo, rotation_z = atan2(-dx, -dy) produz erro 0.0° no plano XY para N/E/S/W/SE/NW.
BIP01_YAW_OFFSET_DEG = 0.0
CAMERA_FACING_DEG = -135.0
CAMERA_3_4_DEG = -125.0


def facing_deg_between(
    actor_cell: Tuple[float, float],
    target_cell: Tuple[float, float],
    default: float = CAMERA_3_4_DEG,
) -> float:
    """Calcula `facing_deg` vetorial na grade PZ (N=0°, E=-90°, SE=-135°, S=180°, W=+90°)."""
    dx = float(target_cell[0]) - float(actor_cell[0])
    dy = float(target_cell[1]) - float(actor_cell[1])
    if math.hypot(dx, dy) < 1e-4:
        return float(default)
    return round(math.degrees(math.atan2(-dx, -dy)) + BIP01_YAW_OFFSET_DEG, 2)


def facing_vec_grid(facing_deg: float) -> Tuple[float, float]:
    """Inverso exato de `facing_deg_between`: retorna vetor unitário `(dx, dy)` na grade PZ."""
    rad = math.radians(float(facing_deg) - BIP01_YAW_OFFSET_DEG)
    return (-math.sin(rad), -math.cos(rad))


def angle_diff_deg(a: float, b: float) -> float:
    """Diferença angular absoluta mínima entre dois ângulos em graus (`[0, 180]`)."""
    return abs(((float(a) - float(b) + 180.0) % 360.0) - 180.0)


def shortest_angle_deg(from_deg: float, to_deg: float) -> float:
    """Ajusta `to_deg` para o menor arco angular em relação a `from_deg` (`[-180, 180]`)."""
    diff = (float(to_deg) - float(from_deg) + 180.0) % 360.0 - 180.0
    return float(from_deg) + diff


CAMERA_FOLLOW_OMEGA = 5.5
CAMERA_SAFE_OFFSET_X = 0.18
CAMERA_SAFE_OFFSET_Y = 0.12


def interp_waypoint_cell(waypoints: Sequence[dict], frame: float) -> Tuple[float, float]:
    """Posição `(gx, gy)` na grade do chão em `frame`, com interpolação linear entre waypoints."""
    first, last = waypoints[0], waypoints[-1]
    if frame <= float(first["frame"]):
        return float(first["gx"]), float(first["gy"])
    for a, b in zip(waypoints, waypoints[1:]):
        fa, fb = float(a["frame"]), float(b["frame"])
        if frame <= fb:
            t = (frame - fa) / max(1e-6, fb - fa)
            return (
                float(a["gx"]) + (float(b["gx"]) - float(a["gx"])) * t,
                float(a["gy"]) + (float(b["gy"]) - float(a["gy"])) * t,
            )
    return float(last["gx"]), float(last["gy"])


def camera_follow_track(
    waypoints: Sequence[dict],
    duration_frames: int,
    fps: int,
    ortho_scale: float,
    width: int,
    height: int,
    omega: float = CAMERA_FOLLOW_OMEGA,
    max_offset_x: float = CAMERA_SAFE_OFFSET_X,
    max_offset_y: float = CAMERA_SAFE_OFFSET_Y,
) -> List[Dict[str, float]]:
    """Trilha da câmera com inércia (mola criticamente amortecida) seguindo o protagonista.

    A câmera parte do repouso: o ator se adianta no quadro e ela o alcança aos poucos, sem que ele
    saia da zona segura (`max_offset_*`, em fração do quadro). A função só LÊ a posição do ator; a
    posição de qualquer personagem no mundo nunca depende do resultado.
    """
    u0, u1, v0, v1 = visible_screen_rect((0.0, 0.0), ortho_scale, width, height)
    spans = (u1 - u0, v1 - v0)
    limits = (max_offset_x * spans[0], max_offset_y * spans[1])
    substeps = 4
    dt = 1.0 / (max(1, int(fps)) * substeps)
    pos = list(cell_floor_center_screen(*interp_waypoint_cell(waypoints, 1.0)))
    vel = [0.0, 0.0]
    track: List[Dict[str, float]] = []
    for frame in range(1, max(2, int(duration_frames)) + 1):
        if frame > 1:
            for k in range(1, substeps + 1):
                target = cell_floor_center_screen(*interp_waypoint_cell(waypoints, frame - 1 + k / substeps))
                for ax in (0, 1):
                    acc = omega * omega * (target[ax] - pos[ax]) - 2.0 * omega * vel[ax]
                    vel[ax] += acc * dt
                    pos[ax] += vel[ax] * dt
                    gap = target[ax] - pos[ax]
                    if abs(gap) > limits[ax]:
                        pos[ax] = target[ax] - math.copysign(limits[ax], gap)
        actor = cell_floor_center_screen(*interp_waypoint_cell(waypoints, float(frame)))
        track.append(
            {
                "frame": frame,
                "u": pos[0],
                "v": pos[1],
                "offset_x": (actor[0] - pos[0]) / spans[0],
                "offset_y": (actor[1] - pos[1]) / spans[1],
            }
        )
    return track
