"""Manequim adulto articulado, com 4 shape keys (3 na malha principal + 1 na extensão acoplada).

    blender --background --python create_test_mannequin.py [-- --job {"output": "..."}]
"""

import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import read_job  # noqa: E402

DEFAULT = Path(__file__).resolve().parents[1] / "assets" / "3d" / "characters" / "test_mannequin.blend"
# osso: (cabeça, cauda, pai). Personagem de frente para -Y, 1,75 m, proporção adulta (~7 cabeças).
BONES = {
    "spine": ((0, 0, 0.92), (0, 0, 1.18), None),
    "chest": ((0, 0, 1.18), (0, 0, 1.46), "spine"),
    "head": ((0, 0, 1.50), (0, 0, 1.75), "chest"),
    **{f"{n}.{s}": v for s, x in (("L", 1), ("R", -1)) for n, v in {
        "upper_arm": ((0.21 * x, 0, 1.40), (0.31 * x, 0, 1.12), "chest"),
        "forearm": ((0.31 * x, 0, 1.12), (0.40 * x, 0, 0.83), f"upper_arm.{s}"),
        "thigh": ((0.10 * x, 0, 0.94), (0.11 * x, 0, 0.51), "spine"),
        "shin": ((0.11 * x, 0, 0.51), (0.12 * x, 0, 0.04), f"thigh.{s}"),
    }.items()},
}


def material(name, color, roughness=0.45):
    mat = bpy.data.materials.new(name)
    shader = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value = (*color, 1.0)
    shader.inputs["Roughness"].default_value = roughness
    return mat


class Builder:
    """Acumula peças numa malha, lembrando os vértices, o osso e o material de cada uma."""

    def __init__(self):
        self.bm, self.parts = bmesh.new(), {}

    def _register(self, part, bone, verts, slot):
        self.parts[part] = (bone, verts)  # índices só no fim: o BMesh reaproveita posições apagadas
        for face in {f for v in verts for f in v.link_faces}:
            face.material_index, face.smooth = slot, True

    def ball(self, part, bone, center, scale, slot=0):
        matrix = Matrix.Translation(center) @ Matrix.Diagonal((*scale, 1.0))
        verts = bmesh.ops.create_uvsphere(self.bm, u_segments=32, v_segments=20, radius=1.0, matrix=matrix)["verts"]
        self._register(part, bone, verts, slot)

    def limb(self, part, bone, start, end, r1, r2, slot=0):
        start, end = Vector(start), Vector(end)
        axis = end - start
        matrix = Matrix.Translation((start + end) / 2) @ axis.to_track_quat("Z", "Y").to_matrix().to_4x4()
        verts = bmesh.ops.create_cone(self.bm, cap_ends=True, segments=24, radius1=r1, radius2=r2,
                                      depth=axis.length, matrix=matrix)["verts"]
        self._register(part, bone, verts, slot)

    def object(self, name, materials, rig, parent):
        mesh = bpy.data.meshes.new(name)
        self.bm.verts.index_update()
        self.parts = {k: (bone, [v.index for v in verts if v.is_valid]) for k, (bone, verts) in self.parts.items()}
        self.bm.to_mesh(mesh)
        self.bm.free()
        for mat in materials:
            mesh.materials.append(mat)
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.scene.collection.objects.link(obj)
        for bone, indices in self.parts.values():
            group = obj.vertex_groups.get(bone) or obj.vertex_groups.new(name=bone)
            group.add(indices, 1.0, "REPLACE")
        obj.parent = parent
        obj.modifiers.new("Armature", "ARMATURE").object = rig
        return obj


def shape_key(obj, name, indices, move):
    if not obj.data.shape_keys:
        obj.shape_key_add(name="Basis", from_mix=False)
    key = obj.shape_key_add(name=name, from_mix=False)
    key.slider_min, key.slider_max = 0.0, 1.0
    for index in indices:
        key.data[index].co = move(obj.data.vertices[index].co.copy())
    key.value = 0.0


def build(output):
    bpy.ops.wm.read_homefile(use_empty=True)
    scene = bpy.context.scene

    armature = bpy.data.armatures.new("mannequin_rig")
    rig = bpy.data.objects.new("mannequin_rig", armature)
    scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    for name, (head, tail, parent) in BONES.items():
        bone = armature.edit_bones.new(name)
        bone.head, bone.tail = head, tail
        if parent:
            bone.parent = armature.edit_bones[parent]
    bpy.ops.object.mode_set(mode="OBJECT")

    skin = material("skin", (0.62, 0.34, 0.23), 0.5)
    cloth = material("suit", (0.05, 0.14, 0.32), 0.6)
    lips = material("lips", (0.35, 0.06, 0.07), 0.35)
    body = Builder()
    body.ball("torso", "chest", (0, 0, 1.28), (0.17, 0.11, 0.20), 1)
    body.ball("hips", "spine", (0, 0, 1.00), (0.15, 0.11, 0.13), 1)
    body.limb("waist", "spine", (0, 0, 1.00), (0, 0, 1.22), 0.12, 0.125, 1)
    body.limb("neck", "chest", (0, 0, 1.43), (0, 0, 1.56), 0.045, 0.042)
    body.ball("head", "head", (0, 0, 1.63), (0.10, 0.10, 0.125))
    body.ball("nose", "head", (0, -0.102, 1.62), (0.017, 0.022, 0.022))
    body.ball("mouth", "head", (0, -0.092, 1.575), (0.032, 0.008, 0.008), 2)
    for side, x in (("L", 1), ("R", -1)):
        for part, r1, r2, slot in (("upper_arm", 0.055, 0.040, 1), ("forearm", 0.040, 0.028, 0),
                                   ("thigh", 0.085, 0.056, 1), ("shin", 0.056, 0.036, 1)):
            head, tail, _ = BONES[f"{part}.{side}"]
            body.limb(f"{part}.{side}", f"{part}.{side}", head, tail, r1, r2, slot)
        body.ball(f"shoulder.{side}", f"upper_arm.{side}", (0.20 * x, 0, 1.40), (0.062, 0.062, 0.062), 1)
        body.ball(f"elbow.{side}", f"forearm.{side}", (0.31 * x, 0, 1.12), (0.042, 0.042, 0.042), 1)
        body.ball(f"knee.{side}", f"shin.{side}", (0.11 * x, 0, 0.51), (0.058, 0.058, 0.058), 1)
        body.ball(f"hand.{side}", f"forearm.{side}", (0.415 * x, -0.005, 0.775), (0.030, 0.022, 0.055))
        body.ball(f"foot.{side}", f"shin.{side}", (0.12 * x, -0.045, 0.035), (0.052, 0.115, 0.035), 1)
    mesh = body.object("mannequin_body", (skin, cloth, lips), rig, rig)
    parts = body.parts

    torso = parts["torso"][1] + parts["waist"][1]
    shape_key(mesh, "BODY_torso_width", torso, lambda c: Vector((c.x * 1.25, c.y * 1.08, c.z)))
    shape_key(mesh, "BODY_head_round", parts["head"][1],
              lambda c: Vector((c.x * 1.10, c.y, 1.63 + (c.z - 1.63) * 0.94)))
    shape_key(mesh, "FACE_smile", parts["mouth"][1],
              lambda c: Vector((c.x * 1.2, c.y, c.z + 0.022 * (c.x / 0.032) ** 2)))

    eyes = Builder()
    for side, x in (("L", 1), ("R", -1)):
        eyes.ball(f"white.{side}", "head", (0.036 * x, -0.083, 1.648), (0.021, 0.016, 0.019), 0)
        eyes.ball(f"iris.{side}", "head", (0.036 * x, -0.097, 1.648), (0.010, 0.005, 0.010), 1)
    eyes.object("mannequin_eyes", (material("eye_sclera", (0.75, 0.75, 0.76), 0.1),
                                   material("eye_iris", (0.03, 0.16, 0.08), 0.05)), rig, mesh)

    hair = Builder()
    hair.ball("cap", "head", (0, 0.018, 1.665), (0.112, 0.108, 0.108))
    hair.ball("tail", "head", (0, 0.105, 1.60), (0.045, 0.045, 0.085))
    graft = hair.object("mannequin_graft_hair", (material("hair", (0.16, 0.05, 0.015), 0.35),), rig, mesh)
    # abre a frente do capacete para o rosto não ficar coberto
    for vertex in graft.data.vertices:
        if vertex.co.y < -0.045 and vertex.co.z < 1.715:
            vertex.co.y = -0.045
    tail = [v.index for v in graft.data.vertices if v.co.y > 0.06 and v.co.z < 1.69]
    shape_key(graft, "GRAFT_hair_length", tail,
              lambda c: Vector((c.x, c.y, c.z - 0.9 * max(0.0, 1.69 - c.z))))
    graft["geograft"] = True

    rig["ik_fk"] = 0.0
    armature["mustard_outfit_visible"] = True
    rig.pose.bones["head"]["look_strength"] = 0.5

    output.parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(output))
    print(f"Manequim salvo em {output}")


if __name__ == "__main__":
    build(Path(read_job().get("output") or DEFAULT))
