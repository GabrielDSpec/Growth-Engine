"""Script headless Blender (bpy) para renderização 3D cinematográfica da Fábrica de Vídeos.

Uso:
  blender --background --factory-startup --python blender_studio/render_scene.py -- <scene_spec.json>

Compatível com Blender 4.0+ / 5.x (EEVEE Next com sombras suaves, iluminação PBR,
neblina volumétrica atmosférica, câmera com Depth of Field e importação automática de
modelos reais .glb/.gltf/.fbx/.obj cadastrados na Biblioteca 3D).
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

SCRIPT_VERSION = "2.8"
DEFAULT_ACTION_PRIORITY = "walk|idle|run|attack"


def _parse_spec_path() -> str:
    if "--" not in sys.argv:
        raise RuntimeError("Passe o caminho do JSON de cena após '--'.")
    idx = sys.argv.index("--")
    if idx + 1 >= len(sys.argv):
        raise RuntimeError("Caminho do arquivo scene_spec.json ausente após '--'.")
    return sys.argv[idx + 1]


def _hex_to_rgba(hex_str: str, default=(0.12, 0.16, 0.2, 1.0)):
    s = str(hex_str or "").strip().lstrip("#")
    if len(s) != 6:
        return default
    try:
        r = int(s[0:2], 16) / 255.0
        g = int(s[2:4], 16) / 255.0
        b = int(s[4:6], 16) / 255.0
        # Converte sRGB -> linear para shaders Principled BSDF do Blender
        return (r ** 2.2, g ** 2.2, b ** 2.2, 1.0)
    except ValueError:
        return default


def _make_pbr_material(name: str, rgba, roughness: float = 0.7, metallic: float = 0.0, emission=None, emission_strength: float = 0.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = roughness
        bsdf.inputs["Metallic"].default_value = metallic
        if emission is not None and "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = emission
            bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def _make_textured_material(name: str, tex_dir: str, tint=(1.0, 1.0, 1.0, 1.0), uv_scale: float = 6.0, darken: float = 1.0):
    """Material PBR a partir de uma pasta Poly Haven (Diffuse/Rough/nor_gl .jpg). None se inválida."""
    if not tex_dir or not os.path.isdir(tex_dir):
        return None
    diff = os.path.join(tex_dir, "Diffuse.jpg")
    if not os.path.isfile(diff):
        return None
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (uv_scale, uv_scale, uv_scale)
    nt.links.new(coord.outputs["UV"], mapping.inputs["Vector"])

    def _img(fname, colorspace):
        p = os.path.join(tex_dir, fname)
        if not os.path.isfile(p):
            return None
        node = nt.nodes.new("ShaderNodeTexImage")
        node.image = bpy.data.images.load(p)
        node.image.colorspace_settings.name = colorspace
        nt.links.new(mapping.outputs["Vector"], node.inputs["Vector"])
        return node

    d = _img("Diffuse.jpg", "sRGB")
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs[0].default_value = 1.0
    mix.inputs[7].default_value = (tint[0] * darken, tint[1] * darken, tint[2] * darken, 1.0)
    nt.links.new(d.outputs["Color"], mix.inputs[6])
    nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    r = _img("Rough.jpg", "Non-Color")
    if r:
        nt.links.new(r.outputs["Color"], bsdf.inputs["Roughness"])
    n = _img("nor_gl.jpg", "Non-Color")
    if n:
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(n.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def _apply_hdri(world, hdri_path: str, strength: float = 0.8) -> bool:
    if not hdri_path or not os.path.isfile(hdri_path):
        return False
    nt = world.node_tree
    bg = nt.nodes.get("Background")
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(hdri_path)
    nt.links.new(env.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = strength
    return True


def _select_action_for_rig(imported_actions: list, armatures: list, action_hint: str = ""):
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


def _assign_action_slot_if_needed(anim_data, action) -> None:
    """Compatibilidade com Slotted Actions no Blender 4.4+/5.x."""
    if not hasattr(anim_data, "action_slot") or anim_data.action_slot is not None:
        return
    slots = getattr(action, "slots", None)
    if not slots:
        return
    for slot in slots:
        if str(getattr(slot, "target_id_type", "") or "") in ("OBJECT", ""):
            try:
                anim_data.action_slot = slot
                return
            except Exception:
                pass
    try:
        anim_data.action_slot = slots[0]
    except Exception:
        pass


def _bind_action_nla_loop(armature, action, duration_frames: int) -> int:
    ad = armature.animation_data_create()
    while ad.nla_tracks:
        ad.nla_tracks.remove(ad.nla_tracks[0])
    ad.action = action
    _assign_action_slot_if_needed(ad, action)
    slot_ref = getattr(ad, "action_slot", None) if hasattr(ad, "action_slot") else None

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


def _import_model_normalized(
    filepath: str,
    location=(0.0, 0.0, 0.0),
    rotation_z: float = 0.0,
    target_height: float = 1.9,
    action_hint: str = "",
    duration_frames: int = 90,
    anim_path: str = "",
    strip_root_motion: bool = True,
    apply_pz_role: str = "",
):
    if not filepath or not os.path.isfile(filepath):
        return None, None
    res = mixamo_utils.import_animated_character(
        char_path=filepath,
        anim_path=anim_path or None,
        strip_root_motion=strip_root_motion,
        action_hint=action_hint,
        duration_frames=duration_frames,
        use_nla=True,
    )
    if not res or not res.get("objects"):
        return None, None
    imported = res["objects"]
    if apply_pz_role:
        mixamo_utils.apply_pz_cutscene_style(imported, role=apply_pz_role, is_pz_native_mesh=False)

    holder = bpy.data.objects.new(f"Asset_{os.path.basename(filepath)}", None)
    bpy.context.collection.objects.link(holder)
    holder.location = location
    holder.rotation_euler = (0.0, 0.0, rotation_z)

    bpy.context.view_layer.update()
    imported_set = set(imported)
    min_x, max_x = float("inf"), float("-inf")
    min_y, max_y = float("inf"), float("-inf")
    min_z, max_z = float("inf"), float("-inf")
    for obj in imported:
        if obj.type == "MESH":
            for v in obj.bound_box:
                wv = obj.matrix_world @ mathutils.Vector(v)
                min_x, max_x = min(min_x, wv.x), max(max_x, wv.x)
                min_y, max_y = min(min_y, wv.y), max(max_y, wv.y)
                min_z, max_z = min(min_z, wv.z), max(max_z, wv.z)

    has_bounds = max_z > min_z and math.isfinite(min_z)
    span = max(0.01, (max_z - min_z) if has_bounds else 1.8)
    cx = (min_x + max_x) * 0.5 if has_bounds else 0.0
    cy = (min_y + max_y) * 0.5 if has_bounds else 0.0
    foot_z = min_z if has_bounds else 0.0

    pivot = bpy.data.objects.new(f"Pivot_{os.path.basename(filepath)}", None)
    bpy.context.collection.objects.link(pivot)
    pivot.parent = holder
    pivot.location = (-cx, -cy, -foot_z)
    for obj in imported:
        if obj.parent is None or obj.parent not in imported_set:
            obj.parent = pivot

    scale = target_height / span
    holder.scale = (scale, scale, scale)
    bpy.context.view_layer.update()
    meshes_only = [o for o in imported if o.type == "MESH"]
    cycle_len = int(res.get("action_cycle_frames") or duration_frames)
    mixamo_utils.ground_character_to_floor(
        holder=holder,
        meshes=meshes_only,
        floor_z=float(location[2]),
        duration_frames=max(2, min(48, cycle_len)),
        render_mode="loop",
    )
    return holder, res.get("action_cycle_frames")


def _configure_compositor(scene) -> None:
    """Compositor nativo Blender 5.3 (Fog Glow + lifted blacks anti-banding)."""
    try:
        if hasattr(scene, "compositing_node_group"):
            ng = bpy.data.node_groups.new("VFSceneComp", "CompositorNodeTree")
            scene.compositing_node_group = ng
            ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
            rl = ng.nodes.new("CompositorNodeRLayers")
            gl = ng.nodes.new("CompositorNodeGlare")
            cb = ng.nodes.new("CompositorNodeColorBalance")
            out = ng.nodes.new("NodeGroupOutput")
            if "Type" in gl.inputs:
                gl.inputs["Type"].default_value = "Fog Glow"
            if "Threshold" in gl.inputs:
                gl.inputs["Threshold"].default_value = 1.05
            if "Strength" in gl.inputs:
                gl.inputs["Strength"].default_value = 0.35
            if len(cb.inputs) > 4:
                cb.inputs[2].default_value = "Lift/Gamma/Gain"
                cb.inputs[4].default_value = (1.002, 1.0025, 1.004, 1.0)
            ng.links.new(rl.outputs["Image"], gl.inputs["Image"])
            ng.links.new(gl.outputs["Image"], cb.inputs["Image"])
            ng.links.new(cb.outputs["Image"], out.inputs["Image"])
    except Exception:
        pass


def _configure_render_engine(scene, width: int, height: int, fps: int, duration_frames: int, output_mp4: str):
    # Seleciona EEVEE Next (Blender 4.2+) ou EEVEE clássico
    available = {item.identifier for item in scene.render.bl_rna.properties["engine"].enum_items}
    if "BLENDER_EEVEE_NEXT" in available:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    elif "BLENDER_EEVEE" in available:
        scene.render.engine = "BLENDER_EEVEE"
    else:
        scene.render.engine = "CYCLES"

    # Perfil rápido 16 samples: sem raytracing/GI para eliminar flicker temporal e acelerar 25-40%
    if hasattr(scene, "eevee"):
        ev = scene.eevee
        for attr, val in (
            ("taa_render_samples", 16),
            ("use_raytracing", False),
            ("use_shadows", True),
        ):
            try:
                if hasattr(ev, attr):
                    setattr(ev, attr, val)
            except Exception:
                pass

    scene.render.resolution_x = int(width)
    scene.render.resolution_y = int(height)
    scene.render.resolution_percentage = 100
    scene.render.fps = min(24, max(12, int(fps)))
    scene.frame_start = 1
    scene.frame_end = max(2, int(duration_frames))
    scene.render.filepath = output_mp4
    # Blender 5.x exige media_type='VIDEO' antes de escolher FFMPEG
    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = "VIDEO"
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "HIGH"
    scene.render.ffmpeg.ffmpeg_preset = "GOOD"
    scene.view_settings.view_transform = "AgX" if "AgX" in {i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items} else "Filmic"
    looks = {i.identifier for i in scene.view_settings.bl_rna.properties["look"].enum_items}
    for cand_look in ("AgX - Medium High Contrast", "Medium High Contrast"):
        if cand_look in looks:
            scene.view_settings.look = cand_look
            break
    _configure_compositor(scene)


def _build_stylized_character(name: str, color_rgba, head_rgba, loc=(0, 0, 0)):
    holder = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(holder)
    holder.location = loc

    body_mat = _make_pbr_material(f"{name}_body", color_rgba, roughness=0.55)
    head_mat = _make_pbr_material(f"{name}_head", head_rgba, roughness=0.6)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0.9))
    body = bpy.context.active_object
    body.scale = (0.32, 0.22, 0.55)
    body.data.materials.append(body_mat)
    body.parent = holder

    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.22, location=(0, 0, 1.65))
    head = bpy.context.active_object
    head.data.materials.append(head_mat)
    head.parent = holder

    return holder


def build_and_render(spec: dict) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    width = int(spec.get("width") or 1080)
    height = int(spec.get("height") or 1920)
    fps = min(24, max(12, int(spec.get("fps") or 24)))
    raw_dur = int(spec.get("loop_frames") or spec.get("duration_frames") or 48)
    duration_frames = max(15, min(48, raw_dur))
    output_mp4 = str(spec["output_mp4"])
    clean_cover_jpg = str(spec.get("clean_cover_jpg") or "")
    scene_info = spec.get("scene") or {}
    preset = spec.get("preset") or {}
    models = spec.get("model_paths") or {}
    survivor_anim_path = str(spec.get("survivor_anim_path") or "")
    zombie_anim_path = str(spec.get("zombie_anim_path") or "")
    strip_root_motion = bool(spec.get("strip_root_motion", True))

    palette = preset.get("palette") or {}
    accent_rgba = _hex_to_rgba(palette.get("accent") or "#B7F34D", (0.5, 0.9, 0.1, 1.0))
    bg_rgba = _hex_to_rgba(palette.get("bg") or "#0D151B", (0.015, 0.025, 0.035, 1.0))

    # Mundo atmosférico com iluminação ambiente suave
    world = bpy.data.worlds.new("VFWorld")
    scene.world = world
    world.use_nodes = True
    bg_node = world.node_tree.nodes.get("Background")
    if bg_node:
        bg_node.inputs[0].default_value = (bg_rgba[0] * 1.4, bg_rgba[1] * 1.5, bg_rgba[2] * 1.7, 1.0)
        bg_node.inputs[1].default_value = 0.65
    # HDRI real (Poly Haven CC0) para reflexos/iluminação de mundo, quando disponível
    _apply_hdri(world, str(spec.get("hdri_path") or ""), float(spec.get("hdri_strength") or 0.7))

    # Chão asfalto PBR úmido (reflexo cinematográfico sutil)
    asphalt_mat = _make_textured_material("AsphaltPBR", str(spec.get("ground_texture_dir") or ""), darken=0.55, uv_scale=8.0) \
        or _make_pbr_material("AsphaltWet", (0.04, 0.055, 0.07, 1.0), roughness=0.35, metallic=0.05)
    bpy.ops.mesh.primitive_plane_add(size=44.0, location=(0, 0, 0))
    ground = bpy.context.active_object
    ground.data.materials.append(asphalt_mat)

    # Faixas amarelas da rua
    lane_mat = _make_pbr_material("LaneYellow", (0.85, 0.55, 0.02, 1.0), roughness=0.45, emission=(0.9, 0.6, 0.05, 1.0), emission_strength=0.35)
    for offset in (-9.0, -5.5, 5.5, 9.0):
        bpy.ops.mesh.primitive_plane_add(size=1.0, location=(offset, 0.0, 0.015))
        dash = bpy.context.active_object
        dash.scale = (1.6, 0.16, 1.0)
        dash.data.materials.append(lane_mat)

    # Prédios / Safehouse com janelas emissivas quentes
    bldg_mat = _make_textured_material("WallPBR", str(spec.get("wall_texture_dir") or ""), darken=0.6, uv_scale=2.0) \
        or _make_pbr_material("SafehouseWall", (0.07, 0.10, 0.13, 1.0), roughness=0.78)
    win_mat = _make_pbr_material("WarmWindow", (1.0, 0.72, 0.18, 1.0), roughness=0.2, emission=(1.0, 0.68, 0.16, 1.0), emission_strength=3.8)
    for idx, (bx, by, bh) in enumerate(((-7.5, 6.0, 4.2), (7.0, 8.0, 5.0), (-11.0, -3.0, 3.4), (0.0, 12.5, 3.8))):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(bx, by, bh / 2.0))
        b = bpy.context.active_object
        b.scale = (3.8, 3.6, bh)
        b.data.materials.append(bldg_mat)

        bpy.ops.mesh.primitive_plane_add(size=0.9, location=(bx, by + 1.82 * (-1 if by > 0 else 1), bh * 0.55))
        w = bpy.context.active_object
        w.rotation_euler = (math.pi / 2.0, 0.0, 0.0)
        w.data.materials.append(win_mat)

    # Modelos 3D reais (.glb/.fbx) ou fallback estilizado PBR com movimento por keyframes
    moodles = [str(m).lower() for m in (scene_info.get("moodles") or [])]
    scene_mood = str(spec.get("scene_mood") or scene_info.get("scene_mood") or "").strip().lower()
    environment = str(spec.get("environment") or scene_info.get("environment") or "auto").strip().lower()
    is_danger = (
        scene_mood in ("urgent", "tense")
        or any(k in " ".join(moodles) for k in ("panic", "exhaust", "bleed"))
        or scene_info.get("visual_type") == "alert"
    )
    print(f"[render_scene] Atmosfera: mood='{scene_mood or 'auto'}' env='{environment}'")

    scene.frame_set(1)
    # Personagens In Place (ciclo contínuo sem teleporte no <Loop> do Remotion) e longe do carro (4.2, -2.4)
    surv_pos = (-0.4, 0.5, 0.0)
    surv_rot = math.radians(35.0)
    survivor, surv_cycle = _import_model_normalized(
        models.get("survivor", ""),
        location=surv_pos,
        rotation_z=surv_rot,
        target_height=1.9,
        action_hint="run|walk|idle" if is_danger else "walk|idle",
        duration_frames=duration_frames,
        anim_path=survivor_anim_path,
        strip_root_motion=strip_root_motion,
        apply_pz_role="survivor",
    )
    if survivor is None:
        survivor = _build_stylized_character(
            "Survivor",
            (0.08, 0.45, 0.85, 1.0) if is_danger else (0.12, 0.65, 0.25, 1.0),
            (0.75, 0.55, 0.35, 1.0),
            loc=surv_pos,
        )
    if surv_cycle:
        duration_frames = max(24, min(48, int(surv_cycle)))

    zombie_coords = ((-3.6, -0.8), (-2.9, 2.2), (1.8, 3.6))
    for z_idx, (zx, zy) in enumerate(zombie_coords):
        # Mixamo FBX aponta para -Y local: ângulo para encarar o sobrevivente
        z_rot = math.atan2(surv_pos[1] - zy, surv_pos[0] - zx) + (math.pi / 2.0)
        z_obj, _ = _import_model_normalized(
            models.get("zombie", ""),
            location=(zx, zy, 0.0),
            rotation_z=z_rot,
            target_height=1.85,
            action_hint="walk|shambl|attack|run|idle",
            duration_frames=duration_frames,
            anim_path=zombie_anim_path,
            strip_root_motion=strip_root_motion,
            apply_pz_role="zombie",
        )
        if z_obj is None:
            z_obj = _build_stylized_character(
                f"Zombie_{z_idx}",
                (0.38, 0.07, 0.07, 1.0) if is_danger else (0.16, 0.20, 0.18, 1.0),
                (0.28, 0.55, 0.08, 1.0),
                loc=(zx, zy, 0.0),
            )

    # Carro 3D real ou bloco PBR afastado da área dos personagens
    car, _ = _import_model_normalized(models.get("vehicle", ""), location=(4.2, -2.4, 0.0), rotation_z=-0.35, target_height=1.6)
    if car is None:
        car_mat = _make_pbr_material("CarMetal", (0.12, 0.22, 0.30, 1.0), roughness=0.35, metallic=0.55)
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(4.2, -2.4, 0.55))
        car = bpy.context.active_object
        car.scale = (1.7, 3.4, 0.9)
        car.rotation_euler = (0.0, 0.0, -0.35)
        car.data.materials.append(car_mat)

    # Barras 3D de gráfico foram removidas do cenário para não poluir o meio da rua;
    # os gráficos são renderizados exclusivamente no card HUD 2D limpo no Remotion.

    # Iluminação cinematográfica 3 pontos + poste quente com atmosfera guiada por scene_mood
    bpy.ops.object.light_add(type="SUN", location=(12, -10, 20))
    sun = bpy.context.active_object
    sun.data.energy = 1.9 if scene_mood == "tense" else 2.8 if scene_mood == "revelation" else 2.4
    sun.data.color = (0.68, 0.80, 1.0) if scene_mood in ("tense", "urgent") else (0.82, 0.90, 1.0)
    sun.rotation_euler = (0.65, 0.15, 0.78)

    bpy.ops.object.light_add(type="POINT", location=(-2.5, -2.5, 4.6))
    lamp = bpy.context.active_object
    lamp.data.energy = 520.0 if scene_mood == "urgent" else 380.0 if scene_mood == "calm" else 440.0
    lamp.data.color = (1.0, 0.56, 0.18) if scene_mood == "urgent" else (1.0, 0.70, 0.24)
    lamp.data.shadow_soft_size = 0.6

    bpy.ops.object.light_add(type="AREA", location=(0.0, 0.0, 8.0))
    rim = bpy.context.active_object
    rim.data.energy = 320.0 if scene_mood == "urgent" else 240.0
    rim.data.size = 6.0
    rim.data.color = (
        (1.0, 0.26, 0.18)
        if scene_mood == "urgent" or is_danger
        else (0.28, 0.74, 1.0)
        if scene_mood == "revelation"
        else (0.65, 0.95, 0.45)
    )

    # Câmera cinematográfica com Track-To + movimento suave por keyframes + Depth of Field
    bpy.ops.object.empty_add(type="PLAIN_AXES", location=(0.0, 0.0, 1.1))
    target = bpy.context.active_object

    bpy.ops.object.camera_add(location=(11.5, -11.5, 9.8))
    cam = bpy.context.active_object
    scene.camera = cam
    cam.data.lens = 32 if height > width else 38
    cam.data.dof.use_dof = True
    cam.data.dof.focus_object = target
    cam.data.dof.aperture_fstop = 4.0

    track = cam.constraints.new(type="TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"

    # Câmera cíclica fechada (sin(2π·t)): frame 1 == frame_end para zero teleporte no <Loop>
    base_cam_loc = (10.8, -10.8, 9.2) if scene_mood == "urgent" else (11.6, -11.6, 9.8)
    for f in range(1, duration_frames + 1, max(1, duration_frames // 8)):
        ph = (f - 1) / float(duration_frames)
        cam.location = (
            base_cam_loc[0] + 0.35 * math.sin(2.0 * math.pi * ph),
            base_cam_loc[1] + 0.35 * math.cos(2.0 * math.pi * ph),
            base_cam_loc[2] + 0.16 * math.sin(2.0 * math.pi * ph),
        )
        cam.keyframe_insert(data_path="location", frame=f)
    cam.location = (base_cam_loc[0], base_cam_loc[1] + 0.35, base_cam_loc[2])
    cam.keyframe_insert(data_path="location", frame=duration_frames)

    _configure_render_engine(scene, width, height, fps, duration_frames, output_mp4)
    os.makedirs(os.path.dirname(output_mp4), exist_ok=True)
    bpy.ops.render.render(animation=True)

    loop_meta_path = f"{output_mp4}.loop_meta.json"
    try:
        with open(loop_meta_path, "w", encoding="utf-8") as lfh:
            json.dump(
                {
                    "rendered_frames": int(duration_frames),
                    "fps": int(fps),
                    "loop_frames_30fps": max(24, min(90, int(round(duration_frames * 30.0 / max(1, fps))))),
                },
                lfh,
            )
    except OSError:
        pass

    # Se solicitado, salva também um frame limpo de alta resolução para a capa ThumbnailStill
    if clean_cover_jpg:
        mid_frame = max(1, duration_frames // 2)
        scene.frame_set(mid_frame)
        if hasattr(scene.render.image_settings, "media_type"):
            scene.render.image_settings.media_type = "IMAGE"
        scene.render.image_settings.file_format = "JPEG"
        scene.render.image_settings.quality = 92
        scene.render.filepath = clean_cover_jpg
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    spec_path = _parse_spec_path()
    with open(spec_path, "r", encoding="utf-8") as handle:
        spec_data = json.load(handle)
    build_and_render(spec_data)


