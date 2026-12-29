"""Renderiza sprites 2D isom\u00e9tricos estilo Project Zomboid a partir de modelos 3D (Blender headless).

Uso:
  blender -b --factory-startup --python blender_studio/render_iso_sprites.py -- spec.json

Baseado no template da comunidade (pz_template.blend): c\u00e2mera ORTOGR\u00c1FICA com rota\u00e7\u00e3o
(60\u00b0, 0\u00b0, 45\u00b0), ortho_scale 10, fundo transparente, 4 dire\u00e7\u00f5es (S/W/N/E) por rota\u00e7\u00e3o do
modelo e filtro de pixel 0 (bordas n\u00edtidas, visual \"pixel\" do jogo). Um \u00fanico processo
Blender renderiza v\u00e1rios modelos (custo de startup amortizado).

spec = {
  "out_dir": "...",
  "items": [{"name": "shelf", "path": "...glb", "fit_height": 2.0}],
  "directions": ["S","W","N","E"],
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

DIR_ANGLES = {"S": 0.0, "W": 90.0, "N": 180.0, "E": 270.0}


def _spec_path() -> str:
    if "--" not in sys.argv or sys.argv.index("--") + 1 >= len(sys.argv):
        raise RuntimeError("Passe o JSON ap\u00f3s '--'.")
    return sys.argv[sys.argv.index("--") + 1]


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
    before = set(bpy.data.objects)
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=path)
    else:
        raise RuntimeError(f"Extens\u00e3o n\u00e3o suportada: {ext}")
    return [o for o in bpy.data.objects if o not in before]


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
    """Centra em XY, apoia no ch\u00e3o e (opcional) escala para altura em metros. Retorna holder."""
    holder = bpy.data.objects.new("Holder", None)
    bpy.context.scene.collection.objects.link(holder)
    for o in objs:
        if o.parent is None:
            o.parent = holder
    bpy.context.view_layer.update()
    mn, mx = _bounds(objs)
    h = max(0.01, mx.z - mn.z)
    s = (fit_height / h) if fit_height and fit_height > 0 else 1.0
    holder.scale = (s, s, s)
    bpy.context.view_layer.update()
    mn, mx = _bounds(objs)
    holder.location = (-(mn.x + mx.x) / 2.0, -(mn.y + mx.y) / 2.0, -mn.z)
    return holder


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


def _clear_model(holder, objs):
    for o in list(objs) + [holder]:
        try:
            bpy.data.objects.remove(o, do_unlink=True)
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
    dirs = [d for d in (spec.get("directions") or ["S", "W", "N", "E"]) if d in DIR_ANGLES]
    _engine(scene, int(spec.get("samples", 16)))
    scene.render.resolution_x = int(spec.get("width", 960))
    scene.render.resolution_y = int(spec.get("height", 540))
    scene.render.resolution_percentage = 100
    if spec.get("pixel_art", True):
        scene.render.filter_size = 0.0  # bordas n\u00edtidas, sem anti-aliasing "borrado"
    _setup_camera(scene, float(spec.get("ortho_scale", 10)), float(spec.get("focus_z", 0.9)))
    _setup_lights(scene, spec.get("light") or {})

    manifest = []
    for item in spec.get("items", []):
        name = str(item.get("name") or os.path.splitext(os.path.basename(item["path"]))[0])
        try:
            objs = _import(item["path"])
            holder = _normalize(objs, float(item.get("fit_height", 0) or 0))
        except Exception as exc:
            print(f"[iso] ERRO importando {name}: {exc}")
            manifest.append({"name": name, "error": str(exc)})
            continue
        files = {}
        for d in dirs:
            holder.rotation_euler = (0.0, 0.0, math.radians(DIR_ANGLES[d]))
            bpy.context.view_layer.update()
            # recentra ap\u00f3s rota\u00e7\u00e3o para manter o objeto no centro do tile
            path = os.path.join(out_dir, f"{name}_{d}.png")
            _save_png(scene, path)
            files[d] = path
            print(f"[iso] {name} {d} -> {path}")
        manifest.append({"name": name, "files": files})
        _clear_model(holder, objs)

    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
