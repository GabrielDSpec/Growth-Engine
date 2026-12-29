"""Gera personagens low-poly procedurais (sobrevivente + zumbi) em .glb, 100% originais/sem licen\u00e7a.

Uso: blender -b --factory-startup --python blender_studio/make_characters.py -- <pasta_saida>
Sa\u00edda: survivor.glb e zombie.glb (altura ~1.8 m, p\u00e9s em Z=0), prontos para a Biblioteca 3D.
"""

import math
import os
import sys

import bpy  # type: ignore


def _mat(name, rgb, rough=0.7):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    if b:
        b.inputs["Base Color"].default_value = (*rgb, 1.0)
        b.inputs["Roughness"].default_value = rough
    return m


def _lin(c):
    return tuple(v ** 2.2 for v in c)


def _part(kind, loc, scale, mat, rot=(0, 0, 0), parent=None):
    if kind == "cube":
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
    elif kind == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5, location=loc, segments=16, ring_count=10)
    else:
        bpy.ops.mesh.primitive_cylinder_add(radius=0.5, depth=1.0, location=loc, vertices=12)
    o = bpy.context.active_object
    o.scale = scale
    o.rotation_euler = tuple(math.radians(a) for a in rot)
    o.data.materials.append(mat)
    bpy.ops.object.shade_smooth()
    if parent:
        o.parent = parent
    return o


def build(kind: str):
    zombie = kind == "zombie"
    skin = _mat("Skin", _lin((0.45, 0.58, 0.38) if zombie else (0.80, 0.60, 0.45)), 0.8)
    shirt = _mat("Shirt", _lin((0.32, 0.30, 0.25) if zombie else (0.15, 0.35, 0.65)), 0.9)
    pants = _mat("Pants", _lin((0.14, 0.13, 0.12) if zombie else (0.18, 0.2, 0.28)), 0.9)
    hair = _mat("Hair", _lin((0.08, 0.06, 0.05)), 0.9)
    root = bpy.data.objects.new(kind, None)
    bpy.context.scene.collection.objects.link(root)
    lean = 12 if zombie else 0
    _part("cube", (0, 0, 1.15), (0.46, 0.26, 0.62), shirt, rot=(lean, 0, 0), parent=root)
    _part("sphere", (0, -0.04 if zombie else 0, 1.62), (0.26, 0.26, 0.30), skin, parent=root)
    _part("sphere", (0, 0.02, 1.68), (0.27, 0.27, 0.26), hair, parent=root)
    for sx in (-1, 1):
        _part("cylinder", (sx * 0.14, 0, 0.42), (0.17, 0.17, 0.84), pants, parent=root)
        if zombie:  # bra\u00e7os esticados \u00e0 frente
            _part("cylinder", (sx * 0.32, -0.30, 1.30), (0.12, 0.12, 0.62), skin, rot=(-90, 0, 0), parent=root)
        else:
            _part("cylinder", (sx * 0.31, 0, 1.15), (0.12, 0.12, 0.62), skin, rot=(0, 0, sx * 6), parent=root)
    return root


def main():
    out = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else os.getcwd()
    os.makedirs(out, exist_ok=True)
    for kind in ("survivor", "zombie"):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        build(kind)
        bpy.ops.object.select_all(action="SELECT")
        path = os.path.join(out, f"{kind}.glb")
        bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True)
        print("[chars] gerado", path)


if __name__ == "__main__":
    main()
