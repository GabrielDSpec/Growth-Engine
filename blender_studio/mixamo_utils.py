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


def compute_cyclic_loop_frames(
    action_frame_range: Optional[Tuple[float, float]],
    target_min: int = 24,
    target_max: int = 48,
    fallback: int = 36,
) -> int:
    """Alinha o frame_end do loop ao ciclo real da Action Mixamo (descartando o frame final duplicado)."""
    if not action_frame_range or len(action_frame_range) < 2:
        return int(fallback)
    try:
        raw_len = int(round(float(action_frame_range[1]) - float(action_frame_range[0])))
    except (TypeError, ValueError):
        return int(fallback)
    if raw_len <= 1:
        return int(fallback)
    # Em ciclos Mixamo o último frame repete a pose do frame 1: descarta 1 frame para costura perfeita
    cycle = max(12, raw_len - 1) if raw_len >= 16 else raw_len
    if target_min <= cycle <= target_max:
        return cycle
    if cycle < target_min:
        k = max(1, int(math.ceil(target_min / max(1, cycle))))
        multiplied = cycle * k
        return multiplied if multiplied <= target_max else target_max
    return int(target_max)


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


def _estimate_rig_local_height(armature: Any = None, meshes: Optional[Sequence[Any]] = None) -> float:
    """Estima a altura do personagem no espaço local do osso/armature (para reescalar bob vertical)."""
    if armature is not None and getattr(armature, "data", None) is not None:
        bones = list(getattr(armature.data, "bones", ()) or ())
        if bones:
            ys = [float(b.head_local[1]) for b in bones] + [float(b.tail_local[1]) for b in bones]
            zs = [float(b.head_local[2]) for b in bones] + [float(b.tail_local[2]) for b in bones]
            span = max(max(ys) - min(ys), max(zs) - min(zs))
            if span > 1e-4:
                return float(span)
    if meshes:
        all_z = []
        for m in meshes:
            if getattr(m, "type", None) != "MESH":
                continue
            for v in getattr(m, "bound_box", ()):
                all_z.append(float(v[2]))
        if all_z:
            span_m = max(all_z) - min(all_z)
            if span_m > 1e-4:
                return float(span_m)
    return 0.0


def strip_root_motion_xy(
    action: Any,
    armature: Any = None,
    root_bone_names: Sequence[str] = ("Hips",),
    meshes: Optional[Sequence[Any]] = None,
) -> int:
    """Trava a animação no lugar (In Place) e reescala balanço vertical excessivo do Hips.

    - Detecta dinamicamente qual eixo local do `Hips` corresponde ao eixo vertical mundial (+Z).
    - Trava os dois eixos horizontais no valor do frame 1.
    - Quando a amplitude vertical do `Hips` excede `4.5%` da altura do rig no espaço da Armature
      (caso típico de `.fbx` exportado com `arm.scale = 0.01` + animação Mixamo em cm!),
      reescala suavemente ao redor do frame 1 para impedir que o personagem voe pro céu ou afunde.
    """
    if action is None:
        return 0
    wanted_low = tuple(str(n).lower() for n in root_bone_names if n)
    locked_channels = 0
    axis_cache = {}
    rig_local_h = _estimate_rig_local_height(armature, meshes)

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
        if arr_idx not in (0, 1, 2):
            continue

        kps = getattr(fc, "keyframe_points", None)
        if not kps or len(kps) == 0:
            continue

        base_val = float(kps[0].co[1])
        if arr_idx == vertical_axis:
            vals = [float(kp.co[1]) for kp in kps]
            amp = max(vals) - min(vals)
            max_bob = (0.045 * rig_local_h) if rig_local_h > 1e-4 else 0.0
            if max_bob > 0.0 and amp > max_bob:
                ratio = max_bob / max(1e-6, amp)
                for kp in kps:
                    scaled = base_val + (float(kp.co[1]) - base_val) * ratio
                    kp.co[1] = scaled
                    if hasattr(kp, "handle_left"):
                        kp.handle_left[1] = base_val + (float(kp.handle_left[1]) - base_val) * ratio
                    if hasattr(kp, "handle_right"):
                        kp.handle_right[1] = base_val + (float(kp.handle_right[1]) - base_val) * ratio
                if hasattr(fc, "update"):
                    try:
                        fc.update()
                    except Exception:
                        pass
            # Garante fechamento suave apenas em ciclos longos do Mixamo (sem distorcer clipes curtos)
            if len(kps) >= 16:
                kps[-1].co[1] = float(kps[0].co[1])
            continue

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


def ground_character_to_floor(
    holder: Any,
    meshes: Sequence[Any],
    floor_z: float,
    duration_frames: int = 1,
    render_mode: str = "loop",
    max_lift: float = 0.14,
    max_sink: float = 0.02,
) -> dict:
    """Avalia o `min_z` mundial REAL da malha deformada pelo Armature e aterra os pés no piso.

    Funciona frame a frame usando `evaluated_depsgraph_get()`, garantindo que os pés nunca
    afundem nem decolem durante o ciclo de animação.
    """
    if bpy is None or holder is None:
        return {"min_z_all": float(floor_z), "max_min_z": float(floor_z), "span_z": 0.0}
    mesh_list = [m for m in (meshes or ()) if getattr(m, "type", None) == "MESH"]
    if not mesh_list:
        return {"min_z_all": float(floor_z), "max_min_z": float(floor_z), "span_z": 0.0}

    dur = max(1, int(duration_frames))
    if render_mode == "still" or dur <= 1:
        sample_frames = [1]
    else:
        step = 1 if dur <= 48 else 2
        sample_frames = list(range(1, dur + 1, step))
        if sample_frames[-1] != dur:
            sample_frames.append(dur)

    scene = bpy.context.scene
    prev_frame = scene.frame_current
    deps = bpy.context.evaluated_depsgraph_get()

    def _measure_min_z(frame_num: int) -> float:
        scene.frame_set(frame_num)
        deps.update()
        best = float("inf")
        for m in mesh_list:
            ev = m.evaluated_get(deps)
            me = ev.to_mesh()
            mw = ev.matrix_world
            for v in me.vertices:
                wz = (mw @ v.co).z
                if wz < best:
                    best = wz
            ev.to_mesh_clear()
        return best

    frame_mins = [(f, _measure_min_z(f)) for f in sample_frames]
    valid_vals = [z for _, z in frame_mins if math.isfinite(z)]
    if not valid_vals:
        scene.frame_set(prev_frame)
        return {"min_z_all": float(floor_z), "max_min_z": float(floor_z), "span_z": 0.0}

    baseline = min(valid_vals)
    base_delta = float(floor_z) - baseline
    holder.location.z = float(holder.location.z) + base_delta
    base_holder_z = float(holder.location.z)

    # Verifica se ainda existe drift vertical residual > max_lift ou < -max_sink
    adjusted = [(f, z + base_delta) for f, z in frame_mins]
    needs_keyframes = (
        render_mode == "loop"
        and dur > 1
        and any(
            (z < float(floor_z) - max_sink) or (z > float(floor_z) + max_lift)
            for _, z in adjusted
        )
    )
    if needs_keyframes:
        first_corr = 0.0
        for idx_s, (f, z) in enumerate(adjusted):
            if z < float(floor_z) - max_sink:
                corr = (float(floor_z) - max_sink) - z
            elif z > float(floor_z) + max_lift:
                corr = (float(floor_z) + max_lift) - z
            else:
                corr = 0.0
            if idx_s == 0:
                first_corr = corr
            if f == dur:
                corr = first_corr
            holder.location.z = base_holder_z + corr
            holder.keyframe_insert(data_path="location", index=2, frame=f)

    # Reavalia resumo final
    final_vals = [_measure_min_z(f) for f in sample_frames]
    scene.frame_set(prev_frame)
    deps.update()
    f_min = min(final_vals)
    f_max = max(final_vals)
    return {
        "min_z_all": round(f_min, 4),
        "max_min_z": round(f_max, 4),
        "span_z": round(f_max - f_min, 4),
    }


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
            root_motion_locked = strip_root_motion_xy(selected_action, armature=armatures[0], meshes=meshes)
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

    action_cycle_frames = None
    if armatures and selected_action is not None:
        action_cycle_frames = compute_cyclic_loop_frames(getattr(selected_action, "frame_range", None))

    return {
        "objects": imported_objs,
        "armatures": armatures,
        "actions": imported_actions,
        "available_actions": available_actions,
        "selected_action": selected_action,
        "action_cycle_frames": action_cycle_frames,
        "bone_prefixes_fixed": bone_prefixes_fixed,
        "root_motion_locked": root_motion_locked,
    }


def _set_bsdf_matte(bsdf: Any, roughness: float = 0.85, specular: float = 0.15) -> None:
    if "Roughness" in bsdf.inputs:
        bsdf.inputs["Roughness"].default_value = roughness
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular


def _attach_fresnel_rim(nt: Any, bsdf: Any, rim_color=(0.45, 0.70, 1.0, 1.0), rim_strength: float = 0.14) -> None:
    """Adiciona Fresnel Rim Light HD-2D sutil para destacar silhueta em cenas noturnas no celular."""
    if nt is None or bsdf is None or nt.nodes.get("PZFresnelRim") is not None:
        return
    if "Emission Color" not in bsdf.inputs or "Emission Strength" not in bsdf.inputs:
        return
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.name = "PZFresnelRim"
    lw.inputs["Blend"].default_value = 0.32
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.name = "PZFresnelRamp"
    elems = ramp.color_ramp.elements
    elems[0].position = 0.58
    elems[0].color = (0.0, 0.0, 0.0, 1.0)
    elems[1].position = 0.94
    elems[1].color = (1.0, 1.0, 1.0, 1.0)
    mul = nt.nodes.new("ShaderNodeMath")
    mul.name = "PZFresnelStrength"
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = float(rim_strength)
    nt.links.new(lw.outputs["Facing"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mul.inputs[0])
    bsdf.inputs["Emission Color"].default_value = rim_color
    nt.links.new(mul.outputs["Value"], bsdf.inputs["Emission Strength"])


def _apply_tier2_pz_material(
    mat: Any,
    role_norm: str,
    rim_color=(0.45, 0.70, 1.0, 1.0),
    rim_strength: float = 0.14,
) -> None:
    """Nível 2: estiliza qualquer material Mixamo/procedural no visual fosco Knox Country."""
    mat.use_nodes = True
    nt = mat.node_tree
    if nt is None:
        return
    bsdf = nt.nodes.get("Principled BSDF")
    if bsdf is None:
        for node in nt.nodes:
            if node.type == "BSDF_PRINCIPLED":
                bsdf = node
                break
    if bsdf is None:
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")

    # Mantém texturas de imagem nítidas (Closest) no padrão retro/pixel do PZ
    for node in nt.nodes:
        if node.type == "TEX_IMAGE":
            try:
                node.interpolation = "Closest"
            except Exception:
                pass

    _set_bsdf_matte(bsdf, roughness=0.85, specular=0.15)

    # Evita empilhar nós duplicados se o material for reutilizado
    if nt.nodes.get("PZCutsceneHSV") is not None:
        return

    base_inp = bsdf.inputs.get("Base Color")
    if base_inp is None:
        return

    orig_from_socket = base_inp.links[0].from_socket if base_inp.is_linked else None
    orig_color = tuple(base_inp.default_value)
    if base_inp.is_linked:
        for link in list(base_inp.links):
            nt.links.remove(link)

    hsv = nt.nodes.new("ShaderNodeHueSaturation")
    hsv.name = "PZCutsceneHSV"
    hsv.inputs["Hue"].default_value = 0.50
    hsv.inputs["Saturation"].default_value = 0.52 if role_norm == "zombie" else 0.72
    hsv.inputs["Value"].default_value = 0.78 if role_norm == "zombie" else 0.88
    if orig_from_socket is not None:
        nt.links.new(orig_from_socket, hsv.inputs["Color"])
    else:
        hsv.inputs["Color"].default_value = orig_color

    color_out = hsv.outputs["Color"]

    if role_norm == "zombie":
        # Tintura podre esverdeada/acinzentada
        tint_mix = nt.nodes.new("ShaderNodeMix")
        tint_mix.name = "PZCutsceneZombieTint"
        tint_mix.data_type = "RGBA"
        tint_mix.blend_type = "MULTIPLY"
        tint_mix.inputs[0].default_value = 0.58
        tint_mix.inputs[7].default_value = (0.56, 0.74, 0.52, 1.0)
        nt.links.new(color_out, tint_mix.inputs[6])

        # Ruído procedural de sujeira/sangue escuro
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.name = "PZCutsceneZombieNoise"
        noise.inputs["Scale"].default_value = 14.0
        noise.inputs["Detail"].default_value = 6.0

        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.name = "PZCutsceneZombieRamp"
        elems = ramp.color_ramp.elements
        elems[0].position = 0.52
        elems[0].color = (0.0, 0.0, 0.0, 1.0)
        elems[1].position = 0.78
        elems[1].color = (0.65, 0.65, 0.65, 1.0)
        nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])

        dirt_mix = nt.nodes.new("ShaderNodeMix")
        dirt_mix.name = "PZCutsceneZombieBlood"
        dirt_mix.data_type = "RGBA"
        dirt_mix.blend_type = "MIX"
        dirt_mix.inputs[7].default_value = (0.19, 0.04, 0.04, 1.0)
        nt.links.new(ramp.outputs["Color"], dirt_mix.inputs[0])
        nt.links.new(tint_mix.outputs[2], dirt_mix.inputs[6])
        color_out = dirt_mix.outputs[2]

    nt.links.new(color_out, base_inp)
    _attach_fresnel_rim(nt, bsdf, rim_color=rim_color, rim_strength=rim_strength)


def apply_pz_cutscene_style(
    objects: Iterable[Any],
    role: str = "survivor",
    skin_png_path: Optional[str] = None,
    is_pz_native_mesh: bool = False,
    rim_color=(0.45, 0.70, 1.0, 1.0),
    rim_strength: float = 0.14,
    tint_color: Optional[tuple] = None,
    alpha_mode: str = "DITHERED",
) -> dict:
    """Aplica visual 'PZ Cutscene' em malhas de personagem (Nível 1 nativo ou Nível 2 estilizado).

    Quando `tint_color` (RGBA ou RGB `0..1`) é fornecido no Nível 1, aplica multiplicação de cor
    via `ShaderNodeMix` (`MULTIPLY`) para cabelos/barbas (`Hair_White.png`) ou roupas tingíveis.
    """
    role_norm = "zombie" if str(role or "").strip().lower() == "zombie" else "survivor"
    has_skin_file = bool(skin_png_path and os.path.isfile(str(skin_png_path)))
    use_tier1 = bool(is_pz_native_mesh and (has_skin_file or tint_color is not None))
    tint_rgba = None
    if tint_color is not None:
        tc = list(tint_color)
        if len(tc) >= 3:
            tint_rgba = (float(tc[0]), float(tc[1]), float(tc[2]), float(tc[3]) if len(tc) >= 4 else 1.0)

    if bpy is None:
        return {
            "mode": "noop",
            "tier": 1 if use_tier1 else 2,
            "role": role_norm,
            "meshes_styled": 0,
            "skin_applied": False,
        }

    meshes = [obj for obj in (objects or ()) if getattr(obj, "type", None) == "MESH"]
    if not meshes:
        return {
            "mode": "no_mesh",
            "tier": 1 if use_tier1 else 2,
            "role": role_norm,
            "meshes_styled": 0,
            "skin_applied": False,
        }

    if use_tier1:
        suffix = os.path.splitext(os.path.basename(str(skin_png_path)))[0] if has_skin_file else "solid"
        if tint_rgba is not None:
            suffix = f"{suffix}_t{int(tint_rgba[0]*255):02x}{int(tint_rgba[1]*255):02x}{int(tint_rgba[2]*255):02x}"
        mat_name = f"PZCutsceneNative_{role_norm}_{suffix}"
        mat = bpy.data.materials.new(name=mat_name)
        mat.use_nodes = True
        if has_skin_file and hasattr(mat, "surface_render_method"):
            try:
                mat.surface_render_method = "BLENDED" if alpha_mode == "BLENDED" else "DITHERED"
            except Exception:
                pass
        nt = mat.node_tree
        bsdf = nt.nodes.get("Principled BSDF") or nt.nodes.new("ShaderNodeBsdfPrincipled")
        _set_bsdf_matte(bsdf, roughness=0.82, specular=0.15)
        if has_skin_file:
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = bpy.data.images.load(str(skin_png_path), check_existing=True)
            tex.interpolation = "Closest"
            tex.extension = "CLIP"
            if tint_rgba is not None:
                mix_node = nt.nodes.new("ShaderNodeMix")
                mix_node.name = "PZTintMultiply"
                mix_node.data_type = "RGBA"
                mix_node.blend_type = "MULTIPLY"
                mix_node.inputs[0].default_value = 1.0
                mix_node.inputs[7].default_value = tint_rgba
                nt.links.new(tex.outputs["Color"], mix_node.inputs[6])
                nt.links.new(mix_node.outputs[2], bsdf.inputs["Base Color"])
            else:
                nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
            if "Alpha" in bsdf.inputs and "Alpha" in tex.outputs:
                nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
        elif tint_rgba is not None:
            bsdf.inputs["Base Color"].default_value = tint_rgba
        _attach_fresnel_rim(nt, bsdf, rim_color=rim_color, rim_strength=rim_strength)

        for mesh_obj in meshes:
            mesh_obj.data.materials.clear()
            mesh_obj.data.materials.append(mat)

        return {
            "mode": "tier1_native_skin",
            "tier": 1,
            "role": role_norm,
            "meshes_styled": len(meshes),
            "skin_applied": has_skin_file,
        }

    styled_count = 0
    seen_mats = set()
    for mesh_obj in meshes:
        mats = list(getattr(mesh_obj.data, "materials", ()) or ())
        if not mats:
            fallback_mat = bpy.data.materials.new(name=f"PZCutsceneStylized_{role_norm}")
            fallback_mat.use_nodes = True
            bsdf = fallback_mat.node_tree.nodes.get("Principled BSDF")
            if bsdf:
                bsdf.inputs["Base Color"].default_value = (
                    (0.32, 0.38, 0.30, 1.0) if role_norm == "zombie" else (0.48, 0.42, 0.36, 1.0)
                )
            mesh_obj.data.materials.append(fallback_mat)
            mats = [fallback_mat]
        for slot_idx, mat in enumerate(mats):
            if mat is None:
                continue
            key = (mat.name, role_norm)
            if key in seen_mats:
                continue
            if role_norm == "zombie" and mat.users > 1:
                # Evita tingir de zumbi um material compartilhado com o sobrevivente
                mat_copy = mat.copy()
                mesh_obj.data.materials[slot_idx] = mat_copy
                mat = mat_copy
            _apply_tier2_pz_material(mat, role_norm, rim_color=rim_color, rim_strength=rim_strength)
            seen_mats.add((mat.name, role_norm))
        styled_count += 1

    return {
        "mode": "tier2_stylized",
        "tier": 2,
        "role": role_norm,
        "meshes_styled": styled_count,
        "skin_applied": False,
    }
