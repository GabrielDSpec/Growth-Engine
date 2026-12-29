"""Renderizador headless Blender (BLENDER_EEVEE) para Diorama 2.5D autêntico do Project Zomboid.

Uso:
  blender --background --factory-startup --python blender_studio/render_diorama.py -- <diorama_spec.json>

Características:
- Câmera ortográfica no ângulo isométrico clássico do Project Zomboid (60°, 0°, 45°).
- Tiles 128×256 reais extraídos em cache pelo `pz_pack_reader.py` com interpolação `Closest`
  (pixel art nítido) e ordenação rigorosa de profundidade (Painter's Algorithm em 3D) para
  evitar qualquer z-fighting entre piso, parede e objetos.
- Iluminação atmosférica EEVEE (AgX, luz fria externa / HDRI opcional, luz quente interna da
  safehouse e gotas leves de chuva animadas).
"""

import json
import math
import os
import random
import sys

import bpy  # type: ignore
import mathutils  # type: ignore

_STUDIO_DIR = os.path.dirname(os.path.abspath(__file__))
if _STUDIO_DIR not in sys.path:
    sys.path.insert(0, _STUDIO_DIR)
import mixamo_utils  # noqa: E402

SCRIPT_VERSION = "2.3"


def _parse_spec_path() -> str:
    if "--" not in sys.argv:
        raise RuntimeError("Passe o caminho do JSON de diorama após '--'.")
    idx = sys.argv.index("--")
    if idx + 1 >= len(sys.argv):
        raise RuntimeError("Caminho do arquivo diorama_spec.json ausente após '--'.")
    return sys.argv[idx + 1]


def _hex_to_rgba(hex_str: str, default=(0.06, 0.08, 0.11, 1.0)):
    s = str(hex_str or "").strip().lstrip("#")
    if len(s) != 6:
        return default
    try:
        r = int(s[0:2], 16) / 255.0
        g = int(s[2:4], 16) / 255.0
        b = int(s[4:6], 16) / 255.0
        return (r ** 2.2, g ** 2.2, b ** 2.2, 1.0)
    except ValueError:
        return default


def _configure_render_engine(
    scene,
    width: int,
    height: int,
    fps: int,
    duration_frames: int,
    output_path: str,
    render_mode: str = "loop",
):
    available = {item.identifier for item in scene.render.bl_rna.properties["engine"].enum_items}
    if "BLENDER_EEVEE_NEXT" in available:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    elif "BLENDER_EEVEE" in available:
        scene.render.engine = "BLENDER_EEVEE"
    else:
        scene.render.engine = "CYCLES"

    if hasattr(scene, "eevee"):
        ev = scene.eevee
        for attr, val in (
            ("taa_render_samples", 16),
            ("use_gtao", True),
            ("use_shadows", True),
            ("use_bloom", True),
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
    scene.render.filepath = output_path
    if render_mode == "still":
        if hasattr(scene.render.image_settings, "media_type"):
            scene.render.image_settings.media_type = "IMAGE"
        scene.render.image_settings.file_format = "JPEG"
        scene.render.image_settings.quality = 92
    else:
        if hasattr(scene.render.image_settings, "media_type"):
            scene.render.image_settings.media_type = "VIDEO"
        scene.render.image_settings.file_format = "FFMPEG"
        scene.render.ffmpeg.format = "MPEG4"
        scene.render.ffmpeg.codec = "H264"
        scene.render.ffmpeg.constant_rate_factor = "HIGH"
        scene.render.ffmpeg.ffmpeg_preset = "GOOD"
    transforms = {i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items}
    scene.view_settings.view_transform = "AgX" if "AgX" in transforms else "Standard"


def _make_tile_material(img_path: str, mat_cache: dict):
    if img_path in mat_cache:
        return mat_cache[img_path]
    if not img_path or not os.path.isfile(img_path):
        return None
    name = f"PZTile_{os.path.splitext(os.path.basename(img_path))[0]}"
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        try:
            mat.surface_render_method = "DITHERED"
        except Exception:
            pass
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(img_path, check_existing=True)
    tex.interpolation = "Closest"
    tex.extension = "CLIP"

    alpha_cut = nt.nodes.new("ShaderNodeMath")
    alpha_cut.operation = "GREATER_THAN"
    alpha_cut.inputs[1].default_value = 0.5

    if bsdf:
        bsdf.inputs["Roughness"].default_value = 0.85
        bsdf.inputs["Specular IOR Level"].default_value = 0.15 if "Specular IOR Level" in bsdf.inputs else 0.15
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        nt.links.new(tex.outputs["Alpha"], alpha_cut.inputs[0])
        nt.links.new(alpha_cut.outputs["Value"], bsdf.inputs["Alpha"])

    mat_cache[img_path] = mat
    return mat


def _place_tile_card(
    name: str,
    img_path: str,
    gx: float,
    gy: float,
    layer: float,
    sub_order: float,
    cam_rot_euler,
    cam_r: mathutils.Vector,
    cam_u: mathutils.Vector,
    cam_f: mathutils.Vector,
    mat_cache: dict,
    depth_bias: float = 0.0,
):
    mat = _make_tile_material(img_path, mat_cache)
    if mat is None:
        return None

    # Grade isométrica 2:1 sem costura para sprites 128×256 (plano 1.0 × 2.0)
    sx = (gx - gy) * 0.5
    sy = -(gx + gy) * 0.25
    # Ordenação rigorosa de profundidade ao longo do eixo de visão (-cam_f):
    # Quanto maior (gx + gy), layer, sub_order ou depth_bias, mais próximo da câmera.
    depth = ((gx + gy) * 10.0 + float(layer) * 1.5 + float(sub_order) * 0.15) * 0.02 + float(depth_bias)
    pos = cam_r * sx + cam_u * sy - cam_f * depth

    bpy.ops.mesh.primitive_plane_add(size=1.0, location=pos)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = (1.0, 2.0, 1.0)
    obj.rotation_euler = cam_rot_euler
    obj.data.materials.append(mat)
    return obj


def _build_rain_streaks(
    duration_frames: int,
    cam_rot_euler,
    cam_r: mathutils.Vector,
    cam_u: mathutils.Vector,
    cam_f: mathutils.Vector,
):
    rng = random.Random(42)
    rain_mat = bpy.data.materials.new(name="PZRain")
    rain_mat.use_nodes = True
    bsdf = rain_mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.55, 0.72, 0.95, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.2
        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = (0.62, 0.78, 1.0, 1.0)
            bsdf.inputs["Emission Strength"].default_value = 1.6
        if "Alpha" in bsdf.inputs:
            bsdf.inputs["Alpha"].default_value = 0.22

    for idx in range(28):
        x0 = rng.uniform(-3.6, 3.6)
        y0 = rng.uniform(-1.5, 3.2)
        speed = rng.uniform(2.6, 4.4)
        base_depth = 3.2 + rng.uniform(0.0, 0.8)
        start_pos = cam_r * x0 + cam_u * y0 - cam_f * base_depth
        end_pos = cam_r * (x0 - 0.55) + cam_u * (y0 - speed) - cam_f * base_depth

        bpy.ops.mesh.primitive_plane_add(size=1.0, location=start_pos)
        drop = bpy.context.active_object
        drop.name = f"Rain_{idx:02d}"
        drop.scale = (0.008, rng.uniform(0.32, 0.58), 1.0)
        drop.rotation_euler = cam_rot_euler
        drop.data.materials.append(rain_mat)

        drop.location = start_pos
        drop.keyframe_insert(data_path="location", frame=1)
        drop.location = end_pos
        drop.keyframe_insert(data_path="location", frame=duration_frames)


def _build_fire_and_smoke(
    focal_gx: float,
    focal_gy: float,
    duration_frames: int,
    cam_rot_euler,
    cam_r: mathutils.Vector,
    cam_u: mathutils.Vector,
    cam_f: mathutils.Vector,
):
    """Cria efeito animado de chama/fumaça e luz quente pulsante ancorado na célula focal."""
    sx = (focal_gx - focal_gy) * 0.5
    sy = -(focal_gx + focal_gy) * 0.25 + 0.35
    base_depth = ((focal_gx + focal_gy) * 10.0 + 3.8 * 1.5 + 2.5 * 0.15) * 0.02 + 0.10
    anchor = cam_r * sx + cam_u * sy - cam_f * base_depth

    flame_mat = bpy.data.materials.new(name="PZFireEmissive")
    flame_mat.use_nodes = True
    bsdf = flame_mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (1.0, 0.38, 0.05, 1.0)
        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = (1.0, 0.48, 0.08, 1.0)
            bsdf.inputs["Emission Strength"].default_value = 9.5
        if "Alpha" in bsdf.inputs:
            bsdf.inputs["Alpha"].default_value = 0.85

    smoke_mat = bpy.data.materials.new(name="PZSmoke")
    smoke_mat.use_nodes = True
    sbsdf = smoke_mat.node_tree.nodes.get("Principled BSDF")
    if sbsdf:
        sbsdf.inputs["Base Color"].default_value = (0.09, 0.09, 0.10, 1.0)
        sbsdf.inputs["Roughness"].default_value = 1.0
        if "Alpha" in sbsdf.inputs:
            sbsdf.inputs["Alpha"].default_value = 0.42

    rng = random.Random(101)
    for i in range(6):
        dx = rng.uniform(-0.22, 0.22)
        dy = rng.uniform(-0.08, 0.25)
        pos0 = anchor + cam_r * dx + cam_u * dy
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=rng.uniform(0.14, 0.26), location=pos0)
        fl = bpy.context.active_object
        fl.name = f"FireFlame_{i:02d}"
        fl.data.materials.append(flame_mat)
        for f in range(1, max(2, duration_frames) + 1, 6):
            jitter_y = rng.uniform(0.0, 0.18)
            sc = rng.uniform(0.75, 1.35)
            fl.location = pos0 + cam_u * jitter_y
            fl.scale = (sc * 0.85, sc * 0.85, sc * 1.4)
            fl.keyframe_insert(data_path="location", frame=f)
            fl.keyframe_insert(data_path="scale", frame=f)

    for i in range(8):
        dx = rng.uniform(-0.28, 0.28)
        start_p = anchor + cam_r * dx + cam_u * (0.35 + i * 0.06) - cam_f * 0.04
        end_p = start_p + cam_u * rng.uniform(0.85, 1.55) + cam_r * rng.uniform(-0.22, 0.22)
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=rng.uniform(0.16, 0.30), location=start_p)
        sm = bpy.context.active_object
        sm.name = f"SmokePuff_{i:02d}"
        sm.data.materials.append(smoke_mat)
        sm.location = start_p
        sm.keyframe_insert(data_path="location", frame=1)
        sm.location = end_p
        sm.keyframe_insert(data_path="location", frame=max(2, duration_frames))

    bpy.ops.object.light_add(type="POINT", location=anchor - cam_f * 0.45 + cam_u * 0.25)
    fire_light = bpy.context.active_object
    fire_light.name = "FireLight"
    fire_light.data.color = (1.0, 0.42, 0.09)
    fire_light.data.shadow_soft_size = 0.65
    for f in range(1, max(2, duration_frames) + 1, 5):
        fire_light.data.energy = 260.0 + (i % 3) * 40.0 + rng.uniform(-70.0, 120.0)
        fire_light.data.keyframe_insert(data_path="energy", frame=f)


def _place_mixamo_character(
    char_path: str,
    anim_path: str,
    cell: tuple,
    duration_frames: int,
    cam_r: mathutils.Vector,
    cam_u: mathutils.Vector,
    cam_f: mathutils.Vector,
    name_prefix: str = "DioramaMixamoActor",
    role: str = "survivor",
    facing_deg: float = -20.0,
    cutscene_style: bool = False,
    skin_png_path: str = "",
    is_pz_native_mesh: bool = False,
):
    """Importa personagem Mixamo/PZ em célula livre do diorama (escala proporcional e In Place)."""
    if not char_path or not os.path.isfile(char_path):
        return None
    res = mixamo_utils.import_animated_character(
        char_path=char_path,
        anim_path=anim_path or None,
        strip_root_motion=True,
        duration_frames=max(2, duration_frames),
        use_nla=True,
    )
    if not res or not res.get("objects"):
        return None
    imported = res["objects"]
    if cutscene_style:
        style_info = mixamo_utils.apply_pz_cutscene_style(
            imported,
            role=role,
            skin_png_path=skin_png_path or None,
            is_pz_native_mesh=bool(is_pz_native_mesh),
        )
        print(f"[render_diorama] Estilo PZ Cutscene aplicado em '{name_prefix}': {style_info}")

    gx, gy = float(cell[0]), float(cell[1])
    sx = (gx - gy) * 0.5
    sy = -(gx + gy) * 0.25 - 0.12
    depth = ((gx + gy) * 10.0 + 3.4 * 1.5) * 0.02 + 0.08
    pos = cam_r * sx + cam_u * sy - cam_f * depth

    holder = bpy.data.objects.new(name_prefix, None)
    bpy.context.collection.objects.link(holder)
    holder.location = pos
    holder.rotation_euler = (0.0, 0.0, math.radians(float(facing_deg)))

    imported_set = set(imported)
    min_z = float("inf")
    max_z = float("-inf")
    for obj in imported:
        if obj.type == "MESH":
            for v in obj.bound_box:
                wz = (obj.matrix_world @ mathutils.Vector(v)).z
                min_z = min(min_z, wz)
                max_z = max(max_z, wz)
        if obj.parent is None or obj.parent not in imported_set:
            obj.parent = holder

    span = max(0.01, (max_z - min_z) if max_z > min_z else 1.8)
    scale = 1.35 / span
    holder.scale = (scale, scale, scale)
    return holder


def _apply_world(scene, bg_rgba, hdri_path: str):
    world = bpy.data.worlds.new("PZDioramaWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    bg = nt.nodes.get("Background")
    if hdri_path and os.path.isfile(hdri_path) and bg:
        env = nt.nodes.new("ShaderNodeTexEnvironment")
        env.image = bpy.data.images.load(hdri_path, check_existing=True)
        nt.links.new(env.outputs["Color"], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = 0.35
    elif bg:
        bg.inputs[0].default_value = (bg_rgba[0] * 0.8, bg_rgba[1] * 0.95, bg_rgba[2] * 1.25, 1.0)
        bg.inputs[1].default_value = 0.55


def build_and_render(spec: dict) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    width = int(spec.get("width") or 1080)
    height = int(spec.get("height") or 1920)
    render_mode = str(spec.get("render_mode") or "loop").strip().lower()
    if render_mode not in ("still", "loop"):
        render_mode = "loop"
    fps = min(24, max(12, int(spec.get("fps") or 24)))
    raw_dur = int(spec.get("loop_frames") or spec.get("duration_frames") or 36)
    duration_frames = 2 if render_mode == "still" else max(12, min(48, raw_dur))
    output_mp4 = str(spec.get("output_mp4") or "")
    output_image = str(spec.get("output_image") or output_mp4)
    clean_cover_jpg = str(spec.get("clean_cover_jpg") or "")
    scene_info = spec.get("scene") or {}
    preset = spec.get("preset") or {}
    tiles = spec.get("diorama_tiles") or {}
    effects = spec.get("effects") or {}
    char_cell = tuple(spec.get("character_cell") or (2, 2))
    char_model_path = str(spec.get("character_model_path") or "")
    char_anim_path = str(spec.get("character_anim_path") or "")
    characters_list = spec.get("characters") or []
    cutscene_style = bool(
        spec.get("cutscene_style") or str(spec.get("scene_mode") or "").strip().lower() == "pz_cutscene"
    )
    hdri_path = str(spec.get("hdri_path") or "")

    palette = preset.get("palette") or {}
    bg_rgba = _hex_to_rgba(palette.get("bg") or "#091019", (0.012, 0.02, 0.032, 1.0))
    moodles = [str(m).lower() for m in (scene_info.get("moodles") or [])]
    scene_mood = str(spec.get("scene_mood") or scene_info.get("scene_mood") or "").strip().lower()
    environment = str(spec.get("environment") or scene_info.get("environment") or "auto").strip().lower()
    is_danger = (
        scene_mood in ("urgent", "tense")
        or any(k in " ".join(moodles) for k in ("panic", "exhaust", "bleed"))
        or scene_info.get("visual_type") == "alert"
    )
    print(f"[render_diorama] Atmosfera: mood='{scene_mood or 'auto'}' env='{environment}' cutscene={cutscene_style}")

    _apply_world(scene, bg_rgba, hdri_path)

    # Câmera ortográfica no ângulo isométrico clássico do Project Zomboid (60°, 0°, 45°)
    cam_rot = mathutils.Euler((math.radians(60.0), 0.0, math.radians(45.0)), "XYZ")
    cam_mat = cam_rot.to_matrix()
    cam_r = cam_mat @ mathutils.Vector((1.0, 0.0, 0.0))
    cam_u = cam_mat @ mathutils.Vector((0.0, 1.0, 0.0))
    cam_f = cam_mat @ mathutils.Vector((0.0, 0.0, -1.0))

    focus_point = cam_r * 0.0 + cam_u * (-1.02 if cutscene_style else -1.1)
    bpy.ops.object.camera_add(location=focus_point - cam_f * 16.0)
    cam = bpy.context.active_object
    cam.name = "PZIsoCam"
    cam.rotation_euler = cam_rot
    cam.data.type = "ORTHO"
    cam.data.clip_start = 0.1
    cam.data.clip_end = 100.0
    scene.camera = cam

    base_ortho = 7.4 if height > width else 8.2
    if cutscene_style:
        base_ortho *= 0.86
    preset_cam = str(scene_info.get("camera_preset") or "orbit").lower()
    cam.data.ortho_scale = base_ortho
    cam.data.keyframe_insert(data_path="ortho_scale", frame=1)
    cam.location = focus_point - cam_f * 16.0
    cam.keyframe_insert(data_path="location", frame=1)

    if preset_cam == "zoom_in" or scene_mood == "urgent":
        cam.data.ortho_scale = base_ortho * 0.80
        cam.location = focus_point - cam_f * 16.0 + cam_u * 0.15
    elif preset_cam == "pan_left":
        cam.data.ortho_scale = base_ortho * 0.94
        cam.location = focus_point - cam_f * 16.0 - cam_r * 0.42
    elif scene_mood == "calm":
        cam.data.ortho_scale = base_ortho * 0.96
        cam.location = focus_point - cam_f * 16.0 + cam_r * 0.15
    else:
        cam.data.ortho_scale = base_ortho * 0.90
        cam.location = focus_point - cam_f * 16.0 + cam_r * 0.25 + cam_u * 0.08
    cam.data.keyframe_insert(data_path="ortho_scale", frame=duration_frames)
    cam.keyframe_insert(data_path="location", frame=duration_frames)

    mat_cache: dict = {}
    diorama_placements = spec.get("diorama_placements") or []

    if diorama_placements:
        # Layout espacial validado pelo motor offline (`diorama_layout.py`)
        for idx, pl in enumerate(diorama_placements):
            _place_tile_card(
                str(pl.get("name") or f"Tile_{idx}"),
                str(pl.get("path") or ""),
                float(pl.get("gx", 0)),
                float(pl.get("gy", 0)),
                layer=float(pl.get("layer", 0.0)),
                sub_order=float(pl.get("sub_order", 0.0)),
                cam_rot_euler=cam_rot,
                cam_r=cam_r,
                cam_u=cam_u,
                cam_f=cam_f,
                mat_cache=mat_cache,
                depth_bias=float(pl.get("depth_bias", 0.0)),
            )
    else:
        floor_interior = str(tiles.get("floor_interior") or "")
        floor_street = str(tiles.get("floor_street") or floor_interior)
        wall_w = str(tiles.get("wall_w") or "")
        wall_n = str(tiles.get("wall_n") or "")
        wall_corner = str(tiles.get("wall_corner") or wall_n or wall_w)
        furniture_list = [str(p) for p in (tiles.get("furniture") or []) if p]
        appliances_list = [str(p) for p in (tiles.get("appliances") or []) if p]
        vegetation_list = [str(p) for p in (tiles.get("vegetation") or []) if p]
        street_list = [str(p) for p in (tiles.get("street") or []) if p]

        for gx in range(6):
            for gy in range(6):
                is_inside = gx <= 3 and gy <= 3
                tex_path = floor_interior if is_inside else floor_street
                _place_tile_card(f"Floor_{gx}_{gy}", tex_path, gx, gy, layer=0, sub_order=0, cam_rot_euler=cam_rot, cam_r=cam_r, cam_u=cam_u, cam_f=cam_f, mat_cache=mat_cache)

        _place_tile_card("Wall_Corner_0_0", wall_corner, 0, 0, layer=2, sub_order=0, cam_rot_euler=cam_rot, cam_r=cam_r, cam_u=cam_u, cam_f=cam_f, mat_cache=mat_cache)
        for gx in range(1, 4):
            _place_tile_card(f"Wall_N_{gx}_0", wall_n, gx, 0, layer=2, sub_order=1, cam_rot_euler=cam_rot, cam_r=cam_r, cam_u=cam_u, cam_f=cam_f, mat_cache=mat_cache)
        for gy in range(1, 4):
            _place_tile_card(f"Wall_W_0_{gy}", wall_w, 0, gy, layer=2, sub_order=2, cam_rot_euler=cam_rot, cam_r=cam_r, cam_u=cam_u, cam_f=cam_f, mat_cache=mat_cache)

        prop_placements = []
        if appliances_list:
            prop_placements.append(("Appliance_0", appliances_list[0], 1, 0, 1))
        if furniture_list:
            prop_placements.append(("Furniture_0", furniture_list[0], 2, 0, 2))
        if vegetation_list:
            prop_placements.append(("Veg_0", vegetation_list[0], 4, 1, 1))
        if len(vegetation_list) > 1:
            prop_placements.append(("Veg_1", vegetation_list[1], 1, 4, 2))
        if street_list:
            prop_placements.append(("Street_0", street_list[0], 5, 3, 1))

        for pname, ppath, gx, gy, sub in prop_placements:
            _place_tile_card(pname, ppath, gx, gy, layer=3, sub_order=sub, cam_rot_euler=cam_rot, cam_r=cam_r, cam_u=cam_u, cam_f=cam_f, mat_cache=mat_cache)

    # Iluminação atmosférica EEVEE (fria externa + quente interna safehouse + rim guiada por scene_mood)
    bpy.ops.object.light_add(type="SUN", location=(6, -6, 10))
    sun = bpy.context.active_object
    sun.data.energy = 1.4 if scene_mood in ("urgent", "tense") else 1.85 if scene_mood == "revelation" else 1.65
    sun.data.color = (0.64, 0.78, 1.0) if scene_mood in ("urgent", "tense") else (0.76, 0.87, 1.0)
    sun.rotation_euler = (math.radians(52), math.radians(8), math.radians(38))

    lamp_pos = focus_point + cam_r * -0.15 + cam_u * 0.65 - cam_f * 3.8
    bpy.ops.object.light_add(type="POINT", location=lamp_pos)
    warm_lamp = bpy.context.active_object
    warm_lamp.data.energy = 380.0 if scene_mood == "urgent" else 300.0 if scene_mood == "calm" else 330.0
    warm_lamp.data.color = (1.0, 0.56, 0.18) if scene_mood == "urgent" else (1.0, 0.65, 0.24)
    warm_lamp.data.shadow_soft_size = 0.8

    rim_pos = focus_point + cam_r * 1.4 + cam_u * 0.9 - cam_f * 4.5
    bpy.ops.object.light_add(type="AREA", location=rim_pos)
    rim = bpy.context.active_object
    rim.data.energy = 180.0 if scene_mood == "urgent" else 140.0
    rim.data.size = 4.0
    rim.data.color = (
        (1.0, 0.28, 0.20)
        if scene_mood == "urgent" or is_danger
        else (0.28, 0.75, 1.0)
        if scene_mood == "revelation"
        else (0.58, 0.92, 0.48)
    )

    # Efeitos contextuais ancorados na cena (fogo/fumaça) e personagens em células livres
    if effects.get("fire"):
        _build_fire_and_smoke(
            float(effects.get("focal_gx", 1)),
            float(effects.get("focal_gy", 0)),
            duration_frames,
            cam_rot,
            cam_r,
            cam_u,
            cam_f,
        )

    if cutscene_style:
        cut_rim_pos = focus_point + cam_r * -1.6 + cam_u * 1.45 - cam_f * 2.2
        bpy.ops.object.light_add(type="AREA", location=cut_rim_pos)
        cut_rim = bpy.context.active_object
        cut_rim.name = "CutsceneRimLight"
        cut_rim.data.energy = 260.0 if is_danger else 190.0
        cut_rim.data.size = 2.6
        cut_rim.data.color = (1.0, 0.45, 0.30) if is_danger else (0.72, 0.86, 1.0)

    if characters_list:
        for c_idx, ch in enumerate(characters_list):
            if not isinstance(ch, dict):
                continue
            m_path = str(ch.get("model_path") or "")
            if not m_path or not os.path.isfile(m_path):
                continue
            c_role = "zombie" if str(ch.get("role") or "").strip().lower() == "zombie" else "survivor"
            c_anim = str(ch.get("anim_path") or "")
            c_cell = tuple(ch.get("cell") or (2, 2))
            c_facing = float(ch.get("facing_deg") if ch.get("facing_deg") is not None else (-20.0 if c_role == "survivor" else 145.0))
            c_skin = str(ch.get("skin_png_path") or "")
            c_native = bool(ch.get("is_pz_native_mesh", False))
            _place_mixamo_character(
                m_path,
                c_anim,
                c_cell,
                duration_frames,
                cam_r,
                cam_u,
                cam_f,
                name_prefix=f"Diorama_{c_role}_{c_idx}",
                role=c_role,
                facing_deg=c_facing,
                cutscene_style=cutscene_style,
                skin_png_path=c_skin,
                is_pz_native_mesh=c_native,
            )
    elif char_model_path and os.path.isfile(char_model_path):
        _place_mixamo_character(
            char_model_path,
            char_anim_path,
            char_cell,
            duration_frames,
            cam_r,
            cam_u,
            cam_f,
            cutscene_style=cutscene_style,
        )

    # Partículas leves de chuva somente quando a cena pedir atmosfera externa/chuva
    if effects.get("rain", False):
        _build_rain_streaks(duration_frames, cam_rot, cam_r, cam_u, cam_f)

    target_out = output_image if render_mode == "still" else output_mp4
    _configure_render_engine(scene, width, height, fps, duration_frames, target_out, render_mode=render_mode)
    os.makedirs(os.path.dirname(target_out), exist_ok=True)
    if render_mode == "still":
        scene.frame_set(1)
        bpy.ops.render.render(write_still=True)
    else:
        bpy.ops.render.render(animation=True)

    if clean_cover_jpg:
        os.makedirs(os.path.dirname(clean_cover_jpg), exist_ok=True)
        mid_frame = 1 if render_mode == "still" else max(1, duration_frames // 2)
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
