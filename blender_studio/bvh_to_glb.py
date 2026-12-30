"""Converte um BVH (MoMask) em `.glb` só de esqueleto. Uso: blender --background --python bvh_to_glb.py -- entrada.bvh saida.glb"""

import sys

import bpy  # type: ignore

source, target = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_anim.bvh(filepath=source, axis_forward="-Z", axis_up="Y", update_scene_fps=True, update_scene_duration=True)
bpy.ops.export_scene.gltf(filepath=target, export_format="GLB", export_animations=True)
