"""Luz de 3 pontos, SSS de pele, brilho nos olhos e câmeras paramétricas (Blender 5.x)."""

import math
import re

import bpy
from mathutils import Vector

# altura do alvo e do enquadramento como fração da altura do personagem
CAMERAS = {
    "portrait_85mm": {"lens": 85, "target": 0.89, "frame": 0.30, "yaw": 0, "pitch": 0, "fstop": 2.8},
    "medium_50mm": {"lens": 50, "target": 0.74, "frame": 0.58, "yaw": 15, "pitch": 3, "fstop": 4.0},
    "full_body_35mm": {"lens": 35, "target": 0.50, "frame": 1.15, "yaw": 0, "pitch": 3, "fstop": 8.0},
    "low_angle": {"lens": 35, "target": 0.47, "frame": 1.34, "yaw": 20, "pitch": -18, "fstop": 5.6},
    "over_shoulder": {"lens": 50, "target": 0.80, "frame": 0.50, "yaw": 150, "pitch": 8, "fstop": 2.8},
    "orbit_turntable": {"lens": 50, "target": 0.50, "frame": 1.15, "yaw": 0, "pitch": 5, "fstop": 8.0},
}
ASPECTS = {"9:16": (768, 1344), "4:5": (896, 1120), "16:9": (1344, 768)}
SKIN = re.compile(r"skin|pele|body|face|head|torso|arm|leg", re.I)
EYE = re.compile(r"eye|iris|cornea|sclera|olho", re.I)


def clear_cameras_and_lights():
    for obj in [o for o in bpy.context.scene.objects if o.type in ("CAMERA", "LIGHT")]:
        bpy.data.objects.remove(obj, do_unlink=True)


def bounds():
    """Caixa das malhas renderizáveis já deformadas por pose e shape keys."""
    graph = bpy.context.evaluated_depsgraph_get()
    low, high = Vector((1e9,) * 3), Vector((-1e9,) * 3)
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH" or obj.hide_render:
            continue
        evaluated = obj.evaluated_get(graph)
        mesh = evaluated.to_mesh()
        for vertex in mesh.vertices:
            point = evaluated.matrix_world @ vertex.co
            for axis in range(3):
                low[axis], high[axis] = min(low[axis], point[axis]), max(high[axis], point[axis])
        evaluated.to_mesh_clear()
    if low.x > high.x:
        raise ValueError("O arquivo não tem malha renderizável.")
    return low, high


def _direction(yaw, pitch):
    """yaw 0 = de frente (personagem olha para -Y); pitch positivo = câmera acima."""
    yaw, pitch = math.radians(yaw), math.radians(pitch)
    return Vector((math.sin(yaw) * math.cos(pitch), -math.cos(yaw) * math.cos(pitch), math.sin(pitch)))


def _aim(obj, target):
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = (target - obj.location).to_track_quat("-Z", "Y")


def _add_area(name, location, target, energy, color, size):
    data = bpy.data.lights.new(name, "AREA")
    data.energy, data.color, data.size = energy, color, size
    light = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(light)
    light.location = location
    _aim(light, target)
    return light


def setup_lights(low, high, yaw):
    """Key quente suave, fill fria e rim de recorte, girando junto com a câmera."""
    height = max(high.z - low.z, 0.1)
    center = (low + high) / 2
    power = height * height
    for name, az, el, dist, energy, color, size in (
        ("key", -38, 30, 1.6, 34, (1.0, 0.88, 0.76), 0.6),
        ("fill", 52, 8, 1.8, 11, (0.72, 0.82, 1.0), 1.0),
        ("rim", 150, 35, 1.4, 42, (0.85, 0.90, 1.0), 0.25),
    ):
        location = center + _direction(yaw + az, el) * (height * dist)
        _add_area(name, location, center, energy * power, color, size * height)
    world = bpy.data.worlds.new("pixar_world")
    bpy.context.scene.world = world
    # por tipo: com a interface traduzida o nó não se chama "Background"
    background = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    background.inputs["Color"].default_value = (0.22, 0.24, 0.30, 1.0)
    background.inputs["Strength"].default_value = 0.6


def stylize_materials(height):
    """Só mexe em materiais reconhecidos pelo nome; o resto fica como o autor fez."""
    for material in bpy.data.materials:
        tree = material.node_tree
        shader = next((n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if tree else None
        if shader is None:
            continue
        inputs = shader.inputs
        if EYE.search(material.name):
            inputs["Roughness"].default_value = 0.05
            inputs["Coat Weight"].default_value = 1.0
            inputs["Coat Roughness"].default_value = 0.02
        elif SKIN.search(material.name):
            inputs["Subsurface Weight"].default_value = 0.35
            inputs["Subsurface Radius"].default_value = (1.0, 0.45, 0.25)
            inputs["Subsurface Scale"].default_value = 0.012 * height


def setup_camera(spec, low, high):
    """`spec`: preset, yaw, pitch, distance (multiplicador), aspect, scale, dof."""
    preset = CAMERAS.get(spec.get("preset") or "full_body_35mm")
    if preset is None:
        raise ValueError(f"Câmera desconhecida: {spec.get('preset')}")
    aspect = spec.get("aspect") or "9:16"
    if aspect not in ASPECTS:
        raise ValueError(f"Aspecto desconhecido: {aspect}")
    scale = max(0.1, min(2.0, float(spec.get("scale") or 1.0)))
    width, height_px = (int(round(v * scale / 8)) * 8 for v in ASPECTS[aspect])
    yaw = float(preset["yaw"] if spec.get("yaw") is None else spec["yaw"])
    pitch = max(-80.0, min(80.0, float(preset["pitch"] if spec.get("pitch") is None else spec["pitch"])))
    factor = max(0.3, min(4.0, float(spec.get("distance") or 1.0)))

    character_height = max(high.z - low.z, 0.1)
    center = (low + high) / 2
    target = Vector((center.x, center.y, low.z + character_height * preset["target"]))
    frame = character_height * preset["frame"]
    distance = frame * preset["lens"] / 36.0 * factor

    data = bpy.data.cameras.new("pixar_camera")
    data.lens, data.sensor_fit, data.sensor_height = preset["lens"], "VERTICAL", 36.0
    data.clip_start, data.clip_end = 0.01 * character_height, 100 * character_height
    camera = bpy.data.objects.new("pixar_camera", data)
    scene = bpy.context.scene
    scene.collection.objects.link(camera)
    camera.location = target + _direction(yaw, pitch) * distance
    _aim(camera, target)
    if spec.get("dof", True):
        data.dof.use_dof = True
        data.dof.focus_distance = distance
        data.dof.aperture_fstop = preset["fstop"]
    scene.camera = camera
    scene.render.resolution_x, scene.render.resolution_y = width, height_px
    scene.render.resolution_percentage = 100
    bpy.context.view_layer.update()
    return {"preset": spec.get("preset") or "full_body_35mm", "aspect": aspect, "width": width, "height": height_px,
            "yaw": yaw, "pitch": pitch, "distance": factor, "lens": preset["lens"]}
