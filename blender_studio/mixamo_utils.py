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


def _apply_tier2_pz_material(mat: Any, role_norm: str) -> None:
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


def apply_pz_cutscene_style(
    objects: Iterable[Any],
    role: str = "survivor",
    skin_png_path: Optional[str] = None,
    is_pz_native_mesh: bool = False,
) -> dict:
    """Aplica visual 'PZ Cutscene' em malhas de personagem (Nível 1 nativo ou Nível 2 estilizado)."""
    role_norm = "zombie" if str(role or "").strip().lower() == "zombie" else "survivor"
    has_skin_file = bool(skin_png_path and os.path.isfile(str(skin_png_path)))
    use_tier1 = bool(is_pz_native_mesh and has_skin_file)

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
        mat_name = f"PZCutsceneNative_{role_norm}_{os.path.splitext(os.path.basename(str(skin_png_path)))[0]}"
        mat = bpy.data.materials.new(name=mat_name)
        mat.use_nodes = True
        nt = mat.node_tree
        bsdf = nt.nodes.get("Principled BSDF") or nt.nodes.new("ShaderNodeBsdfPrincipled")
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(str(skin_png_path), check_existing=True)
        tex.interpolation = "Closest"
        tex.extension = "CLIP"
        _set_bsdf_matte(bsdf, roughness=0.82, specular=0.15)
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        if "Alpha" in bsdf.inputs and "Alpha" in tex.outputs:
            nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])

        for mesh_obj in meshes:
            mesh_obj.data.materials.clear()
            mesh_obj.data.materials.append(mat)

        return {
            "mode": "tier1_native_skin",
            "tier": 1,
            "role": role_norm,
            "meshes_styled": len(meshes),
            "skin_applied": True,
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
            _apply_tier2_pz_material(mat, role_norm)
            seen_mats.add((mat.name, role_norm))
        styled_count += 1

    return {
        "mode": "tier2_stylized",
        "tier": 2,
        "role": role_norm,
        "meshes_styled": styled_count,
        "skin_applied": False,
    }
