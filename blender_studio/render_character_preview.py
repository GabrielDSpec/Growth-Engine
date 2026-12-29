"""Renderizador headless de preview 3D (retrato corpo-inteiro) do Criador de Personagens PZ.

Uso:
  blender --background --factory-startup --python blender_studio/render_character_preview.py -- <spec.json>

Gera um PNG `512×768` com iluminação de estúdio (Key/Fill/Rim + Contact Shadow), `AgX`
e `12 samples` em `BLENDER_EEVEE` usando o rig nativo `Bip01` (ou fallback `.fbx` Mixamo).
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
import pz_native_rig  # noqa: E402


def _parse_spec_path() -> str:
    if "--" not in sys.argv:
        raise RuntimeError("Passe o caminho do JSON de spec após '--'.")
    idx = sys.argv.index("--")
    if idx + 1 >= len(sys.argv):
        raise RuntimeError("Caminho do spec.json ausente após '--'.")
    return sys.argv[idx + 1]


def _setup_studio_world(scene) -> None:
    world = bpy.data.worlds.new("PZCharPreviewWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        # #0e1520 em linear aproximado
        bg.inputs[0].default_value = (0.012, 0.020, 0.036, 1.0)
        bg.inputs[1].default_value = 0.85


def _setup_studio_floor_and_shadow() -> None:
    # Disco de chão fosco sutil
    bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=1.45, depth=0.04, location=(0.0, 0.0, -0.02))
    floor = bpy.context.active_object
    floor.name = "StudioFloor"
    mat_floor = bpy.data.materials.new("StudioFloorMat")
    mat_floor.use_nodes = True
    bsdf = mat_floor.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.035, 0.048, 0.070, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.88
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.12
    floor.data.materials.append(mat_floor)

    # Sombra de contato (blob shadow) sob os pés
    mat_sh = bpy.data.materials.new("StudioContactShadow")
    mat_sh.use_nodes = True
    if hasattr(mat_sh, "surface_render_method"):
        try:
            mat_sh.surface_render_method = "BLENDED"
        except Exception:
            pass
    nt = mat_sh.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.inputs["Color"].default_value = (0.005, 0.008, 0.012, 1.0)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Location"].default_value = (-1.0, -1.0, 0.0)
    mp.inputs["Scale"].default_value = (2.0, 2.0, 1.0)
    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "SPHERICAL"
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.08
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].position = 0.85
    ramp.color_ramp.elements[1].color = (0.68, 0.68, 0.68, 1.0)
    nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], grad.inputs["Vector"])
    nt.links.new(grad.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mix_sh.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(diff.outputs["BSDF"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0.0, 0.0, 0.004))
    blob = bpy.context.active_object
    blob.name = "ContactShadow"
    blob.scale = (0.92, 0.66, 1.0)
    blob.data.materials.append(mat_sh)
    if hasattr(blob, "visible_shadow"):
        blob.visible_shadow = False


def _add_area_light(name: str, location, target, energy: float, color, size: float) -> None:
    bpy.ops.object.light_add(type="AREA", location=location)
    obj = bpy.context.active_object
    obj.name = name
    obj.data.energy = energy
    obj.data.color = color
    obj.data.size = size
    direction = mathutils.Vector(target) - mathutils.Vector(location)
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _load_character(spec: dict):
    gender = "female" if str(spec.get("gender") or "male").strip().lower().startswith("f") else "male"
    role = "zombie" if str(spec.get("role") or "survivor").strip().lower() == "zombie" else "survivor"
    game_dir = str(spec.get("game_dir") or "") or None
    cache_dir = str(spec.get("cache_dir") or "") or None
    skin_png_path = str(spec.get("skin_png_path") or "") or None
    gear = spec.get("gear") if isinstance(spec.get("gear"), dict) else {}
    idle_anim_path = str(spec.get("idle_anim_path") or "")
    fallback_model_path = str(spec.get("fallback_model_path") or "")

    rim_col = (0.58, 0.90, 0.45, 1.0) if role == "zombie" else (0.55, 0.78, 1.0, 1.0)
    loaded = None
    try:
        loaded = pz_native_rig.load_pz_native_rig(gender=gender, game_dir=game_dir, cache_dir=cache_dir)
    except Exception as exc:
        print(f"[render_character_preview] Rig Bip01 indisponível, usando fallback FBX: {exc}")

    if loaded:
        arm_obj, body_mesh = loaded
        all_meshes = [body_mesh]
        if idle_anim_path and os.path.isfile(idle_anim_path):
            try:
                pz_native_rig.apply_pz_x_animation(
                    arm_obj,
                    idle_anim_path,
                    strip_root_motion=True,
                    target_fps=24,
                    duration_frames=24,
                    use_nla=False,
                )
            except Exception as exc:
                print(f"[render_character_preview] Aviso ao aplicar idle: {exc}")

        mixamo_utils.apply_pz_cutscene_style(
            [body_mesh],
            role=role,
            skin_png_path=skin_png_path,
            is_pz_native_mesh=bool(skin_png_path and os.path.isfile(skin_png_path)),
            rim_color=rim_col,
            rim_strength=0.16,
        )
        gear_meshes = pz_native_rig.attach_pz_character_gear(
            arm_obj,
            gear,
            rim_color=rim_col,
            rim_strength=0.14,
        )
        all_meshes.extend(gear_meshes)

        holder = bpy.data.objects.new("PreviewHolder", None)
        bpy.context.collection.objects.link(holder)
        arm_obj.parent = holder
        return holder, all_meshes

    if fallback_model_path and os.path.isfile(fallback_model_path):
        res = mixamo_utils.import_animated_character(
            char_path=fallback_model_path,
            anim_path=None,
            strip_root_motion=True,
            duration_frames=2,
            use_nla=False,
        )
        if res and res.get("objects"):
            objs = res["objects"]
            mixamo_utils.apply_pz_cutscene_style(
                objs,
                role=role,
                skin_png_path=skin_png_path,
                is_pz_native_mesh=bool(skin_png_path and os.path.isfile(skin_png_path)),
                rim_color=rim_col,
                rim_strength=0.16,
            )
            holder = bpy.data.objects.new("PreviewHolder", None)
            bpy.context.collection.objects.link(holder)
            objs_set = set(objs)
            for o in objs:
                if o.parent is None or o.parent not in objs_set:
                    o.parent = holder
            meshes = [o for o in objs if o.type == "MESH"]
            return holder, meshes

    raise RuntimeError("Nenhum modelo 3D (Bip01 ou FBX) disponível para renderizar o preview.")


def build_and_render(spec: dict) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    width = int(spec.get("width") or 512)
    height = int(spec.get("height") or 768)
    samples = max(4, min(64, int(spec.get("samples") or 12)))
    output_png = str(spec.get("output_png") or "")
    if not output_png:
        raise RuntimeError("Campo 'output_png' obrigatório.")

    _setup_studio_world(scene)
    _setup_studio_floor_and_shadow()

    holder, all_meshes = _load_character(spec)
    scene.frame_set(1)
    bpy.context.view_layer.update()

    # Normaliza altura para 1.80m e centraliza X/Y com pés exatamente em Z=0
    deps = bpy.context.evaluated_depsgraph_get()
    min_x = min_y = min_z = float("inf")
    max_x = max_y = max_z = float("-inf")
    for m in all_meshes:
        ev = m.evaluated_get(deps)
        me = ev.to_mesh()
        mw = ev.matrix_world
        for v in me.vertices:
            wv = mw @ v.co
            min_x, max_x = min(min_x, wv.x), max(max_x, wv.x)
            min_y, max_y = min(min_y, wv.y), max(max_y, wv.y)
            min_z, max_z = min(min_z, wv.z), max(max_z, wv.z)
        ev.to_mesh_clear()

    if math.isfinite(min_z) and max_z > min_z:
        span_z = max(0.01, max_z - min_z)
        scale = 1.80 / span_z
        holder.scale = (scale, scale, scale)
        bpy.context.view_layer.update()

        cx = (min_x + max_x) * 0.5 * scale
        cy = (min_y + max_y) * 0.5 * scale
        holder.location = (-cx, -cy, -min_z * scale)

    # Pose frontal 3/4 elegante (no rig PZ convertido por C, a frente do personagem aponta para +Y)
    holder.rotation_euler = (0.0, 0.0, math.radians(158.0))
    bpy.context.view_layer.update()

    # Iluminação de estúdio (Key quente-neutra, Fill suave, Rim fria)
    _add_area_light("KeyLight", (2.2, -3.2, 2.5), (0.0, 0.0, 1.0), 195.0, (1.0, 0.94, 0.86), 2.2)
    _add_area_light("FillLight", (-2.6, -2.2, 1.4), (0.0, 0.0, 0.9), 65.0, (0.76, 0.86, 1.0), 2.8)
    _add_area_light("RimLight", (-1.8, 2.4, 2.3), (0.0, 0.0, 1.1), 165.0, (0.62, 0.82, 1.0), 2.0)

    # Câmera retrato corpo-inteiro (lente 55mm)
    target = mathutils.Vector((0.0, 0.0, 0.94))
    cam_loc = mathutils.Vector((0.0, -4.15, 1.12))
    bpy.ops.object.camera_add(location=cam_loc)
    cam = bpy.context.active_object
    cam.name = "PreviewCam"
    cam.data.lens = 55.0
    cam.data.clip_start = 0.1
    cam.data.clip_end = 50.0
    cam.rotation_euler = (target - cam_loc).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam

    scene.render.engine = "BLENDER_EEVEE"
    if hasattr(scene, "eevee"):
        if hasattr(scene.eevee, "taa_render_samples"):
            scene.eevee.taa_render_samples = samples
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = 0.15

    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"

    os.makedirs(os.path.dirname(output_png), exist_ok=True)
    tmp_png = f"{output_png}.tmp.png"
    scene.render.filepath = tmp_png
    bpy.ops.render.render(write_still=True)
    if os.path.isfile(tmp_png) and os.path.getsize(tmp_png) > 0:
        os.replace(tmp_png, output_png)
    else:
        raise RuntimeError("Blender não gravou o PNG de preview esperado.")


if __name__ == "__main__":
    build_and_render(json.loads(open(_parse_spec_path(), "r", encoding="utf-8").read()))
