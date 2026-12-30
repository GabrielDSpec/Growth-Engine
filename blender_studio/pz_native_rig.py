"""Parser DirectX .X ASCII, construtor do rig nativo `Bip01` e aplicador de animações oficiais do PZ.

Todas as funções de parsing e conversão de eixos são Python puro (importáveis fora do Blender
para testes unitários no `.venv`). A criação da Armature, cache `.blend`, skinning e Slotted
Actions é executada quando `bpy` está disponível (Blender 5.3.1 headless).

Convenção matemática validada contra `MaleBody.x` e `media/anims_X/Bob/Bob_Idle.X`:
- DirectX `.X` armazena matrizes em row-major (`M_col = M_rows.transposed()`).
- `AnimationKey` tipo `0` (rotação `w, x, y, z`) é row-vector: `q_col = Quaternion((w, -x, -y, -z))`.
- Mudança de base pura (`det = +1`, sem espelhamento) Y-up (DirectX) -> Z-up (Blender):
  `(x, y, z)_dx -> (x, -z, y)_bl`, ou seja `C = [[1,0,0,0],[0,0,-1,0],[0,1,0,0],[0,0,0,1]]`.
"""

import math
import os
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    import bpy  # type: ignore
    import mathutils  # type: ignore
except ImportError:  # pragma: no cover - usado em testes fora do Blender
    bpy = None
    mathutils = None

import mixamo_utils  # type: ignore

RIG_CACHE_VERSION = "1.0"
DEFAULT_PZ_GAME_DIR = r"I:\SteamLibrary\steamapps\common\ProjectZomboid"
DEFAULT_PZ_CACHE_DIR = r"I:\PZ-Assets-Blender"

# Matriz ortogonal de mudança de base (det=+1): DirectX (x,y,z) -> Blender (x,-z,y)
_C_ROWS: Tuple[Tuple[float, float, float, float], ...] = (
    (1.0, 0.0, 0.0, 0.0),
    (0.0, 0.0, -1.0, 0.0),
    (0.0, 1.0, 0.0, 0.0),
    (0.0, 0.0, 0.0, 1.0),
)
_C_INV_ROWS: Tuple[Tuple[float, float, float, float], ...] = (
    (1.0, 0.0, 0.0, 0.0),
    (0.0, 0.0, 1.0, 0.0),
    (0.0, -1.0, 0.0, 0.0),
    (0.0, 0.0, 0.0, 1.0),
)

_FLOAT_RE = re.compile(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?")
_HEADER_TXT_RE = re.compile(r"^xof\s+\d+txt\b", re.IGNORECASE)
_FRAME_DECL_RE = re.compile(r"(?m)^[ \t]*(?!template\b)Frame\s+([A-Za-z0-9_]+)\s*\{")
_MESH_DECL_RE = re.compile(r"(?m)^[ \t]*(?!template\b)Mesh\b[^{]*\{")
_UV_DECL_RE = re.compile(r"(?m)^[ \t]*(?!template\b)MeshTextureCoords\b[^{]*\{")
_SKIN_DECL_RE = re.compile(r"(?m)^[ \t]*(?!template\b)SkinWeights\b[^{]*\{")
_FTM_DECL_RE = re.compile(r"FrameTransformMatrix\s*\{")
_ANIM_TICKS_RE = re.compile(r"(?m)^[ \t]*(?!template\b)AnimTicksPerSecond\s*\{([^}]*)\}")
_ANIM_SET_RE = re.compile(r"(?m)^[ \t]*(?!template\b)AnimationSet\s*([A-Za-z0-9_]*)\s*\{")
_ANIM_DECL_RE = re.compile(r"(?m)^[ \t]*(?!template\b)Animation\b[^{]*\{")
_ANIM_KEY_RE = re.compile(r"(?m)^[ \t]*(?!template\b)AnimationKey\b[^{]*\{")
_BONE_REF_RE = re.compile(r"\{\s*([A-Za-z0-9_]+)\s*\}")

BONE_SLOT_ALIASES: Dict[str, Tuple[str, ...]] = {
    "right_hand": ("Bip01_Prop1", "Bip01_R_Hand", "mixamorig:RightHand", "RightHand"),
    "left_hand": ("Bip01_Prop2", "Bip01_L_Hand", "mixamorig:LeftHand", "LeftHand"),
    "head": ("Bip01_Head", "mixamorig:Head", "Head"),
    "back": ("Bip01_Spine1", "Bip01_Spine2", "mixamorig:Spine2", "mixamorig:Spine1", "Spine2"),
    "spine": ("Bip01_Spine1", "Bip01_Spine", "mixamorig:Spine2", "mixamorig:Spine1", "Spine2"),
    "backpack": ("Bip01_BackPack", "Bip01_Spine1", "mixamorig:Spine2", "Spine2"),
}


# --- Helpers matemáticos puros (sem dependência de bpy) ---


def _matmul4(a: Sequence[Sequence[float]], b: Sequence[Sequence[float]]) -> List[List[float]]:
    out = [[0.0] * 4 for _ in range(4)]
    for i in range(4):
        for k in range(4):
            aik = a[i][k]
            if aik == 0.0:
                continue
            for j in range(4):
                out[i][j] += aik * b[k][j]
    return out


def dx_vec_to_blender(x: float, y: float, z: float) -> Tuple[float, float, float]:
    """Converte ponto/vetor DirectX Y-up `(x, y, z)` para Blender Z-up `(x, -z, y)`."""
    return (float(x), -float(z), float(y))


def dx_quat_to_blender(w: float, x: float, y: float, z: float) -> Tuple[float, float, float, float]:
    """Converte quaternion DirectX row-vector `(w, x, y, z)` para Blender Z-up `(w, x, y, z)`."""
    # Conjugado para column-vector: (w, -x, -y, -z); mudança de base C (x, -z, y) na parte vetorial
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    if norm < 1e-8:
        return (1.0, 0.0, 0.0, 0.0)
    nw, nx, ny, nz = w / norm, -x / norm, -y / norm, -z / norm
    return (nw, nx, -nz, ny)


def dx_rows_to_col_matrix_4x4(rows_16: Sequence[float]) -> List[List[float]]:
    """Converte 16 floats row-major do DirectX em matriz 4x4 column-major (lista de linhas)."""
    if len(rows_16) < 16:
        return [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]
    return [[float(rows_16[j * 4 + i]) for j in range(4)] for i in range(4)]


def dx_matrix_to_blender_rows(rows_16: Sequence[float]) -> List[float]:
    """Converte matriz 4x4 row-major DirectX em 16 floats row-major Blender (`C @ M_col @ C_inv`)."""
    m_col = dx_rows_to_col_matrix_4x4(rows_16)
    res = _matmul4(_matmul4(_C_ROWS, m_col), _C_INV_ROWS)
    return [res[r][c] for r in range(4) for c in range(4)]


# --- Parsing DirectX .X ASCII (Python puro) ---


def _extract_balanced(text: str, open_idx: int) -> Tuple[str, int]:
    depth = 0
    for i in range(open_idx, len(text)):
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_idx + 1 : i], i + 1
    raise ValueError("Chaves desbalanceadas no arquivo DirectX .X.")


def _read_x_text(x_path_or_text: str, is_text: bool = False) -> str:
    text = x_path_or_text if is_text else open(x_path_or_text, "r", encoding="latin-1").read()
    head = text[:32]
    if not _HEADER_TXT_RE.match(head):
        if head.lower().startswith("xof ") and "bin" in head.lower():
            raise ValueError("Formato DirectX .X binário não suportado pelo parser ASCII.")
        raise ValueError(f"Cabeçalho DirectX .X inválido: {head!r}")
    return text


def _parse_frames_recursive(
    body: str,
    parent_name: Optional[str],
    frames_out: Dict[str, Dict[str, Any]],
    frame_order: List[str],
) -> None:
    pos = 0
    while pos < len(body):
        m = _FRAME_DECL_RE.search(body, pos)
        if not m:
            break
        fname = m.group(1)
        open_idx = body.find("{", m.start())
        inner, end_idx = _extract_balanced(body, open_idx)
        pos = end_idx

        ftm_rows = [
            1.0, 0.0, 0.0, 0.0,
            0.0, 1.0, 0.0, 0.0,
            0.0, 0.0, 1.0, 0.0,
            0.0, 0.0, 0.0, 1.0,
        ]
        m_ftm = _FTM_DECL_RE.search(inner)
        if m_ftm:
            f_open = inner.find("{", m_ftm.start())
            f_body, _ = _extract_balanced(inner, f_open)
            nums = [float(x) for x in _FLOAT_RE.findall(f_body)]
            if len(nums) >= 16:
                ftm_rows = nums[:16]

        frames_out[fname] = {"name": fname, "parent": parent_name, "ftm_rows": ftm_rows}
        frame_order.append(fname)
        _parse_frames_recursive(inner, fname, frames_out, frame_order)


def parse_x_skinned_mesh(x_path_or_text: str, is_text: bool = False) -> Dict[str, Any]:
    """Faz parse completo de `.X` ASCII contendo `Frame`, `Mesh`, `UV` e `SkinWeights`."""
    text = _read_x_text(x_path_or_text, is_text=is_text)

    # 1. Árvore de frames (ossos)
    frames: Dict[str, Dict[str, Any]] = {}
    frame_order: List[str] = []
    _parse_frames_recursive(text, None, frames, frame_order)

    # 2. Malha principal (primeiro bloco `Mesh` não-template)
    m_mesh = _MESH_DECL_RE.search(text)
    if not m_mesh:
        raise ValueError("Bloco de dados 'Mesh' não encontrado no arquivo .X.")
    open_idx = text.find("{", m_mesh.start())
    mesh_body, _ = _extract_balanced(text, open_idx)

    m_nv = re.search(r"(\d+)\s*;", mesh_body)
    if not m_nv:
        raise ValueError("Contagem de vértices ausente no bloco 'Mesh'.")
    n_verts = int(m_nv.group(1))
    semi_pos = mesh_body.find(";;", m_nv.end())
    vert_chunk = mesh_body[m_nv.end() : semi_pos + 1] if semi_pos != -1 else mesh_body[m_nv.end() :]
    vert_nums = _FLOAT_RE.findall(vert_chunk)
    if len(vert_nums) < n_verts * 3:
        raise ValueError(f"Vértices insuficientes no bloco 'Mesh' ({len(vert_nums)} < {n_verts * 3}).")
    vertices = [
        (float(vert_nums[i * 3]), float(vert_nums[i * 3 + 1]), float(vert_nums[i * 3 + 2]))
        for i in range(n_verts)
    ]

    face_cursor = (semi_pos + 2) if semi_pos != -1 else m_nv.end()
    m_nf = re.search(r"(\d+)\s*;", mesh_body[face_cursor:])
    if not m_nf:
        raise ValueError("Contagem de faces ausente no bloco 'Mesh'.")
    n_faces_left = int(m_nf.group(1))
    face_cursor += m_nf.end()
    faces: List[Tuple[int, int, int]] = []
    for fm in re.finditer(r"(\d+)\s*;\s*([\d,\s]+)\s*;", mesh_body[face_cursor:]):
        k = int(fm.group(1))
        idxs = [int(t) for t in fm.group(2).split(",") if t.strip().isdigit()]
        if len(idxs) >= 3 and k >= 3:
            idxs = idxs[:k]
            for j in range(1, len(idxs) - 1):
                faces.append((idxs[0], idxs[j], idxs[j + 1]))
        n_faces_left -= 1
        if n_faces_left <= 0:
            break

    # 3. UVs (com inversão V -> 1 - V para padrão Blender/OBJ)
    uvs: List[Tuple[float, float]] = []
    m_uv = _UV_DECL_RE.search(mesh_body)
    uv_src = mesh_body if m_uv else text
    if m_uv is None:
        m_uv = _UV_DECL_RE.search(text)
    if m_uv:
        u_open = uv_src.find("{", m_uv.start())
        u_body, _ = _extract_balanced(uv_src, u_open)
        m_nuv = re.search(r"(\d+)\s*;", u_body)
        if m_nuv:
            n_uvs = int(m_nuv.group(1))
            uv_nums = _FLOAT_RE.findall(u_body[m_nuv.end() :])
            if len(uv_nums) >= n_uvs * 2:
                uvs = [(float(uv_nums[i * 2]), 1.0 - float(uv_nums[i * 2 + 1])) for i in range(n_uvs)]

    # 4. SkinWeights
    skin_weights: Dict[str, Dict[str, Any]] = {}
    search_pos = 0
    while search_pos < len(mesh_body):
        msw = _SKIN_DECL_RE.search(mesh_body, search_pos)
        if not msw:
            break
        sw_open = mesh_body.find("{", msw.start())
        sw_body, sw_end = _extract_balanced(mesh_body, sw_open)
        search_pos = sw_end
        m_name = re.search(r'"([^"]+)"\s*;', sw_body)
        if not m_name:
            continue
        bone_name = m_name.group(1).strip()
        rest = sw_body[m_name.end() :]
        m_cnt = re.search(r"(\d+)\s*;", rest)
        if not m_cnt:
            continue
        cnt = int(m_cnt.group(1))
        nums = [float(x) for x in _FLOAT_RE.findall(rest[m_cnt.end() :])]
        if cnt == 0:
            mat_rows = nums[-16:] if len(nums) >= 16 else [1.0 if i % 5 == 0 else 0.0 for i in range(16)]
            skin_weights[bone_name] = {"indices": [], "weights": [], "matrix_offset_rows": mat_rows}
            continue
        if len(nums) < cnt * 2 + 16:
            continue
        indices = [int(nums[i]) for i in range(cnt)]
        weights = [float(nums[cnt + i]) for i in range(cnt)]
        mat_rows = [float(nums[cnt * 2 + i]) for i in range(16)]
        skin_weights[bone_name] = {
            "indices": indices,
            "weights": weights,
            "matrix_offset_rows": mat_rows,
        }

    return {
        "frames": frames,
        "frame_order": frame_order,
        "vertices": vertices,
        "faces": faces,
        "uvs": uvs,
        "skin_weights": skin_weights,
    }


def _parse_animation_key_block(ak_body: str) -> Tuple[int, List[Tuple[int, Tuple[float, ...]]]]:
    m_type = re.search(r"(\d+)\s*;\s*(\d+)\s*;", ak_body)
    if not m_type:
        return -1, []
    key_type = int(m_type.group(1))
    n_keys = int(m_type.group(2))
    rest = ak_body[m_type.end() :]
    expected_len = {0: 4, 1: 3, 2: 3, 4: 16}.get(key_type)
    if expected_len is None or n_keys <= 0:
        return key_type, []

    entries: List[Tuple[int, Tuple[float, ...]]] = []
    # Cada entrada segue o formato: <tick>;<count>;<v0,v1,...>;;
    for km in re.finditer(r"(\d+)\s*;\s*(\d+)\s*;\s*([^;]+);", rest):
        tick = int(km.group(1))
        vals = tuple(float(v) for v in _FLOAT_RE.findall(km.group(3)))
        if len(vals) >= expected_len:
            entries.append((tick, vals[:expected_len]))
        if len(entries) >= n_keys:
            break
    entries.sort(key=lambda item: item[0])
    return key_type, entries


def parse_x_animation(x_path_or_text: str, is_text: bool = False) -> Dict[str, Any]:
    """Faz parse de um arquivo `.X` ASCII de animação (`AnimTicksPerSecond` + `AnimationSet`)."""
    text = _read_x_text(x_path_or_text, is_text=is_text)

    ticks_per_second = 4800
    mt = _ANIM_TICKS_RE.search(text)
    if mt:
        nums = _FLOAT_RE.findall(mt.group(1))
        if nums:
            ticks_per_second = max(1, int(float(nums[0])))

    set_name = "PZ_Action"
    ms = _ANIM_SET_RE.search(text)
    if ms:
        set_name = ms.group(1) or set_name
        s_open = text.find("{", ms.start())
        search_area, _ = _extract_balanced(text, s_open)
    else:
        search_area = text

    tracks: Dict[str, Dict[str, List[Tuple[int, Tuple[float, ...]]]]] = {}
    max_tick = 0
    pos = 0
    while pos < len(search_area):
        ma = _ANIM_DECL_RE.search(search_area, pos)
        if not ma:
            break
        a_open = search_area.find("{", ma.start())
        a_body, a_end = _extract_balanced(search_area, a_open)
        pos = a_end

        mb = _BONE_REF_RE.search(a_body)
        if not mb:
            continue
        bone_name = mb.group(1).strip()
        bone_track = tracks.setdefault(bone_name, {"R": [], "S": [], "T": [], "M": []})

        ak_pos = mb.end()
        while ak_pos < len(a_body):
            mk = _ANIM_KEY_RE.search(a_body, ak_pos)
            if not mk:
                break
            k_open = a_body.find("{", mk.start())
            k_body, k_end = _extract_balanced(a_body, k_open)
            ak_pos = k_end
            k_type, keys = _parse_animation_key_block(k_body)
            if not keys:
                continue
            max_tick = max(max_tick, keys[-1][0])
            slot = {0: "R", 1: "S", 2: "T", 4: "M"}.get(k_type)
            if slot:
                bone_track[slot] = keys

    return {
        "name": set_name,
        "ticks_per_second": ticks_per_second,
        "max_tick": max_tick,
        "tracks": tracks,
    }


# --- Interpolação pura para amostragem em ticks ---


def _interp_vec(keys: Sequence[Tuple[int, Tuple[float, ...]]], tick: float, default: Tuple[float, ...]) -> Tuple[float, ...]:
    if not keys:
        return default
    if tick <= keys[0][0]:
        return keys[0][1]
    if tick >= keys[-1][0]:
        return keys[-1][1]
    for i in range(len(keys) - 1):
        t0, v0 = keys[i]
        t1, v1 = keys[i + 1]
        if t0 <= tick <= t1:
            alpha = (tick - t0) / max(1e-6, float(t1 - t0))
            return tuple(v0[j] + (v1[j] - v0[j]) * alpha for j in range(len(v0)))
    return keys[-1][1]


def _interp_quat(keys: Sequence[Tuple[int, Tuple[float, ...]]], tick: float) -> "mathutils.Quaternion":
    if not keys:
        return mathutils.Quaternion((1.0, 0.0, 0.0, 0.0))

    def _to_q(vals: Tuple[float, ...]) -> "mathutils.Quaternion":
        w, x, y, z = vals[0], vals[1], vals[2], vals[3]
        # DirectX row-vector quaternion -> column-vector (conjugado)
        return mathutils.Quaternion((w, -x, -y, -z)).normalized()

    if tick <= keys[0][0]:
        return _to_q(keys[0][1])
    if tick >= keys[-1][0]:
        return _to_q(keys[-1][1])
    for i in range(len(keys) - 1):
        t0, v0 = keys[i]
        t1, v1 = keys[i + 1]
        if t0 <= tick <= t1:
            alpha = (tick - t0) / max(1e-6, float(t1 - t0))
            q0 = _to_q(v0)
            q1 = _to_q(v1)
            if q0.dot(q1) < 0.0:
                q1 = -q1
            return q0.slerp(q1, alpha)
    return _to_q(keys[-1][1])


def _mat4_from_dx_rows(rows_16: Sequence[float]) -> "mathutils.Matrix":
    return mathutils.Matrix((
        (rows_16[0], rows_16[1], rows_16[2], rows_16[3]),
        (rows_16[4], rows_16[5], rows_16[6], rows_16[7]),
        (rows_16[8], rows_16[9], rows_16[10], rows_16[11]),
        (rows_16[12], rows_16[13], rows_16[14], rows_16[15]),
    )).transposed()


def _c_matrix() -> "mathutils.Matrix":
    return mathutils.Matrix(_C_ROWS)


def _c_inv_matrix() -> "mathutils.Matrix":
    return mathutils.Matrix(_C_INV_ROWS)


# --- Construção e cache do rig Bip01 no Blender ---


def _build_mesh_object(name: str, parsed: Dict[str, Any], arm_obj: Any) -> Any:
    verts_bl = [dx_vec_to_blender(vx, vy, vz) for vx, vy, vz in parsed["vertices"]]
    faces = list(parsed["faces"])
    uvs = list(parsed["uvs"])

    me = bpy.data.meshes.new(f"{name}_Mesh")
    me.from_pydata(verts_bl, [], faces)
    me.update()

    if uvs and len(uvs) == len(verts_bl):
        uv_layer = me.uv_layers.new(name="UVMap")
        for poly in me.polygons:
            for li in poly.loop_indices:
                vi = me.loops[li].vertex_index
                uv_layer.data[li].uv = uvs[vi]

    obj = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(obj)
    obj.parent = arm_obj

    bone_names_set = {b.name for b in arm_obj.data.bones}
    for bname, sw in (parsed.get("skin_weights") or {}).items():
        if bname not in bone_names_set:
            continue
        vg = obj.vertex_groups.new(name=bname)
        for v_idx, weight in zip(sw["indices"], sw["weights"]):
            if 0 <= v_idx < len(verts_bl) and weight > 1e-5:
                vg.add([int(v_idx)], float(weight), "REPLACE")

    mod = obj.modifiers.new(name="Armature", type="ARMATURE")
    mod.object = arm_obj
    return obj


def _compute_rest_world_matrices_dx(parsed: Dict[str, Any]) -> Dict[str, "mathutils.Matrix"]:
    frames = parsed["frames"]
    order = parsed["frame_order"]
    sw = parsed["skin_weights"]

    ftm_world: Dict[str, mathutils.Matrix] = {}
    for fname in order:
        local_m = _mat4_from_dx_rows(frames[fname]["ftm_rows"])
        parent = frames[fname]["parent"]
        ftm_world[fname] = (ftm_world[parent] @ local_m) if (parent and parent in ftm_world) else local_m

    rest_world: Dict[str, mathutils.Matrix] = {}
    for fname in order:
        if fname in sw and len(sw[fname].get("matrix_offset_rows") or ()) >= 16:
            offset_m = _mat4_from_dx_rows(sw[fname]["matrix_offset_rows"])
            try:
                rest_world[fname] = offset_m.inverted()
                continue
            except ValueError:
                pass
        rest_world[fname] = ftm_world[fname]
    return rest_world


def _build_rig_objects_from_x(body_x_path: str, rig_name: str = "PZ_Bip01") -> Tuple[Any, Any]:
    parsed = parse_x_skinned_mesh(body_x_path, is_text=False)
    frames = parsed["frames"]
    order = parsed["frame_order"]
    rest_dx = _compute_rest_world_matrices_dx(parsed)

    c_mat = _c_matrix()
    c_inv = _c_inv_matrix()
    rest_bl = {name: (c_mat @ m @ c_inv) for name, m in rest_dx.items()}

    arm_data = bpy.data.armatures.new(f"{rig_name}_Data")
    arm_obj = bpy.data.objects.new(rig_name, arm_data)
    bpy.context.collection.objects.link(arm_obj)
    arm_obj["pz_rig_cache_version"] = RIG_CACHE_VERSION

    # Armazena FTM locais originais para nós sem track em animações
    arm_obj["pz_frame_order"] = list(order)
    arm_obj["pz_frame_parents"] = {fn: (frames[fn]["parent"] or "") for fn in order}
    arm_obj["pz_frame_ftms"] = {fn: list(frames[fn]["ftm_rows"]) for fn in order}
    arm_obj["pz_rest_world_bl"] = {fn: [float(v) for row in rest_bl[fn] for v in row] for fn in order}

    children_map: Dict[str, List[str]] = {fn: [] for fn in order}
    for fn in order:
        p = frames[fn]["parent"]
        if p and p in children_map:
            children_map[p].append(fn)

    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    edit_bones = arm_data.edit_bones
    created: Dict[str, Any] = {}
    for fn in order:
        eb = edit_bones.new(fn)
        m_bl = rest_bl[fn]
        head = m_bl.to_translation()
        child_list = children_map.get(fn) or []
        if child_list:
            dists = [(rest_bl[ch].to_translation() - head).length for ch in child_list]
            bone_len = max(0.025, min(0.35, min(dists) if dists else 0.06))
        else:
            bone_len = 0.05
        y_dir = (m_bl.to_3x3() @ mathutils.Vector((0.0, 1.0, 0.0))).normalized()
        eb.head = head
        eb.tail = head + y_dir * bone_len
        eb.matrix = m_bl
        eb.length = bone_len
        parent = frames[fn]["parent"]
        if parent and parent in created:
            eb.parent = created[parent]
        created[fn] = eb
    bpy.ops.object.mode_set(mode="OBJECT")

    body_mesh = _build_mesh_object(f"{rig_name}_Body", parsed, arm_obj)
    return arm_obj, body_mesh


def _get_rig_blend_path(gender: str = "male", cache_dir: Optional[str] = None) -> str:
    g = "female" if str(gender or "").strip().lower().startswith("f") else "male"
    eff_cache = str(cache_dir or os.environ.get("VF_PZ_ASSETS_CACHE_DIR") or DEFAULT_PZ_CACHE_DIR).strip()
    return os.path.join(eff_cache, "rigs_cache", f"pz_bip01_{g}.blend")


def ensure_pz_native_rig_blend(
    gender: str = "male",
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
    force_rebuild: bool = False,
) -> Optional[str]:
    """Constrói e salva cache `I:\\PZ-Assets-Blender\\rigs_cache\\pz_bip01_<gender>.blend`."""
    if bpy is None:
        raise RuntimeError("ensure_pz_native_rig_blend requer execução dentro do Blender.")
    g = "female" if str(gender or "").strip().lower().startswith("f") else "male"
    eff_game = str(game_dir or os.environ.get("VF_PZ_GAME_DIR") or DEFAULT_PZ_GAME_DIR).strip()
    body_name = "FemaleBody.x" if g == "female" else "MaleBody.x"
    body_x = os.path.join(eff_game, "media", "models_X", "Skinned", body_name)
    if not os.path.isfile(body_x):
        return None

    blend_path = _get_rig_blend_path(g, cache_dir=cache_dir)
    if not force_rebuild and os.path.isfile(blend_path) and os.path.getsize(blend_path) > 1024:
        return blend_path

    os.makedirs(os.path.dirname(blend_path), exist_ok=True)
    arm_obj, body_mesh = _build_rig_objects_from_x(body_x, rig_name=f"PZ_Bip01_{g}")
    tmp_blend = f"{blend_path}.tmp"
    bpy.data.libraries.write(tmp_blend, {arm_obj, body_mesh}, fake_user=True)
    os.replace(tmp_blend, blend_path)
    bpy.data.objects.remove(body_mesh, do_unlink=True)
    bpy.data.objects.remove(arm_obj, do_unlink=True)
    return blend_path


def load_pz_native_rig(
    gender: str = "male",
    game_dir: Optional[str] = None,
    cache_dir: Optional[str] = None,
) -> Optional[Tuple[Any, Any]]:
    """Carrega o rig `Bip01` (direto do cache `.blend` quando válido, ou reconstrói do `.X`)."""
    if bpy is None:
        raise RuntimeError("load_pz_native_rig requer execução dentro do Blender.")
    g = "female" if str(gender or "").strip().lower().startswith("f") else "male"
    blend_path = _get_rig_blend_path(g, cache_dir=cache_dir)
    if os.path.isfile(blend_path) and os.path.getsize(blend_path) > 1024:
        try:
            with bpy.data.libraries.load(blend_path, link=False) as (data_from, data_to):
                data_to.objects = list(data_from.objects)
            loaded_objs = [o for o in data_to.objects if o is not None]
            arm_obj = next((o for o in loaded_objs if o.type == "ARMATURE"), None)
            mesh_obj = next((o for o in loaded_objs if o.type == "MESH"), None)
            if arm_obj is not None and mesh_obj is not None and str(arm_obj.get("pz_rig_cache_version") or "") == RIG_CACHE_VERSION:
                for o in loaded_objs:
                    if o.name not in bpy.context.collection.objects:
                        bpy.context.collection.objects.link(o)
                return arm_obj, mesh_obj
            for o in loaded_objs:
                bpy.data.objects.remove(o, do_unlink=True)
        except Exception as exc:
            print(f"[pz_native_rig] Cache inválido, reconstruindo rig {g}: {exc}")

    eff_game = str(game_dir or os.environ.get("VF_PZ_GAME_DIR") or DEFAULT_PZ_GAME_DIR).strip()
    body_name = "FemaleBody.x" if g == "female" else "MaleBody.x"
    body_x = os.path.join(eff_game, "media", "models_X", "Skinned", body_name)
    if not os.path.isfile(body_x):
        return None
    arm_obj, mesh_obj = _build_rig_objects_from_x(body_x, rig_name=f"PZ_Bip01_{g}")
    try:
        os.makedirs(os.path.dirname(blend_path), exist_ok=True)
        tmp_blend = f"{blend_path}.tmp"
        bpy.data.libraries.write(tmp_blend, {arm_obj, mesh_obj}, fake_user=True)
        os.replace(tmp_blend, blend_path)
    except Exception:
        pass
    return arm_obj, mesh_obj


def _mat4_from_flat(vals: Sequence[float]) -> "mathutils.Matrix":
    return mathutils.Matrix((
        (vals[0], vals[1], vals[2], vals[3]),
        (vals[4], vals[5], vals[6], vals[7]),
        (vals[8], vals[9], vals[10], vals[11]),
        (vals[12], vals[13], vals[14], vals[15]),
    ))


def _bake_pz_x_action(
    armature_obj: Any,
    anim_x_path: str,
    strip_root_motion: bool = True,
    target_fps: int = 24,
    duration_frames: int = 48,
    frame_offset: int = 0,
    action_prefix: str = "PZ_",
    lock_standing_height: bool = False,
) -> Tuple[Any, int, int, int]:
    """Lê um `.X` oficial de `media/anims_X/` e grava uma Slotted Action sem vinculá-la ao NLA."""
    parsed = parse_x_animation(anim_x_path, is_text=False)
    tps = max(1, int(parsed["ticks_per_second"] or 4800))
    max_tick = max(0, int(parsed["max_tick"] or 0))
    tracks = parsed["tracks"]

    frame_order = list(armature_obj.get("pz_frame_order") or [b.name for b in armature_obj.data.bones])
    frame_parents = dict(armature_obj.get("pz_frame_parents") or {})
    frame_ftms = dict(armature_obj.get("pz_frame_ftms") or {})
    rest_world_raw = dict(armature_obj.get("pz_rest_world_bl") or {})

    rest_world_bl: Dict[str, mathutils.Matrix] = {}
    for fn in frame_order:
        if fn in rest_world_raw and len(rest_world_raw[fn]) >= 16:
            rest_world_bl[fn] = _mat4_from_flat(rest_world_raw[fn])
        else:
            bone = armature_obj.data.bones.get(fn)
            rest_world_bl[fn] = bone.matrix_local.copy() if bone else mathutils.Matrix.Identity(4)

    rest_local_bl: Dict[str, mathutils.Matrix] = {}
    for fn in frame_order:
        p = frame_parents.get(fn) or ""
        if p and p in rest_world_bl:
            rest_local_bl[fn] = rest_world_bl[p].inverted() @ rest_world_bl[fn]
        else:
            rest_local_bl[fn] = rest_world_bl[fn].copy()

    raw_dur_sec = (max_tick / float(tps)) if max_tick > 0 else 1.0
    raw_frames = max(2, int(round(raw_dur_sec * target_fps)) + 1)
    sample_frames = min(max(2, raw_frames), max(24, min(48, int(duration_frames))))
    cycle_frames = mixamo_utils.compute_cyclic_loop_frames((1.0, float(raw_frames)), target_min=24, target_max=48, fallback=sample_frames)
    num_frames = max(2, min(48, sample_frames))

    action = bpy.data.actions.new(name=f"{action_prefix}{os.path.splitext(os.path.basename(anim_x_path))[0]}")
    ad = armature_obj.animation_data_create()
    ad.action = action
    for pb in armature_obj.pose.bones:
        pb.rotation_mode = "QUATERNION"

    c_mat = _c_matrix()
    c_inv = _c_inv_matrix()
    root_t0: Dict[str, Tuple[float, float, float]] = {}

    # Rede de segurança anti-flutuação/sentar: para animações em pé, garante altura mínima do Bip01 >= 0.45
    standing_z_offset = 0.0
    if lock_standing_height:
        bip_tr = tracks.get("Bip01") or {}
        bip_ts = bip_tr.get("T") or []
        if bip_ts:
            min_t2 = min(float(item[1][2]) for item in bip_ts if isinstance(item, (list, tuple)) and len(item) == 2 and len(item[1]) >= 3)
            if min_t2 < 0.45:
                standing_z_offset = 0.50 - min_t2

    eff_offset = int(frame_offset or 0)
    span_f = max(1, num_frames - 1)
    for f in range(1, num_frames + 1):
        shifted = ((f - 1 + eff_offset) % span_f) if (num_frames > 2 and eff_offset) else (f - 1)
        tick = (shifted / float(span_f)) * max_tick if max_tick > 0 else 0.0
        world_dx: Dict[str, mathutils.Matrix] = {}
        world_bl: Dict[str, mathutils.Matrix] = {}

        for fn in frame_order:
            tr = tracks.get(fn)
            if tr and tr.get("M"):
                m_local = _mat4_from_dx_rows(tr["M"][0][1])
            elif tr and (tr.get("R") or tr.get("S") or tr.get("T")):
                q = _interp_quat(tr["R"], tick)
                s = _interp_vec(tr["S"], tick, (1.0, 1.0, 1.0))
                t = _interp_vec(tr["T"], tick, (0.0, 0.0, 0.0))
                if strip_root_motion and fn in ("Bip01", "Bip01_Pelvis"):
                    if fn not in root_t0:
                        root_t0[fn] = (float(t[0]), float(t[1]), float(t[2]))
                    t2 = float(t[2]) + (standing_z_offset if fn == "Bip01" else 0.0)
                    t = (root_t0[fn][0], root_t0[fn][1], t2)
                m_local = (
                    mathutils.Matrix.Translation(t)
                    @ q.to_matrix().to_4x4()
                    @ mathutils.Matrix.Diagonal((s[0], s[1], s[2], 1.0))
                )
            else:
                ftm = frame_ftms.get(fn)
                m_local = _mat4_from_dx_rows(ftm) if ftm else mathutils.Matrix.Identity(4)

            p = frame_parents.get(fn) or ""
            world_dx[fn] = (world_dx[p] @ m_local) if (p and p in world_dx) else m_local
            world_bl[fn] = c_mat @ world_dx[fn] @ c_inv

        for fn in frame_order:
            pb = armature_obj.pose.bones.get(fn)
            if pb is None:
                continue
            p = frame_parents.get(fn) or ""
            pose_local = (world_bl[p].inverted() @ world_bl[fn]) if (p and p in world_bl) else world_bl[fn]
            basis = rest_local_bl[fn].inverted() @ pose_local
            loc, rot, scl = basis.decompose()
            pb.location = loc
            pb.rotation_quaternion = rot
            pb.scale = scl
            pb.keyframe_insert(data_path="location", frame=f)
            pb.keyframe_insert(data_path="rotation_quaternion", frame=f)
            pb.keyframe_insert(data_path="scale", frame=f)

    bones_anim = len([b for b in frame_order if b in tracks])
    return action, num_frames, cycle_frames, bones_anim


_STANDING_SPAN: Dict[str, float] = {}


def standing_body_span(armature_obj: Any, body_mesh: Any, anim_x_path: str, gender: str = "male") -> float:
    """Altura do corpo em pé (`Bob_Idle`), usada como referência única de escala para qualquer pose."""
    key = str(gender or "male").lower()
    if key in _STANDING_SPAN:
        return _STANDING_SPAN[key]
    idle_x = os.path.join(os.path.dirname(os.path.dirname(str(anim_x_path))), "Bob", "Bob_Idle.X")
    if not os.path.isfile(idle_x):
        idle_x = str(anim_x_path)
    action, _n, _c, _b = _bake_pz_x_action(armature_obj, idle_x, duration_frames=24, action_prefix="PZSpan_")
    bpy.context.scene.frame_set(1)
    bpy.context.view_layer.update()
    ev = body_mesh.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = ev.to_mesh()
    zs = [(ev.matrix_world @ v.co).z for v in mesh.vertices]
    ev.to_mesh_clear()
    armature_obj.animation_data.action = None
    bpy.data.actions.remove(action)
    span = max(zs) - min(zs) if zs else 0.9
    _STANDING_SPAN[key] = span
    return span


def apply_pz_x_animation(
    armature_obj: Any,
    anim_x_path: str,
    strip_root_motion: bool = True,
    target_fps: int = 24,
    duration_frames: int = 48,
    use_nla: bool = True,
    frame_offset: int = 0,
) -> Dict[str, Any]:
    """Lê um `.X` oficial de `media/anims_X/` e grava uma Slotted Action no `Bip01`."""
    if bpy is None:
        raise RuntimeError("apply_pz_x_animation requer execução dentro do Blender.")
    action, num_frames, cycle_frames, bones_anim = _bake_pz_x_action(
        armature_obj,
        anim_x_path,
        strip_root_motion=strip_root_motion,
        target_fps=target_fps,
        duration_frames=duration_frames,
        frame_offset=frame_offset,
    )
    repeats = mixamo_utils.bind_action_to_armature(
        armature_obj,
        action,
        duration_frames=max(2, duration_frames),
        use_nla=use_nla,
    )
    bpy.context.scene.frame_set(1)
    bpy.context.view_layer.update()
    return {
        "action": action,
        "action_cycle_frames": min(48, max(24, num_frames if 24 <= num_frames <= 48 else cycle_frames)),
        "bones_animated": bones_anim,
        "nla_repeats": repeats,
    }


def apply_pz_x_multibeat_animations(
    armature_obj: Any,
    beat_anims: Sequence[Dict[str, Any]],
    target_fps: int = 24,
    total_frames: int = 96,
    blend_frames: int = 7,
) -> Dict[str, Any]:
    """Empilha 2..3 Actions `Bip01` no NLA com `blend_in` suave entre etapas (`beats`)."""
    if bpy is None:
        raise RuntimeError("apply_pz_x_multibeat_animations requer execução dentro do Blender.")
    valid = [b for b in (beat_anims or ()) if isinstance(b, dict) and b.get("anim_path") and os.path.isfile(str(b["anim_path"]))]
    if not valid:
        raise RuntimeError("Nenhuma animação válida fornecida em beat_anims.")

    ad = armature_obj.animation_data_create()
    # Limpa tracks antigas se existirem
    for old_tr in list(ad.nla_tracks):
        ad.nla_tracks.remove(old_tr)

    actions_created = []
    strip_repeats: List[float] = []
    for idx, b in enumerate(valid):
        s_f = max(1, int(b.get("start_frame") or 1))
        e_f = max(s_f + 2, int(b.get("end_frame") or total_frames))
        is_one_shot = bool(b.get("one_shot", False))
        lock_standing = bool(b.get("lock_standing_height", False))
        # Estende um pouco a strip anterior para crossfade contínuo com a próxima track
        if idx < len(valid) - 1:
            e_f = min(total_frames, e_f + blend_frames)
        act, num_f, _cyc, _bones = _bake_pz_x_action(
            armature_obj,
            str(b["anim_path"]),
            strip_root_motion=True,
            target_fps=target_fps,
            duration_frames=48,
            action_prefix=f"PZB{idx}_",
            lock_standing_height=lock_standing,
        )
        actions_created.append(act)

        # Remove atribuição direta antes de empilhar no NLA (evita sobrescrever blends)
        ad.action = None
        track = ad.nla_tracks.new()
        track.name = f"Beat_{idx:02d}"
        strip = track.strips.new(act.name, start=s_f, action=act)
        if hasattr(strip, "action_slot") and getattr(act, "slots", None) and len(act.slots) > 0:
            try:
                strip.action_slot = act.slots[0]
            except Exception:
                pass
        act_len = max(1.0, float(act.frame_range[1] - act.frame_range[0]) or float(num_f))
        span = float(max(2, e_f - s_f))
        if is_one_shot:
            # Ação one-shot NUNCA repete: estica suavemente para cobrir o beat e segura o último frame
            strip.repeat = 1.0
            strip.scale = max(0.70, min(1.80, span / act_len))
            strip_repeats.append(1.0)
        else:
            rep = max(1.0, span / act_len)
            strip.repeat = rep
            strip_repeats.append(round(float(rep), 3))
        strip.blend_type = "REPLACE"
        strip.extrapolation = "HOLD_FORWARD" if idx == len(valid) - 1 else "NOTHING"
        if idx > 0:
            strip.blend_in = min(float(blend_frames), max(2.0, span * 0.3))

    ad.action = None
    bpy.context.scene.frame_set(1)
    bpy.context.view_layer.update()
    return {
        "action": actions_created[0],
        "actions_count": len(actions_created),
        "action_cycle_frames": int(total_frames),
        "nla_tracks": len(valid),
        "strip_repeats": strip_repeats,
    }


def attach_pz_skinned_clothing(
    armature_obj: Any,
    cloth_x_path: str,
    texture_png_path: Optional[str] = None,
    rim_color=(0.45, 0.70, 1.0, 1.0),
    rim_strength: float = 0.14,
    tint_color: Optional[Tuple[float, ...]] = None,
) -> Optional[Any]:
    """Importa uma roupa/cabelo/barba/mochila `.X` skinned e acopla ao mesmo `Armature` `Bip01`."""
    if bpy is None or armature_obj is None or not cloth_x_path or not os.path.isfile(cloth_x_path):
        return None
    try:
        parsed = parse_x_skinned_mesh(cloth_x_path, is_text=False)
        cloth_name = f"PZCloth_{os.path.splitext(os.path.basename(cloth_x_path))[0]}"
        cloth_obj = _build_mesh_object(cloth_name, parsed, armature_obj)
        has_tex = bool(texture_png_path and os.path.isfile(texture_png_path))
        mixamo_utils.apply_pz_cutscene_style(
            [cloth_obj],
            role="survivor",
            skin_png_path=texture_png_path if has_tex else None,
            is_pz_native_mesh=bool(has_tex or tint_color is not None),
            rim_color=rim_color,
            rim_strength=rim_strength,
            tint_color=tint_color,
        )
        return cloth_obj
    except Exception as exc:
        print(f"[pz_native_rig] Aviso ao acoplar roupa 3D '{cloth_x_path}': {exc}")
        return None


def attach_pz_static_x_to_bone(
    armature_obj: Any,
    x_path: str,
    bone_slot: str = "head",
    texture_png_path: Optional[str] = None,
    tint_color: Optional[Tuple[float, ...]] = None,
    rim_color=(0.45, 0.70, 1.0, 1.0),
    rim_strength: float = 0.14,
) -> Optional[Any]:
    """Importa um `.X` estático (chapéu/capacete/arma) e vincula 100% ao osso `Bip01_*` via skinning rígido."""
    if bpy is None or armature_obj is None or not x_path or not os.path.isfile(x_path):
        return None
    try:
        parsed = parse_x_skinned_mesh(x_path, is_text=False)
        bone_names = {b.name for b in armature_obj.data.bones}
        candidates = BONE_SLOT_ALIASES.get(str(bone_slot or "head").strip().lower(), (bone_slot,))
        chosen = next((c for c in candidates if c in bone_names), None)
        if not chosen:
            return None

        rest_world_raw = dict(armature_obj.get("pz_rest_world_bl") or {})
        if chosen in rest_world_raw and len(rest_world_raw[chosen]) >= 16:
            bone_m = _mat4_from_flat(rest_world_raw[chosen])
        else:
            bone = armature_obj.data.bones.get(chosen)
            bone_m = bone.matrix_local.copy() if bone else mathutils.Matrix.Identity(4)

        verts_bl = [bone_m @ mathutils.Vector(dx_vec_to_blender(x, y, z)) for (x, y, z) in parsed["vertices"]]
        faces = parsed["faces"]
        uvs = parsed["uvs"]
        name = f"PZProp_{os.path.splitext(os.path.basename(x_path))[0]}"
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(verts_bl, [], faces)
        mesh.update()

        if uvs and len(uvs) == len(verts_bl):
            uv_layer = mesh.uv_layers.new(name="UVMap")
            for poly in mesh.polygons:
                for loop_idx in poly.loop_indices:
                    v_idx = mesh.loops[loop_idx].vertex_index
                    uv_layer.data[loop_idx].uv = uvs[v_idx]

        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
        obj.parent = armature_obj

        vg = obj.vertex_groups.new(name=chosen)
        if verts_bl:
            vg.add(list(range(len(verts_bl))), 1.0, "REPLACE")
        mod = obj.modifiers.new(name="Armature", type="ARMATURE")
        mod.object = armature_obj

        has_tex = bool(texture_png_path and os.path.isfile(texture_png_path))
        mixamo_utils.apply_pz_cutscene_style(
            [obj],
            role="survivor",
            skin_png_path=texture_png_path if has_tex else None,
            is_pz_native_mesh=bool(has_tex or tint_color is not None),
            rim_color=rim_color,
            rim_strength=rim_strength,
            tint_color=tint_color,
        )
        return obj
    except Exception as exc:
        print(f"[pz_native_rig] Aviso ao acoplar prop estático '{x_path}': {exc}")
        return None


def attach_pz_procedural_extinguisher(
    armature_obj: Any,
    bone_slot: str = "right_hand",
    rim_color=(0.45, 0.70, 1.0, 1.0),
) -> Optional[Any]:
    """Cria extintor de incêndio 3D procedural (cilindro vermelho, válvula e mangueira) no osso da mão."""
    if bpy is None or armature_obj is None:
        return None
    try:
        bone_names = {b.name for b in armature_obj.data.bones}
        candidates = BONE_SLOT_ALIASES.get(str(bone_slot or "right_hand").strip().lower(), (bone_slot,))
        chosen = next((c for c in candidates if c in bone_names), None)
        if not chosen:
            return None

        rest_world_raw = dict(armature_obj.get("pz_rest_world_bl") or {})
        if chosen in rest_world_raw and len(rest_world_raw[chosen]) >= 16:
            bone_m = _mat4_from_flat(rest_world_raw[chosen])
        else:
            bone = armature_obj.data.bones.get(chosen)
            bone_m = bone.matrix_local.copy() if bone else mathutils.Matrix.Identity(4)

        parts = []
        # Corpo cilíndrico vermelho vertical (~0.26u altura, proporcional à mão do personagem)
        bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.055, depth=0.26, location=(0.0, 0.0, -0.08))
        body = bpy.context.active_object
        parts.append((body, (0.76, 0.08, 0.06, 1.0), 0.36))

        # Cúpula superior vermelha
        bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=0.054, location=(0.0, 0.0, 0.05))
        dome = bpy.context.active_object
        dome.scale = (1.0, 1.0, 0.65)
        parts.append((dome, (0.76, 0.08, 0.06, 1.0), 0.36))

        # Válvula / gatilho preto no topo
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, 0.10))
        valve = bpy.context.active_object
        valve.scale = (0.036, 0.078, 0.036)
        parts.append((valve, (0.08, 0.08, 0.09, 1.0), 0.50))

        # Bico / mangueira preta apontando para frente
        bpy.ops.mesh.primitive_cylinder_add(vertices=10, radius=0.014, depth=0.14, location=(0.0, 0.085, 0.075))
        nozzle = bpy.context.active_object
        nozzle.rotation_euler = (math.radians(82.0), 0.0, 0.0)
        parts.append((nozzle, (0.06, 0.06, 0.07, 1.0), 0.55))

        for idx, (p_obj, rgba, rough) in enumerate(parts):
            mat_name = f"PZExtMat_{'Red' if idx < 2 else 'Dark'}"
            mat = bpy.data.materials.get(mat_name)
            if mat is None:
                mat = bpy.data.materials.new(name=mat_name)
                mat.use_nodes = True
                bsdf = mat.node_tree.nodes.get("Principled BSDF")
                if bsdf:
                    bsdf.inputs["Base Color"].default_value = rgba
                    bsdf.inputs["Roughness"].default_value = rough
                    if "Metallic" in bsdf.inputs:
                        bsdf.inputs["Metallic"].default_value = 0.25 if idx < 2 else 0.1
            p_obj.data.materials.clear()
            p_obj.data.materials.append(mat)
            bpy.ops.object.select_all(action="DESELECT")
            p_obj.select_set(True)
            bpy.context.view_layer.objects.active = p_obj
            bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)

        bpy.ops.object.select_all(action="DESELECT")
        for p_obj, _, _ in parts:
            p_obj.select_set(True)
        bpy.context.view_layer.objects.active = parts[0][0]
        bpy.ops.object.join()
        ext_obj = bpy.context.active_object
        ext_obj.name = "PZProp_ProceduralExtinguisher"

        # Posiciona verticalmente no mundo na posição real da mão (ignora rotação lateral de Bip01_Prop1)
        hand_pos = bone_m.to_translation()
        for v in ext_obj.data.vertices:
            v.co = hand_pos + mathutils.Vector((v.co.x, v.co.y, v.co.z))
        ext_obj.data.update()
        ext_obj.location = (0.0, 0.0, 0.0)
        ext_obj.rotation_euler = (0.0, 0.0, 0.0)
        ext_obj.parent = armature_obj

        vg = ext_obj.vertex_groups.new(name=chosen)
        if ext_obj.data.vertices:
            vg.add(list(range(len(ext_obj.data.vertices))), 1.0, "REPLACE")
        mod = ext_obj.modifiers.new(name="Armature", type="ARMATURE")
        mod.object = armature_obj
        if hasattr(ext_obj, "visible_shadow"):
            ext_obj.visible_shadow = False
        return ext_obj
    except Exception as exc:
        print(f"[pz_native_rig] Aviso ao criar extintor procedural: {exc}")
        return None


def import_and_pzify_custom_glb(
    glb_path: str,
    target_size: float = 0.38,
    max_tris: int = 8000,
    center_bottom: bool = False,
    name_prefix: str = "PZCustomGLB",
) -> Optional[Any]:
    """Importa `.glb` externo (TRELLIS.2) e normaliza para o estilo fosco low-poly do Project Zomboid."""
    if bpy is None or not glb_path or not os.path.isfile(glb_path):
        return None
    before_objs = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=glb_path)
    new_objs = [o for o in bpy.data.objects if o not in before_objs]
    meshes = [o for o in new_objs if o.type == "MESH"]
    non_meshes = [o for o in new_objs if o.type != "MESH"]
    if not meshes:
        for o in non_meshes:
            bpy.data.objects.remove(o, do_unlink=True)
        return None

    # Aplica transformações em cada malha e junta em um único objeto limpo
    bpy.ops.object.select_all(action="DESELECT")
    for m_obj in meshes:
        m_obj.parent = None
        m_obj.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    if len(meshes) > 1:
        bpy.ops.object.join()
    obj = bpy.context.active_object
    obj.name = f"{name_prefix}_{os.path.splitext(os.path.basename(glb_path))[0]}"
    for o in non_meshes:
        bpy.data.objects.remove(o, do_unlink=True)

    # Normaliza dimensões e pivô
    verts = [v.co for v in obj.data.vertices]
    if verts:
        xs = [v.x for v in verts]
        ys = [v.y for v in verts]
        zs = [v.z for v in verts]
        cx = (min(xs) + max(xs)) * 0.5
        cy = (min(ys) + max(ys)) * 0.5
        cz = min(zs) if center_bottom else ((min(zs) + max(zs)) * 0.5)
        span = max(0.001, max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)))
        scale_f = float(target_size) / span
        for v in obj.data.vertices:
            v.co = (v.co - mathutils.Vector((cx, cy, cz))) * scale_f
        obj.data.update()

    # Decimate suave se exceder max_tris (performance EEVEE + estética low-poly PZ)
    tri_count = sum(max(1, len(p.vertices) - 2) for p in obj.data.polygons)
    if tri_count > max_tris and max_tris > 100:
        mod = obj.modifiers.new(name="PZDecimate", type="DECIMATE")
        mod.ratio = max(0.05, min(1.0, float(max_tris) / float(tri_count)))
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=mod.name)

    # Força materiais PBR foscos compatíveis com Knox Country (Roughness >= 0.84, Specular <= 0.25)
    for mat in obj.data.materials:
        if mat is None or not mat.use_nodes or mat.node_tree is None:
            continue
        nt = mat.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            continue
        r_inp = bsdf.inputs.get("Roughness")
        if r_inp is not None:
            if r_inp.is_linked:
                src_sock = r_inp.links[0].from_socket
                nt.links.remove(r_inp.links[0])
                mx = nt.nodes.new("ShaderNodeMath")
                mx.operation = "MAXIMUM"
                mx.inputs[1].default_value = 0.84
                nt.links.new(src_sock, mx.inputs[0])
                nt.links.new(mx.outputs["Value"], r_inp)
            else:
                r_inp.default_value = max(0.84, float(r_inp.default_value))
        sp_inp = bsdf.inputs.get("Specular IOR Level")
        if sp_inp is not None and not sp_inp.is_linked:
            sp_inp.default_value = min(0.25, float(sp_inp.default_value))
        m_inp = bsdf.inputs.get("Metallic")
        if m_inp is not None and not m_inp.is_linked:
            m_inp.default_value = min(0.15, float(m_inp.default_value))

    if hasattr(obj, "visible_shadow"):
        obj.visible_shadow = False
    return obj


def attach_pz_custom_glb_to_bone(
    armature_obj: Any,
    glb_path: str,
    bone_slot: str = "right_hand",
    target_size: float = 0.38,
) -> Optional[Any]:
    """Importa um `.glb` customizado (TRELLIS.2), PZ-ifica e acopla ao osso `Bip01_Prop1`."""
    if bpy is None or armature_obj is None or not glb_path or not os.path.isfile(glb_path):
        return None
    try:
        bone_names = {b.name for b in armature_obj.data.bones}
        candidates = BONE_SLOT_ALIASES.get(str(bone_slot or "right_hand").strip().lower(), (bone_slot,))
        chosen = next((c for c in candidates if c in bone_names), None)
        if not chosen:
            return None
        prop_obj = import_and_pzify_custom_glb(
            glb_path,
            target_size=target_size,
            max_tris=8000,
            center_bottom=False,
            name_prefix="PZHandGLB",
        )
        if prop_obj is None:
            return None

        rest_world_raw = dict(armature_obj.get("pz_rest_world_bl") or {})
        if chosen in rest_world_raw and len(rest_world_raw[chosen]) >= 16:
            bone_m = _mat4_from_flat(rest_world_raw[chosen])
        else:
            bone = armature_obj.data.bones.get(chosen)
            bone_m = bone.matrix_local.copy() if bone else mathutils.Matrix.Identity(4)
        hand_pos = bone_m.to_translation()
        for v in prop_obj.data.vertices:
            v.co = hand_pos + v.co
        prop_obj.data.update()
        prop_obj.parent = armature_obj
        vg = prop_obj.vertex_groups.new(name=chosen)
        if prop_obj.data.vertices:
            vg.add(list(range(len(prop_obj.data.vertices))), 1.0, "REPLACE")
        mod = prop_obj.modifiers.new(name="Armature", type="ARMATURE")
        mod.object = armature_obj
        if hasattr(prop_obj, "visible_shadow"):
            prop_obj.visible_shadow = False
        return prop_obj
    except Exception as exc:
        print(f"[pz_native_rig] Aviso ao acoplar prop GLB '{glb_path}': {exc}")
        return None


def attach_pz_character_gear(
    armature_obj: Any,
    gear: Optional[Dict[str, Any]],
    rim_color=(0.45, 0.70, 1.0, 1.0),
    rim_strength: float = 0.14,
) -> List[Any]:
    """Acopla `hair`, `beard`, `hat`, `backpack` e `hand_item` ao rig `Bip01`."""
    if bpy is None or armature_obj is None or not isinstance(gear, dict):
        return []
    attached: List[Any] = []
    slot_order = ("hair", "beard", "hat", "backpack", "hand_item")
    for slot in slot_order:
        entry = gear.get(slot)
        if not isinstance(entry, dict):
            continue
        custom_glb = str(entry.get("custom_glb_path") or "").strip()
        if custom_glb and os.path.isfile(custom_glb):
            bone_slot = str(entry.get("bone_slot") or "right_hand")
            glb_obj = attach_pz_custom_glb_to_bone(
                armature_obj,
                custom_glb,
                bone_slot=bone_slot,
                target_size=float(entry.get("target_size") or 0.38),
            )
            if glb_obj is not None:
                attached.append(glb_obj)
            continue
        if str(entry.get("procedural") or "").strip().lower() == "extinguisher":
            bone_slot = str(entry.get("bone_slot") or "right_hand")
            ext_obj = attach_pz_procedural_extinguisher(
                armature_obj,
                bone_slot=bone_slot,
                rim_color=rim_color,
            )
            if ext_obj is not None:
                attached.append(ext_obj)
            continue
        m_path = str(entry.get("model_path") or "").strip()
        if not m_path or not os.path.isfile(m_path):
            continue
        tex_path = str(entry.get("texture_path") or "").strip() or None
        tint = entry.get("tint_color")
        tint_tuple = tuple(tint) if isinstance(tint, (list, tuple)) and len(tint) >= 3 else None
        is_skinned = bool(entry.get("is_skinned", False))
        bone_slot = str(entry.get("bone_slot") or ("right_hand" if slot == "hand_item" else "backpack" if slot == "backpack" else "head"))

        obj = None
        if is_skinned:
            obj = attach_pz_skinned_clothing(
                armature_obj,
                m_path,
                texture_png_path=tex_path,
                rim_color=rim_color,
                rim_strength=rim_strength,
                tint_color=tint_tuple,
            )
        if obj is None:
            obj = attach_pz_static_x_to_bone(
                armature_obj,
                m_path,
                bone_slot=bone_slot,
                texture_png_path=tex_path,
                tint_color=tint_tuple,
                rim_color=rim_color,
                rim_strength=rim_strength,
            )
        if obj is not None:
            attached.append(obj)
    return attached


def attach_pz_prop_to_bone(
    armature_obj: Any,
    prop_obj: Any,
    bone_slot: str = "right_hand",
    scale: float = 0.35,
    offset=(0.0, 0.0, 0.0),
) -> Optional[str]:
    """Acopla um prop ao osso certo suportando tanto `Bip01_*` (PZ nativo) quanto `mixamorig:*`."""
    if bpy is None or armature_obj is None or prop_obj is None:
        return None
    bone_names = {b.name for b in armature_obj.data.bones}
    candidates = BONE_SLOT_ALIASES.get(str(bone_slot or "right_hand").strip().lower(), (bone_slot,))
    chosen = next((c for c in candidates if c in bone_names), None)
    if not chosen:
        return None
    prop_obj.parent = armature_obj
    prop_obj.parent_type = "BONE"
    prop_obj.parent_bone = chosen
    prop_obj.location = offset
    prop_obj.scale = (scale, scale, scale)
    return chosen
