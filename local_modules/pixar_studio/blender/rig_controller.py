"""Abre um personagem, descobre morphs e propriedades, aplica persona/pose/expressão.

    blender --background --python rig_controller.py -- --job job.json
    job: {"character": "...", "result": "...", "persona": {...}, "pose": {...}, "save_blend": "..."}
"""

import math
import re
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import read_job, write_json  # noqa: E402

# Faixa de escala de osso aceita: ajuste fino de proporção, sem transformar o corpo em outro.
BONE_SCALE_RANGE = (0.85, 1.15)
SCALARS = (bool, int, float, str)


def open_character(path):
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)
    elif suffix in (".glb", ".gltf", ".fbx"):
        bpy.ops.wm.read_homefile(use_empty=True)
        (bpy.ops.import_scene.fbx if suffix == ".fbx" else bpy.ops.import_scene.gltf)(filepath=str(path))
    else:
        raise ValueError(f"Formato não suportado: {suffix}")


def meshes():
    return [o for o in bpy.context.scene.objects if o.type == "MESH"]


def armatures():
    return [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]


def _category(name):
    """Prefixo antes de separador (`BODY_x`, `face.y`) ou sigla Daz (`pJCM...`, `eCTRL...`)."""
    parts = re.split(r"[_.\-: ]+", name.strip(), maxsplit=1)
    if len(parts) > 1 and parts[0]:
        return parts[0]
    daz = re.match(r"^(pJCM|eJCM|pCTRL|eCTRL|CTRL|PBM|FBM|PHM|FHM|VSM)", name)
    return daz.group(1) if daz else "Outros"


def _driven_paths(block):
    data = getattr(block, "animation_data", None)
    return {d.data_path: d for d in data.drivers} if data else {}


def _custom_props(block, scope, owner):
    found = []
    for name in list(block.keys()):
        value = block[name]
        if name.startswith("_") or not isinstance(value, SCALARS):
            continue
        entry = {"id": f"{scope}:{owner}/{name}", "name": name, "scope": scope, "owner": owner,
                 "value": value, "category": _category(name)}
        try:
            ui = block.id_properties_ui(name).as_dict()
            entry.update({k: ui[k] for k in ("soft_min", "soft_max") if k in ui})
        except TypeError:
            pass
        found.append(entry)
    return found


def discover():
    """Todas as shape keys de todas as malhas (inclusive ocultas) e as propriedades escalares do rig."""
    all_meshes = meshes()
    main = max(all_meshes, key=lambda o: len(o.data.vertices), default=None)
    mesh_info, keys, props = [], [], []
    for obj in all_meshes:
        mesh_info.append({"name": obj.name, "role": "main" if obj == main else "attached",
                          "parent": obj.parent.name if obj.parent else None, "vertices": len(obj.data.vertices)})
        shapes = obj.data.shape_keys
        if shapes:
            drivers = _driven_paths(shapes)
            for index, block in enumerate(shapes.key_blocks):
                keys.append({"mesh": obj.name, "name": block.name, "value": round(block.value, 4),
                             "slider_min": block.slider_min, "slider_max": block.slider_max,
                             "is_basis": index == 0, "driven": block.path_from_id("value") in drivers,
                             "category": _category(block.name)})
        props += _custom_props(obj, "object", obj.name)
    for rig in armatures():
        props += _custom_props(rig, "object", rig.name)
        props += _custom_props(rig.data, "data", rig.data.name)
        for bone in rig.pose.bones:
            props += _custom_props(bone, "bone", f"{rig.name}.{bone.name}")
    groups = {}
    for key in keys:
        groups.setdefault(key["category"], []).append(f"{key['mesh']}::{key['name']}")
    return {"meshes": mesh_info, "shape_keys": keys, "rig_properties": props, "categories": groups,
            "bones": [b.name for rig in armatures() for b in rig.pose.bones]}


def set_morphs(values):
    """`{"nome": v}` vale para todas as malhas; `{"malha::nome": v}` só para aquela. Retorna os não achados."""
    used = set()
    for obj in meshes():
        shapes = obj.data.shape_keys
        if not shapes:
            continue
        drivers = _driven_paths(shapes)
        for index, block in enumerate(shapes.key_blocks):
            if index == 0:
                continue
            for name in (block.name, f"{obj.name}::{block.name}"):  # o específico sobrepõe o geral
                if name in values:
                    driver = drivers.get(block.path_from_id("value"))
                    if driver:
                        driver.mute = True  # senão o driver do rig desfaz o valor
                    block.value = max(block.slider_min, min(block.slider_max, float(values[name])))
                    used.add(name)
    return sorted(set(values) - used)


def set_rig_properties(values):
    targets = [("object", o.name, o) for o in bpy.context.scene.objects if o.type in ("MESH", "ARMATURE")]
    for rig in armatures():
        targets.append(("data", rig.data.name, rig.data))
        targets += [("bone", f"{rig.name}.{b.name}", b) for b in rig.pose.bones]
    used = set()
    for scope, owner, block in targets:
        for prop in list(block.keys()):
            for name in (prop, f"{scope}:{owner}/{prop}"):
                if name in values and isinstance(block[prop], SCALARS):
                    block[prop] = type(block[prop])(values[name])
                    used.add(name)
        if used and hasattr(block, "update_tag"):
            block.update_tag()
    return sorted(set(values) - used)


def _bone(spec):
    """`"upper_arm_fk.L|upper_arm.L"`: o primeiro nome que existir."""
    for rig in armatures():
        for name in spec.split("|"):
            if name in rig.pose.bones:
                return rig.pose.bones[name]
    return None


def set_bone_scales(values):
    missing = []
    for spec, factor in values.items():
        bone = _bone(spec)
        if bone is None:
            missing.append(spec)
            continue
        factor = max(BONE_SCALE_RANGE[0], min(BONE_SCALE_RANGE[1], float(factor)))
        bone.scale = (factor, factor, factor)
    return missing


def apply_pose(pose):
    missing = []
    for spec, degrees in (pose.get("pose_bones") or {}).items():
        bone = _bone(spec)
        if bone is None:
            missing.append(spec)
            continue
        bone.rotation_mode = "XYZ"
        bone.rotation_euler = [math.radians(float(a)) for a in degrees]
    return missing


def apply_all(persona, pose=None, morph_overrides=None):
    """Persona, depois a expressão da pose, depois os sliders da tela."""
    pose = pose or {}
    morphs = {**(persona.get("morph_sliders") or {}), **(pose.get("expression") or {}), **(morph_overrides or {})}
    report = {"missing_morphs": set_morphs(morphs),
              "missing_properties": set_rig_properties(persona.get("rig_properties") or {}),
              "missing_bones": set_bone_scales(persona.get("bone_scales") or {}) + apply_pose(pose)}
    bpy.context.view_layer.update()
    return report


def main():
    job = read_job()
    open_character(job["character"])
    result = {"catalog": discover(), "blender_version": bpy.app.version_string}
    if job.get("persona"):
        result["applied"] = apply_all(job["persona"], job.get("pose"), job.get("morphs"))
    if job.get("save_blend"):
        Path(job["save_blend"]).parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=job["save_blend"], copy=True)
    write_json(job["result"], result)


if __name__ == "__main__":
    main()
