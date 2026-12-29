"""Renderiza sprites 2D isométricos estilo Project Zomboid a partir de modelos 3D (Blender headless).

Uso:
  blender -b --factory-startup --python blender_studio/render_iso_sprites.py -- spec.json

Baseado no template da comunidade (pz_template.blend): câmera ORTOGRÁFICA com rotação
(60°, 0°, 45°), ortho_scale 10, fundo transparente, suporte a 4 direções (S/W/N/E) ou
8 direções (S/SW/W/NW/N/NE/E/SE), detecção automática de Armature/Action para rigs
animados (.fbx/.glb/.gltf) e filtro de pixel 0 (bordas nítidas, visual pixelado do jogo).

spec = {
  "out_dir": "...",
  "items": [{"name": "survivor", "path": "...fbx", "fit_height": 2.0, "action": "walk", "frames": 4, "frame_step": 0}],
  "directions": ["S","SW","W","NW","N","NE","E","SE"],
  "action": "",
  "frames": 1,
  "frame_step": 0,
  "width": 960, "height": 540, "ortho_scale": 10, "samples": 16,
  "pixel_art": true,
  "light": {"key": 3.0, "fill": 0.6, "ambient": 0.35, "tint": [1.0, 0.95, 0.85]}
}
"""

import json
import math
import os
import sys

import bpy  # type: ignore
import mathutils  # type: ignore

_STUDIO_DIR = os.path.dirname(os.path.abspath(__file__))
if _STUDIO_DIR not in sys.path:
    sys.path.insert(0, _STUDIO_DIR)
import mixamo_utils  # noqa: E402

DIR_ANGLES = {
    "S": 0.0,
    "SW": 45.0,
    "W": 90.0,
    "NW": 135.0,
    "N": 180.0,
    "NE": 225.0,
    "E": 270.0,
    "SE": 315.0,
}
DIRS_4 = ["S", "W", "N", "E"]
DIRS_8 = ["S", "SW", "W", "NW", "N", "NE", "E", "SE"]
DEFAULT_ACTION_PRIORITY = "walk|idle|run|attack"


def _spec_path() -> str:
    if "--" not in sys.argv or sys.argv.index("--") + 1 >= len(sys.argv):
        raise RuntimeError("Passe o caminho do JSON após '--'.")
    return sys.argv[sys.argv.index("--") + 1]


def _resolve_directions(raw) -> list:
    if raw is None or raw == "":
        return list(DIRS_4)
    if isinstance(raw, (int, float)):
        return list(DIRS_8) if int(raw) == 8 else list(DIRS_4)
    if isinstance(raw, str):
        token = raw.strip().upper()
        if token == "8":
            return list(DIRS_8)
        if token == "4":
            return list(DIRS_4)
        parts = [p.strip().upper() for p in token.replace(";", ",").split(",") if p.strip()]
        valid = [p for p in parts if p in DIR_ANGLES]
        return valid or list(DIRS_4)
    if isinstance(raw, list):
        valid = [str(d).strip().upper() for d in raw if str(d).strip().upper() in DIR_ANGLES]
        return valid or list(DIRS_4)
    return list(DIRS_4)


def _reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    return bpy.context.scene


def _engine(scene, samples: int):
    ids = {i.identifier for i in scene.render.bl_rna.properties["engine"].enum_items}
    scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in ids else "BLENDER_EEVEE"
    ev = scene.eevee
    for attr, val in (("taa_render_samples", samples), ("use_gtao", True), ("use_shadows", True),
                      ("use_raytracing", False)):
        try:
            if hasattr(ev, attr):
                setattr(ev, attr, val)
        except Exception:
            pass
    scene.render.film_transparent = True
    scene.view_settings.view_transform = "Standard"


def _import(path: str):
    ext = os.path.splitext(path)[1].lower()
    before_objs = set(bpy.data.objects)
    before_actions = set(bpy.data.actions)
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=path)
    else:
        raise RuntimeError(f"Extensão não suportada: {ext}")
    imported_objs = [o for o in bpy.data.objects if o not in before_objs]
    imported_actions = [a for a in bpy.data.actions if a not in before_actions]
    return imported_objs, imported_actions


def _find_armatures(objs) -> list:
    return [o for o in objs if o.type == "ARMATURE"]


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


def _select_action(imported_actions: list, armatures: list, action_query: str = ""):
    candidates = _collect_candidate_actions(imported_actions, armatures)
    if not candidates:
        return None
    query = str(action_query or "").strip().lower()
    if query:
        for act in candidates:
            if act.name.lower() == query:
                return act
        tokens = [t.strip() for t in query.split("|") if t.strip()]
        for tok in tokens:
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


def _assign_action_slot_if_needed(anim_data, action) -> None:
    """Compatibilidade com Slotted Actions no Blender 4.4+/5.x."""
    if not hasattr(anim_data, "action_slot"):
        return
    if anim_data.action_slot is not None:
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


def _bind_action(armature, action) -> None:
    ad = armature.animation_data_create()
    while ad.nla_tracks:
        ad.nla_tracks.remove(ad.nla_tracks[0])
    ad.use_nla = False
    ad.action = action
    _assign_action_slot_if_needed(ad, action)


def _compute_frame_indices(action, req_frames: int, frame_step: int) -> list:
    if action is None or req_frames <= 1:
        if action is not None:
            return [int(round(float(action.frame_range[0])))]
        return [1]
    f_start = float(action.frame_range[0])
    f_end = float(action.frame_range[1])
    span = max(0.0, f_end - f_start)
    if span <= 0.0:
        return [int(round(f_start))] * req_frames
    if frame_step and frame_step > 0:
        total_len = span + 1.0
        result = []
        for i in range(req_frames):
            pos = f_start + ((i * frame_step) % total_len)
            result.append(int(round(min(f_end, max(f_start, pos)))))
        return result
    return [int(round(f_start + (span * i / float(req_frames)))) for i in range(req_frames)]


def _bounds(objs):
    pts = []
    for o in objs:
        if o.type == "MESH":
            pts += [o.matrix_world @ mathutils.Vector(c) for c in o.bound_box]
    if not pts:
        return mathutils.Vector((0, 0, 0)), mathutils.Vector((0, 0, 0))
    mn = mathutils.Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = mathutils.Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return mn, mx


def _normalize(objs, fit_height: float):
    """Centra em XY e apoia em Z=0 usando um Pivot filho de Holder (gira no próprio centro)."""
    holder = bpy.data.objects.new("Holder", None)
    pivot = bpy.data.objects.new("Pivot", None)
    bpy.context.scene.collection.objects.link(holder)
    bpy.context.scene.collection.objects.link(pivot)
    pivot.parent = holder

    obj_set = set(objs)
    for o in objs:
        if o.parent is None or o.parent not in obj_set:
            o.parent = pivot

    bpy.context.view_layer.update()
    mn, mx = _bounds(objs)
    h = max(0.01, mx.z - mn.z)
    s = (fit_height / h) if fit_height and fit_height > 0 else 1.0
    holder.scale = (s, s, s)
    bpy.context.view_layer.update()

    # Calcula o deslocamento no espaço local do pivot (antes da rotação de holder)
    pivot.location = (
        -((mn.x + mx.x) / 2.0),
        -((mn.y + mx.y) / 2.0),
        -mn.z,
    )
    bpy.context.view_layer.update()
    return holder, pivot


def _setup_camera(scene, ortho_scale: float, focus_z: float):
    cam_data = bpy.data.cameras.new("IsoCam")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = ortho_scale
    cam_data.clip_start = 0.1
    cam_data.clip_end = 200
    cam = bpy.data.objects.new("IsoCam", cam_data)
    scene.collection.objects.link(cam)
    cam.rotation_euler = (math.radians(60), 0.0, math.radians(45))
    forward = cam.rotation_euler.to_matrix() @ mathutils.Vector((0, 0, -1))
    cam.location = mathutils.Vector((0, 0, focus_z)) - forward * 20.0
    scene.camera = cam


def _setup_lights(scene, cfg: dict):
    key = float(cfg.get("key", 3.0))
    fill = float(cfg.get("fill", 0.6))
    amb = float(cfg.get("ambient", 0.35))
    tint = tuple(cfg.get("tint", (1.0, 0.95, 0.85)))[:3]

    world = bpy.data.worlds.new("IsoWorld")
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.55, 0.6, 0.7, 1.0)
        bg.inputs[1].default_value = amb
    scene.world = world

    sun = bpy.data.objects.new("Key", bpy.data.lights.new("Key", "SUN"))
    sun.data.energy = key
    sun.data.color = tint
    sun.data.angle = math.radians(6)
    sun.rotation_euler = (math.radians(48), math.radians(8), math.radians(-35))
    scene.collection.objects.link(sun)

    f = bpy.data.objects.new("Fill", bpy.data.lights.new("Fill", "SUN"))
    f.data.energy = fill
    f.data.color = (0.55, 0.68, 1.0)
    f.rotation_euler = (math.radians(60), 0.0, math.radians(145))
    scene.collection.objects.link(f)


def _clear_model(holder, pivot, objs, imported_actions):
    for o in list(objs) + [pivot, holder]:
        try:
            bpy.data.objects.remove(o, do_unlink=True)
        except Exception:
            pass
    for act in list(imported_actions):
        try:
            bpy.data.actions.remove(act, do_unlink=True)
        except Exception:
            pass


def _save_png(scene, path: str):
    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)


def main() -> None:
    with open(_spec_path(), "r", encoding="utf-8") as fh:
        spec = json.load(fh)
    scene = _reset_scene()
    out_dir = spec["out_dir"]
    os.makedirs(out_dir, exist_ok=True)
    dirs = _resolve_directions(spec.get("directions"))
    width = int(spec.get("width", 960))
    height = int(spec.get("height", 540))
    default_action = str(spec.get("action") or "")
    default_anim_path = str(spec.get("anim_path") or "")
    default_strip_rm = bool(spec.get("strip_root_motion", True))
    default_frames = max(1, int(spec.get("frames") or 1))
    default_step = max(0, int(spec.get("frame_step") or 0))

    _engine(scene, int(spec.get("samples", 16)))
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    if spec.get("pixel_art", True):
        scene.render.filter_size = 0.0  # bordas nítidas, sem anti-aliasing "borrado"
    _setup_camera(scene, float(spec.get("ortho_scale", 10)), float(spec.get("focus_z", 0.9)))
    _setup_lights(scene, spec.get("light") or {})

    manifest = []
    for item in spec.get("items", []):
        name = str(item.get("name") or os.path.splitext(os.path.basename(item["path"]))[0])
        item_action_query = str(item.get("action") if item.get("action") is not None else default_action)
        item_anim_path = str(item.get("anim_path") if item.get("anim_path") is not None else default_anim_path)
        item_strip_rm = bool(item.get("strip_root_motion") if item.get("strip_root_motion") is not None else default_strip_rm)
        item_frames = max(1, int(item.get("frames") if item.get("frames") is not None else default_frames))
        item_step = max(0, int(item.get("frame_step") if item.get("frame_step") is not None else default_step))

        res = mixamo_utils.import_animated_character(
            char_path=item["path"],
            anim_path=item_anim_path or None,
            strip_root_motion=item_strip_rm,
            action_hint=item_action_query,
            duration_frames=max(1, item_frames),
            use_nla=False,
        )
        if not res or not res.get("objects"):
            err_msg = (
                f"Modelo '{name}' sem malha (Without Skin) ou falha ao importar: {os.path.basename(item['path'])}"
            )
            print(f"[iso] ERRO: {err_msg}")
            manifest.append({"name": name, "path": item["path"], "error": err_msg})
            continue

        objs = res["objects"]
        imported_actions = res["actions"]
        armatures = res["armatures"]
        candidates = res["available_actions"]
        selected_action = res["selected_action"]

        if armatures and selected_action is not None:
            frame_indices = _compute_frame_indices(selected_action, item_frames, item_step)
            animated = item_frames > 1
            scene.frame_set(frame_indices[0])
            print(
                f"[iso] Rig detectado em {name}: action='{selected_action.name}', "
                f"anim='{os.path.basename(item_anim_path) if item_anim_path else 'interna'}', "
                f"in_place={item_strip_rm}, frames={frame_indices}"
            )
        else:
            frame_indices = [1]
            animated = False
            scene.frame_set(1)

        holder, pivot = _normalize(objs, float(item.get("fit_height", 0) or 0))
        files = {}
        entries = []

        for d in dirs:
            holder.rotation_euler = (0.0, 0.0, math.radians(DIR_ANGLES[d]))
            for f_pos, src_frame in enumerate(frame_indices, start=1):
                scene.frame_set(src_frame)
                bpy.context.view_layer.update()
                if animated:
                    fname = f"{name}_{d}_f{f_pos:02d}.png"
                else:
                    fname = f"{name}_{d}.png"
                path = os.path.join(out_dir, fname)
                _save_png(scene, path)
                if d not in files:
                    files[d] = path
                entries.append(
                    {
                        "name": name,
                        "file": fname,
                        "path": path,
                        "direction": d,
                        "frame": f_pos,
                        "source_frame": src_frame,
                        "w": width,
                        "h": height,
                        "offX": 0,
                        "offY": 0,
                        "origW": width,
                        "origH": height,
                    }
                )
                print(f"[iso] {name} {d} f{f_pos:02d} (src={src_frame}) -> {path}")

        manifest.append(
            {
                "name": name,
                "path": item["path"],
                "has_armature": bool(armatures),
                "available_actions": [a.name for a in candidates],
                "action_used": selected_action.name if selected_action else "",
                "anim_path": item_anim_path,
                "strip_root_motion": item_strip_rm,
                "animated": animated,
                "directions": dirs,
                "origW": width,
                "origH": height,
                "files": files,
                "entries": entries,
            }
        )
        _clear_model(holder, pivot, objs, imported_actions)

    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
