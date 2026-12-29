"""Utilitários de retargeting Mixamo (.fbx), normalização de ossos e trava In Place.

Compatível com Blender 4.4+/5.x (Slotted/Layered Actions via layers/strips/channelbags)
e com fallback legado (`action.fcurves`). As funções puras podem ser importadas fora do
Blender (ex.: em testes unitários no `.venv`) sem exigir `bpy`.
"""

import math
import os
import re
from typing import Any, Iterable, List, Optional, Sequence, Tuple

try:
    import bpy  # type: ignore
except ImportError:  # pragma: no cover - usado apenas fora do Blender
    bpy = None

DEFAULT_ACTION_PRIORITY = "walk|idle|run|attack"
_POSE_BONE_PATH_RE = re.compile(r'^(pose\.bones\[")([^"]+)("].*)$')
_MIXAMO_PREFIX_RE = re.compile(r"^(mixamorig\d*:)(.+)$", re.IGNORECASE)


def detect_armature_bone_prefix(bone_names: Iterable[str]) -> str:
    """Detecta o prefixo de ossos do Armature de destino (ex.: 'mixamorig:', 'mixamorig1:', '')."""
    names = [str(n or "") for n in bone_names if n]
    for name in names:
        if name.lower().endswith("hips"):
            m = _MIXAMO_PREFIX_RE.match(name)
            return m.group(1) if m else ""
    for name in names:
        m = _MIXAMO_PREFIX_RE.match(name)
        if m:
            return m.group(1)
    return ""


def normalize_mixamo_bone_datapath(data_path: str, target_prefix: str) -> str:
    """Reescreve prefixo Mixamo no data_path de F-Curve para casar com o Armature destino.

    Ex.: `pose.bones["mixamorig1:Hips"].location` -> `pose.bones["mixamorig:Hips"].location`.
    """
    path = str(data_path or "")
    match = _POSE_BONE_PATH_RE.match(path)
    if not match:
        return path
    head, bone_name, tail = match.groups()
    pref_match = _MIXAMO_PREFIX_RE.match(bone_name)
    bare_name = pref_match.group(2) if pref_match else bone_name
    if pref_match is None and not target_prefix:
        return path
    if pref_match is None and bare_name.lower() not in {
        "hips", "spine", "spine1", "spine2", "neck", "head",
    } and not bare_name.startswith(("Left", "Right")):
        return path
    new_bone = f"{target_prefix}{bare_name}"
    return f"{head}{new_bone}{tail}"


def iter_action_fcurves(action: Any) -> List[Any]:
    """Retorna todas as F-Curves de uma Action (Blender 5.x Slotted + legado)."""
    if action is None:
        return []
    fcurves: List[Any] = []
    seen = set()

    # Blender 4.4+/5.x Layered/Slotted Actions
    layers = getattr(action, "layers", None)
    if layers:
        for layer in layers:
            for strip in getattr(layer, "strips", ()):
                for bag in getattr(strip, "channelbags", ()):
                    for fc in getattr(bag, "fcurves", ()):
                        key = id(fc)
                        if key not in seen:
                            seen.add(key)
                            fcurves.append(fc)

    # Fallback legado (Blender <= 4.3 ou stubs de teste)
    legacy = getattr(action, "fcurves", None)
    if legacy:
        for fc in legacy:
            key = id(fc)
            if key not in seen:
                seen.add(key)
                fcurves.append(fc)

    return fcurves


def normalize_action_bone_prefixes(action: Any, target_bone_names: Iterable[str]) -> int:
    """Normaliza prefixos de ossos em todas as F-Curves da Action para o Armature destino."""
    target_names = [str(n or "") for n in target_bone_names if n]
    if not action or not target_names:
        return 0
    target_prefix = detect_armature_bone_prefix(target_names)
    changed = 0
    for fc in iter_action_fcurves(action):
        old_dp = str(getattr(fc, "data_path", "") or "")
        new_dp = normalize_mixamo_bone_datapath(old_dp, target_prefix)
        if new_dp != old_dp:
            fc.data_path = new_dp
            changed += 1
    return changed


def detect_vertical_local_axis(armature: Any = None, root_bone_name: str = "") -> int:
    """Identifica qual eixo local (0=X, 1=Y, 2=Z) do osso raiz aponta para o topo do mundo (Z).

    Em .fbx do Mixamo (importados com rotation_euler=(90°, 0, 0)), o eixo vertical real do
    balanço dos passos costuma ser Y local (1), enquanto o avanço horizontal está em X (0) e Z (2).
    Quando `armature` é None (rigs Z-up puros / testes), assume Z (2) e trava X/Y.
    """
    if armature is None:
        return 2
    try:
        arm_mat = armature.matrix_world.to_3x3()
        bone = armature.data.bones.get(root_bone_name) if root_bone_name else None
        if bone is None:
            for b in armature.data.bones:
                if b.name.lower().endswith("hips"):
                    bone = b
                    break
        world_rot = (arm_mat @ bone.matrix_local.to_3x3()) if bone is not None else arm_mat
        scores = [abs(float(world_rot.col[i].z)) for i in range(3)]
        return int(max(range(3), key=lambda idx: scores[idx]))
    except Exception:
        return 2


def strip_root_motion_xy(
    action: Any,
    armature: Any = None,
    root_bone_names: Sequence[str] = ("Hips",),
) -> int:
    """Trava a animação no lugar (In Place), preservando apenas o balanço vertical dos passos.

    Nas F-Curves `.location` do osso raiz (`mixamorig:Hips` / `Hips`), fixa os dois eixos
    horizontais no valor do primeiro keyframe e mantém intacto o eixo vertical do mundo.
    """
    if action is None:
        return 0
    wanted_low = tuple(str(n).lower() for n in root_bone_names if n)
    locked_channels = 0
    axis_cache = {}

    for fc in iter_action_fcurves(action):
        dp = str(getattr(fc, "data_path", "") or "")
        if not dp.endswith(".location"):
            continue
        match = _POSE_BONE_PATH_RE.match(dp)
        if not match:
            continue
        bone_name = match.group(2)
        pref_match = _MIXAMO_PREFIX_RE.match(bone_name)
        bare_low = (pref_match.group(2) if pref_match else bone_name).lower()
        if not any(bare_low == w or bare_low.endswith(w) for w in wanted_low):
            continue

        if bone_name not in axis_cache:
            axis_cache[bone_name] = detect_vertical_local_axis(armature, bone_name)
        vertical_axis = axis_cache[bone_name]
        arr_idx = int(getattr(fc, "array_index", -1))
        if arr_idx == vertical_axis or arr_idx not in (0, 1, 2):
            continue

        kps = getattr(fc, "keyframe_points", None)
        if not kps or len(kps) == 0:
            continue
        base_val = float(kps[0].co[1])
        for kp in kps:
            kp.co[1] = base_val
            if hasattr(kp, "handle_left"):
                kp.handle_left[1] = base_val
            if hasattr(kp, "handle_right"):
                kp.handle_right[1] = base_val
        if hasattr(fc, "update"):
            try:
                fc.update()
            except Exception:
                pass
        locked_channels += 1

    return locked_channels


def _import_file_by_ext(filepath: str) -> None:
    ext = os.path.splitext(filepath)[1].lower()
    if ext in {".glb", ".gltf"}:
        bpy.ops.import_scene.gltf(filepath=filepath)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=filepath)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=filepath)
    else:
        raise RuntimeError(f"Extensão 3D não suportada: {ext}")


def _collect_candidate_actions(imported_actions: list, armatures: list) -> list:
    candidates = []
    seen = set()
    for act in imported_actions:
        if act and act.name not in seen:
            seen.add(act.name)
            candidates.append(act)
    for arm in armatures:
        ad = getattr(arm, "animation_data", None)
        act = getattr(ad, "action", None) if ad else None
        if act and act.name not in seen:
            seen.add(act.name)
            candidates.append(act)
    return candidates


def select_action(imported_actions: list, armatures: list, action_hint: str = ""):
    """Seleciona a Action mais adequada com base no hint ou prioridade padrão."""
    candidates = _collect_candidate_actions(imported_actions, armatures)
    if not candidates:
        return None
    hint = str(action_hint or "").strip().lower()
    if hint:
        for act in candidates:
            if act.name.lower() == hint:
                return act
        for tok in [t.strip() for t in hint.split("|") if t.strip()]:
            for act in candidates:
                if tok in act.name.lower():
                    return act
        return candidates[0]
    if len(candidates) == 1:
        return candidates[0]
    for tok in DEFAULT_ACTION_PRIORITY.split("|"):
        for act in candidates:
            if tok in act.name.lower():
                return act
    return candidates[0]


def assign_action_slot_if_needed(anim_data: Any, action: Any) -> None:
    """Compatibilidade com Slotted Actions no Blender 4.4+/5.x."""
    if not hasattr(anim_data, "action_slot") or anim_data.action_slot is not None:
        return
    slots = getattr(action, "slots", None)
    if not slots:
        return
    for slot in slots:
        target_type = str(getattr(slot, "target_id_type", "") or "")
        if target_type in ("OBJECT", ""):
            try:
                anim_data.action_slot = slot
                return
            except Exception:
                pass
    try:
        anim_data.action_slot = slots[0]
    except Exception:
        pass


def bind_action_to_armature(
    armature: Any,
    action: Any,
    duration_frames: int = 90,
    use_nla: bool = True,
) -> int:
    """Vincula uma Action ao Armature (direta ou em loop NLA) com suporte a Slotted Actions."""
    ad = armature.animation_data_create()
    while ad.nla_tracks:
        ad.nla_tracks.remove(ad.nla_tracks[0])
    ad.action = action
    assign_action_slot_if_needed(ad, action)
    slot_ref = getattr(ad, "action_slot", None) if hasattr(ad, "action_slot") else None

    if not use_nla:
        ad.use_nla = False
        return 1

    clip_len = max(1.0, float(action.frame_range[1] - action.frame_range[0]))
    repeat_count = max(1, int(math.ceil(max(1, duration_frames) / clip_len)))
    track = ad.nla_tracks.new()
    track.name = f"VF_{action.name}"
    strip = track.strips.new(action.name, 1, action)
    strip.repeat = float(repeat_count)
    if slot_ref is not None and hasattr(strip, "action_slot"):
        try:
            strip.action_slot = slot_ref
        except Exception:
            pass
    ad.action = None
    ad.use_nla = True
    return repeat_count


def _find_layer_collection(root_lc: Any, target_col: Any) -> Any:
    if root_lc.collection == target_col:
        return root_lc
    for child in root_lc.children:
        found = _find_layer_collection(child, target_col)
        if found is not None:
            return found
    return None


def _remove_objects_safe(objects: Iterable[Any]) -> None:
    for obj in list(objects):
        try:
            bpy.data.objects.remove(obj, do_unlink=True)
        except Exception:
            pass


def _remove_actions_safe(actions: Iterable[Any]) -> None:
    for act in list(actions):
        try:
            bpy.data.actions.remove(act, do_unlink=True)
        except Exception:
            pass


def _import_anim_action_temp(anim_path: str, action_hint: str = "") -> Tuple[Optional[Any], List[Any]]:
    """Importa um .fbx de animação em coleção temporária, extrai a Action e limpa os objetos."""
    temp_col = bpy.data.collections.new("VF_TempAnim")
    bpy.context.scene.collection.children.link(temp_col)
    prev_lc = bpy.context.view_layer.active_layer_collection
    temp_lc = _find_layer_collection(bpy.context.view_layer.layer_collection, temp_col)
    if temp_lc is not None:
        bpy.context.view_layer.active_layer_collection = temp_lc

    before_objs = set(bpy.data.objects)
    before_actions = set(bpy.data.actions)
    temp_objs: List[Any] = []
    temp_actions: List[Any] = []
    selected: Optional[Any] = None
    try:
        _import_file_by_ext(anim_path)
        temp_objs = [o for o in bpy.data.objects if o not in before_objs]
        temp_actions = [a for a in bpy.data.actions if a not in before_actions]
        temp_arms = [o for o in temp_objs if o.type == "ARMATURE"]
        selected = select_action(temp_actions, temp_arms, action_hint=action_hint)
        if selected is not None:
            selected.use_fake_user = True
            # Desvincula dos armatures temporários antes de apagá-los
            for arm in temp_arms:
                if getattr(arm, "animation_data", None):
                    arm.animation_data.action = None
    finally:
        _remove_objects_safe(temp_objs)
        if prev_lc is not None:
            try:
                bpy.context.view_layer.active_layer_collection = prev_lc
            except Exception:
                pass
        try:
            bpy.context.scene.collection.children.unlink(temp_col)
        except Exception:
            pass
        try:
            bpy.data.collections.remove(temp_col)
        except Exception:
            pass

    unused_actions = [a for a in temp_actions if a != selected]
    _remove_actions_safe(unused_actions)
    kept_actions = [selected] if selected is not None else []
    return selected, kept_actions


def import_animated_character(
    char_path: str,
    anim_path: Optional[str] = None,
    strip_root_motion: bool = True,
    action_hint: str = "",
    duration_frames: int = 90,
    use_nla: bool = True,
) -> Optional[dict]:
    """Importa personagem base (Mesh + Armature) e opcionalmente retargeta um .fbx Mixamo.

    - Detecta arquivos 'Without Skin' (sem MESH) e retorna `None` após limpar os objetos.
    - Normaliza prefixos de ossos (`mixamorig1:Hips` -> `mixamorig:Hips`).
    - Com `strip_root_motion=True`, trava o avanço horizontal no lugar (In Place) preservando
      o balanço vertical dos passos.
    """
    if bpy is None:
        raise RuntimeError("import_animated_character requer execução dentro do Blender.")
    if not char_path or not os.path.isfile(char_path):
        return None

    before_objs = set(bpy.data.objects)
    before_actions = set(bpy.data.actions)
    try:
        _import_file_by_ext(char_path)
    except Exception as exc:
        print(f"[mixamo_utils] Erro ao importar personagem '{char_path}': {exc}")
        return None

    imported_objs = [o for o in bpy.data.objects if o not in before_objs]
    imported_actions = [a for a in bpy.data.actions if a not in before_actions]
    if not imported_objs:
        return None

    # Detecção 'Without Skin' (evita renderizar personagem invisível)
    meshes = [o for o in imported_objs if o.type == "MESH"]
    if not meshes:
        print(f"[mixamo_utils] Ignorado '{os.path.basename(char_path)}': nenhuma malha (Without Skin).")
        _remove_objects_safe(imported_objs)
        _remove_actions_safe(imported_actions)
        return None

    armatures = [o for o in imported_objs if o.type == "ARMATURE"]
    available_actions = _collect_candidate_actions(imported_actions, armatures)
    selected_action = None
    bone_prefixes_fixed = 0
    root_motion_locked = 0

    clean_anim = str(anim_path or "").strip().strip('"')
    same_file = bool(clean_anim) and (
        os.path.realpath(clean_anim).lower() == os.path.realpath(char_path).lower()
    )

    if armatures and clean_anim and not same_file and os.path.isfile(clean_anim):
        try:
            retarget_action, extra_kept = _import_anim_action_temp(clean_anim, action_hint=action_hint)
            if retarget_action is not None:
                imported_actions.extend(extra_kept)
                available_actions.append(retarget_action)
                selected_action = retarget_action
                target_bones = [b.name for b in armatures[0].data.bones]
                bone_prefixes_fixed = normalize_action_bone_prefixes(selected_action, target_bones)
                print(
                    f"[mixamo_utils] Animação '{os.path.basename(clean_anim)}' retargetada "
                    f"para '{os.path.basename(char_path)}' (prefixos ajustados={bone_prefixes_fixed})."
                )
        except Exception as exc:
            print(f"[mixamo_utils] Aviso: falha ao retargetar '{clean_anim}': {exc}")

    if armatures and selected_action is None:
        selected_action = select_action(imported_actions, armatures, action_hint=action_hint)

    if armatures and selected_action is not None:
        if strip_root_motion:
            root_motion_locked = strip_root_motion_xy(selected_action, armature=armatures[0])
        for arm in armatures:
            repeats = bind_action_to_armature(
                arm,
                selected_action,
                duration_frames=duration_frames,
                use_nla=use_nla,
            )
            print(
                f"[mixamo_utils] Action vinculada em '{os.path.basename(char_path)}': "
                f"action='{selected_action.name}' nla={use_nla} repeat={repeats} "
                f"in_place_locked={root_motion_locked}"
            )
        bpy.context.scene.frame_set(1)
        bpy.context.view_layer.update()

    return {
        "objects": imported_objs,
        "armatures": armatures,
        "actions": imported_actions,
        "available_actions": available_actions,
        "selected_action": selected_action,
        "bone_prefixes_fixed": bone_prefixes_fixed,
        "root_motion_locked": root_motion_locked,
    }
